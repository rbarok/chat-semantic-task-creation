# Judge path — beginner guide

This document explains **what the async judge worker is for**, **how it fits the chat app**, and **where its results go**.

For security and deployment context see [`SECURITY.md`](SECURITY.md) and [`README.md`](README.md).

---

## The problem it solves

The chat app uses one LLM to **capture** work from conversation: it replies to the user and may suggest a task title/description.

That is useful, but we also want a **second opinion**:

- Was this turn actually about assignable work?
- How confident is the model?
- What sentiment or themes show up?
- Should leadership see this turn for review?

Running that second LLM call **inside every chat request** would slow the UI and increase cost. Release 3 **moves the judge off the hot path** into a background job: `scripts/run_judge_worker.py`, deployed as the bundle job `turn_judge_worker`.

**Intent in one sentence:** after a chat turn is saved, the judge worker quietly reviews it and writes structured eval metadata to Lakebase—without changing what the user already saw in chat.

---

## What the judge is *not*

| The judge does | The judge does **not** |
|----------------|------------------------|
| Score and classify a turn after the fact | Block or change the chat reply |
| Flag turns for leadership review | Create confirmed tasks in `app.tasks` |
| Feed MLflow eval (via a follow-up job) | Replace the user Accept/Reject button |
| Run asynchronously on a schedule or manual trigger | Run inside the chat app (`JUDGE_ENABLED=0` there) |

**Human-in-the-loop still applies:** only explicit user confirmation creates a real task. The judge may *suggest* that something looks assignable; it never auto-persists tasks.

---

## Big picture: three lanes

```text
  SYNC (chat app)          ASYNC JUDGE (this doc)       ASYNC MLflow (sidecar)
  ----------------         ---------------------       -----------------------
  User sends message  -->  Poll queue, run judge  -->  Read Lakebase, log run
  Save messages            Write routing/analysis       in workspace experiment
  Enqueue work             Advance queue status
  Return reply to user     (user already gone)
```

1. **Sync lane** — `POST /api/chat` in the FastAPI app. Fast path only: capture LLM + `app.messages` + enqueue.
2. **Judge lane** — `run_judge_worker.py` (Databricks job). Reads the queue, calls the judge LLM, writes Lakebase.
3. **MLflow lane** — `log_mlflow_from_lakebase.py` / `turn_mlflow_sidecar` job. Reads what the judge wrote and logs eval runs (not done by the judge script itself).

The chat app **does not wait** for lanes 2 or 3.

---

## Step-by-step: one chat turn

```mermaid
flowchart TD
    A[User sends chat message] --> B[Chat app: capture LLM]
    B --> C[(app.messages)]
    B --> D[(app.turn_eval_queue<br/>status: pending_judge)]
    B --> E[User sees assistant reply<br/>+ optional task proposal]

    D --> F[Judge worker claims row]
    F --> G[Judge LLM call]
    G --> H{Assignable task?}
    H -->|yes| I[(app.conversation_analysis)]
    H --> J[(app.turn_routing)]
    I --> J
    J --> K[(queue → pending_mlflow)]

    K --> L[MLflow sidecar job]
    L --> M[Workspace MLflow experiment]

    E --> N[User Accept / Reject]
    N --> O[(app.tasks on Accept only)]
```

### 1. Chat enqueues work

When `/api/chat` finishes, it inserts a row into `app.turn_eval_queue` with status `pending_judge`. That row carries capture metadata (endpoint name, latency, whether capture proposed a task, etc.).

### 2. Judge worker picks up the row

The worker:

1. Claims rows with `FOR UPDATE SKIP LOCKED` (safe for concurrent runs).
2. Loads the user and assistant message text from `app.messages`.
3. Calls the **judge serving endpoint** with a structured prompt.
4. Parses the JSON response (assignable, confidence, sentiment, themes, rationale).

Entry point: [`scripts/run_judge_worker.py`](scripts/run_judge_worker.py).

### 3. Judge writes Lakebase (the “output”)

| Table | When | Purpose |
|-------|------|---------|
| `app.turn_routing` | Always (on success) | One row per turn: capture vs judge agreement, routing label, judge fields |
| `app.conversation_analysis` | Only if judge says assignable | Leadership / cross-team review store (confidential full text) |
| `app.turn_eval_queue` | Always | Updates status to `pending_mlflow`, sets `judge_routing`, timestamps |

On failure, the queue row becomes `failed` with a short `error_message`. Job logs in the workspace show warnings or stack traces.

**The judge worker does not write to MLflow.** It hands off to the sidecar by setting `pending_mlflow`.

### 4. MLflow sidecar (downstream)

The separate job reads `turn_eval_queue`, `turn_routing`, and messages, then logs a unified `llm_chat_turn` run to the workspace experiment (default `/Shared/llm_task_chat_eval`). It back-fills `mlflow_run_id` on the queue and routing rows.

### 5. Direct lane (user confirm — separate from judge)

If the user clicks **Accept**, the chat app writes `app.tasks` and a `turn_eval_events` row. That is observability for “what did the human decide vs what did the judge think?”—not something the judge worker triggers.

**Phase 4 — Review tab actions:**

| Action | API | Lakebase effect | Creates `app.tasks`? |
|--------|-----|-----------------|----------------------|
| Accept | `POST /api/tasks` (`user_confirmed=true`) | `user_action=accepted`, `authoritative_decision=user` | **Yes** |
| Reject | `PATCH /api/task-proposals/{id}` | `user_action=rejected`, `authoritative_decision=user` | No |
| Dismiss | `PATCH /api/review/turns/{routing_id}/dismiss` | `user_action=ignored`, `authoritative_decision=user` | No |

**`decision_status`** (API-only leadership alias): `awaiting_user` | `user_decided` | `no_proposal` | `judge_only`.  
**`assignment_source`** (API-only): `awaiting_user` | `user` | `judge` | `sentiment` — who drove the routing decision.  
`authoritative_decision=pending` is normal — it means the user has not Accept/Reject/Dismiss yet.

When the user acts after the MLflow sidecar finished (`turn_eval_queue.status=done`), the Direct lane requeues the turn for MLflow so turn runs pick up `user_action` and `authoritative_decision=user`.

---

## Routing labels (what `judge_routing` means)

After the judge runs, the queue stores a routing label used by MLflow and ops:

| Label | Meaning |
|-------|---------|
| `route_conversation_analysis` | Judge flagged assignable work and a leadership row was inserted |
| `route_messages_only` | Judge ran; turn was not assignable |
| `route_analysis_insert_failed` | Judge said assignable but the analysis insert failed |
| `judge_failed` | Judge LLM or parser failed |

These are **eval/ops labels**, not automatic task creation rules.

---

## How to run it in dev

**Typical order:**

1. Deploy the bundle (`bundle deploy -t dev`) and restart the app (`bundle run llm_task_chat -t dev`).
2. Use the **Chat** tab — turns enqueue automatically.
3. Trigger eval workers on the Chat tab (leadership-gated):
   - **Run judge worker** first
   - **Run MLflow sidecar** after judge completes
4. Inspect results without SQL:
   - **Lakebase data** tab — queue, routing, messages, analysis tables
   - **Experiment** tab — eval health aggregates + recent GenAI turn runs (no workspace URLs in API)
   - **Review** tab — sentiment, `assignment_source`, Accept/Reject/Dismiss (confirm gate unchanged)

Alternatively via CLI:

```bash
uv run databricks bundle run turn_judge_worker -t dev
uv run databricks bundle run turn_mlflow_sidecar -t dev
```

If the MLflow job runs before the judge finishes, it may find nothing to process; run again after the judge completes.

**Config:** Jobs load env from bundle/`config/job_env.json` (`JUDGE_ENABLED=1`, judge endpoint, Lakebase branch). The chat app keeps `JUDGE_ENABLED=0`. Browser tabs require `LAKEBASE_BROWSER_ENABLED=1` and `MLFLOW_BROWSER_ENABLED=1` (dev only).

---

## Where to look as a beginner

| Question | Where to look |
|----------|----------------|
| Did chat enqueue work? | **Lakebase data** → `turn_eval_queue`, or SQL below |
| Did the judge run? | **Lakebase data** → `turn_eval_queue` — `pending_mlflow`, `judge_completed_at` |
| What did the judge decide? | **Lakebase data** → `turn_routing` |
| Leadership-flagged turns? | **Lakebase data** → `conversation_analysis`, or `GET /api/conversation-analysis` |
| Eval metrics / traces? | **Experiment** tab, or MLflow UI after sidecar |
| Confirmed user tasks? | **Lakebase data** → `tasks` (Accept only — unrelated to judge) |
| Job stderr/stdout? | Databricks workspace → Jobs → `turn-judge-worker-dev` run |

Example SQL:

```sql
SELECT id, status, judge_routing, judge_completed_at, error_message
FROM app.turn_eval_queue
ORDER BY created_at DESC
LIMIT 10;
```

---

## Governance (why it is built this way)

- **Latency:** Users wait only for the capture LLM, not judge + MLflow.
- **Safety (AML.TA0011):** Judge output never inserts into `app.tasks`; confirm gate stays on the user.
- **Separation:** Chat app has eval disabled; judge runs only in governed bundle jobs with Lakebase OAuth.
- **Observability:** Lakebase holds operational truth; MLflow holds redacted eval runs for analysis over time.

---

## Key files

| File | Role |
|------|------|
| [`scripts/run_judge_worker.py`](scripts/run_judge_worker.py) | Judge job entry point |
| [`app/api/chat.py`](app/api/chat.py) | Enqueues `pending_judge` |
| [`app/repositories/turn_eval_queue.py`](app/repositories/turn_eval_queue.py) | Queue state machine |
| [`app/repositories/turn_routing.py`](app/repositories/turn_routing.py) | Per-turn capture + judge record |
| [`app/repositories/conversation_analysis.py`](app/repositories/conversation_analysis.py) | Leadership-flagged turns |
| [`app/llm/persist_policy.py`](app/llm/persist_policy.py) | When to insert analysis + routing labels |
| [`resources/jobs.yml`](resources/jobs.yml) | `turn_judge_worker` job definition |
| [`scripts/mlflow_eval_from_lakebase.py`](scripts/mlflow_eval_from_lakebase.py) | MLflow sidecar logic |
| [`scripts/log_mlflow_from_lakebase.py`](scripts/log_mlflow_from_lakebase.py) | MLflow sidecar CLI (bundle job entry) |

---

## Summary

The judge path is a **background quality and routing layer** for chat turns. The chat app saves the conversation and moves on; the judge worker later asks “was this really assignable work?” and records the answer in Lakebase for leadership, eval, and MLflow—while the user keeps full control over what becomes a real task.
