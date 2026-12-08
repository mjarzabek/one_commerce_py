import { ConstructionIcon } from "lucide-react"

import { Head } from "@/components/head"
import { PageBar, type Crumb } from "@/components/page-bar"
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"

// Tymczasowy ekran dla sekcji, które przenosimy z Railsów w kolejnych etapach.
export default function ComingSoon({ title, breadcrumbs, stage }: { title: string; breadcrumbs?: Crumb[]; stage: string }) {
  return (
    <>
      <Head title={title} />
      <PageBar breadcrumbs={breadcrumbs ?? [{ label: title }]} />
      <Card className="max-w-lg">
        <CardHeader>
          <div className="bg-muted mb-2 flex size-10 items-center justify-center rounded-lg">
            <ConstructionIcon className="size-5" />
          </div>
          <CardTitle>W przygotowaniu</CardTitle>
          <CardDescription>Ten ekran przenosimy z wersji Rails w etapie: {stage}.</CardDescription>
        </CardHeader>
      </Card>
    </>
  )
}
