import { RISK_LABEL, cx, riskChipClass } from "@/lib/format";
import type { RiskLevel } from "@/types/api";

const DOT_CLASS: Record<RiskLevel, string> = {
  normal: "bg-risk-normal",
  medium: "bg-risk-medium",
  high: "bg-risk-high",
  critical: "bg-risk-critical",
};

export function RiskChip({ level, className }: { level: RiskLevel; className?: string }) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold tabular-nums",
        riskChipClass(level),
        className,
      )}
    >
      <span className={cx("h-1.5 w-1.5 rounded-full", DOT_CLASS[level])} />
      {RISK_LABEL[level]}
    </span>
  );
}
