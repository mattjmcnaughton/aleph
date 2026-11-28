import { useState } from "react";
import {
  type Level,
  type Standing,
  type StartingPoint,
  type StartingPointResult,
  answerStartingPoint,
  createStartingPoint,
  isModelKeyRequired,
  isRateLimited,
} from "../lib/api";
import { levelLabel } from "../lib/onboarding";
import { ModelKeyPrompt } from "./model-key-prompt";

// "Check what you know" on New path (docs/prds/starting-point.md). A few
// questions on the Topic, each with an optional Why, then a result that
// proposes a Level and Guidance lines. Nothing is applied until the learner
// presses "Use these", which only fills the form (Constitution §2); "Build my
// path" stays the page's one primary action.

const CARD = "mt-6 rounded-lg border border-iris/50 bg-iris/5 px-4 py-4";
const IRIS_BUTTON =
  "inline-flex min-h-12 w-full items-center justify-center rounded-md border border-iris-500 px-5 py-3 text-[15px] font-semibold text-iris-300 transition-colors hover:bg-iris-700/40 disabled:cursor-not-allowed disabled:opacity-50";
const QUIET_BUTTON =
  "inline-flex min-h-11 w-full items-center justify-center rounded-md px-4 py-2 text-sm font-medium text-mist transition-colors hover:text-porcelain";
/** Mirrors `REASONING_MAX_CHARS` in `domains/grading.py`. */
const WHY_MAX_LENGTH = 1000;

const STANDING: Record<Standing, { label: string; tone: string }> = {
  known: { label: "Know it", tone: "text-teal" },
  shaky: { label: "Shaky", tone: "text-porcelain" },
  new: { label: "New to you", tone: "text-iris-300" },
};

type Step =
  | { kind: "idle"; error?: "failed" | "limited" | "key" }
  | { kind: "asking" }
  | {
      kind: "answering";
      check: StartingPoint;
      index: number;
      picks: (number | null)[];
      whys: string[];
      /** `"key"`: refused for want of an OpenRouter key. */
      error?: boolean | "key";
    }
  | { kind: "grading"; check: StartingPoint; picks: (number | null)[]; whys: string[] }
  | {
      kind: "result";
      result: StartingPointResult;
      useLevel: boolean;
      useLines: boolean[];
      applied: boolean;
    };

/** "I don't know yet" is stored as -1 while answering, `null` on the wire. */
const DONT_KNOW = -1;

export function StartingPointCard({
  topic,
  level,
  guidance,
  onUse,
}: {
  topic: string;
  level: Level;
  guidance: string;
  onUse: (change: { level: Level | null; lines: string[] }) => void;
}) {
  const [step, setStep] = useState<Step>({ kind: "idle" });

  async function start() {
    setStep({ kind: "asking" });
    try {
      const check = await createStartingPoint({
        topic: topic.trim(),
        level,
        guidance: guidance.trim() || undefined,
      });
      setStep({
        kind: "answering",
        check,
        index: 0,
        picks: check.questions.map(() => null),
        whys: check.questions.map(() => ""),
      });
    } catch (error) {
      setStep({
        kind: "idle",
        error: isModelKeyRequired(error) ? "key" : isRateLimited(error) ? "limited" : "failed",
      });
    }
  }

  async function submit(check: StartingPoint, picks: (number | null)[], whys: string[]) {
    setStep({ kind: "grading", check, picks, whys });
    try {
      const result = await answerStartingPoint(
        check.id,
        check.questions.map((question, i) => {
          const pick = picks[i];
          const why = whys[i].trim();
          return {
            question_id: question.id,
            option_index: pick === null || pick === DONT_KNOW ? null : pick,
            ...(why && pick !== null && pick !== DONT_KNOW ? { why } : {}),
          };
        }),
      );
      setStep({
        kind: "result",
        result,
        useLevel: result.level_changed,
        useLines: result.guidance_lines.map(() => true),
        applied: false,
      });
    } catch (error) {
      setStep({
        kind: "answering",
        check,
        index: check.questions.length - 1,
        picks,
        whys,
        error: isModelKeyRequired(error) ? "key" : true,
      });
    }
  }

  if (step.kind === "idle") {
    return (
      <div className="mt-6" data-testid="starting-point">
        {step.error === "key" ? <ModelKeyPrompt spacing="mb-3" /> : null}
        {step.error && step.error !== "key" ? (
          <p role="alert" className="mb-2 text-sm leading-6 text-danger">
            {step.error === "limited"
              ? "You've checked what you know enough for today. Try again tomorrow."
              : "Aleph couldn't write your questions just now. Try again."}
          </p>
        ) : null}
        <button
          type="button"
          className="text-sm font-medium text-iris-300 hover:text-iris-400 disabled:opacity-50"
          disabled={!topic.trim()}
          onClick={start}
        >
          Not sure of your level? Check what you know
        </button>
        <p className="mt-1 text-sm leading-6 text-mist">About 5 questions, 3 minutes. Optional.</p>
      </div>
    );
  }

  if (step.kind === "asking" || step.kind === "grading") {
    return (
      <div className={CARD} data-testid="starting-point" aria-live="polite">
        <p className="text-sm font-medium text-iris-300">
          {step.kind === "asking" ? "Writing a few questions…" : "Checking your answers…"}
        </p>
        <p className="mt-1 text-sm leading-6 text-mist">
          {step.kind === "asking"
            ? `Aleph is picking what ${topic.trim()} builds on and what it teaches first.`
            : "Aleph is reading each of your explanations."}
        </p>
      </div>
    );
  }

  if (step.kind === "answering") {
    const { check, index, picks, whys } = step;
    const question = check.questions[index];
    const last = index === check.questions.length - 1;
    const pick = picks[index];
    const setPick = (value: number) =>
      setStep({ ...step, picks: picks.map((p, i) => (i === index ? value : p)) });
    const options = [
      ...question.options.map((text, i) => ({ text, value: i })),
      { text: "I don't know yet", value: DONT_KNOW },
    ];
    return (
      <div className={CARD} data-testid="starting-point">
        <div className="flex items-center justify-between">
          <p className="text-xs font-medium text-iris-300">
            Question {index + 1} of {check.questions.length}
          </p>
          <div className="flex gap-1" aria-hidden="true">
            {check.questions.map((q, i) => (
              <span
                key={q.id}
                className={`h-1.5 w-6 rounded-full ${i <= index ? "bg-iris" : "bg-faint"}`}
              />
            ))}
          </div>
        </div>
        <p className="mt-3 text-xs font-medium uppercase tracking-wide text-mist">
          {question.concept}
        </p>
        <h2 className="mt-1 font-serif text-xl font-medium leading-7">{question.stem}</h2>
        <fieldset className="mt-4 grid gap-2">
          <legend className="sr-only">{question.stem}</legend>
          {options.map((option) => {
            const selected = pick === option.value;
            return (
              <label
                key={option.value}
                className={`flex min-h-12 cursor-pointer items-center gap-3 rounded-md border px-4 py-3 text-sm font-medium transition-colors has-[:focus-visible]:border-iris ${
                  selected
                    ? "border-iris bg-iris/10 text-porcelain"
                    : "border-divider bg-surface text-mist hover:text-porcelain"
                }`}
              >
                <input
                  type="radio"
                  name={`starting-point-${question.id}`}
                  checked={selected}
                  onChange={() => setPick(option.value)}
                  className="sr-only"
                />
                {option.text}
              </label>
            );
          })}
        </fieldset>
        {pick !== null && pick !== DONT_KNOW ? (
          <div className="mt-4">
            <label
              htmlFor={`starting-point-why-${question.id}`}
              className="text-sm font-medium text-porcelain"
            >
              Why? One sentence makes it count.
            </label>
            <textarea
              id={`starting-point-why-${question.id}`}
              rows={2}
              maxLength={WHY_MAX_LENGTH}
              value={whys[index]}
              onChange={(event) =>
                setStep({
                  ...step,
                  whys: whys.map((w, i) => (i === index ? event.target.value : w)),
                })
              }
              placeholder="Because…"
              className="mt-2 w-full resize-y rounded-md border border-divider bg-surface px-4 py-3 text-base text-porcelain placeholder:text-slate focus:border-iris focus:outline-none"
            />
          </div>
        ) : null}
        {step.error === "key" ? <ModelKeyPrompt spacing="mt-3" /> : null}
        {step.error === true ? (
          <p role="alert" className="mt-3 text-sm leading-6 text-danger">
            Aleph couldn't check your answers just now. They're kept; try again.
          </p>
        ) : null}
        <div className="mt-4 flex gap-3">
          <button
            type="button"
            className={`${QUIET_BUTTON} w-auto flex-1`}
            onClick={() =>
              index === 0
                ? setStep({ kind: "idle" })
                : setStep({ ...step, index: index - 1, error: false })
            }
          >
            {index === 0 ? "Cancel" : "Back"}
          </button>
          <button
            type="button"
            className={`${IRIS_BUTTON} flex-[2]`}
            disabled={pick === null}
            onClick={() =>
              last ? submit(check, picks, whys) : setStep({ ...step, index: index + 1 })
            }
          >
            {last ? "See where I'm starting" : "Next"}
          </button>
        </div>
      </div>
    );
  }

  const { result, useLevel, useLines, applied } = step;
  const anyChange = (result.level_changed && useLevel) || useLines.some(Boolean);
  return (
    <div className={CARD} data-testid="starting-point-result">
      <p className="text-xs font-medium text-iris-300">Where you're starting</p>
      <ul className="mt-3 space-y-3">
        {result.concepts.map((concept) => (
          <li
            key={concept.question_id}
            data-testid="starting-point-concept"
            className="border-t border-divider pt-3 first:border-t-0 first:pt-0"
          >
            <div className="flex items-baseline justify-between gap-3">
              <span className="text-sm font-medium text-porcelain">{concept.concept}</span>
              <span className={`shrink-0 text-xs font-semibold ${STANDING[concept.standing].tone}`}>
                {STANDING[concept.standing].label}
              </span>
            </div>
            <p className="mt-1 text-sm leading-6 text-mist">
              {concept.chosen_index === concept.correct_index ? "You chose: " : "Answer: "}
              {concept.correct_option}
            </p>
            {concept.feedback ? (
              <p className="mt-1 text-sm leading-6 text-porcelain">{concept.feedback}</p>
            ) : concept.why && !concept.why_checked ? (
              <p className="mt-1 text-sm leading-6 text-mist">Couldn't check your explanation.</p>
            ) : null}
          </li>
        ))}
      </ul>

      {result.level_changed || result.guidance_lines.length > 0 ? (
        <fieldset className="mt-5 border-t border-divider pt-4">
          <legend className="text-sm font-medium text-porcelain">Suggested changes</legend>
          {result.level_changed ? (
            <label className="mt-2 flex cursor-pointer items-start gap-3 text-sm leading-6 text-porcelain">
              <input
                type="checkbox"
                className="mt-1 h-4 w-4 accent-iris"
                checked={useLevel}
                disabled={applied}
                onChange={(event) => setStep({ ...step, useLevel: event.target.checked })}
              />
              <span>
                Level: <strong>{levelLabel(result.level)}</strong> instead of {levelLabel(level)}
              </span>
            </label>
          ) : null}
          {result.guidance_lines.map((line, i) => (
            <label
              key={line}
              className="mt-2 flex cursor-pointer items-start gap-3 text-sm leading-6 text-porcelain"
            >
              <input
                type="checkbox"
                className="mt-1 h-4 w-4 accent-iris"
                checked={useLines[i]}
                disabled={applied}
                onChange={(event) =>
                  setStep({
                    ...step,
                    useLines: useLines.map((u, j) => (j === i ? event.target.checked : u)),
                  })
                }
              />
              <span>Guidance: {line}</span>
            </label>
          ))}
          <button
            type="button"
            className={`mt-4 ${IRIS_BUTTON}`}
            disabled={!anyChange || applied}
            onClick={() => {
              onUse({
                level: result.level_changed && useLevel ? result.level : null,
                lines: result.guidance_lines.filter((_, i) => useLines[i]),
              });
              setStep({ ...step, applied: true });
            }}
          >
            {applied ? "Added to the form" : "Use these"}
          </button>
        </fieldset>
      ) : (
        <p className="mt-4 text-sm leading-6 text-mist">
          Your level and guidance already fit. Build when ready.
        </p>
      )}
      <button
        type="button"
        className={`mt-2 ${QUIET_BUTTON}`}
        onClick={() => setStep({ kind: "idle" })}
      >
        Close
      </button>
    </div>
  );
}
