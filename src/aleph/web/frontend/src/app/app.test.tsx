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
    expect(screen.getByRole("button", { name: "New path" })).toBeTruthy();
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
    // One way in, repeated: sign-up through the provider, never Home's chrome.
    for (const link of screen.getAllByRole("link", { name: "Start your first path" })) {
      expect(link).toHaveAttribute("href", "/auth/login?signup=1");
    }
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
