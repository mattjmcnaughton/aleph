import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { readFlow } from "../lib/flow";
import { seedLesson } from "../mocks/lessons";
import { COMPLETE_PATH_UNITS, FRESH_PATH_UNITS, MID_PATH_UNITS, seedPath } from "../mocks/paths";
import { App } from "./app";

// Home's "I'm feeling lucky" door — driven end to end through the real router,
// TanStack Query and the MSW paths/lessons fakes.

const FRESH_ID = "p-fresh0-0000-4000-8000-000000000001";
const MID_ID = "p-mid000-0000-4000-8000-000000000001";
const DONE_ID = "p-done00-0000-4000-8000-000000000001";
const GEN_ID = "p-gen000-0000-4000-8000-000000000001";

const FRESH_NEXT_LESSON_ID = "l1000000-0000-4000-8000-000000000001";
const MID_NEXT_LESSON_ID = "l2000000-0000-4000-8000-000000000003";

function seedTwoActiveAndNonActivePaths(): void {
  // Seeded with explicit timestamps so `GET /paths` order is deterministic:
  // `MID_ID` first (most recent activity), `FRESH_ID` second (no activity yet).
  seedPath({
    id: FRESH_ID,
    topic: "TypeScript",
    level: "new_to_it",
    units: FRESH_PATH_UNITS,
  });
  seedPath({
    id: MID_ID,
    topic: "SQL performance",
    level: "some_experience",
    units: MID_PATH_UNITS,
    lastActivityAt: "2026-08-12T09:00:00Z",
  });
  seedPath({
    id: DONE_ID,
    topic: "Git internals",
    level: "work_in_it",
    units: COMPLETE_PATH_UNITS,
  });
  seedPath({
    id: GEN_ID,
    topic: "Distributed consensus",
    level: "some_experience",
    pollsRemaining: 100,
  });

  for (const [pathId, units] of [
    [FRESH_ID, FRESH_PATH_UNITS],
    [MID_ID, MID_PATH_UNITS],
  ] as const) {
    for (const unit of units) {
      for (const lesson of unit.lessons) {
        seedLesson({
          id: lesson.id,
          path_id: pathId,
          position_in_path: lesson.position_in_path,
          correctIndex: 0,
        });
      }
    }
  }
}

async function gotoHome(): Promise<void> {
  window.history.pushState({}, "", "/");
  render(<App />);
  await screen.findByTestId("paths-switcher");
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Home — I'm feeling lucky", () => {
  it("renders under Flow when at least two active paths exist and opens the drawn lesson", async () => {
    seedTwoActiveAndNonActivePaths();
    vi.spyOn(Math, "random").mockReturnValue(0.99);
    await gotoHome();

    const lucky = await screen.findByTestId("lucky-door");
    const flow = screen.getByTestId("flow-door");
    expect(flow.compareDocumentPosition(lucky) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    fireEvent.click(lucky);

    await screen.findByTestId("lesson-view");
    // 0.99 draws the second eligible path (`FRESH_ID`), ignoring finished and
    // generating paths.
    expect(window.location.pathname).toBe(`/lessons/${FRESH_NEXT_LESSON_ID}`);
    // Opens as an ordinary lesson, not a Flow session.
    expect(readFlow()).toBeNull();
    expect(screen.queryByTestId("flow-bar")).toBeNull();
  });

  it("can also draw the Continue card's path uniformly", async () => {
    seedTwoActiveAndNonActivePaths();
    vi.spyOn(Math, "random").mockReturnValue(0);
    await gotoHome();

    const lucky = await screen.findByTestId("lucky-door");
    fireEvent.click(lucky);

    await screen.findByTestId("lesson-view");
    expect(window.location.pathname).toBe(`/lessons/${MID_NEXT_LESSON_ID}`);
    expect(readFlow()).toBeNull();
  });

  it("is absent when there are no paths at all", async () => {
    await gotoHome();

    await screen.findByTestId("paths-empty");
    expect(screen.queryByTestId("lucky-door")).toBeNull();
  });

  it("is absent when every path is finished or not ready", async () => {
    seedPath({
      id: DONE_ID,
      topic: "Git internals",
      level: "work_in_it",
      units: COMPLETE_PATH_UNITS,
    });
    seedPath({
      id: GEN_ID,
      topic: "Distributed consensus",
      level: "some_experience",
      pollsRemaining: 100,
    });
    seedPath({
      id: "p-fail00-0000-4000-8000-000000000001",
      topic: "Failed topic",
      level: "new_to_it",
      resolution: "failed",
    });
    await gotoHome();

    await screen.findByTestId("paths-list");
    expect(screen.queryByTestId("lucky-door")).toBeNull();
  });

  it("is absent when only one active path has an available lesson", async () => {
    seedPath({
      id: MID_ID,
      topic: "SQL performance",
      level: "some_experience",
      units: MID_PATH_UNITS,
    });
    seedPath({
      id: DONE_ID,
      topic: "Git internals",
      level: "work_in_it",
      units: COMPLETE_PATH_UNITS,
    });
    await gotoHome();

    await screen.findByTestId("continue-card");
    expect(screen.queryByTestId("lucky-door")).toBeNull();
  });
});
