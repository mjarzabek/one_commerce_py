import { PenLineIcon, RadioIcon, StoreIcon, type LucideIcon } from "lucide-react"

import { OptionSelect } from "@/components/option-select"
import { PageBar } from "@/components/page-bar"
import { FullBleed, fullBleedTabsClass } from "@/components/full-bleed"
import { InventorySettingsTabs } from "@/components/inventory/inventory-tabs"
import { CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Switch } from "@/components/ui/switch"
import type { SourceKey } from "@/components/inventory/types"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Head } from "@/components/head"
import { useAction } from "@/lib/actions"
import { withPageData } from "@/lib/page-data"

type Props = {
  warehouses: { id: number; name: string }[]
  sources: Record<SourceKey, { enabled: boolean; warehouse_id: number }>
}

const SOURCES: { key: SourceKey; label: string; description: string; icon: LucideIcon }[] = [
  { key: "live", label: "Live", description: "Zamówienia z transmisji (koszyki z komentarzy).", icon: RadioIcon },
  { key: "ecommerce", label: "E-commerce", description: "Marketplace'y i sklepy internetowe (MultiChannel).", icon: StoreIcon },
  { key: "manual", label: "Ręczne", description: "Zamówienia dodane w panelu i przez API.", icon: PenLineIcon },
]

// Ustawienia › Ogólne: magazyn i rezerwacje dla źródeł zamówień.
function InventorySettingsGeneral({ warehouses, sources }: Props) {
  const action = useAction()
  const updateSource = (source: SourceKey, changes: { enabled: boolean } | { warehouse_id: number }) =>
    void action.run("patch", "/inventory/settings/sources", { source, ...changes }, {
      success: !("enabled" in changes) ? "Zapisano ustawienia." : changes.enabled ? "Włączono rezerwacje." : "Wyłączono rezerwacje.",
    })

  return (
    <>
      <Head title="Ustawienia ogólne" />
      <PageBar breadcrumbs={[{ label: "Produkty", href: "/inventory" }, { label: "Ustawienia", href: "/inventory/settings" }, { label: "Ogólne" }]} />
      <FullBleed>
        <InventorySettingsTabs className={fullBleedTabsClass} />
        <CardHeader className="px-(--table-inset) py-4">
          <CardTitle>Źródła zamówień</CardTitle>
          <CardDescription>
            Z którego magazynu schodzi towar zamówień z danego źródła i czy zamówienie rezerwuje go od razu. Bez rezerwacji towar schodzi ze stanu
            dopiero przy wysyłce.
          </CardDescription>
        </CardHeader>
        <Table>
          <TableHeader className="bg-muted/50">
            <TableRow>
              <TableHead className="pl-(--table-inset)">Źródło</TableHead>
              <TableHead>Magazyn</TableHead>
              <TableHead className="pr-(--table-inset) text-right">Rezerwacja</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {SOURCES.map((source) => {
              const setting = sources[source.key]
              return (
                <TableRow key={source.key}>
                  <TableCell className="pl-(--table-inset)">
                    <div className="flex items-center gap-3">
                      <div className="bg-muted flex size-8 shrink-0 items-center justify-center rounded-lg">
                        <source.icon className="size-4" />
                      </div>
                      <div>
                        <div className="font-medium">{source.label}</div>
                        <div className="text-muted-foreground text-xs">{source.description}</div>
                      </div>
                    </div>
                  </TableCell>
                  <TableCell>
                    <OptionSelect
                      className="w-56"
                      options={warehouses.map((w) => ({ value: String(w.id), label: w.name }))}
                      value={String(setting.warehouse_id)}
                      onChange={(value) => updateSource(source.key, { warehouse_id: Number(value) })}
                    />
                  </TableCell>
                  <TableCell className="pr-(--table-inset) text-right">
                    <Switch
                      aria-label={`Rezerwacja - ${source.label}`}
                      checked={setting.enabled}
                      onCheckedChange={(enabled) => updateSource(source.key, { enabled })}
                    />
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </FullBleed>
    </>
  )
}

export default withPageData<Props>("/inventory/settings/general", InventorySettingsGeneral)
