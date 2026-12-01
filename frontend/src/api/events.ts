import { apiClient } from "@/api/client";
import type { EventOut, RiskSource } from "@/types/api";

export interface ListEventsParams {
  start_date?: string;
  end_date?: string;
  event_type?: string;
  kecamatan_id?: string;
}

export async function listEvents(params: ListEventsParams = {}): Promise<EventOut[]> {
  const { data } = await apiClient.get<EventOut[]>("/events", { params });
  return data;
}

export async function listUpcomingEvents(daysAhead = 90): Promise<EventOut[]> {
  const { data } = await apiClient.get<EventOut[]>("/events/upcoming", {
    params: { days_ahead: daysAhead },
  });
  return data;
}

export interface CreateEventParams {
  event_date: string;
  event_type: string;
  name: string;
  location?: string;
  affected_kecamatan_id?: string;
  estimated_footfall?: number;
  risk_source?: RiskSource;
}

/** events.py's create_event now takes an EventCreate JSON body (see
 * backend/app/schemas/__init__.py), so this sends params as the request
 * body — axios defaults to `Content-Type: application/json` for a plain
 * object second argument. */
export async function createEvent(params: CreateEventParams): Promise<EventOut> {
  const { data } = await apiClient.post<EventOut>("/events", params);
  return data;
}

export async function deleteEvent(eventId: string): Promise<void> {
  await apiClient.delete(`/events/${eventId}`);
}
