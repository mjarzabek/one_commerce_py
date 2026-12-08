import { useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { useNavigate } from "react-router"
import { toast } from "sonner"

import { api, ApiError, type FormErrors } from "@/lib/api"
import { ME_KEY } from "@/lib/session"

type Method = "post" | "put" | "patch" | "delete"

type Options = {
  // Ekran po sukcesie (Rails: `redirect_to`) - przejście przed odświeżeniem danych.
  redirect?: string
  onSuccess?: () => void
  onError?: (error: unknown) => void
  onFinish?: () => void
}

// Akcja na serwerze (zapis, usunięcie, przełącznik) - zastępuje `router.patch(…)` / `form.submit(…)` z Inertii:
//   - sukces: zielony toast z `message` z odpowiedzi i ponowne pobranie danych ekranów,
//   - 422: błędy pól w `errors` (do wyświetlenia pod polami formularza),
//   - inny błąd (np. 409 „nie można usunąć…”): czerwony toast z komunikatem z serwera.
export function useAction() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [processing, setProcessing] = useState(false)
  const [errors, setErrors] = useState<FormErrors>({})

  const run = async (method: Method, url: string, data?: unknown, options: Options = {}) => {
    setProcessing(true)
    setErrors({})
    try {
      const result = method === "delete" ? await api.delete<{ message?: string }>(url) : await api[method]<{ message?: string }>(url, data)
      if (result?.message) toast.success(result.message)
      const refresh = queryClient.invalidateQueries({ predicate: (query) => query.queryKey[0] !== ME_KEY[0] })
      if (options.redirect) navigate(options.redirect)
      else await refresh
      options.onSuccess?.()
    } catch (error) {
      if (error instanceof ApiError && error.status === 422) setErrors(error.errors)
      else toast.error(error instanceof Error ? error.message : "Coś poszło nie tak", { duration: Infinity, closeButton: true })
      options.onError?.(error)
    } finally {
      setProcessing(false)
      options.onFinish?.()
    }
  }

  return { run, processing, errors, clearErrors: () => setErrors({}) }
}
