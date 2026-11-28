import { API_V1_BASE, apiFetch, apiV1Path } from "./api";

// The learner's OpenRouter key (docs/model-keys.md): required for every AI
// feature, browser session only. The key is sent once and never
// comes back; reads show its last four characters and the spend OpenRouter
// reports for it.

export type ModelKeySource = "own" | "provisioned";

export interface ModelKey {
  /** False while the server cannot store keys (no encryption key set); a save
   *  then answers 503 `model_keys_unconfigured`. */
  available: boolean;
  source: ModelKeySource | null;
  hint: string | null;
  /** A decimal string, provisioned keys only. */
  limit_usd: string | null;
  limit_reset: "daily" | "weekly" | "monthly" | null;
}

export interface ModelKeyUsage {
  source: ModelKeySource | null;
  usd_today?: number | null;
  usd_month?: number | null;
  limit_usd?: number | null;
  remaining_usd?: number | null;
  limit_reset?: string | null;
}

export const MODEL_KEY_URL = `${API_V1_BASE}/model-key`;
export const MODEL_KEY_QUERY_KEY = ["model-key"] as const;
export const MODEL_KEY_USAGE_QUERY_KEY = ["model-key", "usage"] as const;

export function getModelKey(): Promise<ModelKey> {
  return apiFetch<ModelKey>(apiV1Path("/model-key"));
}

export function getModelKeyUsage(): Promise<ModelKeyUsage> {
  return apiFetch<ModelKeyUsage>(apiV1Path("/model-key/usage"));
}

export function saveModelKey(key: string): Promise<ModelKey> {
  return apiFetch<ModelKey>(apiV1Path("/model-key"), {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ key }),
  });
}

export function removeModelKey(): Promise<ModelKey> {
  return apiFetch<ModelKey>(apiV1Path("/model-key"), { method: "DELETE" });
}

/** "$2.40", or "$0.003" below a cent so a small spend never reads as $0.00. */
export function usd(value: number): string {
  return value > 0 && value < 0.01 ? `$${value.toFixed(3)}` : `$${value.toFixed(2)}`;
}
