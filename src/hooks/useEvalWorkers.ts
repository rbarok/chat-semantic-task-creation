import { useCallback, useRef, useState } from "react";

import { readError } from "../lib/api";

const POLL_MS = 3000;
const POLL_TIMEOUT_MS = 300000;

type JobRunOut = {
  job_key: "judge" | "mlflow";
  run_id: number;
};

type JobRunStatusOut = {
  run_id: number;
  life_cycle_state: string;
  result_state: string | null;
  state_message: string | null;
  is_terminal: boolean;
  is_success: boolean;
};

const POLL_RETRY_STATUSES = new Set([502, 503, 504]);
const POLL_MAX_TRANSIENT_RETRIES = 5;

async function pollJobRun(runId: number): Promise<JobRunStatusOut> {
  const started = Date.now();
  let transientRetries = 0;
  while (Date.now() - started < POLL_TIMEOUT_MS) {
    const response = await fetch(`/api/eval/job-runs/${runId}`);
    if (!response.ok) {
      if (POLL_RETRY_STATUSES.has(response.status) && transientRetries < POLL_MAX_TRANSIENT_RETRIES) {
        transientRetries += 1;
        await new Promise((resolve) => setTimeout(resolve, POLL_MS));
        continue;
      }
      throw new Error(await readError(response, `Failed to poll job run (${response.status})`));
    }
    transientRetries = 0;
    const status = (await response.json()) as JobRunStatusOut;
    if (status.is_terminal) {
      return status;
    }
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
  }
  throw new Error("Job run timed out after 5 minutes");
}

function releaseButtonFocus(): void {
  const active = document.activeElement;
  if (active instanceof HTMLElement) {
    active.blur();
  }
}

export function useEvalWorkers() {
  const judgeRunningRef = useRef(false);
  const mlflowRunningRef = useRef(false);

  const [judgeRunning, setJudgeRunning] = useState(false);
  const [mlflowRunning, setMlflowRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [judgeStatus, setJudgeStatus] = useState<string | null>(null);
  const [mlflowStatus, setMlflowStatus] = useState<string | null>(null);

  const runJudge = useCallback(async () => {
    if (judgeRunningRef.current) {
      return;
    }
    judgeRunningRef.current = true;
    setJudgeRunning(true);
    setError(null);
    setJudgeStatus(null);
    try {
      const response = await fetch("/api/eval/run-judge", { method: "POST" });
      if (!response.ok) {
        throw new Error(await readError(response, `Failed to start judge worker (${response.status})`));
      }
      const started = (await response.json()) as JobRunOut;
      setJudgeStatus("Judge job started…");
      const finalStatus = await pollJobRun(started.run_id);
      if (finalStatus.is_success) {
        setJudgeStatus(
          "Judge worker finished. Refresh the review inbox, then run the MLflow sidecar.",
        );
      } else {
        throw new Error(
          finalStatus.state_message ??
            `Judge worker failed (${finalStatus.result_state ?? finalStatus.life_cycle_state})`,
        );
      }
    } catch (err) {
      setJudgeStatus(null);
      setError(err instanceof Error ? err.message : "Judge worker failed");
    } finally {
      judgeRunningRef.current = false;
      setJudgeRunning(false);
      releaseButtonFocus();
    }
  }, []);

  const runMlflowSidecar = useCallback(async () => {
    if (mlflowRunningRef.current) {
      return;
    }
    mlflowRunningRef.current = true;
    setMlflowRunning(true);
    setError(null);
    setMlflowStatus(null);
    try {
      const response = await fetch("/api/eval/run-mlflow-sidecar", { method: "POST" });
      if (!response.ok) {
        throw new Error(
          await readError(response, `Failed to start MLflow sidecar (${response.status})`),
        );
      }
      const started = (await response.json()) as JobRunOut;
      setMlflowStatus("MLflow sidecar started…");
      const finalStatus = await pollJobRun(started.run_id);
      if (finalStatus.is_success) {
        setMlflowStatus("MLflow sidecar finished. Check the Experiment tab for eval health.");
      } else {
        throw new Error(
          finalStatus.state_message ??
            `MLflow sidecar failed (${finalStatus.result_state ?? finalStatus.life_cycle_state})`,
        );
      }
    } catch (err) {
      setMlflowStatus(null);
      setError(err instanceof Error ? err.message : "MLflow sidecar failed");
    } finally {
      mlflowRunningRef.current = false;
      setMlflowRunning(false);
      releaseButtonFocus();
    }
  }, []);

  return {
    runJudge,
    runMlflowSidecar,
    judgeRunning,
    mlflowRunning,
    error,
    judgeStatus,
    mlflowStatus,
  };
};
