import { useCallback, useEffect, useState } from "react";

import { readError } from "../lib/api";

export type ExperimentRun = {
  run_name: string;
  status: string;
  start_time_ms: number | null;
  user_request_preview: string | null;
  assistant_response_preview: string | null;
  judge_routing: string | null;
  capture_latency_ms: number | null;
  judge_latency_ms: number | null;
  judge_assignable: boolean | null;
};

export type ExperimentDashboard = {
  experiment_name: string;
  run_count: number;
  finished_count: number;
  failed_count: number;
  avg_capture_latency_ms: number | null;
  runs: ExperimentRun[];
};

export function useExperimentBrowser(enabled: boolean) {
  const [dashboard, setDashboard] = useState<ExperimentDashboard | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!enabled) {
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const response = await fetch("/api/mlflow/experiment?limit=40");
      if (!response.ok) {
        throw new Error(await readError(response, "Failed to load experiment"));
      }
      const body = (await response.json()) as ExperimentDashboard;
      setDashboard(body);
    } catch (err) {
      setDashboard(null);
      setError(err instanceof Error ? err.message : "Failed to load experiment");
    } finally {
      setLoading(false);
    }
  }, [enabled]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { dashboard, loading, error, refresh };
}
