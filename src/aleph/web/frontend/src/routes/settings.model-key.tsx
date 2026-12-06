import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { Breadcrumbs } from "../components/breadcrumbs";
import { SectionHeader } from "../components/section-header";
import { PRIMARY_CTA, SECONDARY_CTA, StateCard } from "../components/state-card";
import { Workspace } from "../components/workspace";
import { ApiError } from "../lib/api";
import { sessionQueryOptions } from "../lib/auth";
import {
  MODEL_KEY_QUERY_KEY,
  MODEL_KEY_USAGE_QUERY_KEY,
  type ModelKey,
  getModelKey,
  getModelKeyUsage,
  removeModelKey,
  saveModelKey,
  usd,
} from "../lib/model-key";
import {
  SEARCH_KEY_QUERY_KEY,
  getSearchKey,
  removeSearchKey,
  saveSearchKey,
} from "../lib/search-key";

// Settings → AI key (docs/model-keys.md), after accanto's Agent model key: the
// learner's own OpenRouter key pays for their paths, lessons, Tutor replies and
// Briefs, and Aleph's AI runs on nothing else. The key is sent once and never
// shown again; only its last four characters and the spend OpenRouter reports
// come back. Below it, the learner's own Exa key pays for web search the same
// way; without one, web search is simply off.

export const Route = createFileRoute("/settings/model-key")({ component: ModelKeyPage });

const RESET_LABEL: Record<string, string> = {
  daily: "a day",
  weekly: "a week",
  monthly: "a month",
};

function ModelKeyPage() {
  return (
    <Workspace testid="model-key-settings" width="lesson">
      <Breadcrumbs current="AI key" />
      <p className="kicker">Settings</p>
      <h1 className="mt-2 page-title">AI key</h1>
      <p className="mt-3 text-base leading-6 text-mist">
        Aleph writes your paths, lessons, Tutor replies and Briefs with AI models through
        OpenRouter, and runs only on your own OpenRouter key: until you add one, Aleph's AI features
        are off.
      </p>
      <ModelKeySettings />
      <SearchKeySettings />
    </Workspace>
  );
}

function status(key: ModelKey): string {
  if (key.source === "own") return `Your OpenRouter key ending ${key.hint}.`;
  if (key.source === "provisioned") {
    const limit = key.limit_usd === null ? null : usd(Number(key.limit_usd));
    const period = key.limit_reset ? RESET_LABEL[key.limit_reset] : "in total";
    return `A key provided for you ending ${key.hint}, up to ${limit} ${period}.`;
  }
  return "No key yet. Add your OpenRouter key to use Aleph's AI.";
}

function ModelKeySettings() {
  const queryClient = useQueryClient();
  const key = useQuery({ queryKey: MODEL_KEY_QUERY_KEY, queryFn: getModelKey });
  const [value, setValue] = useState("");
  const [message, setMessage] = useState("");
  const refresh = () => queryClient.invalidateQueries({ queryKey: MODEL_KEY_QUERY_KEY });
  // The session's `has_model_key` drives the app-wide key prompt: refetch it
  // whenever the key changes so the prompt comes and goes with it.
  const refreshSession = () =>
    queryClient.invalidateQueries({ queryKey: sessionQueryOptions.queryKey });

  const save = useMutation({
    mutationFn: saveModelKey,
    onMutate: () => setMessage(""),
    onSuccess: () => {
      setValue("");
      setMessage("Key saved. Your AI requests now use it.");
      void refresh();
      void refreshSession();
    },
    onError: (error) =>
      setMessage(error instanceof ApiError ? error.message : "The key was not saved. Try again."),
  });
  const remove = useMutation({
    mutationFn: removeModelKey,
    onMutate: () => setMessage(""),
    onSuccess: () => {
      setMessage("Key removed. Add a key to use Aleph's AI again.");
      void refresh();
      void refreshSession();
    },
    onError: () => setMessage("Removing was not confirmed. Reload the page before trying again."),
  });

  if (key.isError) {
    return (
      <p role="alert" className="mt-7 text-sm text-danger">
        We couldn't load your key.{" "}
        <button type="button" className="underline" onClick={() => void refresh()}>
          Try again
        </button>
      </p>
    );
  }
  if (!key.data) return <p className="mt-7 text-sm text-mist">Loading…</p>;
  const current = key.data;
  if (!current.available) {
    return (
      <StateCard testid="model-key-unavailable" spacing="mt-7">
        <p className="text-sm font-semibold text-porcelain">AI keys aren't available yet.</p>
        <p className="mt-1 text-sm text-mist">
          Aleph's AI features need your own key, so they stay off until you can add one here.
        </p>
      </StateCard>
    );
  }

  return (
    <>
      <SectionHeader kicker="Your key" spacing="mt-9" />
      <p data-testid="model-key-status" className="mt-3 text-base leading-6">
        {status(current)}
      </p>
      {current.source ? <Spend /> : null}

      {current.source === "provisioned" ? (
        <p className="mt-5 text-sm leading-6 text-mist">
          This key is managed for you. Ask an admin to change it.
        </p>
      ) : (
        <form
          className="mt-7"
          onSubmit={(event) => {
            event.preventDefault();
            save.mutate(value.trim());
          }}
        >
          <label htmlFor="model-key-input" className="text-sm font-semibold">
            {current.source ? "Replace your key" : "OpenRouter key"}
          </label>
          <p className="text-sm text-mist">
            {current.source
              ? "Paste a new one to replace it."
              : "Create one at openrouter.ai under Keys. A spend limit on it is a good idea."}
          </p>
          <div className="mt-2 flex gap-2">
            <input
              id="model-key-input"
              data-testid="model-key-input"
              type="password"
              value={value}
              onChange={(event) => setValue(event.target.value)}
              required
              autoComplete="off"
              spellCheck={false}
              placeholder="sk-or-…"
              className="min-h-12 min-w-0 flex-1 rounded-md border border-faint bg-surface px-3 font-mono text-sm text-porcelain placeholder:text-slate focus:border-teal focus:outline-none"
            />
            <button
              type="submit"
              disabled={!value.trim() || save.isPending}
              className={`${PRIMARY_CTA} !w-auto`}
            >
              {save.isPending ? "Checking key…" : "Save key"}
            </button>
          </div>
        </form>
      )}

      {message ? (
        <output data-testid="model-key-message" className="mt-3 block text-sm text-mist">
          {message}
        </output>
      ) : null}

      {current.source === "own" ? (
        <button
          type="button"
          disabled={remove.isPending}
          onClick={() => remove.mutate()}
          className={`mt-7 ${SECONDARY_CTA} !min-h-11 !w-auto !py-2 text-sm text-danger`}
        >
          Remove key
        </button>
      ) : null}
    </>
  );
}

function Spend() {
  const spend = useQuery({ queryKey: MODEL_KEY_USAGE_QUERY_KEY, queryFn: getModelKeyUsage });
  if (spend.isError) {
    return <p className="mt-3 text-sm text-mist">OpenRouter didn't report this key's spend.</p>;
  }
  const data = spend.data;
  if (!data || data.source === null) return null;
  const cells: [string, string][] = [
    ["Today", usd(data.usd_today ?? 0)],
    ["This month", usd(data.usd_month ?? 0)],
  ];
  if (data.limit_usd != null && data.remaining_usd != null) {
    cells.push(["Left", `${usd(data.remaining_usd)} of ${usd(data.limit_usd)}`]);
  }
  return (
    <dl
      data-testid="model-key-spend"
      className={`mt-5 grid gap-3 ${cells.length === 3 ? "grid-cols-3" : "grid-cols-2"}`}
    >
      {cells.map(([label, amount]) => (
        <div key={label} className="rounded-md bg-surface px-3 py-3">
          <dt className="text-xs text-mist">{label}</dt>
          <dd className="mt-1 font-semibold tabular-nums">{amount}</dd>
        </div>
      ))}
    </dl>
  );
}

// The Exa key (docs/model-keys.md#search-keys): optional, and only for web
// search. Hidden while keys can't be stored at all; the card above says so.
function SearchKeySettings() {
  const queryClient = useQueryClient();
  const key = useQuery({ queryKey: SEARCH_KEY_QUERY_KEY, queryFn: getSearchKey });
  const [value, setValue] = useState("");
  const [message, setMessage] = useState("");
  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: SEARCH_KEY_QUERY_KEY });
    // `has_search_key` decides where the app offers web search.
    void queryClient.invalidateQueries({ queryKey: sessionQueryOptions.queryKey });
  };

  const save = useMutation({
    mutationFn: saveSearchKey,
    onMutate: () => setMessage(""),
    onSuccess: () => {
      setValue("");
      setMessage("Key saved. Web search now uses it.");
      refresh();
    },
    onError: (error) =>
      setMessage(error instanceof ApiError ? error.message : "The key was not saved. Try again."),
  });
  const remove = useMutation({
    mutationFn: removeSearchKey,
    onMutate: () => setMessage(""),
    onSuccess: () => {
      setMessage("Key removed. Web search is off until you add one.");
      refresh();
    },
    onError: () => setMessage("Removing was not confirmed. Reload the page before trying again."),
  });

  if (!key.data?.available) return null;
  const hint = key.data.hint;

  return (
    <section data-testid="search-key-settings">
      <SectionHeader kicker="Web search" spacing="mt-12" />
      <p className="mt-3 text-base leading-6 text-mist">
        Optional. Beats, searching the web while a path is written, and reading linked articles and
        docs sites use Exa, and run only on your own Exa key. Without one, web search is off and
        everything else works.
      </p>
      <p data-testid="search-key-status" className="mt-3 text-base leading-6">
        {hint ? `Your Exa key ending ${hint}.` : "No Exa key yet."}
      </p>
      <form
        className="mt-5"
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate(value.trim());
        }}
      >
        <label htmlFor="search-key-input" className="text-sm font-semibold">
          {hint ? "Replace your Exa key" : "Exa key"}
        </label>
        <p className="text-sm text-mist">
          {hint
            ? "Paste a new one to replace it."
            : "Create one at dashboard.exa.ai under API keys. A spend budget on it is a good idea."}
        </p>
        <div className="mt-2 flex gap-2">
          <input
            id="search-key-input"
            data-testid="search-key-input"
            type="password"
            value={value}
            onChange={(event) => setValue(event.target.value)}
            required
            autoComplete="off"
            spellCheck={false}
            className="min-h-12 min-w-0 flex-1 rounded-md border border-faint bg-surface px-3 font-mono text-sm text-porcelain placeholder:text-slate focus:border-teal focus:outline-none"
          />
          <button
            type="submit"
            disabled={!value.trim() || save.isPending}
            className={`${PRIMARY_CTA} !w-auto`}
          >
            {save.isPending ? "Checking key…" : "Save Exa key"}
          </button>
        </div>
      </form>
      {message ? (
        <output data-testid="search-key-message" className="mt-3 block text-sm text-mist">
          {message}
        </output>
      ) : null}
      {hint ? (
        <button
          type="button"
          disabled={remove.isPending}
          onClick={() => remove.mutate()}
          className={`mt-7 ${SECONDARY_CTA} !min-h-11 !w-auto !py-2 text-sm text-danger`}
        >
          Remove Exa key
        </button>
      ) : null}
    </section>
  );
}
