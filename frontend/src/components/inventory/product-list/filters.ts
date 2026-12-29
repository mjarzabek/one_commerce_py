import type { FilterSchema } from "@/components/data-table/types"
import { PRODUCT_STATUS_LABELS } from "@/components/inventory/labels"
import { toOptions } from "@/lib/options"

// Filtry listy produktów. `params` to nazwy pól ProductFilters w API.
export const productFilterSchema = (currency: string): FilterSchema[] => [
  { key: "sku", label: "SKU", type: "text", params: ["sku"] },
  { key: "ean", label: "EAN", type: "text", params: ["ean"] },
  { key: "price", label: "Cena", type: "money_range", params: ["price_min", "price_max"], unit: currency },
  { key: "stock", label: "Stan", type: "range", params: ["stock_min", "stock_max"], unit: "szt." },
  { key: "status", label: "Status", type: "select", params: ["status"], options: toOptions(PRODUCT_STATUS_LABELS) },
  { key: "kind", label: "Typ", type: "select", params: ["kind"], options: toOptions({ simple: "Prosty", variants: "Z wariantami" }) },
]
