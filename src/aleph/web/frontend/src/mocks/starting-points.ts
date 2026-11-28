// Contract-shaped fakes for the Starting points API (`POST /starting-points`,
// `POST /starting-points/{id}/answers`, docs/tdds/starting-point.md).
// `configureStartingPoints({...})` dials in a failure; `resetStartingPoints()`
// restores the defaults between tests and stories.

import { HttpResponse, http } from "msw";
import {
  API_V1_BASE,
  type StartingPoint,
  type StartingPointAnswer,
  type StartingPointResult,
} from "../lib/api";

export const EXAMPLE_CHECK: StartingPoint = {
  id: "00000000-0000-4000-8000-00000000c0de",
  questions: [
    {
      id: "q1",
      concept: "Stack and heap",
      stem: "A function returns a String it built. Where does the text itself live?",
      options: ["On the heap", "On the stack", "In the binary's data section"],
    },
    {
      id: "q2",
      concept: "Moves",
      stem: "After `let b = a;` with `a: String`, what happens if you print `a`?",
      options: [
        "It prints the same text",
        "It won't compile: `a` was moved",
        "It prints an empty string",
      ],
    },
    {
      id: "q3",
      concept: "Borrowing",
      stem: "Why can you hold many `&T` at once but only one `&mut T`?",
      options: [
        "To stop data races and aliasing bugs",
        "Because `&mut T` is bigger in memory",
        "It's a style rule, not enforced",
      ],
    },
  ],
};

export const EXAMPLE_RESULT: StartingPointResult = {
  level: "new_to_it",
  level_changed: true,
  concepts: [
    {
      question_id: "q1",
      concept: "Stack and heap",
      tier: "prerequisite",
      standing: "new",
      chosen_index: null,
      correct_index: 0,
      correct_option: "On the heap",
      explanation: "A String owns a heap buffer; the stack holds its pointer, length and capacity.",
      why: null,
      why_checked: false,
      feedback: null,
    },
    {
      question_id: "q2",
      concept: "Moves",
      tier: "core",
      standing: "known",
      chosen_index: 1,
      correct_index: 1,
      correct_option: "It won't compile: `a` was moved",
      explanation: "Assigning a String moves ownership; the old binding is unusable.",
      why: "Because ownership moved to b, a no longer owns anything.",
      why_checked: true,
      feedback: "You say ownership moved and apply it to printing a.",
    },
    {
      question_id: "q3",
      concept: "Borrowing",
      tier: "core",
      standing: "shaky",
      chosen_index: 0,
      correct_index: 0,
      correct_option: "To stop data races and aliasing bugs",
      explanation: "One writer or many readers rules out data races at compile time.",
      why: null,
      why_checked: false,
      feedback: null,
    },
  ],
  guidance_lines: [
    "I already understand Moves: review briefly, don't re-teach.",
    "I'm shaky on Borrowing: go slowly there.",
    "Start with short prep lessons on Stack and heap.",
  ],
};

interface Config {
  /** How many of the next `POST /starting-points` calls answer `502`. */
  startFailures: number;
}

let config: Config = { startFailures: 0 };
let answerBodies: StartingPointAnswer[][] = [];

export function resetStartingPoints(): void {
  config = { startFailures: 0 };
  answerBodies = [];
}

export function configureStartingPoints(overrides: Partial<Config>): void {
  config = { ...config, ...overrides };
}

/** Every answers body received, oldest first. */
export function startingPointAnswerBodies(): StartingPointAnswer[][] {
  return answerBodies;
}

export const startingPointHandlers = [
  http.post(`${API_V1_BASE}/starting-points`, () => {
    if (config.startFailures > 0) {
      config.startFailures -= 1;
      return HttpResponse.json(
        {
          error: {
            code: "starting_point_failed",
            message: "Aleph couldn't write your questions just now. Try again.",
            request_id: "test-request-id",
          },
        },
        { status: 502 },
      );
    }
    return HttpResponse.json(EXAMPLE_CHECK, { status: 201 });
  }),
  http.post(`${API_V1_BASE}/starting-points/:id/answers`, async ({ request }) => {
    const body = (await request.json()) as { answers: StartingPointAnswer[] };
    answerBodies.push(body.answers);
    return HttpResponse.json(EXAMPLE_RESULT);
  }),
];
