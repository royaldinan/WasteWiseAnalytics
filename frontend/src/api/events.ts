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

/** events.py's create_event takes plain scalar params (not a JSON body), so
 * these go through axios `params`, matching the backend's actual signature —
 * confirmed via the endpoint's real request shape, not the schema. */
export async function createEvent(params: CreateEventParams): Promise<EventOut> {
  const { data } = await apiClient.post<EventOut>("/events", null, { params });
  return data;
}

export async function deleteEvent(eventId: string): Promise<void> {
  await apiClient.delete(`/events/${eventId}`);
}
