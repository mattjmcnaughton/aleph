# Per-user model keys

Status: Built, dark behind `model_keys` (off for everyone, admins included)
Updated: 2026-11-28

Mirrors accanto's per-user OpenRouter keys (accanto TDD 24, thread
T-01a222ee-90d4-7180-ad26-3298be413f49), adapted to Aleph.

## What it does

A **Model key** ([CONTEXT.md](CONTEXT.md)) moves the cost of a learner's model
calls from the shared `OPENROUTER_API_KEY` to the learner. A learner either
pastes their own OpenRouter key in Settings → AI key, or an operator provisions
one for them with a spend limit through OpenRouter's management API.

| Rule | Where |
| --- | --- |
| With `model_keys` on, every model call made for a learner runs on their key: outline, lesson and paper digest generation, Tutor and shaping replies, Quick check Reasonings, path drafts, Starting point questions and grading, Beat research and Briefs, and the Learning summary. | `services/model_keys.resolve_for_user`, called at each model call site |
| With it on and no usable key, those calls fail, retryably, exactly as an upstream model failure does. Nothing falls back to the shared key. | `services/openrouter.use_model_key` binds a `ModelKeyRequiredError` |
| With it off, nothing changes: the shared key pays. | `binding_for` returns `None` |
| The stub model and a test's injected resolver need no key. | `resolve_for_user` |
| Exa retrieval for Beats stays on the operator's `EXA_API_KEY`. Daily rate limits are unchanged. | |
| An own key is checked with OpenRouter `GET /key` before it is stored; management keys are refused. | `save_own` |
| A provisioned key defaults to $10 a month (accanto's default). Only an operator creates or revokes one: `python -m aleph.jobs.model_keys provision <email> [--limit-usd N] [--reset daily\|weekly\|monthly\|none]` and `… revoke <email>`. A key created in OpenRouter but not stored is deleted again. | `services/model_keys.provision`, `jobs/model_keys.py` |
| One key per learner; a learner can't overwrite or remove a provided key. | unique `user_id`; `model_key_provisioned` |
| Only a browser session reads or sets a key. | `routers/v1/model_keys.py` |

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
- No rotation: changing `MODEL_KEY_ENCRYPTION_KEY` makes saved keys unreadable,
  and the learner is asked to paste theirs again.
- Not reachable from the MCP server or an API key.

## Rollout

`model_keys` is off for everyone, admins included, so deploying this changes
nothing. Whoever it is turned on for loses AI features until they save a key.

1. Set `MODEL_KEY_ENCRYPTION_KEY` (see [deploy.md](deploy.md)) and restart.
2. Turn the flag on for yourself with a per-user override. Signed in to Aleph
   as an admin, run this in the browser console:

   ```js
   const { user } = await (await fetch("/api/v1/auth/session")).json();
   await fetch(`/api/v1/admin/feature-flags/model_keys/users/${user.id}`, {
     method: "PUT",
     headers: { "Content-Type": "application/json" },
     body: JSON.stringify({ enabled: true }),
   });
   ```

   Reload. "AI key" appears in the account menu.
3. Paste your OpenRouter key in Settings → AI key, or provision one with
   `python -m aleph.jobs.model_keys provision <email>` (needs
   `OPENROUTER_MANAGEMENT_KEY`). To back out, `DELETE` the same override URL:
   the shared key pays again.
4. Launch for everyone later: flip `model_keys` on in `FLAG_DEFAULTS`. Every
   learner without a key then loses AI features until they add one or are
   provisioned one.
