import { clsx, type ClassValue } from "clsx";
import type { RiskLevel } from "@/types/api";

export function cx(...args: ClassValue[]): string {
  return clsx(args);
}

const numberFormatter = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
const integerFormatter = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

export function formatTonnes(value: number): string {
  return `${numberFormatter.format(value)} t`;
}

export function formatNumber(value: number): string {
  return numberFormatter.format(value);
}

export function formatInteger(value: number): string {
  return integerFormatter.format(value);
}

export function formatPercent(value: number, digits = 1): string {
  return `${(value * 100).toFixed(digits)}%`;
}

export function formatDateLong(iso: string): string {
  const d = new Date(iso.length <= 10 ? `${iso}T00:00:00` : iso);
  return d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
}

export function formatDateShort(iso: string): string {
  const d = new Date(iso.length <= 10 ? `${iso}T00:00:00` : iso);
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

export function formatDateTime(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function formatRelativeTime(iso: string): string {
  const then = new Date(iso).getTime();
  const now = Date.now();
  const diffMs = now - then;
  const diffMin = Math.round(diffMs / 60_000);
  if (diffMin < 1) return "just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.round(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDay = Math.round(diffHr / 24);
  return `${diffDay}d ago`;
}

export const RISK_LABEL: Record<RiskLevel, string> = {
  normal: "Normal",
  medium: "Medium",
  high: "High",
  critical: "Critical",
};

export const RISK_ORDER: RiskLevel[] = ["normal", "medium", "high", "critical"];

export function riskChipClass(level: RiskLevel): string {
  return `risk-chip-${level}`;
}

/** Hex fill used by map/canvas contexts where a Tailwind class can't apply
 * (SVG fill attributes, Leaflet path styles). Kept in sync with the
 * --color-risk-* tokens in globals.css by hand — see that file if these
 * ever drift. */
export const RISK_HEX: Record<RiskLevel, string> = {
  normal: "#4d7c5f",
  medium: "#b8862e",
  high: "#c15a2e",
  critical: "#9c2b32",
};
