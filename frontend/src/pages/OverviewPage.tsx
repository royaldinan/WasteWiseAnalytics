import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { motion } from "framer-motion";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowUpRight, CalendarClock, Gauge, TrendingUp, Truck, Users2 } from "lucide-react";
import { TopBar } from "@/components/layout/TopBar";
import { Panel } from "@/components/ui/Panel";
import { PanelSkeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/ErrorState";
import { RiskChip } from "@/components/ui/RiskChip";
import { useForecast, useManHour, useUpcomingEvents } from "@/hooks/useApi";
import {
  formatDateLong,
  formatDateShort,
  formatInteger,
  formatTonnes,
} from "@/lib/format";
import { staggerFadeUp, staggerFadeIn } from "@/lib/motion";
import { extractApiError } from "@/api/client";

const HORIZON_OPTIONS = [7, 14, 30] as const;

function KpiCard({
  icon: Icon,
  label,
  value,
  hint,
  index,
}: {
  icon: typeof Gauge;
  label: string;
  value: string;
  hint?: string;
  index: number;
}) {
  return (
    <motion.div
      variants={staggerFadeUp}
      initial="hidden"
      animate="show"
      custom={index}
      className="surface-interactive rounded-lg border border-surface-200 bg-white p-5 shadow-[var(--shadow-panel)]"
    >
      <div className="flex items-center gap-2 text-ink-500">
        <Icon className="h-4 w-4" strokeWidth={1.8} />
        <span className="text-[12.5px] font-medium">{label}</span>
      </div>
      <p className="mt-2.5 font-display text-[26px] font-semibold leading-none text-ink-900 tabular-nums">
        {value}
      </p>
      {hint && <p className="mt-1.5 text-[12px] text-ink-400">{hint}</p>}
    </motion.div>
  );
}

function TrendTooltip({ active, payload }: any) {
  if (!active || !payload?.length) return null;
  const point = payload[0].payload;
  return (
    <div className="rounded-md border border-surface-200 bg-white px-3 py-2.5 shadow-[var(--shadow-panel-lg)]">
      <p className="text-[12px] font-medium text-ink-700">{formatDateLong(point.forecast_date)}</p>
      <p className="mt-1 font-display text-[15px] font-semibold text-ink-900">
        {formatTonnes(point.total_volume_tonnes)}
      </p>
      <div className="mt-1">
        <RiskChip level={point.citywide_risk_level} />
      </div>
    </div>
  );
}

export function OverviewPage() {
  const [horizon, setHorizon] = useState<(typeof HORIZON_OPTIONS)[number]>(14);

  const forecastQuery = useForecast({ horizon_days: horizon });
  const manHourQuery = useManHour({});
  const eventsQuery = useUpcomingEvents(30);

  const chartData = useMemo(
    () =>
      (forecastQuery.data?.days ?? []).map((d) => ({
        ...d,
        dateLabel: formatDateShort(d.forecast_date),
      })),
    [forecastQuery.data],
  );

  const topRiskKecamatan = useMemo(() => {
    const firstDay = forecastQuery.data?.days?.[0];
    if (!firstDay) return [];
    return [...firstDay.kecamatan]
      .sort((a, b) => b.predicted_volume_tonnes - a.predicted_volume_tonnes)
      .slice(0, 6);
  }, [forecastQuery.data]);

  const meta = forecastQuery.data?.meta;
  const tomorrow = forecastQuery.data?.days?.[0];

  return (
    <>
      <TopBar
        title="Overview"
        subtitle={meta ? `Model ${meta.model_version} · trained on ${meta.n_training_samples.toLocaleString()} samples` : undefined}
        actions={
          <div className="flex overflow-hidden rounded-md border border-surface-300">
            {HORIZON_OPTIONS.map((h) => (
              <button
                key={h}
                onClick={() => setHorizon(h)}
                className={`px-3 py-1.5 text-[12.5px] font-medium transition-all duration-200 ${
                  horizon === h
                    ? "bg-brand-600 text-white"
                    : "bg-white text-ink-600 hover:bg-surface-50"
                }`}
              >
                {h}d
              </button>
            ))}
          </div>
        }
      />

      <div className="flex-1 overflow-y-auto px-8 py-6">
        {forecastQuery.isError ? (
          <ErrorState
            message={extractApiError(forecastQuery.error)}
            onRetry={() => forecastQuery.refetch()}
          />
        ) : (
          <>
            {/* KPI row */}
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
              {forecastQuery.isLoading || !tomorrow ? (
                Array.from({ length: 4 }).map((_, i) => (
                  <div key={i} className="rounded-lg border border-surface-200 bg-white p-5">
                    <PanelSkeleton rows={2} />
                  </div>
                ))
              ) : (
                <>
                  <KpiCard
                    index={0}
                    icon={TrendingUp}
                    label="Tomorrow's citywide volume"
                    value={formatTonnes(tomorrow.total_volume_tonnes)}
                    hint={formatDateLong(tomorrow.forecast_date)}
                  />
                  <KpiCard
                    index={1}
                    icon={Gauge}
                    label="Model accuracy (RMSE)"
                    value={meta ? meta.rmse.toFixed(3) : "—"}
                    hint={meta ? `Target ≤ ${meta.target_rmse} · benchmark ${meta.benchmark_rmse}` : undefined}
                  />
                  <KpiCard
                    index={2}
                    icon={Users2}
                    label="Worker-hours needed tomorrow"
                    value={manHourQuery.data ? formatInteger(manHourQuery.data.total_worker_hours) : "—"}
                    hint={manHourQuery.data ? `${formatInteger(manHourQuery.data.total_trucks)} trucks` : undefined}
                  />
                  <KpiCard
                    index={3}
                    icon={CalendarClock}
                    label="Upcoming events (30d)"
                    value={eventsQuery.data ? String(eventsQuery.data.length) : "—"}
                    hint="Affecting demand forecast"
                  />
                </>
              )}
            </div>

            {/* Trend chart */}
            <motion.div variants={staggerFadeUp} initial="hidden" animate="show" custom={4}>
              <Panel
                className="mt-5"
                interactive
                title="Citywide waste volume forecast"
                subtitle={`${horizon}-day rolling horizon, 44 kecamatan aggregated`}
                action={
                  <Link
                    to="/forecast"
                    className="flex items-center gap-1 text-[12.5px] font-medium text-brand-600 transition-colors hover:text-brand-700"
                  >
                    Full table <ArrowUpRight className="h-3.5 w-3.5" />
                  </Link>
                }
              >
                {forecastQuery.isLoading ? (
                  <PanelSkeleton rows={5} />
                ) : (
                  <div className="h-[280px] w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <AreaChart data={chartData} margin={{ top: 8, right: 8, left: -12, bottom: 0 }}>
                        <defs>
                          <linearGradient id="volumeGradient" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stopColor="#1e4b8f" stopOpacity={0.28} />
                            <stop offset="100%" stopColor="#1e4b8f" stopOpacity={0.02} />
                          </linearGradient>
                        </defs>
                        <CartesianGrid strokeDasharray="3 3" stroke="#e2e7ee" vertical={false} />
                        <XAxis
                          dataKey="dateLabel"
                          tick={{ fontSize: 11.5, fill: "#5b6b82" }}
                          axisLine={{ stroke: "#e2e7ee" }}
                          tickLine={false}
                        />
                        <YAxis
                          tick={{ fontSize: 11.5, fill: "#5b6b82" }}
                          axisLine={false}
                          tickLine={false}
                          width={54}
                          tickFormatter={(v) => `${Math.round(v / 1000)}k`}
                        />
                        <Tooltip content={<TrendTooltip />} />
                        <Area
                          type="monotone"
                          dataKey="total_volume_tonnes"
                          stroke="#1e4b8f"
                          strokeWidth={2}
                          fill="url(#volumeGradient)"
                          animationDuration={900}
                          animationEasing="ease-out"
                        />
                      </AreaChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </Panel>
            </motion.div>

            <div className="mt-5 grid grid-cols-1 gap-5 lg:grid-cols-5">
              {/* Top-risk kecamatan */}
              <motion.div
                variants={staggerFadeUp}
                initial="hidden"
                animate="show"
                custom={5}
                className="lg:col-span-3"
              >
                <Panel
                  interactive
                  title="Highest-volume kecamatan tomorrow"
                  subtitle="Sorted by predicted tonnage"
                  action={
                    <Link
                      to="/heatmap"
                      className="flex items-center gap-1 text-[12.5px] font-medium text-brand-600 transition-colors hover:text-brand-700"
                    >
                      View map <ArrowUpRight className="h-3.5 w-3.5" />
                    </Link>
                  }
                  padded={false}
                >
                  {forecastQuery.isLoading ? (
                    <div className="p-5">
                      <PanelSkeleton rows={5} />
                    </div>
                  ) : (
                    <table className="w-full text-left text-[13px]">
                      <thead>
                        <tr className="border-b border-surface-100 text-[11.5px] uppercase tracking-wide text-ink-400">
                          <th className="px-5 py-3 font-medium">Kecamatan</th>
                          <th className="px-5 py-3 font-medium">Volume</th>
                          <th className="px-5 py-3 font-medium">Risk</th>
                        </tr>
                      </thead>
                      <tbody>
                        {topRiskKecamatan.map((k, i) => (
                          <motion.tr
                            key={k.kecamatan_id}
                            variants={staggerFadeIn}
                            initial="hidden"
                            animate="show"
                            custom={i}
                            className="border-b border-surface-100 transition-colors duration-150 last:border-0 hover:bg-surface-50"
                          >
                            <td className="px-5 py-3">
                              <p className="font-medium text-ink-900">{k.kecamatan_name}</p>
                              <p className="text-[11.5px] text-ink-400">{k.municipality_id.toUpperCase()}</p>
                            </td>
                            <td className="px-5 py-3 font-mono tabular-nums text-ink-700">
                              {formatTonnes(k.predicted_volume_tonnes)}
                            </td>
                            <td className="px-5 py-3">
                              <RiskChip level={k.risk_level} />
                            </td>
                          </motion.tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                </Panel>
              </motion.div>

              {/* Upcoming events */}
              <motion.div
                variants={staggerFadeUp}
                initial="hidden"
                animate="show"
                custom={6}
                className="lg:col-span-2"
              >
                <Panel
                  interactive
                  title="Upcoming events"
                  subtitle="Next 30 days"
                  action={
                    <Link
                      to="/events"
                      className="flex items-center gap-1 text-[12.5px] font-medium text-brand-600 transition-colors hover:text-brand-700"
                    >
                      Calendar <ArrowUpRight className="h-3.5 w-3.5" />
                    </Link>
                  }
                >
                  {eventsQuery.isLoading ? (
                    <PanelSkeleton rows={4} />
                  ) : eventsQuery.data && eventsQuery.data.length > 0 ? (
                    <ul className="space-y-3">
                      {eventsQuery.data.slice(0, 5).map((ev, i) => (
                        <motion.li
                          key={ev.id}
                          variants={staggerFadeIn}
                          initial="hidden"
                          animate="show"
                          custom={i}
                          className="flex items-start gap-3 rounded-md px-1.5 py-1 -mx-1.5 transition-colors duration-150 hover:bg-surface-50"
                        >
                          <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-surface-100 text-[15px]">
                            {"🗓️"}
                          </div>
                          <div className="min-w-0 flex-1">
                            <p className="truncate text-[13px] font-medium text-ink-900">{ev.name}</p>
                            <p className="text-[11.5px] text-ink-400">
                              {formatDateLong(ev.event_date)}
                              {ev.location ? ` · ${ev.location}` : ""}
                            </p>
                          </div>
                        </motion.li>
                      ))}
                    </ul>
                  ) : (
                    <p className="py-6 text-center text-[13px] text-ink-400">No events scheduled.</p>
                  )}
                </Panel>
              </motion.div>
            </div>

            <motion.div
              variants={staggerFadeUp}
              initial="hidden"
              animate="show"
              custom={7}
              className="surface-interactive mt-5 flex items-center justify-between rounded-lg border border-dashed border-surface-300 bg-white px-5 py-4"
            >
              <div className="flex items-center gap-3">
                <Truck className="h-4 w-4 text-ink-400" strokeWidth={1.8} />
                <p className="text-[13px] text-ink-500">
                  Need to plan for a specific concert, holiday, or crowd event?
                </p>
              </div>
              <Link
                to="/simulator"
                className="flex items-center gap-1 text-[12.5px] font-semibold text-brand-600 transition-colors hover:text-brand-700"
              >
                Open Simulator <ArrowUpRight className="h-3.5 w-3.5" />
              </Link>
            </motion.div>
          </>
        )}
      </div>
    </>
  );
}
