import { useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { useNavigate } from "react-router"
import { toast } from "sonner"

import { api, ApiError, type FormErrors } from "@/lib/api"
import { ME_KEY } from "@/lib/session"

type Method = "post" | "put" | "patch" | "delete"

type Options<Result> = {
  // Zielony toast po sukcesie, np. "Zapisano." albo (status) => `Dodano status „${status.name}”.`
  success?: string | ((result: Result) => string)
  // Ekran po sukcesie: adres albo funkcja z odpowiedzi, np. (copy) => `/inventory/products/${copy.id}/edit`.
  redirect?: string | ((result: Result) => string)
  onSuccess?: (result: Result) => void
  onError?: (error: unknown) => void
  onFinish?: () => void
}

// Akcja na serwerze (zapis, usunięcie, przełącznik):
//   - sukces: zielony toast (`success`) i ponowne pobranie danych ekranów,
//   - 422: błędy pól w `errors` (do wyświetlenia pod polami formularza),
//   - inny błąd (np. 409 „nie można usunąć…”): czerwony toast z komunikatem z serwera.
export function useAction() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [processing, setProcessing] = useState(false)
  const [errors, setErrors] = useState<FormErrors>({})

  const run = async <Result = void>(method: Method, url: string, data?: unknown, options: Options<Result> = {}) => {
    const { success, redirect, onSuccess, onError, onFinish } = options
    setProcessing(true)
    setErrors({})
    try {
      const result = method === "delete" ? await api.delete<Result>(url) : await api[method]<Result>(url, data)
      if (success) toast.success(typeof success === "string" ? success : success(result))
      // Przy przejściu dane tylko oznaczamy jako nieaktualne - pobierze je nowy ekran. Obecny ekran mógłby pobierać
      // rekord, który właśnie usunięto.
      await queryClient.invalidateQueries({ predicate: (query) => query.queryKey[0] !== ME_KEY[0], refetchType: redirect ? "none" : "active" })
      if (redirect) void navigate(typeof redirect === "string" ? redirect : redirect(result))
      onSuccess?.(result)
    } catch (error) {
      if (error instanceof ApiError && error.status === 422) setErrors(error.errors)
      else toast.error(error instanceof Error ? error.message : "Coś poszło nie tak", { duration: Infinity, closeButton: true })
      onError?.(error)
    } finally {
      setProcessing(false)
      onFinish?.()
    }
  }

  return { run, processing, errors, clearErrors: () => setErrors({}) }
}
