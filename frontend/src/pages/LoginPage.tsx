import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { Radar, TriangleAlert } from "lucide-react";
import { useAuthStore } from "@/store/auth";
import { extractApiError } from "@/api/client";
import { Button } from "@/components/ui/Button";

export function LoginPage() {
  const status = useAuthStore((s) => s.status);
  const login = useAuthStore((s) => s.login);
  const navigate = useNavigate();
  const location = useLocation();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (status === "authenticated") {
    const redirectTo = (location.state as { from?: string } | null)?.from ?? "/";
    return <Navigate to={redirectTo} replace />;
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      await login(email, password);
      navigate("/", { replace: true });
    } catch (err) {
      setError(extractApiError(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen bg-navy-950">
      {/* Left: brand panel */}
      <div className="relative hidden w-[46%] flex-col justify-between overflow-hidden bg-navy-950 px-12 py-12 lg:flex">
        <div
          className="pointer-events-none absolute inset-0 opacity-[0.07]"
          style={{
            backgroundImage:
              "radial-gradient(circle at 1px 1px, white 1px, transparent 0)",
            backgroundSize: "28px 28px",
          }}
        />
        <div className="relative flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-md bg-brand-500/20 text-brand-300 ring-1 ring-brand-400/30">
            <Radar className="h-5 w-5" strokeWidth={2} />
          </div>
          <p className="font-display text-[15px] font-semibold text-white">WasteWise Analytics</p>
        </div>

        <div className="relative max-w-md">
          <p className="font-display text-[32px] font-semibold leading-[1.15] text-white">
            Predictive waste management for Jakarta's 44 kecamatan.
          </p>
          <p className="mt-4 text-[14.5px] leading-relaxed text-navy-300">
            A 7–30 day forecasting console built for DLH DKI Jakarta — combining historical MSW
            data, weather, and the public event calendar into district-level volume predictions.
          </p>
          <dl className="mt-8 grid grid-cols-3 gap-6 border-t border-navy-800 pt-6">
            <div>
              <dt className="text-[11px] uppercase tracking-wide text-navy-400">Coverage</dt>
              <dd className="mt-1 font-display text-lg font-semibold text-white">44 kecamatan</dd>
            </div>
            <div>
              <dt className="text-[11px] uppercase tracking-wide text-navy-400">Horizon</dt>
              <dd className="mt-1 font-display text-lg font-semibold text-white">7–30 days</dd>
            </div>
            <div>
              <dt className="text-[11px] uppercase tracking-wide text-navy-400">Target RMSE</dt>
              <dd className="mt-1 font-display text-lg font-semibold text-white">≤ 0.15</dd>
            </div>
          </dl>
        </div>

        <p className="relative text-[12px] text-navy-500">
          AI Open Innovation Challenge 2026 · Team WasteWise Analytics
        </p>
      </div>

      {/* Right: form */}
      <div className="flex flex-1 items-center justify-center bg-surface-50 px-6 py-12">
        <div className="w-full max-w-sm">
          <div className="mb-8 lg:hidden">
            <div className="mb-3 flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-md bg-brand-100 text-brand-600 ring-1 ring-brand-300/40">
                <Radar className="h-5 w-5" strokeWidth={2} />
              </div>
              <p className="font-display text-[15px] font-semibold text-ink-900">WasteWise Analytics</p>
            </div>
          </div>

          <h2 className="font-display text-2xl font-semibold text-ink-900">Sign in</h2>
          <p className="mt-1.5 text-[13.5px] text-ink-500">
            Access the DLH Jakarta operational dashboard.
          </p>

          <form onSubmit={handleSubmit} className="mt-7 space-y-4">
            <div>
              <label htmlFor="email" className="mb-1.5 block text-[13px] font-medium text-ink-700">
                Email
              </label>
              <input
                id="email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="planner@dlh.jakarta.go.id"
                className="h-10 w-full rounded-md border border-surface-300 bg-white px-3 text-[14px] text-ink-900 placeholder:text-ink-400 focus:border-brand-500"
              />
            </div>
            <div>
              <label htmlFor="password" className="mb-1.5 block text-[13px] font-medium text-ink-700">
                Password
              </label>
              <input
                id="password"
                type="password"
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                className="h-10 w-full rounded-md border border-surface-300 bg-white px-3 text-[14px] text-ink-900 placeholder:text-ink-400 focus:border-brand-500"
              />
            </div>

            {error && (
              <div className="flex items-start gap-2 rounded-md border border-risk-critical-line bg-risk-critical-bg px-3 py-2.5 text-[13px] text-risk-critical">
                <TriangleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                {error}
              </div>
            )}

            <Button type="submit" className="w-full" loading={submitting}>
              Sign in
            </Button>
          </form>

          <p className="mt-6 text-center text-[12px] text-ink-400">
            Accounts are provisioned by a DLH system administrator.
          </p>
        </div>
      </div>
    </div>
  );
}
