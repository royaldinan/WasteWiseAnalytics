import { useState } from "react";
import { motion } from "framer-motion";
import { CalendarDays, Truck, Users2 } from "lucide-react";
import { TopBar } from "@/components/layout/TopBar";
import { Panel } from "@/components/ui/Panel";
import { RiskChip } from "@/components/ui/RiskChip";
import { PanelSkeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/ErrorState";
import { useManHour, useMunicipalities } from "@/hooks/useApi";
import { formatDateLong, formatInteger, formatTonnes } from "@/lib/format";
import { staggerFadeUp } from "@/lib/motion";
import { extractApiError } from "@/api/client";

export function ManHourPage() {
  const today = new Date().toISOString().slice(0, 10);
  const [targetDate, setTargetDate] = useState<string>("");
  const [municipalityId, setMunicipalityId] = useState<string>("");

  const municipalitiesQuery = useMunicipalities();
  const manHourQuery = useManHour({
    target_date: targetDate || undefined,
    municipality_id: municipalityId || undefined,
  });

  const data = manHourQuery.data;

  return (
    <>
      <TopBar
        title="Man-hour & fleet"
        subtitle="Workforce hours and truck requirements per kecamatan"
        actions={
          <div className="flex items-center gap-2">
            <select
              value={municipalityId}
              onChange={(e) => setMunicipalityId(e.target.value)}
              className="h-9 rounded-md border border-surface-300 bg-white px-2.5 text-[12.5px] text-ink-700 transition-colors duration-150 hover:border-surface-300 focus:border-brand-400"
            >
              <option value="">All municipalities</option>
              {municipalitiesQuery.data?.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </select>
            <label className="flex items-center gap-2 rounded-md border border-surface-300 bg-white px-3 py-1.5 text-[12.5px] text-ink-700 transition-colors duration-150 focus-within:border-brand-400">
              <CalendarDays className="h-3.5 w-3.5 text-ink-400" />
              <input
                type="date"
                min={today}
                value={targetDate}
                onChange={(e) => setTargetDate(e.target.value)}
                className="bg-transparent outline-none"
              />
            </label>
          </div>
        }
      />

      <div className="flex-1 overflow-y-auto px-8 py-6">
        {manHourQuery.isError ? (
          <ErrorState message={extractApiError(manHourQuery.error)} onRetry={() => manHourQuery.refetch()} />
        ) : manHourQuery.isLoading || !data ? (
          <Panel>
            <PanelSkeleton rows={8} />
          </Panel>
        ) : (
          <div className="space-y-5">
            {/* Summary cards */}
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <motion.div
                variants={staggerFadeUp}
                initial="hidden"
                animate="show"
                custom={0}
                className="surface-interactive rounded-lg border border-surface-200 bg-white p-5"
              >
                <div className="flex items-center gap-2 text-ink-500">
                  <Users2 className="h-4 w-4" strokeWidth={1.8} />
                  <span className="text-[12.5px] font-medium">Total worker-hours</span>
                </div>
                <p className="mt-2.5 font-display text-[26px] font-semibold text-ink-900 tabular-nums">
                  {formatInteger(data.total_worker_hours)}
                </p>
                <p className="mt-1.5 text-[12px] text-ink-400">
                  at {data.rate_tonnes_per_worker_hour} t/worker-hour
                </p>
              </motion.div>
              <motion.div
                variants={staggerFadeUp}
                initial="hidden"
                animate="show"
                custom={1}
                className="surface-interactive rounded-lg border border-surface-200 bg-white p-5"
              >
                <div className="flex items-center gap-2 text-ink-500">
                  <Truck className="h-4 w-4" strokeWidth={1.8} />
                  <span className="text-[12.5px] font-medium">Trucks required</span>
                </div>
                <p className="mt-2.5 font-display text-[26px] font-semibold text-ink-900 tabular-nums">
                  {formatInteger(data.total_trucks)}
                </p>
                <p className="mt-1.5 text-[12px] text-ink-400">
                  {data.truck_capacity_tonnes}t × {data.truck_trips_per_day} trips/day
                </p>
              </motion.div>
              <motion.div
                variants={staggerFadeUp}
                initial="hidden"
                animate="show"
                custom={2}
                className="surface-interactive rounded-lg border border-surface-200 bg-white p-5"
              >
                <div className="flex items-center gap-2 text-ink-500">
                  <CalendarDays className="h-4 w-4" strokeWidth={1.8} />
                  <span className="text-[12.5px] font-medium">Planning date</span>
                </div>
                <p className="mt-2.5 font-display text-[20px] font-semibold text-ink-900">
                  {formatDateLong(data.forecast_date)}
                </p>
                <p className="mt-1.5 text-[12px] text-ink-400">{data.rows.length} kecamatan in scope</p>
              </motion.div>
            </div>

            <motion.div variants={staggerFadeUp} initial="hidden" animate="show" custom={3}>
              <Panel interactive title="Per-kecamatan breakdown" subtitle="Sorted by volume, descending" padded={false}>
                <table className="w-full text-left text-[13px]">
                  <thead>
                    <tr className="border-b border-surface-100 text-[11.5px] uppercase tracking-wide text-ink-400">
                      <th className="px-5 py-3 font-medium">Kecamatan</th>
                      <th className="px-5 py-3 font-medium">Municipality</th>
                      <th className="px-5 py-3 font-medium">Volume</th>
                      <th className="px-5 py-3 font-medium">Worker-hours</th>
                      <th className="px-5 py-3 font-medium">Trucks</th>
                      <th className="px-5 py-3 font-medium">Risk</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.rows.map((row) => (
                      <tr
                        key={row.kecamatan_id}
                        className="border-b border-surface-100 transition-colors duration-150 last:border-0 hover:bg-surface-50"
                      >
                        <td className="px-5 py-3 font-medium text-ink-900">{row.kecamatan_name}</td>
                        <td className="px-5 py-3 text-ink-500">{row.municipality_id.toUpperCase()}</td>
                        <td className="px-5 py-3 font-mono tabular-nums text-ink-800">
                          {formatTonnes(row.predicted_volume_tonnes)}
                        </td>
                        <td className="px-5 py-3 font-mono tabular-nums text-ink-700">
                          {row.worker_hours_required.toFixed(1)}
                        </td>
                        <td className="px-5 py-3 font-mono tabular-nums text-ink-700">{row.trucks_required}</td>
                        <td className="px-5 py-3">
                          <RiskChip level={row.risk_level} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Panel>
            </motion.div>
          </div>
        )}
      </div>
    </>
  );
}
