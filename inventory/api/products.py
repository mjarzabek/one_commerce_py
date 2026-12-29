"""Lista i karta produktu."""

from django.shortcuts import get_object_or_404
from ninja import Router
from pydantic import ValidationError

from core.errors import ActionError, FormError
from core.schemas import MessageOut, message

from .. import products, services, stock
from ..models import Product
from ..money import parse_money
from ..schemas.products import (
    AvailableIn,
    BulkIn,
    CreatedOut,
    PriceIn,
    ProductFormOut,
    ProductIn,
    ProductListOut,
    ProductPageQuery,
    SimpleProductCardOut,
    VariantProductCardOut,
)
from ..selectors.product_card import catalog_options, product_card, product_form
from ..selectors.product_list import (
    ListContext,
    filter_schema,
    filter_values,
    product_ids,
    product_page,
    product_rows,
)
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
    warehouse, warehouses, group = context.warehouse, context.warehouses, context.price_group
    _remember_view(request, context, query)
    records, pagination = product_page(context, query)

    return {
        "products": product_rows(request.account, records, warehouse, warehouses, group),
        "pagination": pagination,
        "filterSchema": filter_schema(group.currency),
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
        "catalogs": catalog_options(request.account),
        "catalog": {"id": catalog.id, "name": catalog.name},
        "warehouses": [{"id": w.id, "name": w.name, "strict_control": w.strict_control} for w in warehouses],
        "statuses": dict(Product.Status.choices),
        "priceGroups": [{"id": g.id, "name": g.name, "currency": g.currency} for g in context.price_groups],
    }


@router.post("/products/bulk", response=MessageOut)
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
        count = products.delete_products(request.account, ids)
        return message(f"Usunięto {count} {_products_word(count)}.")
    if payload.operation == "status":
        if payload.new_status not in Product.Status.values:
            raise ActionError("Nieznany status.")
        count = products.update_status(request.account, ids, payload.new_status)
        label = Product.Status(payload.new_status).label
        return message(f"Zmieniono status {count} {_products_word(count)} na „{label}”.")
    raise ActionError("Nieznana akcja.")


@router.patch("/products/{product_id}/price", response=MessageOut)
def update_price(request, product_id: int, payload: PriceIn):
    """Cena w jednej grupie (edycja z listy). Pusta cena usuwa cenę z grupy."""
    product = get_product(request, product_id)
    group = get_object_or_404(services.price_groups(request.account, product.catalog), pk=payload.price_group_id)
    value = str(payload.price if payload.price is not None else "").strip()
    cents = parse_money(value) if value else None
    if not product.is_sellable:
        raise FormError({"price": ["Produkt z wariantami nie ma własnej ceny - zmień ceny wariantów"]})
    if value and cents is None:
        raise FormError({"price": [products.INVALID_MONEY]})
    products.set_price(product, group.id, cents, user=request.user)
    return message("Zapisano cenę.")


@router.patch("/products/{product_id}/available", response=MessageOut)
def update_available(request, product_id: int, payload: AvailableIn):
    """Dostępne sztuki w magazynie (edycja z listy)."""
    product = get_product(request, product_id)
    warehouse = get_object_or_404(services.warehouses(request.account, product.catalog), pk=payload.warehouse_id)
    available = products.parse_on_hand(payload.available)
    if available is None:
        raise FormError({"available": [products.INVALID_STOCK]})
    try:
        stock.set_available(request.account, product.id, available, warehouse_id=warehouse.id, user=request.user)
    except (stock.StrictControl, stock.NotSellable, ValueError) as error:
        raise FormError({"available": [str(error)]}) from error
    return message("Zapisano stan.")


@router.get("/products/new", response=ProductFormOut)
def new_product(request, catalog_id: int | None = None):
    product = products.new_product(request.account, get_catalog(request, catalog_id))
    return product_form(request.account, product)


@router.post("/products", response=CreatedOut)
def create_product(request, payload: ProductIn):
    card = payload.product.model_dump(exclude_unset=True)
    catalog = get_catalog(request, card.pop("catalog_id", None))
    product = Product(account=request.account, catalog=catalog)
    save_card(request, product, card, payload.stock)
    return {"message": "Dodano produkt.", "id": product.id}


@router.get("/products/{product_id}", response=SimpleProductCardOut | VariantProductCardOut)
def show_product(request, product_id: int):
    return product_card(get_product(request, product_id))


@router.patch("/products/{product_id}", response=MessageOut)
def update_product(request, product_id: int, payload: ProductIn):
    """Dane i ceny produktu oraz stan (`stock`: {warehouse_id: na stanie}) - zapisywane razem."""
    product = get_product(request, product_id)
    card = payload.product.model_dump(exclude_unset=True)
    card.pop("catalog_id", None)  # katalogu istniejącego produktu nie zmieniamy
    save_card(request, product, card, payload.stock)
    return message("Zapisano zmiany.")


@router.delete("/products/{product_id}", response=MessageOut)
def delete_product(request, product_id: int):
    product = get_product(request, product_id)
    products.delete_products(request.account, [product.main_product.id])
    return message(f"Usunięto produkt „{product.name}”.")


@router.post("/products/{product_id}/duplicate", response=CreatedOut)
def duplicate_product(request, product_id: int):
    """Kopia jako szkic (bez stanu i historii) - frontend otwiera jej kartę."""
    product = get_product(request, product_id)
    copy = products.duplicate_product(request.account, product.main_product.id)
    return {"message": "Utworzono kopię produktu. Sprawdź SKU i EAN, a potem uzupełnij stan.", "id": copy.id}


def _view_key(request):
    return f"inventory_products_view_{request.account.id}"


def _restore_view(request):
    """Parametry widoku, których nie ma w adresie, bierzemy z zapamiętanego widoku. Adres ma pierwszeństwo."""
    params = {k: v for k, v in request.GET.items()}
    saved = request.session.get(_view_key(request))
    if not isinstance(saved, dict):
        return params
    saved = {k: v for k, v in saved.items() if k in VIEW_KEYS}
    if not services.catalogs(request.account).filter(pk=saved.get("catalog_id")).exists():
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


def _products_word(count):
    if count == 1:
        return "produkt"
    if 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        return "produkty"
    return "produktów"
