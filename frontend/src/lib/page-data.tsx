import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { createContext, useContext, useState, type ComponentType } from "react"
import { useLocation, useParams, type Params } from "react-router"

import { api } from "@/lib/api"

// Dane ekranu z API - w Railsach były to propsy, które kontroler przekazywał przez `render inertia: …, props: {…}`.
// Klucz zapytania ["page", ścieżka] - po każdej akcji (useAction, router z @/lib/inertia) dane ekranów są pobierane
// ponownie.
export function usePageData<T>(path: string, { keepPrevious = false } = {}) {
  return useQuery({
    queryKey: ["page", path],
    queryFn: () => api.get<T>(path),
    placeholderData: keepPrevious ? keepPreviousData : undefined,
  })
}

// Adres API ekranu: stały ("/inventory/settings/catalogs") albo wyliczany z parametrów trasy i query
// ((params, search) => `/inventory/products/${params.id}`).
type PagePath = string | ((params: Params, search: string) => string)

type Options = {
  // Strona z formularzem: po każdym pobraniu danych (np. po zapisie) komponent montuje się od nowa,
  // więc formularz startuje z wartości z serwera - jak po przekierowaniu w Inertii.
  remount?: boolean
  // Lista: przy zmianie adresu (filtry, strona) zostają poprzednie dane, dopóki nie przyjdą nowe.
  keepPrevious?: boolean
}

// Czy dane ekranu są właśnie pobierane ponownie (np. lista po zmianie filtrów) - tabela przygasa.
const PageFetchingContext = createContext(false)
export const usePageFetching = () => useContext(PageFetchingContext)

// Strona z Railsów zostaje komponentem, który dostaje propsy; to opakowanie dociąga je z API.
//   export default withPageData<Props>("/inventory/settings/catalogs", InventorySettingsCatalogs)
//   export default withPageData<Props>((params) => `/inventory/products/${params.id}`, ProductEdit, { remount: true })
export function withPageData<P extends object>(path: PagePath, Page: ComponentType<P>, options: Options = {}) {
  function PageWithData() {
    const [mountedAt] = useState(Date.now)
    const params = useParams()
    const { search } = useLocation()
    const { data, error, dataUpdatedAt, isFetching, isPlaceholderData } = usePageData<P>(
      typeof path === "string" ? path : path(params, search),
      options,
    )
    if (error) return <p className="text-destructive text-sm">Nie udało się wczytać danych: {error.message}</p>
    if (!data) return null
    // Strona z formularzem nie startuje z danych z cache sprzed wejścia - po ich odświeżeniu formularz zamontowałby się
    // od nowa i zgubił wpisane zmiany. Czekamy na świeże dane.
    if (options.remount && isFetching && dataUpdatedAt < mountedAt) return null
    return (
      <PageFetchingContext value={isFetching && isPlaceholderData}>
        <Page key={options.remount ? dataUpdatedAt : undefined} {...data} />
      </PageFetchingContext>
    )
  }
  PageWithData.displayName = `withPageData(${Page.displayName ?? Page.name})`
  return PageWithData
}
