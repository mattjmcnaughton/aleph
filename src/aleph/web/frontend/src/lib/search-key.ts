import { API_V1_BASE, apiFetch, apiV1Path } from "./api";

// The learner's Exa key (docs/model-keys.md#search-keys): web search runs only
// on it. Browser session only; the key is sent once and never comes back, and
// reads show its last four characters.

export interface SearchKey {
  /** False while the server cannot store keys (no encryption key set). */
  available: boolean;
  hint: string | null;
}

export const SEARCH_KEY_URL = `${API_V1_BASE}/search-key`;
export const SEARCH_KEY_QUERY_KEY = ["search-key"] as const;

export function getSearchKey(): Promise<SearchKey> {
  return apiFetch<SearchKey>(apiV1Path("/search-key"));
}

export function saveSearchKey(key: string): Promise<SearchKey> {
  return apiFetch<SearchKey>(apiV1Path("/search-key"), {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ key }),
  });
}

export function removeSearchKey(): Promise<SearchKey> {
  return apiFetch<SearchKey>(apiV1Path("/search-key"), { method: "DELETE" });
}
