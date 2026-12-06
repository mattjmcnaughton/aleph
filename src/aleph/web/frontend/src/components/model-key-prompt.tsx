import { Link } from "@tanstack/react-router";

// The one "add your AI key" prompt (docs/model-keys.md). Aleph's AI runs only
// on the learner's own OpenRouter key, so without one every AI-starting action
// is refused (`409 model_key_required`, `isModelKeyRequired` in `lib/api.ts`).
// This card says so and points at Settings → AI key. It is shown app-wide
// while the session reports no key, and in place of the generic failure
// wherever an AI action is refused for that reason. It never hides a screen:
// reading existing paths, lessons and Briefs works without a key.

interface PromptProps {
  testid?: string;
  spacing?: string;
  /** Announce it (a refused action); off for a standing notice. */
  alert?: boolean;
}

export function ModelKeyPrompt({
  testid = "model-key-required",
  spacing = "mt-4",
  alert = true,
}: PromptProps) {
  return (
    <KeyPrompt
      testid={testid}
      spacing={spacing}
      alert={alert}
      title="Add your OpenRouter key to use Aleph's AI."
      body="New paths, the Tutor and Briefs run on it. What you already have stays readable."
    />
  );
}

// Web search (Beats, searching while a path is written, reading linked
// articles and docs sites) runs only on the learner's own Exa key. Without one
// those are off; everything else works.
export function SearchKeyPrompt({
  testid = "search-key-required",
  spacing = "mt-4",
  alert = true,
}: PromptProps) {
  return (
    <KeyPrompt
      testid={testid}
      spacing={spacing}
      alert={alert}
      title="Web search needs your Exa key."
      body="Beats, searching the web for a path and reading linked pages run on it. Everything else works without one."
    />
  );
}

function KeyPrompt({
  testid,
  spacing,
  alert,
  title,
  body,
}: Required<PromptProps> & { title: string; body: string }) {
  return (
    <section
      data-testid={testid}
      role={alert ? "alert" : undefined}
      className={`${spacing} flex flex-col gap-3 rounded-lg border border-teal/40 bg-teal/10 px-4 py-3 text-left sm:flex-row sm:items-center sm:justify-between`}
    >
      <div className="min-w-0">
        <p className="text-sm font-semibold text-porcelain">{title}</p>
        <p className="mt-0.5 text-sm leading-6 text-mist">{body}</p>
      </div>
      <Link
        to="/settings/model-key"
        data-testid={`${testid}-link`}
        className="inline-flex min-h-11 shrink-0 items-center justify-center rounded-md bg-teal px-4 text-sm font-semibold text-night transition-colors hover:bg-teal-bright"
      >
        Add your key
      </Link>
    </section>
  );
}
