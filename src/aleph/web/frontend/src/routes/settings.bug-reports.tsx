import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { Breadcrumbs } from "../components/breadcrumbs";
import { StateCard } from "../components/state-card";
import { Workspace } from "../components/workspace";
import { sessionQueryOptions } from "../lib/auth";
import {
  BUG_REPORTS_QUERY_KEY,
  type BugReport,
  type ReportKind,
  type ReportStatus,
  listBugReports,
  setBugReportStatus,
} from "../lib/bug-report";

// Settings › Report bug (mirrored from accanto's TDD 21): the listed learner's
// reports, newest first, each with a status of open, done or won't do.

export const Route = createFileRoute("/settings/bug-reports")({ component: BugReportsPage });

const KIND: Record<ReportKind, [string, string]> = {
  bug: ["Bug", "border-danger-border text-danger"],
  idea: ["Idea", "border-teal-dim text-teal"],
  fix: ["Fix", "border-ember/50 text-ember"],
};
const STATUS: Record<ReportStatus, string> = { open: "Open", done: "Done", wont_do: "Won't do" };

function day(value: string): string {
  const when = new Date(value);
  return Number.isNaN(when.getTime())
    ? value
    : when.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

function BugReportsPage() {
  const session = useQuery(sessionQueryOptions).data;
  const enabled = Boolean(session?.authenticated && session.user.report_bug);
  return (
    <Workspace testid="bug-reports-settings" width="lesson">
      <Breadcrumbs current="Report bug" />
      <p className="kicker">Settings</p>
      <h1 className="mt-2 page-title">Report bug</h1>
      <p className="mt-3 text-base leading-6 text-mist">
        Notes you filed with{" "}
        <kbd className="rounded-sm border border-divider px-1 font-sans text-sm">Ctrl .</kbd> or the
        bug button. Only you see them.
      </p>
      {enabled ? (
        <BugReports />
      ) : (
        <StateCard testid="bug-reports-unavailable" spacing="mt-7">
          <p className="text-sm text-mist">Report bug isn't available.</p>
        </StateCard>
      )}
    </Workspace>
  );
}

function BugReports() {
  const queryClient = useQueryClient();
  const reports = useQuery({ queryKey: BUG_REPORTS_QUERY_KEY, queryFn: listBugReports });
  const [showClosed, setShowClosed] = useState(false);
  const change = useMutation({
    mutationFn: ({ id, status }: { id: string; status: ReportStatus }) =>
      setBugReportStatus(id, status),
    onSettled: () => queryClient.invalidateQueries({ queryKey: BUG_REPORTS_QUERY_KEY }),
  });

  if (reports.isError) {
    return (
      <p role="alert" className="mt-7 text-sm text-danger">
        Could not load reports.{" "}
        <button type="button" className="underline" onClick={() => void reports.refetch()}>
          Try loading again
        </button>
      </p>
    );
  }
  if (reports.isPending) return <p className="mt-7 text-sm text-mist">Loading…</p>;

  const all = reports.data;
  const open = all.filter((report) => report.status === "open");
  const shown = showClosed ? all : open;
  return (
    <div className="mt-7">
      {change.isError ? (
        <output className="mb-3 block text-sm text-danger">
          The change was not saved. Reload the list and try again.
        </output>
      ) : null}
      {shown.length === 0 ? (
        <p className="text-sm text-mist">{all.length ? "No open reports." : "No reports yet."}</p>
      ) : (
        <ul data-testid="bug-report-list" className="border-t border-divider">
          {shown.map((report) => (
            <ReportRow
              key={report.id}
              report={report}
              disabled={change.isPending}
              onChange={(status) => change.mutate({ id: report.id, status })}
            />
          ))}
        </ul>
      )}
      {all.length > open.length ? (
        <div className="mt-3 flex items-center justify-between gap-3">
          <span className="text-sm text-slate">{all.length - open.length} done or won't do</span>
          <button
            type="button"
            aria-pressed={showClosed}
            onClick={() => setShowClosed((value) => !value)}
            className="min-h-11 rounded-md px-3 text-sm font-semibold text-teal hover:text-teal-bright"
          >
            {showClosed ? "Hide closed" : "Show closed"}
          </button>
        </div>
      ) : null}
    </div>
  );
}

function ReportRow({
  report,
  disabled,
  onChange,
}: {
  report: BugReport;
  disabled: boolean;
  onChange: (status: ReportStatus) => void;
}) {
  const [label, chip] = KIND[report.kind];
  const failed = report.context.api.filter((call) => call.status === null || call.status >= 400);
  return (
    <li className="flex items-start justify-between gap-3 border-b border-divider py-3.5">
      <div className="min-w-0">
        <p className="text-[15px] leading-6 text-porcelain">
          <span
            className={`mr-2 inline-block rounded-full border px-2 text-xs font-semibold leading-5 ${chip}`}
          >
            {label}
          </span>
          {report.note}
        </p>
        <p className="mt-1 break-words text-xs text-slate">
          {report.context.screen} · build {report.context.build} · {report.context.viewport.width}×
          {report.context.viewport.height} · {day(report.created_at)}
          {failed.length
            ? ` · ${failed
                .map((call) => `${call.status ?? "no response"} ${call.code ?? ""}`.trim())
                .join(", ")}`
            : ""}
        </p>
      </div>
      <label className="shrink-0">
        <span className="sr-only">Status of “{report.note}”</span>
        <select
          value={report.status}
          disabled={disabled}
          onChange={(event) => onChange(event.target.value as ReportStatus)}
          className="min-h-11 rounded-md border border-faint bg-surface px-2 text-sm text-porcelain focus:border-teal focus:outline-none disabled:opacity-50"
        >
          {(Object.keys(STATUS) as ReportStatus[]).map((status) => (
            <option key={status} value={status}>
              {STATUS[status]}
            </option>
          ))}
        </select>
      </label>
    </li>
  );
}
