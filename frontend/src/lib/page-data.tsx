import { useQuery } from "@tanstack/react-query"
import type { ComponentType } from "react"

import { api } from "@/lib/api"

// Dane ekranu z API - w Railsach były to propsy, które kontroler przekazywał przez `render inertia: …, props: {…}`.
// Klucz zapytania ["page", ścieżka] - po każdej akcji (useAction) dane ekranów są pobierane ponownie.
export function usePageData<T>(path: string) {
  return useQuery({ queryKey: ["page", path], queryFn: () => api.get<T>(path) })
}

// Strona z Railsów zostaje komponentem, który dostaje propsy; to opakowanie dociąga je z API.
//   export default withPageData<Props>("/inventory/settings/catalogs", InventorySettingsCatalogs)
export function withPageData<P extends object>(path: string, Page: ComponentType<P>) {
  function PageWithData() {
    const { data, error } = usePageData<P>(path)
    if (error) return <p className="text-destructive text-sm">Nie udało się wczytać danych: {error.message}</p>
    if (!data) return null
    return <Page {...data} />
  }
  PageWithData.displayName = `withPageData(${Page.displayName ?? Page.name})`
  return PageWithData
}
