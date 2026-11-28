# TDD: Starting point

**PRD:** [starting-point](../prds/starting-point.md). Builds on
[Linked Material](linked-material.md) and Reasoning grading
(`agents/reasoning_grader.py`, `domains/grading.py`). Vocabulary:
[CONTEXT.md](../CONTEXT.md), plus the proposed terms below.

## Proposed vocabulary (added to CONTEXT.md when built)

| Term | Meaning |
| --- | --- |
| **Material draft** | Material read before a path exists: the account's items and their sections, in state *reading*, *ready* or *failed*, which expire after 24 hours. Build turns it into the path's **Material snapshot** and uses it up. Nothing is generated from it except a Starting point. |
| **Starting point** | A few multiple-choice questions on a path's Topic, and on its Material draft when there is one, asked on New path before Build, each with an optional own-words Why graded like a **Reasoning**. Not a **Quick check** (no lesson, no Attempt, no progress) and not an **Interview** (answers are right or wrong). The UI says "Check what you know", never "quiz". Distinct from **Level**, the self-assessed starting point it proposes a value for. |
| **Starting point result** | What a Starting point's answers support: each concept *known*, *shaky* or *new*, a proposed **Level**, Guidance lines, a Material mode change (with Material only), and the gaps. A proposal for the New path form, applied only by the learner's "Use these". |
| **Suggested Material** | Links Aleph finds for a Starting point result's gaps. Adding one reads it into the Material draft like any link. |

## Status

**S1 built** (Starting point on a Topic alone), behind the dark
`starting_point` flag, as migration `0031_starting_points`. Material drafts
(S2), checks on Material (S3) and suggested Material (S4) are not built. S1 as
built differs from the plan in two small ways: the Guidance lines are appended
by the client (`lib/starting-point.ts`), not the domain rule, and the result
carries the Level and Guidance lines only.

## Decided with Matt (2026-11-28)

- Offered on a Topic alone as well as with Material (D3a), and the Topic-only
  check ships first.
- Named **Starting point**; the button says "Check what you know".
- *Known* needs the right option and a solid Why (D6).
- The result is discarded at Build: nothing is stored on the path, the tutor and
  the Learning summary never see it (D3a, D7).
- The result steers the outline only through Guidance lines at first; a
  structured outline block waits for real paths that still re-teach (D7).

## Flow

```
New path form ── (with Material) Read my Material ──▶ POST /material-drafts   (reading → ready | failed)
      │
      └── Check what you know ──▶ POST /starting-points {topic, level, guidance, material_draft_id?, material_mode?} → questions
                                  POST /starting-points/{id}/answers      → result
                                  POST /starting-points/{id}/suggestions  → links
            Add a suggestion ──▶ POST /material-drafts/{id}/items, or POST /material-drafts with that one link (Topic only)
   Use these (client fills form)
                         Build ──▶ POST /paths {material_draft_id?, material_mode?, level, guidance, …}
```

A Starting point runs on a Topic alone or on a Topic plus a ready Material
draft. Everything below that says "with Material" applies only to the second.

## Decisions

- **D1. A Material draft replaces Linked Material's read at create.** With Material,
  the check has to run after the Material is read and before the outline exists, so reading
  moves out of `POST /paths`. This supersedes
  [Linked Material D1](linked-material.md#decisions) ("no draft state") for
  clients that use drafts. `POST /material-drafts` takes today's `material` list
  and runs today's `read_snapshot`. It answers `201` with the draft
  (`ready`), or `422` with today's per-item reasons, in which case nothing is
  stored. `POST /paths` gains `material_draft_id`, which is exclusive with
  `material`. In the path's create transaction it claims the draft
  by locking it (`SELECT … FOR UPDATE WHERE id = … AND account_id = … AND
  state = 'ready' AND consumed_at IS NULL AND expires_at > now()`), so a
  draft still `reading` or `failed` cannot be built. In the same transaction it
  writes the `materials`/`material_sections` rows from it, then sets
  `consumed_at` and clears `items` (D3). A used, expired or foreign draft
  is `404`, so a double-submitted Build cannot create two paths from one draft
  (Constitution §3). The old `material` field stays until the client no longer
  sends it.
- **D2. Compatible with papers.** The draft has a `state` column from the start.
  Links and pastes are read inside the request, so they are `ready` at once. The
  [papers design](https://ampcode.com/threads/T-01a21d61-597b-77c9-baef-909e8fc0576e)
  can write a `reading` draft, extract off-request, and let the client poll
  `GET /material-drafts/{id}` (trigger + poll), with stale `reading` rows reading
  as `failed`. The Starting point needs only `state = ready` and numbered
  sections, so it reads paper sections unchanged and does no PDF work.
  Equations in a paper's sections reach question text as written; rendering them
  belongs to the papers design. The papers design adds two things:
  - **Per-item state:** each item in `item_states` (D3) carries `state` and a `reason`
    (today's `MaterialFailure` codes plus `too_many_pages`, `encrypted` and
    `no_text_layer`). The draft is `ready` when every item is ready and
    `failed` when any item failed.
  - **PDF upload:** a `multipart/form-data` form of `POST /material-drafts`.

  Links and pastes still fail synchronously with `422` and store nothing. An
  item a suggestion adds (D9) is read in the request, so it is stored `ready`.
  A paper's optional per-item `digest` (core concepts with section ids, and the
  prerequisites it assumes) may later seed the prerequisite questions (D4). The
  first slice doesn't read it.
- **D3. Storage.** One table, `material_drafts(id, account_id → users CASCADE,
  state, item_states jsonb, items jsonb NULL, created_at, expires_at,
  consumed_at NULL)`.
  - `items` is the read snapshot (titles, urls, kinds, and sections with their
    text, at most 400,000 characters as today). Drafts are short-lived, so
    jsonb beats a second pair of section tables.
  - `item_states` is small: one `{title, kind, url, sections, state, reason}`
    per item, where `sections` is a count. The poll,
    `GET /material-drafts/{id}`, selects only `state` and `item_states`. A
    jsonb projection of `items` would still read and decompress the whole
    TOASTed value, so per-item state gets its own column, written in the same
    update as `items`.
  - Using or expiring a draft sets `items` to `NULL` at once:
    Build does it in its claim, and the hourly `aleph.jobs.tick` sweep does it
    for expired drafts. This frees the large values right away. A write that
    finishes late, such as a paper's extraction, applies only while its item
    is `reading`, `consumed_at` is null and `expires_at > now()`, so it cannot
    refill a cleared draft.
  - The tick deletes the remaining slim row 48 hours after creation. Deleting
    it at Build would undercount the daily cap, which counts rows created
    today (D11).

  The migration belongs to the Space.
- **D3a. A Starting point is its own row, with or without Material.** A check
  on a Topic alone has no draft to live on, so checks get their own table:
  `starting_points(id, account_id → users CASCADE, material_draft_id →
  material_drafts SET NULL NULL, topic, level, material_mode NULL, questions
  jsonb, result jsonb NULL, created_at)`. `POST /starting-points` creates
  one per tap and writes its questions. With `material_draft_id` it requires a
  `ready` draft the account owns, else `404`. `questions` holds the keys and
  the shuffled order; `result` holds the result. Nothing reads a check after
  Build (D7), no path references one, and the tick deletes rows 48 hours after
  creation.
- **D4. Questions come from one agent run.** `agents/starting_point.py` (no bound
  model, like every agent) writes 4–6 `StartingPointQuestion`s. Each has:
  - `concept`, at most 60 characters;
  - `tier`, either `prerequisite` or `core`;
  - `sections`, the section ids it was drawn from;
  - a `stem`, 3–4 `options`, a `correct_index` and an `explanation`;
  - a Grading key: 2–3 `key_points` and 1–3 `misconceptions`.

  It reads the Topic, the learner's current Level and Guidance, About you, and,
  with Material, a digest of it in the `<material>` block
  (`agents/_material.py`). On a Topic alone, prerequisite questions cover what
  the Topic assumes and core questions what a path on it at that Level would
  teach first, from the model's own knowledge, as Quick checks are today.
  The digest is every section whole when the draft is at most 24,000
  characters. Otherwise it is every section's first 500 characters plus up to
  four whole sections spread evenly across the Material, within 24,000.
  `validate_starting_point_questions` raises `ModelRetry` unless:
  - there are 1–2 prerequisite and 3–4 core questions;
  - with Material, every core question names sections the draft owns and no
    prerequisite names any (the rule `_validate_grounding` applies to
    outlines); on a Topic alone, no question names a section;
  - concepts are distinct;
  - options are distinct and `correct_index` is in range.

  Options are then shuffled by `domains/answer_order.shuffle_options`, as
  Quick checks are. The run is synchronous, inside
  `POST /starting-points`, with `generation_timeout_seconds`; a failure is
  `502 starting_point_failed`, never an empty list (Constitution §4). Questions,
  keys and the shuffled order are stored in `questions`, and the response omits
  `correct_index`, the explanation and the key, as a Quick check does before its
  Attempt. Each `POST /starting-points` is a new check, bounded by D11.
- **D5. Grading reuses Reasoning grading.** `POST /starting-points/{id}/answers` takes one
  answer per question: `{option_index | null, why | null}`, where `null` means
  "I don't know yet". The option is graded by `domains/grading.grade`. Each
  answer with a Why runs the existing reasoning grader, all in parallel
  (`asyncio.gather`, 30-second overall timeout as `GRADING_TIMEOUT_SECONDS`).
  The grader needs one change: `ReasoningDeps.ask_follow_up: bool = True`.
  When false, the validator requires an empty follow-up question, because a
  Starting point measures and does not teach. The grade is derived by
  `grade_reasoning`, unchanged. A grader that fails or times out leaves that
  answer's Why ungraded (`reasoning = null`, `why_checked = false`). The
  learner sees "Couldn't check your explanation" on it, and the concept can be
  at best *shaky*. A failed grader is never shown as a grade (Constitution §4).
  Answers are accepted once; the result is stored, and a repeat returns it.
- **D6. The result is a pure rule** (`domains/starting_point.py`, prototyped).
  - *Known* needs the right option **and** a solid Why.
  - *New* is "I don't know yet", or a wrong option whose Why is missing or
    absent.
  - Everything else is *shaky*.

  The proposed Level follows from that:
  - *new_to_it* when any prerequisite is new, or nothing is known and every core
    concept is new.
  - *work_in_it* when every prerequisite is known and at least two thirds of
    core concepts are.
  - Otherwise *some_experience*.

  Guidance lines name known core concepts ("review briefly, don't re-teach"),
  shaky concepts ("go slowly there"), and, in Start from this, new
  prerequisites ("add short prep lessons"). In Teach this a new prerequisite
  proposes Start from this instead, because Teach this's grounding validator
  rejects a lesson with no section. On a Topic alone there is no mode to
  change, and a new prerequisite gets a prep-lesson line as in Start from
  this. Gaps, at most 3, are new prerequisites,
  then shaky prerequisites, then new core concepts. A shaky core concept is not
  a gap, because the path teaches it anyway. `guidance_with` appends lines
  within Guidance's 4,000-character cap and drops whole lines, never the
  learner's own text. The rule lives in domain code, not a prompt
  (Constitution §5), so it is tested on examples. The prototype's tests cover
  each boundary.
- **D7. The result changes the path only through form inputs.** The outline and
  lesson agents are unchanged. Level, Guidance and Material mode are existing
  generation inputs that the learner sees and edits, so the check needs no new
  prompt block, no new path column and no new lesson state. "Skipped lessons"
  are lessons the outline never writes. "Prep lessons" are the outline following
  Guidance in Start from this, or lessons grounded in added Material.
  **Risk:** Guidance is weighed by the model and is not enforced. If real paths
  still re-teach known concepts, the next step is a structured
  `<starting_point>` block in the outline prompt, with known concepts mapped to
  their section ids and a validator. That is deferred until real output shows it
  is needed (Constitution §7, §9). On a Topic alone there are no section ids
  to map, so such a block could only name concepts, and a validator could not
  check it reliably.
- **D8. Suggested Material is a deterministic Exa search.** `POST
  /starting-points/{id}/suggestions` builds one query per gap
  (`"{concept}: a clear introduction, in the context of {topic}"`). This is the
  pure query-plan approach that analyst D6a uses. It runs them through the
  existing `ExaRetriever` and `retrieve()` with `require_date=False`, 3 results
  each and a small text budget (`retrieve()` drops results without text). It drops URLs and hosts already in the draft, if there is one, dedupes, and
  returns at most `5 − items` suggestions: title, host, URL and the gap each
  covers. Titles and URLs are untrusted and render as plain text and
  `http(s)` links. An Exa outage answers `503 suggestions_unavailable`, which is
  distinct from `200 []`, "nothing found" (Constitution §4). It is a separate
  request, so the result shows first and a search failure never hides it.
  One search set per check.
- **D9. Adding a suggestion.** `POST /material-drafts/{id}/items {kind, url}`
  reads one link with today's reader and limits, and appends its sections,
  numbered after the draft's last. The stored result is not re-run: it
  measured the learner, not the Material. Any other change to the Material list
  in the form discards the draft client-side, and the next Read makes a new one.
  On a Topic alone, Add reads the link into a new Material draft
  (`POST /material-drafts`), and the form switches to Start from this, because
  the path is wider than one link. The learner can change the mode.
- **D10. Flag.** `starting_point`, dark, admins on, independent of
  `material`. With `material` off, the check is Topic-only and Add is hidden.
  Every `/material-drafts` route is `404` when `material` is off; every
  `/starting-points` route is `404` when `starting_point` is off.
- **D11. Rate limits.** A stateless count of `material_drafts` rows the account
  created today, `RATE_LIMIT_MATERIAL_DRAFTS_PER_DAY = 20`, with the existing
  `DailyRateLimiter` shape, and of `starting_points` rows,
  `RATE_LIMIT_STARTING_POINTS_PER_DAY = 10`. Since each check allows one
  question run, one answers run and one search set, this bounds model and Exa
  spend per account per day.

## API (sketch)

| Route | Body | Answers |
| --- | --- | --- |
| `POST /api/v1/material-drafts` | `{material: MaterialInput[]}` | `201 {id, state, items: [{title, kind, url, sections}]}`; `422 material_unreadable` |
| `GET /api/v1/material-drafts/{id}` | | `{id, state, items: [{title, kind, url, sections, state, reason}]}` from `state` and `item_states` only; `404` when used, expired or not yours |
| `POST /api/v1/material-drafts/{id}/items` | `MaterialInput` (a link) | the draft; `422` with the item's reason |
| `POST /api/v1/starting-points` | `{topic, level, guidance, material_draft_id?, material_mode?}` | `201 {id, questions: [{id, concept, stem, options}]}`; `404` for a draft that isn't ready or yours; `502 starting_point_failed` |
| `POST /api/v1/starting-points/{id}/answers` | `{answers: [{question_id, option_index \| null, why \| null}]}` | `200 StartingPointResult` (below); `409` when already answered |
| `POST /api/v1/starting-points/{id}/suggestions` | | `200 {suggestions: [{title, host, url, gap}]}`; `503 suggestions_unavailable` |
| `POST /api/v1/paths` | today's body with `material_draft_id` in place of `material` | as today; `404` for a used or expired draft |

`StartingPointResult`: `{level, level_changed, concepts: [{concept, standing, correct_option,
explanation, feedback, why_checked}], guidance_lines, suggest_mode, gaps}`.
`docs/api.md` and the committed schema change with it.

## What the learner sees (client)

`routes/new.tsx` keeps its single form. When the Material field has items, the
submit button becomes **Read my Material**, a new `MaterialDraftCard` lists the
items it read, and Build appears. With `starting_point` on, the card offers
**Check what you know** or **Skip**. Without Material, a **Check what you
know** link sits under Level once the Topic is filled, and Build stays the main
button.

The questions reuse the Interview's one-at-a-time sheet
(`components/path-draft/`). It adds an "I don't know yet" option and a Why box
labelled "Why? One sentence makes it count."

The result card reuses `quick-check-reasoning.tsx`'s feedback rendering per
concept. It shows the suggested changes as checkboxes and **Use these**, which
fills Level, Guidance and mode the way "Use this draft" does. It lists
suggestions with **Add**. Stories: *Screens/Starting point* (questions,
grading, result with and without a Level change, suggestions unavailable).

## Cost and latency (estimates, not measured)

Prices assume the Phase 1 TDD's reference of $1 / $5 per million input / output
tokens. The app-wide `gpt-6-luna` is likely cheaper. Exa prices are from
exa.ai/pricing on 2026-11-27.

| Step | Calls | Cost | Wait |
| --- | --- | --- | --- |
| Read Material | Exa `/contents`, same as Build today | $0.001 a page | moved from Build to Read, not added |
| Questions | 1 model call, about 8k tokens in and 2k out with Material, about 2k in on a Topic alone | about $0.02, or $0.012 | about 10–20 s, behind "Writing 5 questions…" |
| Grading | up to 6 parallel grader calls, about 1.2k in and 0.2k out each | about $0.01 | about 3–8 s, the slowest call |
| Suggestions | up to 3 Exa `auto` searches at $0.007 | about $0.02 | about 1–2 s, after the result shows |
| Add a suggestion | Exa `/contents` | $0.001 a page | about 1–5 s |

That is about **$0.05 per check**. Path generation costs far more (the Phase 1
TDD puts a maximal path near $4.50), and the daily draft cap bounds an account at
about $1. Added wall time is about 3–4 minutes, almost all of it the learner
answering. Measure both with a `starting_point_completed` event carrying token counts,
durations and standing counts, as `brief_research_completed` does.

## Slices and size

Rough size: about 8–10 working days for S1 to S4. A check on a Topic alone
needs no Material draft, so it ships first and can be judged on its own.

1. **S1 Starting point on a Topic, about 3–4 days.** The `starting_points`
   table, the agent and validator (Topic only), the `ask_follow_up` grader
   option, `domains/starting_point.py` (prototyped), the create and answers routes,
   the question sheet, the result card and Use these, behind `starting_point`.
   Tests: validator counterexamples, a grader that fails leaves
   `why_checked = false`, the answers route on the stub model end to end, and
   Use these fills only the checked fields.
2. **S2 Material draft, about 2–3 days.** Table, `POST`/`GET`
   `/material-drafts`, `material_draft_id` on `POST /paths` with the
   single-use claim, the tick purge, the rate limit, and the client's Read step
   and draft card. Useful on its own: unreadable items show before Build, and it
   is the hook papers need. Tests: an integration test that a claimed draft
   cannot build twice and that a foreign or expired draft is `404`, and a client
   test of the Read step.
3. **S3 Starting point on Material, about 1 day.** `material_draft_id` on the
   check, the Material digest and section grounding in the agent, and the Teach
   this → Start from this proposal. Tests: grounding counterexamples, and a
   draft that isn't ready is `404`.
4. **S4 Suggested Material, about 1.5–2 days.** The suggestions route, adding an
   item to a draft or starting one, and the client list. Tests: an Exa outage is
   `503`, not `[]`; suggestions exclude existing hosts and respect the 5-item
   cap; an added item's sections number after the last.
5. **Later, only if needed.** A structured
   `<starting_point>` outline block (D7's risk); keeping the result on the path for
   the tutor and the Learning summary.

Before turning the flag on, build three paths from the Linked Material
exploration's examples, and three from a Topic alone, each with and without
the check, and read them (Constitution
§9).

## Prototype

`src/aleph/domains/starting_point.py` and `tests/unit/test_starting_point.py` on the local
branch `explore/placement-check`. They show that D6 is a small pure function with
testable boundaries: a right option without a solid Why is shaky; two of three
core concepts is the work-in-it line; a missing prerequisite forces new_to_it
even when the core is known; Teach this proposes Start from this; a Topic alone
gets prep lessons and no mode change; gap order; and the Guidance cap. Nothing is wired to a route. Model quality, latency and
whether Guidance steers the outline enough were not tested, because no live model
calls were made.
