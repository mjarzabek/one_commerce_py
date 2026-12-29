import { PRODUCT_STATUS_LABELS } from "@/components/inventory/labels"
import type { ProductStatus } from "@/components/inventory/types"
import { cn } from "@/lib/utils"

const DOTS: Record<ProductStatus, string> = {
  active: "bg-emerald-500",
  draft: "bg-muted-foreground/50",
}

// Status produktu z kolorową kropką: aktywny (zielony), szkic (szary).
export function StatusBadge({ status }: { status: ProductStatus }) {
  return (
    <span className="inline-flex items-center gap-1.5 text-sm">
      <span className={cn("size-2 rounded-full", DOTS[status])} aria-hidden />
      {PRODUCT_STATUS_LABELS[status]}
    </span>
  )
}
