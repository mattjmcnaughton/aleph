import { describe, expect, it } from "vitest";
import { appendGuidance } from "./starting-point";

describe("appendGuidance", () => {
  it("adds lines below the learner's text, skipping ones already there", () => {
    expect(appendGuidance("Mine.\nL1", ["L1", "L2"], 100)).toBe("Mine.\nL1\nL2");
    expect(appendGuidance("", ["L1"], 100)).toBe("L1");
  });

  it("drops a line that would overflow rather than cut the learner's text", () => {
    // "Mine.\nL1" is 8 characters; "\nL2" would make 11.
    expect(appendGuidance("Mine.", ["L1", "L2"], 10)).toBe("Mine.\nL1");
  });
});
