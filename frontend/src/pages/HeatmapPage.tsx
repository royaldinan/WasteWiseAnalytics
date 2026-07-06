import { useEffect, useMemo, useState } from "react";
import { motion, AnimatePresence } from "framer-motion";
import { CircleMarker, MapContainer, TileLayer, Tooltip as LeafletTooltip, useMap } from "react-leaflet";
import { CalendarDays, MapPin, MapPinOff } from "lucide-react";
import { TopBar } from "@/components/layout/TopBar";
import { Panel } from "@/components/ui/Panel";
import { RiskChip } from "@/components/ui/RiskChip";
import { ErrorState } from "@/components/ui/ErrorState";
import { PanelSkeleton } from "@/components/ui/Skeleton";
import { useHeatmap } from "@/hooks/useApi";
import type { HeatmapCell } from "@/types/api";
import { RISK_HEX, RISK_LABEL, formatDateLong, formatTonnes } from "@/lib/format";
import { staggerFadeUp, staggerFadeIn } from "@/lib/motion";
import { extractApiError } from "@/api/client";

const JAKARTA_CENTER: [number, number] = [-6.2088, 106.8456];

/**
 * Leaflet computes its tile grid from the container's pixel size at the
 * moment it mounts. When that container sits inside a CSS grid/flex layout
 * (as here — the map panel's height depends on its sibling and the page
 * chrome around it), the first paint can happen before layout has settled,
 * so tiles come out misaligned or partially blank until something forces a
 * resize. `invalidateSize` is Leaflet's documented fix for exactly this;
 * calling it once after mount (and again on window resize) keeps the tile
 * grid in sync with the actual rendered size.
 */
function MapResizeFix() {
  const map = useMap();
  useEffect(() => {
    const raf = requestAnimationFrame(() => map.invalidateSize());
    const onResize = () => map.invalidateSize();
    window.addEventListener("resize", onResize);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener("resize", onResize);
    };
  }, [map]);
  return null;
}

function radiusForVolume(tonnes: number, max: number): number {
  const min = 7;
  const scaleMax = 18;
  if (max <= 0) return min;
  return min + (tonnes / max) * (scaleMax - min);
}

export function HeatmapPage() {
  const today = new Date().toISOString().slice(0, 10);
  const [targetDate, setTargetDate] = useState<string>("");
  const [selected, setSelected] = useState<HeatmapCell | null>(null);

  const heatmapQuery = useHeatmap(targetDate ? { target_date: targetDate } : {});
  const cells = heatmapQuery.data?.cells ?? [];
  const maxVolume = useMemo(() => {
    const list = heatmapQuery.data?.cells ?? [];
    return list.reduce((m, c) => Math.max(m, c.predicted_volume_tonnes), 0);
  }, [heatmapQuery.data]);

  const legendLevels: Array<HeatmapCell["risk_level"]> = ["normal", "medium", "high", "critical"];

  return (
    <>
      <TopBar
        title="Heatmap"
        subtitle="Interactive choropleth across Jakarta's 44 kecamatan"
        actions={
          <label className="flex items-center gap-2 rounded-md border border-surface-300 bg-white px-3 py-1.5 text-[12.5px] text-ink-700">
            <CalendarDays className="h-3.5 w-3.5 text-ink-400" />
            <input
              type="date"
              min={today}
              value={targetDate}
              onChange={(e) => setTargetDate(e.target.value)}
              className="bg-transparent outline-none"
            />
          </label>
        }
      />

      <div className="flex-1 overflow-hidden px-8 py-6">
        {heatmapQuery.isError ? (
          <ErrorState message={extractApiError(heatmapQuery.error)} onRetry={() => heatmapQuery.refetch()} />
        ) : (
          <div className="grid h-full grid-cols-1 gap-5 lg:grid-cols-5">
            <motion.div
              variants={staggerFadeUp}
              initial="hidden"
              animate="show"
              custom={0}
              className="lg:col-span-3"
            >
            <Panel
              className="relative overflow-hidden h-full"
              padded={false}
              title={heatmapQuery.data ? formatDateLong(heatmapQuery.data.forecast_date) : "Loading…"}
              subtitle="Circle size = predicted volume · colour = risk level"
            >
              <div className="h-[420px] w-full sm:h-[480px] lg:h-[540px]">
                {heatmapQuery.isLoading ? (
                  <div className="flex h-full flex-col justify-center gap-3 px-5">
                    <PanelSkeleton rows={5} />
                  </div>
                ) : (
                  <MapContainer
                    center={JAKARTA_CENTER}
                    zoom={11}
                    scrollWheelZoom
                    style={{ height: "100%", width: "100%", background: "var(--color-surface-50)" }}
                  >
                    <MapResizeFix />
                    <TileLayer
                      attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors, &copy; <a href="https://carto.com/attributions">CARTO</a>'
                      url="https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png"
                      subdomains="abcd"
                      maxZoom={19}
                    />
                    {cells.map((cell) => {
                      const isSelected = selected?.kecamatan_id === cell.kecamatan_id;
                      return (
                        <CircleMarker
                          key={cell.kecamatan_id}
                          center={[cell.latitude, cell.longitude]}
                          radius={radiusForVolume(cell.predicted_volume_tonnes, maxVolume)}
                          pathOptions={{
                            color: isSelected ? "#101826" : RISK_HEX[cell.risk_level],
                            fillColor: RISK_HEX[cell.risk_level],
                            fillOpacity: isSelected ? 0.85 : 0.6,
                            weight: isSelected ? 2.5 : 1.25,
                          }}
                          eventHandlers={{ click: () => setSelected(cell) }}
                        >
                          <LeafletTooltip direction="top" offset={[0, -4]} opacity={1}>
                            <span className="font-medium">{cell.kecamatan_name}</span>
                            <br />
                            {formatTonnes(cell.predicted_volume_tonnes)}
                          </LeafletTooltip>
                        </CircleMarker>
                      );
                    })}
                  </MapContainer>
                )}
              </div>

              {!heatmapQuery.isLoading && cells.length === 0 && (
                <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 bg-white/90 text-center backdrop-blur-sm">
                  <MapPinOff className="h-7 w-7 text-ink-300" strokeWidth={1.5} />
                  <p className="text-[13px] font-medium text-ink-600">No forecast data for this date</p>
                  <p className="max-w-xs text-[12.5px] text-ink-400">
                    Try a different date, or confirm a model has been trained via Settings.
                  </p>
                </div>
              )}

              {/* Legend */}
              <div className="absolute bottom-4 left-4 z-[1000] flex flex-wrap items-center gap-x-4 gap-y-2 rounded-md border border-surface-200 bg-white/95 px-3.5 py-2.5 shadow-[var(--shadow-panel-lg)] backdrop-blur">
                <div className="flex items-center gap-3 border-r border-surface-200 pr-4">
                  {legendLevels.map((level) => (
                    <div key={level} className="flex items-center gap-1.5">
                      <span
                        className="h-2.5 w-2.5 rounded-full"
                        style={{ backgroundColor: RISK_HEX[level] }}
                      />
                      <span className="text-[11px] text-ink-600">{RISK_LABEL[level]}</span>
                    </div>
                  ))}
                </div>
                <div className="flex items-center gap-1.5 text-[11px] text-ink-500">
                  <span className="h-1.5 w-1.5 rounded-full border border-ink-400" />
                  <span>small</span>
                  <span className="h-3 w-3 rounded-full border border-ink-400" />
                  <span>large volume</span>
                </div>
              </div>
            </Panel>
            </motion.div>

            <motion.div
              variants={staggerFadeUp}
              initial="hidden"
              animate="show"
              custom={1}
              className="lg:col-span-2"
            >
            <Panel interactive className="overflow-y-auto h-full" title="Kecamatan detail" subtitle="Click a point on the map">
              <AnimatePresence mode="wait">
                {selected ? (
                  <motion.div
                    key={selected.kecamatan_id}
                    initial={{ opacity: 0, y: 4 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0 }}
                    transition={{ duration: 0.24, ease: [0.2, 0.7, 0.2, 1] }}
                  >
                    <div className="flex items-start justify-between">
                      <div>
                        <p className="font-display text-lg font-semibold text-ink-900">{selected.kecamatan_name}</p>
                        <p className="flex items-center gap-1 text-[12.5px] text-ink-500">
                          <MapPin className="h-3 w-3" />
                          {selected.municipality_id.toUpperCase()}
                        </p>
                      </div>
                      <RiskChip level={selected.risk_level} />
                    </div>

                    <dl className="mt-5 grid grid-cols-2 gap-4">
                      <div>
                        <dt className="text-[11.5px] uppercase tracking-wide text-ink-400">Predicted volume</dt>
                        <dd className="mt-1 font-display text-xl font-semibold text-ink-900 tabular-nums">
                          {formatTonnes(selected.predicted_volume_tonnes)}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-[11.5px] uppercase tracking-wide text-ink-400">Demand multiplier</dt>
                        <dd className="mt-1 font-display text-xl font-semibold text-ink-900 tabular-nums">
                          {selected.demand_multiplier.toFixed(2)}×
                        </dd>
                      </div>
                    </dl>

                    <div className="mt-5 rounded-md bg-surface-50 px-3.5 py-3 text-[12.5px] text-ink-500">
                      Coordinates: {selected.latitude.toFixed(4)}, {selected.longitude.toFixed(4)}
                    </div>
                  </motion.div>
                ) : (
                  <motion.div
                    key="empty"
                    initial={{ opacity: 0 }}
                    animate={{ opacity: 1 }}
                    exit={{ opacity: 0 }}
                    transition={{ duration: 0.2, ease: [0.2, 0.7, 0.2, 1] }}
                    className="flex h-40 flex-col items-center justify-center gap-2 text-center"
                  >
                    <MapPin className="h-6 w-6 text-ink-300" strokeWidth={1.5} />
                    <p className="text-[13px] text-ink-400">
                      Select a kecamatan on the map to see its forecast breakdown.
                    </p>
                  </motion.div>
                )}
              </AnimatePresence>

              <div className="mt-6 border-t border-surface-100 pt-4">
                <p className="mb-2 text-[11.5px] font-medium uppercase tracking-wide text-ink-400">
                  Ranked by volume
                </p>
                <ul className="space-y-1.5">
                  {[...cells]
                    .sort((a, b) => b.predicted_volume_tonnes - a.predicted_volume_tonnes)
                    .slice(0, 8)
                    .map((c, i) => {
                      const isSelected = selected?.kecamatan_id === c.kecamatan_id;
                      return (
                        <motion.li
                          key={c.kecamatan_id}
                          variants={staggerFadeIn}
                          initial="hidden"
                          animate="show"
                          custom={i}
                        >
                          <button
                            onClick={() => setSelected(c)}
                            className={`flex w-full items-center justify-between rounded-md px-2 py-1.5 text-left text-[12.5px] transition-colors duration-150 ${
                              isSelected ? "bg-brand-100 ring-1 ring-inset ring-brand-300" : "hover:bg-surface-50"
                            }`}
                          >
                            <span className="flex items-center gap-2 text-ink-700">
                              <span className="w-4 text-ink-400 tabular-nums">{i + 1}.</span>
                              {c.kecamatan_name}
                            </span>
                            <span className="font-mono tabular-nums text-ink-500">
                              {formatTonnes(c.predicted_volume_tonnes)}
                            </span>
                          </button>
                        </motion.li>
                      );
                    })}
                </ul>
              </div>
            </Panel>
            </motion.div>
          </div>
        )}
      </div>
    </>
  );
}
