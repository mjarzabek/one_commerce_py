// Klient API Django Ninja. Zastępuje to, co w Railsach robiła Inertia (router.post, useForm itd.).
//
//   const product = await api.get<Product>("/inventory/products/1")
//   await api.post("/auth/login", { email_address, password })
//
// - sesja leci w ciasteczku `sessionid` (ta sama domena dzięki proxy Vite),
// - przy POST/PUT/PATCH/DELETE dokładamy nagłówek X-CSRFToken z ciasteczka `csrftoken`,
// - błąd 422 niesie błędy pól: { errors: { email_address: ["…"] } } - patrz core/errors.py w backendzie.

export type FormErrors = Record<string, string[]>

export class ApiError extends Error {
  status: number
  errors: FormErrors

  constructor(status: number, message: string, errors: FormErrors = {}) {
    super(message)
    this.status = status
    this.errors = errors
  }
}

const BASE = "/api"
const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"])

function readCookie(name: string) {
  return document.cookie
    .split("; ")
    .find((row) => row.startsWith(`${name}=`))
    ?.split("=")[1]
}

// Ciasteczko CSRF ustawia backend przy GET /api/auth/csrf - pobieramy je raz, gdy go brakuje.
async function csrfToken() {
  let token = readCookie("csrftoken")
  if (!token) {
    await fetch(`${BASE}/auth/csrf`, { credentials: "same-origin" })
    token = readCookie("csrftoken")
  }
  return token ?? ""
}

async function request<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" }
  // FormData (np. zdjęcia) - przeglądarka sama ustawia Content-Type z granicą multipart.
  const isForm = body instanceof FormData
  if (body !== undefined && !isForm) headers["Content-Type"] = "application/json"
  if (UNSAFE.has(method)) headers["X-CSRFToken"] = await csrfToken()

  const response = await fetch(`${BASE}${path}`, {
    method,
    headers,
    credentials: "same-origin",
    signal,
    body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
  })

  if (response.status === 204) return undefined as T

  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const message =
      response.status === 429
        ? "Zbyt wiele prób. Spróbuj ponownie za kilka minut."
        : (data?.detail ?? data?.error?.message ?? `Błąd serwera (${response.status})`)
    throw new ApiError(response.status, typeof message === "string" ? message : "Nieprawidłowe dane", data?.errors)
  }
  return data as T
}

export const api = {
  get: <T>(path: string, options: { signal?: AbortSignal } = {}) => request<T>("GET", path, undefined, options.signal),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, body),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, body),
  delete: <T>(path: string) => request<T>("DELETE", path),
}

// Błędy pól z wyjątku mutacji (useMutation) - pusty obiekt, gdy to nie błąd walidacji.
export function formErrors(error: unknown): FormErrors {
  return error instanceof ApiError ? error.errors : {}
}
