import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MID_PATH_UNITS, seedPath } from "../mocks/paths";
import { App } from "./app";

// Home's top-right "start something new" control (`components/new-menu.tsx`).
//
// There are two top-level things a learner can start — a Path and a Beat — so
// it is a menu.

async function gotoHome(): Promise<void> {
  window.history.pushState({}, "", "/");
  render(<App />);
  await screen.findByTestId("paths-switcher");
}

describe("Home — the New menu", () => {
  it("opens a menu offering a path and a Beat", async () => {
    await gotoHome();

    const trigger = await screen.findByTestId("new-menu-button");
    expect(trigger.getAttribute("aria-haspopup")).toBe("menu");
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
    // Closed is closed: nothing of the menu is in the DOM until it is opened.
    expect(screen.queryByRole("menu")).toBeNull();

    fireEvent.click(trigger);

    expect(trigger.getAttribute("aria-expanded")).toBe("true");
    const items = screen.getAllByRole("menuitem");
    expect(items.map((item) => item.getAttribute("href"))).toEqual(["/new", "/beats/new"]);
    // Opening moves focus into the menu (the menu-button convention), so a
    // keyboard user is never stranded on a trigger they cannot step off.
    expect(document.activeElement).toBe(items[0]);
  });

  it("the path item routes to onboarding and closes the menu", async () => {
    await gotoHome();

    fireEvent.click(await screen.findByTestId("new-menu-button"));
    fireEvent.click(screen.getByTestId("new-path-button"));

    expect(await screen.findByRole("heading", { name: /what do you want to learn/i })).toBeTruthy();
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("the Beat item routes to the deploy form", async () => {
    await gotoHome();

    fireEvent.click(await screen.findByTestId("new-menu-button"));
    fireEvent.click(screen.getByTestId("new-beat-menu-item"));

    expect(await screen.findByRole("heading", { name: /what should aleph keep watch on/i })).toBe(
      screen.getByRole("heading", { level: 1 }),
    );
  });

  it("Escape closes it and hands focus back to the trigger", async () => {
    await gotoHome();

    const trigger = await screen.findByTestId("new-menu-button");
    fireEvent.click(trigger);
    fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });

    expect(screen.queryByRole("menu")).toBeNull();
    expect(document.activeElement).toBe(trigger);
  });

  it("arrow keys walk the items, wrapping at the ends", async () => {
    await gotoHome();

    fireEvent.click(await screen.findByTestId("new-menu-button"));
    const menu = screen.getByRole("menu");
    const [first, second] = screen.getAllByRole("menuitem");

    fireEvent.keyDown(menu, { key: "ArrowDown" });
    expect(document.activeElement).toBe(second);
    fireEvent.keyDown(menu, { key: "ArrowDown" });
    expect(document.activeElement).toBe(first);
    fireEvent.keyDown(menu, { key: "ArrowUp" });
    expect(document.activeElement).toBe(second);
  });

  it("a click anywhere else dismisses it", async () => {
    seedPath({ id: "p-one", topic: "TypeScript", level: "some_experience", units: MID_PATH_UNITS });
    await gotoHome();

    fireEvent.click(await screen.findByTestId("new-menu-button"));
    expect(screen.getByRole("menu")).toBeTruthy();

    fireEvent.pointerDown(await screen.findByTestId("paths-list"));

    expect(screen.queryByRole("menu")).toBeNull();
  });
});
