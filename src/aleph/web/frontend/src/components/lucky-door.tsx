// Home's one-tap random draw ("I'm feeling lucky"): picks one active path's
// next available lesson at random via Flow's own picker (`lib/flow-order.ts`)
// and opens it directly as an ordinary lesson (no Flow session).

import { useNavigate } from "@tanstack/react-router";
import type { PathSummary } from "../lib/api";
import { eligiblePaths, pickRandomLesson } from "../lib/flow-order";

/**
 * Renders nothing unless at least two active paths have a next available
 * lesson: with zero there is nothing to open, and with one `ContinueCard`
 * already points at the only available lesson in the account.
 */
export function LuckyDoor({ paths }: { paths: PathSummary[] | undefined }) {
  const navigate = useNavigate();
  const eligible = paths ? eligiblePaths(paths) : [];
  if (eligible.length < 2) return null;

  function onPick() {
    const picked = pickRandomLesson(eligible, Math.random);
    if (picked === null) return;
    navigate({ to: "/lessons/$lessonId", params: { lessonId: picked.lessonId } });
  }

  return (
    <button
      type="button"
      data-testid="lucky-door"
      onClick={onPick}
      className="mt-1 flex min-h-14 w-full items-center gap-3 rounded-lg px-5 py-3 text-left text-porcelain transition-colors hover:bg-surface lg:px-6"
    >
      <div className="min-w-0 flex-1">
        <p className="text-[15px] font-semibold">I'm feeling lucky</p>
        <p className="mt-0.5 text-sm leading-5 text-mist">
          One random lesson from your active paths.
        </p>
      </div>
      <svg
        viewBox="0 0 16 16"
        width="14"
        height="14"
        fill="none"
        aria-hidden="true"
        className="shrink-0 text-slate"
      >
        <path
          d="M6 3.5L10.5 8 6 12.5"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    </button>
  );
}
