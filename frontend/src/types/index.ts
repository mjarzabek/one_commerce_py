export type ModuleKey = "live" | "multichannel" | "chat"

// Zakładki, do których osoba może mieć dostęp (Membership::SECTIONS).
export type SectionKey = "orders" | "orders_settings" | "inventory" | "inventory_settings" | ModuleKey

export type FlashData = {
  notice?: string
  warning?: string
  alert?: string
}

export type CurrentUser = {
  id: number
  name: string
  email_address: string
  initials: string
}

export type SharedProps = {
  app: { name: string }
  auth?: { user: CurrentUser }
  account?: { id: number; name: string } | null
  modules?: {
    enabled: ModuleKey[]
    ordersPanel: boolean
    bundle: "one" | null
  }
  // Właściciel ma wszystkie zakładki i zarządza osobami.
  permissions?: { owner: boolean; sections: SectionKey[] }
}
