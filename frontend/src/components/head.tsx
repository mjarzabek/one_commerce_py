import { useMe } from "@/lib/session"

const DEFAULT_APP_NAME = "One Commerce"

// Tytuł karty przeglądarki (Inertia: <Head title="…" />). React 19 sam przenosi <title> do <head>.
export function Head({ title }: { title?: string }) {
  const appName = useMe().data?.app.name ?? DEFAULT_APP_NAME
  return <title>{title ? `${title} · ${appName}` : appName}</title>
}
