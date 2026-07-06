import { useMemo, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { CalendarDays, Gauge, Info, Sparkles, Truck, Users2, Warehouse } from "lucide-react";
import { TopBar } from "@/components/layout/TopBar";
import { Panel } from "@/components/ui/Panel";
import { Button } from "@/components/ui/Button";
import { RiskChip } from "@/components/ui/RiskChip";
import { useEventTypes, useKecamatanList, useRunSimulation } from "@/hooks/useApi";
import { formatInteger, formatTonnes } from "@/lib/format";
import { staggerFadeUp, staggerFadeIn } from "@/lib/motion";
import { extractApiError } from "@/api/client";
import type { RiskSource, SimulatorResponse } from "@/types/api";

const RISK_SOURCE_OPTIONS: { value: RiskSource; label: string; hint: string }[] = [
  { value: "public_calendar", label: "Public calendar", hint: "Official DKI/Keppres listing" },
  { value: "verified_permit", label: "Verified permit", hint: "Formal crowd permit on file" },
  { value: "organiser_estimate", label: "Organiser estimate", hint: "Unverified planner estimate" },
];

function ResultMetric({
  icon: Icon,
  label,
  value,
  hint,
  index = 0,
}: {
  icon: typeof Gauge;
  label: string;
  value: string;
  hint?: string;
  index?: number;
}) {
  return (
    <motion.div
      variants={staggerFadeIn}
      initial="hidden"
      animate="show"
      custom={index}
      className="surface-interactive rounded-md bg-surface-50 px-4 py-3.5"
    >
      <div className="flex items-center gap-1.5 text-ink-500">
        <Icon className="h-3.5 w-3.5" strokeWidth={1.8} />
        <span className="text-[11.5px] font-medium">{label}</span>
      </div>
      <p className="mt-1.5 font-display text-[19px] font-semibold text-ink-900 tabular-nums">{value}</p>
      {hint && <p className="mt-0.5 text-[11px] text-ink-400">{hint}</p>}
    </motion.div>
  );
}

export function SimulatorPage() {
  const eventTypesQuery = useEventTypes();
  const kecamatanQuery = useKecamatanList();
  const runSimulation = useRunSimulation();

  const [eventType, setEventType] = useState("concert");
  const [crowdSize, setCrowdSize] = useState(80000);
  const [durationHours, setDurationHours] = useState(6);
  const [locationScope, setLocationScope] = useState("citywide");
  const [riskSource, setRiskSource] = useState<RiskSource>("organiser_estimate");
  const [targetDate, setTargetDate] = useState<string>("");

  const [result, setResult] = useState<SimulatorResponse | null>(null);

  const eventConfig = eventTypesQuery.data?.[eventType];

  const eventTypeEntries = useMemo(
    () => Object.entries(eventTypesQuery.data ?? {}),
    [eventTypesQuery.data],
  );

  async function handleRun() {
    try {
      const res = await runSimulation.mutateAsync({
        body: {
          event_type: eventType,
          crowd_size: crowdSize,
          duration_hours: durationHours,
          location_scope: locationScope,
          risk_source: riskSource,
        },
        targetDate: targetDate || undefined,
      });
      setResult(res);
    } catch {
      // error surfaced via runSimulation.error below
    }
  }

  return (
    <>
      <TopBar
        title="Simulator"
        subtitle="Model waste, workforce, and fleet impact of a crowd event before it happens"
      />

      <div className="flex-1 overflow-y-auto px-8 py-6">
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-5">
          {/* Form */}
          <motion.div
            variants={staggerFadeUp}
            initial="hidden"
            animate="show"
            custom={0}
            className="lg:col-span-2"
          >
          <Panel title="Scenario" subtitle="Configure the event to model">
            <div className="space-y-4">
              <div>
                <label className="mb-1.5 block text-[13px] font-medium text-ink-700">Event type</label>
                <select
                  value={eventType}
                  onChange={(e) => setEventType(e.target.value)}
                  className="h-10 w-full rounded-md border border-surface-300 bg-white px-3 text-[14px] text-ink-900"
                >
                  {eventTypeEntries.map(([key, cfg]) => (
                    <option key={key} value={key}>
                      {cfg.icon} {cfg.label}
                    </option>
                  ))}
                </select>
                {eventConfig && (
                  <p className="mt-1.5 flex items-center gap-1 text-[12px] text-ink-400">
                    <Info className="h-3 w-3" />
                    Typical multiplier {eventConfig.multiplier}× · default footfall{" "}
                    {formatInteger(eventConfig.default_footfall)}
                  </p>
                )}
              </div>

              <div>
                <label className="mb-1.5 block text-[13px] font-medium text-ink-700">
                  Crowd size — {formatInteger(crowdSize)} people
                </label>
                <input
                  type="range"
                  min={1000}
                  max={9000000}
                  step={1000}
                  value={crowdSize}
                  onChange={(e) => setCrowdSize(Number(e.target.value))}
                  className="w-full accent-brand-600"
                />
                <input
                  type="number"
                  min={1}
                  value={crowdSize}
                  onChange={(e) => setCrowdSize(Number(e.target.value))}
                  className="mt-2 h-9 w-full rounded-md border border-surface-300 bg-white px-3 text-[13.5px] text-ink-900"
                />
              </div>

              <div>
                <label className="mb-1.5 block text-[13px] font-medium text-ink-700">
                  Duration — {durationHours}h
                </label>
                <input
                  type="range"
                  min={1}
                  max={72}
                  value={durationHours}
                  onChange={(e) => setDurationHours(Number(e.target.value))}
                  className="w-full accent-brand-600"
                />
              </div>

              <div>
                <label className="mb-1.5 block text-[13px] font-medium text-ink-700">Location scope</label>
                <select
                  value={locationScope}
                  onChange={(e) => setLocationScope(e.target.value)}
                  className="h-10 w-full rounded-md border border-surface-300 bg-white px-3 text-[14px] text-ink-900"
                >
                  <option value="citywide">Citywide</option>
                  {kecamatanQuery.data?.map((k) => (
                    <option key={k.id} value={k.id}>
                      {k.name}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="mb-1.5 block text-[13px] font-medium text-ink-700">Risk source</label>
                <div className="space-y-1.5">
                  {RISK_SOURCE_OPTIONS.map((opt) => (
                    <label
                      key={opt.value}
                      className={`flex cursor-pointer items-start gap-2.5 rounded-md border px-3 py-2 transition-colors ${
                        riskSource === opt.value
                          ? "border-brand-400 bg-brand-100/50"
                          : "border-surface-200 hover:bg-surface-50"
                      }`}
                    >
                      <input
                        type="radio"
                        name="risk_source"
                        className="mt-0.5 accent-brand-600"
                        checked={riskSource === opt.value}
                        onChange={() => setRiskSource(opt.value)}
                      />
                      <span>
                        <span className="block text-[13px] font-medium text-ink-800">{opt.label}</span>
                        <span className="block text-[11.5px] text-ink-400">{opt.hint}</span>
                      </span>
                    </label>
                  ))}
                </div>
              </div>

              <div>
                <label className="mb-1.5 flex items-center gap-1.5 text-[13px] font-medium text-ink-700">
                  <CalendarDays className="h-3.5 w-3.5 text-ink-400" />
                  Applies to date (optional)
                </label>
                <input
                  type="date"
                  value={targetDate}
                  onChange={(e) => setTargetDate(e.target.value)}
                  className="h-10 w-full rounded-md border border-surface-300 bg-white px-3 text-[14px] text-ink-900"
                />
              </div>

              <Button
                onClick={handleRun}
                loading={runSimulation.isPending}
                icon={<Sparkles className="h-4 w-4" />}
                className="w-full"
              >
                Run simulation
              </Button>

              {runSimulation.isError && (
                <p className="rounded-md border border-risk-critical-line bg-risk-critical-bg px-3 py-2 text-[12.5px] text-risk-critical">
                  {extractApiError(runSimulation.error)}
                </p>
              )}
            </div>
          </Panel>
          </motion.div>

          {/* Results */}
          <motion.div variants={staggerFadeUp} initial="hidden" animate="show" custom={1} className="lg:col-span-3">
          <Panel
            interactive
            title="Impact estimate"
            subtitle={result ? "Based on your scenario above" : "Run a simulation to see results"}
          >
            <AnimatePresence mode="wait">
              {!result ? (
                <motion.div
                  key="empty"
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  transition={{ duration: 0.2, ease: [0.2, 0.7, 0.2, 1] }}
                  className="flex h-[420px] flex-col items-center justify-center gap-3 text-center"
                >
                  <div className="flex h-12 w-12 items-center justify-center rounded-full bg-surface-100 text-ink-300">
                    <Gauge className="h-6 w-6" strokeWidth={1.5} />
                  </div>
                  <p className="max-w-xs text-[13px] text-ink-400">
                    Configure a scenario on the left and run the simulation to see waste, workforce, and fleet
                    impact estimates.
                  </p>
                </motion.div>
              ) : (
                <motion.div
                  key="result"
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0 }}
                  transition={{ duration: 0.32, ease: [0.2, 0.7, 0.2, 1] }}
                >
                  <div className="surface-interactive flex items-start justify-between rounded-md border border-brand-300 bg-brand-100/50 px-4 py-3.5">
                    <div>
                      <p className="text-[11.5px] font-medium uppercase tracking-wide text-brand-700">
                        {result.event_label}
                      </p>
                      <p className="mt-1 font-display text-2xl font-semibold text-ink-900 tabular-nums">
                        {formatTonnes(result.total_day_volume_tonnes)}
                      </p>
                      <p className="text-[12px] text-ink-500">total citywide volume that day</p>
                    </div>
                    <RiskChip level={result.risk_level} />
                  </div>

                  <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3">
                    <ResultMetric
                      index={0}
                      icon={Sparkles}
                      label="Additional waste"
                      value={formatTonnes(result.total_additional_tonnes)}
                      hint={`Event: ${formatTonnes(result.event_waste_tonnes)}`}
                    />
                    <ResultMetric
                      index={1}
                      icon={Gauge}
                      label="Baseline impact"
                      value={formatTonnes(result.baseline_impact_tonnes)}
                    />
                    <ResultMetric
                      index={2}
                      icon={Users2}
                      label="Worker-hours"
                      value={result.worker_hours_required.toFixed(1)}
                      hint={`${result.temporary_workers_recommended} temp workers rec.`}
                    />
                    <ResultMetric
                      index={3}
                      icon={Truck}
                      label="Trucks required"
                      value={String(result.trucks_required)}
                      hint={`+${result.standby_trucks_recommended} standby rec.`}
                    />
                    <ResultMetric
                      index={4}
                      icon={Warehouse}
                      label="TPS facilities"
                      value={String(result.tps_facilities_required)}
                    />
                    <ResultMetric
                      index={5}
                      icon={Truck}
                      label="Overflow trucks"
                      value={String(result.overflow_trucks_recommended)}
                      hint="Recommended on standby"
                    />
                  </div>

                  <div className="mt-4 rounded-md bg-surface-50 px-4 py-3">
                    <p className="text-[11.5px] font-medium uppercase tracking-wide text-ink-400">
                      Calculation basis
                    </p>
                    <p className="mt-1.5 text-[12.5px] leading-relaxed text-ink-600">{result.calculation_basis}</p>
                  </div>
                </motion.div>
              )}
            </AnimatePresence>
          </Panel>
          </motion.div>
        </div>
      </div>
    </>
  );
}
