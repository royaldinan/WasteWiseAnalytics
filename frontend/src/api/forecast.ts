import { apiClient } from "@/api/client";
import type { ForecastResponse, HeatmapResponse, ManHourPanelResponse } from "@/types/api";

export interface ForecastParams {
  horizon_days?: number;
  start_date?: string;
  kecamatan_id?: string;
}

export async function getForecast(params: ForecastParams = {}): Promise<ForecastResponse> {
  const { data } = await apiClient.get<ForecastResponse>("/forecast", { params });
  return data;
}

export interface HeatmapParams {
  target_date?: string;
}

export async function getHeatmap(params: HeatmapParams = {}): Promise<HeatmapResponse> {
  const { data } = await apiClient.get<HeatmapResponse>("/heatmap", { params });
  return data;
}

export interface ManHourParams {
  target_date?: string;
  municipality_id?: string;
}

export async function getManHourPanel(params: ManHourParams = {}): Promise<ManHourPanelResponse> {
  const { data } = await apiClient.get<ManHourPanelResponse>("/manhour", { params });
  return data;
}
