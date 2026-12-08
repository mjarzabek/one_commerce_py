import { Head } from "@/components/head"
import { Link } from "@/components/link"
import { ShieldOffIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Card, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"

// Ekran pokazywany, gdy osoba nie ma uprawnień do zakładki (ustawia je właściciel konta).
export default function Forbidden() {
  return (
    <>
      <Head title="Brak dostępu" />
      <div className="flex flex-1 items-start justify-center pt-8 md:pt-16">
        <Card className="w-full max-w-lg">
          <CardHeader>
            <div className="bg-muted mb-2 flex size-10 items-center justify-center rounded-lg">
              <ShieldOffIcon className="size-5" />
            </div>
            <CardTitle className="text-xl">Brak dostępu</CardTitle>
            <CardDescription>Nie masz uprawnień do tej zakładki. Poproś właściciela konta o nadanie dostępu.</CardDescription>
          </CardHeader>
          <CardFooter>
            <Button variant="ghost" render={<Link href="/" />}>
              Wróć do pulpitu
            </Button>
          </CardFooter>
        </Card>
      </div>
    </>
  )
}
