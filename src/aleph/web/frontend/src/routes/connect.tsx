import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, createFileRoute, useRouterState } from "@tanstack/react-router";
import type { ReactNode } from "react";
import { AlephGlyph } from "../components/aleph-logo";
import { CheckIcon, PRIMARY_CTA, SECONDARY_CTA, Spinner } from "../components/state-card";
import { sessionQueryOptions } from "../lib/auth";
import { CONSENT_QUERY_KEY, decideConsent, getConsent, isSafeReturn } from "../lib/oauth-consent";

// The consent step of Aleph's OAuth flow for MCP clients (docs/mcp.md).
// `/oauth/authorize` signs the learner in, checks the app's request and sends
// the browser here; approving or cancelling returns it to the app. The page
// names the app, the host that publishes it, the host it returns to and the
// account it would act as, since any app can ask (MCP authorization spec,
// "Trust Policies").
//
// One decision, so one narrow column like sign-in, and one bordered card
// (docs/design.md: a card is for a state that needs a decision).

export const Route = createFileRoute("/connect")({ component: ConnectPage });

const ERRORS: Record<string, string> = {
  invalid_client:
    "The app didn't identify itself in a way Aleph can check. Try connecting from the app again, or use an API key instead.",
  invalid_redirect:
    "The app asked to return somewhere it hasn't listed, or somewhere Aleph won't send you, so Aleph stopped. Try connecting from the app again.",
};

/** What a connected app can do through Aleph's MCP server (`routers/mcp.py`'s
 * tools), and what it can't. Keep in step when a tool is added. */
const CAN = [
  "Read your paths, lessons, progress, Beats and Briefs",
  "Start, import and rename paths, and generate lessons with your AI key",
  "Answer Quick checks and mark lessons complete",
  "Deploy Beats, and change your Teaching style, About you and reminders",
];
const CANNOT = [
  "Delete anything",
  "Reveal a Quick check's answer before an answer is recorded",
  "Manage your account, API keys or connected apps",
];

/** Leave the SPA for the app's redirect URI; a seam tests replace. */
export const navigation = { leave: (url: string) => window.location.assign(url) };

function ConnectPage() {
  const search = useRouterState({ select: (state) => state.location.searchStr });
  const error = new URLSearchParams(search).get("error");
  return (
    <main
      data-testid="connect"
      className="mx-auto w-full max-w-[460px] px-5 pb-24 pt-8 lg:pb-20 lg:pt-16"
    >
      {error ? (
        <Problem title="Can't connect this app">{ERRORS[error] ?? ERRORS.invalid_client}</Problem>
      ) : (
        <Consent />
      )}
    </main>
  );
}

function Problem({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section data-testid="connect-error">
      <AlephGlyph size="lg" />
      <h1 className="mt-8 page-title">{title}</h1>
      <p className="mt-3 text-base leading-7 text-mist">{children}</p>
      <Link to="/settings/api-keys" className={`mt-8 ${SECONDARY_CTA}`}>
        Go to API keys
      </Link>
    </section>
  );
}

function Consent() {
  const request = useQuery({ queryKey: CONSENT_QUERY_KEY, queryFn: getConsent, retry: false });
  const session = useQuery(sessionQueryOptions);
  const decide = useMutation({
    mutationFn: async (approve: boolean) => {
      const { redirect_to } = await decideConsent(request.data?.id ?? "", approve);
      // The server only lets an app return to an https or loopback address;
      // refuse anything else here too rather than navigate to it.
      if (!isSafeReturn(redirect_to)) throw new Error("unsafe redirect");
      return redirect_to;
    },
    onSuccess: (redirectTo) => navigation.leave(redirectTo),
  });

  if (request.isPending) {
    return (
      <div className="pt-24" aria-label="Loading">
        <Spinner />
      </div>
    );
  }
  if (request.isError) {
    return (
      <Problem title="No app is waiting">
        This connection request has expired or was already answered. Start connecting from the app
        again.
      </Problem>
    );
  }
  const app = request.data;
  const user = session.data?.authenticated ? session.data.user : null;
  const busy = decide.isPending || decide.isSuccess;
  return (
    <>
      <Handshake appName={app.client_name} />
      <h1 className="mt-7 page-title">Connect {app.client_name} to Aleph?</h1>
      <p className="mt-3 text-base leading-7 text-mist">
        <span className="font-semibold text-porcelain">{app.client_name}</span> will be able to use
        Aleph as you
        {user ? (
          <>
            ,{" "}
            <span data-testid="connect-account" className="text-porcelain">
              {user.email ?? user.display_name}
            </span>
          </>
        ) : null}
        .
      </p>

      <section
        aria-label="What it can do"
        className="mt-6 rounded-lg border border-divider bg-surface"
      >
        <ul className="space-y-3 px-5 py-5 text-[15px] leading-6">
          {CAN.map((item) => (
            <li key={item} className="flex gap-3 text-porcelain">
              <span className="mt-[5px] text-mist">
                <CheckIcon />
              </span>
              {item}
            </li>
          ))}
          {CANNOT.map((item) => (
            <li key={item} className="flex gap-3 text-slate">
              <span className="mt-[5px]">
                <CrossIcon />
              </span>
              <span>
                <span className="sr-only">Can't: </span>
                {item}
              </span>
            </li>
          ))}
        </ul>
        <dl className="divide-y divide-divider border-t border-divider px-5 text-sm">
          <Detail label="Published by" testid="connect-client-host" value={app.client_host} />
          <Detail label="Returns to" testid="connect-redirect-host" value={app.redirect_host} />
        </dl>
      </section>

      {app.loopback_only ? (
        <p
          data-testid="connect-loopback-note"
          className="mt-4 flex gap-3 rounded-md border border-faint px-4 py-3 text-sm leading-6 text-mist"
        >
          <span className="mt-[3px] shrink-0 text-porcelain">
            <InfoIcon />
          </span>
          <span>
            {app.client_name} finishes signing in on this device. Only connect if you just started
            connecting it yourself.
          </span>
        </p>
      ) : null}

      {decide.isError ? (
        <p role="alert" className="mt-4 text-sm leading-6 text-danger">
          That didn't go through. Start connecting from the app again.
        </p>
      ) : null}

      <div className="mt-7 flex flex-col-reverse gap-3 min-[400px]:flex-row">
        <button
          type="button"
          disabled={busy}
          onClick={() => decide.mutate(false)}
          className={`${SECONDARY_CTA} disabled:cursor-not-allowed disabled:text-slate`}
        >
          {busy && decide.variables === false ? "Cancelling…" : "Cancel"}
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => decide.mutate(true)}
          className={PRIMARY_CTA}
        >
          {busy && decide.variables ? "Connecting…" : "Connect"}
        </button>
      </div>
      <p className="mt-5 text-center text-sm leading-6 text-slate">
        Disconnect it any time in{" "}
        <Link to="/settings/api-keys" className="text-mist underline underline-offset-2">
          Settings → API keys
        </Link>
        .
      </p>
    </>
  );
}

/** The app's monogram joined to Aleph's mark: who is asking, and of whom. */
function Handshake({ appName }: { appName: string }) {
  const initial = Array.from(appName.trim())[0]?.toUpperCase() ?? "?";
  return (
    <div className="flex items-center gap-3" aria-hidden="true">
      <span className="flex h-14 w-14 items-center justify-center rounded-lg border border-faint bg-elevated font-serif text-2xl font-medium text-porcelain">
        {initial}
      </span>
      <span className="flex items-center gap-1.5">
        <span className="h-1 w-1 rounded-full bg-faint" />
        <span className="h-1 w-1 rounded-full bg-faint" />
        <span className="h-1 w-1 rounded-full bg-faint" />
      </span>
      <span className="flex h-14 w-14 items-center justify-center rounded-lg border border-divider bg-surface">
        <AlephGlyph size="sm" />
      </span>
    </div>
  );
}

function Detail({ label, value, testid }: { label: string; value: string; testid: string }) {
  return (
    <div className="flex justify-between gap-4 py-3">
      <dt className="shrink-0 text-mist">{label}</dt>
      <dd
        data-testid={testid}
        className="min-w-0 text-right font-mono text-[13px] text-porcelain [overflow-wrap:anywhere]"
      >
        {value}
      </dd>
    </div>
  );
}

function CrossIcon() {
  return (
    <svg viewBox="0 0 16 16" className="h-3.5 w-3.5" fill="none" aria-hidden="true">
      <path
        d="M4.5 4.5l7 7m0-7l-7 7"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  );
}

function InfoIcon() {
  return (
    <svg viewBox="0 0 16 16" className="h-4 w-4" fill="none" aria-hidden="true">
      <circle cx="8" cy="8" r="6.25" stroke="currentColor" strokeWidth="1.4" />
      <path d="M8 7.25v3.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
      <circle cx="8" cy="5.1" r="0.85" fill="currentColor" />
    </svg>
  );
}
