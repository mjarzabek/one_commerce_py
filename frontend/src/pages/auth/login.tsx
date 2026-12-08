import { useRef, type FormEvent } from "react"
import { Navigate, useNavigate, useSearchParams } from "react-router"

import { Head } from "@/components/head"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Field, FieldError, FieldGroup, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { ApiError, formErrors } from "@/lib/api"
import { useLogin, useMe } from "@/lib/session"

// Po zalogowaniu wracamy tam, skąd wyrzuciło na logowanie (?next=/orders) - tylko adresy wewnętrzne.
function safeNext(next: string | null) {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/"
}

export default function Login() {
  const { data: me } = useMe()
  const login = useLogin()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const password = useRef<HTMLInputElement>(null)
  const next = safeNext(searchParams.get("next"))

  if (me) return <Navigate to={next} replace />

  const errors = formErrors(login.error)
  const otherError = login.error instanceof ApiError && login.error.status !== 422 ? login.error.message : null

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    login.mutate(
      { email_address: String(data.get("email_address")), password: String(data.get("password")) },
      {
        onSuccess: () => navigate(next, { replace: true }),
        // Jak `resetOnError={["password"]}` w Inertii.
        onError: () => {
          if (password.current) password.current.value = ""
        },
      },
    )
  }

  return (
    <>
      <Head title="Logowanie" />
      <Card>
        <CardHeader>
          <CardTitle className="text-xl">Zaloguj się do One Commerce</CardTitle>
          <CardDescription>Wpisz e-mail i hasło do swojego konta.</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={submit}>
            <FieldGroup>
              <Field data-invalid={!!errors.email_address}>
                <FieldLabel htmlFor="email_address">E-mail</FieldLabel>
                <Input
                  id="email_address"
                  name="email_address"
                  type="email"
                  autoComplete="username"
                  required
                  autoFocus
                  aria-invalid={!!errors.email_address}
                />
                <FieldError>{errors.email_address}</FieldError>
              </Field>
              <Field>
                <FieldLabel htmlFor="password">Hasło</FieldLabel>
                <Input
                  ref={password}
                  id="password"
                  name="password"
                  type="password"
                  autoComplete="current-password"
                  required
                />
              </Field>
              {otherError && <p className="text-destructive text-sm">{otherError}</p>}
              <Button type="submit" disabled={login.isPending} className="w-full">
                {login.isPending ? "Logowanie…" : "Zaloguj się"}
              </Button>
            </FieldGroup>
          </form>
        </CardContent>
      </Card>
    </>
  )
}
