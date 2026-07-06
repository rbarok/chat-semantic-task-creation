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
import {
  proposalStorageKey,
  readBannerDismissed,
  readLocalJson,
  removeLocal,
  writeBannerDismissed,
  writeLocalJson,
  type StoredProposal,
} from "../lib/uiStorage";

export type RestorePhase = "none" | "loading" | "ready" | "unavailable";

type AppSessionContextValue = {
  sessionId: string | null;
  sessionRef: string | null;
  messages: ChatMessage[];
  pendingProposal: TaskProposalPreview | null;
  proposalRestored: boolean;
  restoring: boolean;
  restorePhase: RestorePhase;
  restoreNotice: string | null;
  bannerVisible: boolean;
  reviewFormDirty: boolean;
  dismissRestoreBanner: () => void;
  setReviewFormDirty: (dirty: boolean) => void;
  confirmStartNewConversation: () => boolean;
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
  const [proposalRestored, setProposalRestored] = useState(false);
  const [restorePhase, setRestorePhase] = useState<RestorePhase>(() =>
    readStoredSessionId(userId) ? "loading" : "none",
  );
  const [restoreNotice, setRestoreNotice] = useState<string | null>(null);
  const [bannerDismissed, setBannerDismissed] = useState(false);
  const [reviewFormDirty, setReviewFormDirty] = useState(false);

  const restoring = restorePhase === "loading";

  const persistProposal = useCallback(
    (session: string, proposal: TaskProposalPreview | null, restored = false) => {
      const key = proposalStorageKey(userId, session);
      if (!proposal) {
        removeLocal(key);
        return;
      }
      writeLocalJson(key, { ...proposal, restored } satisfies StoredProposal);
    },
    [userId],
  );

  const loadStoredProposal = useCallback(
    (session: string): TaskProposalPreview | null => {
      const stored = readLocalJson<StoredProposal>(proposalStorageKey(userId, session));
      if (!stored?.title) {
        return null;
      }
      return { title: stored.title, description: stored.description ?? null };
    },
    [userId],
  );

  const setSession = useCallback(
    (nextId: string, nextRef: string) => {
      setSessionIdState(nextId);
      setSessionRefState(nextRef);
      writeStoredSessionId(userId, nextId);
      setBannerDismissed(readBannerDismissed(userId, nextId));
    },
    [userId],
  );

  const startNewSession = useCallback(() => {
    if (sessionId) {
      removeLocal(proposalStorageKey(userId, sessionId));
    }
    setSessionIdState(null);
    setSessionRefState(null);
    setMessages([]);
    setPendingProposalState(null);
    setProposalRestored(false);
    setRestorePhase("none");
    setRestoreNotice(null);
    setBannerDismissed(false);
    setReviewFormDirty(false);
    writeStoredSessionId(userId, null);
  }, [sessionId, userId]);

  const confirmStartNewConversation = useCallback(() => {
    if (!sessionId && messages.length === 0 && !pendingProposal) {
      return true;
    }
    const parts: string[] = [];
    if (pendingProposal) {
      parts.push("an unsaved task suggestion");
    }
    if (reviewFormDirty) {
      parts.push("unsaved review edits");
    }
    if (messages.length > 0 && parts.length === 0) {
      parts.push("this conversation");
    }
    const detail = parts.length > 0 ? parts.join(" and ") : "your current session";
    return window.confirm(
      `Start a new conversation? You will leave ${detail}. Nothing is saved until you accept a task.`,
    );
  }, [messages.length, pendingProposal, reviewFormDirty, sessionId]);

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
    setProposalRestored(false);
  }, []);

  useEffect(() => {
    if (!sessionId) {
      return;
    }
    if (pendingProposal) {
      persistProposal(sessionId, pendingProposal, proposalRestored);
    } else {
      persistProposal(sessionId, null);
    }
  }, [pendingProposal, persistProposal, proposalRestored, sessionId]);

  const clearPendingProposal = useCallback(() => {
    setPendingProposalState(null);
    setProposalRestored(false);
    if (sessionId) {
      persistProposal(sessionId, null);
    }
  }, [persistProposal, sessionId]);

  const dismissRestoreBanner = useCallback(() => {
    setBannerDismissed(true);
    if (sessionId) {
      writeBannerDismissed(userId, sessionId);
    }
  }, [sessionId, userId]);

  useEffect(() => {
    const stored = readStoredSessionId(userId);
    setSessionIdState(stored);
    setSessionRefState(null);
    setMessages([]);
    setPendingProposalState(null);
    setProposalRestored(false);
    setRestoreNotice(null);
    setBannerDismissed(stored ? readBannerDismissed(userId, stored) : false);
    if (!stored) {
      setRestorePhase("none");
      return;
    }

    let cancelled = false;
    async function restore() {
      setRestorePhase("loading");
      try {
        const params = new URLSearchParams({ user_id: userId });
        const response = await fetch(`/api/chat/sessions/${stored}?${params.toString()}`);
        if (!response.ok) {
          if (response.status === 404 || response.status === 403) {
            writeStoredSessionId(userId, null);
            if (!cancelled) {
              setSessionIdState(null);
              setRestorePhase("unavailable");
              setRestoreNotice("Previous session is unavailable — starting fresh.");
            }
          } else if (!cancelled) {
            setRestorePhase("ready");
            setRestoreNotice("Could not reload the previous session. You can keep chatting.");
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
        const storedProposal = loadStoredProposal(data.session_id);
        if (storedProposal) {
          setPendingProposalState(storedProposal);
          setProposalRestored(true);
        }
        setRestorePhase("ready");
      } catch {
        if (!cancelled) {
          setRestorePhase("ready");
          setRestoreNotice("Could not reload the previous session. You can keep chatting.");
        }
      }
    }

    void restore();
    return () => {
      cancelled = true;
    };
  }, [loadStoredProposal, userId]);

  const bannerVisible =
    !bannerDismissed &&
    restorePhase === "ready" &&
    sessionId !== null &&
    messages.length > 0 &&
    restoreNotice === null;

  const value = useMemo(
    () => ({
      sessionId,
      sessionRef,
      messages,
      pendingProposal,
      proposalRestored,
      restoring,
      restorePhase,
      restoreNotice,
      bannerVisible,
      reviewFormDirty,
      dismissRestoreBanner,
      setReviewFormDirty,
      confirmStartNewConversation,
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
      proposalRestored,
      restoring,
      restorePhase,
      restoreNotice,
      bannerVisible,
      reviewFormDirty,
      dismissRestoreBanner,
      confirmStartNewConversation,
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
