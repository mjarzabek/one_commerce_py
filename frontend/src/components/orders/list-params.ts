import type { FilterSchema, FilterValues } from "@/components/data-table/types"
import { PAYMENT_STATUS_LABELS, SOURCE_LABELS } from "@/components/orders/labels"
import type { OrderFilters, OrderPageQuery } from "@/components/orders/types"
import { parseMoney } from "@/lib/money"
import { toOptions } from "@/lib/options"

// Stan listy zamówień żyje w adresie przeglądarki. Tu czytamy go i zamieniamy na parametry API.

const SORTS = ["placed_at", "number", "customer", "total"] as const
const PER_PAGE = [25, 50, 100]
const VIEW_STORAGE_KEY = "orders-view"

type Sort = (typeof SORTS)[number]
export type OrdersView = { q: string; status: number | null; group: number | null; sort: Sort; dir: "asc" | "desc"; per: number }

const PAYMENT_LABELS = { ...PAYMENT_STATUS_LABELS, cod: "Za pobraniem" }

export const orderFilterSchema = (shippingMethods: string[]): FilterSchema[] => [
  { key: "source", label: "Źródło", type: "select", params: ["source"], options: toOptions(SOURCE_LABELS) },
  { key: "payment", label: "Płatność", type: "select", params: ["payment"], options: toOptions(PAYMENT_LABELS) },
  { key: "shipping", label: "Dostawa", type: "select", params: ["shipping"], options: shippingMethods.map((value) => ({ value, label: value })) },
  { key: "total", label: "Wartość", type: "money_range", params: ["total_min", "total_max"], unit: "PLN" },
]

const positiveInt = (raw: string | null) => (raw && /^\d{1,9}$/.test(raw) ? Number(raw) || null : null)
const oneOf = <T extends string>(raw: string | null | undefined, allowed: readonly T[]) => allowed.find((value) => value === raw)

// Sortowanie i liczba na stronę zapamiętane w tej przeglądarce - używane, gdy nie ma ich w adresie.
function savedView(): Partial<Record<"sort" | "dir" | "per", string>> {
  try {
    return JSON.parse(window.localStorage.getItem(VIEW_STORAGE_KEY) ?? "{}") ?? {}
  } catch {
    return {}
  }
}

export function saveView({ sort, dir, per }: OrdersView) {
  try {
    window.localStorage.setItem(VIEW_STORAGE_KEY, JSON.stringify({ sort, dir, per: String(per) }))
  } catch {
    // brak dostępu do localStorage - widok zostaje tylko w adresie
  }
}

// Adres może być wpisany ręcznie albo stary, więc nieznane wartości pomijamy zamiast wysyłać je do API.
export function parseListParams(search: string) {
  const params = new URLSearchParams(search)
  const saved = savedView()
  const per = positiveInt(params.get("per") ?? saved.per ?? null)
  const status = positiveInt(params.get("status"))

  const view: OrdersView = {
    q: (params.get("q") ?? "").trim(),
    status,
    group: status ? null : positiveInt(params.get("group")),
    sort: oneOf(params.get("sort"), SORTS) ?? oneOf(saved.sort, SORTS) ?? "placed_at",
    dir: oneOf(params.get("dir"), ["asc", "desc"]) ?? oneOf(saved.dir, ["asc", "desc"]) ?? "desc",
    per: per && PER_PAGE.includes(per) ? per : 50,
  }

  const money = (key: string) => parseMoney(params.get(key) ?? "") ?? ""
  const source = oneOf(params.get("source"), Object.keys(SOURCE_LABELS) as (keyof typeof SOURCE_LABELS)[])
  const payment = oneOf(params.get("payment"), Object.keys(PAYMENT_LABELS) as (keyof typeof PAYMENT_LABELS)[])
  const filters = {
    source: source ?? "",
    payment: payment ?? "",
    shipping: params.get("shipping") ?? "",
    total_min: money("total_min"),
    total_max: money("total_max"),
  } satisfies FilterValues

  const apiFilters: OrderFilters = {
    q: view.q,
    status: view.status,
    group: view.group,
    source: source ?? null,
    payment: payment ?? null,
    shipping: filters.shipping || null,
    total_min: parseMoney(filters.total_min),
    total_max: parseMoney(filters.total_max),
  }
  const query: OrderPageQuery = { ...apiFilters, sort: view.sort, dir: view.dir, per: view.per, page: positiveInt(params.get("page")) ?? 1 }

  return { view, filters, apiFilters, query }
}
