import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { API_V1_BASE, type AuthSession, apiFetch } from "../lib/api";
import { pathTemplate, reportContext } from "../lib/bug-report";
import { learnerUser } from "../mocks/handlers";
import { server } from "../mocks/server";
import { App } from "./app";

// Report bug (mirrored from accanto's TDD 21), through the real router and MSW.

const REPORTS = `${API_V1_BASE}/bug-reports`;
const PATH_ID = "0b6c1a4e-6f1d-4c55-9f0e-6a1b2c3d4e5f";

function session(report_bug: boolean) {
  const value: AuthSession = {
    authenticated: true,
    provider: "keycloak",
    user: { ...learnerUser, report_bug },
  };
  server.use(http.get(`${API_V1_BASE}/auth/session`, () => HttpResponse.json(value)));
}

function goto(url: string) {
  window.history.pushState({}, "", url);
  render(<App />);
}

describe("Report bug diagnostics", () => {
  it("keeps identifiers and values out of paths", () => {
    expect(pathTemplate(`/api/v1/paths/${PATH_ID}/lessons?q=Linear%20Algebra`)).toBe(
      "/api/v1/paths/:id/lessons",
    );
    // Anything that is not a lower-case route word, a date or a UUID is a value.
    expect(pathTemplate("/@matt/paths/Linear Algebra")).toBe("/:value/paths/:value");
    expect(pathTemplate("/")).toBe("/");
  });

  it("carries only the call's shape, never its error message", async () => {
    server.use(
      http.get(`${API_V1_BASE}/paths/:id`, () =>
        HttpResponse.json(
          { error: { code: "not_found", message: "Linear Algebra is gone" } },
          { status: 404 },
        ),
      ),
    );
    await expect(apiFetch(`${API_V1_BASE}/paths/${PATH_ID}?q=Linear`)).rejects.toThrow();
    const context = reportContext(`/paths/${PATH_ID}`);
    expect(context.screen).toBe("/paths/:id");
    expect(context.api[context.api.length - 1]).toMatchObject({
      method: "GET",
      path: "/api/v1/paths/:id",
      status: 404,
      code: "not_found",
    });
    expect(JSON.stringify(context)).not.toMatch(/Linear/);
  });
});

describe("Report bug", () => {
  it("does not exist for an unlisted learner", async () => {
    session(false);
    goto("/settings/about-you");
    await screen.findByTestId("account-menu");
    expect(screen.queryByRole("button", { name: "Report bug" })).toBeNull();
    fireEvent.keyDown(document, { key: ".", ctrlKey: true });
    expect(screen.queryByRole("form", { name: "Report bug" })).toBeNull();
  });

  it("opens with Ctrl+., keeps the note when a save fails and saves it on retry", async () => {
    session(true);
    let fail = true;
    const posts: unknown[] = [];
    server.use(
      http.post(REPORTS, async ({ request }) => {
        if (fail) return HttpResponse.json({}, { status: 503 });
        const body = await request.json();
        posts.push(body);
        return HttpResponse.json({ id: "r", ...(body as object) }, { status: 201 });
      }),
    );
    goto("/settings/about-you");
    await screen.findByRole("button", { name: "Report bug" });
    fireEvent.keyDown(document, { key: ".", metaKey: true });
    const form = await screen.findByRole("form", { name: "Report bug" });
    const note = within(form).getByLabelText("What happened, or what should change?");
    fireEvent.change(note, { target: { value: "Quick check skipped a question" } });
    fireEvent.click(within(form).getByRole("button", { name: "Idea" }));
    fireEvent.keyDown(note, { key: "Enter", ctrlKey: true });
    expect((await within(form).findByRole("alert")).textContent).toMatch(/not saved/);
    expect((note as HTMLTextAreaElement).value).toBe("Quick check skipped a question");

    fail = false;
    fireEvent.click(within(form).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.queryByRole("form", { name: "Report bug" })).toBeNull());
    expect(posts).toEqual([
      expect.objectContaining({
        kind: "idea",
        note: "Quick check skipped a question",
        context: expect.objectContaining({ screen: "/settings/about-you", build: "dev" }),
      }),
    ]);
    expect(screen.getByTestId("report-bug-saved")).toHaveTextContent("Report saved.");
  });

  it("lists open reports in Settings and closes one", async () => {
    session(true);
    const context = reportContext("/");
    let reports = [
      {
        id: "r1",
        kind: "bug",
        note: "Lesson title wraps badly",
        context,
        status: "open",
        created_at: "2026-11-27T10:00:00Z",
        resolved_at: null,
      },
      {
        id: "r2",
        kind: "fix",
        note: "Typo on Home",
        context,
        status: "done",
        created_at: "2026-11-26T10:00:00Z",
        resolved_at: "2026-11-27T10:00:00Z",
      },
    ];
    server.use(
      http.get(REPORTS, () => HttpResponse.json(reports)),
      http.patch(`${REPORTS}/:id`, async ({ params, request }) => {
        const { status } = (await request.json()) as { status: string };
        reports = reports.map((r) => (r.id === params.id ? { ...r, status } : r));
        return HttpResponse.json(reports.find((r) => r.id === params.id));
      }),
    );
    goto("/settings/bug-reports");
    const list = await screen.findByTestId("bug-report-list");
    expect(list).toHaveTextContent("Lesson title wraps badly");
    expect(list).not.toHaveTextContent("Typo on Home");
    fireEvent.click(screen.getByRole("button", { name: "Show closed" }));
    expect(screen.getByTestId("bug-report-list")).toHaveTextContent("Typo on Home");
    fireEvent.click(screen.getByRole("button", { name: "Hide closed" }));

    fireEvent.change(screen.getByLabelText("Status of “Lesson title wraps badly”"), {
      target: { value: "done" },
    });
    expect(await screen.findByText("No open reports.")).toBeVisible();
  });
});
