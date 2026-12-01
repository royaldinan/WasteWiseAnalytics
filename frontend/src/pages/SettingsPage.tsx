import { motion } from "framer-motion";
import { CheckCircle2, Database, FlaskConical, RefreshCcw, ShieldAlert, XCircle } from "lucide-react";
import { TopBar } from "@/components/layout/TopBar";
import { Panel } from "@/components/ui/Panel";
import { Button } from "@/components/ui/Button";
import { PanelSkeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/ErrorState";
import { useHealth, useHealthSources, useRetrainStatus, useTriggerRetrain } from "@/hooks/useApi";
import { useAuthStore } from "@/store/auth";
import { cx, formatDateTime, formatRelativeTime } from "@/lib/format";
import { staggerFadeUp, staggerFadeIn } from "@/lib/motion";
import { extractApiError } from "@/api/client";
import type { DataSourceStatus } from "@/types/api";

function ToneBadge({ tone, children }: { tone: DataSourceStatus["status_tone"]; children: React.ReactNode }) {
  const toneClass: Record<DataSourceStatus["status_tone"], string> = {
    positive: "border-risk-normal-line bg-risk-normal-bg text-risk-normal",
    info: "border-brand-300 bg-brand-100 text-brand-700",
    neutral: "border-surface-200 bg-surface-100 text-ink-600",
  };
  return (
    <span className={cx("flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[12.5px] font-medium", toneClass[tone])}>
      {tone === "positive" ? (
        <CheckCircle2 className="h-3.5 w-3.5" />
      ) : tone === "info" ? (
        <FlaskConical className="h-3.5 w-3.5" />
      ) : (
        <Database className="h-3.5 w-3.5" />
      )}
      {children}
    </span>
  );
}

export function SettingsPage() {
  const user = useAuthStore((s) => s.user);
  const isAdmin = user?.role === "admin";

  const healthQuery = useHealth();
  const sourcesQuery = useHealthSources();
  const retrainStatusQuery = useRetrainStatus(isAdmin);
  const triggerRetrain = useTriggerRetrain();

  const isRetraining = retrainStatusQuery.data?.status === "running";

  return (
    <>
      <TopBar title="Settings" subtitle="Data source status, model info, and retraining" />

      <div className="flex-1 overflow-y-auto px-8 py-6">
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          {/* Model status */}
          <motion.div variants={staggerFadeUp} initial="hidden" animate="show" custom={0}>
            <Panel interactive title="Active model" subtitle="Currently serving all forecasts">
              {healthQuery.isError ? (
                <ErrorState message={extractApiError(healthQuery.error)} onRetry={() => healthQuery.refetch()} />
              ) : healthQuery.isLoading || !healthQuery.data ? (
                <PanelSkeleton rows={4} />
              ) : (
                <dl className="grid grid-cols-2 gap-4">
                  <div>
                    <dt className="text-[11.5px] uppercase tracking-wide text-ink-400">Version</dt>
                    <dd className="mt-1 font-mono text-[13.5px] font-medium text-ink-900">
                      {healthQuery.data.active_model_version ?? "none"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[11.5px] uppercase tracking-wide text-ink-400">RMSE</dt>
                    <dd className="mt-1 font-mono text-[13.5px] font-medium text-ink-900">
                      {healthQuery.data.active_model_rmse?.toFixed(4) ?? "—"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[11.5px] uppercase tracking-wide text-ink-400">Database</dt>
                    <dd className="mt-1 flex items-center gap-1.5 text-[13.5px] font-medium">
                      {healthQuery.data.database_connected ? (
                        <>
                          <CheckCircle2 className="h-3.5 w-3.5 text-risk-normal" /> Connected
                        </>
                      ) : (
                        <>
                          <XCircle className="h-3.5 w-3.5 text-risk-critical" /> Disconnected
                        </>
                      )}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[11.5px] uppercase tracking-wide text-ink-400">Last ingestion</dt>
                    <dd className="mt-1 text-[13.5px] font-medium text-ink-900">
                      {healthQuery.data.last_ingestion_at
                        ? formatRelativeTime(healthQuery.data.last_ingestion_at)
                        : "never"}
                    </dd>
                  </div>
                  <div className="col-span-2">
                    <dt className="text-[11.5px] uppercase tracking-wide text-ink-400">Environment</dt>
                    <dd className="mt-1 text-[13.5px] font-medium text-ink-900">{healthQuery.data.environment}</dd>
                  </div>
                </dl>
              )}
            </Panel>
          </motion.div>

          {/* Retrain */}
          <motion.div variants={staggerFadeUp} initial="hidden" animate="show" custom={1}>
            <Panel
              interactive
              title="Model retraining"
              subtitle={isAdmin ? "Admin only — triggers the same pipeline as the monthly schedule" : "Admin-only action"}
            >
              {!isAdmin ? (
                <div className="flex items-center gap-2.5 rounded-md border border-dashed border-surface-300 px-4 py-3.5 text-[13px] text-ink-500">
                  <ShieldAlert className="h-4 w-4 shrink-0 text-ink-400" />
                  Only administrators can trigger a manual retrain. Contact your DLH system administrator.
                </div>
              ) : (
                <div>
                  <div className="flex items-center justify-between rounded-md bg-surface-50 px-4 py-3.5">
                    <div>
                      <p className="flex items-center gap-2 text-[13px] font-medium text-ink-800">
                        Status:{" "}
                        <span
                          className={cx(
                            "flex items-center gap-1.5 capitalize",
                            isRetraining && "text-brand-600",
                            retrainStatusQuery.data?.status === "failed" && "text-risk-critical",
                            (retrainStatusQuery.data?.status === "success" || !retrainStatusQuery.data?.status) &&
                              "text-risk-normal",
                          )}
                        >
                          {!isRetraining && (
                            <span className="h-1.5 w-1.5 rounded-full bg-current status-pulse" />
                          )}
                          {retrainStatusQuery.data?.status ?? "idle"}
                        </span>
                      </p>
                      {retrainStatusQuery.data?.finished_at && (
                        <p className="mt-0.5 text-[12px] text-ink-400">
                          Last run: {formatDateTime(retrainStatusQuery.data.finished_at)}
                        </p>
                      )}
                      {retrainStatusQuery.data?.error && (
                        <p className="mt-0.5 text-[12px] text-risk-critical">{retrainStatusQuery.data.error}</p>
                      )}
                    </div>
                    <Button
                      variant="secondary"
                      size="sm"
                      icon={<RefreshCcw className={cx("h-3.5 w-3.5", isRetraining && "animate-spin")} />}
                      loading={triggerRetrain.isPending}
                      disabled={isRetraining}
                      onClick={() => triggerRetrain.mutate()}
                    >
                      {isRetraining ? "Retraining…" : "Trigger retrain"}
                    </Button>
                  </div>
                  {triggerRetrain.isError && (
                    <p className="mt-2 text-[12.5px] text-risk-critical">{extractApiError(triggerRetrain.error)}</p>
                  )}
                </div>
              )}
            </Panel>
          </motion.div>
        </div>

        {/* Data sources */}
        <motion.div variants={staggerFadeUp} initial="hidden" animate="show" custom={2}>
          <Panel
            className="mt-5"
            interactive
            title="Data source connectivity"
            subtitle="Adapter status for each government feed powering the forecast"
            padded={false}
          >
            {sourcesQuery.isError ? (
              <div className="p-5">
                <ErrorState message={extractApiError(sourcesQuery.error)} onRetry={() => sourcesQuery.refetch()} />
              </div>
            ) : sourcesQuery.isLoading ? (
              <div className="p-5">
                <PanelSkeleton rows={4} />
              </div>
            ) : (
              <table className="w-full text-left text-[13px]">
                <thead>
                  <tr className="border-b border-surface-100 text-[11.5px] uppercase tracking-wide text-ink-400">
                    <th className="px-5 py-3 font-medium">Source</th>
                    <th className="px-5 py-3 font-medium">Status</th>
                    <th className="px-5 py-3 font-medium">Mode</th>
                    <th className="px-5 py-3 font-medium">Last synced</th>
                    <th className="px-5 py-3 font-medium">Detail</th>
                  </tr>
                </thead>
                <tbody>
                  {sourcesQuery.data?.map((src, i) => (
                    <motion.tr
                      key={src.name}
                      variants={staggerFadeIn}
                      initial="hidden"
                      animate="show"
                      custom={i}
                      className="border-b border-surface-100 transition-colors duration-150 last:border-0 hover:bg-surface-50"
                    >
                      <td className="px-5 py-3">
                        <span className="flex items-center gap-2 font-medium text-ink-900">
                          <Database className="h-3.5 w-3.5 text-ink-400" />
                          {src.name}
                        </span>
                      </td>
                      <td className="px-5 py-3">
                        <ToneBadge tone={src.status_tone}>{src.status_label}</ToneBadge>
                      </td>
                      <td className="px-5 py-3">
                        <span className="rounded-full border border-surface-200 bg-surface-50 px-2.5 py-0.5 text-[11.5px] font-medium capitalize text-ink-600">
                          {src.mode}
                        </span>
                      </td>
                      <td className="px-5 py-3 text-ink-500">
                        {src.last_synced_at ? formatRelativeTime(src.last_synced_at) : "—"}
                      </td>
                      <td className="px-5 py-3 max-w-[22rem] whitespace-normal break-words text-ink-500">
                        {src.detail}
                      </td>
                    </motion.tr>
                  ))}
                  {/*
                    Static row, not from /health/sources — the rows above are live HTTP
                    adapters (BMKG, SIPSN) reporting connectivity. (A third adapter,
                    data.jakarta.go.id, was retired — see docs/DATA_INTEGRATION.md item #3
                    and app/ml/data/ingestion.py's module docstring for why; its one usable
                    datapoint is already folded into the calibration this row describes,
                    same as SIPSN's, rather than kept as a separate live-adapter row.)
                    This row instead reports the *offline document calibration* already
                    completed: DLH's own published DIKPLHD appendix tables (2021-2023) plus
                    SIPSN's 2025 city-level figures were transcribed and averaged to
                    recalibrate the synthetic baseline (see seed_data.py and
                    Official_Raw_Data_DKI_Jakarta_2016-2025.xlsx /
                    Statistik_Pengelolaan_Sampah_2025_2026-07-15.xls). It's tone="positive"
                    on purpose — unlike the adapters, this one is actually done, not
                    pending — but `mode` stays "synthetic" because the day-to-day figures
                    the model trains on are still generated, not fed live from this source.
                  */}
                  {healthQuery.data && (
                    <motion.tr
                      variants={staggerFadeIn}
                      initial="hidden"
                      animate="show"
                      custom={sourcesQuery.data?.length ?? 0}
                      className="border-b border-surface-100 transition-colors duration-150 last:border-0 hover:bg-surface-50"
                    >
                      <td className="px-5 py-3">
                        <span className="flex items-center gap-2 font-medium text-ink-900">
                          <Database className="h-3.5 w-3.5 text-ink-400" />
                          DLH DIKPLHD (baseline calibration)
                        </span>
                      </td>
                      <td className="px-5 py-3">
                        <ToneBadge tone="positive">Verified</ToneBadge>
                      </td>
                      <td className="px-5 py-3">
                        <span className="rounded-full border border-surface-200 bg-surface-50 px-2.5 py-0.5 text-[11.5px] font-medium capitalize text-ink-600">
                          document
                        </span>
                      </td>
                      <td className="px-5 py-3 text-ink-500">—</td>
                      <td className="px-5 py-3 max-w-[22rem] whitespace-normal break-words text-ink-500">
                        {healthQuery.data.baseline_calibration_source}
                      </td>
                    </motion.tr>
                  )}
                </tbody>
              </table>
            )}
          </Panel>
        </motion.div>
      </div>
    </>
  );
}
