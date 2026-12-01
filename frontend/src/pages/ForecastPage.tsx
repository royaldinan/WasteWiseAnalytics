import { useMemo, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { Download, Filter, X } from "lucide-react";
import { TopBar } from "@/components/layout/TopBar";
import { Panel } from "@/components/ui/Panel";
import { Button } from "@/components/ui/Button";
import { RiskChip } from "@/components/ui/RiskChip";
import { PanelSkeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/ErrorState";
import { useForecast, useKecamatanList } from "@/hooks/useApi";
import { exportForecastXlsxPath } from "@/api/operations";
import { formatDateLong, formatTonnes } from "@/lib/format";
import { railSpring } from "@/lib/motion";
import { apiClient, extractApiError } from "@/api/client";

const HORIZON_OPTIONS = [7, 14, 30] as const;

/**
 * Downloads the forecast export via apiClient (not a plain <a href>) so the
 * request carries the Authorization: Bearer header from localStorage — a
 * bare <a href download> is a normal browser navigation with no access to
 * JS-managed auth state, so it always hit this admin/planner-only endpoint
 * unauthenticated and got a 401 (surfaced by the browser as a generic
 * "sign in to the site" download-blocked notice, not a visible API error).
 */
async function downloadForecastXlsx(): Promise<void> {
  const response = await apiClient.get(exportForecastXlsxPath(), { responseType: "blob" });
  const disposition = response.headers["content-disposition"] as string | undefined;
  const filenameMatch = disposition?.match(/filename="?([^"]+)"?/);
  const filename = filenameMatch?.[1] ?? "wastewise_forecast.xlsx";

  const blobUrl = URL.createObjectURL(response.data as Blob);
  const link = document.createElement("a");
  link.href = blobUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(blobUrl);
}

export function ForecastPage() {
  const [horizon, setHorizon] = useState<(typeof HORIZON_OPTIONS)[number]>(7);
  const [kecamatanFilter, setKecamatanFilter] = useState<string>("");
  const [expandedDate, setExpandedDate] = useState<string | null>(null);
  const [isExporting, setIsExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  const kecamatanQuery = useKecamatanList();
  const forecastQuery = useForecast({
    horizon_days: horizon,
    kecamatan_id: kecamatanFilter || undefined,
  });

  const days = forecastQuery.data?.days ?? [];

  const activeDay = useMemo(() => {
    const list = forecastQuery.data?.days ?? [];
    return list.find((d) => d.forecast_date === expandedDate) ?? list[0];
  }, [forecastQuery.data, expandedDate]);

  async function handleExportClick() {
    setIsExporting(true);
    setExportError(null);
    try {
      await downloadForecastXlsx();
    } catch (err) {
      setExportError(extractApiError(err));
    } finally {
      setIsExporting(false);
    }
  }

  return (
    <>
      <TopBar
        title="Forecast table"
        subtitle="7–30 day rolling forecast, per kecamatan and date"
        actions={
          <div className="flex items-center gap-2">
            <div className="flex overflow-hidden rounded-md border border-surface-300">
              {HORIZON_OPTIONS.map((h) => (
                <button
                  key={h}
                  onClick={() => setHorizon(h)}
                  className={`px-3 py-1.5 text-[12.5px] font-medium transition-all duration-200 ${
                    horizon === h ? "bg-brand-600 text-white" : "bg-white text-ink-600 hover:bg-surface-50"
                  }`}
                >
                  {h}d
                </button>
              ))}
            </div>
            <Button
              variant="secondary"
              size="sm"
              icon={<Download className="h-3.5 w-3.5" />}
              loading={isExporting}
              onClick={handleExportClick}
            >
              {isExporting ? "Exporting…" : "Export Excel"}
            </Button>
          </div>
        }
      />

      {exportError && (
        <div className="px-8 pt-4">
          <p className="text-[12.5px] text-risk-critical">Export failed: {exportError}</p>
        </div>
      )}

      <div className="flex-1 overflow-y-auto px-8 py-6">
        {forecastQuery.isError ? (
          <ErrorState message={extractApiError(forecastQuery.error)} onRetry={() => forecastQuery.refetch()} />
        ) : (
          <div className="space-y-5">
            {/* Filter bar */}
            <div className="flex items-center gap-3 rounded-lg border border-surface-200 bg-white px-4 py-3">
              <Filter className="h-4 w-4 text-ink-400" strokeWidth={1.8} />
              <select
                value={kecamatanFilter}
                onChange={(e) => setKecamatanFilter(e.target.value)}
                className="h-8 rounded-md border border-surface-300 bg-white px-2.5 text-[13px] text-ink-700 transition-colors duration-150 focus:border-brand-400"
              >
                <option value="">All 44 kecamatan</option>
                {kecamatanQuery.data?.map((k) => (
                  <option key={k.id} value={k.id}>
                    {k.name}
                  </option>
                ))}
              </select>
              {kecamatanFilter && (
                <button
                  onClick={() => setKecamatanFilter("")}
                  className="flex items-center gap-1 text-[12.5px] text-ink-500 transition-colors hover:text-ink-700"
                >
                  <X className="h-3.5 w-3.5" /> Clear filter
                </button>
              )}
            </div>

            {/* Day tabs */}
            {forecastQuery.isLoading ? (
              <Panel>
                <PanelSkeleton rows={6} />
              </Panel>
            ) : (
              <>
                <div className="flex flex-wrap gap-2">
                  {days.map((d) => {
                    const isActive = (activeDay?.forecast_date ?? days[0]?.forecast_date) === d.forecast_date;
                    return (
                      <button
                        key={d.forecast_date}
                        onClick={() => setExpandedDate(d.forecast_date)}
                        className={`relative flex flex-col rounded-md border px-3.5 py-2 text-left transition-colors duration-200 ${
                          isActive ? "border-brand-400" : "border-surface-200 bg-white hover:border-surface-300"
                        }`}
                      >
                        {isActive && (
                          <motion.div
                            layoutId="forecast-day-highlight"
                            className="absolute inset-0 rounded-md bg-brand-100/60"
                            transition={railSpring}
                          />
                        )}
                        <span className="relative text-[11px] font-medium uppercase tracking-wide text-ink-400">
                          {d.day_of_week.slice(0, 3)}
                        </span>
                        <span className="relative font-mono text-[12.5px] font-semibold text-ink-800">
                          {new Date(`${d.forecast_date}T00:00:00`).toLocaleDateString("en-GB", {
                            day: "2-digit",
                            month: "short",
                          })}
                        </span>
                        <span
                          className="relative mt-1 text-[11px] font-medium"
                          style={{ color: "var(--color-risk-" + d.citywide_risk_level + ")" }}
                        >
                          {formatTonnes(d.total_volume_tonnes)}
                        </span>
                      </button>
                    );
                  })}
                </div>

                <AnimatePresence mode="wait">
                  {activeDay && (
                    <motion.div
                      key={activeDay.forecast_date}
                      initial={{ opacity: 0, y: 6 }}
                      animate={{ opacity: 1, y: 0 }}
                      exit={{ opacity: 0 }}
                      transition={{ duration: 0.25, ease: [0.2, 0.7, 0.2, 1] }}
                    >
                      <Panel
                        interactive
                        title={formatDateLong(activeDay.forecast_date)}
                        subtitle={`Citywide: ${formatTonnes(activeDay.total_volume_tonnes)} · ${activeDay.kecamatan.length} kecamatan`}
                        action={<RiskChip level={activeDay.citywide_risk_level} />}
                        padded={false}
                      >
                        {activeDay.active_events.length > 0 && (
                          <div className="flex flex-wrap gap-2 border-b border-surface-100 px-5 py-3">
                            {activeDay.active_events.map((ev) => (
                              <span
                                key={ev.id}
                                className="rounded-full border border-brand-300 bg-brand-100 px-2.5 py-1 text-[11.5px] font-medium text-brand-700"
                              >
                                {ev.name}
                              </span>
                            ))}
                          </div>
                        )}

                        <div className="max-h-[520px] overflow-y-auto">
                          <table className="w-full text-left text-[13px]">
                            <thead className="sticky top-0 bg-white">
                              <tr className="border-b border-surface-100 text-[11.5px] uppercase tracking-wide text-ink-400">
                                <th className="px-5 py-3 font-medium">Kecamatan</th>
                                <th className="px-5 py-3 font-medium">Municipality</th>
                                <th className="px-5 py-3 font-medium">Predicted volume</th>
                                <th className="px-5 py-3 font-medium">95% CI</th>
                                <th className="px-5 py-3 font-medium">Multiplier</th>
                                <th className="px-5 py-3 font-medium">Risk</th>
                              </tr>
                            </thead>
                            <tbody>
                              {[...activeDay.kecamatan]
                                .sort((a, b) => b.predicted_volume_tonnes - a.predicted_volume_tonnes)
                                .map((k) => (
                                  <tr
                                    key={k.kecamatan_id}
                                    className="border-b border-surface-100 transition-colors duration-150 last:border-0 hover:bg-surface-50"
                                  >
                                    <td className="px-5 py-3 font-medium text-ink-900">{k.kecamatan_name}</td>
                                    <td className="px-5 py-3 text-ink-500">{k.municipality_id.toUpperCase()}</td>
                                    <td className="px-5 py-3 font-mono tabular-nums text-ink-800">
                                      {formatTonnes(k.predicted_volume_tonnes)}
                                    </td>
                                    <td className="px-5 py-3 font-mono text-[12px] tabular-nums text-ink-400">
                                      {k.ci_lower_tonnes.toFixed(0)}–{k.ci_upper_tonnes.toFixed(0)}
                                    </td>
                                    <td className="px-5 py-3 font-mono tabular-nums text-ink-500">
                                      {k.demand_multiplier.toFixed(2)}×
                                    </td>
                                    <td className="px-5 py-3">
                                      <RiskChip level={k.risk_level} />
                                    </td>
                                  </tr>
                                ))}
                            </tbody>
                          </table>
                        </div>
                      </Panel>
                    </motion.div>
                  )}
                </AnimatePresence>
              </>
            )}
          </div>
        )}
      </div>
    </>
  );
}
