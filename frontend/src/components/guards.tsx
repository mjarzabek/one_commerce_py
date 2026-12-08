import type { ReactNode } from "react"
import { Navigate, Outlet, useLocation } from "react-router"

import { SessionContext, useMe, useShared } from "@/lib/session"
import Forbidden from "@/pages/core/forbidden"
import ModuleLocked from "@/pages/core/module_locked"
import type { ModuleKey, SectionKey } from "@/types"

// Część panelu tylko dla zalogowanych (Rails: `before_action :require_authentication`).
// Niezalogowanego przekierowuje na /login?next=<bieżący adres>.
export function RequireAuth() {
  const { data: me, isPending, error } = useMe()
  const location = useLocation()

  if (isPending) return null
  if (error) return <ServerDown />
  if (!me) {
    const next = encodeURIComponent(location.pathname + location.search)
    return <Navigate to={`/login?next=${next}`} replace />
  }
  return (
    <SessionContext value={me}>
      <Outlet />
    </SessionContext>
  )
}

// Ekran dostępny przy module / panelu zamówień i zakładce w uprawnieniach osoby
// (Rails: `requires_module :live` + `requires_section :orders`).
// Backend i tak sprawdza to samo w każdym endpoincie - tu chodzi o czytelny ekran zamiast błędu.
export function RequireAccess({
  module,
  section,
  owner,
  children,
}: {
  module?: ModuleKey | "orders"
  section?: SectionKey
  owner?: boolean
  children?: ReactNode
}) {
  const { modules, permissions } = useShared()

  if (module === "orders" && !modules.ordersPanel) return <ModuleLocked module="orders" />
  if (module && module !== "orders" && !modules.enabled.includes(module)) return <ModuleLocked module={module} />
  if (section && !permissions.sections.includes(section)) return <Forbidden />
  if (owner && !permissions.owner) return <Forbidden />
  return children ?? <Outlet />
}

function ServerDown() {
  return (
    <div className="text-muted-foreground flex min-h-svh items-center justify-center p-6 text-sm">
      Nie udało się połączyć z serwerem. Sprawdź, czy backend działa (uv run manage.py runserver).
    </div>
  )
}
