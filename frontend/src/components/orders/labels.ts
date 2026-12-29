import type { CustomFieldKind, Order, StockState } from "@/components/orders/types"

// Nazwy wartości z API. Typ Record pilnuje, żeby nowa wartość w backendzie dostała tu nazwę.

export const SOURCE_LABELS: Record<Order["source"], string> = {
  live: "Live",
  multichannel: "E-commerce",
  manual: "Ręczne",
  api: "API",
}

export const PAYMENT_STATUS_LABELS: Record<Order["payment_status"], string> = {
  unpaid: "Nieopłacone",
  partial: "Częściowo",
  paid: "Opłacone",
  overpaid: "Nadpłata",
}

export const PAYMENT_METHOD_LABELS: Record<NonNullable<Order["payment_method"]>, string> = {
  transfer: "Przelew",
  online: "Płatność online",
  cod: "Za pobraniem",
  cash: "Gotówka",
}

export const STOCK_STATE_LABELS: Record<StockState, string> = {
  deducted: "Ściągnięty",
  returned: "Zwrócony",
  reserved: "Rezerwacja",
  cancelled: "Anulowany",
  none: "Bez rezerwacji",
}

export const FIELD_KIND_LABELS: Record<CustomFieldKind, string> = {
  text: "Tekst",
  number: "Liczba",
  select: "Lista",
  date: "Data",
  boolean: "Tak / nie",
}
