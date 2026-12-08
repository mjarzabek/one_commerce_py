import { useSearchParams } from "react-router"

// Aktywna zakładka trzymana w adresie (?tab=…) - odświeżenie, „wstecz” i linki ją zachowują.
export function useTabParam<T extends string>(tabs: readonly T[], fallback: T): [T, (tab: T) => void] {
  const [searchParams, setSearchParams] = useSearchParams()
  const fromUrl = searchParams.get("tab") as T | null
  const tab = fromUrl && tabs.includes(fromUrl) ? fromUrl : fallback

  const change = (next: T) => {
    setSearchParams(
      (current) => {
        const params = new URLSearchParams(current)
        if (next === fallback) params.delete("tab")
        else params.set("tab", next)
        return params
      },
      { replace: true },
    )
  }

  return [tab, change]
}
