import { useCallback, useEffect, useState } from "react";

import { readError } from "../lib/api";

export type EvalHealth = {
  queue_pending_judge: number;
  queue_pending_mlflow: number;
  queue_done: number;
  queue_failed: number;
  routing_pending: number;
  routing_user: number;
  assignment_awaiting_user: number;
  assignment_judge_flagged_only: number;
  assignment_user_confirmed: number;
  mlflow_turn_runs_sampled: number;
  mlflow_required_param_coverage_pct: number | null;
  mlflow_optional_missing_count: number;
};

export function useEvalHealth(enabled: boolean) {
  const [health, setHealth] = useState<EvalHealth | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!enabled) {
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const response = await fetch("/api/eval/health");
      if (!response.ok) {
        throw new Error(await readError(response, "Failed to load eval health"));
      }
      const body = (await response.json()) as EvalHealth;
      setHealth(body);
    } catch (err) {
      setHealth(null);
      setError(err instanceof Error ? err.message : "Failed to load eval health");
    } finally {
      setLoading(false);
    }
  }, [enabled]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { health, loading, error, refresh };
}
