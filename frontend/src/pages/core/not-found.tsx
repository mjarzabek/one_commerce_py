import { Head } from "@/components/head"
import { Link } from "@/components/link"
import { Button } from "@/components/ui/button"
import { Card, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card"

export default function NotFound() {
  return (
    <>
      <Head title="Nie znaleziono" />
      <div className="flex flex-1 items-start justify-center pt-8 md:pt-16">
        <Card className="w-full max-w-lg">
          <CardHeader>
            <CardTitle className="text-xl">Nie ma takiej strony</CardTitle>
            <CardDescription>Adres jest nieprawidłowy albo strona została przeniesiona.</CardDescription>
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
