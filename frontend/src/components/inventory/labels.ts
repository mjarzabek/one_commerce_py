import type { ProductStatus } from "@/components/inventory/types"

// Nazwy wartości z API. Typ Record pilnuje, żeby nowa wartość w backendzie dostała tu nazwę.

export const PRODUCT_STATUS_LABELS: Record<ProductStatus, string> = {
  draft: "Szkic",
  active: "Aktywny",
}

// Skąd pochodzi kategoria: ręczna albo z kanału (nowy kanał bez nazwy pokazujemy tak, jak przyszedł).
const CATEGORY_SOURCE_LABELS: Record<string, string> = { manual: "Ręczna", allegro: "Allegro" }

export const categorySourceLabel = (source: string) => CATEGORY_SOURCE_LABELS[source] ?? source
