import type { ReactNode } from "react";
import { SystemStatusPill } from "@/components/layout/SystemStatusPill";

export function TopBar({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <header className="flex items-center justify-between border-b border-surface-200 bg-white/80 px-8 py-5 backdrop-blur">
      <div>
        <h1 className="font-display text-xl font-semibold text-ink-900">{title}</h1>
        {subtitle && <p className="mt-0.5 text-[13px] text-ink-500">{subtitle}</p>}
      </div>
      <div className="flex items-center gap-3">
        {actions}
        <SystemStatusPill />
      </div>
    </header>
  );
}
