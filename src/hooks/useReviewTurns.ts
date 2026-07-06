import { useCallback, useEffect, useState } from "react";

import { readError } from "../lib/api";

export type ReviewTurn = {
  turn_ref: string;
  session_ref: string;
  turn_index: number;
  user_message_preview: string | null;
  assistant_message_preview: string | null;
  capture_proposed_task: boolean;
  capture_task_title: string | null;
  capture_task_description: string | null;
  judge_assignable: boolean | null;
  judge_confidence: number | null;
  judge_sentiment: string | null;
  judge_suggested_title: string | null;
  judge_themes: string[];
  judge_rationale: string | null;
  capture_judge_agreement: boolean | null;
  user_action: string | null;
  authoritative_decision: string;
  user_overrides_judge: boolean | null;
  proposal_ref: string | null;
  proposal_status: string | null;
  confirmed_task_title: string | null;
  assignment_source: string;
  decision_status: string;
  created_at: string;
  updated_at: string;
};

export type ReviewTurnsPage = {
  turns: ReviewTurn[];
  total: number;
  limit: number;
  offset: number;
};

type ReviewFilters = {
  awaiting_user?: boolean;
  assignment_source?: string;
  session_ref?: string;
};

export function useReviewTurns(enabled: boolean, filters: ReviewFilters = {}) {
  const [page, setPage] = useState<ReviewTurnsPage | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!enabled) {
      return;
    }
    setLoading(true);
    setError(null);
    const params = new URLSearchParams({ limit: "30", offset: "0" });
    if (filters.awaiting_user === true) {
      params.set("awaiting_user", "true");
    }
    if (filters.assignment_source) {
      params.set("assignment_source", filters.assignment_source);
    }
    if (filters.session_ref) {
      params.set("session_ref", filters.session_ref);
    }
    try {
      const response = await fetch(`/api/review/turns?${params.toString()}`);
      if (!response.ok) {
        throw new Error(await readError(response, "Failed to load review turns"));
      }
      const body = (await response.json()) as ReviewTurnsPage;
      setPage(body);
    } catch (err) {
      setPage(null);
      setError(err instanceof Error ? err.message : "Failed to load review turns");
    } finally {
      setLoading(false);
    }
  }, [enabled, filters.assignment_source, filters.awaiting_user, filters.session_ref]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return { page, loading, error, refresh };
}

export async function dismissReviewTurn(turnRef: string): Promise<void> {
  const response = await fetch(`/api/review/turns/${turnRef}/dismiss`, { method: "PATCH" });
  if (!response.ok) {
    throw new Error(await readError(response, "Failed to dismiss turn"));
  }
}

export async function acceptReviewTurn(
  turnRef: string,
  payload: { title: string; description: string | null },
): Promise<void> {
  const response = await fetch(`/api/review/turns/${turnRef}/accept`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await readError(response, "Failed to accept turn"));
  }
}

export async function rejectReviewTurn(turnRef: string): Promise<void> {
  const response = await fetch(`/api/review/turns/${turnRef}/reject`, { method: "POST" });
  if (!response.ok) {
    throw new Error(await readError(response, "Failed to reject turn"));
  }
}
