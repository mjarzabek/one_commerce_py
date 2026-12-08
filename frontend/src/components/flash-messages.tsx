import { Toaster } from "@/components/ui/sonner"

// Kontener na toasty. W Railsach komunikaty przychodziły jako flash z serwera (`redirect_to …, notice:`);
// w SPA wywołujemy je bezpośrednio po akcji:
//   toast.success("Zapisano")                                           - sukces (znika sam)
//   toast.warning("…", { duration: Infinity, closeButton: true })      - uwaga
//   toast.error("…", { duration: Infinity, closeButton: true })        - błąd
export function FlashMessages() {
  return <Toaster position="bottom-right" />
}
