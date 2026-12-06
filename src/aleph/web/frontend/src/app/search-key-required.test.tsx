import { fireEvent, render, screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { afterEach, describe, expect, it } from "vitest";
import { API_V1_BASE, type AuthSession } from "../lib/api";
import { noSearchKeySession } from "../mocks/handlers";
import { resetSearchKey, searchKeyRequiredResponse } from "../mocks/search-key";
import { server } from "../mocks/server";
import { App } from "./app";

// Web search runs only on the learner's own Exa key (docs/model-keys.md). With
// an OpenRouter key but no Exa key, everything works except web search, which
// is off and says why rather than failing. Driven through the real router.

function serveSession(session: AuthSession): void {
  server.use(http.get(`${API_V1_BASE}/auth/session`, () => HttpResponse.json(session)));
}

async function openNewPathForm(): Promise<void> {
  window.history.pushState({}, "", "/new");
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "I'll fill in the form myself" }));
}

afterEach(() => resetSearchKey());

describe("No Exa key — New path", () => {
  it("turns the web search toggles off and says they need an Exa key", async () => {
    serveSession(noSearchKeySession);
    await openNewPathForm();
    const outline = await screen.findByRole("checkbox", {
      name: /search the web for the outline/i,
    });
    expect(outline).toBeDisabled();
    expect(screen.getByRole("checkbox", { name: /search the web for lessons/i })).toBeDisabled();
    expect(screen.getByText(/web search runs on your own exa key/i)).toBeVisible();
    // No standing OpenRouter prompt: the learner has that key.
    expect(screen.queryByTestId("model-key-notice")).toBeNull();
  });

  it("keeps the toggles on for a learner with an Exa key", async () => {
    await openNewPathForm();
    const outline = await screen.findByRole("checkbox", {
      name: /search the web for the outline/i,
    });
    expect(outline).toBeEnabled();
  });

  it("shows the Exa prompt, not the generic error, when the create is refused for it", async () => {
    server.use(http.post(`${API_V1_BASE}/paths`, () => searchKeyRequiredResponse()));
    await openNewPathForm();
    fireEvent.change(await screen.findByRole("textbox", { name: /topic/i }), {
      target: { value: "Rust ownership" },
    });
    fireEvent.click(screen.getByRole("button", { name: /build my path/i }));

    const prompt = await screen.findByTestId("search-key-required");
    expect(prompt).toHaveTextContent("Web search needs your Exa key.");
    expect(screen.queryByTestId("onboarding-error")).toBeNull();
    expect(screen.queryByTestId("model-key-required")).toBeNull();

    fireEvent.click(screen.getByTestId("search-key-required-link"));
    expect(await screen.findByTestId("search-key-settings")).toBeVisible();
  });
});

describe("No Exa key — Deploy a Beat", () => {
  it("says up front that Beats need an Exa key", async () => {
    serveSession(noSearchKeySession);
    window.history.pushState({}, "", "/beats/new");
    render(<App />);
    const notice = await screen.findByTestId("search-key-required");
    // A standing notice, not an alert: nothing was refused yet.
    expect(notice.getAttribute("role")).toBeNull();
  });
});

describe("Settings → AI key — Exa key", () => {
  it("saves a key, shows its last four characters, and removes it", async () => {
    window.history.pushState({}, "", "/settings/model-key");
    render(<App />);
    expect(await screen.findByTestId("search-key-status")).toHaveTextContent("No Exa key yet.");

    fireEvent.change(screen.getByTestId("search-key-input"), {
      target: { value: "0f1e2d3c-exa-learner-key-9b8a" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Exa key" }));
    expect(await screen.findByText("Your Exa key ending 9b8a.")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "Remove Exa key" }));
    expect(await screen.findByText("No Exa key yet.")).toBeVisible();
  });

  it("refuses a key Exa rejects, without saving it", async () => {
    window.history.pushState({}, "", "/settings/model-key");
    render(<App />);
    fireEvent.change(await screen.findByTestId("search-key-input"), {
      target: { value: "0f1e2d3c-exa-bad-key-0000-0001" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Exa key" }));
    expect(await screen.findByTestId("search-key-message")).toHaveTextContent(
      "Exa rejected this key.",
    );
    expect(screen.getByTestId("search-key-status")).toHaveTextContent("No Exa key yet.");
  });
});
