import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getForecast, getHeatmap, getManHourPanel, type ForecastParams, type HeatmapParams, type ManHourParams } from "@/api/forecast";
import { createEvent, deleteEvent, listEvents, listUpcomingEvents, type CreateEventParams, type ListEventsParams } from "@/api/events";
import {
  getHealth,
  getHealthSources,
  getRetrainStatus,
  listEventTypes,
  listKecamatan,
  listMunicipalities,
  runSimulation,
  triggerRetrain,
} from "@/api/operations";
import type { SimulatorRequest } from "@/types/api";

export function useForecast(params: ForecastParams) {
  return useQuery({
    queryKey: ["forecast", params],
    queryFn: () => getForecast(params),
    staleTime: 60_000,
  });
}

export function useHeatmap(params: HeatmapParams) {
  return useQuery({
    queryKey: ["heatmap", params],
    queryFn: () => getHeatmap(params),
    staleTime: 60_000,
  });
}

export function useManHour(params: ManHourParams) {
  return useQuery({
    queryKey: ["manhour", params],
    queryFn: () => getManHourPanel(params),
    staleTime: 60_000,
  });
}

export function useUpcomingEvents(daysAhead = 90) {
  return useQuery({
    queryKey: ["events", "upcoming", daysAhead],
    queryFn: () => listUpcomingEvents(daysAhead),
    staleTime: 60_000,
  });
}

export function useEvents(params: ListEventsParams) {
  return useQuery({
    queryKey: ["events", "list", params],
    queryFn: () => listEvents(params),
    staleTime: 30_000,
  });
}

export function useCreateEvent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (params: CreateEventParams) => createEvent(params),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["events"] });
      qc.invalidateQueries({ queryKey: ["forecast"] });
      qc.invalidateQueries({ queryKey: ["heatmap"] });
    },
  });
}

export function useDeleteEvent() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (eventId: string) => deleteEvent(eventId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["events"] });
      qc.invalidateQueries({ queryKey: ["forecast"] });
      qc.invalidateQueries({ queryKey: ["heatmap"] });
    },
  });
}

export function useKecamatanList() {
  return useQuery({
    queryKey: ["reference", "kecamatan"],
    queryFn: listKecamatan,
    staleTime: 10 * 60_000,
  });
}

export function useMunicipalities() {
  return useQuery({
    queryKey: ["reference", "municipalities"],
    queryFn: listMunicipalities,
    staleTime: 10 * 60_000,
  });
}

export function useEventTypes() {
  return useQuery({
    queryKey: ["reference", "event-types"],
    queryFn: listEventTypes,
    staleTime: 10 * 60_000,
  });
}

export function useRunSimulation() {
  return useMutation({
    mutationFn: ({ body, targetDate }: { body: SimulatorRequest; targetDate?: string }) =>
      runSimulation(body, targetDate),
  });
}

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: getHealth,
    staleTime: 30_000,
    refetchInterval: 60_000,
  });
}

export function useHealthSources() {
  return useQuery({
    queryKey: ["health", "sources"],
    queryFn: getHealthSources,
    staleTime: 60_000,
  });
}

export function useRetrainStatus(enabled = true) {
  return useQuery({
    queryKey: ["retrain", "status"],
    queryFn: getRetrainStatus,
    enabled,
    refetchInterval: (query) => (query.state.data?.status === "running" ? 3_000 : false),
  });
}

export function useTriggerRetrain() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: triggerRetrain,
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["retrain", "status"] });
    },
  });
}
