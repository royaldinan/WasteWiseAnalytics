import { Activity, AlertTriangle, CircleDot, FlaskConical, Radio } from "lucide-react";
import { useHealth } from "@/hooks/useApi";
import { cx, formatRelativeTime } from "@/lib/format";

export function SystemStatusPill() {
  const { data, isLoading, isError } = useHealth();

  if (isLoading) {
    return (
      <div className="flex items-center gap-2 rounded-full border border-surface-200 bg-white px-3 py-1.5 text-xs text-ink-400">
        <span className="h-2 w-2 animate-pulse rounded-full bg-surface-300" />
        Checking system…
      </div>
    );
  }

  if (isError || !data) {
    return (
      <div className="flex items-center gap-2 rounded-full border border-risk-critical-line bg-risk-critical-bg px-3 py-1.5 text-xs font-medium text-risk-critical">
        <AlertTriangle className="h-3.5 w-3.5" />
        API unreachable
      </div>
    );
  }

  const healthy = data.status === "ok" && data.database_connected;

  return (
    <div className="flex items-center gap-3">
      <div
        className={cx(
          "flex items-center gap-2 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors duration-200",
          healthy
            ? "border-risk-normal-line bg-risk-normal-bg text-risk-normal"
            : "border-risk-high-line bg-risk-high-bg text-risk-high",
        )}
      >
        <span className="relative flex h-2.5 w-2.5">
          {healthy && (
            <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-risk-normal opacity-40" />
          )}
          <CircleDot className="relative h-3.5 w-3.5" />
        </span>
        {healthy ? "Systems normal" : "Degraded"}
      </div>

      {data.active_model_version && (
        <div className="relative hidden items-center gap-1.5 overflow-hidden rounded-full border border-surface-200 bg-white px-3 py-1.5 text-xs text-ink-500 md:flex">
          <span className="brand-sheen pointer-events-none absolute inset-0" aria-hidden="true" />
          <Activity className="relative h-3.5 w-3.5 text-brand-500" />
          <span className="relative font-mono">{data.active_model_version}</span>
          {data.active_model_rmse != null && (
            <span className="relative text-ink-400">· RMSE {data.active_model_rmse.toFixed(3)}</span>
          )}
        </div>
      )}

      <div
        className={cx(
          "hidden items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition-colors duration-200 lg:flex",
          data.live_data_sources_enabled
            ? "border-risk-normal-line bg-risk-normal-bg text-risk-normal"
            : "border-brand-300 bg-brand-100 text-brand-700",
        )}
        title={
          data.live_data_sources_enabled
            ? "Live government data sources are active"
            : `Baseline calibrated on ${data.baseline_calibration_source} — see Settings → Data sources`
        }
      >
        {data.live_data_sources_enabled ? (
          <Radio className="h-3.5 w-3.5" />
        ) : (
          <FlaskConical className="h-3.5 w-3.5" />
        )}
        {data.live_data_sources_enabled ? "Live data" : "Calibrated (DLH & SIPSN '25)"}
      </div>

      {data.last_ingestion_at && (
        <span className="hidden text-[11px] text-ink-400 xl:inline">
          Ingested {formatRelativeTime(data.last_ingestion_at)}
        </span>
      )}
    </div>
  );
}
