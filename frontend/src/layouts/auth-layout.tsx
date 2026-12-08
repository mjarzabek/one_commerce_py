import { Outlet } from "react-router"

export default function AuthLayout() {
  return (
    <div className="bg-muted/40 flex min-h-svh items-center justify-center p-6">
      <div className="w-full max-w-sm"><Outlet /></div>
    </div>
  )
}
