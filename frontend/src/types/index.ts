import type { components } from "@/lib/api-schema"

type Schemas = components["schemas"]

// Dane zalogowanego użytkownika, konta, modułów i uprawnień (GET /api/auth/me).
export type Me = Schemas["MeOut"]

export type ModuleKey = Me["modules"]["enabled"][number]

// Zakładki, do których osoba może mieć dostęp.
export type SectionKey = Me["permissions"]["sections"][number]
