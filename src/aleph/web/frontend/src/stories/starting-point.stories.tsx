import type { Meta, StoryObj } from "@storybook/react-vite";
import { useState } from "react";
import { StartingPointCard } from "../components/starting-point-card";
import type { Level } from "../lib/api";
import { levelLabel } from "../lib/onboarding";
import { appendGuidance } from "../lib/starting-point";

// Starting point (docs/tdds/starting-point.md): "Check what you know" under
// Level on New path. Interactive on the default fakes in `mocks/starting-points.ts`:
// tap the link, answer the three questions, and press Use these to see what
// it would put in the form. Check it at the iPhone and desktop viewports.

function Card({ topic }: { topic: string }) {
  const [level, setLevel] = useState<Level>("some_experience");
  const [guidance, setGuidance] = useState("Use CLI examples.");
  return (
    <main className="page">
      <StartingPointCard
        topic={topic}
        level={level}
        guidance={guidance}
        onUse={({ level: proposed, lines }) => {
          if (proposed) setLevel(proposed);
          setGuidance((g) => appendGuidance(g, lines, 4000));
        }}
      />
      <dl className="mt-8 text-sm text-mist">
        <dt className="font-medium text-porcelain">Form level</dt>
        <dd>{levelLabel(level)}</dd>
        <dt className="mt-2 font-medium text-porcelain">Form guidance</dt>
        <dd className="whitespace-pre-line">{guidance}</dd>
      </dl>
    </main>
  );
}

const meta = {
  title: "Screens/Starting point",
  component: Card,
  args: { topic: "Rust ownership" },
} satisfies Meta<typeof Card>;

export default meta;
type Story = StoryObj<typeof meta>;

export const Flow: Story = { name: "1. Check what you know (interactive)" };
export const NoTopic: Story = { name: "2. No topic yet (link disabled)", args: { topic: "" } };
