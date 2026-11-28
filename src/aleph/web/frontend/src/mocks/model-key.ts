// Contract-shaped fakes for `/model-key` and `/model-key/usage`.
// `configureModelKey(...)` seeds the learner's key (pass `available: false` for
// a server that cannot store keys); `resetModelKey()` clears it.

import { HttpResponse, http } from "msw";
import { MODEL_KEY_URL, type ModelKey } from "../lib/model-key";

const NONE: ModelKey = {
  available: true,
  source: null,
  hint: null,
  limit_usd: null,
  limit_reset: null,
};
let current: ModelKey = NONE;

export const PROVISIONED_KEY: ModelKey = {
  available: true,
  source: "provisioned",
  hint: "a91c",
  limit_usd: "10.00",
  limit_reset: "monthly",
};

export function configureModelKey(key: ModelKey): void {
  current = { ...key };
}

/** Whether the fake holds a key — what a real session's `has_model_key` reports. */
export function hasModelKey(): boolean {
  return current.source !== null;
}

/** The `409` every AI-starting route answers while the learner has no key. */
export function modelKeyRequiredResponse() {
  return HttpResponse.json(
    {
      error: {
        code: "conflict",
        message: "Add your OpenRouter key in Settings → AI key to use Aleph's AI.",
        details: { reason: "model_key_required" },
      },
    },
    { status: 409 },
  );
}

export function resetModelKey(): void {
  current = NONE;
}

function failure(status: number, reason: string, message: string) {
  return HttpResponse.json(
    { error: { code: "validation_error", message, details: { reason } } },
    { status },
  );
}

export const modelKeyHandlers = [
  http.get(MODEL_KEY_URL, () => HttpResponse.json(current)),
  http.put(MODEL_KEY_URL, async ({ request }) => {
    if (!current.available) {
      return failure(503, "model_keys_unconfigured", "AI keys aren't available yet.");
    }
    const { key } = (await request.json()) as { key: string };
    if (!key.trim().startsWith("sk-or-")) {
      return failure(422, "model_key_invalid", "Paste an OpenRouter key; it starts with sk-or-.");
    }
    if (key.includes("bad")) {
      return failure(422, "model_key_rejected", "OpenRouter rejected this key.");
    }
    current = {
      available: true,
      source: "own",
      hint: key.trim().slice(-4),
      limit_usd: null,
      limit_reset: null,
    };
    return HttpResponse.json(current);
  }),
  http.delete(MODEL_KEY_URL, () => {
    current = { ...NONE, available: current.available };
    return HttpResponse.json(current);
  }),
  http.get(`${MODEL_KEY_URL}/usage`, () =>
    HttpResponse.json(
      current.source === null
        ? { source: null }
        : {
            source: current.source,
            usd_today: 0.18,
            usd_week: 0.9,
            usd_month: 2.4,
            usd_total: 2.4,
            limit_usd: current.limit_usd === null ? null : Number(current.limit_usd),
            remaining_usd: current.limit_usd === null ? null : Number(current.limit_usd) - 2.4,
            limit_reset: current.limit_reset,
          },
    ),
  ),
];
