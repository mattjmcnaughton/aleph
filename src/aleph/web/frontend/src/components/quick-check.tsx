// The Quick check at the end of a lesson: the stem, the options as a radio
// group, the reveal and, when the check asks for one, the Reasoning. Shared by
// the lesson view and the landing page's example lesson, which drives it with
// a local Attempt instead of the API.

import { useState } from "react";
import type { LessonAttempt, QuickCheck } from "../lib/api";
import { Markdown } from "./markdown";
import { ModelKeyPrompt } from "./model-key-prompt";
import { ReasoningField, ReasoningReveal } from "./quick-check-reasoning";
import { CheckIcon, PRIMARY_CTA } from "./state-card";

export function QuickCheckBlock({
  quickCheck,
  reveal,
  onAttempt,
  attempting,
  attemptErrored,
  onFollowUp,
  answeringFollowUp,
  followUpErrored,
  keyRequired = false,
}: {
  quickCheck: QuickCheck;
  reveal: LessonAttempt | null;
  onAttempt: (index: number, reasoning?: string) => void;
  attempting: boolean;
  attemptErrored: boolean;
  onFollowUp: (answer: string) => void;
  answeringFollowUp: boolean;
  followUpErrored: boolean;
  /** The attempt or follow-up was refused for want of an OpenRouter key. */
  keyRequired?: boolean;
}) {
  const [selected, setSelected] = useState<number | null>(null);
  const [reasoning, setReasoning] = useState("");
  const revealed = reveal !== null;
  // A check that asks for a Reasoning needs one before it can be checked: the
  // point is to say why before seeing whether.
  const asksReasoning = quickCheck.asks_reasoning === true;
  const ready = selected !== null && (!asksReasoning || reasoning.trim() !== "");

  return (
    <section data-testid="quick-check" className="mt-12 border-t border-divider pt-8">
      <p className="kicker">Quick check</p>
      <p
        data-testid="quick-check-stem"
        className="mt-2 font-serif text-xl font-medium leading-snug tracking-[-0.01em]"
      >
        {quickCheck.stem}
      </p>

      {/* Single-select MCQ as a native radio group (styled like the onboarding
          level picker): exactly one option is checked, giving real radiogroup
          semantics for free (the sr-only legend conveys single-select). After
          the Attempt, options carry `aria-disabled` — NOT native `disabled`, so
          a screen-reader user can still tab through and inspect which was
          correct. The reveal locks the answer (first-wins); the `revealed` guard
          in onChange enforces it while keeping the inputs focusable. */}
      <fieldset className="mt-5">
        <legend className="sr-only">Choose one answer</legend>
        <div className="space-y-2">
          {quickCheck.options.map((option, index) => {
            const id = `quick-check-option-${index}`;
            const isSelected = revealed ? reveal.selected_index === index : selected === index;
            const isCorrect = revealed && reveal.correct_index === index;
            return (
              <label
                key={`${index}-${option}`}
                htmlFor={id}
                className={optionClass(isSelected, revealed, isCorrect)}
              >
                <input
                  id={id}
                  type="radio"
                  name="quick-check"
                  data-testid="quick-check-option"
                  data-correct={revealed ? isCorrect : undefined}
                  checked={isSelected}
                  aria-disabled={revealed || undefined}
                  onChange={() => {
                    if (revealed) return;
                    setSelected(index);
                  }}
                  className="sr-only"
                />
                {/* Reveal is conveyed by colour; these sr-only prefixes carry the
                    same meaning to assistive tech (C3). */}
                {revealed && isCorrect ? <span className="sr-only">Correct answer: </span> : null}
                {revealed && isSelected && !isCorrect ? (
                  <span className="sr-only">Your answer: </span>
                ) : null}
                <span
                  aria-hidden="true"
                  className={`grid h-5 w-5 shrink-0 place-items-center rounded-full border ${
                    isCorrect
                      ? "border-teal bg-teal text-night"
                      : isSelected && !revealed
                        ? "border-teal"
                        : isSelected
                          ? "border-danger"
                          : "border-faint"
                  }`}
                >
                  {isCorrect ? (
                    <CheckIcon />
                  ) : isSelected ? (
                    <span
                      className={`h-2.5 w-2.5 rounded-full ${revealed ? "bg-danger" : "bg-teal"}`}
                    />
                  ) : null}
                </span>
                <span className="min-w-0 flex-1">{option}</span>
              </label>
            );
          })}
        </div>
      </fieldset>

      {keyRequired ? <ModelKeyPrompt /> : null}
      {revealed ? (
        <>
          <OutcomeReveal reveal={reveal} />
          {reveal.reasoning ? (
            <ReasoningReveal
              reasoning={reveal.reasoning}
              onFollowUp={onFollowUp}
              answering={answeringFollowUp}
              answerErrored={followUpErrored}
            />
          ) : null}
        </>
      ) : (
        <>
          {asksReasoning ? (
            <ReasoningField value={reasoning} onChange={setReasoning} disabled={attempting} />
          ) : null}
          {attemptErrored ? (
            <p
              data-testid="quick-check-error"
              aria-live="assertive"
              className="mt-4 rounded-md border border-danger-border/60 bg-danger-bg px-4 py-3 text-sm leading-6 text-danger"
            >
              That didn't go through. Check your connection and check your answer again.
            </p>
          ) : null}
          <button
            type="button"
            data-testid="quick-check-submit"
            onClick={() =>
              selected !== null && onAttempt(selected, asksReasoning ? reasoning.trim() : undefined)
            }
            disabled={!ready || attempting}
            className={`mt-4 ${PRIMARY_CTA}`}
          >
            {attempting ? "Checking…" : "Check answer"}
          </button>
        </>
      )}
    </section>
  );
}

const OPTION_BASE =
  "flex min-h-[52px] w-full cursor-pointer items-center gap-3 rounded-md border px-4 py-3 text-left text-[15px] leading-snug transition-colors has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-teal has-[:focus-visible]:ring-offset-2 has-[:focus-visible]:ring-offset-night";

function optionClass(selected: boolean, revealed: boolean, correct: boolean): string {
  // Teal highlight: the keyed-correct option after reveal, or the learner's live
  // pick before reveal (`correct` is only ever set once revealed, so the two
  // never collide). These two states share one treatment.
  if (correct || (selected && !revealed)) {
    return `${OPTION_BASE} border-teal bg-teal/[0.08] text-porcelain`;
  }
  if (revealed && selected) {
    // The learner's pick, now shown to be wrong (the correct one is highlighted).
    return `${OPTION_BASE} border-danger-border/60 bg-danger-bg text-porcelain`;
  }
  if (revealed) {
    return `${OPTION_BASE} border-divider text-slate`;
  }
  return `${OPTION_BASE} border-divider text-porcelain hover:border-faint hover:bg-surface`;
}

function OutcomeReveal({ reveal }: { reveal: LessonAttempt }) {
  const correct = reveal.outcome === "correct";
  return (
    <div
      data-testid="outcome-reveal"
      data-outcome={reveal.outcome}
      aria-live="polite"
      className={`mt-5 rounded-md bg-surface p-5 ${
        correct
          ? "shadow-[inset_2px_0_0_theme(colors.teal.DEFAULT)]"
          : "shadow-[inset_2px_0_0_theme(colors.mist)]"
      }`}
    >
      <p className={`text-[15px] font-semibold ${correct ? "text-teal" : "text-porcelain"}`}>
        {correct ? "Correct." : "Not quite."}
      </p>
      {/* Inline Markdown only here (the prompt asks for no block structure in an
          explanation), but it goes through the same renderer so an agent's
          `inline code` and emphasis read as such instead of as stray backticks. */}
      <Markdown testid="outcome-explanation" className="mt-2 text-[15px] [&_p]:leading-6">
        {reveal.explanation}
      </Markdown>
    </div>
  );
}
