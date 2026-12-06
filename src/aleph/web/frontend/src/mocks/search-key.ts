// Contract-shaped fakes for `/search-key`. `configureSearchKey(...)` seeds the
// learner's Exa key; `resetSearchKey()` clears it.

import { http, HttpResponse } from "msw";
import { SEARCH_KEY_URL, type SearchKey } from "../lib/search-key";

const NONE: SearchKey = { available: true, hint: null };
let current: SearchKey = NONE;

export function configureSearchKey(key: SearchKey): void {
  current = { ...key };
}

export function resetSearchKey(): void {
  current = NONE;
}

/** The `409` every web-search route answers while the learner has no Exa key. */
export function searchKeyRequiredResponse() {
  return HttpResponse.json(
    {
      error: {
        code: "conflict",
        message: "Web search runs on your own Exa key. Add one in Settings → AI key to use it.",
        details: { reason: "search_key_required" },
      },
    },
    { status: 409 },
  );
}

function failure(status: number, reason: string, message: string) {
  return HttpResponse.json(
    { error: { code: "validation_error", message, details: { reason } } },
    { status },
  );
}

export const searchKeyHandlers = [
  http.get(SEARCH_KEY_URL, () => HttpResponse.json(current)),
  http.put(SEARCH_KEY_URL, async ({ request }) => {
    if (!current.available) {
      return failure(503, "model_keys_unconfigured", "AI keys aren't available yet.");
    }
    const { key } = (await request.json()) as { key: string };
    if (key.trim().length < 20) return failure(422, "search_key_invalid", "Paste an Exa API key.");
    if (key.includes("bad")) return failure(422, "search_key_rejected", "Exa rejected this key.");
    current = { available: true, hint: key.trim().slice(-4) };
    return HttpResponse.json(current);
  }),
  http.delete(SEARCH_KEY_URL, () => {
    current = { ...NONE, available: current.available };
    return HttpResponse.json(current);
  }),
];
