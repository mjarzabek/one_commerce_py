import { useState } from "react"

import { formErrors, type FormErrors } from "@/lib/api"

// Stan małego formularza zapisywanego mutacją: wartości pól i błędy - z przeglądarki (`setErrors`) albo z odpowiedzi 422.
export function useForm<T extends object>(initial: T, mutation: { error: unknown; isPending: boolean; reset: () => void }) {
  const [data, setData] = useState(initial)
  const [ownErrors, setErrors] = useState<FormErrors>({})

  return {
    data,
    setField: <K extends keyof T>(key: K, value: T[K]) => setData((current) => ({ ...current, [key]: value })),
    errors: Object.keys(ownErrors).length > 0 ? ownErrors : formErrors(mutation.error),
    setErrors,
    processing: mutation.isPending,
    // Otwarcie formularza: podane wartości, bez błędów z poprzedniego razu.
    start: (values: T) => {
      setData(values)
      setErrors({})
      mutation.reset()
    },
  }
}
