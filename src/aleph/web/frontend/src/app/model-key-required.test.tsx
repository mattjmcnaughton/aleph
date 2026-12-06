import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { API_V1_BASE, type AuthSession } from "../lib/api";
import { learnerUser, noModelKeySession } from "../mocks/handlers";
import { hasModelKey, modelKeyRequiredResponse } from "../mocks/model-key";
import { server } from "../mocks/server";
import { App } from "./app";

// Aleph's AI runs only on the learner's own OpenRouter key (docs/model-keys.md).
// Without one: a standing prompt under the header while the session says so,
// and the same prompt in place of the generic failure when an AI action is
// refused with `409 model_key_required`. Driven through the real router.

function serveSession(session: AuthSession): void {
  server.use(http.get(`${API_V1_BASE}/auth/session`, () => HttpResponse.json(session)));
}

function goto(url: string): void {
  window.history.pushState({}, "", url);
  render(<App />);
}

describe("No AI key — the app-wide prompt", () => {
  it("shows under the header while the session has no key, linking to Settings → AI key", async () => {
    serveSession(noModelKeySession);
    goto("/");
    await screen.findByTestId("paths-switcher");

    const notice = await screen.findByTestId("model-key-notice");
    expect(notice).toHaveTextContent("Add your OpenRouter key to use Aleph's AI.");
    // A standing notice, not an alert: it was not caused by anything just done.
    expect(notice.getAttribute("role")).toBeNull();

    fireEvent.click(screen.getByTestId("model-key-notice-link"));
    expect(await screen.findByTestId("model-key-settings")).toBeVisible();
    // Not repeated on the page where the key is added.
    expect(screen.queryByTestId("model-key-notice")).toBeNull();
  });

  it("stays off the OAuth consent page, whose one action is Connect", async () => {
    serveSession(noModelKeySession);
    goto("/connect");
    await screen.findByRole("heading", { name: "No app is waiting" });
    expect(screen.queryByTestId("model-key-notice")).toBeNull();
  });

  it("is absent once the learner has a key", async () => {
    goto("/");
    await screen.findByTestId("paths-switcher");
    expect(screen.queryByTestId("model-key-notice")).toBeNull();
  });

  it("goes away when a key is saved, because the session is refetched", async () => {
    // A session that answers from the key fake, like the real one does.
    server.use(
      http.get(`${API_V1_BASE}/auth/session`, () =>
        HttpResponse.json({
          authenticated: true,
          provider: "keycloak",
          user: { ...learnerUser, has_model_key: hasModelKey() },
        } satisfies AuthSession),
      ),
    );
    goto("/");
    fireEvent.click(await screen.findByTestId("model-key-notice-link"));

    fireEvent.change(await screen.findByTestId("model-key-input"), {
      target: { value: "sk-or-v1-0123456789abcdef7f3a" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save key" }));
    expect(await screen.findByText("Your OpenRouter key ending 7f3a.")).toBeVisible();

    // Back home through the router: same cache, so only a refetch can clear it.
    fireEvent.click(screen.getByRole("link", { name: /your paths/i }));
    await screen.findByTestId("paths-switcher");
    await waitFor(() => expect(screen.queryByTestId("model-key-notice")).toBeNull());
  });
});

describe("No AI key — a refused AI action", () => {
  it("shows the prompt, not the generic error, when New path is refused", async () => {
    server.use(http.post(`${API_V1_BASE}/paths`, () => modelKeyRequiredResponse()));
    goto("/new");
    fireEvent.click(await screen.findByRole("button", { name: "I'll fill in the form myself" }));
    fireEvent.change(await screen.findByRole("textbox", { name: /topic/i }), {
      target: { value: "Rust ownership" },
    });
    fireEvent.click(screen.getByRole("button", { name: /build my path/i }));

    const prompt = await screen.findByTestId("model-key-required");
    expect(prompt.getAttribute("role")).toBe("alert");
    expect(screen.queryByTestId("onboarding-error")).toBeNull();
    // The topic is kept: nothing was created, and the form is still there.
    expect(screen.getByRole("textbox", { name: /topic/i })).toHaveValue("Rust ownership");

    fireEvent.click(screen.getByTestId("model-key-required-link"));
    expect(await screen.findByTestId("model-key-settings")).toBeVisible();
  });
});
