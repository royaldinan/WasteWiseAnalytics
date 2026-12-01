/**
 * Types mirror `app/schemas/__init__.py` field-for-field. Verified against
 * live API responses during the backend validation pass — not guessed from
 * the proposal. Keep these in lockstep with the backend; if a field is
 * renamed there, rename it here in the same change.
 */

export type RiskLevel = "normal" | "medium" | "high" | "critical";

export type RiskSource = "public_calendar" | "verified_permit" | "organiser_estimate";

export interface Municipality {
  id: string;
  name: string;
  color_hex: string;
}

export interface Kecamatan {
  id: string;
  name: string;
  municipality_id: string;
  latitude: number;
  longitude: number;
  baseline_tonnes: number;
}

export interface EventOut {
  id: string;
  event_date: string; // ISO date
  event_type: string;
  name: string;
  location: string | null;
  estimated_footfall: number | null;
  risk_source: RiskSource | string;
}

export interface ForecastPoint {
  kecamatan_id: string;
  kecamatan_name: string;
  municipality_id: string;
  forecast_date: string;
  predicted_volume_tonnes: number;
  ci_lower_tonnes: number;
  ci_upper_tonnes: number;
  risk_level: RiskLevel;
  demand_multiplier: number;
}

export interface DailyForecast {
  forecast_date: string;
  day_of_week: string;
  is_weekend: boolean;
  total_volume_tonnes: number;
  citywide_risk_level: RiskLevel;
  demand_multiplier: number;
  active_events: EventOut[];
  kecamatan: ForecastPoint[];
}

export interface ForecastRunMeta {
  id: string;
  run_at: string;
  horizon_days: number;
  model_version: string;
  rmse: number;
  mae: number;
  r2: number;
  n_features: number;
  n_training_samples: number;
  training_data_source: string;
  target_rmse: number;
  benchmark_rmse: number;
}

export interface ForecastResponse {
  meta: ForecastRunMeta;
  days: DailyForecast[];
}

export interface HeatmapCell {
  kecamatan_id: string;
  kecamatan_name: string;
  municipality_id: string;
  latitude: number;
  longitude: number;
  predicted_volume_tonnes: number;
  risk_level: RiskLevel;
  demand_multiplier: number;
}

export interface HeatmapResponse {
  forecast_date: string;
  cells: HeatmapCell[];
}

export interface ManHourPanelRow {
  kecamatan_id: string;
  kecamatan_name: string;
  municipality_id: string;
  forecast_date: string;
  predicted_volume_tonnes: number;
  worker_hours_required: number;
  trucks_required: number;
  risk_level: RiskLevel;
}

export interface ManHourPanelResponse {
  forecast_date: string;
  rate_tonnes_per_worker_hour: number;
  truck_capacity_tonnes: number;
  truck_trips_per_day: number;
  rows: ManHourPanelRow[];
  total_worker_hours: number;
  total_trucks: number;
}

export interface SimulatorRequest {
  event_type: string;
  crowd_size: number;
  duration_hours: number;
  location_scope: string; // kecamatan id or "citywide"
  risk_source: RiskSource;
}

export interface SimulatorResponse {
  event_label: string;
  event_waste_tonnes: number;
  baseline_impact_tonnes: number;
  total_additional_tonnes: number;
  total_day_volume_tonnes: number;
  risk_level: RiskLevel;
  worker_hours_required: number;
  temporary_workers_recommended: number;
  trucks_required: number;
  standby_trucks_recommended: number;
  tps_facilities_required: number;
  overflow_trucks_recommended: number;
  calculation_basis: string;
  logged_at: string;
}

export interface EventTypeConfig {
  label: string;
  multiplier: number;
  risk: RiskLevel;
  icon: string;
  default_footfall: number;
}

export type EventTypeConfigMap = Record<string, EventTypeConfig>;

export interface Token {
  access_token: string;
  token_type: string;
}

export type UserRole = "admin" | "planner" | "viewer";

export interface UserOut {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
}

export interface HealthOut {
  status: string;
  environment: string;
  database_connected: boolean;
  active_model_version: string | null;
  active_model_rmse: number | null;
  last_ingestion_at: string | null;
  live_data_sources_enabled: boolean;
  // Separate from live_data_sources_enabled: describes what the synthetic
  // generator's baseline level is calibrated against (see backend
  // seed_data.py docstring). A deployment can be live_data_sources_enabled
  // = false (still synthetic day-to-day) while this still names a real,
  // citable official source for the baseline those synthetic numbers scale
  // against — the two facts are shown separately, not merged.
  baseline_calibration_source: string;
}

export interface DataSourceStatus {
  name: string;
  connected: boolean;
  last_synced_at: string | null;
  mode: string;
  status_label: string;
  status_tone: "positive" | "info" | "neutral";
  detail: string;
}

export interface ApiErrorBody {
  detail?: string;
  errors?: { field: string; message: string }[];
}
