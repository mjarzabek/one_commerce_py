import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { createContext, useContext } from "react"

import { api, ApiError } from "@/lib/api"
import type { SharedProps } from "@/types"

// Dane zalogowanego użytkownika, konta, modułów i uprawnień (GET /api/auth/me).
// W Railsach były to wspólne propsy Inertii (`inertia_share`) dostępne przez `usePage().props`.
export type Me = Required<SharedProps>

export const ME_KEY = ["me"] as const

// null = niezalogowany (401). Inne błędy (np. serwer nie działa) zostają błędami.
async function fetchMe(): Promise<Me | null> {
  try {
    return await api.get<Me>("/auth/me")
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null
    throw error
  }
}

export function useMe() {
  return useQuery({ queryKey: ME_KEY, queryFn: fetchMe, staleTime: Infinity })
}

// <RequireAuth> wkłada tu dane sesji; komponenty panelu czytają je przez useShared().
// Dzięki temu po wylogowaniu tylko <RequireAuth> reaguje na brak sesji (przekierowaniem),
// a reszta panelu nie renderuje się z pustymi danymi.
export const SessionContext = createContext<Me | null>(null)

// Odpowiednik `usePage().props` - działa w zalogowanej części aplikacji (pod <RequireAuth>).
export function useShared(): Me {
  const me = useContext(SessionContext)
  if (!me) throw new Error("useShared() użyte poza <RequireAuth>")
  return me
}

export function useLogin() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (credentials: { email_address: string; password: string }) => api.post<Me>("/auth/login", credentials),
    onSuccess: (me) => queryClient.setQueryData(ME_KEY, me),
  })
}

export function useLogout() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: () => api.post<void>("/auth/logout"),
    // Czyścimy cały cache - kolejny użytkownik nie może zobaczyć danych poprzedniego.
    // Brak sesji w /me sprawi, że <RequireAuth> przekieruje na /login.
    onSuccess: () => {
      queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== ME_KEY[0] })
      queryClient.setQueryData(ME_KEY, null)
    },
  })
}
