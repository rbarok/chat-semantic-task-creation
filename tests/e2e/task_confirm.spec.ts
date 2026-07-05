/**
 * Task confirmation flow tests (AML.TA0011).
 * Component-level E2E with mocked fetch — no browser/system deps required.
 */

import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createElement } from "react";

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { TaskProposal } from "../../src/components/TaskProposal";

const SESSION_ID = "11111111-1111-1111-1111-111111111111";
const PROPOSAL_ID = "22222222-2222-2222-2222-222222222222";
const TASK_ID = "33333333-3333-3333-3333-333333333333";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderProposal(
  props: {
    onResolved?: () => void;
  } = {},
) {
  return render(
    createElement(TaskProposal, {
      sessionId: SESSION_ID,
      userId: "dev-user",
      proposal: { title: "Follow up call", description: "Pricing question" },
      onResolved: props.onResolved ?? vi.fn(),
    }),
  );
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("task proposal confirmation", () => {
  it("reject does not call task persist API", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    const onResolved = vi.fn();
    const user = userEvent.setup();

    renderProposal({ onResolved });

    await user.click(screen.getByRole("button", { name: "Reject" }));

    expect(onResolved).toHaveBeenCalledOnce();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("accept creates one task row after explicit click", async () => {
    const proposalPosts: unknown[] = [];
    const taskPosts: unknown[] = [];

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/api/task-proposals") && init?.method === "POST") {
          proposalPosts.push(JSON.parse(String(init.body)));
          return jsonResponse(
            {
              id: PROPOSAL_ID,
              session_id: SESSION_ID,
              message_id: null,
              title: "Follow up call",
              description: "Pricing question",
              payload: null,
              status: "pending",
            },
            201,
          );
        }
        if (url.endsWith("/api/tasks") && init?.method === "POST") {
          taskPosts.push(JSON.parse(String(init.body)));
          return jsonResponse(
            {
              id: TASK_ID,
              proposal_id: PROPOSAL_ID,
              user_id: "dev-user",
              title: "Follow up call",
              description: "Pricing question",
              status: "open",
            },
            201,
          );
        }
        return jsonResponse({ detail: "unexpected request" }, 404);
      }),
    );

    const user = userEvent.setup();
    renderProposal();

    await user.click(screen.getByRole("button", { name: "Accept" }));

    await waitFor(() => {
      expect(screen.getByLabelText("Task confirmed")).toBeDefined();
    });

    expect(proposalPosts).toHaveLength(1);
    expect(taskPosts).toHaveLength(1);
    expect(taskPosts[0]).toMatchObject({
      user_confirmed: true,
      proposal_id: PROPOSAL_ID,
      user_id: "dev-user",
    });
  });

  it("does not embed secrets in TaskProposal source", () => {
    const sourcePath = join(
      dirname(fileURLToPath(import.meta.url)),
      "../../src/components/TaskProposal.tsx",
    );
    const source = readFileSync(sourcePath, "utf8").toLowerCase();
    expect(source).not.toMatch(/dapi|password|api_key|lakebase_database/);
    expect(source).not.toContain('fetch("/api/chat"');
  });
});
