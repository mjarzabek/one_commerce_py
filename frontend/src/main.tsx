import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import { RouterProvider } from "react-router"

import { ApiError } from "@/lib/api"
import { configureInertia } from "@/lib/inertia"
import { ME_KEY } from "@/lib/session"
import { router } from "@/router"
import "@/styles/app.css"

// Sesja wygasła w trakcie pracy (401 z dowolnego zapytania) - zerujemy /me, a <RequireAuth> przekieruje na logowanie.
function onApiError(error: Error) {
  if (error instanceof ApiError && error.status === 401) queryClient.setQueryData(ME_KEY, null)
}

const queryClient: QueryClient = new QueryClient({
  queryCache: new QueryCache({ onError: onApiError }),
  mutationCache: new MutationCache({ onError: onApiError }),
  defaultOptions: {
    queries: {
      // Błędów 4xx nie ponawiamy - to nie przypadek, tylko odpowiedź serwera.
      retry: (failureCount, error) => !(error instanceof ApiError && error.status < 500) && failureCount < 2,
      refetchOnWindowFocus: false,
    },
  },
})

configureInertia({ navigate: (to, options) => router.navigate(to, options), queryClient })

createRoot(document.getElementById("app")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
)
