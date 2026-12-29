// Opcje selecta z nazw wartości: { draft: "Szkic" } → [{ value: "draft", label: "Szkic" }].
export const toOptions = (labels: Record<string, string>) => Object.entries(labels).map(([value, label]) => ({ value, label }))
