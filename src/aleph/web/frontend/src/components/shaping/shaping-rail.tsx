// The shaping rail (AL-330, Phase 2B TDD §8/D14, mock Turn 3) — the tutor's
// surface on the **path route**, and the floating mark that opens it.
//
// **The rail tree's third mount.** D14 extends Phase 2's D12 unchanged: one tree,
// two CSS presentations. Everything below renders once. Whether it reads as a
// bottom sheet over the path or as a docked third column is decided by the `lg:`
// utilities on the `<aside>` `workspace.tsx` mounts it in — never by JS. There is
// no `matchMedia` here, no viewport state, and no branch that renders different
// markup at different widths; open/closed is the only state, and it is shared
// across both presentations by construction.
//
// **Naming.** This surface is the **shaping rail** (`shaping-rail-*` testids).
// The in-lesson tutor surface keeps `tutor-rail`, the units/lessons list inside
// this very view keeps `path-rail`, and the desktop left column keeps `Sidebar`
// — four things, four names (CONTEXT.md).
//
// **Iris is the tutor** (PRD §5.10), on this surface too: teal stays the path's
// accent — which is what will let AL-331's iris ghost rows read as *proposed*
// against the path rail's teal *real* ones.

import { type Ref, useRef, useState } from "react";
import { AlephGlyph } from "../aleph-logo";
import { handleComposerKeyDown } from "../../lib/composer-keys";
import { Markdown } from "../markdown";
import { TutorModelPicker } from "../model-picker";
import { ModelKeyPrompt } from "../model-key-prompt";
import { useThreadScroll } from "../use-thread-scroll";
import type { ShapingMessage } from "../../lib/shaping";
import { ChangeHistorySheet } from "./change-history-sheet";
import { ProposalCard } from "./proposal-card";
import {
  SHAPING_MESSAGE_MAX_LENGTH,
  SHAPING_SUGGESTIONS,
  type ShapingRailState,
} from "./use-shaping-rail";

/** The aleph mark in the tutor's iris — one source for that square, as ever. */
function ShapingGlyph({ size = "xs" }: { size?: "xs" | "2xs" }) {
  return <AlephGlyph size={size} accent="iris" />;
}

/**
 * The entry point (PRD §5.1): a floating mark over the path view, the same
 * gesture the lesson route's mark is. Rendered exactly when the rail is closed,
 * at every width — at `lg` that makes it the way back from the header's
 * collapse, which is the same gesture in reverse.
 *
 * It is rendered *at all* only on a `ready` path
 * (`showMark`), and never as a disabled affordance: a path with no structure has
 * nothing to shape, and dangling the control would promise otherwise.
 */
export function ShapingMark({ shaping }: { shaping: ShapingRailState }) {
  if (!shaping.showMark) return null;
  return (
    // The same dock-on-a-phone, pill-at-`lg` control as the tutor's mark.
    <button
      type="button"
      data-testid="shaping-rail-mark"
      aria-label="Shape your path"
      onClick={shaping.openRail}
      className="fixed inset-x-0 bottom-0 z-30 flex border-t border-divider bg-night/95 px-5 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-3 backdrop-blur lg:inset-x-auto lg:bottom-6 lg:right-6 lg:border-0 lg:bg-transparent lg:p-0 lg:backdrop-blur-none"
    >
      <span className="flex h-12 w-full items-center gap-2.5 rounded-xl border border-divider bg-surface px-3.5 text-left text-[15px] text-mist transition-colors lg:h-11 lg:w-auto lg:rounded-full lg:border-iris/50 lg:pr-4 lg:font-semibold lg:text-porcelain lg:shadow-md lg:hover:border-iris">
        <ShapingGlyph size="2xs" />
        <span className="lg:hidden">Ask the tutor to add or revise lessons</span>
        <span className="hidden lg:inline">Shape your path</span>
      </span>
    </button>
  );
}

/**
 * The rail itself. Rendered into `Workspace`'s rail slot, which owns the
 * sheet-vs-column classes; this component owns the contents and nothing about
 * where they sit.
 */
export function ShapingRail({ shaping }: { shaping: ShapingRailState }) {
  return (
    <section
      data-testid="shaping-rail"
      aria-label="Shape your path"
      className="flex min-h-0 flex-1 flex-col"
    >
      {/* The **Change history** takes the whole rail while it is open (AL-331).
          One surface at a time on a phone-first rail: the sheet is a record of
          the path, and reading it is not something a learner does *while* also
          composing an ask. The thread is untouched behind it — closing the sheet
          returns to exactly the conversation that was there. */}
      {shaping.historyOpen ? (
        <ChangeHistorySheet shaping={shaping} />
      ) : (
        <RailThread shaping={shaping} />
      )}
    </section>
  );
}

function RailThread({ shaping }: { shaping: ShapingRailState }) {
  // A turn the rail is rendering itself: the question, the wait, the deltas.
  // Read off the question rather than off `status`, which tracks the same window
  // today only because every exit from a stream clears both — the thing the
  // empty state and the scroll care about is whether a turn is *on screen*.
  const live = shaping.pendingQuestion !== null;
  const empty = shaping.messages.length === 0 && !live && shaping.status !== "failed";
  // The thread does not scroll itself, and everything a turn adds is added to
  // the bottom of it — so on a thread taller than the rail, a question shown
  // the instant it is sent would still be shown off screen.
  const thread = useThreadScroll(live);
  const [suggestionsOpen, setSuggestionsOpen] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  return (
    <>
      <RailHeader shaping={shaping} />

      <div
        ref={thread.ref}
        onScroll={thread.onScroll}
        data-testid="shaping-rail-messages"
        // Replies arrive progressively and nothing moves focus to them, so the
        // thread announces itself; `polite` because a stream that interrupted
        // the learner on every delta would be unusable.
        aria-live="polite"
        className="min-h-0 flex-1 overflow-y-auto overscroll-contain"
      >
        <div className="space-y-6 px-5 py-6">
          {shaping.clearError ? (
            <p
              data-testid="shaping-rail-clear-error"
              role="alert"
              className="rounded-md border border-danger-border/60 bg-danger-bg px-4 py-3 text-sm leading-6 text-porcelain"
            >
              {shaping.clearError}
            </p>
          ) : null}

          {empty ? <EmptyState /> : null}

          {shaping.messages.map((message) => (
            <MessageBubble key={message.id} message={message} shaping={shaping} />
          ))}

          {/* The live turn, in the order it happens. The question is the same
            bubble the settled message renders, so the handover to the cached
            thread changes nothing on screen. */}
          {shaping.pendingQuestion !== null ? (
            <LearnerBubble testid="shaping-rail-pending" content={shaping.pendingQuestion} />
          ) : null}

          {shaping.thinking ? <Thinking /> : null}

          {shaping.streamingText !== "" ? (
            <div>
              <Markdown
                testid="shaping-rail-streaming"
                className="min-w-0 text-base [&_p]:text-base [&_p]:leading-7"
              >
                {shaping.streamingText}
              </Markdown>
            </div>
          ) : null}

          {shaping.status === "failed" && shaping.keyRequired ? (
            <ModelKeyPrompt spacing="mt-0" />
          ) : null}
          {shaping.status === "failed" && shaping.errorMessage && !shaping.keyRequired ? (
            <div
              data-testid="shaping-rail-error"
              role="alert"
              className="rounded-md border border-danger-border/60 bg-danger-bg px-4 py-3 text-sm leading-6 text-porcelain"
            >
              <p className="font-semibold text-danger">{shaping.errorMessage}</p>
              {/* Literal, not reassurance: a failed reply puts the question back
                in the composer below (the same restore stop does). */}
              <p className="mt-1 text-mist">Your question is still here.</p>
              <button
                type="button"
                data-testid="shaping-rail-retry"
                onClick={shaping.retry}
                className="mt-3 inline-flex items-center justify-center rounded-md border border-iris/60 px-3 py-2 text-xs font-semibold text-porcelain transition-colors hover:border-iris hover:bg-iris/10"
              >
                Try again
              </button>
            </div>
          ) : null}
        </div>
      </div>

      {suggestionsOpen && shaping.status !== "streaming" ? (
        <div className="mx-4 min-h-0 max-h-48 overflow-y-auto overscroll-contain rounded-xl border border-divider bg-surface">
          {SHAPING_SUGGESTIONS.map((suggestion) => (
            <button
              key={suggestion.label}
              type="button"
              data-testid="shaping-rail-suggestion"
              onClick={() => {
                setSuggestionsOpen(false);
                shaping.useSuggestion(suggestion);
                if (suggestion.prefill !== undefined) inputRef.current?.focus();
              }}
              className="min-h-11 w-full rounded-lg px-3 py-2 text-left text-sm text-porcelain hover:bg-elevated"
            >
              {suggestion.label}
            </button>
          ))}
        </div>
      ) : null}
      <Composer
        shaping={shaping}
        inputRef={inputRef}
        suggestionsOpen={suggestionsOpen}
        toggleSuggestions={() => setSuggestionsOpen(!suggestionsOpen)}
      />
    </>
  );
}

// --- Header: change history, new conversation, collapse, admin picker --------

function RailHeader({ shaping }: { shaping: ShapingRailState }) {
  return (
    <div
      data-testid="shaping-rail-header"
      className="relative z-10 shrink-0 border-b border-divider px-5 pb-3 pt-3"
    >
      <div className="grid grid-cols-[auto_1fr_auto_auto] items-center gap-x-2 gap-y-2">
        <ShapingGlyph />
        <span className="text-base font-semibold text-porcelain">Shape your path</span>
        <details
          className="relative"
          onKeyDown={(event) => {
            if (event.key === "Escape") {
              event.currentTarget.open = false;
              event.currentTarget.querySelector("summary")?.focus();
            }
          }}
        >
          <summary
            aria-label="Shaping options"
            className="grid h-11 w-11 cursor-pointer list-none place-items-center rounded-lg text-xl text-mist hover:bg-surface focus-visible:outline focus-visible:outline-iris [&::-webkit-details-marker]:hidden"
          >
            <span aria-hidden="true">⋯</span>
          </summary>
          <div className="absolute right-0 top-full mt-2 w-56 rounded-lg border border-divider bg-surface p-2 shadow-lg">
            <button
              type="button"
              data-testid="shaping-rail-change-history"
              onClick={shaping.openHistory}
              className="min-h-11 w-full rounded-md px-3 text-left text-sm text-porcelain hover:bg-elevated"
            >
              Changes
            </button>
            <button
              type="button"
              data-testid="shaping-rail-new-conversation"
              onClick={(event) => {
                event.currentTarget.closest("details")?.removeAttribute("open");
                shaping.askNewConversation();
              }}
              className="min-h-11 w-full rounded-md px-3 text-left text-sm text-porcelain hover:bg-elevated"
            >
              New conversation
            </button>
            <TutorModelPicker
              isAdmin={shaping.isAdmin}
              allowlist={shaping.modelAllowlist}
              value={shaping.model}
              onChange={shaping.setModel}
              testid="shaping-rail-model-picker"
              label="Shaper model (admin)"
            />
          </div>
        </details>
        <button
          type="button"
          data-testid="shaping-rail-collapse"
          onClick={shaping.closeRail}
          aria-label="Close shaping"
          title="Back to path"
          className="grid h-11 w-11 place-items-center rounded-lg text-mist transition-colors hover:bg-surface hover:text-porcelain focus-visible:outline focus-visible:outline-iris"
        >
          <svg
            aria-hidden="true"
            width="22"
            height="22"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
          >
            <path d="m6 6 12 12M18 6 6 18" />
          </svg>
        </button>
        {shaping.confirmingNew ? (
          // Replace the context row while confirming, rather than stacking
          // more chrome above a composer already sharing space with a keyboard.
          <span className="col-span-4 grid grid-cols-[1fr_auto_auto] items-center gap-2">
            <span className="text-xs text-mist">Clear this conversation?</span>
            <button
              type="button"
              data-testid="shaping-rail-new-conversation-confirm"
              onClick={shaping.confirmNewConversation}
              className="min-h-11 rounded-md border border-danger-border/60 bg-danger-bg px-3 text-sm font-semibold text-danger transition-colors hover:border-danger"
            >
              Clear
            </button>
            <button
              type="button"
              data-testid="shaping-rail-new-conversation-cancel"
              onClick={shaping.cancelNewConversation}
              className="min-h-11 rounded-md border border-divider px-3 text-sm text-mist transition-colors hover:text-porcelain"
            >
              Keep
            </button>
          </span>
        ) : (
          <span
            data-testid="shaping-rail-context-chip"
            title={shaping.title}
            className="col-span-4 flex items-start gap-2 text-sm leading-5 text-mist"
          >
            <span
              aria-hidden="true"
              className="mt-[5px] h-1.5 w-1.5 shrink-0 rounded-full bg-iris"
            />
            <span className="line-clamp-2">
              Shaping · <span className="text-porcelain">{shaping.title}</span>
            </span>
          </span>
        )}
      </div>
    </div>
  );
}

// --- Messages ----------------------------------------------------------------

/**
 * A learner's turn in the thread. One component for two callers on purpose: the
 * cached message and the live echo of a question still being answered are the
 * same bubble, so the moment one replaces the other is invisible. Only the
 * testid differs — `shaping-rail-message` is a message the conversation *has*,
 * and an echo is not one until the turn settles.
 */
function LearnerBubble({ testid, content }: { testid: string; content: string }) {
  return (
    <div data-testid={testid} data-role="learner" className="flex justify-end">
      <p className="max-w-[90%] whitespace-pre-wrap break-words rounded-2xl bg-surface px-4 py-3 text-base leading-7 text-porcelain">
        {content}
      </p>
    </div>
  );
}

/**
 * The wait, said out loud. Between the send and the first token sit admission,
 * the shared reply semaphore and the provider's own time to first token —
 * seconds, on a surface whose only other in-flight signal is a disabled
 * textarea. Shown until the first delta and replaced by the reply itself, so a
 * running turn is never a silent one.
 *
 * The dots are decoration and marked as such; the label is what the messages
 * list's `aria-live="polite"` announces, and what survives `motion-reduce`.
 */
function Thinking() {
  return (
    <div data-testid="shaping-rail-thinking" className="flex items-center gap-2.5">
      <ShapingGlyph size="2xs" />
      <span aria-hidden="true" className="flex items-center gap-1">
        {THINKING_DOT_DELAYS.map((delay) => (
          <span
            key={delay}
            className={`h-1.5 w-1.5 animate-thinking rounded-full bg-iris motion-reduce:animate-none ${delay}`}
          />
        ))}
      </span>
      <span className="text-xs text-mist">Thinking…</span>
    </div>
  );
}

/**
 * Written out rather than computed: Tailwind scans this file for literal class
 * strings, so an interpolated delay would generate no CSS at all.
 */
const THINKING_DOT_DELAYS = [
  "[animation-delay:0ms]",
  "[animation-delay:160ms]",
  "[animation-delay:320ms]",
] as const;

function MessageBubble({
  message,
  shaping,
}: {
  message: ShapingMessage;
  shaping: ShapingRailState;
}) {
  if (message.role !== "tutor") {
    return <LearnerBubble testid="shaping-rail-message" content={message.content} />;
  }
  return (
    <div
      data-testid="shaping-rail-message"
      data-role={message.role}
      // A produced Proposal rides the cached message, so it survives a collapse,
      // a reopen, and a page revisit — with the resolution the server derived.
      data-proposal={message.proposal ? "true" : undefined}
      className="min-w-0"
    >
      <div className="min-w-0">
        {/* Generated prose goes through the one renderer, always (the security
            boundary — no second pipeline, no `dangerouslySetInnerHTML`). */}
        <Markdown className="text-base [&_p]:text-base [&_p]:leading-7">{message.content}</Markdown>
        {message.proposal ? (
          <ProposalCard
            messageId={message.id}
            proposal={message.proposal}
            status={shaping.proposalStatus(message.id)}
            onApply={shaping.applyProposal}
            onDismiss={shaping.dismissProposal}
            onAskAgain={shaping.askAgain}
            onViewInPath={shaping.viewInPath}
          />
        ) : null}
      </div>
    </div>
  );
}

/**
 * The empty state names what shaping can do **and what it can't** (PRD §5.1).
 * The second half is not hedging: the vocabulary is closed (D1), so a learner
 * who asks to remove or reorder gets a **declined edit** — and being told the
 * boundary before asking is the difference between a rule and a rebuff.
 */
function EmptyState() {
  return (
    <div data-testid="shaping-rail-empty" className="py-6">
      <p className="text-xl font-semibold text-porcelain">I can change this path with you.</p>
      <p className="mt-3 text-base leading-7 text-mist">
        I can <span className="text-porcelain">add lessons</span> and{" "}
        <span className="text-porcelain">revise ones you haven't started</span> — and nothing
        happens until you tap Apply.
      </p>
      <p className="mt-3 text-base leading-7 text-mist">
        I can't remove or reorder lessons, change work you've already done, or touch your progress.
      </p>
    </div>
  );
}

// --- Composer: suggestions, textarea, send/stop -------------------------------

function Composer({
  shaping,
  inputRef,
  suggestionsOpen,
  toggleSuggestions,
}: {
  shaping: ShapingRailState;
  inputRef: Ref<HTMLTextAreaElement>;
  suggestionsOpen: boolean;
  toggleSuggestions: () => void;
}) {
  const streaming = shaping.status === "streaming";

  return (
    // `pb-[max(...)]`: with `viewport-fit=cover` (index.html) the sheet ends at
    // the physical bottom of a phone, so pad by the home-indicator inset where
    // there is one, and by the ordinary 12px where there isn't.
    <div className="shrink-0 border-t border-divider px-4 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
      <form
        className="flex items-end gap-1 rounded-2xl border border-divider bg-surface p-1.5 focus-within:border-iris"
        onSubmit={(event) => {
          event.preventDefault();
          shaping.send(shaping.draft, "typed");
        }}
      >
        {streaming ? null : (
          <button
            type="button"
            aria-label="Suggested changes"
            aria-expanded={suggestionsOpen}
            title="Suggested changes"
            onClick={toggleSuggestions}
            className="grid h-11 w-11 shrink-0 place-items-center rounded-xl text-xl text-mist hover:bg-elevated focus-visible:outline focus-visible:outline-iris"
          >
            <span aria-hidden="true">{suggestionsOpen ? "−" : "+"}</span>
          </button>
        )}
        <textarea
          ref={inputRef}
          data-testid="shaping-rail-input"
          aria-label="Ask to change this path"
          value={shaping.draft}
          onChange={(event) => shaping.setDraft(event.target.value)}
          onKeyDown={(event) =>
            handleComposerKeyDown(event, () => shaping.send(shaping.draft, "typed"))
          }
          disabled={streaming}
          rows={1}
          maxLength={SHAPING_MESSAGE_MAX_LENGTH}
          placeholder="Ask to add or revise lessons…"
          className="min-h-11 min-w-0 flex-1 resize-none [field-sizing:content] max-h-[min(8rem,calc(var(--tutor-viewport-height,100dvh)*0.2))] bg-transparent px-1 py-2.5 text-base leading-6 text-porcelain placeholder:text-mist focus:outline-none disabled:cursor-not-allowed disabled:opacity-60"
        />
        {streaming ? (
          // Stop is the *only* control in flight: it aborts the request, and
          // the question comes back to the composer for editing (TDD §5.6).
          <button
            type="button"
            data-testid="shaping-rail-stop"
            onClick={shaping.stop}
            className="inline-flex h-11 shrink-0 items-center justify-center rounded-xl border border-divider px-3 text-sm font-semibold text-porcelain transition-colors hover:border-iris/50"
          >
            Stop
          </button>
        ) : (
          <button
            type="submit"
            data-testid="shaping-rail-send"
            aria-label="Ask"
            disabled={shaping.draft.trim() === ""}
            className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-iris text-night transition-colors hover:bg-iris-400 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <svg
              aria-hidden="true"
              width="22"
              height="22"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="M12 19V5m-6 6 6-6 6 6" />
            </svg>
          </button>
        )}
      </form>
    </div>
  );
}
