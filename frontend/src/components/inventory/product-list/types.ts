import type { ProductList, ProductRow, VariantRow } from "@/components/inventory/types"

// Wiersz tabeli: produkt albo (jako wiersz podrzędny) jego wariant - pola produktu są wtedy puste.
// `stock` - dostępne sztuki, `reserved` - rezerwacje (w magazynach kolumny „Stan”).
// `sellable` - produkt prosty albo wariant: cenę i stan można zmienić z listy.
export type ListRow = VariantRow & Partial<Pick<ProductRow, "status" | "image" | "variants">>

export type Warehouse = ProductList["warehouses"][number]
