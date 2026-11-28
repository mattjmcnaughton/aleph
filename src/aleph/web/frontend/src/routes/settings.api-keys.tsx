import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute } from "@tanstack/react-router";
import { useState } from "react";
import { Breadcrumbs } from "../components/breadcrumbs";
import { SectionHeader } from "../components/section-header";
import { PRIMARY_CTA, SECONDARY_CTA, StateCard } from "../components/state-card";
import { Workspace } from "../components/workspace";
import {
  API_KEYS_QUERY_KEY,
  type ApiKeyMetadata,
  type Connection,
  createApiKey,
  listApiKeys,
  mcpConfigSnippet,
  revokeApiKey,
} from "../lib/api-keys";
import { useFeatureFlag } from "../lib/feature-flags";

// Settings → API keys (docs/mcp.md): mint, list and revoke the keys an MCP
// client uses, and show how to connect one. Modelled on accanto's API keys
// section: a key is shown once, revoked keys stay listed, revoke asks first.

export const Route = createFileRoute("/settings/api-keys")({ component: ApiKeysPage });

const SMALL_SECONDARY = `${SECONDARY_CTA} !min-h-11 !w-auto !py-2 text-sm`;
const PLACEHOLDER = "YOUR_API_KEY";

function ApiKeysPage() {
  const enabled = useFeatureFlag("mcp");
  return (
    <Workspace testid="api-keys-settings" width="lesson">
      <Breadcrumbs current="API keys" />
      <p className="kicker">Settings</p>
      <h1 className="mt-2 page-title">API keys</h1>
      <p className="mt-3 text-base leading-6 text-mist">
        Connect Claude, Cursor or another AI app to Aleph. Once connected it can read your paths,
        lessons, Beats and progress, start or import paths, and record your Quick check answers when
        you give them. It can't delete or share anything, and a Quick check's answer stays hidden
        until you've answered it.
      </p>
      {enabled ? (
        <ApiKeys />
      ) : (
        <StateCard testid="api-keys-unavailable" spacing="mt-7">
          <p className="text-sm text-mist">API keys aren't available yet.</p>
        </StateCard>
      )}
    </Workspace>
  );
}

function ApiKeys() {
  const queryClient = useQueryClient();
  const keys = useQuery({ queryKey: API_KEYS_QUERY_KEY, queryFn: listApiKeys });
  const [name, setName] = useState("");
  const [secret, setSecret] = useState<{ name: string; value: string } | null>(null);
  const [message, setMessage] = useState("");
  const refresh = () => queryClient.invalidateQueries({ queryKey: API_KEYS_QUERY_KEY });

  const create = useMutation({
    mutationFn: createApiKey,
    onMutate: () => {
      setSecret(null);
      setMessage("");
    },
    onSuccess: (created) => {
      setSecret({ name: created.name, value: created.key });
      setName("");
      void refresh();
    },
    onError: () =>
      setMessage(
        "Creation was not confirmed. A key may have been created. Reload the list and revoke any key you don't want before creating another.",
      ),
  });

  async function copy(text: string, done: string) {
    try {
      await navigator.clipboard.writeText(text);
      setMessage(done);
    } catch {
      setMessage("Couldn't copy. Select the text and copy it yourself.");
    }
  }

  const snippet = mcpConfigSnippet(window.location.origin, secret?.value ?? PLACEHOLDER);
  const list = keys.data?.keys ?? [];
  const connections = keys.data?.connections ?? [];

  return (
    <>
      <SectionHeader
        kicker="Connected apps"
        spacing="mt-9"
        summary={keys.isSuccess ? `${connections.length} connected` : undefined}
      />
      <p className="mt-3 text-sm leading-6 text-mist">
        Apps you approved by signing in. They renew their access on their own until you disconnect
        them, or after 30 days unused.
      </p>
      {keys.isSuccess && connections.length === 0 ? (
        <p className="mt-3 text-sm text-mist">No connected apps.</p>
      ) : connections.length ? (
        <ul data-testid="connection-list">
          {connections.map((connection) => (
            <ConnectionRow
              key={connection.id}
              connection={connection}
              onDisconnected={() => setMessage(`${connection.name} disconnected.`)}
            />
          ))}
        </ul>
      ) : null}

      <SectionHeader kicker="New key" spacing="mt-9" />
      <p data-testid="api-key-scope" className="mt-3 text-sm leading-6 text-mist">
        For apps that can't connect above, and for your own scripts. A key can also call the Aleph
        API directly and do anything you can, including deleting paths, so keep it secret. It can't
        create or revoke keys.
      </p>
      <form
        className="mt-3"
        onSubmit={(event) => {
          event.preventDefault();
          create.mutate(name.trim());
        }}
      >
        <label htmlFor="api-key-name" className="text-sm font-semibold">
          Name
        </label>
        <p className="text-sm text-mist">
          Name it after the app that will use it, so you know which one to revoke later.
        </p>
        <div className="mt-2 flex gap-2">
          <input
            id="api-key-name"
            data-testid="api-key-name"
            value={name}
            onChange={(event) => setName(event.target.value)}
            maxLength={120}
            required
            autoComplete="off"
            placeholder="Claude desktop"
            className="min-h-12 min-w-0 flex-1 rounded-md border border-faint bg-surface px-3 text-porcelain placeholder:text-slate focus:border-teal focus:outline-none"
          />
          <button
            type="submit"
            disabled={!name.trim() || create.isPending}
            className={`${PRIMARY_CTA} !w-auto`}
          >
            {create.isPending ? "Creating…" : "Create key"}
          </button>
        </div>
      </form>

      {message ? (
        <output data-testid="api-keys-message" className="mt-3 block text-sm text-mist">
          {message}
        </output>
      ) : null}

      {secret ? (
        <NewKey
          secret={secret}
          onCopy={() =>
            void copy(secret.value, "Key copied. It can't be shown again after you dismiss it.")
          }
          onDismiss={() => {
            setSecret(null);
            setMessage("");
          }}
        />
      ) : null}

      <SectionHeader
        kicker="Your keys"
        spacing="mt-9"
        summary={
          keys.isSuccess ? `${list.filter((key) => !key.revoked_at).length} active` : undefined
        }
      />
      {keys.isError ? (
        <p role="alert" className="mt-3 text-sm text-danger">
          We couldn't load your keys.{" "}
          <button type="button" className="underline" onClick={() => void refresh()}>
            Try again
          </button>
        </p>
      ) : keys.isPending ? (
        <p className="mt-3 text-sm text-mist">Loading…</p>
      ) : list.length === 0 ? (
        <p className="mt-3 text-sm text-mist">No keys yet.</p>
      ) : (
        <ul data-testid="api-key-list">
          {list.map((key) => (
            <KeyRow key={key.id} apiKey={key} onRevoked={() => setMessage("API key revoked.")} />
          ))}
        </ul>
      )}

      <SectionHeader kicker="Connect an app" spacing="mt-9" />
      <p className="mt-3 text-sm leading-6 text-mist">
        Add Aleph as a remote MCP server at this URL. Claude, Amp and most other apps then ask you
        to sign in and approve them, with no key needed:
      </p>
      <code
        data-testid="mcp-url"
        className="mt-2 block rounded-md bg-surface px-4 py-3 font-mono text-[13px] text-porcelain [overflow-wrap:anywhere]"
      >
        {window.location.origin}/mcp
      </code>
      <p className="mt-3 text-sm leading-6 text-mist">
        For an app that can't sign in, create a key above and use this config:
      </p>
      <pre
        data-testid="mcp-config"
        className="mt-3 whitespace-pre-wrap rounded-md [overflow-wrap:anywhere] bg-surface p-4 font-mono text-[13px] leading-6 text-porcelain"
      >
        {snippet}
      </pre>
      <button
        type="button"
        className={`mt-3 ${SMALL_SECONDARY}`}
        onClick={() => void copy(snippet, "Config copied.")}
      >
        Copy config
      </button>
      <p className="mt-3 text-sm leading-6 text-mist">
        {secret
          ? "The config above includes your new key. Copy it before you dismiss the key."
          : `Replace ${PLACEHOLDER} with a key you create above.`}
      </p>
    </>
  );
}

function NewKey({
  secret,
  onCopy,
  onDismiss,
}: {
  secret: { name: string; value: string };
  onCopy: () => void;
  onDismiss: () => void;
}) {
  const [shown, setShown] = useState(false);
  return (
    <div
      data-testid="new-api-key"
      className="mt-5 rounded-lg border border-teal/60 bg-surface px-4 py-4"
    >
      <p className="font-semibold">Copy the key for “{secret.name}” now</p>
      <p className="text-sm text-mist">It won't be shown again.</p>
      <label className="sr-only" htmlFor="new-api-key-value">
        New API key (shown once)
      </label>
      {shown ? (
        // A shown key wraps: a one-line input clips it on a phone.
        <textarea
          id="new-api-key-value"
          data-testid="new-api-key-value"
          readOnly
          rows={2}
          value={secret.value}
          spellCheck={false}
          className="mt-3 block w-full resize-none rounded-md border border-faint bg-night px-3 py-3 font-mono text-sm leading-6 text-porcelain [overflow-wrap:anywhere]"
        />
      ) : (
        <input
          id="new-api-key-value"
          data-testid="new-api-key-value"
          type="password"
          readOnly
          value={secret.value}
          autoComplete="off"
          spellCheck={false}
          className="mt-3 min-h-12 w-full rounded-md border border-faint bg-night px-3 font-mono text-sm text-porcelain"
        />
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        <button
          type="button"
          className={`${PRIMARY_CTA} !min-h-11 !w-auto !py-2 text-sm`}
          onClick={onCopy}
        >
          Copy key
        </button>
        <button
          type="button"
          className={SMALL_SECONDARY}
          aria-pressed={shown}
          onClick={() => setShown((value) => !value)}
        >
          {shown ? "Hide key" : "Show key"}
        </button>
        <button type="button" className={SMALL_SECONDARY} onClick={onDismiss}>
          Dismiss
        </button>
      </div>
    </div>
  );
}

function ConnectionRow({
  connection,
  onDisconnected,
}: {
  connection: Connection;
  onDisconnected: () => void;
}) {
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const disconnect = useMutation({
    mutationFn: () => revokeApiKey(connection.id),
    onSuccess: () => {
      setConfirming(false);
      onDisconnected();
      void queryClient.invalidateQueries({ queryKey: API_KEYS_QUERY_KEY });
    },
  });
  return (
    <li
      data-testid="connection-row"
      className="flex min-h-16 items-center justify-between gap-4 border-b border-divider py-3"
    >
      <div className="min-w-0">
        <p className="truncate font-semibold">{connection.name}</p>
        <p className="truncate text-sm text-mist">
          {connection.client_host}, connected {day(connection.created_at)}
        </p>
        {disconnect.isError ? (
          <p role="alert" className="text-sm text-danger">
            Disconnecting was not confirmed. Reload the page before trying again.
          </p>
        ) : null}
      </div>
      {confirming ? (
        <span className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            disabled={disconnect.isPending}
            onClick={() => disconnect.mutate()}
            className="min-h-11 rounded-md bg-danger px-3 text-sm font-semibold text-night disabled:opacity-50"
          >
            Disconnect
          </button>
          <button
            type="button"
            // biome-ignore lint/a11y/noAutofocus: Focus moves only after the learner chose Disconnect; Cancel is the safe default.
            autoFocus
            disabled={disconnect.isPending}
            onClick={() => setConfirming(false)}
            className={SMALL_SECONDARY}
          >
            Cancel
          </button>
        </span>
      ) : (
        <button
          type="button"
          aria-label={`Disconnect ${connection.name}`}
          onClick={() => setConfirming(true)}
          className="min-h-11 shrink-0 rounded-md px-3 text-sm font-semibold text-danger hover:bg-elevated"
        >
          Disconnect
        </button>
      )}
    </li>
  );
}

function KeyRow({ apiKey, onRevoked }: { apiKey: ApiKeyMetadata; onRevoked: () => void }) {
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const revoke = useMutation({
    mutationFn: () => revokeApiKey(apiKey.id),
    onSuccess: () => {
      setConfirming(false);
      onRevoked();
      void queryClient.invalidateQueries({ queryKey: API_KEYS_QUERY_KEY });
    },
  });
  return (
    <li
      data-testid="api-key-row"
      className="flex min-h-16 items-center justify-between gap-4 border-b border-divider py-3"
    >
      <div className="min-w-0">
        <p className="truncate font-semibold">{apiKey.name}</p>
        <p className="text-sm text-mist">
          Created {day(apiKey.created_at)}
          {apiKey.revoked_at ? `, revoked ${day(apiKey.revoked_at)}` : null}
        </p>
        {revoke.isError ? (
          <p role="alert" className="text-sm text-danger">
            Revocation was not confirmed. Reload the page before trying again.
          </p>
        ) : null}
      </div>
      {apiKey.revoked_at ? (
        <span className="rounded-full border border-divider px-2.5 py-1 text-xs text-mist">
          Revoked
        </span>
      ) : confirming ? (
        <span className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            disabled={revoke.isPending}
            onClick={() => revoke.mutate()}
            className="min-h-11 rounded-md bg-danger px-3 text-sm font-semibold text-night disabled:opacity-50"
          >
            Revoke key
          </button>
          <button
            type="button"
            // biome-ignore lint/a11y/noAutofocus: Focus moves only after the learner chose Revoke; Cancel is the safe default.
            autoFocus
            disabled={revoke.isPending}
            onClick={() => setConfirming(false)}
            className={SMALL_SECONDARY}
          >
            Cancel
          </button>
        </span>
      ) : (
        <button
          type="button"
          aria-label={`Revoke ${apiKey.name}`}
          onClick={() => setConfirming(true)}
          className="min-h-11 shrink-0 rounded-md px-3 text-sm font-semibold text-danger hover:bg-elevated"
        >
          Revoke
        </button>
      )}
    </li>
  );
}

function day(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}
