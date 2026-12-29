import { Head } from "@/components/head"
import { withPageData } from "@/lib/page-data"
import { useAction } from "@/lib/actions"
import { PencilIcon, PlusIcon, Trash2Icon } from "lucide-react"
import { useEffect, useState, type ReactElement } from "react"

import { FullBleed } from "@/components/full-bleed"
import { ConfirmDelete } from "@/components/inventory/confirm-button"
import { errorText } from "@/components/inventory/types"
import { StatusDot } from "@/components/orders/status-badge"
import type { OrderStatus, StatusTree } from "@/components/orders/types"
import { PageBar } from "@/components/page-bar"
import { RowActions } from "@/components/row-actions"
import { Avatar, AvatarFallback } from "@/components/ui/avatar"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Switch } from "@/components/ui/switch"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"

type Section = { key: string; label: string }

// `allowed_*` = null - bez ograniczeń (wszystkie zakładki / statusy).
type Member = {
  id: number
  name: string
  email_address: string
  initials: string
  role: "owner" | "member"
  self: boolean
  allowed_sections: string[] | null
  allowed_status_ids: number[] | null
}

type Props = { members: Member[]; sections: Section[]; statusTree: StatusTree }

type MemberForm = {
  name: string
  email_address: string
  password: string
  all_sections: boolean
  allowed_sections: string[]
  all_statuses: boolean
  allowed_status_ids: number[]
}

const BASE = "/settings/users"

const toggle = <T,>(list: T[], value: T, on: boolean) => (on ? [...list, value] : list.filter((item) => item !== value))

function SettingsUsers({ members, sections, statusTree }: Props) {
  const statuses = [...statusTree.groups.flatMap((group) => group.statuses), ...statusTree.ungrouped]
  const sectionLabels = new Map(sections.map((section) => [section.key, section.label]))
  const statusById = new Map(statuses.map((status) => [status.id, status]))

  return (
    <>
      <Head title="Użytkownicy" />
      <PageBar
        breadcrumbs={[{ label: "Ustawienia" }, { label: "Użytkownicy" }]}
        actions={
          <MemberDialog
            title="Nowa osoba"
            action={BASE}
            sections={sections}
            statusTree={statusTree}
            submitLabel="Dodaj osobę"
            trigger={
              <Button>
                <PlusIcon />
                Dodaj osobę
              </Button>
            }
          />
        }
      />
      <FullBleed>
        <Table>
          <TableHeader className="bg-muted/50">
            <TableRow>
              <TableHead className="pl-(--table-inset)">Osoba</TableHead>
              <TableHead>Zakładki</TableHead>
              <TableHead>Statusy zamówień</TableHead>
              <TableHead className="w-12 pr-(--table-inset)" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {members.map((member) => (
              <TableRow key={member.id}>
                <TableCell className="pl-(--table-inset)">
                  <div className="flex items-center gap-3">
                    <Avatar className="size-8 rounded-md">
                      <AvatarFallback className="bg-foreground/8 rounded-md text-xs font-semibold">{member.initials}</AvatarFallback>
                    </Avatar>
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 font-medium">
                        {member.name}
                        {member.role === "owner" && <Badge variant="secondary">Właściciel</Badge>}
                        {member.self && <span className="text-muted-foreground text-xs font-normal">(Ty)</span>}
                      </div>
                      <div className="text-muted-foreground truncate text-sm">{member.email_address}</div>
                    </div>
                  </div>
                </TableCell>
                <TableCell className="text-sm whitespace-normal">
                  {member.allowed_sections === null ? (
                    <span className="text-muted-foreground">Wszystkie</span>
                  ) : member.allowed_sections.length === 0 ? (
                    <span className="text-muted-foreground">Brak</span>
                  ) : (
                    member.allowed_sections.map((key) => sectionLabels.get(key) ?? key).join(", ")
                  )}
                </TableCell>
                <TableCell className="text-sm whitespace-normal">
                  {member.allowed_status_ids === null ? (
                    <span className="text-muted-foreground">Wszystkie</span>
                  ) : member.allowed_status_ids.length === 0 ? (
                    <span className="text-muted-foreground">Brak</span>
                  ) : (
                    <span className="flex flex-wrap gap-x-3 gap-y-1">
                      {member.allowed_status_ids.flatMap((id) => statusById.get(id) ?? []).map((status) => (
                        <span key={status.id} className="flex items-center gap-1.5">
                          <StatusDot color={status.color} />
                          {status.name}
                        </span>
                      ))}
                    </span>
                  )}
                </TableCell>
                <TableCell className="pr-(--table-inset) text-right">
                  <MemberActions member={member} sections={sections} statusTree={statusTree} />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </FullBleed>
    </>
  )
}

// Akcje osoby (⋯): edycja i usunięcie (właściciela nie da się usunąć).
function MemberActions({ member, sections, statusTree }: { member: Member; sections: Section[]; statusTree: StatusTree }) {
  const [dialog, setDialog] = useState<"edit" | "delete" | null>(null)
  const close = (open: boolean) => !open && setDialog(null)
  const url = `${BASE}/${member.id}`

  return (
    <>
      <RowActions
        actions={[
          { label: "Edytuj", icon: PencilIcon, onSelect: () => setDialog("edit") },
          ...(member.role === "owner"
            ? []
            : [{ label: "Usuń", icon: Trash2Icon, destructive: true, onSelect: () => setDialog("delete") }]),
        ]}
      />
      <MemberDialog
        open={dialog === "edit"}
        onOpenChange={close}
        title={member.name}
        action={url}
        method="patch"
        member={member}
        sections={sections}
        statusTree={statusTree}
      />
      {member.role !== "owner" && (
        <ConfirmDelete
          open={dialog === "delete"}
          onOpenChange={close}
          title={`Usunąć osobę „${member.name}”?`}
          description="Osoba straci dostęp do konta i zostanie wylogowana."
          url={url}
        />
      )}
    </>
  )
}

// Okno dodawania / edycji osoby: dane logowania i uprawnienia (zakładki, statusy zamówień).
function MemberDialog({
  trigger,
  open: controlledOpen,
  onOpenChange,
  title,
  action,
  method = "post",
  member,
  sections,
  statusTree,
  submitLabel = "Zapisz",
}: {
  trigger?: ReactElement
  open?: boolean
  onOpenChange?: (open: boolean) => void
  title: string
  action: string
  method?: "post" | "patch"
  member?: Member
  sections: Section[]
  statusTree: StatusTree
  submitLabel?: string
}) {
  const [innerOpen, setInnerOpen] = useState(false)
  const open = controlledOpen ?? innerOpen
  const setOpen = (next: boolean) => (onOpenChange ? onOpenChange(next) : setInnerOpen(next))
  const owner = member?.role === "owner"

  const initial = (): MemberForm => ({
    name: member?.name ?? "",
    email_address: member?.email_address ?? "",
    password: "",
    all_sections: member?.allowed_sections == null,
    allowed_sections: member?.allowed_sections ?? sections.map((section) => section.key),
    all_statuses: member?.allowed_status_ids == null,
    allowed_status_ids: member?.allowed_status_ids ?? [],
  })
  const [data, setData] = useState(initial)
  const { run, processing, errors, clearErrors } = useAction()
  const setField = <K extends keyof MemberForm>(key: K, value: MemberForm[K]) => setData((current) => ({ ...current, [key]: value }))

  // Przy każdym otwarciu formularz startuje od aktualnych danych osoby.
  useEffect(() => {
    if (!open) return
    setData(initial())
    clearErrors()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    void run(method, action, data, { onSuccess: () => setOpen(false) })
  }

  const text = (key: "name" | "email_address" | "password", label: string, props: React.ComponentProps<typeof Input> = {}) => (
    <Field data-invalid={!!errorText(errors, key)}>
      <FieldLabel htmlFor={`member-${key}`}>{label}</FieldLabel>
      <Input
        id={`member-${key}`}
        value={data[key]}
        onChange={(e) => setField(key, e.target.value)}
        aria-invalid={!!errorText(errors, key)}
        {...props}
      />
      {key === "password" && member && <FieldDescription>Zostaw puste, aby nie zmieniać hasła.</FieldDescription>}
      <FieldError>{errorText(errors, key)}</FieldError>
    </Field>
  )

  const statusCheckbox = (status: OrderStatus) => (
    <Label key={status.id} className="flex items-center gap-2 font-normal">
      <Checkbox
        checked={data.allowed_status_ids.includes(status.id)}
        onCheckedChange={(checked) => setField("allowed_status_ids", toggle(data.allowed_status_ids, status.id, checked))}
      />
      <StatusDot color={status.color} />
      {status.name}
    </Label>
  )

  const statusGroups = [
    ...statusTree.groups,
    ...(statusTree.ungrouped.length ? [{ id: 0, name: statusTree.groups.length ? "Bez grupy" : "", statuses: statusTree.ungrouped }] : []),
  ]

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      {trigger && <DialogTrigger render={trigger} />}
      <DialogContent className="max-h-[90svh] overflow-y-auto sm:max-w-lg">
        <form onSubmit={submit} className="flex flex-col gap-4">
          <DialogHeader>
            <DialogTitle>{title}</DialogTitle>
            {owner && <DialogDescription>Właściciel ma zawsze dostęp do wszystkich zakładek i statusów.</DialogDescription>}
          </DialogHeader>
          <FieldGroup>
            {text("name", "Imię i nazwisko", { autoFocus: true })}
            {text("email_address", "E-mail", { type: "email", autoComplete: "off" })}
            {text("password", member ? "Nowe hasło" : "Hasło", { type: "password", autoComplete: "new-password" })}

            {!owner && (
              <>
                <Field data-invalid={!!errorText(errors, "allowed_sections")}>
                  <Label className="flex items-center justify-between">
                    Dostęp do wszystkich zakładek
                    <Switch checked={data.all_sections} onCheckedChange={(checked) => setField("all_sections", checked)} />
                  </Label>
                  {!data.all_sections && (
                    <div className="grid grid-cols-2 gap-2 pt-1">
                      {sections.map((section) => (
                        <Label key={section.key} className="flex items-center gap-2 font-normal">
                          <Checkbox
                            checked={data.allowed_sections.includes(section.key)}
                            onCheckedChange={(checked) =>
                              setField("allowed_sections", toggle(data.allowed_sections, section.key, checked))
                            }
                          />
                          {section.label}
                        </Label>
                      ))}
                    </div>
                  )}
                  <FieldError>{errorText(errors, "allowed_sections")}</FieldError>
                </Field>

                <Field data-invalid={!!errorText(errors, "allowed_status_ids")}>
                  <Label className="flex items-center justify-between">
                    Wszystkie statusy zamówień
                    <Switch checked={data.all_statuses} onCheckedChange={(checked) => setField("all_statuses", checked)} />
                  </Label>
                  {!data.all_statuses && (
                    <>
                      <FieldDescription>
                        Osoba widzi tylko zamówienia w zaznaczonych statusach i może przenosić je tylko do tych statusów.
                      </FieldDescription>
                      <div className="flex flex-col gap-3 pt-1">
                        {statusGroups.map((group) => (
                          <div key={group.id} className="flex flex-col gap-2">
                            {group.name && <div className="text-muted-foreground text-xs font-medium">{group.name}</div>}
                            <div className="grid grid-cols-2 gap-2">{group.statuses.map(statusCheckbox)}</div>
                          </div>
                        ))}
                      </div>
                    </>
                  )}
                  <FieldError>{errorText(errors, "allowed_status_ids")}</FieldError>
                </Field>
              </>
            )}
          </FieldGroup>
          <DialogFooter>
            <Button type="submit" disabled={processing}>
              {processing ? "Zapisywanie…" : submitLabel}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

export default withPageData<Props>("/settings/users", SettingsUsers)
