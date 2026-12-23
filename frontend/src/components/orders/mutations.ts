import { useMutation, useQueryClient } from "@tanstack/react-query"
import { toast } from "sonner"

import { PAYMENT_STATUS_LABELS } from "@/components/orders/labels"
import { orderKeys } from "@/components/orders/queries"
import type {
  AddressInput,
  BulkStatusInput,
  CustomerInput,
  FieldsInput,
  ItemCreateInput,
  ItemUpdateInput,
  NotesInput,
  Order,
  OrderStatus,
  PaymentInput,
  ShippingInput,
} from "@/components/orders/types"
import { api, ApiError } from "@/lib/api"

// Błędy pól (422) pokazuje formularz, resztę - czerwony toast.
function toastError(error: Error) {
  if (error instanceof ApiError && error.status === 422 && Object.keys(error.errors).length > 0) return
  toast.error(error.message, { duration: Infinity, closeButton: true })
}

// Akcja na zamówieniu: API odsyła je po zmianie, więc karta aktualizuje się od razu z odpowiedzi.
// Reszta danych zamówień (lista, liczniki statusów, sposoby dostawy) jest pobierana ponownie.
function useOrderMutation<Input>(orderId: number, send: (input: Input) => Promise<Order>, success: (order: Order, input: Input) => string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: send,
    onSuccess: (order, input) => {
      queryClient.setQueryData(orderKeys.detail(orderId), order)
      toast.success(success(order, input))
      void queryClient.invalidateQueries({
        queryKey: orderKeys.all,
        predicate: ({ queryKey }) => queryKey[1] !== orderKeys.detail(orderId)[1],
      })
    },
    onError: toastError,
  })
}

const patchOrder =
  <Input>(orderId: number, path = "") =>
  (input: Input) =>
    api.patch<Order>(`/orders/${orderId}${path}`, input)

export const useUpdateNotes = (id: number) => useOrderMutation(id, patchOrder<NotesInput>(id), () => "Zapisano notatkę.")

export const useChangeStatus = (id: number) =>
  useOrderMutation(
    id,
    (status: OrderStatus) => api.patch<Order>(`/orders/${id}/status`, { status_id: status.id }),
    (order) => `Zmieniono status na „${order.status.name}”.`,
  )

export const useUpdatePayment = (id: number) =>
  useOrderMutation(
    id,
    patchOrder<PaymentInput>(id, "/payment"),
    (order) => `Zapisano płatność: ${PAYMENT_STATUS_LABELS[order.payment_status].toLowerCase()}.`,
  )

export const useUpdateShipping = (id: number) => useOrderMutation(id, patchOrder<ShippingInput>(id, "/shipping"), () => "Zapisano dostawę.")

const ADDRESS_SAVED: Record<AddressInput["kind"], string> = {
  shipping: "Zapisano adres dostawy.",
  billing: "Zapisano dane do faktury.",
  pickup: "Zapisano punkt odbioru.",
}

export const useUpdateAddress = (id: number) =>
  useOrderMutation(id, patchOrder<AddressInput>(id, "/address"), (_order, { kind }) => ADDRESS_SAVED[kind])

export const useUpdateCustomer = (id: number) => useOrderMutation(id, patchOrder<CustomerInput>(id, "/customer"), () => "Zapisano dane klienta.")

export const useUpdateFields = (id: number) => useOrderMutation(id, patchOrder<FieldsInput>(id, "/fields"), () => "Zapisano pola dodatkowe.")

export const useAddItem = (id: number) =>
  useOrderMutation(id, (input: ItemCreateInput) => api.post<Order>(`/orders/${id}/items`, input), () => "Dodano pozycję.")

export const useUpdateItem = (id: number, itemId: number) =>
  useOrderMutation(id, patchOrder<ItemUpdateInput>(id, `/items/${itemId}`), () => "Zapisano pozycję.")

export const useRemoveItem = (id: number) =>
  useOrderMutation(id, (itemId: number) => api.delete<Order>(`/orders/${id}/items/${itemId}`), () => "Usunięto pozycję.")

export function useBulkChangeStatus() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ status, target }: { status: OrderStatus; target: Omit<BulkStatusInput, "status_id"> }) =>
      api.post<{ updated: number }>("/orders/bulk/status", { status_id: status.id, ...target }),
    onSuccess: ({ updated }, { status }) => {
      toast.success(`Zmieniono status ${updated} ${updated === 1 ? "zamówienia" : "zamówień"} na „${status.name}”.`)
      void queryClient.invalidateQueries({ queryKey: orderKeys.all })
    },
    onError: toastError,
  })
}
