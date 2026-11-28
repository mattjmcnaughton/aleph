import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PROVISIONED_KEY, configureModelKey } from "../mocks/model-key";
import { server } from "../mocks/server";
import { App } from "./app";

// Settings → AI key, through the real router and the MSW fakes.

const KEY = "sk-or-v1-0123456789abcdef7f3a";

function goto(url: string) {
  window.history.pushState({}, "", url);
  render(<App />);
}

describe("AI key settings", () => {
  it("says keys aren't available yet, with no form, while the server can't store them", async () => {
    configureModelKey({
      available: false,
      source: null,
      hint: null,
      limit_usd: null,
      limit_reset: null,
    });
    goto("/settings/model-key");
    expect(await screen.findByTestId("model-key-unavailable")).toBeVisible();
    expect(screen.getByTestId("model-key-unavailable")).toHaveTextContent(
      "AI keys aren't available yet.",
    );
    expect(screen.queryByTestId("model-key-input")).toBeNull();
  });

  it("saves a key once and then shows only its last four characters and spend", async () => {
    let puts = 0;
    server.events.on("request:start", ({ request }) => {
      if (request.method === "PUT") puts += 1;
    });
    goto("/settings/model-key");
    expect(await screen.findByTestId("model-key-status")).toHaveTextContent("No key yet.");

    fireEvent.change(screen.getByTestId("model-key-input"), { target: { value: KEY } });
    fireEvent.click(screen.getByRole("button", { name: "Save key" }));

    expect(await screen.findByText("Your OpenRouter key ending 7f3a.")).toBeVisible();
    expect(await screen.findByTestId("model-key-spend")).toHaveTextContent("$2.40");
    expect(screen.getByTestId("model-key-input")).toHaveValue("");
    expect(document.body.textContent).not.toContain(KEY);
    expect(puts).toBe(1);
    server.events.removeAllListeners();

    fireEvent.click(screen.getByRole("button", { name: "Remove key" }));
    expect(await screen.findByText(/^No key yet\./)).toBeVisible();
  });

  it("shows OpenRouter's refusal and stores nothing", async () => {
    goto("/settings/model-key");
    fireEvent.change(await screen.findByTestId("model-key-input"), {
      target: { value: "sk-or-v1-bad-key-0000000000" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save key" }));
    expect(await screen.findByTestId("model-key-message")).toHaveTextContent(
      "OpenRouter rejected this key.",
    );
    expect(screen.getByTestId("model-key-status")).toHaveTextContent("No key yet.");
  });

  it("shows a provided key's limit and offers no way to change it", async () => {
    configureModelKey(PROVISIONED_KEY);
    goto("/settings/model-key");
    expect(await screen.findByTestId("model-key-status")).toHaveTextContent(
      "A key provided for you ending a91c, up to $10.00 a month.",
    );
    expect(await screen.findByTestId("model-key-spend")).toHaveTextContent("$7.60 of $10.00");
    expect(screen.queryByTestId("model-key-input")).toBeNull();
    expect(screen.queryByRole("button", { name: "Remove key" })).toBeNull();
  });
});
