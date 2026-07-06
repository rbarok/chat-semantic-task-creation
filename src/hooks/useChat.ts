import { useCallback, useState } from "react";

import { useAppSession } from "../context/AppSessionContext";

export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
};

export type TaskProposalPreview = {
  title: string;
  description?: string | null;
};

type ChatApiResponse = {
  session_id: string;
  session_ref: string;
  assistant_message: string;
  task_proposal: TaskProposalPreview | null;
};

function newMessageId(): string {
  return crypto.randomUUID();
}

export function useChat(userId: string) {
  const {
    sessionId,
    messages,
    pendingProposal,
    proposalRestored,
    restoring,
    startNewSession,
    setSession,
    appendMessages,
    removeMessage,
    setPendingProposal,
    clearPendingProposal,
  } = useAppSession();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const sendMessage = useCallback(
    async (text: string) => {
      const trimmed = text.trim();
      if (!trimmed || loading || restoring) {
        return;
      }

      setError(null);
      setLoading(true);

      const userMessage: ChatMessage = {
        id: newMessageId(),
        role: "user",
        content: trimmed,
      };
      appendMessages(userMessage);

      try {
        const response = await fetch("/api/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            user_id: userId,
            message: trimmed,
            ...(sessionId ? { session_id: sessionId } : {}),
          }),
        });

        if (!response.ok) {
          const body = (await response.json().catch(() => null)) as { detail?: string } | null;
          const detail =
            typeof body?.detail === "string"
              ? body.detail
              : `Chat request failed (${response.status})`;
          throw new Error(detail);
        }

        const data = (await response.json()) as ChatApiResponse;
        setSession(data.session_id, data.session_ref);
        setPendingProposal(data.task_proposal);

        const assistantMessage: ChatMessage = {
          id: newMessageId(),
          role: "assistant",
          content: data.assistant_message,
        };
        appendMessages(assistantMessage);
      } catch (err) {
        const message = err instanceof Error ? err.message : "Failed to send message";
        setError(message);
        removeMessage(userMessage.id);
      } finally {
        setLoading(false);
      }
    },
    [
      appendMessages,
      loading,
      restoring,
      removeMessage,
      sessionId,
      setPendingProposal,
      setSession,
      userId,
    ],
  );

  return {
    messages,
    sendMessage,
    loading: loading || restoring,
    error,
    sessionId,
    pendingProposal,
    proposalRestored,
    clearPendingProposal,
    startNewSession,
    restoring,
  };
}
