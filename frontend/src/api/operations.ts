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

export function exportForecastXlsxPath(startDate?: string): string {
  // Returns a path relative to apiClient's baseURL ("/api/v1"), not a full
  // URL — this is meant to be called via apiClient.get(path, { responseType:
  // "blob" }) so the request picks up the Authorization header, rather than
  // handed to a plain <a href> (which sends no auth and gets a 401 against
  // this Depends(get_current_user)-gated endpoint; see ForecastPage.tsx).
  //
  // Param renamed target_date -> start_date to match the backend's actual
  // query param (backend/app/api/routes/export.py); previously mismatched,
  // though harmless in practice since this was always called with no
  // argument so the param was never sent either way.
  const qs = startDate ? `?start_date=${encodeURIComponent(startDate)}` : "";
  return `/export/forecast.xlsx${qs}`;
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
