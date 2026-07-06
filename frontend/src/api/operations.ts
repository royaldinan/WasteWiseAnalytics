import { apiClient } from "@/api/client";
import type {
  DataSourceStatus,
  EventTypeConfigMap,
  HealthOut,
  Kecamatan,
  Municipality,
  SimulatorRequest,
  SimulatorResponse,
} from "@/types/api";

export async function runSimulation(
  body: SimulatorRequest,
  targetDate?: string,
): Promise<SimulatorResponse> {
  const { data } = await apiClient.post<SimulatorResponse>("/simulator", body, {
    params: targetDate ? { target_date: targetDate } : undefined,
  });
  return data;
}

export async function listKecamatan(): Promise<Kecamatan[]> {
  const { data } = await apiClient.get<Kecamatan[]>("/reference/kecamatan");
  return data;
}

export async function listMunicipalities(): Promise<Municipality[]> {
  const { data } = await apiClient.get<Municipality[]>("/reference/municipalities");
  return data;
}

export async function listEventTypes(): Promise<EventTypeConfigMap> {
  const { data } = await apiClient.get<EventTypeConfigMap>("/reference/event-types");
  return data;
}

export function exportForecastCsvUrl(targetDate?: string): string {
  const qs = targetDate ? `?target_date=${encodeURIComponent(targetDate)}` : "";
  return `/api/v1/export/forecast.csv${qs}`;
}

export async function getHealth(): Promise<HealthOut> {
  const { data } = await apiClient.get<HealthOut>("/health");
  return data;
}

export async function getHealthSources(): Promise<DataSourceStatus[]> {
  const { data } = await apiClient.get<DataSourceStatus[]>("/health/sources");
  return data;
}

export type RetrainStatusValue = "idle" | "running" | "success" | "failed";

export interface RetrainStatus {
  status: RetrainStatusValue;
  started_at: string | null;
  finished_at: string | null;
  model_version: string | null;
  error: string | null;
}

export async function getRetrainStatus(): Promise<RetrainStatus> {
  const { data } = await apiClient.get<RetrainStatus>("/retrain/status");
  return data;
}

export async function triggerRetrain(): Promise<{ detail: string; status_endpoint: string }> {
  const { data } = await apiClient.post<{ detail: string; status_endpoint: string }>("/retrain");
  return data;
}
