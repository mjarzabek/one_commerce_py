import { Link as RouterLink, useLocation, type LinkProps } from "react-router"

// Link z propsem `href` (jak w Inertii), żeby komponenty przeniesione z Railsów działały bez zmian.
// Pod spodem to Link z React Routera - nawigacja bez przeładowania strony.
export function Link({ href, ...props }: Omit<LinkProps, "to"> & { href: string }) {
  return <RouterLink to={href} {...props} />
}

// Bieżący adres ze ścieżką i query, np. "/orders?page=2" (Inertia: `usePage().url`).
export function useUrl() {
  const { pathname, search } = useLocation()
  return pathname + search
}
