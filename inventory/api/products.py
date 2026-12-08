"""API sekcji „Produkty” (Rails: Inventory::{Products,Variants,ProductImages,Reservations}Controller + BaseController).

Wszystkie endpointy: zalogowany, konto z panelem zamówień, zakładka „Produkty”; przed akcją zakładana jest domyślna
konfiguracja konta. GET zwraca dane ekranu (w Railsach: propsy Inertii), akcje zwracają {"message": "…"}, a akcje
tworzące także {"id": …} - frontend przechodzi wtedy na kartę nowego produktu.
"""

from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import get_object_or_404
from ninja import File, Router
from ninja.files import UploadedFile

from core.auth import panel
from core.errors import ActionError, FormError
from core.schemas import MessageOut, message

from .. import products, services, stock
from ..models import (
    DESCRIPTIONS,
    DIMENSIONS,
    TAX_RATES,
    Movement,
    PriceChange,
    PriceGroup,
    Product,
    ProductImage,
    Reservation,
    StockItem,
    Warehouse,
)
from ..money import format_money_input, format_price, parse_money, price_range
from ..schemas import AvailableIn, BulkIn, CreatedOut, ImagePositionIn, PriceIn, ProductIn, VariantIn
from ..search import ProductSearch

router = Router(
    auth=panel(orders_panel=True, section="inventory", setup=services.ensure_setup),
    tags=["inventory: produkty"],
)

STATUS_LABELS = dict(Product.Status.choices)
REASON_LABELS = dict(Movement.Reason.choices)
HISTORY_LIMIT = 50
# Zapamiętany sposób wyświetlania listy (w sesji, osobno dla konta). Filtrów, wyszukiwania i strony nie zapamiętujemy.
VIEW_KEYS = ["catalog_id", "warehouse_id", "price_group_id", "sort", "dir", "per"]
ALL_WAREHOUSES = "all"


# --- Lista produktów ----------------------------------------------------------------------------


@router.get("/products")
def list_products(request):
    """Lista produktów katalogu: wyszukiwanie, filtry (ProductSearch.FILTERS), sortowanie, strony."""
    params = _restore_view(request)
    catalog = _catalog(request, params.get("catalog_id"))
    search, warehouse, warehouses, groups = _build_search(request, catalog, params)
    group = search.price_group
    _remember_view(request, catalog, search, warehouse, group)
    records, pagination = search.page()

    return {
        "products": _products_json(request, records, warehouse, warehouses, group),
        "pagination": pagination,
        "filterSchema": search.schema(),
        "filters": search.param_values(),
        "view": {
            "q": search.query,
            "catalog_id": catalog.id,
            "warehouse_id": warehouse.id if warehouse else None,
            "price_group_id": group.id,
            "sort": search.sort,
            "dir": search.direction,
            "per": search.per,
        },
        "catalogs": _catalogs_json(request),
        "catalog": {"id": catalog.id, "name": catalog.name},
        "warehouses": [{"id": w.id, "name": w.name, "strict_control": w.strict_control} for w in warehouses],
        "statuses": STATUS_LABELS,
        "priceGroups": [{"id": g.id, "name": g.name, "currency": g.currency} for g in groups],
    }


@router.post("/products/bulk", response=MessageOut)
def bulk(request, payload: BulkIn):
    """Akcja na zaznaczonych produktach albo na wszystkich pasujących do wyszukiwania i filtrów.
    operation=delete | operation=status + new_status (`new_status`, nie `status` - `status` to filtr listy)."""
    if payload.all:
        params = {k: v for k, v in (payload.model_extra or {}).items() if isinstance(v, str | int)}
        params = {k: str(v) for k, v in params.items()}
        catalog = _catalog(request, params.get("catalog_id"))
        search = _build_search(request, catalog, params)[0]
        excluded = set(payload.excluded_ids)
        ids = [i for i in search.ids() if i not in excluded]
    else:
        ids = payload.ids
    if not ids:
        raise ActionError("Nie zaznaczono produktów.")

    if payload.operation == "delete":
        count = products.delete_products(request.account, ids)
        return message(f"Usunięto {count} {_products_word(count)}.")
    if payload.operation == "status":
        if payload.new_status not in STATUS_LABELS:
            raise ActionError("Nieznany status.")
        count = products.update_status(request.account, ids, payload.new_status)
        return message(f"Zmieniono status {count} {_products_word(count)} na „{STATUS_LABELS[payload.new_status]}”.")
    raise ActionError("Nieznana akcja.")


@router.patch("/products/{product_id}/price", response=MessageOut)
def update_price(request, product_id: int, payload: PriceIn):
    """Cena w jednej grupie (edycja z listy). Pusta cena usuwa cenę z grupy."""
    product = _product(request, product_id)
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
    product = _product(request, product_id)
    warehouse = get_object_or_404(services.warehouses(request.account, product.catalog), pk=payload.warehouse_id)
    available = products.parse_on_hand(payload.available)
    if available is None:
        raise FormError({"available": [products.INVALID_STOCK]})
    try:
        stock.set_available(request.account, product.id, available, warehouse_id=warehouse.id, user=request.user)
    except (stock.StrictControl, stock.NotSellable, ValueError) as error:
        raise FormError({"available": [str(error)]}) from error
    return message("Zapisano stan.")


# --- Karta produktu -----------------------------------------------------------------------------


@router.get("/products/new")
def new_product(request, catalog_id: int | None = None):
    product = products.new_product(request.account, _catalog(request, catalog_id))
    return _form_props(request, product)


@router.post("/products", response=CreatedOut)
def create_product(request, payload: ProductIn):
    card = payload.product.model_dump(exclude_unset=True)
    catalog = _catalog(request, card.pop("catalog_id", None))
    product = Product(account=request.account, catalog=catalog)
    _save(request, product, card, payload.stock)
    return {"message": "Dodano produkt.", "id": product.id}


@router.get("/products/{product_id}")
def edit_product(request, product_id: int):
    """Karta produktu. Produkt z wariantami pokazuje tylko wartości wyliczone z wariantów (`summary`)."""
    product = _product(request, product_id)
    account = request.account
    group = services.default_price_group(account, product.catalog)
    props = _form_props(request, product) | {
        "images": _images_json(product),
        "activity": _activity_json(product),
        "reservationsEnabled": _reservations_enabled(account),
    }
    if product.has_variants:
        variants = list(product.variants.all())
        ids = [v.id for v in variants]
        warehouses = list(services.warehouses(account, product.catalog))
        levels = stock.stock_levels(account, ids)
        available = stock.available(account, ids)
        props["variants"] = [
            {
                "id": v.id,
                "name": v.name,
                "sku": v.sku,
                "ean": v.ean,
                "price": format_price(v.price_cents_in(group.id), group.currency),
                "available": available[v.id],
                "levels": {
                    str(w.id): {
                        "on_hand": getattr(levels.get(v.id, {}).get(w.id), "on_hand", 0),
                        "reserved": getattr(levels.get(v.id, {}).get(w.id), "reserved", 0),
                    }
                    for w in warehouses
                },
            }
            for v in variants
        ]
        props["warehouses"] = [{"id": w.id, "name": w.name} for w in warehouses]
        prices = [v.price_cents_in(group.id) for v in variants]
    else:
        props["stock"] = _stock_json(product)
        prices = [product.price_cents_in(group.id)]
    props["summary"] = {
        "available": stock.available(account, [product.id])[product.id],
        "price": price_range(prices, group.currency),
        "priceGroup": group.name,
    }
    return props


@router.patch("/products/{product_id}", response=MessageOut)
def update_product(request, product_id: int, payload: ProductIn):
    """Dane i ceny produktu oraz stan (`stock`: {warehouse_id: na stanie}) - zapisywane razem."""
    product = _product(request, product_id)
    card = payload.product.model_dump(exclude_unset=True)
    card.pop("catalog_id", None)  # katalogu istniejącego produktu nie zmieniamy
    _save(request, product, card, payload.stock)
    return message("Zapisano zmiany.")


@router.delete("/products/{product_id}", response=MessageOut)
def delete_product(request, product_id: int):
    product = _product(request, product_id)
    products.delete_products(request.account, [product.main_product.id])
    return message(f"Usunięto produkt „{product.name}”.")


@router.post("/products/{product_id}/duplicate", response=CreatedOut)
def duplicate_product(request, product_id: int):
    """Kopia jako szkic (bez stanu i historii) - frontend otwiera jej kartę."""
    product = _product(request, product_id)
    copy = products.duplicate_product(request.account, product.main_product.id)
    return {"message": "Utworzono kopię produktu. Sprawdź SKU i EAN, a potem uzupełnij stan.", "id": copy.id}


# --- Warianty -----------------------------------------------------------------------------------


@router.get("/products/{product_id}/variants/new")
def new_variant(request, product_id: int):
    """Ceny nowego wariantu podpowiadamy z ostatniego wariantu (pierwszy wariant - z cen produktu).
    Wszystkie pola z dziedziczeniem zaczynają puste - wariant bierze je z produktu głównego."""
    parent = _main_product(request, product_id)
    variants = list(parent.variants.all())
    return _variant_props(request, products.new_variant(parent), prices_from=variants[-1] if variants else parent)


@router.post("/products/{product_id}/variants", response=CreatedOut)
def create_variant(request, product_id: int, payload: VariantIn):
    parent = _main_product(request, product_id)
    variant = products.new_variant(parent)
    card = payload.variant.model_dump(exclude_unset=True)
    card.pop("catalog_id", None)
    _save(request, variant, card, None)
    return {"message": "Dodano wariant. Uzupełnij jego stan.", "id": variant.id}


@router.get("/variants/{variant_id}")
def edit_variant(request, variant_id: int):
    variant = _variant(request, variant_id)
    return _variant_props(request, variant) | {
        "images": _images_json(variant),
        "stock": _stock_json(variant),
        "activity": _activity_json(variant),
        "reservationsEnabled": _reservations_enabled(request.account),
        "siblings": [{"id": v.id, "name": v.name} for v in variant.parent.variants.all()],
    }


@router.patch("/variants/{variant_id}", response=MessageOut)
def update_variant(request, variant_id: int, payload: VariantIn):
    variant = _variant(request, variant_id)
    card = payload.variant.model_dump(exclude_unset=True)
    card.pop("catalog_id", None)
    _save(request, variant, card, payload.stock)
    return message("Zapisano wariant.")


@router.delete("/variants/{variant_id}", response=MessageOut)
def delete_variant(request, variant_id: int):
    variant = _variant(request, variant_id)
    with transaction.atomic():
        for image in variant.images.all():
            products.delete_image(image)
        variant.delete()
    return message(f"Usunięto wariant „{variant.name}”.")


# --- Zdjęcia ------------------------------------------------------------------------------------


@router.post("/products/{product_id}/images", response=MessageOut)
def add_images(request, product_id: int, images: File[list[UploadedFile]]):
    """Dodawanie zdjęć (kilka naraz). Zapisują się od razu, bez paska zapisu formularza."""
    product = get_object_or_404(Product.objects.prefetch_related("images"), account=request.account, pk=product_id)
    if not images:
        raise ActionError("Wybierz zdjęcia do dodania.")
    if len(images) > products.IMAGE_LIMIT - len(product.images.all()):
        raise ActionError(f"Produkt może mieć najwyżej {products.IMAGE_LIMIT} zdjęć.")
    errors = products.add_images(product, images)
    added = len(images) - len(errors)
    if added == 0:
        raise ActionError(" ".join(errors))
    if errors:
        return message(f"Dodano {added} z {len(images)}. {' '.join(errors)}")
    return message("Dodano zdjęcia.")


@router.patch("/images/{image_id}", response=MessageOut)
def move_image(request, image_id: int, payload: ImagePositionIn):
    """Nowe miejsce zdjęcia (0 = zdjęcie główne)."""
    products.move_image(_image(request, image_id), payload.position)
    return message("Zmieniono kolejność zdjęć.")


@router.delete("/images/{image_id}", response=MessageOut)
def delete_image(request, image_id: int):
    with transaction.atomic():
        products.delete_image(_image(request, image_id))
    return message("Usunięto zdjęcie.")


# --- Rezerwacje ---------------------------------------------------------------------------------


@router.post("/reservations/{reservation_id}/release", response=MessageOut)
def release_reservation(request, reservation_id: int):
    _active_reservation(request, reservation_id)
    stock.release_reservation(request.account, reservation_id)
    return message("Zwolniono rezerwację.")


@router.post("/reservations/{reservation_id}/fulfill", response=MessageOut)
def fulfill_reservation(request, reservation_id: int):
    _active_reservation(request, reservation_id)
    stock.fulfill_reservation(request.account, reservation_id, user=request.user)
    return message("Zrealizowano rezerwację.")


# --- Wyszukiwanie rekordów ----------------------------------------------------------------------


def _product(request, product_id):
    return get_object_or_404(
        Product.objects.select_related("catalog", "parent").prefetch_related(
            "prices", "variants__prices", "images", "parent__variants"
        ),
        account=request.account,
        pk=product_id,
    )


def _main_product(request, product_id):
    return get_object_or_404(
        Product.objects.main().select_related("catalog").prefetch_related("prices", "variants__prices"),
        account=request.account,
        pk=product_id,
    )


def _variant(request, variant_id):
    return get_object_or_404(
        Product.objects.filter(parent__isnull=False)
        .select_related("catalog", "parent__catalog")
        .prefetch_related("prices", "images", "parent__images", "parent__variants"),
        account=request.account,
        pk=variant_id,
    )


def _image(request, image_id):
    image = get_object_or_404(ProductImage.objects.select_related("product"), account=request.account, pk=image_id)
    return image


def _active_reservation(request, reservation_id):
    return get_object_or_404(Reservation, account=request.account, pk=reservation_id, status=Reservation.Status.ACTIVE)


def _catalog(request, catalog_id):
    """Wybrany katalog albo pierwszy katalog konta."""
    scope = services.catalogs(request.account)
    if catalog_id not in (None, ""):
        return get_object_or_404(scope, pk=catalog_id)
    return scope.first()


# --- Zapis --------------------------------------------------------------------------------------


def _save(request, product, card, stock_inputs):
    group_ids = list(services.price_groups(request.account, product.catalog).values_list("id", flat=True))
    stock_inputs = {k: v for k, v in (stock_inputs or {}).items()}
    products.save_product(
        request.account, product, card, stock_inputs=stock_inputs, price_group_ids=group_ids, user=request.user
    )


# --- Lista: widok, wyszukiwarka, wiersze --------------------------------------------------------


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


def _remember_view(request, catalog, search, warehouse, group):
    # „Wszystkie magazyny” zapisujemy jawnie, żeby nie przywrócić wcześniej wybranego magazynu.
    request.session[_view_key(request)] = {
        "catalog_id": catalog.id,
        "warehouse_id": warehouse.id if warehouse else ALL_WAREHOUSES,
        "price_group_id": group.id,
        "sort": search.sort,
        "dir": search.direction,
        "per": search.per,
    }


def _to_int(value):
    try:
        return int(value)
    except TypeError, ValueError:
        return None


def _build_search(request, catalog, params):
    warehouses = list(services.warehouses(request.account, catalog))
    # Kolumna i filtr „Stan”: łącznie (domyślnie) albo w wybranym magazynie.
    warehouse = next((w for w in warehouses if w.id == _to_int(params.get("warehouse_id"))), None)
    # Kolumna, sortowanie i filtr „Cena”: wybrana grupa cenowa katalogu (domyślnie - pierwsza grupa katalogu).
    groups = list(services.price_groups(request.account, catalog))
    group = next((g for g in groups if g.id == _to_int(params.get("price_group_id"))), None) or (
        groups[0] if groups else services.default_price_group(request.account)
    )
    search = ProductSearch(
        account=request.account,
        catalog=catalog,
        warehouse_ids=[warehouse.id] if warehouse else [w.id for w in warehouses],
        price_group=group,
        params=params,
    )
    return search, warehouse, warehouses, groups


def _products_json(request, records, warehouse, warehouses, group):
    variant_ids = [v.id for p in records for v in p.variants.all()]
    variant_stock = stock.available(request.account, variant_ids, warehouse_id=warehouse.id if warehouse else None)
    # Rezerwacje w tych samych magazynach co kolumna „Stan” (wybrany albo wszystkie z katalogu).
    reserved = {}
    for product_id, count in StockItem.objects.filter(
        account=request.account,
        product_id__in=[p.id for p in records] + variant_ids,
        warehouse_id__in=[warehouse.id] if warehouse else [w.id for w in warehouses],
    ).values_list("product_id", "reserved"):
        reserved[product_id] = reserved.get(product_id, 0) + count

    def price_input(product):
        return format_money_input(product.price_cents_in(group.id))

    rows = []
    for product in records:
        variants = list(product.variants.all())
        images = list(product.images.all())
        own_prices = [v.price_cents_in(group.id) for v in variants] if variants else [product.price_cents_in(group.id)]
        rows.append(
            {
                "id": product.id,
                "name": product.name,
                "sku": product.sku,
                "ean": product.ean,
                "status": product.status,
                "image": images[0].file.url if images else None,
                "price": price_range(own_prices, group.currency),
                "stock": product.stock_value,
                "sellable": not variants,
                "reserved": sum(reserved.get(v.id, 0) for v in variants) if variants else reserved.get(product.id, 0),
                "priceInput": None if variants else price_input(product),
                "variants": [
                    {
                        "id": v.id,
                        "name": v.name,
                        "sku": v.sku,
                        "ean": v.ean,
                        "price": price_range([v.price_cents_in(group.id)], group.currency),
                        "stock": variant_stock[v.id],
                        "sellable": True,
                        "reserved": reserved.get(v.id, 0),
                        "priceInput": price_input(v),
                    }
                    for v in variants
                ],
            }
        )
    return rows


def _products_word(count):
    if count == 1:
        return "produkt"
    if 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        return "produkty"
    return "produktów"


# --- Karta: bloki danych ------------------------------------------------------------------------


def _catalogs_json(request):
    return [{"id": c.id, "name": c.name} for c in services.catalogs(request.account)]


def _price_groups_json(account, catalog=None):
    return [
        {"id": g.id, "name": g.name, "currency": g.currency, "default": g.default}
        for g in services.price_groups(account, catalog)
    ]


def _price_inputs_json(account, product):
    """Ceny do pól formularza: {"price_group_id": "199,90"} - wszystkie grupy konta."""
    return {str(g.id): format_money_input(product.price_cents_in(g.id)) for g in services.price_groups(account)}


def _dimension_input(product, input_name):
    column, factor = DIMENSIONS[input_name]
    value = getattr(product, column)
    if value is None:
        return ""
    text = f"{value / factor:.3f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def _tax_rate_text(value):
    return "" if value is None else str(int(value))


def _card_json(request, product):
    """Pola karty. U wariantu pola z dziedziczeniem przychodzą jako null (= wartość z produktu głównego)."""
    variant = product.is_variant

    def own(value):
        return value if variant else (value or "")

    return {
        "id": product.id,
        "catalog_id": product.catalog_id,
        "name": product.name or "",
        "sku": product.sku or "",
        "ean": product.ean or "",
        "status": product.status,
        "parameters": product.parameters,
        "manufacturer": product.manufacturer or "",
        "category_id": str(product.category_id or ""),
        **{field: own(getattr(product, field)) for field in DESCRIPTIONS},
        "tax_rate": _tax_rate_text(product.tax_rate),
        **{name: _dimension_input(product, name) for name in DIMENSIONS},
        "prices": _price_inputs_json(request.account, product),
        "hasVariants": product.pk is not None and product.has_variants,
    }


def _inherited_json(parent):
    """Wartości produktu głównego, które wariant dziedziczy (podpowiedzi i podglądy na karcie wariantu)."""
    return {
        "tax_rate": _tax_rate_text(parent.tax_rate),
        "parameters": parent.parameters,
        "manufacturer": parent.manufacturer or "",
        "category_id": str(parent.category_id or ""),
        **{field: getattr(parent, field) or "" for field in DESCRIPTIONS},
        **{name: _dimension_input(parent, name) for name in DIMENSIONS},
        "images": _images_json(parent),
    }


def _categories_json(account, catalog=None):
    """Kategorie do wyboru: ogólne i katalogu `catalog` (bez - wszystkie, żeby nowy produkt mógł zmienić katalog)."""
    return [
        {"id": c.id, "path": path, "catalog_id": c.catalog_id}
        for c, path in services.categories_with_paths(account)
        if catalog is None or c.catalog_id is None or c.catalog_id == catalog.id
    ]


def _images_json(product):
    return [{"id": i.id, "url": i.file.url, "name": i.file.name.rsplit("/", 1)[-1]} for i in product.images.all()]


def _stock_json(product):
    """Stan produktu sprzedawalnego w magazynach katalogu."""
    items = {i.warehouse_id: i for i in StockItem.objects.filter(product=product)}
    return {
        "warehouses": [
            {
                "id": w.id,
                "name": w.name,
                "on_hand": items[w.id].on_hand if w.id in items else 0,
                "reserved": items[w.id].reserved if w.id in items else 0,
                "strict_control": w.strict_control,
            }
            for w in services.warehouses(product.account, product.catalog)
        ]
    }


def _activity_json(product):
    """Historia stanów i cen oraz aktywne rezerwacje produktu sprzedawalnego albo wszystkich wariantów produktu
    głównego (wtedy każdy wpis ma nazwę wariantu w `product`)."""
    members = list(product.variants.all()) if product.has_variants else [product]
    labels = {m.id: m.name for m in members} if product.has_variants else {}
    warehouses = dict(Warehouse.objects.filter(account_id=product.account_id).values_list("id", "name"))
    groups = {g.id: g for g in PriceGroup.objects.filter(account_id=product.account_id)}
    movements = list(Movement.objects.filter(product__in=members).order_by("-id")[:HISTORY_LIMIT])
    changes = list(PriceChange.objects.filter(product__in=members).order_by("-id")[:HISTORY_LIMIT])
    user_ids = {r.user_id for r in [*movements, *changes] if r.user_id}
    users = dict(get_user_model().objects.filter(pk__in=user_ids).values_list("id", "name"))

    return {
        "movements": [
            {
                "id": m.id,
                "product": labels.get(m.product_id),
                "quantity": m.quantity,
                "before": m.on_hand_before,
                "after": m.on_hand_after,
                "reason": REASON_LABELS[m.reason],
                "warehouse": warehouses.get(m.warehouse_id),
                "description": " · ".join(x for x in (m.holder_label, m.reference) if x) or None,
                "user": users.get(m.user_id),
                "created_at": m.created_at.isoformat(),
            }
            for m in movements
        ],
        "priceChanges": [
            {
                "id": c.id,
                "product": labels.get(c.product_id),
                "priceGroup": groups[c.price_group_id].name,
                "before": format_price(c.amount_cents_before, groups[c.price_group_id].currency),
                "after": format_price(c.amount_cents_after or 0, groups[c.price_group_id].currency),
                "direction": _price_direction(c),
                "user": users.get(c.user_id),
                "created_at": c.created_at.isoformat(),
            }
            for c in changes
        ],
        "reservations": [
            {
                "id": r.id,
                "product": labels.get(r.product_id),
                "quantity": r.quantity,
                "warehouse": warehouses.get(r.warehouse_id),
                "holder": r.holder_label or f"{r.holder_type} {r.holder_id}",
                "created_at": r.created_at.isoformat(),
            }
            for r in Reservation.objects.filter(product__in=members, status=Reservation.Status.ACTIVE).order_by("id")
        ],
        "limit": HISTORY_LIMIT,
    }


def _price_direction(change):
    """Ustawienie (wcześniej nie było ceny), podwyżka albo obniżka - także usunięcie ceny (do 0)."""
    before, after = change.amount_cents_before, change.amount_cents_after or 0
    if before is None:
        return "set"
    return "up" if after > before else "down"


def _reservations_enabled(account):
    """Czy któreś źródło zamówień rezerwuje towar (zakładka „Rezerwacje” na karcie)."""
    return any(s["enabled"] for s in services.source_settings(account).values())


def _form_props(request, product):
    account = request.account
    catalogs = list(services.catalogs(account).prefetch_related("price_groups"))
    return {
        "product": _card_json(request, product),
        "catalog": {"id": product.catalog.id, "name": product.catalog.name},
        "catalogs": [{"id": c.id, "name": c.name} for c in catalogs],
        "categories": _categories_json(account, product.catalog if product.pk else None),
        # Formularz pokazuje ceny tylko w grupach katalogu produktu (przy nowym - wybranego katalogu).
        "priceGroups": _price_groups_json(account),
        "catalogPriceGroups": {str(c.id): [g.id for g in c.price_groups.all()] for c in catalogs},
        "statuses": STATUS_LABELS,
        "taxRates": [str(r) for r in TAX_RATES],
    }


def _variant_props(request, variant, prices_from=None):
    account = request.account
    parent = variant.parent
    return {
        "variant": _card_json(request, variant) | {"prices": _price_inputs_json(account, prices_from or variant)},
        "parent": {"id": parent.id, "name": parent.name, "sku": parent.sku},
        "inherited": _inherited_json(parent),
        "catalog": {"id": parent.catalog.id, "name": parent.catalog.name},
        "categories": _categories_json(account, parent.catalog),
        "priceGroups": _price_groups_json(account, parent.catalog),
        "statuses": STATUS_LABELS,
        "taxRates": [str(r) for r in TAX_RATES],
    }
