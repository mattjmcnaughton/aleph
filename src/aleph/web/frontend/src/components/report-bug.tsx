// Report bug (mirrored from accanto's TDD 21): a bubble in the bottom-right
// corner (it grows to "Report bug Ctrl ." on hover) and Ctrl/⌘ + . open a
// one-line form on every signed-in screen, for learners listed in
// REPORT_BUG_EMAILS. Saving never changes the screen; a failed save keeps the
// note for another try.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouterState } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { sessionQueryOptions } from "../lib/auth";
import {
  BUG_REPORTS_QUERY_KEY,
  type ReportKind,
  fileBugReport,
  reportContext,
} from "../lib/bug-report";
import { PRIMARY_CTA } from "./state-card";

const KINDS: [ReportKind, string][] = [
  ["bug", "Bug"],
  ["idea", "Idea"],
  ["fix", "Fix"],
];

/** Routes with a docked tutor or shaping bar in the corner; the bubble sits above it. */
function hasRail(pathname: string): boolean {
  return pathname.startsWith("/lessons/") || pathname.startsWith("/paths/");
}

/** Mounted once in the signed-in chrome; renders nothing for an unlisted learner. */
export function ReportBug() {
  const session = useQuery(sessionQueryOptions);
  const enabled = Boolean(session.data?.authenticated && session.data.user.report_bug);
  return enabled ? <ReportBugBubble /> : null;
}

function ReportBugBubble() {
  const pathname = useRouterState({ select: (state) => state.location.pathname });
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [kind, setKind] = useState<ReportKind>("bug");
  const [saved, setSaved] = useState(false);
  const [scrolling, setScrolling] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const bubble = useRef<HTMLButtonElement>(null);

  const file = useMutation({
    mutationFn: fileBugReport,
    onSuccess: () => {
      setNote("");
      setKind("bug");
      close();
      setSaved(true);
      void queryClient.invalidateQueries({ queryKey: BUG_REPORTS_QUERY_KEY });
    },
  });

  function close() {
    setOpen(false);
    file.reset();
    bubble.current?.focus({ preventScroll: true });
  }
  function submit() {
    if (!note.trim() || file.isPending) return;
    file.mutate({ kind, note: note.trim(), context: reportContext(pathname) });
  }

  useEffect(() => {
    if (open) field.current?.focus();
  }, [open]);

  useEffect(() => {
    if (!saved) return;
    const timer = window.setTimeout(() => setSaved(false), 6000);
    return () => window.clearTimeout(timer);
  }, [saved]);

  // Ctrl/⌘ + . toggles the form from anywhere.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.altKey || !(event.metaKey || event.ctrlKey)) return;
      if (event.key !== ".") return;
      event.preventDefault();
      setOpen((value) => !value);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  // On a phone the bubble steps aside while the page scrolls.
  useEffect(() => {
    let timer = 0;
    const onScroll = () => {
      setScrolling(true);
      window.clearTimeout(timer);
      timer = window.setTimeout(() => setScrolling(false), 400);
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.clearTimeout(timer);
    };
  }, []);

  const lifted = hasRail(pathname);
  const bottom = lifted
    ? "bottom-[calc(5.25rem+env(safe-area-inset-bottom))] lg:bottom-[5.25rem]"
    : "bottom-[calc(1rem+env(safe-area-inset-bottom))] lg:bottom-5";

  return (
    <div data-testid="report-bug">
      {open ? (
        // biome-ignore lint/a11y/useKeyWithClickEvents: Escape closes the form from its own key handler.
        <div className="fixed inset-0 z-[35] bg-night/40" onClick={close} />
      ) : null}
      {open ? (
        <form
          aria-label="Report bug"
          data-testid="report-bug-form"
          className={`fixed inset-x-0 bottom-0 z-[36] grid gap-2.5 rounded-t-xl border-t border-divider bg-surface px-4 pb-[max(1rem,env(safe-area-inset-bottom))] pt-3 shadow-lg lg:inset-x-auto lg:right-5 lg:w-[380px] lg:rounded-lg lg:border lg:p-4 ${
            lifted ? "lg:bottom-[8.5rem]" : "lg:bottom-[4.25rem]"
          }`}
          onKeyDown={(event) => {
            if (event.key === "Escape") {
              event.preventDefault();
              event.stopPropagation();
              close();
            } else if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
              event.preventDefault();
              submit();
            }
          }}
          onSubmit={(event) => {
            event.preventDefault();
            submit();
          }}
        >
          <div aria-hidden="true" className="mx-auto h-1 w-9 rounded-full bg-faint lg:hidden" />
          <div className="flex items-center justify-between">
            <strong className="text-[15px] font-semibold text-porcelain">Report bug</strong>
            <kbd className="hidden rounded-sm border border-divider px-1.5 font-sans text-xs text-slate lg:inline">
              Esc
            </kbd>
          </div>
          <label className="sr-only" htmlFor="report-bug-note">
            What happened, or what should change?
          </label>
          <textarea
            id="report-bug-note"
            ref={field}
            rows={2}
            maxLength={2000}
            placeholder="What happened, or what should change?"
            value={note}
            onChange={(event) => setNote(event.target.value)}
            className="min-h-14 w-full resize-none rounded-md border border-faint bg-night px-3 py-2 text-[15px] text-porcelain placeholder:text-slate focus:border-teal focus:outline-none"
          />
          <fieldset aria-label="Type" className="flex gap-1.5">
            {KINDS.map(([value, label]) => (
              <button
                key={value}
                type="button"
                aria-pressed={kind === value}
                onClick={() => setKind(value)}
                className="min-h-9 rounded-full border border-faint px-3 text-sm text-mist transition-colors hover:border-mist aria-pressed:border-teal aria-pressed:bg-teal/10 aria-pressed:font-semibold aria-pressed:text-teal"
              >
                {label}
              </button>
            ))}
          </fieldset>
          <p className="text-xs leading-5 text-slate">
            Attaches this screen, the build, window size, recent API calls and error names. Never
            what is on the page.
          </p>
          {file.isError ? (
            <p role="alert" className="text-sm text-danger">
              The report was not saved. Your note is still here; try again.
            </p>
          ) : null}
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs text-slate">Saved to Aleph only</span>
            <span className="flex items-center gap-2">
              <kbd className="hidden rounded-sm border border-divider px-1.5 font-sans text-xs text-slate lg:inline">
                Ctrl ↵
              </kbd>
              <button
                type="submit"
                disabled={file.isPending || !note.trim()}
                aria-keyshortcuts="Control+Enter Meta+Enter"
                className={`${PRIMARY_CTA} !min-h-10 !w-auto !px-4 !py-2 text-sm`}
              >
                {file.isPending ? "Saving…" : "Save"}
              </button>
            </span>
          </div>
        </form>
      ) : null}
      {saved ? (
        <output
          data-testid="report-bug-saved"
          className={`fixed right-[4.25rem] z-[36] rounded-md border border-divider bg-elevated px-3 py-2 text-sm text-porcelain shadow-lg lg:right-[4.75rem] ${bottom}`}
        >
          Report saved.
        </output>
      ) : null}
      <button
        ref={bubble}
        type="button"
        aria-label="Report bug"
        aria-expanded={open}
        aria-keyshortcuts="Control+. Meta+."
        onClick={() => (open ? close() : setOpen(true))}
        className={`group fixed right-3 z-[35] flex h-10 max-w-10 items-center gap-2 overflow-hidden whitespace-nowrap rounded-full border px-[10px] text-[13.5px] font-semibold shadow-md transition-[max-width,opacity,transform,color,border-color] duration-150 lg:right-5 lg:h-9 lg:max-w-9 lg:px-[8px] lg:hover:max-w-[220px] lg:focus-visible:max-w-[220px] ${bottom} ${
          open
            ? "border-teal bg-teal text-night opacity-100 lg:max-w-[220px]"
            : "border-divider bg-surface text-mist opacity-80 hover:border-teal hover:text-teal hover:opacity-100 focus-visible:opacity-100"
        } ${scrolling && !open ? "max-lg:translate-x-16" : ""}`}
      >
        <svg
          viewBox="0 0 24 24"
          aria-hidden="true"
          className="h-[18px] w-[18px] flex-none fill-none stroke-current"
          strokeWidth={2}
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          <path d="m8 2 1.88 1.88M14.12 3.88 16 2M9 7.13v-1a3 3 0 1 1 6 0v1M12 20c-3.3 0-6-2.7-6-6v-3a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v3c0 3.3-2.7 6-6 6M12 20v-9M6.53 9C4.6 8.8 3 7.1 3 5M6 13H2M3 21c0-2.1 1.7-3.9 3.8-4M20.97 5c0 2.1-1.6 3.8-3.5 4M22 13h-4M17.2 17c2.1.1 3.8 1.9 3.8 4" />
        </svg>
        <span
          className={`hidden transition-opacity lg:inline ${open ? "opacity-100" : "opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100"}`}
        >
          Report bug
        </span>
        <kbd
          className={`hidden rounded-sm border border-current/30 px-1 font-sans text-xs transition-opacity lg:inline ${open ? "opacity-100" : "opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100"}`}
        >
          Ctrl .
        </kbd>
      </button>
    </div>
  );
}
