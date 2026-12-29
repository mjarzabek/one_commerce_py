import type { Crumb } from "@/components/page-bar"
import type { components } from "@/lib/api-schema"
import { plural } from "@/lib/plural"

// Typy z OpenAPI backendu (`npm run api:types`). Tu tylko nadajemy im krótsze nazwy.
type Schemas = components["schemas"]

export type CatalogOption = Schemas["Option"]
export type PriceGroup = Schemas["FormPriceGroup"]
export type CategoryOption = Schemas["CategoryOption"]
export type ProductStatus = ProductFields["status"]

export type ProductFields = Schemas["CardOut"]
export type InheritedFields = Schemas["InheritedOut"]
export type ProductParameter = Schemas["ParameterOut"]
export type ProductForm = Schemas["ProductFormOut"]
export type ProductCard = Schemas["ProductCardOut"]
export type VariantForm = Schemas["VariantFormOut"]
export type VariantCard = Schemas["VariantCardOut"]
export type CardInput = Schemas["CardIn"] & Pick<Schemas["ProductCreateIn"], "catalog_id">

export type ProductImage = Schemas["ImageOut"]
export type ImagesAdded = Schemas["ImagesAddedOut"]
export type ProductStock = Schemas["StockOut"]
export type StockWarehouse = Schemas["StockWarehouse"]
export type ProductActivity = Schemas["ActivityOut"]
export type MovementReasonKey = Schemas["MovementOut"]["reason"]

export type ProductList = Schemas["ProductListOut"]
export type ProductRow = Schemas["ProductRowOut"]
export type VariantRow = Schemas["VariantRowOut"]
export type BulkInput = Schemas["BulkIn"]

export type CatalogRow = Schemas["CatalogRow"]
export type WarehouseRow = Schemas["WarehouseRow"]
export type PriceGroupRow = Schemas["PriceGroupRow"]
export type CategoryRow = Schemas["CategoryRow"]
export type SourceKey = Schemas["SourceIn"]["source"]

// Pola cen formularza: { price_group_id: "99.90" }.
export type PriceInputs = Record<string, string>

// Pola „Na stanie” formularza karty: { warehouse_id: "5" } (tylko magazyny bez ścisłej kontroli).
export type StockInputs = Record<string, string>

export type FormErrors = Record<string, string[] | string | undefined>

export const errorText = (errors: FormErrors, key: string) => {
  const value = errors[key]
  return Array.isArray(value) ? value.join(" ") : value
}

export const variantsWord = (count: number) => plural(count, ["wariant", "warianty", "wariantów"])
export const productsWord = (count: number) => plural(count, ["produkt", "produkty", "produktów"])

export const formatDate = (iso: string) => new Date(iso).toLocaleString("pl-PL", { dateStyle: "short", timeStyle: "short" })

// Stan z pól formularza: { warehouse_id: "na stanie" } dla magazynów bez ścisłej kontroli.
export const stockInputs = (stock: ProductStock | null): StockInputs =>
  Object.fromEntries((stock?.warehouses ?? []).filter((w) => !w.strict_control).map((w) => [String(w.id), String(w.on_hand)]))

// Początek okruszków ekranów produktu: „Produkty” (link wraca do listy w katalogu produktu). Katalogu nie pokazujemy.
export const catalogCrumbs = (catalog: CatalogOption): Crumb[] => [{ label: "Produkty", href: `/inventory?catalog_id=${catalog.id}` }]
