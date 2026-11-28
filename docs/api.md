# API Reference

## Request conventions

The web client (browser and Home Screen app) sends optional hints on JSON and
streaming API requests:

- `X-Aleph-Time-Zone`: an IANA name from the browser, at most 64 characters.
  For authenticated requests a valid changed value updates `users.time_zone`
  and `time_zone_seen_at` in the short authentication transaction, committed
  before downstream work so its failures cannot undo observation. Missing,
  invalid or oversized values are ignored; unchanged values do not rewrite seen-at.
  The pinned runtime `tzdata` registry supplies portable names and aliases even
  without system zone files; host-only `localtime` and `posixrules` are rejected.
  This is the last observed Learner time zone, not a setting or a delivery-time promise.
- `X-Aleph-Display-Mode`: `standalone` or `browser`. Cookie requests report
  product-event `client=home_screen` only for exact `standalone`, otherwise
  `web`. Bearer attribution instead uses the verified token's `azp`, falling
  back to `client_id`, mapped through `OIDC_CLIENT_MAP`, else `unknown`.

These hints grant no authorization and are not OpenAPI parameters. A request's
`tz_offset_minutes` continues to govern that request's local-day arithmetic;
the stored zone does not replace it. See [metrics.md](metrics.md) for attribution.

## Web Push Notifications (provisional Home Screen backend)

All five operations below require the usual session cookie or bearer token
(`401` otherwise). Notifications settings separate account preferences from this
Device's permission. Reminder scheduling and committed Brief publication use the
same guarded delivery service; see [deploy.md](deploy.md) for at-most-once attempt
semantics and operational prerequisites. Real-device acceptance is still pending.

| Method | Path | Request | Response |
| ------ | ---- | ------- | -------- |
| GET | `/api/v1/push-config` | — | `200 {vapid_public_key}`; `404` when no VAPID private key is configured |
| POST | `/api/v1/devices` | `{endpoint, keys: {p256dh, auth}}` | `200 {id}`; atomic endpoint upsert refreshes keys and moves ownership to the registering Account |
| DELETE | `/api/v1/devices/{id}` | — | `204`, including absent IDs; `404` for another Account's Device |
| GET | `/api/v1/notification-preferences` | — | `200` preference object below |
| PUT | `/api/v1/notification-preferences` | preference object | `200` saved preference object |

Preferences are account-wide, not per Device. A missing row reads as
`{reminder_enabled: false, reminder_hour: 20, path_ready_enabled: true,
brief_published_enabled: true}`. `reminder_hour` is an integer from 0 to 23;
invalid values are `422`. PUT omitted fields take the same defaults.

Registration accepts browser `PushSubscription.toJSON()` (extra browser fields
are ignored). Endpoint length is at most 4096; it must be HTTPS, with no
credentials, explicit port (including `:443`), fragment, whitespace or backslash.
Hosts must equal or be a dot-boundary subdomain of `push.apple.com`,
`fcm.googleapis.com`, `push.services.mozilla.com`, or `notify.windows.com`.
IP addresses and lookalikes are rejected. Disallowed endpoints return `422`
with `error.code=push_endpoint_not_allowed`. Keys must be base64url: `p256dh`
is a valid uncompressed 65-byte P-256 point, `auth` a 16-byte secret. Invalid
keys return `422 validation_error`. Never publish subscription URLs or keys.

Path ready sends after a winning outline settlement has committed (ready,
refused or failed), to only that Account's current Devices when enabled.
`delivered` means **accepted by the push service**, not displayed on a phone.
404/410 removes only the matching Device registration; other failures do not
remove it. Sends are best effort, without retries or an outbox. Concurrent
generation/polls cannot resend one settlement; an explicit failed-path retry
can notify again. A crash after settlement may lose the Notification. An
outdated callback is suppressed if its generation fence/status no longer match.
Delivery holds a bounded per-Device database lock so re-registration/sign-out
cannot overtake an in-flight old-Account send. Already accepted pushes cannot
be revoked by sign-out. Push failures never change durable generation status.

The encrypted declarative payload is `{web_push: 8030, notification: {title:
"aleph", body, navigate, tag, lang: "en"}}`, with a same-site absolute target.
Only plain copy and an opening target are sent, never lesson or Brief content.
FastAPI's runtime `/openapi.json` describes these operations; this repository
has no committed generated contract artifact or active Swift client.

## Health

| Method | Path | Description |
| ------ | ---- | ----------- |
| GET | `/healthz` | Liveness probe — returns 200 if the process is alive |
| GET | `/readyz` | Readiness probe — returns 200 if the service is ready to accept traffic |

Both bodies include `commit`, the Git SHA the running image was built from
(`GIT_SHA` build arg; `unknown` outside a release build), e.g.
`{"status": "ok", "commit": "3f2a9c1…"}`.

## Authentication

Every `/api/v1` route that this document calls "session-cookie protected"
accepts **any** of these credentials, and each resolves to the same local
account — so ownership, derived admin (`ADMIN_EMAIL_DOMAINS`), feature flags,
the model picker and rate limits behave identically:

| Client | Credential | Obtained by |
| ------ | ---------- | ----------- |
| Web SPA | First-party signed `session` cookie (HttpOnly, SameSite=Lax) | The server-side OIDC code flow: `GET /auth/login` → provider → `GET /auth/callback`. `POST /auth/logout` clears it. |
| Scripts | `Authorization: Bearer <API key>` | **Settings → API keys** in the web client. Acts as its owner with **learner powers only**, even for an admin (no admin routes, model picker or rate-limit exemption; `auth/session` reports `is_admin: false`), on every route except key management (`/api/v1/api-keys`, OAuth consent: `403 browser_session_required`). `401` when revoked or while the owner's `mcp` flag is off. OAuth connection tokens are not accepted here, only at `/mcp` ([mcp.md](mcp.md)). |
| Native app (iOS) | `Authorization: Bearer <access token>` | The app itself, as a **public** OIDC client running Authorization Code + PKCE (`S256`) against the same provider (`OIDC_ISSUER`), requesting scopes `openid profile email` and the API audience. |

**Bearer tokens** (`aleph/bearer.py`) are JWT access tokens, validated on every
request: signature against the provider's JWKS (found through
`$OIDC_ISSUER/.well-known/openid-configuration`, cached, and re-fetched — at most
every 30 s — when a token names an unknown `kid`); `alg` from an asymmetric
allowlist (`RS*`, `PS*`, `ES*`; never `none` or `HS*`) with the key type pinned to
the algorithm; `iss` equal to `OIDC_ISSUER` (one trailing `/` either way);
`aud` containing `OIDC_API_AUDIENCE`; `exp` required and `nbf`/`iat` honoured, all
with 60 s of leeway; `sub` required. The account is then found by the
token's `(iss, sub)` — the same key the cookie flow uses — and created on first
sight, exactly like a first web sign-in, including its
[closed sign-up](#closed-sign-up) check (`403 forbidden` when the email may not
create an account).

Identity claims (username, display name, email) come from the provider's
**userinfo** endpoint, called with the presented token, never from the access
token body: Auth0 access tokens carry no profile or email claims, and derived
admin needs the provider's *verified* email (an `email_verified: false` email is
dropped, as on the web). The userinfo `sub` must equal the token's. The resolved
identity is cached per subject for 5 minutes, so profile/email changes (and
admin status) reach a bearer client within that window, and concurrent requests
for one subject share a single userinfo call. The token itself is still verified
on every request, offline: a user blocked at the provider keeps access until the
token they hold expires, so keep the API's access-token lifetime short
([`deploy.md`](deploy.md#native-app-bearer-token-configuration)).

Rules that matter to a client:

- **No `Authorization` header** — the session cookie decides, unchanged.
- **An `Authorization` header is never ignored.** Anything other than exactly one
  well-formed `Bearer <token>` (another scheme, empty token, repeated header), or a
  token that fails any check above, is `401 unauthenticated` with
  `WWW-Authenticate: Bearer error="invalid_token"` and the generic message
  `invalid bearer token` — **even if a valid session cookie is also sent**. It
  never falls back to the cookie, and `GET /api/v1/auth/session` answers `401`
  rather than `authenticated: false`. On `401` a native client should refresh its
  token (or sign in again).
- **Bearer requests are cookie-free.** The session is neither read nor written,
  so no `Set-Cookie` is ever returned and there is no CSRF surface (a browser
  never attaches a bearer header on its own).
- **Bearer auth is off unless `OIDC_API_AUDIENCE` is set.** Unset, every bearer
  request is `401`.
- `503 service_unavailable` (`identity provider unavailable`) when the provider's
  discovery, JWKS or userinfo endpoint cannot be reached.

## Request access (`/api/v1/access-requests`, [access-requests.md](access-requests.md))

`POST /api/v1/access-requests` — the one write that needs no sign-in. It reads
no session or token.

```json
{ "email": "visitor@example.test", "website": "" }
```

- `email`: trimmed and lowercased, at most 320 characters, shaped like
  `local@domain.tld`; otherwise `422 validation_error`.
- `website`: a hidden form field. When it is filled in, the request is answered
  but not stored.
- `202 {"requested": true}` for a new, repeated or trapped request, so the
  answer never says whether the email already asked or has an account. One row
  per address.
- `429 rate_limited` once `ACCESS_REQUESTS_PER_HOUR` (default 100) requests
  were stored in the last hour, across everyone.

## Paths (`/api/v1`, AL-050, TDD §6)

Session-cookie protected (`401` via the shared envelope when anonymous). All
addressing is by UUID; another learner's path reads as `404` (never `403` — its
existence is not disclosed). Generation is **trigger + poll** (§5.4/D5): `POST`
routes return `202` immediately and the client polls `GET /paths/{id}` until the
status resolves. Nothing blocks on a model call.

`GET /api/v1/paths` also returns **`resume_path_id`**, always present and
nullable: the UUID of the first path in the returned order with a non-null
`next_lesson`, or `null` for an empty/exhausted list. The pure
`domains.progression.resume_path` rule owns this selection for home and Reminder;
clients look up that ID rather than choosing a path themselves. Existing clients
can ignore this additive field. A new web client against an older server that
omits the field shows no Continue card (the path list still works); deploy the
server first to preserve that affordance during a mixed-version rollout.

| Method | Path | Body | Success | Notes |
| ------ | ---- | ---- | ------- | ----- |
| `POST` | `/api/v1/paths` | `{topic, level, guidance?, teaching_style?, model_outline?, model_lesson?}` | `202 {id}` | Creates the path and triggers its outline. Rate-limited (`429 rate_limited` at the daily cap; admins exempt). `topic` is stripped and bounded to 1–500 chars; a violation or an out-of-enum `level` is `422 validation_error`. `guidance` is the learner's optional free text steering the outline's shape (CONTEXT.md: *Guidance*) — stripped, 1–4000 chars, blank/omitted means none; it is **persisted on the path row** alongside `topic` and read into the outline prompt, so the DB-driven resume/reconcile (§5.4/D6) re-runs the outline with it. There is no route to change it after creation. `teaching_style` is the optional **Teaching style** (CONTEXT.md) — stripped, 1–2000 chars, omitted means none — persisted on the row and read by lesson generation only; `PUT /paths/{id}/teaching-style` changes it later. `model_outline`/`model_lesson` are the **admin model-picker** overrides (AL-052, §5.3/D14) — optional bare OpenRouter ids the picker sends, selected from `MODEL_ALLOWLIST`. Enforced **before** the rate-limit and billed work: an override from a **non-admin** is `403 forbidden`; an override outside `MODEL_ALLOWLIST` is `422 validation_error`. Omitted (the common case) uses the configured slot. The validated choice is **persisted on the path row**, so the DB-driven resume/reconcile (§5.4/D6) re-generates with the chosen model, not the default. |
| `GET` | `/api/v1/paths` | — | `200 {paths: [...]}` | "Your paths" switcher, **most recently worked first**. Each row: `{id, topic, title, level, status, progress, last_activity_at, next_lesson}`. **`status` is the effective status** (a stale `generating` reads as `failed`), matching the detail poll. `title` is the display label (CONTEXT.md: *Path title*) and is **always populated** — the server applies the topic fallback (see below), so the client never respells it. **Ordering** is `last_activity_at` desc with **nulls last**, `created_at` desc as tiebreak: the path worked most recently leads, never-worked paths follow (newest idea first among them). `last_activity_at` is the path's most recent lesson completion, `null` for a path never worked. `next_lesson` is where *continue* resumes — `{id, title, position_in_path}` for the path's **available** lesson (`domains/progression`: the first incomplete one in `position_in_path` order), or `null` when there is nothing left to do (a complete path) and when no outline has landed yet (`pending`/`generating`/`refused`/`failed`). |
| `GET` | `/api/v1/paths/{id}` | — | `200` | Poll target. Body: `{id, topic, title, guidance, teaching_style, level, status, refusal_message, progress, units:[{..., lessons:[{..., generation_state, unlock_state}]}]}`. `status` is effective; `refusal_message` is non-null **only** when `status == refused`. Each lesson carries its effective `generation_state` and derived `unlock_state` (the two orthogonal axes). `title` is always populated (topic fallback applied server-side); `guidance` is the learner's free text from creation, or `null` when none was given — display-only here. `teaching_style` is the path's current Teaching style, or `null`. The poll is itself a trigger: it spawns the idempotent resume, so a chain lost to a crash self-heals within one poll. |
| `PATCH` | `/api/v1/paths/{id}` | `{title}` | `200` | Renames the path's display label (CONTEXT.md: *Path title*). `title` is stripped and bounded to 1–200 chars (the only field on the body); a violation is `422 validation_error`. Display only — `topic` (the generation input) is never touched, and the rename itself writes only `title`, nothing regenerates because of it. Safe at **any** path status (`pending`/`generating`/`ready`/`failed`/`refused`). Returns the same `PathDetailResponse` shape `GET /paths/{id}` does, built through the **same read seam** — so, like `GET`, this route is itself a poll-as-trigger: it can spawn the idempotent resume (including billable lesson generation to fill the prefetch window) if the path has work to resume. Unrated-limited, same as `GET`. |
| `PUT` | `/api/v1/paths/{id}/teaching-style` | `{teaching_style}` | `200` | Replace or clear the path's **Teaching style** (CONTEXT.md). `teaching_style` is required: a string (stripped, 1–2000 chars) replaces it, `null` clears it; a blank string or a missing key is `422 validation_error`. **Forward-only**: nothing is reset or regenerated. Lesson generation reads the value when each lesson runs, so lessons generated after this call use it and lessons already written, including prefetched ones, keep theirs. Safe at any path status. Body is the same `PathDetailResponse` `GET /paths/{id}` returns, built through the **same read seam** — so, like `GET` and `PATCH`, this route is itself a poll-as-trigger: it can spawn the idempotent resume (including billable lesson generation to fill the prefetch window) if the path has work to resume. Those lessons are generated with the new style. Not rate-limited, same as `GET`. Another learner's path is `404`. |
| `POST` | `/api/v1/paths/import` | `{topic, level, title?, teaching_style?, units: [{title, summary?, lessons: [{title, read_passage, quick_check: {stem, options, correct_index, explanation, grading_key: {points, misconceptions}}}]}]}` | `201 {id}` | Stores a fully written path, `ready`, every lesson `generated`; no model is called. Content passes generation's validators (`422` naming the first broken rule and where; nothing stored). Unknown fields are `422`. No Visuals. Counts against `RATE_LIMIT_PATHS_PER_DAY` (`429`). See [mcp.md](mcp.md#importing-a-written-path). |
| `POST` | `/api/v1/paths/{id}/retry` | — | `202 {id}` | Retry a `failed` outline. Rate-limited by its own daily cap (`check_outline_generation`, reusing `RATE_LIMIT_PATHS_PER_DAY`; admins exempt) → `429 rate_limited` at the cap. **A retry on a terminal path (`ready`/`refused`) or a freshly `generating` one still returns `202` but is a silent no-op** — the claim matches nothing, so nothing is re-run (a refusal is terminal; the learner starts a new topic, §5.5). |
| `DELETE` | `/api/v1/paths/{id}` | — | `204` | Hard-delete; `ON DELETE CASCADE` tears down units, lessons, quick checks, and attempts. Not undoable (UI confirms); doubles as reset. |

**Linked Material** (docs/tdds/linked-material.md, behind the `material`
flag). `POST /api/v1/paths` also accepts `material` (up to 5 items of
`{kind, url?, title?, text?}`) and `material_mode` (`teach` or `start`), which
are sent together or not at all (`422` otherwise). `kind` is `article` or `docs`
for a link (`url` required, no `text`; `docs` also reads up to 30 pages under
the link) and `text` or `ai_summary` for a paste (`text` required, at most
200,000 characters). `kind` `arxiv` is a research paper
(docs/tdds/papers-material.md): `url` must be an `arxiv.org` `/abs/`, `/pdf/` or
`/html/` paper link, and Aleph reads arXiv's own HTML version of the paper,
keeping its equations as LaTeX. The route reads the Material **before**
creating the path:

- `403 forbidden` when the `material` flag is off for the caller.
- `422 validation_error` with `details: {reason: "material_unreadable", items:
  [{index, reason}]}` when any item cannot be read, where `reason` is
  `unreadable`, `empty` (a paywall or a page with almost no text),
  `paste_transcript` (a video or podcast link; paste the transcript), or
  `too_large` (more than 400,000 characters across the path, or 150,000 in
  one paper), or `no_html` (arXiv has no HTML version of the paper). No path
  is created.
- `503 service_unavailable` when the reader (Exa or arXiv) is down.

On success the snapshot is stored with the path in one transaction.
`PathDetailResponse` gains `material_mode` (or `null`) and `materials:
[{kind, title, url}]`; the stored text is never returned.

**Optional web search.** `POST /api/v1/paths` also accepts `search_outline`
and `search_lessons`, independent Booleans defaulting to `false`. Both are
persisted on the path and returned as Booleans in `PathDetailResponse` (including
GET, PATCH, Teaching style, and shaping responses). They are fixed at creation;
no update endpoint changes them. Existing paths default to no search.

Each enabled stage performs one Exa query before its existing generation call:
topic/Level/Guidance for the outline, topic/unit/lesson/Level plus any Revision
instruction for a lesson. Retrieval retains at most four non-empty, URL-deduped
documents with a combined 24,000-character text budget. Undated references are
allowed, unlike Brief Sources. Search and the model share the existing generation
timeout. Disabled stages do not contact Exa. Opt-in works without a feature flag
and is available to every learner. `EXA_API_KEY` is required only when search is
enabled; startup still succeeds without it. Search outages (including a missing
key) fail generation retryably rather than silently falling back. A successful
search with no useful documents allows ordinary generation. There are no new
citations, Sources fields, or changes to already-written content. Topic, Level,
Guidance (outline search), and any Revision instruction (lesson search) may be
sent to Exa when the corresponding setting is enabled.

**Path title vs. Topic (CONTEXT.md).** `topic` is the generation input: it is
frozen once a path exists (there is no route that writes it after `POST /paths`)
because the outline, and every lesson/tutor prompt since, were generated from
that exact string. `title` is the learner-editable **display** label — it
defaults to (falls back to) the topic until the learner renames it via `PATCH`,
and is deliberately never itself a generation input: no agent prompt reads it.
The rename write itself is display-only and triggers no regeneration — but the
response is built through the same read seam `GET /paths/{id}` uses, so, like
`GET`, a `PATCH` can trigger the poll-as-trigger resume (§5.4/D5) if the path
has generation work outstanding.

**Rate limits (TDD §10).** `POST /paths` and `POST /paths/{id}/retry` both count
against the daily paths cap (`RATE_LIMIT_PATHS_PER_DAY`, default 10): create
counts rows by `created_at`; retry counts paths with an outline attempt today
(by the re-stamped `generation_started_at`), bounding cross-path retry storms.
Same-path retry loops are bounded only by claim serialization + client patience
(accepted for MVP — see `services/rate_limit.py`). Admins (email domain in
`ADMIN_EMAIL_DOMAINS`) are exempt.

**Admin model picker (TDD §5.3/D14).** Admins may A/B models on real paths
without redeploying by pinning the outline/lesson model per-path on `POST /paths`
(`model_outline`/`model_lesson`). The selectable ids are `MODEL_ALLOWLIST`, which
`GET /api/v1/auth/session` exposes to admins (`user.model_allowlist`; `[]` for
everyone else) — the frontend renders the picker from that list. Enforcement is
server-side and does not trust the hidden picker: a non-admin override is `403`,
an off-allowlist id is `422`. The chosen id lives on the path row so pollers and
the reconciler route it too; the actual model used is on each Pydantic AI span
(`gen_ai.request.model`), so Logfire cost data already groups by model.

## Lessons (`/api/v1`, AL-051, TDD §6)

Session-cookie protected (`401` via the shared envelope when anonymous). Address
by UUID; a lesson on another learner's path reads/acts as `404` (existence not
disclosed). Same **trigger + poll** model: `POST /lessons/{id}/generate` returns
`202` and the client polls `GET /lessons/{id}` until `generation_state` resolves.
`attempt` and `complete` are synchronous state changes (not generation triggers).

| Method | Path | Body | Success | Notes |
| ------ | ---- | ---- | ------- | ----- |
| `GET` | `/api/v1/lessons/{id}` | — | `200` | Poll target. Body below. The poll is itself a trigger: it spawns the idempotent resume **and** refills the prefetch window, so *viewing* a lesson advances prefetch (§5.4). `generation_state` is effective (a stale `generating` reads as `failed`); `unlock_state` is derived (`locked`/`available`/`complete`). |
| `POST` | `/api/v1/lessons/{id}/generate` | — | `202 {id}` | Ensure/retry this lesson's generation (also refills the prefetch window). Rate-limited by the daily lesson cap (`check_lesson_generation`, `RATE_LIMIT_LESSON_GENERATIONS_PER_DAY`, default 100; admins exempt) → `429 rate_limited` at the cap. Note this cap (100) is now **below** `MAX_LESSONS_PER_PATH` (200): a learner working through a maximal path spans more than one day of lesson-generation quota — accepted, not a bug (the cap bounds daily spend, not path completion speed). Chain-head gated (§5.2/§5.5): it *ensures* a reached `ungenerated` lesson and *retries* a `failed` one only when all predecessors are `generated`; a trigger on a `generated` or non-chain-head lesson still returns `202` but only advances the window. |
| `POST` | `/api/v1/lessons/{id}/attempt` | `{selected_index, reasoning?}` | `200` | Record the Attempt (first-wins) and grade it server-side. Gates on *not locked*, **not** available-only: **locked → `403`**, but a **complete** lesson stays attemptable (a learner may complete a lesson and still answer its Quick check — completion is orthogonal to the Attempt). An ungenerated lesson (no Quick check yet) → `409 conflict`. Returns `AttemptResult` (below) — the reveal boundary. A second submit never overwrites the first: the response is the first Attempt's Outcome, re-derived from its stored index (the `attempts.is_correct` column is a metrics cache, never trusted — AL-012). `reasoning` (≤ 1000 chars) is stored only with the first Attempt and only when `quick_check.asks_reasoning`; it is graded inside this request, after the Attempt commits. |
| `POST` | `/api/v1/lessons/{id}/reasoning/follow-up` | `{answer}` | `200` | Answer the reasoning grader's one follow-up question (≤ 1000 chars); returns `AttemptResult`. `404` when the `explain_checks` flag is off for this learner; locked → `403`; `409` when there is nothing to answer (no Attempt, no Reasoning, or no follow-up asked). Only the first answer is kept; a repeat returns the same result. |
| `POST` | `/api/v1/lessons/{id}/complete` | — | `200 {id, unlock_state, path_completion, milestones}` | Mark complete (non-gating; orthogonal to the Quick-check Outcome). Optional `tz_offset_minutes` query uses the client's `getTimezoneOffset()` convention, -900…900, default 0 for older clients; invalid offsets → `422`. Only the **available** lesson may be completed (AL-012): **locked → `403`**; already-**complete → idempotent `200`** no-op (no re-stamp, empty milestones). On success the prefetch window advances after commit. `path_completion` is non-null when the path has no incomplete lesson left; `milestones` contains only newly earned recognition — see below. |

**`GET /api/v1/lessons/{id}` body.**

```json
{
  "id": "uuid", "path_id": "uuid", "title": "…",
  "position_in_path": 1, "position_in_unit": 1,
  "generation_state": "ungenerated|generating|generated|failed",
  "unlock_state": "locked|available|complete",
  "read_passage": "…str… | null",
  "quick_check": { "stem": "…", "options": ["…", "…", "…"],
                   "asks_reasoning": false } | null,
  "attempt": { "selected_index": 0, "outcome": "correct|incorrect",
               "correct_index": 2, "explanation": "…",
               "reasoning": { … } | null } | null,
  "generation_error": "generic message | null",
  "visuals": [
    { "id": "uuid", "kind": "interactive", "title": "…", "alt": "…",
      "source": "…HTML body…", "kit_version": 1 }
  ]
}
```

- `read_passage` / `quick_check` are non-null **only** when `generation_state ==
  generated`; `visuals` is `[]` otherwise (and for most generated lessons). `generation_error` is non-null **only** when `generation_state ==
  failed` (a generic, learner-safe message — never raw provider text).
- **`read_passage` is GitHub-Flavored Markdown**, served as source and rendered
  at the edge (`web/frontend/src/components/markdown.tsx`). The agent is
  prompted for a bounded subset — headings (`##`/`###`), lists, emphasis, inline
  code, fenced code blocks, GFM tables, blockquotes — and no raw HTML or images.
  A client that renders it must treat it as untrusted model output: no raw-HTML
  plugin, and dangerous URL protocols stripped. `explanation` (inside `attempt`)
  may carry **inline** Markdown only. The Quick check's `stem` and `options` are
  plain text.
- **A ` ```mermaid ` fence is a diagram**, at most one per lesson. The renderer
  (`components/mermaid.tsx`) loads mermaid lazily, draws at
  `securityLevel: "strict"`, and falls back to showing the chart source as a code
  block when it doesn't parse — model-written mermaid is often subtly invalid, so
  a client that renders diagrams needs that fallback. The prompt also requires the
  surrounding prose to explain the diagram, so a client that renders it as plain
  source loses nothing but the picture.
- **A ` ```visual <id> ` fence places an interactive Visual**, at most one per
  lesson. The fence is empty and its info string is exactly `visual` plus the
  UUID of an entry in `visuals`; ids are always UUIDs (the agent's placeholder
  ref is rewritten at persist). `source` is untrusted, agent-written HTML. A
  client must never insert it into its own document: the web client wraps it
  in kit `kit_version` (a no-network CSP, the Nocturne tokens, and `window.kit`)
  and runs it in `<iframe sandbox="allow-scripts" srcdoc=…>` with **no**
  `allow-same-origin`, accepting only `{type:"status"}` / `{type:"height"}`
  messages from that frame. On a reported error, or no `ok` status within ~3 s,
  it shows `alt` as plain text instead. A fence naming no listed visual renders
  nothing. See [lesson-visuals TDD](tdds/lesson-visuals.md).
- **Answer-hiding (W6, TDD §6).** `quick_check` carries **only** `stem` +
  `options` — never the keyed answer. `correct_index` and `explanation` live
  **only** inside `attempt`, which is `null` until the learner records an
  Attempt. So a pre-Attempt payload contains no correct answer anywhere; grading
  is server-side. The **Grading key** follows the same rule: `asks_reasoning`
  says only whether a Reasoning is asked for, and the key's points appear only
  inside `attempt.reasoning`.

**`POST /api/v1/lessons/{id}/attempt` response (`AttemptResult`).**

```json
{ "selected_index": 0, "outcome": "correct|incorrect",
  "correct_index": 2, "explanation": "…" }
```

`selected_index` is the recorded (first-wins) Attempt's index; `outcome` is
re-derived deterministically from it (`domains/grading`). An incorrect Attempt
still reveals `correct_index` + `explanation` (formative, non-gating).

`reasoning` is `null` unless the Attempt carried a **Reasoning**:

```json
{ "text": "…", "state": "grading|graded|failed",
  "grade": "solid|partial|missing" | null, "feedback": "…" | null,
  "key_points": ["…", "…"], "covered_points": [0],
  "misconceptions_shown": ["…"],
  "follow_up": { "question": "…", "answer": "…" | null,
                 "state": "grading|graded|failed" | null,
                 "grade": "solid|partial|missing" | null,
                 "feedback": "…" | null } | null }
```

A model grader reports which `key_points` the reasoning makes and which of the
key's misconceptions it shows; `grade` is derived by the app from that
(`domains/grading.grade_reasoning`): `solid` needs every point, no
misconception, and a correct Outcome; `missing` means no point. `failed` means
the grader errored or timed out (or a row was left ungraded for over two
minutes); `key_points` are shown in every state. `follow_up` is present when a
graded, non-solid Reasoning got one follow-up question. Formative only: it does
not change `outcome`, progress, metrics or the Learning summary.

**`POST /api/v1/lessons/{id}/complete` response (`path_completion`).**

```json
{ "id": "…", "unlock_state": "complete",
  "path_completion": { "lesson_count": 24,
                       "first_completed_at": "2026-08-02T09:14:11Z",
                       "completed_at": "2026-08-13T21:31:02Z" },
  "milestones": [] }
```

`path_completion` is `null` on every completion that leaves a lesson
outstanding, and an object when **every** lesson on the path is complete — its
presence *is* the "was that the last one?" answer, so there is no boolean beside
it. It is a fact about the path **after** this call, not about what this call
changed, which makes it idempotent alongside `unlock_state`: re-completing the
final lesson answers the same way rather than only for the request that
performed the transition. (Contrast the `path_completed` product event, which
fires exactly once, from the narrower `path_now_complete` the repository derives
under the path lock.)

**Milestones are transitions, not replayable facts.** `milestones` is an array
of `{metric: "daily_streak" | "active_days", days: 100 | 500 | 1000}`. It may
contain both metrics from one completion; clients compose them into one moment.
Only a newly completed lesson on a newly qualifying local day can earn one.
Attempts, Brief reads, GETs, retries and further completions on the same day do
not re-award recognition. A per-learner advisory transaction lock before reading
completion dates serializes cross-path completions; the existing guarded lesson
update makes retries no-ops. No acknowledgment endpoint or pending queue is added:
a lost successful response may lose its celebration, but a retry never duplicates
it.

Both metrics derive entirely from retained lesson completion dates under the
request's timezone offset, matching the existing progress API. Total Active days
is the distinct count; Daily streak is the consecutive run. Rebuilding a broken
streak may celebrate its threshold again. Deleting a path can reduce both counts,
and a subsequent recross may celebrate again. No lifetime preservation, once-ever
claim, new table or migration is involved. Path deletion is unchanged, and ordinary
compatible deployment/rollback needs no milestone-specific cutover procedure.

It rides on this response rather than being derived from a refetched
`GET /paths/{id}` because the client's path-complete surface has to render on the
same frame as the tap; inferring it would put a round trip in between, and the
completion card would show the mid-path copy first and then change its mind.

`first_completed_at`/`completed_at` are the two ends of the learner's run at the
path, sent as instants rather than a day count: a **Day** is a calendar day in
the *learner's* local timezone (CONTEXT.md). The client still owns the path-span
arithmetic; the request offset is used server-side for learning-day milestones,
not to change these timestamp fields.

**Known dead-end: completing past a failed head.** Completion gates on the
**unlock** axis only (§6) and is orthogonal to generation, so an *available* but
`failed` (or `ungenerated`) lesson **can** be completed (`200`). Doing so advances
`first_incomplete` past a lesson whose generation never succeeded. Because the
serial prefetch chain **stops at a real `failed` head** (§5.4) and retry only
re-runs the current chain head, the skipped-over lesson and every successor then
stay ungenerated — `POST .../generate` on a successor returns `202` but no-ops
(it is not the chain head, and the head is a real failure the auto-walk will not
burn). This is spec-conformant, not a bug: recovery is to retry the **failed head
itself** (`POST /lessons/{failed-id}/generate`), which re-claims it and, on
success, resumes the chain. A future ticket may make completion refuse (or warn
on) an ungenerated head; today the gating is deliberately generation-agnostic.

## Tutor (`/api/v1`, AL-220/AL-221, Phase 2 TDD §5.4/§6)

Session-cookie protected (`401` via the shared envelope when anonymous). Address
by UUID; another learner's path or message reads/acts as `404` (existence not
disclosed) — Phase 1's conventions verbatim.

**The whole surface is feature-flagged.** Every route below sits behind a
router-level `require_tutor_enabled` dependency: when the `tutor` flag (see
*Feature flags* below) resolves **off** for the caller, the route answers `404`
— for that account the tutor does not exist. `404`, not `403`, for the same
reason ownership failures are: `403` would confirm the feature exists. The gate
runs *after* authentication, so an anonymous request is still `401`. This is
what let Phase 2 merge and deploy dark while admins (`ADMIN_DEFAULT_FLAGS`)
dogfooded it in production; AL-270 launched it by flipping the code default on,
and the gate now only fires for an account with an explicit `off`.

| Method | Path | Body | Success | Notes |
| ------ | ---- | ---- | ------- | ----- |
| `POST` | `/api/v1/paths/{id}/conversation/messages` | `{lesson_id, content, source?, model?}` | `200 text/event-stream` | **Send a turn** and stream the reply (§5.4). `content` ≤ 2000 chars; `source` is `typed` (default) or `suggestion` — a suggestion sends as if typed. `model` is the **admin-only per-message model override**: `403 forbidden` for a non-admin (checked *before* the allowlist, so a non-admin never learns its shape), `422 validation_error` off the shared `MODEL_ALLOWLIST`, resolved per request and **persisted nowhere**. Pre-stream failures are ordinary JSON error envelopes: `401`, `404` (path not the caller's, or the lesson not on this path), `409 conflict` (the lesson has no generated content — lesson scope is empty until a Read passage exists; or a reply is already in flight on this conversation), `422`, `429 rate_limited` (the tutor daily cap, `RATE_LIMIT_TUTOR_MESSAGES_PER_DAY` — **disabled at its default of 0**, so `429` is unreachable on the default configuration; admins are exempt regardless). **SSE starts only once the turn is admitted**, so a `200` means the turn is running, not that it succeeded. |
| `GET` | `/api/v1/lessons/{id}/conversation` | — | `200 {messages: [...]}` | The lesson's whole thread, oldest first. Each message: `{id, role, content, lesson_id, lesson_title, tutor_check, created_at}`. **`200` with an empty list when no conversation exists** (created lazily on the first completed turn). One conversation **per lesson**; other lessons' messages are neither returned nor carried to the model. Unknown or unowned lesson: `404`. Unpaginated. |
| `DELETE` | `/api/v1/lessons/{id}/conversation` | — | `204` | **New conversation**: deletes only this lesson's conversation and its messages. **Idempotent**; other lessons, shaping, progress and content are untouched. Unknown or unowned lesson: `404`. Never refunds quota (the tutor cap defaults to 0). |
| `POST` | `/api/v1/messages/{id}/tutor-check-answer` | `{selected_index}` | `204` | Records the learner's choice into the message's Tutor check as `answered_index`, so a revisit renders the revealed card. Ownership walks message → conversation → path → user (`404` otherwise). A message with **no** Tutor check is `409 conflict`; a `selected_index` outside the stored `options` is `422 validation_error`. Answering twice **overwrites** (a Tutor check is not graded, so there is no first-wins rule to protect). **Creates no Attempt** and changes no lesson, progression, or Attempt-derived metric (PRD §5.5 / W12). |

The former path-level GET/DELETE conversation endpoints are removed. Sending
still names the owned path and a required `lesson_id`; persistence, carried
history (latest 10 turns by default), and in-flight exclusion are lesson-scoped.
Migration `0021_lesson_conversations` discards existing lesson-chat history;
shaping conversations and Change history remain intact. Old clients must reload
the updated web client. Downgrading also discards lesson chats, not shaping.

### The send endpoint's event stream (§5.4)

The response is `text/event-stream` with `Cache-Control: no-store` (and
`X-Accel-Buffering: no`, so a buffering reverse proxy cannot silently turn
progressive rendering back into a blocking reply). Read it with `fetch` +
`ReadableStream` — **not** `EventSource`, which cannot POST or carry a body.

| Event | Data | When |
| ----- | ---- | ---- |
| `delta` | `{text}` | Each streamed fragment of the reply's Markdown. Concatenated in order, the deltas *are* the reply. |
| `tutor_check` | `{stem, options, correct_index, explanation, answered_index}` | The tutor posed a Tutor check (`answered_index` is always `null` here). Emitted mid-stream the moment the posed payload passes the agent's validator — a rejected call delivers nothing. At most one per turn, and it may land before, between or after `delta` frames (the tutor is told to keep writing around it), so a client should attach it to the message rather than to a position in the text. |
| `done` | `{learner_message_id, tutor_message_id}` | Terminal **success**: the turn is persisted. Both ids, because a turn is a unit — the tutor id is what a Tutor-check answer is posted to. |
| `error` | `{code, message}` | Terminal **failure**: nothing is persisted. `code` is `timeout`, `upstream_error` or `internal_error`; `message` is learner-facing copy that never blames the reader's connection. |
| *(comment)* | `: ping` | Every `SSE_HEARTBEAT_SECONDS` (15s) of model silence, so a proxy idle-timeout never kills a healthy stream. Ignore it. |

Exactly one terminal event ends every stream the client is still reading — a
hung provider ends in `error`, never in a dead stream. (A stream the learner
stops is the client aborting the request; nothing terminal is sent, because
there is nobody left to send it to.)

`TUTOR_REPLY_TIMEOUT` (90s) bounds the **model run**, not the wall clock from
`POST`: a reply first takes a permit from the tutor's own semaphore
(`MAX_CONCURRENT_TUTOR_REPLIES`, default 8, deliberately separate from
generation's), and that queue wait is not charged against the budget. Under a
burst a send therefore waits rather than failing — the only pre-stream refusals
are the ones tabulated above — and a slow reply's total time can exceed 90s.
`: ping` comments cover the whole wait, queueing included.

**A turn exists whole or not at all** (TDD D2). The learner message and the tutor
reply are written in one transaction when the reply settles; a failed, timed-out,
stopped or disconnected stream persists **nothing**, and the client discards its
partial text too. Stop is simply aborting the request — there is no stop
endpoint, and no reply state to reconcile afterwards.

**One reply at a time per conversation** (D9). A second send while one is in
flight is `409 conflict` before any stream opens.

**`tutor_check` payload.** On a tutor message that posed one (`null` everywhere
else): `{stem, options, correct_index, explanation, answered_index}`.
`answered_index` is `null` until the check-answer route records one.

**A deliberate asymmetry with the Quick check.** `QuickCheckDTO` hides
`correct_index`/`explanation` until an Attempt exists — Phase 1's answer-hiding
invariant (W6). `TutorCheckDTO` **carries** both on delivery, by design: a Tutor
check is the tutor's own non-scoring question, its feedback is immediate and
client-side, and nothing downstream grades it. The invariant protected is the
*Quick check's* answer, and that protection is behavioural (TDD D7 — prompt
rule, deterministic pre-filter, W13), not a property of this DTO.

## Shaping (`/api/v1`, AL-320, Phase 2B TDD §5.4/§6)

The **shaping rail**'s surface: a second conversation on the same path, about
the path itself rather than about a lesson. Session-cookie protected (`401` via
the shared envelope when anonymous); address by UUID; another learner's path
reads/acts as `404` (existence not disclosed) — Phase 1's conventions verbatim,
and the transport is the tutor's §5.4 stream **plus one named event**.

**The whole surface is feature-flagged.** Every route below sits behind a
router-level `require_shaping_enabled` dependency: when the `shaping` flag (see
*Feature flags* below) resolves **off** for the caller, the route answers `404`
— for that account shaping does not exist. It is a **separate** key from
`tutor`: the two surfaces launch and can be killed independently (the in-lesson
tutor's launch was AL-270, shaping's AL-370). Both are now launched and default
on; shaping spent 2B's build-out dark behind this key while admins dogfooded it —
see [*Launching a flagged phase*](deploy.md#launching-a-flagged-phase-al-270--al-370).

**One shaping thread per path, one tutor thread per lesson.** The routes below
reach only the path's `shaping` conversation. Tutor reads and clears use
`/lessons/{id}/conversation`; neither rail shows the other's turns, and clearing
one leaves the others untouched. The database enforces exact scope uniqueness,
including a single null-lesson shaping conversation per path.
Shaping messages are **path-level**, so they carry no `lesson_id`/`lesson_title`
at all (the column is `NULL`; migration `0006`).

| Method | Path | Body | Success | Notes |
| ------ | ---- | ---- | ------- | ----- |
| `POST` | `/api/v1/paths/{id}/shaping/conversation/messages` | `{content, source?, model?}` | `200 text/event-stream` | **Send a shaping turn** and stream the reply (§5.4). No `lesson_id` — shaping is about the path as a whole. `content` ≤ 2000 chars; `source` is `typed` (default) or `suggestion`. `model` is the **admin-only per-message override** over the app-wide `MODEL_DEFAULT`: `403 forbidden` for a non-admin (checked *before* the allowlist), `422 validation_error` off the shared `MODEL_ALLOWLIST`, resolved per request and **persisted nowhere**. Pre-stream failures are ordinary JSON error envelopes: `401`, `404` (path not the caller's, or the flag is off), **`409 conflict` when the path is not `ready`** (there is no structure to shape yet — PRD §5.1, server-enforced) or when a reply is already in flight on this shaping conversation, `422`, `429 rate_limited` (`RATE_LIMIT_SHAPING_MESSAGES_PER_DAY` — **disabled at its default of 0**, so `429` is unreachable on the default configuration; admins are exempt regardless). **SSE starts only once the turn is admitted.** |
| `GET` | `/api/v1/paths/{id}/shaping/conversation` | — | `200 {messages: [...]}` | The path's whole shaping thread, oldest first. Each message: `{id, role, content, proposal, created_at}` — **no lesson fields**. `proposal` is non-null only on a tutor message that made one, and carries the stored payload plus its **derived** `resolution` (below). **`200` with an empty list when no conversation exists** (created lazily on the first completed turn) — never `404`. Readable on a non-`ready` path: the `ready` rule bounds *sending*. **Unpaginated this phase** (accepted risk, TDD §14). |
| `DELETE` | `/api/v1/paths/{id}/shaping/conversation` | — | `204` | **New conversation** (PRD §5.8): drops the shaping conversation row; `ON DELETE CASCADE` removes its messages. **Idempotent**. Touches no Phase 1 state, and does not touch the in-lesson thread. **The Change history survives it** — `path_changes` hangs off the path and its `message_id` is `ON DELETE SET NULL`, so clearing the thread nulls the reference and keeps every row (an applied Change is real path structure; "new conversation" is not "undo everything"). Never refunds quota (the shaping cap is disabled at its default of 0, so there are no usage rows to refund). |

### The shaping stream (§5.4)

Identical to [the tutor's](#the-send-endpoints-event-stream-54) — same headers,
same `delta` / `done` / `error` frames, same `: ping` heartbeat, same "exactly
one terminal event", same `TUTOR_REPLY_TIMEOUT` semantics — **plus** one event.
Shaping replies also share the tutor's concurrency pool
(`MAX_CONCURRENT_TUTOR_REPLIES`) and its timeout (TDD D11: both are a learner
waiting mid-sentence), while keeping their own one-in-flight lock per
conversation, so a shaping reply and an in-lesson reply can run at once on one
path.

| Event | Data | When |
| ----- | ---- | ---- |
| `proposal` | `{operations, summary}` | The shaper called `propose_path_edit` and the payload passed validation. The data is the **bare validated payload** — no `resolution` (a proposal just made is pending). At most one per turn, emitted the moment the tool call is accepted, so it may land before, between or after `delta` frames: attach it to the message, not to a position in the text. A call the validator rejected delivers nothing. |

**A turn exists whole or not at all.** The learner message and the reply — and
the Proposal payload on the reply's row — are written in one transaction when
the reply settles; a stream that fails, times out, is stopped or disconnects
**before the reply settles** persists nothing. After it settles the turn is
committed, so a client that disconnects between that commit and the `done` frame
finds the whole turn — Proposal included — on its next read of the thread. Either
way there is never half a turn.

**Proposal payload.** `{operations, summary}`, where each operation is exactly
one of two shapes (the closed vocabulary, TDD D1):

- **Addition** — `{insert_at_position, lessons: [{title}], new_unit: {title, summary} | null, rationale, estimated_minutes}`
- **Revision** — `{lesson_id, instruction, new_title | null, rationale}`

Validated server-side by pure predicates shared by the agent's draft-time check and apply: additions land
at or after the learner's first non-engaged position, revisions name an
unengaged lesson on this path, titles are non-empty and distinct, and the whole
proposal stays inside `MAX_LESSONS_PER_PROPOSAL` and `MAX_LESSONS_PER_PATH`.

**Persisting a Proposal is not applying one.** A stored proposal changes no path
structure — no unit, no lesson, no progress — until the learner taps **Apply**
below.

**`resolution` is derived, never stored** (TDD D3). On the conversation read
each proposal reports one of:

| Value | Meaning |
| ----- | ------- |
| `pending` | No change references it and nothing has superseded it — the card still offers **Apply**. |
| `applied` | A live `path_changes` row references it. |
| `undone` | That change was undone. |
| `superseded` | A *later* proposal in the thread was applied and this one no longer validates against live path state. |

**A declined edit is an ordinary turn.** An ask outside the two-shape vocabulary
(remove, reorder, touch engaged work) gets a plain reply saying so and naming
what shaping can do — no `proposal` event, no payload, and **no machine-readable
marker of any kind**. The same is true of a safety refusal. The whole record of
either is the text the learner read.

### Apply, Undo & the Change history (AL-321, TDD §5.6–§5.8)

The write half of the shaping surface, on the same router and behind the same
`shaping` flag. **Apply is the only write path into path structure outside
Phase 1's generation pipeline**, and only from a stored, re-validated Proposal on
an explicit learner tap — never inferred from conversation text.

| Method | Path | Body | Success | Notes |
| ------ | ---- | ---- | ------- | ----- |
| `POST` | `/api/v1/messages/{id}/apply-proposal` | — | `200 {change, path}` | **Apply** the Proposal on a shaping message. Ownership walks message → conversation → path → account; a message that is not the caller's, is not a **shaping** message, or carries no proposal is a plain `404`. The whole payload is **re-validated against live path state** first (below), then applied in **one transaction** under a per-path lock — the path is never half-changed. Added lessons are inserted `ungenerated` and generate through Phase 1's untouched pipeline; a revised lesson is snapshotted, cleared and reset to `ungenerated` with its instruction. `path` is exactly what `GET /paths/{id}` returns, so the rail swaps its ghost rows for real rows in one round trip; requesting it also kicks the prefetch driver. Every refusal is a coded `409` (below). |
| `POST` | `/api/v1/changes/{id}/undo` | — | `204` | **Undo** a Change, restoring the path exactly: added rows deleted, positions unshifted, revised lessons restored byte-identical (passage, Quick check, title, `generated_at`, state `generated`, instruction cleared). `status` becomes `undone` — undo is never a delete. Ownership walks change → path → account (`404` otherwise). **Undo is last-in-first-out**: only the newest *live* Change on a path may be undone, and an older one is `409 not_latest` until the Changes above it are undone first (below). The **engagement re-check is server-side and is the rule**: a Change whose content the learner has met is `409 engaged` and is permanent history. Undo never touches progress. |
| `GET` | `/api/v1/paths/{id}/changes` | — | `200 {changes: [...]}` | The **Change history**, newest first: `{id, summary, kinds, status, applied_at, undone_at}`. Read-only — a record, not a second edit surface — and **undone Changes are included**. `200` with an empty list when nothing has shaped the path, and readable on a non-`ready` path. Scoped by *path*, so it survives **new conversation** (the rows outlive the thread that produced them). |

**A Change is applied when the structure lands, not when generation finishes.**
Added and revised lessons then ride Phase 1's `ungenerated → generating →
generated` states, its retries and its caps, exactly like path creation.

**One Apply is one Change** — the unit of history *and* of undo. A Proposal that
mixes an Addition with a Revision lands as a single row whose `kinds` lists both,
because undoing half of what the learner consented to as one edit would leave the
path in a shape nobody proposed.

**Coded conflicts.** Every refusal is an ordinary `409 conflict` in the shared
envelope, carrying `details.reason` beside a learner-facing `message` so the
proposal card can render the right state and the right affordance. A Proposal
going stale is normal (the learner chats, walks away, starts the target lesson,
comes back and taps), so this is a first-class path, not an error corner.

| `details.reason` | Applies to | Meaning / what the card offers |
| ---------------- | ---------- | ------------------------------ |
| `already_applied` | apply | A live change row already references this proposal. Nothing to do. |
| `already_undone` | apply | This proposal was applied and then undone; ask again to redo it. |
| `not_applied` | undo | The Change is already undone. Idempotent-friendly. |
| `not_latest` | undo | A later live Change was applied on top of this one. **Undo the newest one first** — nothing is wrong with this Change, it is simply not on top of the stack. |
| `path_cap_reached` | apply | The path no longer has room under `MAX_LESSONS_PER_PATH`. Ask again. |
| `insert_position_taken` | apply | The insertion point is now before the learner's first non-engaged position, or past the end of the path. Ask again. |
| `revision_target_engaged` | apply | The revision target has been started since — or is no longer on this path. Ask again. |
| `title_conflict` | apply | A proposed title now collides with one already on the path. Ask again. |
| `positions_shifted` | apply | A Change applied *after* this proposal moved the slot its positions named. The payload is still well formed; it just no longer means what the learner was shown. Ask again. |
| `invalid_proposal` | apply | The payload no longer satisfies the shared predicates for some other reason. Ask again. |
| `target_generating` | apply, undo | A revision target is being written right now (a prefetch holds the claim). **Retryable** — the same tap works in a moment. |
| `engaged` | undo | The learner has started something this Change created or revised, so undo is closed and the Change is permanent history. |

The stale reasons are labels on the **shared** rulebook, never a second one: the
predicates that drafted the proposal decide *whether* it is still valid, and the
reason only names which rule fired. `positions_shifted` is the one apply-time
check that is not a predicate — it asks whether the recorded `insert_at_position`
still names the slot the learner saw, which a payload can fail while remaining
perfectly in bounds. It fires on any structural shift **since the proposal was
made**, at or below the last position the payload names: an Apply *and* an Undo
both move positions, and both count.

**Why undo is LIFO.** A Change stores its inverse as *absolute* positions,
recorded against the path as it stood when that Change was applied. Replaying
them against a path a later Change has since moved is wrong in two ways — it can
collide with the later Change's slot, and (worse, because it is silent) it can
reorder the later Change's lessons around a lesson the learner placed them
against. Nothing in the payload relates the two Changes' coordinate frames, so
the restriction is the correctness boundary rather than a simplification. It
costs nothing PRD §5.5 promises: a Change stays undoable until it is engaged, by
undoing the ones above it in turn.

## Path drafts (`/api/v1`)

Session-cookie protected (`401` via the shared envelope when anonymous). Turns a
learner's **Idea** into a **Path draft** and runs the **Interview** that sharpens
it (CONTEXT.md). Both routes are **synchronous and stateless**: each call runs
the app-wide model once (bounded by the generation timeout), answers with a
proposal, and **stores and creates nothing**. The client resends the idea, the
answers so far and the previous draft on every call. A draft only ever reaches a
path through the learner's own `POST /paths`, after "Use this draft" fills the
New path form and the learner submits it. Each call reads the learner's
**About you**.

| Method | Path | Body | Success | Notes |
| ------ | ---- | ---- | ------- | ----- |
| `POST` | `/api/v1/path-drafts` | `{idea, answers?, previous?}` | `200 {topic, level, guidance, teaching_style}` | A first draft from `idea`, or a redraft when `answers` (and usually `previous`, the draft being sharpened) are sent. `idea` is stripped, 1–1000 chars. `answers` is at most 20 `{question, answer}` pairs (question 1–300 chars, answer 1–500, both stripped), the Interview's questions and the learner's answers as text. `previous` and the response share the draft shape: `topic` (1–500, short in practice), `level` (`new_to_it` \| `some_experience` \| `work_in_it`), `guidance` (newline-separated sentences, 0–4000 chars, `""` for none) and `teaching_style` (0–2000, `""` for none). A violation is `422 validation_error`. |
| `POST` | `/api/v1/path-drafts/questions` | `{idea, draft, answers?}` | `200 {questions: [{prompt, why, options, multi}]}` | One Interview round about `draft`: 2–5 questions, the model decides how many. `why` is one short line on what the answer decides; `options` is 2–4 short strings; `multi` means several options may be picked together. A question already in `answers` is never asked again (the agent retries rather than repeat one). Same bounds as above. |

**Failure.** A provider error, a timeout, or output that never validated is
`502 draft_failed` with a retryable message, never a `200` with an empty draft or
no questions (Constitution §4). Nothing was stored, so a retry is the same
request again.

**Not rate-limited (known follow-up).** Neither route counts against a daily
cap yet, like the tutor's cap shipping at `0`: they are stateless and create
nothing, but each call is a billed model run, so a per-learner cap is the
expected next step.

## Starting points (`/api/v1`)

Session-cookie protected. **Starting point** (docs/prds/starting-point.md): a few
questions on New path, before Build, that show where the learner starts. The
whole router is behind the `starting_point` flag (`404` when off; dark, on for
admins). Neither route creates or changes a path: the result proposes a Level
and Guidance lines that the client copies into the form only on "Use these",
and nothing on a path refers to it. Each check reads the learner's **About you**.

| Method | Path | Body | Success | Notes |
| ------ | ---- | ---- | ------- | ----- |
| `POST` | `/api/v1/starting-points` | `{topic, level, guidance?}` | `201 {id, questions: [{id, concept, stem, options}]}` | One model run writes 4–6 single-select questions: 1–2 on what the Topic assumes, 3–4 on what a path on it teaches first. Options are shuffled; the answer, explanation and Grading key are **not** returned until the answers are in. Bounds as `POST /paths`. `502 starting_point_failed` when no questions could be written (never an empty list); `429 rate_limited` after 10 checks in a UTC day (admins exempt). |
| `POST` | `/api/v1/starting-points/{id}/answers` | `{answers: [{question_id, option_index?, why?}]}` | `200 {level, level_changed, concepts, guidance_lines}` | One answer per question, exactly once (`422` otherwise). `option_index` `null` or omitted is "I don't know yet"; `why` (1–1000 chars) is graded by the Reasoning grader with no follow-up, in parallel. Each concept is `{question_id, concept, tier, standing, chosen_index, correct_index, correct_option, explanation, why, why_checked, feedback}`, where `standing` is `known` (right option **and** a solid Why), `shaky` or `new`. A Why the grader failed on has `why_checked: false` and counts at best as `shaky`. Answers are accepted once: a repeat is `409`. `404` for another learner's check. |

Checks are deleted by the hourly tick 48 hours after creation.

## Account profile (`/api/v1`)

Session-cookie protected; every route reads or writes only the caller's own account.

| Method | Path | Body | Success | Notes |
| ------ | ---- | ---- | ------- | ----- |
| `GET` | `/api/v1/about-you` | — | `200 {about_you}` | The learner's **About you** (CONTEXT.md), or `null`. |
| `PUT` | `/api/v1/about-you` | `{about_you}` | `200 {about_you}` | Required, nullable: a string (stripped, 1–2000 chars) replaces it, `null` clears it. **Forward-only**: nothing regenerates; generation reads it when each outline, lesson, tutor or shaping turn runs. |
| `GET` | `/api/v1/learning-summary` | — | `200` | `{state, facts, summary, written_at, min_lessons_complete}`. `state` is `too_early` \| `none` \| `generating` \| `ready` \| `failed`; a run stalled past `GENERATION_STALE_AFTER` reads as `failed`. `facts` (`lessons_complete`, `paths`, `beats`) is counted on every read. `summary` is the last written `{areas, suggestions}` and survives a failed or in-flight refresh. Behind the `learning_summary` flag (`404` when off). |
| `POST` | `/api/v1/learning-summary` | — | `202` | Trigger + poll: claims the account's summary and starts a run, answering with the `GET` body. A trigger while a run is in flight starts nothing. `409 not_enough_progress` under 3 completed lessons; `429 rate_limited` within 2 minutes of the last write. Flag-gated like `GET`. |

`/new` accepts `topic`, `level`, `guidance` and `teaching_style` search params, and `/beats/new` accepts `topic` and `level`, as editable starting values; the summary's suggestions link there. With any of them, `/new` opens straight on the form; a bare `/new` opens on the idea step (see Path drafts above).

## Progress (`/api/v1`, Phase 5 TDD §5.4/§6)

The Streaks slice's whole API: one read-only route folding the global **Daily
streak**, the 49-day activity strip, and the per-path **Path streak** breakdown
into a single payload (TDD D4) — a `GROUP BY` over `lessons.completed_at`
(TDD D1), nothing stored, nothing written. Session-cookie protected (`401` via
the shared envelope when anonymous); scoped to the caller's own completions by
the query's own `paths.user_id` predicate, so there is no ownership parameter to
get wrong.

**The whole surface is feature-flagged.** The single route sits behind a
router-level `require_streaks_enabled` dependency: when the `streaks` flag (see
*Feature flags* below) resolves **off** for the caller, it answers `404` — for
that account the surface does not exist. It shipped dark, the same playbook
`tutor`/`shaping` used — admins dogfooding it in production while it was off for
everyone else — and is now **launched**: the code default is on, so the gate is
open for every learner and the flag is a kill switch.

| Method | Path | Query | Success | Notes |
| ------ | ---- | ----- | ------- | ----- |
| `GET` | `/api/v1/progress/summary` | `tz_offset_minutes` (optional, default `0`, `-900..900`) | `200 {today, current_streak, best_streak, completed_today, activity, paths}` | The learner's whole streak snapshot. `tz_offset_minutes` is the client's `getTimezoneOffset()` value **verbatim** — minutes to *subtract* from UTC to reach local time, so a zone ahead of UTC sends a negative number. Out of range is `422 validation_error`. |

```jsonc
{
  "today": "2026-08-02",
  "current_streak": 5,
  "best_streak": 12,
  "completed_today": 1,
  "activity": [                       // exactly STREAK_ACTIVITY_WINDOW_DAYS (49)
    { "date": "2026-06-19", "count": 0 },   // entries, oldest first, zero-filled
    { "date": "2026-06-20", "count": 2 }
  ],
  "paths": [                          // paths with at least one completion;
    { "path_id": "…", "current_streak": 3, "best_streak": 7, "completed_today": 1 }
    // absent means zero — a path with no completions is not listed at all
  ]
}
```

**A day is the learner's local calendar day** (PRD §4.1). The server derives it
from `tz_offset_minutes` after pinning `completed_at` to UTC first
(`(completed_at AT TIME ZONE 'UTC') - make_interval(mins => tz_offset_minutes)`,
TDD D3) — casting a `timestamptz` to `date` directly would resolve in whatever
the database session's `TimeZone` happens to be, which nothing in this codebase
sets or asserts, so the UTC pin is what makes the day boundary independent of
server configuration.

**The current streak does not break at midnight** (PRD §4.4): it is the run of
consecutive days ending today, **or yesterday if today has no completion yet**.
`best_streak` is the longest run ever, all-time (not windowed to the 49-day
strip) — it can exceed `current_streak`, and the frontend renders it only when
it does.

**`completed_today`** counts today's completions — globally at the top level,
per path inside `paths` — and is what the client's optimistic bump on a
completion keys off (no round trip needed to move the number in the same
interaction).

**Absent means zero.** A path with no completions produces no row in `paths`
(the `GROUP BY` this endpoint is built on cannot manufacture one), which the
frontend already treats identically to "streak below 2 days, no chip shown."
**Deleting a path erases its completion days from the global streak** — the
accepted cost of storing nothing new for this feature (PRD §4.6): there is no
warning on delete, and the behavior is pinned by a test rather than left to be
discovered.

## Retired flashcard and learner settings APIs (removed)

The flashcard drafting, card-management and review routes (`/api/v1/lessons/{id}/flashcard-drafts…`,
`/api/v1/flashcards…`, `/api/v1/reviews…`) and the learner Settings routes were removed with
flashcards (#216, #217), along with `user.settings` in the session payload. Requests to those
paths get the ordinary not-found behavior. The historical contract is in the
[retired Phase 3 TDD](tdds/phase-3-flashcards.md) and in git history.

## Analyst (`/api/v1`, AL-522, issue #172, Phase 6 TDD §6)

Session-cookie protected (`401` via the shared envelope when anonymous). All
addressing is by UUID; another learner's Beat or Brief reads as `404` (never
`403` — its existence is not disclosed). **The whole surface is
feature-flagged, router-level** (TDD D12): every route below sits behind a
single `analyst` flag gate. On (the code default — Phase 6 is launched), so a
fresh clone and every learner see the surface with no configuration; off →
`404` on every route, before any work. See the
[Feature flags](#feature-flags-admin-apiv1admin-al-203) section's
registered-flags table below.

**Beats** (CONTEXT.md: *Beat* — a standing research assignment). `POST
/beats` both deploys the Beat and claims its first research run in the same
request (PRD §3: "researched immediately, not at the first Anchor day"). It
claims **only the new Beat**, never another Beat owned by the learner. Existing
Beats are researched by the hourly job, not by reads. Research is spawned,
never awaited: the route
returns as soon as the claim (a fast, atomic `UPDATE`) resolves, and the
client polls `GET /beats/{id}` for the Brief.

| Method | Path | Query / Body | Success | Notes |
| ------ | ---- | ------------- | ------- | ----- |
| `POST` | `/api/v1/beats` | `tz_offset_minutes` (optional, default `0`, `-900..900`) + `{topic, level, anchor_weekday, guidance?, model_research?, model_brief?}` | `202` | Deploy an analyst and claim **only its own** first run when capacity allows (`research_state: "researching"`). Exhausted daily research capacity leaves it `"idle"` for a later tick, never `429` for that reason. Rate-limited by the **stock** Beat cap (`MAX_BEATS_PER_LEARNER`, default 3; admins exempt) → `429 rate_limited`. `anchor_weekday` is `0..6` (Monday = 0), otherwise `422 validation_error`. Model overrides remain admin-only (`403 forbidden` for learners, `422 validation_error` off `MODEL_ALLOWLIST`). |
| `GET` | `/api/v1/beats` | `tz_offset_minutes` (optional, default `0`, `-900..900`, retained for compatibility) | `200 {beats: [...]}` | The learner's Beats, newest first, with `unread_count` (unread **published** Briefs only) and `research_state`. Plain research-free read: never claims or retries work. |
| `GET` | `/api/v1/beats/{id}` | `tz_offset_minutes` (optional, default `0`, retained for compatibility) | `200` | Standing orders, research state, and the rail — `entries`, newest first, both kinds, **never locked**. Plain research-free read: never claims or retries work. |
| `DELETE` | `/api/v1/beats/{id}` | — | `204` | Hard-delete; `ON DELETE CASCADE` tears down its Briefs and Sources. This is also how standing orders change (CONTEXT.md: Beat — delete and redeploy; PRD §4.11). Not undoable (UI confirms). No drain. |
| `POST` | `/api/v1/beats/{id}/retry` | `tz_offset_minutes` (optional, default `0`) | `202` | Explicitly retry a `failed` run; the job never retries real failures. Other states (`idle`, `researching`, `refused`) are genuine no-ops, with no claim or billing. The daily research cap raises `429 rate_limited` on a real retry and is rechecked under the same account lock as initial/job claims. The claim is committed before building the response; only the pipeline is spawned. Poll the plain GET for completion. Never drains other Beats. |

```jsonc
// GET /api/v1/beats/{id}
{
  "id": "…",
  "topic": "EU AI regulation",
  "level": "some_experience",
  "guidance": "policy and enforcement, not stock moves",
  "anchor_weekday": 0,                    // Monday, Python's convention
  "cadence": "weekly",                    // constant this slice (PRD §4.11)
  "research_state": "researching",        // idle | researching | failed | refused
  "research_started_at": "2026-08-03T09:14:02Z",
  "refusal_message": null,
  "entries": [                            // newest first, both kinds, one list
    { "id": "…", "kind": "published", "number": 5, "published_on": "2026-08-03",
      "title": "The ambient-documentation backlash arrived", "read_at": null },
    { "id": "…", "kind": "skipped", "number": null, "published_on": "2026-07-27",
      "skip_line": "Nothing material since Brief #4 — the consultation is still open." }
  ]
}
```

**`entries` is one list of both kinds, never two arrays** (D2: a Skipped
period is a rail entry too) — and the two kinds are genuinely different
shapes on the wire, not one flat/nullable row: a published entry carries
`title`/`read_at` and no `skip_line`; a Skipped entry carries `skip_line` (and
`number: null`, present) and no `title`/`read_at` at all. A client cannot
accidentally read a Skipped row's `read_at` because the key is not there.

**Briefs** (CONTEXT.md: *Brief*, *Source*).

| Method | Path | Query / Body | Success | Notes |
| ------ | ---- | ------------- | ------- | ----- |
| `GET` | `/api/v1/briefs/{id}` | — | `200` | A Brief's body Markdown, Sources, and `builds_on`. Ownership walks Brief → Beat → account (`404` for another learner's, never `403`). Also resolves a Skipped entry's id (its rail row links nowhere in the shipped frontend, but the API draws no such line) — `number`/`title`/`body_markdown` are `null` and `sources` is `[]` for one, mirroring D2's own storage `CHECK`. |
| `POST` | `/api/v1/briefs/{id}/read` | `tz_offset_minutes` (optional, default `0`) + `{marker: "opened" \| "sources"}` | `204` | The read ping (D11). `opened`/`sources` are independent, first-write-wins columns (`read_at`/`sources_seen_at`) — idempotent per marker: a repeat ping with the same `marker` never moves its timestamp. An unrecognized `marker` is `422 validation_error` before this body runs. A ping against a Skipped Brief is also a `204` no-op (it has nothing to mark read). `tz_offset_minutes` computes `brief_read`'s `age_days` (§9) against the learner's **local** day — `published_on` is itself a local day (D4a), so comparing it to UTC's *today* could otherwise go negative for a learner east of UTC reading a fresh Brief in their own morning. |

```jsonc
// GET /api/v1/briefs/{id}
{
  "id": "…", "beat_id": "…", "number": 5, "published_on": "2026-08-03",
  "title": "…", "body_markdown": "…",
  "builds_on": { "id": "…", "number": 4, "published_on": "2026-07-27" },
  "sources": [
    { "position": 1, "publisher": "Northlake Health System",
      "title": "Ambient Documentation: 14-Month Post-Deployment Review",
      "published_on": "2026-07-30", "url": "https://example.com/northlake-review" }
  ]
}
```

**`builds_on`** resolves to the highest-numbered **published** Brief strictly
below this one's number (CONTEXT.md: Brief continuity) — derived at read time
(`WHERE number < :n ORDER BY number DESC LIMIT 1`), never a stored edge. It is
`null` on Brief #1 (nothing exists below it) **and** on every Skipped entry
(which has no `number` of its own to search below — never queried at all for
one).

**Scheduled research (Home Screen T8 supersedes the arrival drain).** The hourly
`python -m aleph.jobs.tick` job evaluates cadence in each learner's stored IANA
time zone (UTC when absent). A published or Skipped entry resets the local-day
cadence floor. An idle Beat — its latest **published** Brief remains unread —
does not run; Skipped alone never makes a Beat idle. Once that Brief is read,
the next eligible tick can research again. Long absences produce one report,
not a backlog. GETs never trigger research, even for stale runs.

The job advances through bounded candidate pages, including past not-due, idle
and capped Beats; successful claims are bounded by `JOB_MAX_BEATS_PER_TICK`
(default 100). Generation uses `MAX_CONCURRENT_GENERATIONS`, separate from the
web research pool. The daily UTC research cap (`RATE_LIMIT_BRIEF_RESEARCH_PER_DAY`,
default 5; admins exempt) is checked before each claim. Exhaustion skips work,
never turns a read into `429`. Failed work requires explicit retry; refused work
remains terminal; interrupted stale claims are recovered with the existing
atomic claim and fencing protocol. See [Scheduled machines](deploy.md#scheduled-machines).

**Wire codes (Analyst):** `401 unauthenticated` · `404 not_found` (flag off,
before any work; or an unowned/unknown Beat or Brief) · `422 validation_error`
(a bad `anchor_weekday`, an out-of-range `tz_offset_minutes`, or an
unrecognized read-ping `marker`) · `429 rate_limited` (the **stock** Beat cap
on `POST /beats`, **or** the daily research cap on `POST /beats/{id}/retry`
when it is about to re-claim a real `failed` run — the job's use of the same cap
never surfaces on the wire).

## Public profiles (`/api/v1`, [TDD](tdds/public-profiles.md))

On by default; the `public_profiles` flag is the kill switch. It is resolved
for the **profile's owner**, so a public read of an owner without it is `404`,
and every owner route below is `404` for a caller without it. Nothing is public
until a learner turns their profile on and shares an item; both start off.

### Public reads (`/api/v1/public`, anonymous)

No session is read or renewed: these routes take no auth dependency, and the
response never carries `Set-Cookie`. Every response, including errors, is
`Cache-Control: no-store` and `X-Robots-Tag: noindex`. Each read checks the
**whole chain** in one query: Handle → profile on → item owned by that learner
and Shared → child (a Brief of that Beat; Skipped Briefs never appear). A broken
link anywhere, an unknown Handle, a private profile, an unshared item and a
malformed Handle are all the same `404 not_found`, so the URL never confirms
that something exists. The bodies are dedicated DTOs (`dtos/public.py`) whose
key sets are pinned by `tests/unit/test_public_dtos.py`: no user ids, emails,
ids of unshared items, lesson ids or content, About you, web search settings,
model choices or read state.

| Method | Path | Success | Body |
| ------ | ---- | ------- | ---- |
| `GET` | `/api/v1/public/profiles/{handle}` | `200` | `{display_name, handle, member_since, activity, paths, beats}`. `activity` is `{current_streak, best_streak, activity:[{date, count}]}` (49 days in the owner's time zone, account-wide) or `null` when the owner hides it. `paths`: `[{id, title, level, done, total, current_streak}]`, Shared paths only. `beats`: `[{id, topic, level, cadence, latest_brief_title, brief_count}]`, Shared Beats only. |
| `GET` | `/api/v1/public/profiles/{handle}/paths/{path_id}` | `200` | `{id, owner:{display_name, handle}, title, topic, level, guidance, teaching_style, done, total, units:[{title, lessons:[{title, complete, current}]}]}`. `topic`, `level`, `guidance` and `teaching_style` are the creation inputs a Copy carries; the outline is titles only. |
| `GET` | `/api/v1/public/profiles/{handle}/beats/{beat_id}?cursor=` | `200` | `{id, owner, topic, level, guidance, cadence, briefs:[{id, number, published_on, title, source_count}], next_cursor}`. 20 published Briefs per page, newest first; `cursor` is the previous page's `next_cursor` (a Brief number, `≥ 1`), `null` on the last page. |
| `GET` | `/api/v1/public/profiles/{handle}/beats/{beat_id}/briefs/{brief_id}` | `200` | `{id, beat_id, beat_topic, owner, number, published_on, title, body_markdown, sources:[{position, publisher, title, published_on, url}]}`. Reading it records nothing. The web client renders `body_markdown` without raw HTML or Mermaid, and links a Source only when its URL is `http`/`https`. |

### Owner routes (session cookie)

Writes that publish data check the request's `Origin` (or, without one,
`Referer`) for cookie requests: it must be the request's own origin,
`PUBLIC_BASE_URL`, one of `CSRF_TRUSTED_ORIGINS`, or (outside production) the
Vite dev server's `:5173` origin. A cross-origin or
header-less cookie write is `403 forbidden`; a bearer request skips the check.

| Method | Path | Body | Success | Notes |
| ------ | ---- | ---- | ------- | ----- |
| `GET` | `/api/v1/account/public-profile` | — | `200 {handle, profile_public, profile_show_activity}` | `handle` is `null` until chosen. |
| `PUT` | `/api/v1/account/public-profile` | `{handle, profile_public, profile_show_activity}` | `200` (same shape) | `handle` is lowercased; it can be set once and is **permanent** (CONTEXT.md: *Handle*): sending a different one after that is `409 handle_locked`, sending the same one is a no-op. A malformed or reserved Handle is `422 handle_rejected` with `details.reason` (`too_short` \| `too_long` \| `bad_characters` \| `reserved`); one in use is `409 handle_taken` (including a lost race on the unique index). Turning the profile on without a Handle is `422 handle_required`. Origin-checked. |
| `PUT` | `/api/v1/paths/{id}/shared` | `{shared}` | `200 {shared}` | Show or hide the path on the owner's profile. Another learner's path is `404`. Origin-checked. |
| `PUT` | `/api/v1/beats/{id}/shared` | `{shared}` | `200 {shared}` | The same for a Beat. Origin-checked. |

`GET /paths`, `GET /paths/{id}`, `GET /beats` and `GET /beats/{id}` add
`shared` (Boolean). The details also add `source`: `{display_name, handle,
path_id}` (or `beat_id`) naming the path or Beat a Copy started from, or `null`.

### Copy credit

`POST /api/v1/paths` accepts an optional `source_path_id` and `POST
/api/v1/beats` an optional `source_beat_id`. They are **credit only**: nothing
is read from the source, so the request's own topic, level, guidance and
teaching style are what generate. The id is stored only when the source is
Shared on a public profile whose owner has the flag; otherwise it is dropped
silently and the create succeeds. `source` is resolved on every read through the
same chain, so it turns `null` once the source stops being Shared, and the
foreign key is `ON DELETE SET NULL`.

### Sign-in copy intent

`GET /auth/login?copy=path:<handle>:<uuid>` (or `beat:`) stores a typed intent
in the session, never a URL. A successful callback pops it and redirects to
`/new?from=<handle>/<uuid>` (or `/beats/new?from=…`); a failed callback drops it.
A malformed `copy` is ignored. The client links this from a Shared path or Beat
for a signed-out visitor.

### Closed sign-up

Only a first sign-in whose verified email is in `ALLOWED_EMAILS` or an admin
domain (`ADMIN_EMAIL_DOMAINS`) creates an account
([access-requests.md](access-requests.md)). Any other first sign-in creates
nothing and sets no session: the callback answers `303` to
`/?access=not_approved`, the landing page with the Request access form, and
drops any copy intent or pending MCP authorization. An existing account is
never checked. The same rule refuses a native bearer token for an unknown
account with `403 forbidden`.

### Caching

Every `/api/*` and `/auth/*` response defaults to `Cache-Control: no-store`
(a route may set its own); the session probe is `private, no-store`. Nothing in
front of the app may cache an `/api` response (Constitution §1).

## Feature flags (admin) (`/api/v1/admin`, AL-203)

Flags are **defined in code** (`services/feature_flags.py`); the database stores
only per-user *exceptions*. Resolution order, highest first:

**per-user override > `FEATURE_FLAG_DEFAULTS` > admin default > code default.**

(The module docstring in `services/feature_flags.py` is the authoritative
statement; this section restates it for API readers.) Each step is consulted only
when the one above it is silent — in particular the **admin default applies only
to flags `FEATURE_FLAG_DEFAULTS` does not mention**, so an explicit
`FEATURE_FLAG_DEFAULTS=tutor:off` is a real kill switch that reaches admins too;
an admin who wants to keep dogfooding takes a per-user override, which still wins
over everything.

Keys outside the code registry — a stale `FEATURE_FLAG_DEFAULTS` entry, a row for
a deleted flag — are ignored everywhere, so removing a flag is a pure code change
with no data migration.

Every route below is **admin-only** (email domain in `ADMIN_EMAIL_DOMAINS`;
anonymous → `401`, signed-in non-admin → `403`). Regular learners never call
them: they receive their resolved map on the session probe (below).

| Method | Path | Body | Success | Notes |
| ------ | ---- | ---- | ------- | ----- |
| `GET` | `/api/v1/admin/feature-flags` | — | `200 {flags: [...]}` | Every registered flag, sorted by key: `{key, enabled_default, override_count}`. `enabled_default` is the **global** default (code default with `FEATURE_FLAG_DEFAULTS` applied) — not the admin baseline, which is a property of the reader. `override_count` counts per-user override rows. |
| `PUT` | `/api/v1/admin/feature-flags/{flag_key}/users/{user_id}` | `{enabled}` | `200 {flag_key, user_id, enabled}` | Force the flag on/off for one learner. Upsert: a repeat `PUT` updates in place (never a second row). `404` for an unregistered `flag_key` or an unknown `user_id`. |
| `DELETE` | `/api/v1/admin/feature-flags/{flag_key}/users/{user_id}` | — | `204` | Clear the override so the default applies again. **Idempotent** — clearing an absent override is still `204`. `404` only for an unregistered `flag_key`. |

**Session delivery.** `GET /api/v1/auth/session` carries the signed-in learner's
resolved map as `user.feature_flags` (`{"tutor": false}`), so gating a surface
costs no extra request. The frontend reads it through `useFeatureFlag(key)`
(`lib/feature-flags.ts`), which resolves an unknown or not-yet-loaded key to
**off** — a gate never flashes open before the session lands.

**Registered flags.**

| Key | Code default | Admin default | Purpose |
| --- | ------------ | ------------- | ------- |
| `tutor` | **on** | on (redundantly — the code default already carries it) | The Phase 2 in-lesson tutor — the rail, its API, and its stream. Shipped **dark** at `off` through Phase 2's build-out (epic #82 amendment 1) while admins dogfooded it; **launched at AL-270**, which flipped this code default on. Kill it without a code deploy with `FEATURE_FLAG_DEFAULTS=tutor:off`. |
| `shaping` | **on** | on (redundantly, as above) | Phase 2B shaping — the shaping rail, its API and its stream, and the apply/undo endpoints. Same history on its own key (epic #114, adopted convention 1): dark through 2B's build-out, **launched at AL-370**. Independent of `tutor`, so either can be killed without disturbing the other. |
| `streaks` | **on** | on (redundantly, as above) | Phase 5 streaks — `GET /progress/summary` and everything under it (see [Progress](#progress-apiv1-phase-5-tdd-546)). Same history again on its own key (TDD D7): dark at `off` through the slice's build-out while admins dogfooded it, then **launched** by flipping this code default on, exactly as AL-270/AL-370 did. Kill it with `FEATURE_FLAG_DEFAULTS=streaks:off`. |
| `analyst` | **on** | on (redundantly, as above) | Phase 6 — every route under [Analyst](#analyst-apiv1-al-522-issue-172-phase-6-tdd-6) (Beats, Briefs). Shipped dark at `off` through build-out while admins dogfooded it, then launched by flipping its code default on. Kill it without a code deploy with `FEATURE_FLAG_DEFAULTS=analyst:off`. |
| `public_profiles` | **on** | on (by the code default) | [Public profiles](#public-profiles-apiv1-tdd) — the public reads and the owner routes. Shipped on: nothing is public until a learner opts in. Resolved for the profile's **owner** on public reads. Kill it with `FEATURE_FLAG_DEFAULTS=public_profiles:off`. |

**Operating it.** `FEATURE_FLAG_DEFAULTS` is a comma-separated list of
`key:on` / `key:off` entries (`FEATURE_FLAG_DEFAULTS="tutor:on"`). Malformed and
unknown entries are dropped rather than raising — it is a knob turned under
pressure, and a typo must not keep the app from booting. Per-user overrides still
win over it, so flipping the global default does not disturb anyone holding one;
the admin baseline does **not** — an entry here is the last word for everyone
without an override.
No product events are emitted for admin flag ops (structlog only): these are
operator actions, not learner behaviour, and PRD §5.7's event set is unchanged.

## Model key (`/api/v1/model-key`, [model-keys.md](model-keys.md))

The learner's OpenRouter key, which pays for their model calls while their
`model_keys` flag is on (`404` when off). **Browser session only**: any
`Authorization` header is `403 browser_session_required`. Writes check the
origin. The key is accepted once and never returned.

| Route | Does |
| --- | --- |
| `GET /api/v1/model-key` | `{source, hint, limit_usd, limit_reset}`: `source` is `own`, `provisioned` or `null`; `hint` is the key's last four characters. |
| `PUT /api/v1/model-key` | Body `{key}`. Checks the key with OpenRouter (`GET /api/v1/key`), then stores it encrypted, replacing an own key. Returns the same shape as `GET`. |
| `DELETE /api/v1/model-key` | Removes an own key. Returns the empty shape. |
| `GET /api/v1/model-key/usage` | Spend read live from OpenRouter: `usd_today`, `usd_week`, `usd_month`, `usd_total`, `limit_usd`, `remaining_usd`, `limit_reset`, or `{source: null}` without a key. |

Refusals carry a `reason` in `error.details`: `model_key_invalid` (422, not an
`sk-or-` key), `model_key_rejected` (422, OpenRouter refused it, or it is a
management key), `model_key_provisioned` (409, a provided key can't be changed
here), `model_key_unreadable` (409), `model_key_unavailable` (502, OpenRouter
unreachable) and `model_keys_unconfigured` (503, no `MODEL_KEY_ENCRYPTION_KEY`).

## Report bug (`/api/v1/bug-reports`)

A **Bug report** is a note a learner files about Aleph itself (mirrored from
accanto's TDD 21). Only learners whose verified email is in
`REPORT_BUG_EMAILS` have it; `GET /api/v1/auth/session` returns
`user.report_bug`, and every route below answers `404` to anyone else.
**Browser session only**: any `Authorization` header is
`403 browser_session_required`. Writes check the origin. A learner sees and
changes only their own reports.

| Route | Does |
| --- | --- |
| `GET /api/v1/bug-reports` | The learner's latest 200 reports, newest first. |
| `POST /api/v1/bug-reports` | Body `{kind, note, context}`; `kind` is `bug` (default), `idea` or `fix`; `note` is 1–2000 characters. `201` with the report. A retried `POST` files a second report. |
| `PATCH /api/v1/bug-reports/{id}` | Body `{status}`: `open`, `done` or `wont_do`. Sets `resolved_at` when closed and clears it when reopened. |

A report is `{id, kind, note, context, status, created_at, resolved_at}`.
`context` is an allowlist and any other field is a `422`: `screen` (the route as
a template, such as `/lessons/:id`), `build` (a commit SHA or `dev`),
`viewport {width, height, pixel_ratio}`, `theme`, `user_agent`, `api` (up to 20
recent calls as `{method, path, status, ms, code}` with every identifier or
value in `path` replaced by `:id` or `:value`) and `errors` (up to 10 client
error class names). It never carries page text, Read passages or error
messages. The note stays in the database and is not logged.

## Content MCP server (`/mcp`)

`POST /mcp` is a stateless Model Context Protocol server, and its tools forward
to the `/api/v1` routes above. It accepts only Aleph's own bearer tokens (no
cookie, no OIDC token): an **API key** from Settings, or the access token of a
**connection** an MCP client made through Aleph's OAuth flow. It's gated by the
`mcp` feature flag (on for every learner by default, `404` when off). API keys and
connections are listed at `GET /api/v1/api-keys` (`{keys, connections}`),
created at `POST /api/v1/api-keys` and revoked or disconnected at
`DELETE /api/v1/api-keys/{id}`, from a browser session only. A connection
token works only through `/mcp`; a hand-made API key also authenticates
`/api/v1` directly (see Authentication). Aleph is the OAuth authorization server:
`/.well-known/oauth-protected-resource` (also at `…/mcp`),
`/.well-known/oauth-authorization-server`, `GET /oauth/authorize`,
`POST /oauth/token`, and the consent routes `GET`/`POST /api/v1/oauth/consent`
behind the web client's `/connect` page. See [mcp.md](mcp.md)
for the tools, the Markdown export and its answer-hiding rule.
