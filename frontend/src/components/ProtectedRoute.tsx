import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { Radar } from "lucide-react";
import { useAuthStore } from "@/store/auth";

/** Full-screen loading state shown only during the brief initial bootstrap()
 * token check on first app load — not shown on every navigation. */
function BootstrapScreen() {
  return (
    <div className="flex h-screen items-center justify-center bg-navy-950">
      <div className="flex flex-col items-center gap-3">
        <div className="flex h-11 w-11 items-center justify-center rounded-md bg-brand-500/20 text-brand-300 ring-1 ring-brand-400/30">
          <Radar className="h-6 w-6 animate-pulse" strokeWidth={2} />
        </div>
        <p className="text-[13px] text-navy-400">Loading WasteWise Analytics…</p>
      </div>
    </div>
  );
}

export function ProtectedRoute({ children }: { children: ReactNode }) {
  const status = useAuthStore((s) => s.status);
  const location = useLocation();

  if (status === "checking") {
    return <BootstrapScreen />;
  }

  if (status === "anonymous") {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }

  return <>{children}</>;
}
