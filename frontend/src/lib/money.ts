// Kwoty to tekst z kropką („1299.90”) - w API, na ekranie i w formularzach.
// Nie liczymy na nich - sumy podaje backend - więc nigdzie nie przechodzą przez liczbę zmiennoprzecinkową.

// „1299.90” → „1 299.90 PLN”
export function formatMoney(amount: string, currency: string) {
  const [whole, fraction] = amount.split(".")
  return `${whole.replace(/\B(?=(\d{3})+$)/g, "\u00a0")}.${fraction} ${currency}`
}

export const INVALID_MONEY = "Podaj kwotę, np. 99.90"

// Tekst z formularza → kwota: „1 299.9” → „1299.90”. Wpisany przecinek zamieniamy na kropkę; null dla nieprawidłowej kwoty.
export function parseMoney(text: string) {
  const match = /^(\d+)(?:[.,](\d{1,2}))?$/.exec(text.replace(/\s/g, ""))
  return match ? `${match[1]}.${(match[2] ?? "").padEnd(2, "0")}` : null
}
