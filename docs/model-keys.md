# Per-user model keys

Status: Built, required for every learner (no shared key)
Updated: 2026-12-05

Mirrors accanto's per-user OpenRouter keys (accanto TDD 24, thread
T-01a222ee-90d4-7180-ad26-3298be413f49), adapted to Aleph.

## What it does

A **Model key** ([CONTEXT.md](CONTEXT.md)) is the learner's own OpenRouter key,
and it pays for all of their model calls. There is **no shared key**: Aleph has
no `OPENROUTER_API_KEY` setting. A learner either pastes their own key in
Settings → AI key, or an operator provisions one for them with a spend limit
through OpenRouter's management API. Without a key, a learner can read
everything they already have but can't start AI work.

| Rule | Where |
| --- | --- |
| Every model call made for a learner runs on their key: outline, lesson and paper digest generation, Tutor and shaping replies, Quick check Reasonings, path drafts, Starting point questions and grading, Beat research and Briefs, and the Learning summary. | `services/model_keys.resolve_for_user`, called at each model call site |
| A learner without a usable key (none saved, or one that can no longer be decrypted) is refused **up front**: every route that starts AI work answers `409 model_key_required` before anything starts, and the client shows a prompt to add a key in Settings → AI key. `GET /api/v1/auth/session` carries `user.has_model_key` so the client can show that prompt before they try. The route list is in [api.md](api.md#model-key-apiv1model-key-model-keysmd). | `routers/v1/model_keys.require_model_key`, `services/model_keys.require_key` |
| Background work runs on the owning learner's key and skips cleanly without one: generation (poll-triggered resumes, prefetch, the reconciler) claims nothing, so the path or lesson stays pending, and the hourly tick counts the Beat as `no_model_key` without claiming it. Both resume once the learner adds a key. | `GenerationOrchestrator._owner_has_key`, `services/scheduled_beats.py` |
| Quick checks ask for a Reasoning only when the learner has a key to grade it with. | `services/reasoning.asks_reasoning` |
| As a last line of defence, building an OpenRouter model with no learner key bound raises `ModelKeyRequiredError`, and callers treat that as a failed run. | `services/openrouter._api_key` |
| The stub model and a test's injected resolver need no key. | `resolve_for_user`, `keys_needed` |
| Web search runs on the learner's own Exa key, not a shared one: see [Search keys](#search-keys). Daily rate limits are unchanged. | `services/search_keys.py` |
| An own key is checked with OpenRouter `GET /key` before it is stored; management keys are refused. | `save_own` |
| A provisioned key defaults to $10 a month (accanto's default). Only an operator creates or revokes one: `python -m aleph.jobs.model_keys provision <email> [--limit-usd N] [--reset daily\|weekly\|monthly\|none]` and `… revoke <email>`. A key created in OpenRouter but not stored is deleted again. | `services/model_keys.provision`, `jobs/model_keys.py` |
| One key per learner; a learner can't overwrite or remove a provided key. | unique `user_id`; `model_key_provisioned` |
| Only a browser session reads or sets a key. | `routers/v1/model_keys.py` |
| While `MODEL_KEY_ENCRYPTION_KEY` is unset, no key can be saved or read: `GET /api/v1/model-key` answers `available: false`, Settings → AI key says keys aren't available yet, saving is `503 model_keys_unconfigured`, and every AI route answers `409 model_key_required`. | `services/model_keys.available` |

Spend is limited only by the limit on the key in OpenRouter (a learner's own
key carries whatever limit they set there). Settings reads spend live from
`GET /key` and stores nothing.

## Data and security

- Migration `0032_user_model_keys`: `user_model_keys` (learner, `source` own or
  provisioned, Fernet `ciphertext` under `MODEL_KEY_ENCRYPTION_KEY`, `hint` =
  last four characters, and for provisioned keys `openrouter_hash`,
  `limit_usd`, `limit_reset`).
- The key is decrypted only to build a model or read its spend, held as
  `SecretStr`, and never returned, logged or put in an error. The PUT body has
  no length rule so FastAPI's 422 can't echo it. Built models are cached by a
  SHA-256 of the key.
- No rotation: changing `MODEL_KEY_ENCRYPTION_KEY` makes saved keys
  unreadable. Their owners lose AI features and are prompted to paste theirs
  again.
- Not reachable from the MCP server or an API key.

## Operating it

`MODEL_KEY_ENCRYPTION_KEY` must be set in production (see
[deploy.md](deploy.md)). Then:

1. A learner signs in, opens the account menu → **AI key**, and pastes an
   OpenRouter key (create one at openrouter.ai under Keys; a spend limit is a
   good idea). The "add your key" prompt disappears and AI features work.
2. Or an operator provisions one with a spend limit:
   `python -m aleph.jobs.model_keys provision <email>` (needs
   `OPENROUTER_MANAGEMENT_KEY`). The learner must have signed in once.
3. To stop a learner's key paying, they remove it in Settings, or an operator
   revokes a provisioned one; their AI features stop until they add another.

Right after the deploy that removed the shared key, every learner, the owner
included, has no key until they add one, so do step 1 first. Paths and lessons
that were pending then resume on their own. The `OPENROUTER_API_KEY` Fly
secret is no longer read by anything and can be unset
(`fly secrets unset -a aleph-prod-mattjmcnaughton OPENROUTER_API_KEY`) once AI
works on your own key.

## Search keys

Web search runs the same way, on the learner's **own Exa key**. There is no
shared key and no `EXA_API_KEY` setting. Unlike the OpenRouter key it is
optional: without one a learner simply has no web search, and every other AI
feature still works.

| Rule | Where |
| --- | --- |
| Exa is used for Beat research, the optional web search on a path's outline and lessons, and reading linked articles and docs sites. Each runs on the owner's key. arXiv papers and pasted Material need no key. | `services/search_keys.retriever_for_user`, `material_reader_for_user` |
| Without a key those routes answer `409 search_key_required` up front (`POST /beats`, `POST /beats/{id}/retry`, and `POST /paths` asking for search or an article/docs link). The session carries `user.has_search_key`; the new-path form turns its web search toggles off and the Deploy a Beat form says a key is needed. | `routers/v1/search_keys.require_search_key` |
| The hourly tick counts a keyless owner's due Beats as `no_search_key` without claiming them. A research run whose key was removed after the claim fails retryably with "Research needs your Exa key". A search-enabled path whose owner removed the key generates without search. | `services/scheduled_beats.py`, `services/briefing.py`, `services/generation.py` |
| A key is checked before it is stored with an empty `POST /search`: Exa authenticates first, so a bad key gets `401` and a good one `400`, and nothing is billed. A key with no credits (`402`) is refused. | `search_keys.save_own` |
| Stored in `user_search_keys` (migration `0036`) as Fernet ciphertext under `MODEL_KEY_ENCRYPTION_KEY`, with its last four characters. Same handling as the model key: decrypted only to search, never returned, logged or put in an error, browser session only. | |
| A learner adds or removes it under **Web search** on Settings → AI key. | `routes/settings.model-key.tsx` |

Right after the deploy that removed the shared key, nobody has an Exa key, so
Beats pause (they resume on their own once their owner adds one) and new paths
can't ask for web search. Existing paths created with search keep generating,
without search. The owner should add their Exa key first. The `EXA_API_KEY` Fly
secret is then read by nothing and can be unset
(`fly secrets unset -a aleph-prod-mattjmcnaughton EXA_API_KEY`).
