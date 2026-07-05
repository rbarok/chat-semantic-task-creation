import type { PulseDimension, TimeseriesPoint } from "../../hooks/useTemperature";

export function pct(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return "—";
  }
  return `${Math.round(value * 100)}%`;
}

export function formatTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

export function formatEventType(eventType: string): string {
  if (eventType === "bucket_narrative") {
    return "Sentiment summary";
  }
  return eventType.replaceAll("_", " ");
}

export function formatDimensionValue(
  dimension: PulseDimension,
  value: number | null | undefined,
): string {
  if (value === null || value === undefined) {
    return "—";
  }
  if (dimension.format === "seconds") {
    return value.toFixed(1);
  }
  return pct(value);
}

export function pointValue(point: TimeseriesPoint, key: string): number | null {
  const record = point as unknown as Record<string, number | string | null | undefined>;
  const value = record[key];
  return typeof value === "number" ? value : null;
}
