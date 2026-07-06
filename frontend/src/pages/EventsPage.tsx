import { useState, type FormEvent } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { CalendarPlus, MapPin, Trash2, Users } from "lucide-react";
import { TopBar } from "@/components/layout/TopBar";
import { Panel } from "@/components/ui/Panel";
import { Button } from "@/components/ui/Button";
import { PanelSkeleton } from "@/components/ui/Skeleton";
import { ErrorState } from "@/components/ui/ErrorState";
import { useCreateEvent, useDeleteEvent, useEventTypes, useEvents, useKecamatanList } from "@/hooks/useApi";
import { useAuthStore } from "@/store/auth";
import { formatDateLong, formatInteger } from "@/lib/format";
import { staggerFadeIn } from "@/lib/motion";
import { extractApiError } from "@/api/client";
import type { RiskSource } from "@/types/api";

const RISK_SOURCE_LABEL: Record<string, string> = {
  public_calendar: "Public calendar",
  verified_permit: "Verified permit",
  organiser_estimate: "Organiser estimate",
};

export function EventsPage() {
  const user = useAuthStore((s) => s.user);
  const canManage = user?.role === "admin" || user?.role === "planner";

  const [showForm, setShowForm] = useState(false);
  const [eventDate, setEventDate] = useState("");
  const [eventType, setEventType] = useState("concert");
  const [name, setName] = useState("");
  const [location, setLocation] = useState("");
  const [affectedKecamatanId, setAffectedKecamatanId] = useState("");
  const [estimatedFootfall, setEstimatedFootfall] = useState<string>("");
  const [riskSource, setRiskSource] = useState<RiskSource>("organiser_estimate");
  const [formError, setFormError] = useState<string | null>(null);

  const eventTypesQuery = useEventTypes();
  const kecamatanQuery = useKecamatanList();
  const eventsQuery = useEvents({});
  const createEvent = useCreateEvent();
  const deleteEvent = useDeleteEvent();

  function resetForm() {
    setEventDate("");
    setName("");
    setLocation("");
    setAffectedKecamatanId("");
    setEstimatedFootfall("");
    setFormError(null);
  }

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    setFormError(null);
    try {
      await createEvent.mutateAsync({
        event_date: eventDate,
        event_type: eventType,
        name,
        location: location || undefined,
        affected_kecamatan_id: affectedKecamatanId || undefined,
        estimated_footfall: estimatedFootfall ? Number(estimatedFootfall) : undefined,
        risk_source: riskSource,
      });
      resetForm();
      setShowForm(false);
    } catch (err) {
      setFormError(extractApiError(err));
    }
  }

  async function handleDelete(eventId: string) {
    if (!confirm("Remove this event from the calendar?")) return;
    try {
      await deleteEvent.mutateAsync(eventId);
    } catch (err) {
      alert(extractApiError(err));
    }
  }

  return (
    <>
      <TopBar
        title="Event calendar"
        subtitle="National holidays and planner-entered crowd events feeding the forecast"
        actions={
          canManage ? (
            <Button
              size="sm"
              icon={<CalendarPlus className="h-3.5 w-3.5" />}
              onClick={() => setShowForm((v) => !v)}
            >
              {showForm ? "Close form" : "Add event"}
            </Button>
          ) : undefined
        }
      />

      <div className="flex-1 overflow-y-auto px-8 py-6">
        <div className="space-y-5">
          <AnimatePresence>
            {showForm && canManage && (
              <motion.div
                initial={{ opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: "auto" }}
                exit={{ opacity: 0, height: 0 }}
                transition={{ duration: 0.3, ease: [0.2, 0.7, 0.2, 1] }}
                style={{ overflow: "hidden" }}
              >
                <Panel title="New event" subtitle="Added events immediately affect the forecast for their date">
                  <form onSubmit={handleCreate} className="grid grid-cols-1 gap-4 md:grid-cols-2">
                    <div>
                      <label className="mb-1.5 block text-[13px] font-medium text-ink-700">Event date</label>
                      <input
                        type="date"
                        required
                        value={eventDate}
                        onChange={(e) => setEventDate(e.target.value)}
                        className="h-10 w-full rounded-md border border-surface-300 bg-white px-3 text-[14px] text-ink-900 transition-colors duration-150 focus:border-brand-400"
                      />
                    </div>
                    <div>
                      <label className="mb-1.5 block text-[13px] font-medium text-ink-700">Event type</label>
                      <select
                        value={eventType}
                        onChange={(e) => setEventType(e.target.value)}
                        className="h-10 w-full rounded-md border border-surface-300 bg-white px-3 text-[14px] text-ink-900 transition-colors duration-150 focus:border-brand-400"
                      >
                        {Object.entries(eventTypesQuery.data ?? {}).map(([key, cfg]) => (
                          <option key={key} value={key}>
                            {cfg.icon} {cfg.label}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="md:col-span-2">
                      <label className="mb-1.5 block text-[13px] font-medium text-ink-700">Name</label>
                      <input
                        required
                        value={name}
                        onChange={(e) => setName(e.target.value)}
                        placeholder="e.g. Jakarta Marathon 2026"
                        className="h-10 w-full rounded-md border border-surface-300 bg-white px-3 text-[14px] text-ink-900 placeholder:text-ink-400 transition-colors duration-150 focus:border-brand-400"
                      />
                    </div>
                    <div>
                      <label className="mb-1.5 block text-[13px] font-medium text-ink-700">Location</label>
                      <input
                        value={location}
                        onChange={(e) => setLocation(e.target.value)}
                        placeholder="e.g. GBK Senayan"
                        className="h-10 w-full rounded-md border border-surface-300 bg-white px-3 text-[14px] text-ink-900 placeholder:text-ink-400 transition-colors duration-150 focus:border-brand-400"
                      />
                    </div>
                    <div>
                      <label className="mb-1.5 block text-[13px] font-medium text-ink-700">
                        Affected kecamatan (optional)
                      </label>
                      <select
                        value={affectedKecamatanId}
                        onChange={(e) => setAffectedKecamatanId(e.target.value)}
                        className="h-10 w-full rounded-md border border-surface-300 bg-white px-3 text-[14px] text-ink-900 transition-colors duration-150 focus:border-brand-400"
                      >
                        <option value="">Citywide / unspecified</option>
                        {kecamatanQuery.data?.map((k) => (
                          <option key={k.id} value={k.id}>
                            {k.name}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="mb-1.5 block text-[13px] font-medium text-ink-700">
                        Estimated footfall (optional)
                      </label>
                      <input
                        type="number"
                        min={0}
                        value={estimatedFootfall}
                        onChange={(e) => setEstimatedFootfall(e.target.value)}
                        placeholder="e.g. 80000"
                        className="h-10 w-full rounded-md border border-surface-300 bg-white px-3 text-[14px] text-ink-900 placeholder:text-ink-400 transition-colors duration-150 focus:border-brand-400"
                      />
                    </div>
                    <div>
                      <label className="mb-1.5 block text-[13px] font-medium text-ink-700">Risk source</label>
                      <select
                        value={riskSource}
                        onChange={(e) => setRiskSource(e.target.value as RiskSource)}
                        className="h-10 w-full rounded-md border border-surface-300 bg-white px-3 text-[14px] text-ink-900 transition-colors duration-150 focus:border-brand-400"
                      >
                        {Object.entries(RISK_SOURCE_LABEL).map(([value, label]) => (
                          <option key={value} value={value}>
                            {label}
                          </option>
                        ))}
                      </select>
                    </div>

                    {formError && (
                      <p className="md:col-span-2 rounded-md border border-risk-critical-line bg-risk-critical-bg px-3 py-2 text-[12.5px] text-risk-critical">
                        {formError}
                      </p>
                    )}

                    <div className="flex items-center gap-2 md:col-span-2">
                      <Button type="submit" loading={createEvent.isPending}>
                        Save event
                      </Button>
                      <Button type="button" variant="ghost" onClick={() => setShowForm(false)}>
                        Cancel
                      </Button>
                    </div>
                  </form>
                </Panel>
              </motion.div>
            )}
          </AnimatePresence>

          <Panel interactive title="All events" subtitle={eventsQuery.data ? `${eventsQuery.data.length} entries` : undefined} padded={false}>
            {eventsQuery.isError ? (
              <div className="p-5">
                <ErrorState message={extractApiError(eventsQuery.error)} onRetry={() => eventsQuery.refetch()} />
              </div>
            ) : eventsQuery.isLoading ? (
              <div className="p-5">
                <PanelSkeleton rows={6} />
              </div>
            ) : eventsQuery.data && eventsQuery.data.length > 0 ? (
              <ul className="divide-y divide-surface-100">
                {[...eventsQuery.data]
                  .sort((a, b) => a.event_date.localeCompare(b.event_date))
                  .map((ev, i) => {
                    const cfg = eventTypesQuery.data?.[ev.event_type];
                    return (
                      <motion.li
                        key={ev.id}
                        variants={staggerFadeIn}
                        initial="hidden"
                        animate="show"
                        custom={i}
                        className="flex items-center gap-4 px-5 py-4 transition-colors duration-150 hover:bg-surface-50"
                      >
                        <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-surface-100 text-[18px]">
                          {cfg?.icon ?? "📅"}
                        </div>
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-[13.5px] font-medium text-ink-900">{ev.name}</p>
                          <p className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[12px] text-ink-500">
                            <span>{formatDateLong(ev.event_date)}</span>
                            {ev.location && (
                              <span className="flex items-center gap-1">
                                <MapPin className="h-3 w-3" /> {ev.location}
                              </span>
                            )}
                            {ev.estimated_footfall != null && (
                              <span className="flex items-center gap-1">
                                <Users className="h-3 w-3" /> {formatInteger(ev.estimated_footfall)}
                              </span>
                            )}
                          </p>
                        </div>
                        <span className="hidden shrink-0 rounded-full border border-surface-200 bg-surface-50 px-2.5 py-1 text-[11px] font-medium text-ink-500 sm:inline-block">
                          {RISK_SOURCE_LABEL[ev.risk_source] ?? ev.risk_source}
                        </span>
                        {canManage && (
                          <button
                            onClick={() => handleDelete(ev.id)}
                            aria-label="Delete event"
                            className="shrink-0 rounded-md p-2 text-ink-400 transition-colors duration-150 hover:bg-risk-critical-bg hover:text-risk-critical"
                          >
                            <Trash2 className="h-4 w-4" strokeWidth={1.8} />
                          </button>
                        )}
                      </motion.li>
                    );
                  })}
              </ul>
            ) : (
              <p className="px-5 py-10 text-center text-[13px] text-ink-400">No events found.</p>
            )}
          </Panel>
        </div>
      </div>
    </>
  );
}
