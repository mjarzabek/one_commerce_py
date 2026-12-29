import { LayersIcon, MessagesSquareIcon, PackageIcon, RadioIcon, ShirtIcon, type LucideIcon } from "lucide-react"

import type { ModuleKey, SectionKey } from "@/types"

export type ModuleInfo = {
  key: ModuleKey | "orders"
  name: string
  href: string
  icon: LucideIcon
  tagline: string
  features: string[]
}

// Opis modułów w jednym miejscu: menu, pulpit i ekrany „Dokup”.
export const MODULES: Record<ModuleKey, ModuleInfo> = {
  live: {
    key: "live",
    name: "Live",
    href: "/live",
    icon: RadioIcon,
    tagline: "Sprzedaż na transmisjach Facebook i Instagram.",
    features: [
      "Kody produktów w komentarzach i automatyczne rezerwacje",
      "Kolejka chętnych, gdy zabraknie towaru",
      "Wiadomość z linkiem do koszyka i płatność Przelewy24",
      "Panel prowadzącego w czasie rzeczywistym",
    ],
  },
  multichannel: {
    key: "multichannel",
    name: "MultiChannel",
    href: "/multichannel",
    icon: LayersIcon,
    tagline: "Zamówienia i stany z marketplace'ów i sklepów internetowych.",
    features: [
      "Import zamówień z Allegro, WooCommerce, Shopify i PrestaShop",
      "Synchronizacja stanów magazynowych między kanałami",
      "Statusy i numery przesyłek odsyłane do kanałów",
      "Automatyzacje zależne od kanału",
    ],
  },
  chat: {
    key: "chat",
    name: "Chat",
    href: "/chat",
    icon: MessagesSquareIcon,
    tagline: "Wspólna skrzynka wiadomości od klientów.",
    features: [
      "Wiadomości i dyskusje Allegro",
      "Messenger, Instagram i e-mail w jednym miejscu",
      "Przypisania do konsultantów, tagi i szablony odpowiedzi",
      "Podgląd zamówień kupującego obok rozmowy",
    ],
  },
}

export const ORDERS_PANEL: ModuleInfo = {
  key: "orders",
  name: "Zamówienia",
  href: "/orders",
  icon: PackageIcon,
  tagline: "Panel obsługi zamówień - w cenie modułu Live lub MultiChannel.",
  features: [
    "Zamówienia ze wszystkich źródeł na jednej liście",
    "Masowe etykiety InPost i faktury (Fakturownia, KSeF)",
    "Statusy i automatyczne akcje",
  ],
}

// `items` - podpozycje rozwijane w menu; `match` zawęża, które adresy podświetlają podpozycję (domyślnie `href` i podstrony).
// `section` - zakładka, do której osoba musi mieć dostęp (pozycja bez podpozycji albo podpozycja).
export type NavSubLink = { name: string; href: string; section: SectionKey; match?: (url: string) => boolean }
export type NavLink = Pick<ModuleInfo, "name" | "href" | "icon"> & { section?: SectionKey; items?: NavSubLink[] }

// Ekrany Core dostępne razem z panelem zamówień (Live lub MultiChannel).
export const CORE_NAV: NavLink[] = [
  {
    ...ORDERS_PANEL,
    items: [
      { name: "Lista zamówień", href: "/orders", section: "orders", match: (url) => !url.startsWith("/orders/settings") },
      { name: "Ustawienia", href: "/orders/settings", section: "orders_settings" },
    ],
  },
  {
    name: "Produkty",
    href: "/inventory",
    icon: ShirtIcon,
    items: [
      { name: "Lista produktów", href: "/inventory", section: "inventory", match: (url) => !url.startsWith("/inventory/settings") },
      { name: "Ustawienia", href: "/inventory/settings", section: "inventory_settings" },
    ],
  },
]

export const MODULE_ORDER: ModuleKey[] = ["live", "multichannel", "chat"]

// Pozycja menu z podpozycjami dostępnymi dla osoby (rodzic prowadzi do pierwszej z nich); null - brak dostępu.
export function allowedNav(item: NavLink, sections: SectionKey[]): NavLink | null {
  if (!item.items) return !item.section || sections.includes(item.section) ? item : null
  const items = item.items.filter((sub) => sections.includes(sub.section))
  if (items.length === 0) return null
  return { ...item, href: items[0].href, items: items.length > 1 ? items : undefined }
}

// Zakładki w uprawnieniach osoby (Ustawienia › Użytkownicy).
export const SECTION_LABELS: Record<SectionKey, string> = {
  orders: "Zamówienia",
  orders_settings: "Ustawienia zamówień",
  inventory: "Produkty",
  inventory_settings: "Ustawienia produktów",
  live: "Live",
  multichannel: "MultiChannel",
  chat: "Chat",
}
