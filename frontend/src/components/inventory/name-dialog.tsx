import { useEffect, useState, type ReactElement, type ReactNode } from "react"

import { errorText, type FormErrors } from "@/components/inventory/types"
import { useAction } from "@/lib/actions"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Field, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"

type Values = Record<string, string | string[] | boolean>

// Okno z formularzem nazwy (+ opcjonalne dodatkowe pola) dla katalogów, magazynów, grup.
// Okno można otwierać przyciskiem (`trigger`) albo z zewnątrz (`open` / `onOpenChange`, np. z menu „⋯”).
export function NameDialog({
  trigger,
  open: controlledOpen,
  onOpenChange,
  title,
  description,
  action: url,
  success,
  method = "post",
  initial,
  submitLabel = "Zapisz",
  children,
}: {
  trigger?: ReactElement
  open?: boolean
  onOpenChange?: (open: boolean) => void
  title: string
  description?: string
  action: string
  success: string | ((saved: { name: string }) => string)
  method?: "post" | "patch"
  initial: Values & { name: string }
  submitLabel?: string
  children?: (form: { data: Values; setData: (key: string, value: Values[string]) => void; errors: FormErrors }) => ReactNode
}) {
  const [innerOpen, setInnerOpen] = useState(false)
  const open = controlledOpen ?? innerOpen
  const setOpen = (next: boolean) => (onOpenChange ? onOpenChange(next) : setInnerOpen(next))
  // Stan formularza - wysyłany do API pod adresem `action` (np. /inventory/settings/catalogs).
  const [data, setFormData] = useState<Values>(initial)
  const action = useAction()
  const { errors } = action
  const setData = (key: string, value: Values[string]) => setFormData((current) => ({ ...current, [key]: value }))

  // Przy każdym otwarciu formularz startuje od wartości początkowych.
  useEffect(() => {
    if (!open) return
    setFormData(initial)
    action.clearErrors()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    void action.run<{ name: string }>(method, url, data, { success, onSuccess: () => setOpen(false) })
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      {trigger && <DialogTrigger render={trigger} />}
      <DialogContent>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <DialogHeader>
            <DialogTitle>{title}</DialogTitle>
            {description && <DialogDescription>{description}</DialogDescription>}
          </DialogHeader>
          <FieldGroup>
            <Field data-invalid={!!errorText(errors, "name")}>
              <FieldLabel htmlFor="dialog-name">Nazwa</FieldLabel>
              <Input
                id="dialog-name"
                value={String(data.name ?? "")}
                onChange={(e) => setData("name", e.target.value)}
                aria-invalid={!!errorText(errors, "name")}
                autoFocus
              />
              <FieldError>{errorText(errors, "name")}</FieldError>
            </Field>
            {children?.({ data, setData, errors })}
          </FieldGroup>
          <DialogFooter>
            <Button type="submit" disabled={action.processing}>
              {action.processing ? "Zapisywanie…" : submitLabel}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
