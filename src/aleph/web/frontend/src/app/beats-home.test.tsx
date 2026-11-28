import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { beatsListRequestCount, seedBeat } from "../mocks/beats";
import { App } from "./app";

// The home Beats section (PRD §3/§4.10, TDD §8, AL-530): a section **beside**
// "Your paths", never merged — the same card grammar (title, a line of
// state) with a different verb. Driven end to end through the real router,
// TanStack Query, and MSW — the existing home-surface test pattern
// own seam for a home decoration behind a flag.

async function gotoHome(): Promise<void> {
  window.history.pushState({}, "", "/");
  render(<App />);
  await screen.findByTestId("paths-switcher");
}

describe("Home — the Beats section (PRD §3/§4.10, TDD §8)", () => {
  it("[PRD §3] a Beat card beside 'Your paths' reads 'N new briefs · weekly'", async () => {
    seedBeat({
      id: "beat-unread",
      topic: "EU AI regulation",
      level: "some_experience",
      entries: [
        {
          kind: "published",
          id: "brief-1",
          number: 1,
          publishedOn: "2026-08-03",
          title: "First Brief",
        },
      ],
    });

    await gotoHome();

    const card = await screen.findByTestId("beat-list-item");
    expect(card.getAttribute("data-beat-id")).toBe("beat-unread");
    const status = screen.getByTestId("beat-item-status");
    // Cadence moved out of the status sentence into the row's own meta cell —
    // the column where a path shows its progress, i.e. the same "how much of
    // this is there" question, answered in the same place.
    expect(status.textContent).toBe("1 new brief");
    expect(screen.getByTestId("beat-item-cadence").textContent).toBe("weekly");
    // "Your paths" is still its own, separate section — never merged.
    screen.getByTestId("paths-switcher");
  });

  it("[PRD §3] a researching Beat's card reads 'Researching… · started Xs ago'", async () => {
    seedBeat({
      id: "beat-researching",
      topic: "EU AI regulation",
      level: "some_experience",
      pollsRemaining: 5,
    });

    await gotoHome();

    const status = await screen.findByTestId("beat-item-status");
    expect(status.textContent).toMatch(/^Researching… · started \d+s ago$/);
  });

  it("[PRD §4.10] the Beats section never merges into the paths list", async () => {
    seedBeat({ id: "beat-one", topic: "EU AI regulation", level: "some_experience" });

    await gotoHome();

    await screen.findByTestId("beats-section");
    const pathsList = screen.queryByTestId("paths-list");
    // No Beat row ever lands inside the paths list, whichever state it's in.
    if (pathsList) {
      expect(pathsList.querySelector('[data-testid="beat-list-item"]')).toBeNull();
    }
    const beatsSection = screen.getByTestId("beats-section");
    expect(beatsSection.querySelector('[data-testid="beat-list-item"]')).not.toBeNull();
  });

  it("[TDD §7, FIX 7] nothing ever polls the list — the request count stays flat across time", async () => {
    // `mocks/beats.ts` has documented `beatsListRequestCount` as proving
    // this "when a test asserts this stays at 1 across fake time" since
    // AL-530 shipped, but nothing did — the code was already right (no
    // `refetchInterval` on `beatsListQueryOptions`), this is only the
    // missing regression test TDD §7 itself names as the risk: "adding one
    // would break nothing."
    vi.useFakeTimers();
    try {
      seedBeat({
        id: "beat-researching",
        topic: "EU AI regulation",
        level: "some_experience",
        pollsRemaining: 5,
      });

      window.history.pushState({}, "", "/");
      render(<App />);

      await vi.advanceTimersByTimeAsync(1000);
      const initialCount = beatsListRequestCount();
      expect(initialCount).toBeGreaterThan(0);

      // Advance well past several of the detail poll's own backoff cycles —
      // the list's own count must not move even though the Beat on it is
      // still researching.
      for (let i = 0; i < 10; i++) await vi.advanceTimersByTimeAsync(3000);

      expect(beatsListRequestCount()).toBe(initialCount);
    } finally {
      vi.useRealTimers();
    }
  });

  it("[AL-530] the empty state points at the one door there is, with no Beats yet", async () => {
    await gotoHome();

    // The section carries no CTA of its own any more: deploying an analyst
    // lives in home's New menu, and the empty line names it rather than
    // stranding a second copy of the link in the header.
    await screen.findByTestId("beats-empty");
    expect(screen.queryByTestId("deploy-analyst-button")).toBeNull();

    fireEvent.click(screen.getByTestId("new-menu-button"));
    expect(screen.getByTestId("new-beat-menu-item").getAttribute("href")).toBe("/beats/new");
  });
});
