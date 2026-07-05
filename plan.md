# Plan — LLM Task Chat

**North star:** Governed **conversation analysis and knowledge sharing** across teams — LLM-as-judge flags actionable work from chat, persists flagged turns to Lakebase for leadership visibility, and logs eval metadata in MLflow — without leaking raw customer data or bypassing access controls.

**Release 1 (complete):** Chat app with human-in-the-loop task capture, dev deploy, Security Reviewer sign-off (T0–T24).

**Release 2 (complete):** Per-turn LLM judge + MLflow eval + Lakebase flagged-turn store + UC leadership share layer (T25–T40).

**Release 3 (complete):** Async eval worker — decouple judge/MLflow from chat; Lakebase queue; task-confirm observability (T41–T56). **Spec:** `.cursor/specs/part3.md` · **Overview:** [`judge-path.md`](judge-path.md)

**Release 4 (complete):** Leadership Review tab, eval health, `assignment_source` clarity — user vs judge vs sentiment (T60–T69). **Spec:** [`.cursor/specs/phase4.md`](.cursor/specs/phase4.md)

**Release 5 (spec locked):** Temperature layer — sentiment from all governed datapoints, emotional efficiency mapping, session time series & events for leadership (T70–T82). **Spec:** [`.cursor/specs/phase5.md`](.cursor/specs/phase5.md). Governance: aggregates only in leadership surfaces — no credentials, tokens, paths, or raw IDs.

**Governing policy:** `.cursor/rules/security.mdc`  
**Tasks:** `.cursor/specs/tasks.md`

**Prerequisite for agents:** T0 — uv virtualenv (`.cursor/rules/shell-env-ids.mdc`)

---

## Constraints (all phases)

### Must

- Human-in-the-loop before `app.tasks` INSERT (AML.TA0011) — **unchanged**
- Persona isolation: one persona per task
- Parameterized SQL; no secrets in repo
- Dev environment default until staging/prod explicitly approved
- Python via **uv** and project `.venv` only
- Preflight before every task: `.cursor/rules/shell-env-ids.mdc` → T<N>
- Server-side LLM parse + schema validation before Lakebase or MLflow writes
- Redact secrets and full raw prompts from logs and MLflow by default (AML.TA0010)
- Judge runs on **every** chat turn from the frontend (`POST /api/chat`)

### Must Not

- Auto-persist **`app.tasks`** from LLM or judge output (confirm gate stays on Accept)
- Auto-promote judge-flagged rows to `app.tasks` without user confirmation
- Prod UC/Lakebase/deploy without Security Reviewer
- Client-side LLM keys or Postgres credentials
- Publish unclassified raw transcripts to UC leadership tables

### Out of scope (Release 2)

- Prod deploy
- Replacing human confirm with judge confidence threshold alone
- Live audio / STT
- Automated prompt tuning from MLflow (later milestone)

---

## Release 1 — Phases 0–7 (complete)

| Phase | Deliverable | Status |
|-------|-------------|--------|
| P0 Scaffold | uv, bundle, app skeleton | done |
| P1 Lakebase | `app.*` operational tables + grants | done |
| P2 Unity Catalog | dev catalog + sync stub | done |
| P3 LLM | Client, parser, prompts | done |
| P4 Backend | Chat, proposals, confirmed tasks API | done |
| P5 Frontend | Chat UI + confirm UX | done |
| P6 Platform | Dev bundle deploy | done |
| P7 Integration | Tests + final Security sign-off | done |

**Post-deploy (one-time):** Grant app PG login role → `llm_task_chat_app` — [`sql/lakebase/004_grant_app_login_to_runtime_role.sql`](sql/lakebase/004_grant_app_login_to_runtime_role.sql).

### Release 1 sign-off (2026-06-30)

| Control | Status |
|---------|--------|
| AML.TA0011 Human-in-the-loop | Pass — `/api/tasks` requires `user_confirmed`; UI Accept-only |
| AML.T0051 Prompt injection | Pass — parser guards in `app/llm/parser.py` |
| AML.T0053 No LLM→task writes | Pass — chat handler has no `app.tasks` INSERT |
| AML.T0040 / AML.T0029 LLM access | Pass — workspace auth; rate limiter |
| AML.TA0012 Least privilege | Pass — Lakebase grants; bundle permissions |
| AML.TA0013 Credentials | Pass — OAuth in-memory; `valueFrom` in `app.yaml` |
| Environment separation | Pass — bundle dev target only |

**Must not regress:** auto-persist tasks from LLM; secrets in repo/prompts/logs; prod deploy without new Security Reviewer task.

---

## Release 2 — Phase 2: Judge, MLflow eval & leadership sharing

### Why

Teams need **efficiency and knowledge sharing** between unrelated groups (e.g. leadership) without everyone reading raw chat logs. Each user message should get:

1. Normal conversational response (capture LLM — unchanged)
2. **LLM-as-judge** analysis: sentiment + “is this an assignable task?”
3. **MLflow** run for every turn (eval params/metrics; redacted by default)
4. **Lakebase** row when the judge flags a **possible task** — shared operational store for leadership review (not the same as confirmed `app.tasks`)

Confirmed work items still flow through the existing Accept → `POST /api/tasks` gate.

### What (target outcome)

| Turn outcome | Capture LLM | Judge LLM | MLflow | Lakebase |
|--------------|-------------|-----------|--------|----------|
| Every request | Reply + optional UI proposal | Sentiment + assignability score | Always (best-effort) | — |
| Judge: possible task | (unchanged) | `is_assignable_task=true` | Run + metrics | INSERT `app.conversation_analysis` |
| Judge: not a task | (unchanged) | `is_assignable_task=false` | Params/metrics only | — |
| User Accept in UI | — | — | — | Existing `app.task_proposals` → `app.tasks` |

### Architecture

```text
Frontend POST /api/chat (every user message)
  ├─ Capture LLM → parse → ChatResponse (unchanged UX)
  ├─ Judge LLM   → parse → sentiment + is_assignable_task
  ├─ MLflow      → log redacted turn + metrics (always, best-effort)
  └─ Lakebase    → IF is_assignable_task → app.conversation_analysis
                                              (request/response + judge fields)

Leadership / analytics readers
  └─ UC dev_llm_chat.analytics ← sync from Lakebase (governed share layer)

User Accept → app.tasks (unchanged human-in-the-loop gate)
```

```mermaid
flowchart TB
  User --> ChatUI
  ChatUI --> Backend
  Backend --> CaptureLLM["Capture LLM"]
  Backend --> JudgeLLM["Judge LLM"]
  CaptureLLM --> ChatResponse
  JudgeLLM --> Policy["Persist policy"]
  Policy --> MLflow["MLflow experiment"]
  Policy -->|possible task| LakebaseAnalysis["app.conversation_analysis"]
  Policy -->|not a task| MLflow
  LakebaseAnalysis --> UCSync["UC analytics — leadership"]
  ChatUI -->|Accept confirm| Tasks["app.tasks"]
```

### Judge output schema

```json
{
  "is_assignable_task": true,
  "confidence": 0.85,
  "sentiment_polarity": "neutral",
  "themes": ["follow-up", "customer-request"],
  "rationale": "User asked to follow up with customer by Friday.",
  "suggested_title": "Follow up with customer by Friday"
}
```

| Field | Type | Notes |
|-------|------|-------|
| `is_assignable_task` | bool | Triggers Lakebase persist when true |
| `confidence` | float 0–1 | Logged to MLflow; optional backend threshold |
| `sentiment_polarity` | enum | `positive` \| `neutral` \| `negative` |
| `themes` | string[] | Short labels for aggregation |
| `rationale` | string | Truncated before MLflow artifact |
| `suggested_title` | string \| null | Informational; not auto-shown as confirmed task |

### MLflow (every turn)

**Experiment:** `MLFLOW_EXPERIMENT_NAME` (default `/Shared/llm_task_chat_eval`)

**Params (redacted default):** `session_id`, turn index, endpoints, message lengths, SHA-256 hashes, `lakebase_persisted` (0/1)

**Metrics:** `judge_is_assignable`, `judge_confidence`, `capture_has_proposal`, `capture_judge_agreement`, token counts, latencies, sentiment encoded as metric/tag where appropriate

**Artifacts:** `redacted_turn.json` — truncated text (~500 chars/side), judge rationale, parse outcomes

**Skills:** `databricks-mlflow-evaluation` (installed via `databricks aitools install --scope=project`)

### Lakebase — `app.conversation_analysis` (new)

Stores **judge-flagged** turns for leadership / cross-team visibility:

| Column | Purpose |
|--------|---------|
| `session_id`, `user_message_id`, `assistant_message_id` | Link to operational chat |
| `user_content`, `assistant_content` | Request/response (confidential) |
| `is_assignable_task`, `confidence`, `sentiment_polarity`, `themes`, `rationale`, `suggested_title` | Judge output |
| `mlflow_run_id` | Trace back to eval run |
| `created_at` | Audit |

**Classification:** confidential (full message text). Not written when judge says not a task.

### Unity Catalog — leadership share layer

- Table(s) in `dev_llm_chat.analytics` for governed readers (leadership persona)
- Sync from Lakebase `app.conversation_analysis` (inline or batch — see T25 decision)
- Tags/masking per `.cursor/rules/security.mdc`; no raw PII in open analytics without classification

### Human decisions (confirmed 2026-06-30 — T25)

| Decision | Recorded choice |
|----------|-----------------|
| Judge mode | **Active persist** — INSERT `app.conversation_analysis` when `is_assignable_task=true` |
| MLflow content | **Redacted default** — hashes, lengths, metrics; truncated artifact in dev experiment |
| MLflow experiment | `/Shared/llm_task_chat_eval` (override via `MLFLOW_EXPERIMENT_NAME`) |
| UC sync model | **Inline Lakebase + batch UC** — real-time row on flag; sync job to `dev_llm_chat.analytics` (T37) |
| UC analytics table | `dev_llm_chat.analytics.conversation_analysis` (structured; no extra raw columns beyond policy) |
| Confidence threshold | **Log only in Release 2** — persist when `is_assignable_task=true`; no minimum confidence gate yet |
| Leadership access | UC `SELECT` grants on analytics schema + `GET /api/conversation-analysis` (T38) |
| Judge endpoint | Same as capture (`LLM_SERVING_ENDPOINT_NAME`); optional `JUDGE_SERVING_ENDPOINT_NAME` |
| `app.tasks` gate | **Unchanged** — judge never INSERTs `app.tasks`; Accept + `user_confirmed` only |
| Databricks skills | `databricks-mlflow-evaluation`, `databricks-core` installed (project scope) |

**Security note (AML.TA0011):** `app.conversation_analysis` is leadership visibility for *possible* tasks; `app.tasks` remains confirmed work only.

### Security (MITRE ATLAS)

| Control | Requirement |
|---------|-------------|
| AML.T0051 | Injection guards on judge parser |
| AML.T0053 | Judge cannot INSERT `app.tasks`; Backend policy module owns Lakebase writes |
| AML.TA0011 | Human confirm for `app.tasks` unchanged |
| AML.TA0010 | Redacted MLflow; classified Lakebase/UC content |
| AML.TA0012 | Least-privilege grants on new tables |
| AML.T0029 | Judge counts toward rate limit |

### Phase 2 task map

| Task | Deliverable |
|------|-------------|
| T25 | Human decisions recorded | done |
| T26 | Lakebase `app.conversation_analysis` migration | done |
| T27 | Lakebase grants for analysis table | done |
| T28 | Security review — Lakebase analysis layer | done |
| T29 | Judge prompts + parser (sentiment + assignability) | done |
| T30 | Security review — judge | done |
| T31 | MLflow turn logger + `EvalConfig` | done |
| T32 | Security review — MLflow redaction | done |
| T33 | Backend repository + persist policy | done |
| T34 | Chat handler integration (judge + MLflow + Lakebase) | done |
| T35 | Security review — backend persist path | done |
| T36 | UC leadership analytics tables + grants | done |
| T37 | Lakebase → UC sync job (dev) | done |
| T38 | Leadership read API | done |
| T39 | Bundle + env for MLflow/judge | done |
| T40 | Integration test + Phase 2 Security sign-off | done |

Details: `.cursor/specs/tasks.md` (T25–T40).

---

## Release 3 — Async eval: Sync / Async / Direct (complete)

**Spec:** [`.cursor/specs/part3.md`](.cursor/specs/part3.md) · **Beginner guide:** [`judge-path.md`](judge-path.md)  
**Tasks:** T41–T56 in `.cursor/specs/tasks.md`

### Lanes

| Lane | What | Latency impact |
|------|------|----------------|
| **Sync** | Capture LLM + `app.messages` + queue enqueue | User waits for capture only |
| **Async (judge job)** | Judge LLM → `turn_routing` + `conversation_analysis` | None on chat |
| **Async (MLflow sidecar)** | Notebook/job reads Lakebase → workspace MLflow params | None on chat |
| **Direct** | User Accept → `app.tasks` + confirm event → MLflow | User-initiated |

**Key decision:** MLflow `log_params` are **not** written in the chat app or judge worker — a **Lakebase-reading notebook sidecar** (T50) logs eval runs in a separate job thread.

**Must not regress:** AML.TA0011 human confirm; dev-only default.

---

## Release 4 — Leadership review, eval health & assignment clarity (complete)

**Spec:** [`.cursor/specs/phase4.md`](.cursor/specs/phase4.md)  
**Tasks:** T60–T69 in `.cursor/specs/tasks.md` — **done** (Security sign-off T68, 2026-07-02)

### Why

Phase 3 built the async eval factory. Phase 4 adds the **control room**: trust MLflow runs, explain routing state, and give leadership one place to see **sentiment vs user-confirmed tasks vs judge flags**.

### Decision model — three concepts (do not conflate)

| Concept | Who | Creates `app.tasks`? |
|---------|-----|----------------------|
| **Sentiment / themes** | Judge LLM (async) | Never — eval + visibility only |
| **Judge flag** (`judge_assignable`) | Judge LLM | Never — recommendation only |
| **Capture proposal** | Capture LLM (sync UI) | Never — user must Accept |
| **Confirmed task** | **User** (Accept + confirm) | **Yes** — only authoritative work item |

**Judge never assigns tasks.** **User never sees judge sentiment in chat** — async, shown in Review tab.

### `authoritative_decision` — why so many `pending`

| Value | Meaning |
|-------|---------|
| `pending` | Judge/capture done; user has **not** Accept/Reject/Dismiss — **normal for most turns** |
| `user` | User acted — Accept, Reject, or Dismiss (T65) |
| `judge` / `capture` | Reserved; **must not** auto-create tasks |

`pending` ≠ pipeline failure. It means **awaiting user Direct lane** when a proposal or judge flag exists.

### Leadership tracking: `assignment_source` (Phase 4 API — computed)

Unified label for Review tab (join `turn_routing` + `conversation_analysis` + `app.tasks`):

| Source | Meaning |
|--------|---------|
| `user_confirmed_task` | Confirmed row in `app.tasks` — **user assigned work** |
| `user_rejected` | User rejected proposal |
| `user_dismissed` | User dismissed judge flag (T65) |
| `awaiting_user` | Proposal or judge flag; no user action yet |
| `judge_flagged_only` | Judge assignable + sentiment; no confirmed task |
| `capture_proposal_only` | Capture proposed; judge not assignable |
| `no_assignment_signal` | Ordinary chat turn |

**Sentiment vs assignment columns (Review tab):**

```text
judge_sentiment / themes     ← how the turn felt (judge)
judge_assignable             ← judge thinks it could be a task
capture_proposed_task        ← capture LLM showed proposal card
app.tasks                    ← user confirmed work (authoritative)
capture_judge_agreement      ← capture vs judge agree on “task-ness”
user_overrides_judge         ← user Accept/Reject disagreed with judge
```

### Architecture (Phase 4 additions)

```mermaid
flowchart LR
  subgraph r3 [Release 3]
    CHAT[Chat] --> TR[(turn_routing)]
    JUDGE[Judge job] --> TR
    JUDGE --> CA[(conversation_analysis)]
    CHAT -->|Accept| TASKS[(app.tasks)]
    CHAT -->|Accept/Reject| TR
  end

  subgraph r4 [Release 4]
    REV[Review tab] --> API[GET /api/review/turns]
    API --> TR
    API --> CA
    API --> TASKS
    HEALTH[Eval health] --> API2[GET /api/eval/health]
    API2 --> MLF[MLflow + queue stats]
  end
```

### Deliverables by theme

| Theme | Tasks | Outcome |
|-------|-------|---------|
| Eval health | T61–T62 | Trust experiments — runs, params, queue backlog |
| Review & assignment clarity | T63–T65 | Review tab; `assignment_source`; dismiss/ignored |
| MLflow loop close | T66 | User action reflected in MLflow after sidecar |
| UC analytics | T67 | Selective metadata → `dev_llm_chat.analytics.*` |
| Sign-off | T68–T69 | Security + workspace verify |

### Human decisions (Phase 4 — confirm before T64)

| Decision | Recorded default (dev) |
|----------|------------------------|
| Review tab label | **Review** |
| Dismiss → `user_action=ignored`, `authoritative_decision=user` | **Yes** |
| Task create from Review | Reuse **`POST /api/tasks`** confirm gate only |
| UC sync | Metadata + redacted previews — **no full message dumps** |

**Must not regress:** AML.TA0011 human confirm; judge cannot INSERT `app.tasks`; dev-only browser flags until prod replan.

---

## Release 5 — Temperature layer & leadership time series (T70–T82)

**Spec:** [`.cursor/specs/phase5.md`](.cursor/specs/phase5.md) — **T70 done**  
**North star:** Feel reality before you decide — session Temperature tab (time series, events, currents, suggestions). Execution speed ≠ decision speed.

**End goal:** Measure sentiment from **all governed app datapoints**; map human touch and decisions for **emotional efficiency** (`decision_latency`, `override_rate`, `mood_decision_gap`, etc.).

**Governance:** Leadership APIs, UI, logs, UC sync, and verify scripts return **aggregates only** — no credentials, tokens, workspace paths/URLs, or raw identifiers. Temperature never INSERTs `app.tasks` (AML.TA0011). **Implementation complete (T70–T82)** — apply Lakebase migration + deploy for live data.

| Control | Phase 5 rule |
|---------|----------------|
| Sentiment sources | All inventory tables in phase5.md — not judge-only |
| Human touch | `user_action`, `user_overrides_judge`, `turn_eval_events` → efficiency scalars |
| Redaction | AML.TA0010 / AML.TA0013 — no secrets or infra IDs in leadership surfaces |
| Autonomy | Tier-1 integrator writes pulse tables only; L2 blocks auto task/chat |
| Confirm gate | Unchanged — Temperature suggests; Review/Chat commits |

---

## Human decisions (Release 1 — recorded)

- UC catalog: `dev_llm_chat`
- Lakebase instance: `llm-chat-dev`
- LLM endpoint: workspace Foundation Model (confirm per env)
- Frontend: React/Vite

---

## Next step

**Release 1 (T0–T24):** complete.

**Release 2 / Phase 2 (T25–T40):** complete.

**Release 3 / Part 3 (T41–T56):** complete.

**Phase 3.1 (T57–T59):** complete — Lakebase + Experiment tabs, eval poll reliability, Security sign-off.

**Release 4 / Phase 4 (T60–T69):** **complete**.

**Release 5 / Phase 5 (T70–T82):** **complete** — apply Lakebase migration, deploy, run integrator. See [`.cursor/specs/phase5.md`](.cursor/specs/phase5.md).
