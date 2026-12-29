import type { components, operations } from "@/lib/api-schema"

// Typy z OpenAPI backendu (`npm run api:types`). Tu tylko nadajemy im krótsze nazwy.
type Schemas = components["schemas"]

export type Order = Schemas["OrderDetailOut"]
export type OrderRow = Schemas["OrderRowOut"]
export type OrderPage = Schemas["OrderPageOut"]
export type OrderItem = Schemas["ItemOut"]
export type StatusChange = Schemas["StatusChangeOut"]
export type StockState = NonNullable<Order["stock_state"]>
export type Address = Schemas["AddressOut"]
export type ProductHit = Schemas["ProductHitOut"]
export type Neighbors = Schemas["NeighborsOut"]
export type OrderFilters = Schemas["OrderFilters"]
export type OrderPageQuery = NonNullable<operations["orders_api_orders_list_orders"]["parameters"]["query"]>

export type NotesInput = Schemas["NotesIn"]
export type PaymentInput = Schemas["PaymentIn"]
export type ShippingInput = Schemas["ShippingIn"]
export type AddressInput = Schemas["AddressIn"]
export type CustomerInput = Schemas["CustomerIn"]
export type FieldsInput = Schemas["FieldsIn"]
export type ItemCreateInput = Schemas["ItemCreateIn"]
export type ItemUpdateInput = Schemas["ItemUpdateIn"]
export type BulkStatusInput = Schemas["BulkStatusIn"]

// Pola płatności - wspólne dla wiersza listy i karty.
export type PaymentInfo = Pick<
  OrderRow,
  "payment_status" | "payment_method" | "cod_pending" | "paid" | "overpaid" | "total" | "currency"
>

export type OrderStatus = Schemas["StatusNodeOut"]
export type StatusColor = OrderStatus["color"]
export type StatusGroup = Schemas["StatusGroupOut"]
export type StatusTree = Schemas["StatusTreeOut"]

export type CustomFieldDefinition = Schemas["CustomFieldOut"]
export type CustomFieldRow = Schemas["CustomFieldRowOut"]
export type CustomFieldKind = CustomFieldDefinition["kind"]

export const ordersWord = ["zamówienie", "zamówienia", "zamówień"] as const
