import { useState } from "react";

import { Chat } from "./components/Chat";
import { ExperimentBrowser } from "./components/ExperimentBrowser";
import { LakebaseBrowser } from "./components/LakebaseBrowser";
import { ReviewInbox } from "./components/ReviewInbox";
import { TemperatureMonitor } from "./components/TemperatureMonitor";
import { AppSessionProvider } from "./context/AppSessionContext";
import { useAppUser } from "./hooks/useAppUser";

type AppTab = "chat" | "lakebase" | "experiment" | "review" | "temperature";

export function App() {
  const fallback = import.meta.env.VITE_USER_ID ?? "dev-user";
  const { userId, leadershipEligible } = useAppUser(fallback);
  const [tab, setTab] = useState<AppTab>("chat");
  const leadershipEnabled = leadershipEligible === true;

  return (
    <AppSessionProvider userId={userId}>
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
        <div className="shell__user">
          <span className="shell__user-label">Signed in as</span>
          <span className="shell__user-id">{userId}</span>
        </div>
      </header>

      <nav className="shell__nav" aria-label="Main">
        <button
          type="button"
          className={`shell__nav-btn${tab === "chat" ? " shell__nav-btn--active" : ""}`}
          onClick={() => setTab("chat")}
        >
          Chat
        </button>
        {leadershipEnabled ? (
          <button
            type="button"
            className={`shell__nav-btn${tab === "lakebase" ? " shell__nav-btn--active" : ""}`}
            onClick={() => setTab("lakebase")}
          >
            Lakebase data
          </button>
        ) : null}
        <button
          type="button"
          className={`shell__nav-btn${tab === "experiment" ? " shell__nav-btn--active" : ""}`}
          onClick={() => setTab("experiment")}
        >
          Experiment
        </button>
        <button
          type="button"
          className={`shell__nav-btn${tab === "review" ? " shell__nav-btn--active" : ""}`}
          onClick={() => setTab("review")}
        >
          Review
        </button>
        <button
          type="button"
          className={`shell__nav-btn${tab === "temperature" ? " shell__nav-btn--active" : ""}`}
          onClick={() => setTab("temperature")}
        >
          Temperature
        </button>
      </nav>

      <main className="shell__main">
        {tab === "chat" ? (
          <Chat />
        ) : tab === "lakebase" ? (
          <LakebaseBrowser enabled={leadershipEnabled} />
        ) : tab === "experiment" ? (
          <ExperimentBrowser
            enabled={leadershipEnabled}
            onOpenReview={() => setTab("review")}
          />
        ) : tab === "review" ? (
          <ReviewInbox enabled={leadershipEnabled} />
        ) : (
          <TemperatureMonitor
            enabled={leadershipEnabled}
            onOpenReview={() => setTab("review")}
          />
        )}
      </main>
      </div>
    </AppSessionProvider>
  );
}
