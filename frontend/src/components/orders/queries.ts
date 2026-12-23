import { keepPreviousData, useQuery } from "@tanstack/react-query"

import type { CustomFieldDefinition, Neighbors, Order, OrderPage, OrderPageQuery, StatusTree } from "@/components/orders/types"
import { api } from "@/lib/api"

// Zapytania o zamówienia. Klucze zaczynają się od "orders"; zapis i odświeżanie - mutations.ts.

export const orderKeys = {
  all: ["orders"] as const,
  detail: (id: number) => ["orders", "detail", id] as const,
}

const toSearch = (query: object) =>
  new URLSearchParams(
    Object.entries(query)
      .filter(([, value]) => value != null && value !== "")
      .map(([key, value]) => [key, String(value)]),
  ).toString()

export const useOrders = (query: OrderPageQuery) =>
  useQuery({
    queryKey: ["orders", "list", query],
    queryFn: ({ signal }) => api.get<OrderPage>(`/orders?${toSearch(query)}`, { signal }),
    placeholderData: keepPreviousData,
  })

export const useOrder = (id: number) =>
  useQuery({ queryKey: orderKeys.detail(id), queryFn: ({ signal }) => api.get<Order>(`/orders/${id}`, { signal }) })

// `query` - lista, z której otwarto kartę (strona i liczba na stronę nie mają tu znaczenia).
export function useOrderNeighbors(id: number, { page: _page, per: _per, ...listing }: OrderPageQuery) {
  return useQuery({
    queryKey: ["orders", "neighbors", id, listing],
    queryFn: ({ signal }) => api.get<Neighbors>(`/orders/${id}/neighbors?${toSearch(listing)}`, { signal }),
  })
}

export const useOrderStatuses = () =>
  useQuery({ queryKey: ["orders", "statuses"], queryFn: () => api.get<StatusTree>("/orders/statuses") })

export const useShippingMethods = () =>
  useQuery({ queryKey: ["orders", "shipping-methods"], queryFn: () => api.get<string[]>("/orders/shipping-methods") })

export const useCustomFields = () =>
  useQuery({ queryKey: ["orders", "custom-fields"], queryFn: () => api.get<CustomFieldDefinition[]>("/orders/custom-fields") })
