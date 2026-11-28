import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { API_V1_BASE, type AuthSession } from "../lib/api";
import { learnerUser } from "../mocks/handlers";
import { createPathBodies } from "../mocks/paths";
import { server } from "../mocks/server";
import {
  EXAMPLE_CHECK,
  EXAMPLE_RESULT,
  configureStartingPoints,
  startingPointAnswerBodies,
} from "../mocks/starting-points";
import { App } from "./app";

// Starting point on /new (docs/tdds/starting-point.md), through the real
// router and MSW. The result fills only the checked form fields, and nothing
// is created until "Build my path".

const LINK = /check what you know/i;

function useFlag(enabled: boolean): void {
  const session: AuthSession = {
    authenticated: true,
    provider: "keycloak",
    user: { ...learnerUser, feature_flags: { starting_point: enabled } },
  };
  server.use(http.get(`${API_V1_BASE}/auth/session`, () => HttpResponse.json(session)));
}

async function gotoForm(topic = "Rust ownership") {
  window.history.pushState({}, "", "/new");
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: "I'll fill in the form myself" }));
  const input = await screen.findByRole("textbox", { name: /^topic$/i });
  fireEvent.change(input, { target: { value: topic } });
}

function click(name: string | RegExp) {
  fireEvent.click(screen.getByRole("button", { name }));
}

async function answerAll() {
  click(LINK);
  // Q1: I don't know yet. Q2: the right option with a Why. Q3: an option alone.
  fireEvent.click(await screen.findByRole("radio", { name: "I don't know yet" }));
  click("Next");
  fireEvent.click(
    await screen.findByRole("radio", { name: EXAMPLE_CHECK.questions[1].options[1] }),
  );
  fireEvent.change(screen.getByRole("textbox", { name: /why\?/i }), {
    target: { value: "Because ownership moved to b." },
  });
  click("Next");
  fireEvent.click(
    await screen.findByRole("radio", { name: EXAMPLE_CHECK.questions[2].options[0] }),
  );
  click("See where I'm starting");
  return screen.findByTestId("starting-point-result");
}

describe("Starting point — /new", () => {
  it("is hidden while the flag is off", async () => {
    useFlag(false);
    await gotoForm();
    expect(screen.queryByRole("button", { name: LINK })).toBeNull();
  });

  it("sends the answers, and Use these fills only the checked changes", async () => {
    useFlag(true);
    await gotoForm();
    const guidance = screen.getByRole("textbox", {
      name: "Additional guidance",
    }) as HTMLTextAreaElement;
    fireEvent.change(guidance, { target: { value: "Use CLI examples." } });

    const card = await answerAll();
    // "I don't know yet" sends no option and no Why; a Why is sent only with an option.
    expect(startingPointAnswerBodies()).toEqual([
      [
        { question_id: "q1", option_index: null },
        { question_id: "q2", option_index: 1, why: "Because ownership moved to b." },
        { question_id: "q3", option_index: 0 },
      ],
    ]);
    expect(
      within(card)
        .getAllByTestId("starting-point-concept")
        .map((row) => row.textContent),
    ).toEqual([
      expect.stringContaining("New to you"),
      expect.stringContaining("Know it"),
      expect.stringContaining("Shaky"),
    ]);

    // Uncheck the shaky line; keep the Level and the other two.
    fireEvent.click(
      within(card).getByRole("checkbox", {
        name: new RegExp(EXAMPLE_RESULT.guidance_lines[1].slice(0, 20)),
      }),
    );
    fireEvent.click(within(card).getByRole("button", { name: "Use these" }));

    expect(guidance.value).toBe(
      [
        "Use CLI examples.",
        EXAMPLE_RESULT.guidance_lines[0],
        EXAMPLE_RESULT.guidance_lines[2],
      ].join("\n"),
    );
    expect((screen.getByRole("radio", { name: /new to it/i }) as HTMLInputElement).checked).toBe(
      true,
    );
    expect(createPathBodies()).toHaveLength(0);

    click(/build my path/i);
    await waitFor(() => expect(createPathBodies()).toHaveLength(1));
    expect(createPathBodies()[0]).toMatchObject({ level: "new_to_it", guidance: guidance.value });
  });

  it("shows a failed question run and lets the learner try again", async () => {
    useFlag(true);
    configureStartingPoints({ startFailures: 1 });
    await gotoForm();
    click(LINK);
    expect((await screen.findByRole("alert")).textContent).toContain(
      "couldn't write your questions",
    );
    click(LINK);
    await screen.findByRole("radio", { name: "I don't know yet" });
  });
});
