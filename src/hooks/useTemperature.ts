import { useCallback, useEffect, useState } from "react";

import { readError } from "../lib/api";

export const AGGREGATE_SESSION_REF = "org-latest";

export type TemperatureSession = {
  session_ref: string;
  session_label: string;
  updated_at: string;
  temperature: number | null;
  tension_index: number | null;
};

export type TimeseriesPoint = {
  bucket_start: string;
  bucket_end: string;
  velocity_index: number | null;
  tension_index: number | null;
  frustration: number | null;
  fear: number | null;
  confidence: number | null;
  queue_pressure: number | null;
  temperature: number | null;
  message_count: number;
  turn_count: number;
};

export type TemperatureEvent = {
  event_at: string;
  event_type: string;
  summary: string;
  dimension: string | null;
  delta: number | null;
  suggestion_kind: string | null;
};

export type SemanticCurrent = {
  title: string;
  summary: string | null;
  concept_tags: string[];
  status: string;
  turn_count: number;
  linked_task_count: number;
  last_seen_at: string;
};

export type EfficiencyMetrics = {
  decision_latency: number | null;
  override_rate: number | null;
  mood_decision_gap: number | null;
};

export type TemperatureSeries = {
  session_ref: string;
  session_label: string;
  points: TimeseriesPoint[];
  efficiency: EfficiencyMetrics;
};

export type PulseDimension = {
  key: string;
  label: string;
  category: string;
  category_label: string;
  description: string;
  leadership_use: string;
  format: "percent" | "seconds";
  status: "live" | "planned";
  source_fields: string[];
};

export type DimensionsPage = {
  categories: Record<string, string>;
  dimensions: PulseDimension[];
  chart_keys: string[];
};

export type CompanySentiment = {
  session_count: number;
  active_theme_count: number;
  posture: string;
  summary: string;
  updated_at: string | null;
  averages: Record<string, number | null>;
};

export function useTemperatureSessions(enabled: boolean, pollMs = 30_000) {
  const [sessions, setSessions] = useState<TemperatureSession[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!enabled) {
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const response = await fetch("/api/temperature/sessions");
      if (!response.ok) {
        throw new Error(await readError(response, "Failed to load temperature sessions"));
      }
      setSessions((await response.json()) as TemperatureSession[]);
    } catch (err) {
      setSessions([]);
      setError(err instanceof Error ? err.message : "Failed to load sessions");
    } finally {
      setLoading(false);
    }
  }, [enabled]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    if (!enabled || pollMs <= 0) {
      return;
    }
    const id = window.setInterval(() => {
      void refresh();
    }, pollMs);
    return () => window.clearInterval(id);
  }, [enabled, pollMs, refresh]);

  return { sessions, loading, error, refresh };
}

export async function deleteTemperatureSession(sessionRef: string): Promise<void> {
  const response = await fetch(`/api/temperature/sessions/${sessionRef}`, {
    method: "DELETE",
  });
  if (!response.ok) {
    throw new Error(await readError(response, "Failed to delete session"));
  }
}

export function useTemperatureDetail(enabled: boolean, sessionRef: string | null) {
  const [series, setSeries] = useState<TemperatureSeries | null>(null);
  const [events, setEvents] = useState<TemperatureEvent[]>([]);
  const [currents, setCurrents] = useState<SemanticCurrent[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!enabled || !sessionRef) {
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const [seriesRes, eventsRes, currentsRes] = await Promise.all([
        fetch(`/api/temperature/sessions/${sessionRef}/series`),
        fetch(`/api/temperature/sessions/${sessionRef}/events`),
        fetch(`/api/temperature/sessions/${sessionRef}/currents`),
      ]);
      if (!seriesRes.ok) {
        throw new Error(await readError(seriesRes, "Failed to load time series"));
      }
      if (!eventsRes.ok) {
        throw new Error(await readError(eventsRes, "Failed to load events"));
      }
      if (!currentsRes.ok) {
        throw new Error(await readError(currentsRes, "Failed to load currents"));
      }
      setSeries((await seriesRes.json()) as TemperatureSeries);
      setEvents((await eventsRes.json()) as TemperatureEvent[]);
      setCurrents((await currentsRes.json()) as SemanticCurrent[]);
    } catch (err) {
      setSeries(null);
      setEvents([]);
      setCurrents([]);
      setError(err instanceof Error ? err.message : "Failed to load temperature detail");
    } finally {
      setLoading(false);
    }
  }, [enabled, sessionRef]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { series, events, currents, loading, error, refresh };
}

export function usePulseDimensions(enabled: boolean) {
  const [dimensions, setDimensions] = useState<DimensionsPage | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!enabled) {
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const response = await fetch("/api/temperature/dimensions");
      if (!response.ok) {
        throw new Error(await readError(response, "Failed to load sentiment map"));
      }
      setDimensions((await response.json()) as DimensionsPage);
    } catch (err) {
      setDimensions(null);
      setError(err instanceof Error ? err.message : "Failed to load sentiment map");
    } finally {
      setLoading(false);
    }
  }, [enabled]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { dimensions, loading, error, refresh };
}

export function useCompanySentiment(enabled: boolean, pollMs = 30_000) {
  const [sentiment, setSentiment] = useState<CompanySentiment | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!enabled) {
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const response = await fetch("/api/temperature/sentiment");
      if (!response.ok) {
        throw new Error(await readError(response, "Failed to load company sentiment"));
      }
      setSentiment((await response.json()) as CompanySentiment);
    } catch (err) {
      setSentiment(null);
      setError(err instanceof Error ? err.message : "Failed to load company sentiment");
    } finally {
      setLoading(false);
    }
  }, [enabled]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    if (!enabled || pollMs <= 0) {
      return;
    }
    const id = window.setInterval(() => {
      void refresh();
    }, pollMs);
    return () => window.clearInterval(id);
  }, [enabled, pollMs, refresh]);

  return { sentiment, loading, error, refresh };
}
