// The landing page: what a visitor without an account sees at `/`. It says what
// Aleph does and offers one way in: Request access, an email form
// (docs/access-requests.md). Sign-up is closed; an existing account signs in.
//
// Every product preview is drawn by the component the app itself uses (the
// lesson's Markdown renderer with its typeset math, the Quick check, the path
// rail's lesson marker, the tutor's learner bubble, the public profile's
// avatar and rows), so a change to those surfaces shows up here as well. The
// content is example data, labelled as such on the page, from the same Bayes
// and Rust paths the Storybook world seeds. Only the Request access form calls
// the API.

import { Link, useRouterState } from "@tanstack/react-router";
import { type FormEvent, type ReactNode, useId, useState } from "react";
import {
  ApiError,
  type LessonAttempt,
  type PathLesson,
  type QuickCheck,
  requestAccess,
} from "../lib/api";
import { levelLabel } from "../lib/onboarding";
import { AlephGlyph } from "./aleph-logo";
import { LessonMarker } from "./lesson-marker";
import { RowChevron, RowTitle } from "./list-row";
import { Markdown } from "./markdown";
import { OwnerAvatar } from "./public-profile";
import { QuickCheckBlock } from "./quick-check";
import { PRIMARY_CTA } from "./state-card";
import { StreakChip } from "./streak-chip";
import { LearnerBubble } from "./tutor/tutor-rail";
import { TUTOR_SUGGESTIONS } from "./tutor/use-tutor-rail";

const WRAP = "mx-auto w-full max-w-[560px] px-5 lg:max-w-[1120px] lg:px-10";
const SECTION = "border-t border-divider py-10 lg:py-16";
const SECTION_GRID = "grid gap-6 lg:grid-cols-2 lg:items-start lg:gap-14";
const H2 =
  "font-serif text-[1.625rem] font-medium leading-[1.2] tracking-[-0.015em] lg:text-[2rem]";
const LEDE = "mt-3 text-[15px] leading-7 text-mist [text-wrap:pretty]";
const CARD = "rounded-lg border border-divider bg-surface";
const EXAMPLE = "mt-2 text-xs text-slate";

// The sign-in callback sends a first sign-in that may not create an account to
// `/?access=not_approved` (routers/auth.py).
export function Landing() {
  const search = useRouterState({ select: (state) => state.location.searchStr });
  const notApproved = new URLSearchParams(search).get("access") === "not_approved";
  return (
    <main data-testid="landing">
      <div className={WRAP}>
        <Hero notApproved={notApproved} />
        <HowAPathWorks />
        <Material />
        <Tutor />
        <Profiles />
        <Connect />
        <section className={SECTION}>
          <h2 className={H2}>What do you want to learn?</h2>
          <p className={LEDE}>
            Aleph is opening to new learners a few at a time. Leave your email to join.
          </p>
          <RequestAccessForm className="mt-5" />
          <p className="mt-3 text-sm leading-6 text-slate">
            Works in your browser. On iPhone, add it to your Home Screen for reminders.
          </p>
        </section>
      </div>
      <footer className="border-t border-divider">
        <div className={`${WRAP} flex items-center justify-between py-6 text-sm text-slate`}>
          <span>Aleph</span>
          <Link
            to="/login"
            className="inline-flex min-h-11 items-center hover:text-porcelain focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal"
          >
            Sign in
          </Link>
        </div>
      </footer>
    </main>
  );
}

/**
 * The page's one primary action, at the top and the foot: leave an email. The
 * answer never says whether the email already asked or has an account.
 */
function RequestAccessForm({
  className = "",
  autoFocus = false,
}: {
  className?: string;
  autoFocus?: boolean;
}) {
  const id = useId();
  const [state, setState] = useState<"idle" | "sending" | "sent">("idle");
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setState("sending");
    setError("");
    try {
      await requestAccess(String(form.get("email") ?? ""), String(form.get("website") ?? ""));
      setState("sent");
    } catch (failure) {
      setState("idle");
      setError(
        failure instanceof ApiError && failure.status === 422
          ? "Enter a valid email."
          : failure instanceof ApiError && failure.status === 429
            ? failure.message
            : "Couldn't send that. Try again.",
      );
    }
  }

  if (state === "sent") {
    return (
      <output data-testid="access-requested" className={`block text-[15px] leading-7 ${className}`}>
        <span className="font-semibold">You're on the list.</span>{" "}
        <span className="text-mist">We'll be in touch when your account is ready.</span>
      </output>
    );
  }
  return (
    <form
      data-testid="request-access-form"
      className={`lg:max-w-[30rem] ${className}`}
      onSubmit={(event) => void submit(event)}
    >
      <label htmlFor={`${id}-email`} className="sr-only">
        Email
      </label>
      <div className="flex flex-col gap-2 sm:flex-row">
        <input
          id={`${id}-email`}
          name="email"
          type="email"
          required
          maxLength={320}
          autoComplete="email"
          placeholder="you@example.com"
          // biome-ignore lint/a11y/noAutofocus: only after a refused sign-in, where the form is the next step.
          autoFocus={autoFocus}
          className="min-h-12 min-w-0 flex-1 rounded-md border border-faint bg-surface px-3 text-porcelain placeholder:text-slate focus:border-teal focus:outline-none"
        />
        {/* Hidden from people; a bot that fills it in is answered but not stored. */}
        <input
          name="website"
          tabIndex={-1}
          autoComplete="off"
          aria-hidden="true"
          className="absolute -left-[9999px] h-px w-px opacity-0"
        />
        <button
          type="submit"
          disabled={state === "sending"}
          className={`${PRIMARY_CTA} sm:!w-auto`}
        >
          {state === "sending" ? "Sending…" : "Request access"}
        </button>
      </div>
      {error ? (
        <p role="alert" className="mt-2 text-sm text-danger">
          {error}
        </p>
      ) : null}
    </form>
  );
}

const SIGN_IN_LINK = "font-medium text-teal hover:text-teal-bright";

function Hero({ notApproved }: { notApproved: boolean }) {
  return (
    <section className="grid gap-10 pb-10 pt-10 lg:grid-cols-[minmax(0,1fr)_460px] lg:items-center lg:gap-16 lg:pb-16 lg:pt-20">
      <div>
        {notApproved ? (
          <>
            <p data-testid="access-not-approved" className="kicker text-teal">
              Not approved yet
            </p>
            <h1 className="mt-3 font-serif text-[2.125rem] font-medium leading-[1.12] tracking-[-0.015em] [text-wrap:balance] lg:text-[3rem] lg:leading-[1.08]">
              That email doesn't have an Aleph account yet.
            </h1>
            <p className="mt-4 text-base leading-7 text-mist [text-wrap:pretty] lg:mt-5 lg:max-w-[34em] lg:text-lg lg:leading-8">
              Leave it here and we'll be in touch when your account is ready.
            </p>
          </>
        ) : (
          <>
            <h1 className="font-serif text-[2.125rem] font-medium leading-[1.12] tracking-[-0.015em] [text-wrap:balance] lg:text-[3rem] lg:leading-[1.08]">
              Name a topic. Aleph writes a path that teaches it, one lesson at a time.
            </h1>
            <p className="mt-4 text-base leading-7 text-mist [text-wrap:pretty] lg:mt-5 lg:max-w-[34em] lg:text-lg lg:leading-8">
              Start from a topic, an idea, or something you're already reading: a link, your notes,
              an arXiv paper. Each lesson is a short read and a Quick check, with a tutor beside it.
            </p>
          </>
        )}
        <RequestAccessForm className="mt-7 lg:mt-8" autoFocus={notApproved} />
        <p className="mt-3 text-sm leading-6 text-slate">
          {notApproved ? "Signed in with the wrong email? " : "Already have an account? "}
          <Link to="/login" className={SIGN_IN_LINK}>
            {notApproved ? "Use another email" : "Sign in"}
          </Link>
        </p>
      </div>
      <div>
        <ExampleLesson />
        <p className={EXAMPLE}>Example lesson from a Bayesian statistics path</p>
      </div>
    </section>
  );
}

// --- The example lesson ---------------------------------------------------------

const EXAMPLE_PASSAGE = `Take a condition **2%** of people have, and a test that is **95%** accurate either way. Of the 68 people who test positive, only 19 (about **28%**) have the condition.

$$
P(H \\mid E) = \\frac{P(E \\mid H)\\,P(H)}{P(E)}
$$`;

const EXAMPLE_CHECK: QuickCheck = {
  stem: "A test is 99% accurate for a condition 1 in 1,000 people have. You test positive. What best describes your chance of having it?",
  options: [
    "About 99%, because that is the test's accuracy",
    "Under 10%, because false positives from the healthy majority dominate",
    "Exactly 50%, because you either have it or you don't",
  ],
};
const EXAMPLE_CORRECT = 1;
const EXAMPLE_EXPLANATION =
  "Out of 100,000 people, about 99 sick people test positive but about 999 healthy ones do too, so only about 9% of positives are real.";

/** The real lesson surfaces on a local Attempt: answering it calls nothing. */
function ExampleLesson() {
  const [attempt, setAttempt] = useState<LessonAttempt | null>(null);
  // Remounts the Quick check on "Try again", clearing its own selection.
  const [round, setRound] = useState(0);
  return (
    <div data-testid="landing-example-lesson" className={`${CARD} p-5 lg:p-6`}>
      <p className="kicker">Lesson 3 of 9, Updating: the posterior</p>
      <Markdown className="reading mt-3">{EXAMPLE_PASSAGE}</Markdown>
      <QuickCheckBlock
        key={round}
        quickCheck={EXAMPLE_CHECK}
        reveal={attempt}
        onAttempt={(index) =>
          setAttempt({
            selected_index: index,
            outcome: index === EXAMPLE_CORRECT ? "correct" : "incorrect",
            correct_index: EXAMPLE_CORRECT,
            explanation: EXAMPLE_EXPLANATION,
          })
        }
        attempting={false}
        attemptErrored={false}
        onFollowUp={() => {}}
        answeringFollowUp={false}
        followUpErrored={false}
      />
      {attempt ? (
        <button
          type="button"
          onClick={() => {
            setAttempt(null);
            setRound(round + 1);
          }}
          className="mt-3 inline-flex min-h-11 items-center text-sm font-medium text-teal hover:text-teal-bright"
        >
          Try it again
        </button>
      ) : null}
    </div>
  );
}

// --- How a path works -------------------------------------------------------------

const STEPS: { title: string; body: string }[] = [
  {
    title: "Say what you want to learn",
    body: "Name a topic and pick your level: new to it, some experience, or I work in it. Or describe an idea and Aleph drafts the path with you.",
  },
  {
    title: "Read a short passage",
    body: "A few hundred words that build on the lessons before it, with a diagram, an interactive visual or typeset math where they help.",
  },
  {
    title: "Answer a Quick check",
    body: "One question that applies the idea to a new case. Explain your reasoning and get it graded, then see why the answer is right.",
  },
];

function HowAPathWorks() {
  return (
    <section className={`${SECTION} lg:grid lg:grid-cols-[320px_minmax(0,1fr)] lg:gap-14`}>
      <div>
        <h2 className={H2}>How a path works</h2>
        <p className={LEDE}>Paths are built for you, at your level, and written as you go.</p>
      </div>
      <ol className="mt-6 border-t border-divider lg:mt-0">
        {STEPS.map((step, index) => (
          <li
            key={step.title}
            className="grid grid-cols-[28px_minmax(0,1fr)] gap-x-3 border-b border-divider py-4"
          >
            <span aria-hidden="true" className="font-serif text-[17px] leading-6 text-teal">
              {index + 1}
            </span>
            <div>
              <p className="text-[15px] font-semibold leading-6">{step.title}</p>
              <p className="mt-1 text-sm leading-6 text-mist [text-wrap:pretty]">{step.body}</p>
            </div>
          </li>
        ))}
      </ol>
    </section>
  );
}

// --- Material ---------------------------------------------------------------------

const EXAMPLE_OUTLINE: { unit: string; lessons: { title: string; tag: string }[] }[] = [
  {
    unit: "Unit 1, Before the paper",
    lessons: [
      { title: "Vectors, dot products and softmax", tag: "Prep" },
      { title: "Sequence-to-sequence models", tag: "Prep" },
    ],
  },
  {
    unit: "Unit 2, Attention",
    lessons: [
      { title: "Why drop recurrence", tag: "§1" },
      { title: "Scaled dot-product attention", tag: "§3.2" },
    ],
  },
];

function Material() {
  let position = 0;
  return (
    <FeatureSection
      title="Learn from what you're already reading"
      body="Add links, docs, pasted text or an AI summary from another tool, and choose Teach this or Start from this. Give it an arXiv paper and Aleph adds prep lessons for the ideas the paper builds on, then teaches its concepts in order, math included."
    >
      <div className={CARD}>
        <MaterialItem label="arxiv.org/abs/1706.03762" kind="Paper" />
        <MaterialItem label="My notes from the reading group" kind="Pasted text" />
      </div>
      <div className="mt-4">
        {EXAMPLE_OUTLINE.map((unit) => (
          <div key={unit.unit}>
            <p className="kicker mt-3">{unit.unit}</p>
            <ul className="mt-1">
              {unit.lessons.map((lesson) => {
                const state: PathLesson["unlock_state"] = position++ === 0 ? "available" : "locked";
                return (
                  <li
                    key={lesson.title}
                    className={`flex min-h-[48px] items-center gap-3 px-2 py-2.5 text-[15px] leading-snug ${
                      state === "available"
                        ? "bg-teal/[0.08] font-semibold shadow-[inset_2px_0_0_theme(colors.teal.DEFAULT)]"
                        : "text-mist"
                    }`}
                  >
                    <LessonMarker state={state} />
                    <span className="min-w-0 flex-1">{lesson.title}</span>
                    <span className="shrink-0 text-xs font-normal text-slate">{lesson.tag}</span>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </div>
      <p className={EXAMPLE}>Example outline from a paper path</p>
    </FeatureSection>
  );
}

function MaterialItem({ label, kind }: { label: string; kind: string }) {
  return (
    <div className="flex items-center gap-3 border-b border-divider px-4 py-3 text-sm last:border-b-0">
      <span className="min-w-0 flex-1 break-words">{label}</span>
      <span className="shrink-0 text-xs text-slate">{kind}</span>
    </div>
  );
}

// --- Tutor ------------------------------------------------------------------------

function Tutor() {
  return (
    <FeatureSection
      title="A tutor that knows which lesson you're on"
      body="Ask about the passage in front of you. The tutor waits until you've tried the Quick check before it talks about the answer. Ask it to add or rework lessons, and it proposes the change for you to approve."
    >
      <div className={`${CARD} space-y-4 p-4`}>
        <LearnerBubble
          testid="landing-tutor-question"
          content="Why does the prior matter so much here?"
        />
        <div className="flex gap-2.5">
          <AlephGlyph size="2xs" accent="iris" />
          <Markdown className="min-w-0 text-[15px] [&_p]:leading-7">
            {
              "Because the healthy group is so much bigger. Even a small error rate on 980 people makes more false positives than the 20 sick people can make true ones."
            }
          </Markdown>
        </div>
        <ul className="flex flex-wrap gap-2">
          {TUTOR_SUGGESTIONS.slice(0, 3).map((suggestion) => (
            <li
              key={suggestion}
              className="rounded-full border border-faint px-3 py-1.5 text-[13px] text-porcelain"
            >
              {suggestion}
            </li>
          ))}
        </ul>
      </div>
    </FeatureSection>
  );
}

// --- Public profiles --------------------------------------------------------------

const EXAMPLE_SHARED: {
  title: string;
  level: "new_to_it" | "some_experience";
  done: number;
  total: number;
  streak: number;
}[] = [
  {
    title: "Rust ownership & lifetimes",
    level: "some_experience",
    done: 6,
    total: 14,
    streak: 12,
  },
  { title: "Bayesian statistics", level: "new_to_it", done: 9, total: 9, streak: 0 },
];

function Profiles() {
  return (
    <FeatureSection
      title="Share a path, or start from someone else's"
      body="Turn on a public profile and pick the paths you want to show. Anyone can open it without an account, and copy a path to start their own version."
    >
      <div className={`${CARD} p-4`}>
        <div className="flex items-center gap-3">
          <OwnerAvatar name="Sam Rivera" />
          <div className="min-w-0">
            <p className="font-serif text-lg font-medium">Sam Rivera</p>
            <p className="text-sm text-mist">@sam · learning on Aleph since March 2026</p>
          </div>
        </div>
        <ul className="mt-3 border-t border-divider">
          {EXAMPLE_SHARED.map((path) => (
            <li
              key={path.title}
              className="flex items-center gap-3 border-b border-divider py-3 last:border-b-0"
            >
              <div className="min-w-0 flex-1">
                <RowTitle title={path.title} titleTestid="landing-shared-path">
                  <p className="text-sm text-mist">
                    {levelLabel(path.level)} · {path.done} of {path.total} lessons
                  </p>
                  <StreakChip days={path.streak} />
                </RowTitle>
              </div>
              <span aria-hidden="true" className="text-slate">
                <RowChevron />
              </span>
            </li>
          ))}
        </ul>
      </div>
      <p className={EXAMPLE}>Example profile</p>
    </FeatureSection>
  );
}

// --- MCP --------------------------------------------------------------------------

function Connect() {
  return (
    <FeatureSection
      title="Connect Claude or Amp"
      body="Add Aleph's MCP server to your AI client. It signs in to Aleph and asks you to approve, then it can read your paths and lessons and start new paths for you."
    >
      <div className={`${CARD} p-4`}>
        <p className="kicker">Server URL</p>
        <code className="mt-2 block rounded-md bg-night px-4 py-3 font-mono text-[13px] text-porcelain [overflow-wrap:anywhere]">
          {window.location.origin}/mcp
        </code>
        <p className="mt-3 text-sm text-slate">Disconnect it any time from Settings.</p>
      </div>
    </FeatureSection>
  );
}

/** A feature: the claim on the left, the product drawing it on the right at `lg`. */
function FeatureSection({
  title,
  body,
  children,
}: {
  title: string;
  body: string;
  children: ReactNode;
}) {
  return (
    <section className={`${SECTION} ${SECTION_GRID}`}>
      <div>
        <h2 className={H2}>{title}</h2>
        <p className={LEDE}>{body}</p>
      </div>
      <div className="min-w-0">{children}</div>
    </section>
  );
}
