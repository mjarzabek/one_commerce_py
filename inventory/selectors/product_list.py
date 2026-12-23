"""Lista produktów: wyszukiwarka z magazynem i grupą cenową widoku oraz wiersze tabeli."""

from .. import services, stock
from ..models import StockItem
from ..money import format_money_input, price_range
from ..search import ProductSearch


def build_search(account, catalog, params):
    warehouses = list(services.warehouses(account, catalog))
    # Kolumna i filtr „Stan”: łącznie (domyślnie) albo w wybranym magazynie.
    warehouse = next((w for w in warehouses if w.id == _to_int(params.get("warehouse_id"))), None)
    # Kolumna, sortowanie i filtr „Cena”: wybrana grupa cenowa katalogu (domyślnie - pierwsza grupa katalogu).
    groups = list(services.price_groups(account, catalog))
    group = next((g for g in groups if g.id == _to_int(params.get("price_group_id"))), None) or (
        groups[0] if groups else services.default_price_group(account)
    )
    search = ProductSearch(
        account=account,
        catalog=catalog,
        warehouse_ids=[warehouse.id] if warehouse else [w.id for w in warehouses],
        price_group=group,
        params=params,
    )
    return search, warehouse, warehouses, groups


def product_rows(account, records, warehouse, warehouses, group):
    variant_ids = [v.id for p in records for v in p.variants.all()]
    variant_stock = stock.available(account, variant_ids, warehouse_id=warehouse.id if warehouse else None)
    # Rezerwacje w tych samych magazynach co kolumna „Stan” (wybrany albo wszystkie z katalogu).
    reserved = {}
    for product_id, count in StockItem.objects.filter(
        account=account,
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


def _to_int(value):
    try:
        return int(value)
    except TypeError, ValueError:
        return None
