// Warstwa zgodności z Inertią: `router` i `useForm` o tym samym API co w @inertiajs/react, żeby komponenty
// przeniesione z Railsów działały prawie bez zmian.
//
// Różnica: w Railsach akcja kończyła się przekierowaniem i serwer od razu wysyłał nowe propsy. Tutaj:
//   - mutacja trafia do API pod tym samym adresem (prefiks /api dokłada api.ts),
//   - sukces: zielony toast z `message`, ponowne pobranie danych ekranów i `onSuccess(odpowiedź)` - stamtąd
//     można przejść na inny ekran (np. kartę nowego produktu, `id` z odpowiedzi),
//   - 422: błędy pól (`onError(errors)`, w useForm - `form.errors`),
//   - inny błąd (np. 409): czerwony toast z komunikatem serwera,
//   - GET (`router.get` / `router.visit`) to zwykła nawigacja React Routera.
import type { QueryClient } from "@tanstack/react-query"
import { useRef, useState } from "react"
import type { NavigateOptions, To } from "react-router"
import { toast } from "sonner"

import { api, ApiError } from "@/lib/api"
import { ME_KEY } from "@/lib/session"

export type Errors = Record<string, string>
export type ActionResult = { message?: string; id?: number; [key: string]: unknown }
type Method = "get" | "post" | "put" | "patch" | "delete"
type Data = Record<string, unknown> | FormData

export type VisitOptions = {
  method?: Method
  data?: Data
  replace?: boolean
  // Akceptowane dla zgodności - nawigacja w SPA i tak nie przewija ani nie gubi stanu.
  preserveScroll?: boolean
  preserveState?: boolean | "errors"
  forceFormData?: boolean
  // Ekran po sukcesie (Rails: `redirect_to`): adres albo funkcja z odpowiedzi, np. (r) => `/inventory/products/${r.id}/edit`.
  redirect?: string | ((result: ActionResult) => string)
  onStart?: (visit: object) => void
  onSuccess?: (result: ActionResult) => void
  onError?: (errors: Errors) => void
  onFinish?: (visit: object) => void
}

// main.tsx podłącza tu nawigację i cache zapytań (moduł nie może ich zaimportować - router importuje strony).
let navigate: (to: To, options?: NavigateOptions) => unknown = () => undefined
let queryClient: QueryClient | undefined

export function configureInertia(options: { navigate: typeof navigate; queryClient: QueryClient }) {
  navigate = options.navigate
  queryClient = options.queryClient
}

// Błędy 422 z API ({pole: ["komunikat"]}) w formacie Inertii ({pole: "komunikat"}).
const flatErrors = (errors: Record<string, string[]>): Errors =>
  Object.fromEntries(Object.entries(errors ?? {}).map(([key, messages]) => [key, messages.join(" ")]))

// Obiekt z plikami (np. { images: File[] }) jako multipart - jak `forceFormData` w Inertii.
function toFormData(data: Record<string, unknown>) {
  const form = new FormData()
  for (const [key, value] of Object.entries(data)) {
    for (const item of Array.isArray(value) ? value : [value]) {
      if (item != null) form.append(key, item instanceof Blob ? item : String(item))
    }
  }
  return form
}

const withQuery = (url: string, params?: Data) => {
  if (!params || params instanceof FormData) return url
  const query = new URLSearchParams(
    Object.entries(params)
      .filter(([, value]) => value !== "" && value != null)
      .map(([key, value]) => [key, String(value)]),
  ).toString()
  return query ? `${url}?${query}` : url
}

// Ponowne pobranie danych ekranów (bez /me) - odpowiednik nowych propsów po przekierowaniu.
export const refreshPages = () => queryClient?.invalidateQueries({ predicate: (query) => query.queryKey[0] !== ME_KEY[0] })

async function visit(url: string, options: VisitOptions = {}) {
  const { method = "get", data, replace, redirect, onStart, onSuccess, onError, onFinish } = options
  const token = {}
  onStart?.(token)

  if (method === "get") {
    navigate(withQuery(url, data), { replace })
    onFinish?.(token)
    return
  }

  try {
    const body = options.forceFormData && data && !(data instanceof FormData) ? toFormData(data) : data
    const result = (method === "delete" ? await api.delete<ActionResult>(url) : await api[method]<ActionResult>(url, body)) ?? {}
    if (result.message) toast.success(result.message)
    if (redirect) {
      // Najpierw przejście (np. z karty usuniętego produktu na listę), potem odświeżenie danych.
      navigate(typeof redirect === "string" ? redirect : redirect(result))
      void refreshPages()
    } else await refreshPages()
    onSuccess?.(result)
  } catch (error) {
    if (error instanceof ApiError && error.status === 422) onError?.(flatErrors(error.errors))
    else {
      toast.error(error instanceof Error ? error.message : "Coś poszło nie tak", { duration: Infinity, closeButton: true })
      onError?.({})
    }
  } finally {
    onFinish?.(token)
  }
}

export const router = {
  visit,
  get: (url: string, data?: Data, options: VisitOptions = {}) => visit(url, { ...options, method: "get", data }),
  post: (url: string, data?: Data, options: VisitOptions = {}) => visit(url, { ...options, method: "post", data }),
  put: (url: string, data?: Data, options: VisitOptions = {}) => visit(url, { ...options, method: "put", data }),
  patch: (url: string, data?: Data, options: VisitOptions = {}) => visit(url, { ...options, method: "patch", data }),
  delete: (url: string, options: VisitOptions = {}) => visit(url, { ...options, method: "delete" }),
  reload: () => refreshPages(),
}

// --- useForm ------------------------------------------------------------------------------------

type FormData_<T> = T extends object ? T : never

export function useForm<T extends object>(initial: T) {
  const [defaults, setDefaults] = useState<T>(initial)
  const [data, setDataState] = useState<T>(initial)
  const [errors, setErrors] = useState<Errors>({})
  const [processing, setProcessing] = useState(false)
  const transformer = useRef<(data: T) => object>((value) => value)

  function setData<K extends keyof T>(key: K, value: T[K]): void
  function setData(values: Partial<T> | ((previous: T) => T)): void
  function setData(keyOrValues: unknown, value?: unknown) {
    if (typeof keyOrValues === "function") setDataState(keyOrValues as (previous: T) => T)
    else if (typeof keyOrValues === "object" && keyOrValues !== null) setDataState((prev) => ({ ...prev, ...(keyOrValues as Partial<T>) }))
    else setDataState((prev) => ({ ...prev, [keyOrValues as keyof T]: value }))
  }

  const submit = (method: Exclude<Method, "get">, url: string, options: VisitOptions = {}) => {
    const payload = transformer.current(data) as Record<string, unknown>
    return visit(url, {
      ...options,
      method,
      data: payload,
      onStart: (token) => {
        setProcessing(true)
        options.onStart?.(token)
      },
      onSuccess: (result) => {
        setErrors({})
        options.onSuccess?.(result)
      },
      onError: (newErrors) => {
        setErrors(newErrors)
        options.onError?.(newErrors)
      },
      onFinish: (token) => {
        setProcessing(false)
        options.onFinish?.(token)
      },
    })
  }

  return {
    data,
    setData,
    errors,
    hasErrors: Object.keys(errors).length > 0,
    processing,
    isDirty: JSON.stringify(data) !== JSON.stringify(defaults),
    transform: (fn: (data: T) => object) => {
      transformer.current = fn
    },
    // Bez argumentów - wszystkie pola wracają do wartości początkowych; z nazwami - tylko te pola.
    reset: (...fields: (keyof T)[]) =>
      setDataState((prev) =>
        fields.length === 0 ? defaults : { ...prev, ...Object.fromEntries(fields.map((field) => [field, defaults[field]])) },
      ),
    // Bieżące dane stają się wartościami początkowymi (po zapisie formularz nie jest „zmieniony”).
    setDefaults: () => setDefaults(data),
    clearErrors: (...fields: string[]) =>
      setErrors((prev) => (fields.length === 0 ? {} : Object.fromEntries(Object.entries(prev).filter(([key]) => !fields.includes(key))))),
    setError: (key: string, message: string) => setErrors((prev) => ({ ...prev, [key]: message })),
    submit,
    post: (url: string, options?: VisitOptions) => submit("post", url, options),
    put: (url: string, options?: VisitOptions) => submit("put", url, options),
    patch: (url: string, options?: VisitOptions) => submit("patch", url, options),
    delete: (url: string, options?: VisitOptions) => submit("delete", url, options),
  }
}

export type InertiaForm<T extends object> = ReturnType<typeof useForm<FormData_<T>>>
