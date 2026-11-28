// Contract-shaped fakes for `/model-key` and `/model-key/usage`.
// `configureModelKey(...)` seeds the learner's key; `resetModelKey()` clears it.

import { HttpResponse, http } from "msw";
import { MODEL_KEY_URL, type ModelKey } from "../lib/model-key";

const NONE: ModelKey = { source: null, hint: null, limit_usd: null, limit_reset: null };
let current: ModelKey = NONE;

export const PROVISIONED_KEY: ModelKey = {
  source: "provisioned",
  hint: "a91c",
  limit_usd: "10.00",
  limit_reset: "monthly",
};

export function configureModelKey(key: ModelKey): void {
  current = { ...key };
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
    const { key } = (await request.json()) as { key: string };
    if (!key.trim().startsWith("sk-or-")) {
      return failure(422, "model_key_invalid", "Paste an OpenRouter key; it starts with sk-or-.");
    }
    if (key.includes("bad")) {
      return failure(422, "model_key_rejected", "OpenRouter rejected this key.");
    }
    current = { source: "own", hint: key.trim().slice(-4), limit_usd: null, limit_reset: null };
    return HttpResponse.json(current);
  }),
  http.delete(MODEL_KEY_URL, () => {
    current = NONE;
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
