import type { HTMLAttributes, ReactNode } from "react";
import { cx } from "@/lib/format";

interface PanelProps extends Omit<HTMLAttributes<HTMLDivElement>, "title"> {
  title?: ReactNode;
  subtitle?: ReactNode;
  action?: ReactNode;
  padded?: boolean;
  /** Adds a subtle hover-lift + shadow bloom — use for panels the user
   * meaningfully interacts with (drill-down links, clickable rows), not
   * for purely static read panels where the motion would be noise. */
  interactive?: boolean;
}

export function Panel({
  title,
  subtitle,
  action,
  padded = true,
  interactive = false,
  className,
  children,
  ...rest
}: PanelProps) {
  return (
    <div
      className={cx(
        "rounded-lg border border-surface-200 bg-white shadow-[var(--shadow-panel)]",
        "transition-shadow duration-200",
        interactive && "surface-interactive",
        className,
      )}
      {...rest}
    >
      {(title || action) && (
        <div className="flex items-start justify-between gap-3 border-b border-surface-100 px-5 py-4">
          <div>
            {title && <h3 className="font-display text-[15px] font-semibold text-ink-900">{title}</h3>}
            {subtitle && <p className="mt-0.5 text-[13px] text-ink-500">{subtitle}</p>}
          </div>
          {action}
        </div>
      )}
      <div className={padded ? "p-5" : undefined}>{children}</div>
    </div>
  );
}
