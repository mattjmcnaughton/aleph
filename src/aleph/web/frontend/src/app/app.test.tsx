import "@testing-library/jest-dom/vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { API_V1_BASE } from "../lib/api";
import { signedOutSession } from "../mocks/handlers";
import { server } from "../mocks/server";
import { App } from "./app";

describe("App shell + auth gate", () => {
  it("can leave the sign-in error without browser controls", async () => {
    server.use(http.get(`${API_V1_BASE}/auth/session`, () => HttpResponse.json(signedOutSession)));
    window.history.pushState({}, "", "/login?error=auth_failed");
    render(<App />);
    const back = await screen.findByRole("link", { name: "Back to sign in" });
    fireEvent.click(back);
    await waitFor(() =>
      expect(screen.queryByText("Sign-in didn't complete. Try again.")).toBeNull(),
    );
    expect(screen.getByRole("link", { name: "Continue with Keycloak (dev)" })).toBeVisible();
  });

  it("[AL-060] renders the signed-in shell for an authenticated learner", async () => {
    window.history.pushState({}, "", "/");

    render(<App />);

    expect(await screen.findByRole("heading", { name: /Welcome back, Dev\./ })).toBeTruthy();
    // App chrome is present when signed in.
    expect(screen.getByRole("link", { name: "Aleph home" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Sign out" })).toBeTruthy();
    expect(screen.getByTestId("new-menu-button")).toBeTruthy();
  });

  it("loads Home with one GET for each thing it shows", async () => {
    // Production has push configured; the default fake's 404 would be retried.
    server.use(
      http.get(`${API_V1_BASE}/push-config`, () => HttpResponse.json({ vapid_public_key: "k" })),
    );
    const gets: string[] = [];
    const record = ({ request }: { request: Request }) => {
      if (request.method === "GET") gets.push(new URL(request.url).pathname);
    };
    server.events.on("request:start", record);
    try {
      window.history.pushState({}, "", "/");
      render(<App />);
      await screen.findByTestId("paths-switcher");
      const expected = [
        "/api/v1/auth/session",
        "/api/v1/beats",
        "/api/v1/paths",
        "/api/v1/progress/summary",
        "/api/v1/push-config",
      ];
      await waitFor(() => expect([...gets].sort()).toEqual(expected));
      // Nothing arrives late: a second reader of the same data would be here by now.
      await new Promise((resolve) => setTimeout(resolve, 100));
      expect([...gets].sort()).toEqual(expected);
    } finally {
      server.events.removeListener("request:start", record);
    }
  });

  it("does not offer retired flashcards or Settings surfaces", async () => {
    window.history.pushState({}, "", "/");

    render(<App />);

    await screen.findByRole("heading", { name: /Welcome back, Dev\./ });
    expect(screen.queryByRole("link", { name: "Settings" })).toBeNull();
    expect(screen.queryByText(/flashcards|cards due|review/i)).toBeNull();
  });

  it("shows a signed-out visitor the landing page at the root", async () => {
    server.use(http.get(`${API_V1_BASE}/auth/session`, () => HttpResponse.json(signedOutSession)));
    window.history.pushState({}, "", "/");

    render(<App />);

    expect(await screen.findByRole("heading", { level: 1, name: /Name a topic\./ })).toBeTruthy();
    expect(window.location.pathname).toBe("/");
    // One way in, repeated: Request access, never open sign-up or Home's chrome.
    expect(screen.getAllByRole("button", { name: "Request access" })).toHaveLength(2);
    expect(screen.queryByRole("link", { name: "Start your first path" })).toBeNull();
    expect(screen.getByTestId("public-header")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();

    // The example lesson answers locally: no Attempt reaches the API.
    fireEvent.click(screen.getAllByTestId("quick-check-option")[0]);
    fireEvent.click(screen.getByTestId("quick-check-submit"));
    expect(await screen.findByTestId("outcome-reveal")).toHaveAttribute(
      "data-outcome",
      "incorrect",
    );
  });

  it("sends a visitor's email as an Access request and says they're on the list", async () => {
    let body: unknown = null;
    server.use(
      http.get(`${API_V1_BASE}/auth/session`, () => HttpResponse.json(signedOutSession)),
      http.post(`${API_V1_BASE}/access-requests`, async ({ request }) => {
        body = await request.json();
        return HttpResponse.json({ requested: true }, { status: 202 });
      }),
    );
    window.history.pushState({}, "", "/");
    render(<App />);

    const [form] = await screen.findAllByTestId("request-access-form");
    const email = form.querySelector<HTMLInputElement>('input[name="email"]');
    if (!email) throw new Error("no email field");
    fireEvent.change(email, { target: { value: "visitor@example.test" } });
    fireEvent.submit(form);

    expect(await screen.findByText("You're on the list.")).toBeVisible();
    expect(body).toEqual({ email: "visitor@example.test", website: "" });
    // The other form, at the foot, is still there.
    expect(screen.getAllByRole("button", { name: "Request access" })).toHaveLength(1);
  });

  it("keeps the form and says why when the request is refused", async () => {
    server.use(
      http.get(`${API_V1_BASE}/auth/session`, () => HttpResponse.json(signedOutSession)),
      http.post(`${API_V1_BASE}/access-requests`, () =>
        HttpResponse.json(
          {
            error: {
              code: "rate_limited",
              message: "Too many requests right now. Try again later.",
            },
          },
          { status: 429 },
        ),
      ),
    );
    window.history.pushState({}, "", "/");
    render(<App />);

    const [form] = await screen.findAllByTestId("request-access-form");
    const email = form.querySelector<HTMLInputElement>('input[name="email"]');
    if (!email) throw new Error("no email field");
    fireEvent.change(email, { target: { value: "visitor@example.test" } });
    fireEvent.submit(form);

    expect(await screen.findByRole("alert")).toHaveTextContent("Too many requests right now.");
    expect(screen.getAllByRole("button", { name: "Request access" })).toHaveLength(2);
  });

  it("tells a refused first sign-in its email isn't approved and offers another", async () => {
    server.use(http.get(`${API_V1_BASE}/auth/session`, () => HttpResponse.json(signedOutSession)));
    window.history.pushState({}, "", "/?access=not_approved");
    render(<App />);

    expect(
      await screen.findByRole("heading", { level: 1, name: /doesn't have an Aleph account yet/ }),
    ).toBeTruthy();
    expect(screen.getByRole("link", { name: "Use another email" })).toHaveAttribute(
      "href",
      "/login",
    );
    // The overview below the hero is unchanged.
    expect(screen.getByRole("heading", { name: "Connect Claude or Amp" })).toBeTruthy();
  });

  it("[AL-060] redirects an unauthenticated visitor off a protected route to sign in", async () => {
    server.use(http.get(`${API_V1_BASE}/auth/session`, () => HttpResponse.json(signedOutSession)));
    window.history.pushState({}, "", "/new");

    render(<App />);

    expect(await screen.findByRole("heading", { name: "Sign in to Aleph" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Continue with Keycloak (dev)" })).toBeTruthy();
    // No app chrome on the login surface.
    expect(screen.queryByRole("button", { name: "Sign out" })).toBeNull();
  });

  it("[AL-060] names the configured OIDC provider on the login screen", async () => {
    server.use(
      http.get(`${API_V1_BASE}/auth/session`, () =>
        HttpResponse.json({ authenticated: false, provider: "auth0", user: null }),
      ),
    );
    window.history.pushState({}, "", "/login");

    render(<App />);

    expect(await screen.findByRole("link", { name: "Continue with Auth0" })).toBeTruthy();
  });

  it("[AL-060] signs out and lands back on the login screen", async () => {
    window.history.pushState({}, "", "/");

    render(<App />);

    fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Sign in to Aleph" })).toBeTruthy();
    });
  });
});
