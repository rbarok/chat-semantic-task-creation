import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import type { ChatMessage, TaskProposalPreview } from "../hooks/useChat";

type AppSessionContextValue = {
  sessionId: string | null;
  sessionRef: string | null;
  messages: ChatMessage[];
  pendingProposal: TaskProposalPreview | null;
  restoring: boolean;
  startNewSession: () => void;
  setSession: (sessionId: string, sessionRef: string) => void;
  appendMessages: (...items: ChatMessage[]) => void;
  removeMessage: (messageId: string) => void;
  setPendingProposal: (proposal: TaskProposalPreview | null) => void;
  clearPendingProposal: () => void;
  clearSessionIfRef: (sessionRef: string) => void;
};

const AppSessionContext = createContext<AppSessionContextValue | null>(null);

function storageKey(userId: string): string {
  return `llm-chat-session:${userId}`;
}

function readStoredSessionId(userId: string): string | null {
  try {
    const raw = localStorage.getItem(storageKey(userId));
    if (!raw) {
      return null;
    }
    const parsed = JSON.parse(raw) as { sessionId?: string };
    return typeof parsed.sessionId === "string" ? parsed.sessionId : null;
  } catch {
    return null;
  }
}

function writeStoredSessionId(userId: string, sessionId: string | null): void {
  try {
    if (!sessionId) {
      localStorage.removeItem(storageKey(userId));
      return;
    }
    localStorage.setItem(storageKey(userId), JSON.stringify({ sessionId }));
  } catch {
    // Ignore quota / private mode errors.
  }
}

export function AppSessionProvider({
  userId,
  children,
}: {
  userId: string;
  children: ReactNode;
}) {
  const [sessionId, setSessionIdState] = useState<string | null>(() => readStoredSessionId(userId));
  const [sessionRef, setSessionRefState] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [pendingProposal, setPendingProposalState] = useState<TaskProposalPreview | null>(null);
  const [restoring, setRestoring] = useState(false);

  const setSession = useCallback(
    (nextId: string, nextRef: string) => {
      setSessionIdState(nextId);
      setSessionRefState(nextRef);
      writeStoredSessionId(userId, nextId);
    },
    [userId],
  );

  const startNewSession = useCallback(() => {
    setSessionIdState(null);
    setSessionRefState(null);
    setMessages([]);
    setPendingProposalState(null);
    writeStoredSessionId(userId, null);
  }, [userId]);

  const clearSessionIfRef = useCallback(
    (ref: string) => {
      if (sessionRef === ref) {
        startNewSession();
      }
    },
    [sessionRef, startNewSession],
  );

  const appendMessages = useCallback((...items: ChatMessage[]) => {
    setMessages((prev) => [...prev, ...items]);
  }, []);

  const removeMessage = useCallback((messageId: string) => {
    setMessages((prev) => prev.filter((message) => message.id !== messageId));
  }, []);

  const setPendingProposal = useCallback((proposal: TaskProposalPreview | null) => {
    setPendingProposalState(proposal);
  }, []);

  const clearPendingProposal = useCallback(() => {
    setPendingProposalState(null);
  }, []);

  useEffect(() => {
    const stored = readStoredSessionId(userId);
    setSessionIdState(stored);
    setSessionRefState(null);
    setMessages([]);
    setPendingProposalState(null);
    if (!stored) {
      return;
    }

    let cancelled = false;
    async function restore() {
      setRestoring(true);
      try {
        const params = new URLSearchParams({ user_id: userId });
        const response = await fetch(`/api/chat/sessions/${stored}?${params.toString()}`);
        if (!response.ok) {
          if (response.status === 404 || response.status === 403) {
            writeStoredSessionId(userId, null);
            if (!cancelled) {
              setSessionIdState(null);
            }
          }
          return;
        }
        const data = (await response.json()) as {
          session_id: string;
          session_ref: string;
          messages: Array<{ id: string; role: "user" | "assistant"; content: string }>;
        };
        if (cancelled) {
          return;
        }
        setSessionIdState(data.session_id);
        setSessionRefState(data.session_ref);
        setMessages(
          data.messages.map((message) => ({
            id: message.id,
            role: message.role,
            content: message.content,
          })),
        );
      } catch {
        // Keep stored id; user can continue chatting.
      } finally {
        if (!cancelled) {
          setRestoring(false);
        }
      }
    }

    void restore();
    return () => {
      cancelled = true;
    };
  }, [userId]);

  const value = useMemo(
    () => ({
      sessionId,
      sessionRef,
      messages,
      pendingProposal,
      restoring,
      startNewSession,
      setSession,
      appendMessages,
      removeMessage,
      setPendingProposal,
      clearPendingProposal,
      clearSessionIfRef,
    }),
    [
      sessionId,
      sessionRef,
      messages,
      pendingProposal,
      restoring,
      startNewSession,
      setSession,
      appendMessages,
      removeMessage,
      setPendingProposal,
      clearPendingProposal,
      clearSessionIfRef,
    ],
  );

  return <AppSessionContext.Provider value={value}>{children}</AppSessionContext.Provider>;
}

export function useAppSession(): AppSessionContextValue {
  const ctx = useContext(AppSessionContext);
  if (!ctx) {
    throw new Error("useAppSession must be used within AppSessionProvider");
  }
  return ctx;
}
