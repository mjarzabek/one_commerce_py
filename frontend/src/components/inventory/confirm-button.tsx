import { Trash2Icon, type LucideIcon } from "lucide-react"
import { useState, type ReactElement } from "react"

import { Button } from "@/components/ui/button"
import { useAction } from "@/lib/actions"
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"

type ConfirmProps = {
  trigger?: ReactElement
  open?: boolean
  onOpenChange?: (open: boolean) => void
  title: string
  description: string
  confirmLabel: string
  confirmIcon?: LucideIcon
  destructive?: boolean
  // Żądanie do wysłania po potwierdzeniu albo własna akcja.
  method?: "post" | "delete"
  url?: string
  // Toast po sukcesie.
  success?: string
  // Ekran po sukcesie, np. lista po usunięciu produktu.
  redirectTo?: string
  onConfirm?: () => void
}

// Akcja z potwierdzeniem w oknie (bez systemowego confirm()).
export function ConfirmAction({
  trigger,
  open: controlledOpen,
  onOpenChange,
  title,
  description,
  confirmLabel,
  confirmIcon: Icon,
  destructive,
  method = "post",
  url,
  success,
  redirectTo,
  onConfirm,
}: ConfirmProps) {
  const [innerOpen, setInnerOpen] = useState(false)
  const open = controlledOpen ?? innerOpen
  const setOpen = (next: boolean) => (onOpenChange ? onOpenChange(next) : setInnerOpen(next))
  const action = useAction()

  const confirm = () => {
    if (onConfirm) {
      onConfirm()
      setOpen(false)
      return
    }
    void action.run(method, url!, undefined, { success, redirect: redirectTo, onFinish: () => setOpen(false) })
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      {trigger && <DialogTrigger render={trigger} />}
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <DialogClose render={<Button variant="outline">Anuluj</Button>} />
          <Button variant={destructive ? "destructive" : "default"} disabled={action.processing} onClick={confirm}>
            {Icon && <Icon />}
            {confirmLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

// Usuwanie z potwierdzeniem: DELETE na `url` albo własna akcja `onConfirm`.
export function ConfirmDelete(props: Omit<ConfirmProps, "confirmLabel" | "destructive" | "method">) {
  return <ConfirmAction {...props} method="delete" confirmLabel="Usuń" confirmIcon={Trash2Icon} destructive />
}
