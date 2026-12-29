"""Lista i karta produktu."""

from django.shortcuts import get_object_or_404
from ninja import Router, Status
from pydantic import ValidationError

from core.errors import ActionError, FormError

from .. import selectors, services, stock
from ..models import Product
from ..schemas.products import (
    AvailableIn,
    BulkIn,
    BulkOut,
    CardIn,
    PriceIn,
    PriceOut,
    ProductCardOut,
    ProductCreateIn,
    ProductFormOut,
    ProductListOut,
    ProductPageQuery,
    StockLevelOut,
)
from ..selectors.product_card import product_card, product_form
from ..selectors.product_list import ListContext, filter_values, product_ids, product_page, product_rows
from .common import get_catalog, get_product, products_auth, save_card

router = Router(auth=products_auth, tags=["inventory: produkty"])

# Zapamiętany sposób wyświetlania listy (w sesji, osobno dla konta). Filtrów, wyszukiwania i strony nie zapamiętujemy.
VIEW_KEYS = ["catalog_id", "warehouse_id", "price_group_id", "sort", "dir", "per"]
ALL_WAREHOUSES = "all"


@router.get("/products", response=ProductListOut)
def list_products(request):
    """Lista produktów katalogu: wyszukiwanie, filtry (ProductFilters), sortowanie, strony."""
    query = _page_query(_restore_view(request))
    catalog = get_catalog(request, query.catalog_id)
    context = ListContext.build(request.account, catalog, query)
    warehouse, group = context.warehouse, context.price_group
    _remember_view(request, context, query)
    records, pagination = product_page(context, query)

    return {
        "products": product_rows(request.account, records, context),
        "pagination": pagination,
        "filters": filter_values(query),
        "view": {
            "q": query.q or "",
            "catalog_id": catalog.id,
            "warehouse_id": warehouse.id if warehouse else None,
            "price_group_id": group.id,
            "sort": query.sort,
            "dir": query.dir,
            "per": query.per,
        },
        "catalogs": selectors.catalogs(request.account),
        "catalog": catalog,
        "warehouses": context.warehouses,
        "price_groups": context.price_groups,
        "currency": group.currency,
    }


@router.post("/products/bulk", response=BulkOut)
def bulk(request, payload: BulkIn):
    """Akcja na zaznaczonych produktach albo na wszystkich pasujących do wyszukiwania i filtrów.
    operation=delete | operation=status + new_status (`new_status`, nie `status` - `status` to filtr listy)."""
    if payload.all:
        if payload.catalog_id is None:
            raise FormError({"catalog_id": ["Wybierz katalog"]})
        context = ListContext.build(request.account, get_catalog(request, payload.catalog_id), payload)
        if not context.matches(payload):
            raise ActionError("Wybrany magazyn albo grupa cenowa nie należy już do katalogu. Odśwież listę.")
        excluded = set(payload.excluded_ids)
        ids = [i for i in product_ids(context, payload) if i not in excluded]
    else:
        ids = payload.ids
    if not ids:
        raise ActionError("Nie zaznaczono produktów.")

    if payload.operation == "delete":
        return {"count": services.delete_products(request.account, ids)}
    if payload.new_status is None:
        raise ActionError("Wybierz status.")
    return {"count": services.update_status(request.account, ids, payload.new_status)}


@router.patch("/products/{product_id}/price", response=PriceOut)
def update_price(request, product_id: int, payload: PriceIn):
    """Cena w jednej grupie (edycja z listy)."""
    product = get_product(request, product_id)
    group = get_object_or_404(selectors.price_groups(request.account, product.catalog), pk=payload.price_group_id)
    if not product.is_sellable:
        raise FormError({"price": ["Produkt z wariantami nie ma własnej ceny - zmień ceny wariantów"]})
    services.set_price(product, group.id, payload.price, user=request.user)
    return {"price_group_id": group.id, "price": payload.price}


@router.patch("/products/{product_id}/available", response=StockLevelOut)
def update_available(request, product_id: int, payload: AvailableIn):
    """Dostępne sztuki w magazynie (edycja z listy)."""
    product = get_product(request, product_id)
    warehouse = get_object_or_404(selectors.warehouses(request.account, product.catalog), pk=payload.warehouse_id)
    try:
        return stock.set_available(
            request.account, product.id, payload.available, warehouse_id=warehouse.id, user=request.user
        )
    except (stock.StrictControl, ValueError) as error:
        raise FormError({"available": [str(error)]}) from error


@router.get("/products/new", response=ProductFormOut)
def new_product(request, catalog_id: int | None = None):
    product = services.new_product(request.account, get_catalog(request, catalog_id))
    return product_form(request.account, product)


@router.post("/products", response=ProductCardOut)
def create_product(request, payload: ProductCreateIn):
    product = Product(account=request.account, catalog=get_catalog(request, payload.catalog_id))
    save_card(request, product, payload)
    return product_card(get_product(request, product.id))


@router.get("/products/{product_id}", response=ProductCardOut)
def show_product(request, product_id: int):
    return product_card(get_product(request, product_id))


@router.patch("/products/{product_id}", response=ProductCardOut)
def update_product(request, product_id: int, payload: CardIn):
    """Dane, ceny i stan produktu - zapisywane razem. Katalogu istniejącego produktu nie zmieniamy."""
    save_card(request, get_product(request, product_id), payload)
    return product_card(get_product(request, product_id))


@router.delete("/products/{product_id}", response={204: None})
def delete_product(request, product_id: int):
    services.delete_products(request.account, [get_product(request, product_id).main_product.id])
    return Status(204, None)


@router.post("/products/{product_id}/duplicate", response=ProductCardOut)
def duplicate_product(request, product_id: int):
    """Kopia jako szkic (bez stanu i historii)."""
    copy = services.duplicate_product(request.account, get_product(request, product_id).main_product.id)
    return product_card(get_product(request, copy.id))


def _view_key(request):
    return f"inventory_products_view_{request.account.id}"


def _restore_view(request):
    """Parametry widoku, których nie ma w adresie, bierzemy z zapamiętanego widoku. Adres ma pierwszeństwo."""
    params = {k: v for k, v in request.GET.items()}
    saved = request.session.get(_view_key(request))
    if not isinstance(saved, dict):
        return params
    saved = {k: v for k, v in saved.items() if k in VIEW_KEYS}
    if not selectors.catalogs(request.account).filter(pk=saved.get("catalog_id")).exists():
        saved.pop("catalog_id", None)
    # Magazyn i grupa cenowa należą do katalogu - po przejściu do innego katalogu zostają domyślne.
    if params.get("catalog_id") and str(params["catalog_id"]) != str(saved.get("catalog_id")):
        saved.pop("warehouse_id", None)
        saved.pop("price_group_id", None)
    for key, value in saved.items():
        params.setdefault(key, str(value))
    return params


def _page_query(params):
    """Adres może być stary albo wpisany ręcznie, więc nieprawidłowe parametry pomijamy, zamiast zwracać błąd."""
    try:
        return ProductPageQuery.model_validate(params)
    except ValidationError as error:
        invalid = {e["loc"][0] for e in error.errors()}
        return ProductPageQuery.model_validate({k: v for k, v in params.items() if k not in invalid})


def _remember_view(request, context, query):
    # „Wszystkie magazyny” zapisujemy jawnie, żeby nie przywrócić wcześniej wybranego magazynu.
    request.session[_view_key(request)] = {
        "catalog_id": context.catalog.id,
        "warehouse_id": context.warehouse.id if context.warehouse else ALL_WAREHOUSES,
        "price_group_id": context.price_group.id,
        "sort": query.sort,
        "dir": query.dir,
        "per": query.per,
    }
