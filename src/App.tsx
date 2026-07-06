import { useAppUser } from "./hooks/useAppUser";
import { useAppSession } from "./context/AppSessionContext";
import { useAppUi } from "./context/AppUiContext";
import { Chat } from "./components/Chat";
import { ExperimentBrowser } from "./components/ExperimentBrowser";
import { LakebaseBrowser } from "./components/LakebaseBrowser";
import { ReviewInbox } from "./components/ReviewInbox";
import { SessionRefChip } from "./components/SessionRefChip";
import { TemperatureMonitor } from "./components/TemperatureMonitor";
import { AppSessionProvider } from "./context/AppSessionContext";
import { AppUiProvider } from "./context/AppUiContext";

function AppShell() {
  const fallback = import.meta.env.VITE_USER_ID ?? "dev-user";
  const { userId, leadershipEligible } = useAppUser(fallback);
  const { tab, setTab } = useAppUi();
  const { sessionRef } = useAppSession();
  const leadershipEnabled = leadershipEligible === true;

  return (
    <div className="shell">
      <header className="shell__header">
        <div className="shell__brand">
          <span className="shell__logo" aria-hidden>
            ◆
          </span>
          <div>
            <p className="shell__eyebrow">Databricks Apps · dev</p>
            <h1 className="shell__title">Above</h1>
          </div>
        </div>
        <div className="shell__meta">
          <SessionRefChip sessionRef={sessionRef} />
          <div className="shell__user">
            <span className="shell__user-label">Signed in as</span>
            <span className="shell__user-id">{userId}</span>
          </div>
        </div>
      </header>

      <nav className="shell__nav" aria-label="Main">
        {(
          [
            ["chat", "Chat"],
            ...(leadershipEnabled ? [["lakebase", "Lakebase data"] as const] : []),
            ["experiment", "Experiment"],
            ["review", "Review"],
            ["temperature", "Temperature"],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            className={`shell__nav-btn${tab === id ? " shell__nav-btn--active" : ""}`}
            onClick={() => setTab(id)}
          >
            {label}
          </button>
        ))}
      </nav>

      <main className="shell__main">
        {tab === "chat" ? (
          <Chat />
        ) : tab === "lakebase" ? (
          <LakebaseBrowser enabled={leadershipEnabled} />
        ) : tab === "experiment" ? (
          <ExperimentBrowser enabled={leadershipEnabled} onOpenReview={() => setTab("review")} />
        ) : tab === "review" ? (
          <ReviewInbox enabled={leadershipEnabled} />
        ) : (
          <TemperatureMonitor enabled={leadershipEnabled} onOpenReview={() => setTab("review")} />
        )}
      </main>
    </div>
  );
}

export function App() {
  const fallback = import.meta.env.VITE_USER_ID ?? "dev-user";
  const { userId } = useAppUser(fallback);

  return (
    <AppUiProvider userId={userId}>
      <AppSessionProvider userId={userId}>
        <AppShell />
      </AppSessionProvider>
    </AppUiProvider>
  );
}
