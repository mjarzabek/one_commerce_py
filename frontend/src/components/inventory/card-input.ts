import type { CardInput, ProductFields, ProductParameter, StockInputs } from "@/components/inventory/types"
import { parseMoney } from "@/lib/money"

// Zamiana karty z API na pola formularza (teksty) i z powrotem. Nieprawidłowy tekst wysyłamy bez zmian -
// błąd pola zgłasza serwer.

// Puste pole = brak ceny w grupie.
export const priceInput = (text: string) => (text.trim() === "" ? null : (parseMoney(text) ?? text))

// Puste pole to błąd, a nie zero: NaN idzie w JSON-ie jako null, którego API nie przyjmie.
export const stockInput = (text: string) => (text.trim() === "" ? NaN : Number(text))

// Wymiary: w API kropka („12.5”), na ekranie przecinek („12,5”).
export const dimensionText = (value: string | null) => (value ?? "").replace(".", ",")
const dimensionInput = (text: string) => text.replace(/\s/g, "").replace(",", ".") || null

const DIMENSIONS = ["length_cm", "width_cm", "height_cm", "weight_kg"] as const
type Dimensions = Record<(typeof DIMENSIONS)[number], string>

// U wariantu puste pole dziedziczy wartość produktu głównego: opis = null, pozostałe = "".
export type CardForm = Dimensions & {
  catalog_id: number
  name: string
  sku: string
  ean: string
  manufacturer: string
  category_id: string
  description: string | null
  description_extra_1: string | null
  description_extra_2: string | null
  description_extra_3: string | null
  parameters: ProductParameter[]
  status: ProductFields["status"]
  tax_rate: string
  prices: Record<string, string>
  stock: StockInputs
}

const mapValues = <A, B>(values: Record<string, A>, change: (value: A) => B): Record<string, B> =>
  Object.fromEntries(Object.entries(values).map(([key, value]) => [key, change(value)]))

const pickDimensions = <A, B>(source: Record<keyof Dimensions, A>, change: (value: A) => B) =>
  Object.fromEntries(DIMENSIONS.map((key) => [key, change(source[key])])) as Record<keyof Dimensions, B>

export function toCardForm(card: ProductFields, stock: StockInputs, variant: boolean): CardForm {
  const description = (value: string | null) => (variant ? value : (value ?? ""))
  return {
    ...pickDimensions(card, dimensionText),
    catalog_id: card.catalog_id,
    name: card.name,
    sku: card.sku ?? "",
    ean: card.ean ?? "",
    manufacturer: card.manufacturer ?? "",
    category_id: String(card.category_id ?? ""),
    description: description(card.description),
    description_extra_1: description(card.description_extra_1),
    description_extra_2: description(card.description_extra_2),
    description_extra_3: description(card.description_extra_3),
    parameters: card.parameters,
    status: card.status,
    tax_rate: String(card.tax_rate ?? ""),
    prices: mapValues(card.prices, (price) => price ?? ""),
    stock,
  }
}

// Produkt z wariantami nie ma własnych cen ani stanu.
export function toCardInput({ catalog_id: _catalogId, prices, stock, ...form }: CardForm, { sellable }: { sellable: boolean }): CardInput {
  return {
    ...form,
    ...pickDimensions(form, dimensionInput),
    category_id: form.category_id ? Number(form.category_id) : null,
    tax_rate: form.tax_rate ? Number(form.tax_rate) : null,
    ...(sellable && { prices: mapValues(prices, priceInput), stock: mapValues(stock, stockInput) }),
  }
}
