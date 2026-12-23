import { PAYMENT_STATUS_LABELS } from "@/components/orders/labels"
import type { PaymentInfo } from "@/components/orders/types"
import { Badge } from "@/components/ui/badge"
import { formatMoney } from "@/lib/money"
import { cn } from "@/lib/utils"

// Kolor i nazwa stanu płatności - wspólne dla listy i karty zamówienia. Pobranie bez wpłaty to osobny stan
// („Pobranie”), bo klient zapłaci kurierowi.
export function paymentTone(payment: PaymentInfo) {
  const label = PAYMENT_STATUS_LABELS[payment.payment_status]
  if (payment.cod_pending) return { label: "Pobranie", className: "bg-sky-500/15 text-sky-700 dark:text-sky-300" }
  switch (payment.payment_status) {
    case "paid":
      return { label, className: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-400" }
    case "partial":
      return { label, className: "bg-amber-500/15 text-amber-700 dark:text-amber-400" }
    case "overpaid":
      return { label, className: "bg-blue-500/15 text-blue-700 dark:text-blue-300" }
    default:
      return { label, className: "bg-muted text-muted-foreground" }
  }
}

export function PaymentBadge({ payment }: { payment: PaymentInfo }) {
  const tone = paymentTone(payment)
  return <Badge className={cn("border-transparent", tone.className)}>{tone.label}</Badge>
}

// Kwota wpłacona na karcie zamówienia - sam kolor mówi, czy się zgadza: za mało, dokładnie tyle, za dużo.
const UNDERPAID = { label: "Niedopłata", className: "bg-red-500/15 text-red-700 dark:text-red-400" }
const AMOUNT_TONES: Record<PaymentInfo["payment_status"], { label: string; className: string }> = {
  unpaid: UNDERPAID,
  partial: UNDERPAID,
  paid: { label: "Kwota się zgadza", className: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-400" },
  overpaid: { label: "Nadpłata", className: "bg-amber-500/15 text-amber-700 dark:text-amber-400" },
}

// Tło wystaje w lewo o swój odstęp, żeby sama kwota była w jednej linii z wartościami w wierszach niżej.
export function PaidAmountBadge({ payment }: { payment: PaymentInfo }) {
  const tone = AMOUNT_TONES[payment.payment_status]
  return (
    <span className={cn("-ml-2 inline-flex h-6 items-center rounded-md px-2 font-semibold whitespace-nowrap tabular-nums", tone.className)} title={tone.label}>
      {formatMoney(payment.paid, payment.currency)}
    </span>
  )
}
