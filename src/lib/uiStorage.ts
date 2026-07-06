export type AppTab = "chat" | "lakebase" | "experiment" | "review" | "temperature";

const TAB_KEY = "llm-chat-tab";
const REVIEW_AWAITING_KEY = "llm-chat-review-awaiting";
const TEMP_SESSION_KEY = "llm-chat-temp-session";
const FILTER_CHAT_KEY = "llm-chat-filter-current";
const BANNER_DISMISS_PREFIX = "llm-chat-banner-dismiss:";

function scopedKey(userId: string, suffix: string): string {
  return `llm-chat:${userId}:${suffix}`;
}

export function readSessionJson<T>(key: string): T | null {
  try {
    const raw = sessionStorage.getItem(key);
    if (!raw) {
      return null;
    }
    return JSON.parse(raw) as T;
  } catch {
    return null;
  }
}

export function writeSessionJson(key: string, value: unknown): void {
  try {
    sessionStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Ignore quota / private mode.
  }
}

export function readLocalJson<T>(key: string): T | null {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) {
      return null;
    }
    return JSON.parse(raw) as T;
  } catch {
    return null;
  }
}

export function writeLocalJson(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Ignore quota / private mode.
  }
}

export function removeLocal(key: string): void {
  try {
    localStorage.removeItem(key);
  } catch {
    // Ignore.
  }
}

export function readStoredTab(userId: string): AppTab | null {
  const tab = readSessionJson<{ tab?: AppTab }>(scopedKey(userId, TAB_KEY))?.tab;
  if (tab === "chat" || tab === "lakebase" || tab === "experiment" || tab === "review" || tab === "temperature") {
    return tab;
  }
  return null;
}

export function writeStoredTab(userId: string, tab: AppTab): void {
  writeSessionJson(scopedKey(userId, TAB_KEY), { tab });
}

export function readReviewAwaitingOnly(userId: string): boolean | null {
  const value = readSessionJson<{ awaitingOnly?: boolean }>(scopedKey(userId, REVIEW_AWAITING_KEY))
    ?.awaitingOnly;
  return typeof value === "boolean" ? value : null;
}

export function writeReviewAwaitingOnly(userId: string, awaitingOnly: boolean): void {
  writeSessionJson(scopedKey(userId, REVIEW_AWAITING_KEY), { awaitingOnly });
}

export function readTempSelectedRef(userId: string): string | null {
  const ref = readSessionJson<{ sessionRef?: string }>(scopedKey(userId, TEMP_SESSION_KEY))?.sessionRef;
  return typeof ref === "string" && ref.length > 0 ? ref : null;
}

export function writeTempSelectedRef(userId: string, sessionRef: string | null): void {
  if (!sessionRef) {
    sessionStorage.removeItem(scopedKey(userId, TEMP_SESSION_KEY));
    return;
  }
  writeSessionJson(scopedKey(userId, TEMP_SESSION_KEY), { sessionRef });
}

export function readFilterToCurrentChat(userId: string): boolean {
  const value = readSessionJson<{ enabled?: boolean }>(scopedKey(userId, FILTER_CHAT_KEY))?.enabled;
  return value !== false;
}

export function writeFilterToCurrentChat(userId: string, enabled: boolean): void {
  writeSessionJson(scopedKey(userId, FILTER_CHAT_KEY), { enabled });
}

export function readBannerDismissed(userId: string, sessionId: string): boolean {
  try {
    return sessionStorage.getItem(`${BANNER_DISMISS_PREFIX}${userId}:${sessionId}`) === "1";
  } catch {
    return false;
  }
}

export function writeBannerDismissed(userId: string, sessionId: string): void {
  try {
    sessionStorage.setItem(`${BANNER_DISMISS_PREFIX}${userId}:${sessionId}`, "1");
  } catch {
    // Ignore.
  }
}

export function proposalStorageKey(userId: string, sessionId: string): string {
  return scopedKey(userId, `proposal:${sessionId}`);
}

export type StoredProposal = {
  title: string;
  description?: string | null;
  restored?: boolean;
};
