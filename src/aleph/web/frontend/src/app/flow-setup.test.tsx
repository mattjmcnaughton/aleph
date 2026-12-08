import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it } from "vitest";
import { API_V1_BASE, type PathList } from "../lib/api";
import { readFlow } from "../lib/flow";
import { seedLesson } from "../mocks/lessons";
import { COMPLETE_PATH_UNITS, FRESH_PATH_UNITS, MID_PATH_UNITS, seedPath } from "../mocks/paths";
import { server } from "../mocks/server";
import { App } from "./app";

// `/flow/new`, the setup sheet (flow TDD §5.6, mock screen 02) — driven end to
// end through the real router, TanStack Query and the paths fake.

const FRESH_ID = "p-fresh0-0000-4000-8000-000000000001";
const MID_ID = "p-mid000-0000-4000-8000-000000000001";
const DONE_ID = "p-done00-0000-4000-8000-000000000001";

/** Two live paths (3 and 2 lessons left) plus one finished (0 left). */
function seedThreePaths(): void {
  seedPath({ id: FRESH_ID, topic: "TypeScript", level: "new_to_it", units: FRESH_PATH_UNITS });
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
  // Every lesson these paths can open must exist in the lessons fake too, or
  // starting a flow would navigate onto a 404 lesson view.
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

async function gotoSetup(search = ""): Promise<void> {
  window.history.pushState({}, "", `/flow/new${search}`);
  render(<App />);
  await screen.findByTestId("flow-setup");
}

/**
 * Force one path's pick to a known pressed state. Tests that care about an
 * exact scope call this rather than depend on the default selection.
 */
function ensureSelected(pathId: string, want: boolean): void {
  const pick = screen.getByTestId(`flow-path-${pathId}`);
  if ((pick.getAttribute("aria-pressed") === "true") !== want) {
    fireEvent.click(pick);
  }
}

describe("Flow setup — /flow/new", () => {
  it.each([
    [FRESH_ID, "", [MID_ID, FRESH_ID]],
    [null, "", [MID_ID, FRESH_ID]],
    [undefined, "", [MID_ID, FRESH_ID]],
    ["missing-path", "", [MID_ID, FRESH_ID]],
    [DONE_ID, "", [MID_ID, FRESH_ID]],
    [FRESH_ID, `?path=${DONE_ID}`, [MID_ID, FRESH_ID]],
    [FRESH_ID, "?paths=missing-path", [MID_ID, FRESH_ID]],
    [FRESH_ID, `?path=${MID_ID}`, [MID_ID]],
    [FRESH_ID, `?paths=${MID_ID}&path=${FRESH_ID}`, [MID_ID]],
  ])("resolves server selection %s with scope %s", async (resumeId, search, expected) => {
    seedThreePaths();
    const listing = (await (await fetch(`${API_V1_BASE}/paths`)).json()) as PathList;
    expect(
      listing.paths.filter((path) => path.next_lesson !== null).map((path) => path.id),
    ).toEqual([MID_ID, FRESH_ID]);
    server.use(
      http.get(`${API_V1_BASE}/paths`, () =>
        HttpResponse.json({ ...listing, resume_path_id: resumeId }),
      ),
    );
    await gotoSetup(search);
    await waitFor(() => {
      for (const id of [MID_ID, FRESH_ID, DONE_ID]) {
        expect(screen.getByTestId(`flow-path-${id}`)).toHaveAttribute(
          "aria-pressed",
          String(expected.includes(id)),
        );
      }
    });
  });

  it.each([
    ["", "random"],
    ["?order=invalid", "random"],
    ["?order=interleave", "interleave"],
    ["?order=serial", "serial"],
    ["?order=random", "random"],
  ])("uses the requested order or Random by default: %s", async (search, expected) => {
    seedThreePaths();
    await gotoSetup(search);
    expect(await screen.findByTestId(`flow-order-${expected}`)).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("Start reads 'Pick a path to start' and disables with nothing selected", async () => {
    seedThreePaths();
    await gotoSetup();
    await screen.findByTestId(`flow-path-${FRESH_ID}`);

    fireEvent.click(screen.getByTestId("flow-select-all"));

    const start = screen.getByTestId("flow-start") as HTMLButtonElement;
    expect(start.textContent).toBe("Pick a path to start");
    expect(start.disabled).toBe(true);
  });

  it("names the exact lesson count, capped at what's left, with the cap suffix", async () => {
    seedThreePaths();
    await gotoSetup();
    await screen.findByTestId(`flow-path-${FRESH_ID}`);
    // Pin the scope to FRESH alone (3 left) regardless of the default pick.
    ensureSelected(MID_ID, false);
    ensureSelected(FRESH_ID, true);

    // FRESH has 3 left; 3 is under the 5-lesson default -> no cap.
    fireEvent.click(screen.getByTestId("flow-length-3"));
    await waitFor(() =>
      expect(screen.getByTestId("flow-start").textContent).toBe("Start flow · 3 lessons"),
    );

    // 8 requested against 3 available -> capped, with the suffix.
    fireEvent.click(screen.getByTestId("flow-length-8"));
    await waitFor(() =>
      expect(screen.getByTestId("flow-start").textContent).toBe(
        "Start flow · 3 lessons (all that's left)",
      ),
    );
  });

  it("'Until I stop' reads with no number at all", async () => {
    seedThreePaths();
    await gotoSetup();
    await screen.findByTestId(`flow-path-${FRESH_ID}`);

    fireEvent.click(screen.getByTestId("flow-length-open"));
    expect(screen.getByTestId("flow-start").textContent).toBe("Start flow · until I stop");
  });

  it("sums 'N left' across the selected paths only, not every path", async () => {
    seedThreePaths();
    await gotoSetup();
    await screen.findByTestId(`flow-path-${FRESH_ID}`);
    // FRESH (3 left) + MID (2 left) selected together -> 5, capped at 5.
    ensureSelected(MID_ID, true);
    ensureSelected(FRESH_ID, true);

    fireEvent.click(screen.getByTestId("flow-length-8"));
    await waitFor(() =>
      expect(screen.getByTestId("flow-start").textContent).toBe(
        "Start flow · 5 lessons (all that's left)",
      ),
    );
  });

  it("the finished path is listed, disabled, and excluded from Select all", async () => {
    seedThreePaths();
    await gotoSetup();
    const donePick = (await screen.findByTestId(`flow-path-${DONE_ID}`)) as HTMLButtonElement;

    expect(donePick.disabled).toBe(true);
    expect(donePick.textContent).toMatch(/finished/i);

    // Clear the default selection, then select all again.
    fireEvent.click(screen.getByTestId("flow-select-all"));
    fireEvent.click(screen.getByTestId("flow-select-all"));
    await waitFor(() => {
      expect(screen.getByTestId(`flow-path-${FRESH_ID}`).getAttribute("aria-pressed")).toBe("true");
      expect(screen.getByTestId(`flow-path-${MID_ID}`).getAttribute("aria-pressed")).toBe("true");
    });
    // Never selected — a disabled control has no aria-pressed toggle at all.
    expect(donePick.getAttribute("aria-pressed")).toBe("false");
  });

  it("Clear deselects both live paths, and Select all restores them", async () => {
    seedThreePaths();
    await gotoSetup();
    await screen.findByTestId(`flow-path-${FRESH_ID}`);

    const selectAll = screen.getByTestId("flow-select-all");
    expect(selectAll.textContent).toBe("Clear");

    fireEvent.click(selectAll);
    await waitFor(() =>
      expect(screen.getByTestId("flow-select-all").textContent).toBe("Select all"),
    );

    fireEvent.click(screen.getByTestId("flow-select-all"));
    await waitFor(() => expect(screen.getByTestId("flow-select-all").textContent).toBe("Clear"));
  });

  it("the order control appears only once two paths are selected", async () => {
    seedThreePaths();
    await gotoSetup();
    await screen.findByTestId(`flow-path-${FRESH_ID}`);

    expect(screen.getByTestId("flow-order-random")).toHaveAttribute("aria-pressed", "true");
    ensureSelected(FRESH_ID, false);
    expect(screen.queryByTestId("flow-order-interleave")).toBeNull();

    ensureSelected(FRESH_ID, true);
    await waitFor(() => expect(screen.getByTestId("flow-order-interleave")).toBeTruthy());
    expect(screen.getByTestId("flow-order-random")).toHaveAttribute("aria-pressed", "true");
  });

  it("Start writes the record and lands on the first lesson's route", async () => {
    seedThreePaths();
    await gotoSetup();
    await screen.findByTestId(`flow-path-${FRESH_ID}`);
    ensureSelected(MID_ID, false);
    ensureSelected(FRESH_ID, true);

    fireEvent.click(screen.getByTestId("flow-start"));

    const idEl = await screen.findByTestId("lesson-view-id");
    // FRESH is the only scoped path, so its available lesson opens.
    expect(idEl.textContent).toBe(FRESH_PATH_UNITS[0].lessons[0].id);
  });

  describe("Must include", () => {
    it("starts unpinned, offers a pin only on selected paths, and names pins on Start", async () => {
      seedThreePaths();
      await gotoSetup();
      await screen.findByTestId(`flow-path-${FRESH_ID}`);

      expect(screen.getByTestId(`flow-pin-${FRESH_ID}`)).toHaveAttribute("aria-pressed", "false");
      expect(screen.getByTestId(`flow-pin-${MID_ID}`)).toHaveAttribute("aria-pressed", "false");
      expect(screen.queryByTestId(`flow-pin-${DONE_ID}`)).toBeNull();

      fireEvent.click(screen.getByTestId(`flow-pin-${FRESH_ID}`));
      expect(screen.getByTestId("flow-start").textContent).toBe(
        "Start flow · 5 lessons · includes TypeScript",
      );
      fireEvent.click(screen.getByTestId(`flow-pin-${MID_ID}`));
      expect(screen.getByTestId("flow-start").textContent).toBe(
        "Start flow · 5 lessons · includes SQL performance and TypeScript",
      );

      // Deselecting a path drops its pin with it.
      ensureSelected(MID_ID, false);
      expect(screen.queryByTestId(`flow-pin-${MID_ID}`)).toBeNull();
      expect(screen.getByTestId("flow-start").textContent).toBe(
        "Start flow · 3 lessons (all that's left) · includes TypeScript",
      );
    });

    it("allows no more pins than the flow has lessons", async () => {
      // Five live paths so three pins can fill a 3-lesson flow.
      seedThreePaths();
      const extra = [
        "p-extra0-0000-4000-8000-000000000001",
        "p-extra0-0000-4000-8000-000000000002",
      ];
      extra.forEach((id, i) => {
        seedPath({ id, topic: `Extra ${i}`, level: "new_to_it", units: FRESH_PATH_UNITS });
      });
      await gotoSetup();
      await screen.findByTestId(`flow-path-${FRESH_ID}`);
      fireEvent.click(screen.getByTestId("flow-length-3"));

      for (const id of [FRESH_ID, MID_ID, extra[0]]) {
        fireEvent.click(screen.getByTestId(`flow-pin-${id}`));
      }
      expect(screen.getByTestId(`flow-pin-${extra[1]}`)).toBeDisabled();
      // Longer flows stay open; a length below the pin count does not.
      expect(screen.getByTestId("flow-length-5")).not.toBeDisabled();

      fireEvent.click(screen.getByTestId("flow-length-open"));
      fireEvent.click(screen.getByTestId(`flow-pin-${extra[1]}`));
      expect(screen.getByTestId("flow-length-3")).toBeDisabled();
      expect(screen.getByTestId("flow-length-5")).not.toBeDisabled();
    });

    it("writes the pins to the flow record on Start, not to the path", async () => {
      seedThreePaths();
      await gotoSetup();
      await screen.findByTestId(`flow-path-${FRESH_ID}`);
      fireEvent.click(screen.getByTestId(`flow-pin-${FRESH_ID}`));

      fireEvent.click(screen.getByTestId("flow-start"));
      await screen.findByTestId("lesson-view-id");
      expect(readFlow()?.required).toEqual([FRESH_ID]);
    });

    it("prefills pins from Go again's ?required=, kept to the scope", async () => {
      seedThreePaths();
      await gotoSetup(`?paths=${FRESH_ID}&required=${FRESH_ID},${MID_ID}`);
      await waitFor(() =>
        expect(screen.getByTestId(`flow-pin-${FRESH_ID}`)).toHaveAttribute("aria-pressed", "true"),
      );
      expect(screen.queryByTestId(`flow-pin-${MID_ID}`)).toBeNull();
    });
  });

  it("preselects the path named by ?path= when it is eligible", async () => {
    seedThreePaths();
    await gotoSetup(`?path=${MID_ID}`);

    const midPick = await screen.findByTestId(`flow-path-${MID_ID}`);
    await waitFor(() => expect(midPick.getAttribute("aria-pressed")).toBe("true"));
    expect(screen.getByTestId(`flow-path-${FRESH_ID}`).getAttribute("aria-pressed")).toBe("false");
  });

  it("Not now links back home", async () => {
    seedThreePaths();
    await gotoSetup();
    await screen.findByTestId(`flow-path-${FRESH_ID}`);

    expect(screen.getByTestId("flow-not-now").getAttribute("href")).toBe("/");
  });

  it("shows the empty state, no picks, when no path is flowable", async () => {
    seedPath({
      id: DONE_ID,
      topic: "Git internals",
      level: "work_in_it",
      units: COMPLETE_PATH_UNITS,
    });
    await gotoSetup();

    await screen.findByTestId("flow-new-empty");
    expect(screen.queryByTestId(`flow-path-${DONE_ID}`)).toBeNull();
  });
});
