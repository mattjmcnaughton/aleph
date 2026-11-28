# Aleph — CONTEXT (ubiquitous language)

The shared vocabulary for Aleph. These are the exact terms we use in the product, the docs, and the
code — same word, same meaning, everywhere. When a term here has a precise name, prefer it over a
synonym (say **path**, not "course"; **Quick check**, not "quiz question").

> Status: **living document, started at the Phase 1 PRD, extended by the Phase 1 TDD** (states,
> generation mechanics, model slots), **the Phase 2 PRD** (the tutor), **the Phase 2 TDD**
> (the tutor model slot, reply transport), **the Phase 2B PRD** (shaping), **the Phase 5
> streaks PRD** (Daily streak, Path streak, Active day, Best streak — pulled forward, see the
> phase-boundary note below), **and the Phase 6 PRD** (which owns The analyst section).
> Phase 3's retired flashcard vocabulary remains in its archived PRD/TDD, not in this current
> vocabulary. References:
> [`README.md`](../README.md) · [`roadmap.md`](roadmap.md) ·
> [Phase 1 PRD](prds/phase-1-path-generation.md) · [Phase 1 TDD](tdds/phase-1-path-generation.md) ·
> [Phase 2 PRD](prds/phase-2-tutor.md) · [Phase 2 TDD](tdds/phase-2-tutor.md) ·
> [Phase 2B PRD](prds/phase-2b-shape-your-path.md) · [Phase 2B TDD](tdds/phase-2b-shape-your-path.md) ·
> [Phase 5 streaks PRD](prds/phase-5-streaks.md) · [Phase 5 streaks TDD](tdds/phase-5-streaks.md) ·
> [Phase 3 PRD](prds/phase-3-flashcards.md) · [Phase 6 PRD](prds/phase-6-analyst.md) ·
> [Phase 6 TDD](tdds/phase-6-analyst.md) · [Home Screen app PRD](prds/home-screen-app.md) and
> [Home Screen app TDD](tdds/home-screen-app.md) (**Home Screen app**, **Learner time zone**,
> **Reminder**, **Notification**, **Device**; accepted plan, not yet shipped).
> **Teaching style** was added directly, with no PRD or
> TDD of its own: a small, forward-only lesson-generation input (defined in the Generation table).

## Core domain

| Term | Meaning |
| --- | --- |
| **Learner** | A self-directed adult user studying a topic of their choosing. The human. |
| **Account** | The authenticated identity a learner signs in as; owns their paths and progress. Present from day one. |
| **Access request** | An email a signed-out visitor left on the landing page to ask for an Account. Stored once per address; it is not an Account and admits no one. A first sign-in creates an Account only for an email in `ALLOWED_EMAILS` or an admin domain; an existing Account never needs approval. (Not "waitlist" or "invite".) |
| **Topic** | The free-text subject a learner wants to learn (e.g. "Rust ownership", "how US healthcare is paid for"). A generation input: every agent prompt reads it, and it is frozen once the path exists (the outline and lessons since were generated from that exact string). Distinct from the **Path title**, the display label a learner may change afterwards. |
| **Level** | The learner's self-assessed starting point for a path, chosen at onboarding — one of *new to it · some experience · I work in it*. Scopes generation. |
| **Path** | A structured learning journey for one topic at one level: an ordered set of units. The top-level thing a learner works through. A learner can have several. (Not "course".) |
| **Path title** | The learner-editable display label for a path, shown in the switcher and the path view. Defaults to (falls back to) the Topic until renamed. Display only — **never** a generation input; no agent prompt reads it (enforced by construction: it is absent from every `*Deps` dataclass). Renaming touches nothing else — not the Topic, and no regeneration. |
| **Unit** | An ordered grouping of lessons within a path (e.g. "Foundations & types"). |
| **Lesson** | The atomic unit of learning: one **Read passage** followed by one **Quick check**. Taken linearly; can be marked complete. |
| **Read passage** | The short teaching passage at the start of a lesson — the content the learner reads. Authored and stored as **Markdown** (GitHub-Flavored, a bounded subset — see `docs/api.md` — including a ` ```mermaid ` diagram where one earns its place, and a ` ```visual <id> ` fence placing the lesson's **Visual**, if it has one), rendered for the learner; the source, not the rendering, is what generation produces and the API serves. ("Read" is the UI label; **Read passage** is the term we use in prose and schema.) |
| **Visual** | An optional, interactive teaching aid attached to a lesson — at most one, and most lessons have none: a small agent-written HTML body (markup + script) the learner manipulates (sliders on a formula, a simulation, stepping through an algorithm). Stored **beside** the Read passage, not in it, with a title, **alt** text and source, and referenced from the passage by an empty ` ```visual <id> ` fence whose id is the stored visual's UUID. Untrusted generated content: it runs only in an opaque-origin, no-network sandbox, and the learner reads its alt text whenever it cannot run, so the passage must teach without it. Deleted with its lesson's content by a **Revision** and restored by **Undo**. The tutor sees its title and alt only. (The third rung after prose and Mermaid; not "widget", not "applet".) |
| **Quick check** | The single question artifact ending a lesson — in Phase 1 a **single-select MCQ**. It is *the question*, not the answering of it. Composed of a **stem**, 3–4 **options**, one **correct option**, and an **explanation**. (Not "quiz", not "test". There is no separate "Check" — Quick check is the one name for this entity.) |
| **Stem** | The question text of a Quick check. |
| **Option** | One selectable answer choice of a Quick check; exactly one is the **correct option**. |
| **Attempt** | A learner answering a Quick check: the option they selected (and when). The interaction/record, distinct from the question itself. |
| **Outcome** | The result of an Attempt: **correct** or **incorrect**. Formative and non-gating — it reveals the explanation and lets the learner proceed either way. |
| **Reasoning** | The learner's own-words "why" for their **Attempt**, written before the answer is revealed and graded by a model against the Quick check's **Grading key**: the model reports which key points it makes and which misconceptions it shows, and the app derives a grade of **solid** (every point, no misconception, correct Outcome), **partial**, or **missing** (no point). At most one follow-up question, answered once. One per Attempt, first wins. Formative only: never changes the Outcome, progress, metrics or the Learning summary. Behind the `explain_checks` flag. |
| **Grading key** | Written with each Quick check: the 2–3 **points** a good Reasoning must make and the 1–3 **misconceptions** the wrong options encode. Hidden until the Attempt, like the correct option. Checks generated before it existed have none and ask for no Reasoning. |

## Generation

| Term | Meaning |
| --- | --- |
| **Generation** | The AI producing content. Two kinds: **outline generation** (path structure) and **lesson generation** (a lesson's Read + Quick check). |
| **Outline** | The units-and-lessons skeleton of a path, generated once at path creation, before lesson content exists. |
| **Guidance** | The learner's optional free text, captured once at path creation, steering the Outline's shape — which stages, what order, what to emphasise or skip, how big. A generation input alongside Topic and Level: read into the outline prompt, and fixed once the path exists (no route changes it after creation). |
| **Web search** | Optional reference retrieval before generation, controlled independently by a path's `search_outline` and `search_lessons` settings. Both default to false and are fixed at creation. Outline search informs the structure; lesson search informs each newly generated or revised lesson, including prefetch. Existing content never refreshes automatically. Retrieved pages are untrusted evidence, not instructions; this feature does not promise citations or researched-content provenance. A search outage fails generation retryably; a successful search with no useful documents may proceed from model knowledge. |
| **Teaching style** | The learner's optional free text about *how* a path's lessons are taught — "give more specific examples", "show code first". Set at path creation and editable at any time after. A lesson-generation input only (the outline never reads it), read off the path when each lesson generates, so an edit is **forward-only**: lessons generated after it follow the new style and every lesson already written, including prefetched ones, keeps the style it was written in. Distinct from **Guidance** (what the path covers, frozen at creation) and from a **Revision** (one lesson, re-taught once, through an applied Proposal). Where both reach one lesson, the Revision wins. |
| **About you** | The learner's optional free text about themselves, set once on the **Account** and read by every outline, lesson, tutor and shaping prompt ("I'm a nurse; use clinical examples where they fit"). Like **Teaching style** it is read when each generation runs, so an edit is **forward-only**: content already written keeps its text. Where it disagrees with a path's **Guidance** or **Teaching style**, the path's own instruction wins. Never read by the analyst, so a **Brief** stays anchored to its **Sources**. |
| **Learning summary** | One stored, dated account-level report on where the learner has got to: counted facts (lessons complete, paths, Beats) read fresh from progress, plus model-written notes per area and two or three **Suggestions**. The model sees topics, levels, lesson titles by progress, missed **Quick checks**, Beat topics and **About you** — never a Read passage or a Brief body. States: *too early* (fewer than 3 lessons complete; not an error), *none*, *generating*, *ready*, *failed*. Behind the `learning_summary` flag. |
| **Suggestion** (summary) | A next path or Beat the Learning summary proposes, carrying Topic, Level and (for a path) Guidance and Teaching style. Starting one opens New path or New beat **prefilled**; nothing is created until the learner submits that form. Distinct from the tutor rail's one-tap **Suggestion** asks. |
| **Idea** | The learner's one- or two-sentence description of what they want to learn, typed at the top of New path ("I want to understand why our Postgres queries get slow"). Input to a **Path draft** only: never stored, never a generation input of a path, and distinct from the **Topic** a draft proposes. |
| **Path draft** | Aleph's proposal of a path's creation inputs (**Topic**, **Level**, **Guidance**, **Teaching style**) written from an **Idea** and, after an **Interview**, the learner's answers. Never persisted, and nothing is created from it: the learner's "Use this draft" only fills the New path form, which they edit and submit as usual. Distinct from a shaping **Proposal** (an edit to an existing path, applied as a Change) and from the Learning summary's **Suggestion** (a stored next path, prefilled into the same form). |
| **Interview** | Aleph's few multiple-choice questions (2–5 a round, each with a one-line reason and an own-words answer) about a **Path draft**, answered one at a time; the answers are sent back for a redraft. Rounds accumulate answers and never repeat a question. Stateless: the client holds the answers and nothing is stored. Not a **Quick check** or **Tutor check**: nothing is right or wrong. |
| **Starting point** | A few multiple-choice questions on a Topic, asked on New path before Build if the learner chooses "Check what you know", each with an optional own-words Why graded like a **Reasoning**. Its result marks each concept *known* (right option and a solid Why), *shaky* or *new*, and proposes a **Level** and **Guidance** lines that "Use these" copies into the form. Never stored on the path and never a generation input itself. Not a **Quick check** (no lesson, no Attempt) and not an **Interview** (answers are right or wrong). Distinct from **Level**, the self-assessed starting point it proposes a value for. Behind the `starting_point` flag. |
| **Material** | One piece of external content a learner attaches to New path for the path to be built from: an article or docs link Aleph reads, or text they paste (a transcript, notes, an **AI summary** made in another tool, which is a map of what to learn and never a source of facts: lessons ground in the source beside it). Read once at creation and stored with the path as its **Material snapshot**. Not "source" (that is a Brief's cited document), "reference" or "attachment". Behind the `material` flag. |
| **Material snapshot** | A path's Material as read at creation: the text of each item, cut into numbered **sections** along breaks it already has (pages, headings, transcript timestamps). Frozen with the path; a Copy never carries it. |
| **Material mode** | How a path uses its Material, chosen at creation: **Teach this** (the path teaches the Material and nothing more, sized to its length) or **Start from this** (the Material is the core, with prerequisites and extensions around it). |
| **Grounding plan** | The outline's mapping from each lesson to the Material sections it teaches from. Checked against the path's own snapshot; in Teach this every lesson must name at least one section. A lesson's prompt carries exactly its mapped sections. |
| **On-demand generation** | Generating a lesson's content when the learner reaches it, rather than all up front. |
| **Prefetch (+N)** | Generating the next *N* lessons ahead of where the learner is, to hide generation latency. |
| **Continuity** | The rule that lesson *N+1* is generated with awareness of the content of lessons *1…N*, so the path builds on itself and never re-teaches or contradicts earlier lessons. |
| **App-wide model** | The one OpenRouter model id (`MODEL_DEFAULT`) every generation and conversation call runs on. An admin may override it per request from `MODEL_ALLOWLIST`; nothing else selects a model. Replaced the earlier per-feature **model slots**. |
| **Model key** | The OpenRouter key that pays for a learner's model calls: their **own** (pasted in Settings → AI key) or a **provisioned** one an operator created with a spend limit. One per learner, behind the `model_keys` flag; with the flag off, the shared operator key pays. Not an **API key** (which lets an MCP client reach Aleph). See [model-keys.md](model-keys.md). |
| **Path status** | The lifecycle of a path's outline generation: *pending* → *generating* → *ready*, with *failed* (retryable) and *refused* (terminal, safety) branches (TDD §4). |
| **Refused** | The path status when the outline agent declines an over-the-boundary topic via its structured refusal output. A first-class result with a graceful message — never conflated with *failed* (TDD D12). |
| **Trigger + poll** | The delivery model for generated content: a POST triggers generation and returns immediately; the client polls a GET until the state resolves (TDD D5, §5.4). |
| **Stale recovery** | A row stuck in *generating* longer than the stale timeout is treated as failed and re-claimable, so a crashed or restarted process self-heals (TDD §4). |
| **Position in path** | A lesson's index in the path's single total order — the order continuity, prefetch, and progression all operate on (TDD §4). |

## Progress & structure

| Term | Meaning |
| --- | --- |
| **Progression** | Moving through a path's lessons linearly; the next lesson unlocks as the prior completes. |
| **Mark complete** | The learner action that records a lesson as done. Completion, not correctness, is what counts (the Quick check is non-gating). |
| **Unlock state** | Where a lesson sits on the learner's path: *locked* → *available* → *complete*. The learner-facing axis. (The mock's path rail labels this state "current" for the available lesson; *available* is the term, "current" is only a UI label.) |
| **Generation state** | Whether a lesson's content exists yet: *ungenerated* → *generating* → *generated*, with *failed* as the retryable error branch (TDD §4). The system/AI axis, driven by on-demand generation. Orthogonal to Unlock state — a lesson can be *available but ungenerated* (generated the moment the learner reaches it). Content is immutable once **engaged** (Phase 2B amendment — was "once generated"): between *generated* and *engaged* the one mutation path is a learner-applied **Revision**. |
| **Progress** | The persisted record of which lessons/units are complete, per path, per account. |
| **Switcher** | The "Your paths" UI for moving between a learner's multiple paths, each keeping its own progress. |
| **Delete path** | Removing a path and its progress (confirmed, not undoable in MVP). Doubles as **reset**: with no regenerate, deleting and creating anew is how a learner discards an unsatisfying path. |
| **Active day** | A calendar day, in the learner's local timezone, on which the learner completed at least one lesson. A view or an Attempt on its own does not count. Reading a **Brief** does not count. Membership in the set of Active days *is* the daily target, so there is no separate goal concept. |
| **Total Active days** | The count of distinct Active days across retained path lesson history, including days separated by gaps; a missed day does not reset it, but deleting a path can reduce it. |
| **Milestone** | Recognition when the first lesson completion of a local day reaches 100, 500, or 1000 in the Daily streak or Total Active days. Derived from retained history, not a once-ever award: rebuilding a streak or deleting history and recrossing may celebrate again. Simultaneous metrics share one celebration with separate labels. |
| **Daily streak** | The learner's **global** streak: the count of consecutive Active days, across every path, ending today — or ending yesterday if today is still empty, so it does not break at midnight (Phase 5 PRD §4.4). *The* streak: the one with the flame and the celebration. Derived, never stored, from lesson completion dates. Historical review-only activity was intentionally discarded when flashcards were retired, so a learner's historical value may be lower than it was before that removal. |
| **Path streak** | The same run-of-consecutive-Active-days count, scoped to one path's lesson completions. Its semantics are unchanged: a quieter stat, shown on the home list and deliberately not celebrated — with multiple paths a learner naturally alternates, which is the **Breadth** metric working, and a per-path streak breaks every time they do (Phase 5 PRD §4.3). |
| **Best streak** | The longest run of consecutive Active days ever recorded — global or per path, matching whichever streak it sits beside — including a run that is not the current one. Renders only when it exceeds the current streak (Phase 5 TDD §14 R5). |

## The tutor

Phase 2 vocabulary. Phase 2 ships **lesson scope only** — see the phase-boundary note at the foot of
this document for what is deferred.

| Term | Meaning |
| --- | --- |
| **Tutor** | The context-aware chat that knows where the learner is. In lesson scope it reads the path and speaks about it, changing nothing; in the **Shaping conversation** (Phase 2B) it may change path *structure*, and only through an applied **Proposal** — never progress, never silently. ("Tutor" names the feature and the assistant's turn in a conversation — the product has no separate assistant persona name.) |
| **Rail** | The tutor's surface: a docked right column on desktop, a sheet over the lesson on a phone. One surface, two presentations — not two features. Unqualified, "the rail" means this. The path view's units-and-lessons list is the **path rail** and the desktop left column is the **Sidebar** — three surfaces, three names (the code keeps them apart as `tutor-rail`, `path-rail`, `Sidebar`). |
| **Conversation** | The persisted tutor thread of messages, **one per lesson**. Returning to a lesson restores its conversation across sessions; other lessons have separate conversations. Deleted with its lesson or path. |
| **Message** | A single utterance in a conversation — learner or tutor — recording the **lesson it was asked in**, and optionally a **Tutor check**. |
| **Turn** | One learner Message and the tutor Message it produced, as a unit. Turns persist atomically — a turn exists whole or not at all — and are what the tutor's carried-context window counts (Phase 2 TDD §5.2). Two Messages make one Turn; avoid "turn" for a single message. |
| **Scope** | What the tutor can see for a turn. **Lesson scope** (Phase 2): the current lesson's Read passage, Quick check, the learner's Attempt, plus the Path digest. **Path scope** (deferred with the Q&A slice): every unit and lesson with progress, but never a lesson's body. **Shaping scope** (Phase 2B) is defined in the Shaping table below. |
| **Path digest** | The thin whole-path context available in lesson scope: topic, level, and the ordered unit/lesson **names with unlock state**. Names and state only — never another lesson's Read passage. It is how the tutor answers "have I covered this already?". |
| **Context chip** | The rail header's subtitle naming the current Scope (*Reading · Generic constraints*). The learner-facing statement of what the tutor can see. |
| **Quote** | A span of the current Read passage the learner selected and sent with their question. Visible in the sent message and part of that turn's context. (Deferred — cut from Phase 2, and no longer part of 2B; see the phase boundaries below.) |
| **Suggestion** | A one-tap ask offered by the rail — *Explain this simpler · Go deeper · Quiz me on this · Show me a real example*. Sent as if typed; never a constraint on free text. |
| **Tutor check** | A question the **tutor** asks back inside a conversation, with options and immediate feedback. **Non-scoring and outside progress**: it is not a Quick check, creates no **Attempt**, and touches no progress or metric. It persists only as an artifact of its conversation, deleted with it. (Distinct entity, distinct name — do not call it a Quick check, and avoid "ephemeral": it *is* stored, with the learner's answer, for the life of the thread.) |
| **Grounded** | The property that a tutor reply is anchored in the current lesson's Read passage and does not contradict it. Judged by reviewing real replies; there is no automated eval. |
| **Contradiction handling** | The tutor's behavior on a **checkable factual error** in a lesson: correct it, attribute the difference plainly, and say what the Quick check expects (Phase 2 PRD §5.7b). Nothing is regenerated or mutated. Incomplete is not wrong — a level-scoped simplification is never flagged. (A machine-readable *flag event* was cut from Phase 2; the behavior lives in reply text only.) |

## Shaping (Phase 2B)

Phase 2B vocabulary — the tutor that changes the path, on instruction only. Spec:
[Phase 2B PRD](prds/phase-2b-shape-your-path.md).

| Term | Meaning |
| --- | --- |
| **Shape your path** | The flow: a conversation on the path view that ends in learner-approved edits to the path's structure. (The roadmap's name for the Turn 3 mock; the learner-initiated half is Phase 2B, the system-proposed half stays Phase 4.) |
| **Shaping rail** | The tutor's surface on the **path view** — same rail grammar (docked column / sheet), its own thread (the code keeps it apart as `shaping-rail`, beside `tutor-rail` and `path-rail`). Unqualified, "the rail" still means the in-lesson tutor surface. |
| **Shaping conversation** | The path's persisted thread for shaping, **one per path**, separate from every lesson's Conversation. The in-lesson rail never shows it, and vice versa. |
| **Shaping scope** | What the tutor sees in a shaping conversation: topic, level, the Path digest, each attempted lesson's **Outcome**, and the Change history. Never a lesson's body. |
| **Proposal** | The tutor's structured, validated edit plan, rendered as a card in the thread: one or more **Additions**/**Revisions**, each with rationale and cost ("adds 2 lessons ≈ 10 min"). Data, not prose — the payload is what applies. Where it stands (*pending* / *applied* / *undone* / *superseded*) is derived from the Changes, never stored; "Not now" only dismisses the card in the client, and a reload brings a pending Proposal back. |
| **Addition** | An edit that inserts new lessons (optionally as a new unit) **at or after the learner's first non-engaged position**. The only way a path grows. Added lessons are ordinary `ungenerated` lessons — Phase 1 machinery generates them. |
| **Revision** | An edit that regenerates a **not-yet-engaged** lesson's content per the learner's instruction. Keeps the lesson's slot; the title may adjust. The one mutation between *generated* and *engaged*. |
| **Engaged** | The immutability boundary: a lesson with a recorded **Attempt** or marked **complete**. Engaged content is never added before, revised, or removed by any shaping operation, and engaging with a Change's content ends its undo window. |
| **Ghost row** | A proposed lesson/unit previewed in place in the path rail (iris, not teal) before the learner applies. The mock's drawing of "see it before you say yes". (Rendered client-side from the pending payload — `path-rail-ghost` — so ghosts exist only while that Proposal is pending in the open thread.) |
| **Apply** | The explicit learner tap that turns a Proposal into a **Change**. The only write path into path structure — never inferred from conversation text. **One Apply is one Change**, even when the Proposal mixes Additions and Revisions. |
| **Change** | An applied edit, the unit of history and undo: what it did, what it replaced, when, and its status (*applied* / *undone*). Owned by the path; survives a cleared thread. Its shape(s) are derived from the payload — a mixed edit reports both. |
| **Undo** | Reverting a Change exactly — until the learner engages with anything it created or revised. After that the Change is permanent history. Undo never touches progress, and it is **last-in-first-out**: the newest live Change on a path is the one that can be undone (an older one waits for the ones above it — `409 not_latest`), because a Change's recorded inverse is only true against the path it was applied to. |
| **Change history** | The read-only, plain-language record of every Change on a path, visible from the shaping rail. |
| **Declined edit** | The tutor's graceful reply to an out-of-vocabulary ask (remove, reorder, revise engaged work, touch progress): names what shaping can do. Distinct wording from both failure and safety refusal. |

## The analyst (Phase 6)

Phase 6 vocabulary — the second pillar, beside paths: a subject that is still moving, reported
on as it moves. **Built and launched, behind the `analyst` flag**, which now defaults **on**
having run the same dark-then-flip playbook as earlier flagged phases;
`FEATURE_FLAG_DEFAULTS=analyst:off` remains the kill switch, outranking the code default with
no deploy and reaching admins too; see the phase-boundary note at the foot of this document.
Spec: [Phase 6 PRD](prds/phase-6-analyst.md), [Phase 6 TDD](tdds/phase-6-analyst.md).

| Term | Meaning |
| --- | --- |
| **Beat** | A standing research assignment on one **Topic** at one **Level**: the analyst a learner deploys, and the thing that produces **Briefs**. The top-level sibling of a **Path** — a learner can have several, capped (Phase 6 PRD §4.7). Where a path teaches what was already settled when you asked, a Beat follows what is still moving. Holds its orders (Topic, Level, Anchor day, Guidance) and its state (when it is next claimable); the orders are frozen at deployment exactly as a path's are, and changing your mind means deleting and redeploying. (Journalism's word for a standing assignment — not "subscription", not "feed", and never "newsletter", which names a genre rather than a thing in this product.) |
| **Brief** | One dated, cited report published by a Beat: a **Markdown** body on the lesson reading surface, plus its **Sources**. Numbered per Beat (*Brief #7*) and **immutable, full stop** — not "immutable once engaged" as a lesson is, because a Brief is a claim about the world on a date and rewriting it retroactively would make **Brief continuity** a lie. A correction goes in the *next* Brief, in the open. Its period is **"since the last Brief"**, never a calendar slot (PRD §4.1), so a long absence produces one Brief covering the gap rather than a backlog. Not a **Lesson**: no **Quick check**, no **Unlock state**, no position in an ordered curriculum. |
| **Source** | A retrieved document a Brief cites: publisher, title, publication date, URL, and the span that grounds the claim. Cited inline and listed at the foot of the Brief — a first-class region of the page, because it is the part a learner checks us on. **The analyst never cites what it did not read** (PRD §4.4): a URL that was retrieved but never entered the model's context is not a Source. **A Brief with no Sources is not publishable** — retrieval failure is a visible, retryable failure state, never an uncited essay from model priors. |
| **Cadence** | How often a Beat may report. A **floor on frequency, not a calendar appointment** (PRD §4.2): *weekly* means "at most one Brief a week", and the promise is that the Beat keeps up, not that it fires at 07:00. **The first slice ships weekly and nothing else** (PRD §4.11) — it is the cadence that strains the novelty gate least and costs 7× less per learner, so the gate is calibrated there before daily is trusted to it. Daily is deferred, not dropped, which is why this stays a named axis rather than collapsing into **Anchor day**. |
| **Anchor day** | The weekday a learner picks at deployment for a Beat to report on — *Reports on ▾ Monday* — evaluated in the learner's **local** time, and the **only scheduling control the product exposes**. A weekly report is a habit and a habit has a day; **a day, never a time**, because §4.2's trigger model has nothing that could honour 07:00 and offering the control would promise precision the design does not buy (PRD §4.11). The Beat becomes **claimable** as its Anchor day opens (a little before, once **Brief prefetch** exists). Local time is the learner's **Learner time zone**, so the Anchor day can be honoured while the learner is away (by the scheduled job), not only when a request arrives. There is still **no stored delivery time**. (Superseded the original "no stored timezone" rule; see `docs/adrs/0001-store-last-seen-time-zone.md`.) Part of the standing orders, so changing it means deleting and redeploying the Beat (PRD §8 Q5 records that as the first rough edge to revisit). |
| **Brief continuity** | The rule that Brief *N* is generated aware of Briefs *1…N-1* — their claims and, critically, **their cited Source URLs** — so it reports what *changed* rather than re-establishing the subject. The **Continuity** of the Generation section, pointed at a different problem: lesson continuity prevents re-*teaching*, Brief continuity prevents re-*reporting*, and prior Source URLs are what make "we already covered this" a mechanical check rather than a stylistic hope. Surfaced to the learner as the `Builds on Brief #4` line. |
| **Brief prefetch** | Making a Beat claimable a little *before* its **Anchor day** opens, so a moment when the process is already warm — Sunday evening, for a Monday Beat — produces the next Brief early and it is genuinely waiting. **Prefetch (+N)** on the time axis: same trick, same latency hidden, "ahead" measured in hours instead of lesson positions. **Deferred from the phase's first slice** (PRD §7.1) — the warm moment it exploits did not exist while the app slept between visits. The Home Screen app plan's hourly scheduled job would provide that moment once implemented; prefetch itself remains deferred. |
| **Skipped** | The outcome when no finding survives the novelty check against prior Briefs: a dated, one-line rail entry saying nothing material happened, instead of a padded Brief. A first-class result the way **Refused** is for a path — and, like Refused, **never conflated with failure**: Skipped means *the analyst found nothing*, and must never become a laundry slot for *we failed to run* (PRD §4.2, §4.6). A Skipped period is the feature working correctly. |

## Flow

Flow vocabulary. A bounded run of lessons, scoped once at the door instead of choosing after every
one — **shipped and default on** (v1.46.0); the `flow` flag remains a kill switch.
See the phase-boundary note at the foot of this document.
Spec: [Flow TDD](tdds/flow.md), mock: [Flow mode](mocks/aleph-flow-mode.html).

| Term | Meaning |
| --- | --- |
| **Flow** | A bounded run of lessons taken one after the other, where each completed lesson opens the next without the learner choosing. Scoped at the door by a **Flow length** and a **Flow scope**; ends when the length is reached, the scope runs dry, or the learner ends it — and leaving *is* ending: any navigation away from the flow's lesson or setup route clears it. A run of ordinary lessons — every completion inside it is an ordinary **Mark complete**; streaks, Active day and Activation are untouched, and nothing about a flow is stored on the server. |
| **Flow length** | How many lessons the flow will take — a count (3, 5, 8), or open-ended ("until I stop"). Fixed at the door; the only thing that changes it mid-flow is ending it. |
| **Flow scope** | Which paths the flow draws lessons from, and in what order — **Interleave** (paths take turns in the order picked), **Random** (the default; a path drawn afresh for every lesson), or **one path at a time** (finish the first before touching the next). New flows default to every active path (ready with a next available lesson); explicit path links and *Go again* prefills override that default. Within a path the order is always Progression's: that path's next available lesson — Random picks the *path*, never a lesson out of order. Always paths, never a **Beat**: a Beat is not a path, so it is never offered here and a **Brief** is never a lesson a flow can open. |

## Public profiles

Built and on for every learner; nothing is public until a learner turns their profile on and shares something. `public_profiles` is only the kill switch. Spec:
[PRD](prds/public-profiles.md), [TDD](tdds/public-profiles.md).

| Term | Meaning |
| --- | --- |
| **Public profile** | A learner's opt-in page at `/@handle`, readable without signing in. Off by default. Shows only what the learner has **Shared**, plus their Daily streak and activity strip if they choose. The one place anonymous reads are allowed (Constitution §1). |
| **Handle** | The learner-chosen name in a Public profile's URL: 3–30 lowercase letters, digits and `-`, unique, and permanent once set. Distinct from the sign-in username. |
| **Shared** | A path or Beat the owner picked to appear on their Public profile. Visible only while the profile is on, and live: later Teaching style edits and new Briefs are shown too. |
| **Copy** | A new path or Beat a learner starts from a Shared one's **creation inputs** (Topic, Level, Guidance and, for a path, Teaching style), prefilled into New path or New beat and created only when they submit. Never the outline, lessons, progress or Briefs: the outline is generated fresh for the copier. Its **source** is credited only while still Shared. |

## Quality, safety & measurement

| Term | Meaning |
| --- | --- |
| **Refusal boundary** | The safety line: any genuine learning topic is allowed; content that materially aids serious harm is refused. |
| **Activated learner** | A learner who has completed **more than 3 lessons** (≥ 4) **on a single path**, each with a recorded **Attempt**, within **7 days** of signup. The unit behind the north-star **Activation rate** (% of new accounts that activate). Signals real value, not curiosity. |
| **Session** | A run of learner activity with no gap longer than 30 minutes. Used in metrics. |
| **Day** | A calendar day in the learner's local timezone. Used in metrics ("second distinct day"). |
| **Learner time zone** | The learner's local time zone most recently reported by the web client, including the **Home Screen app**; it follows the learner rather than being chosen in a setting. Used for local-day rules when no request is in hand (**Day**, **Active day**, **Anchor day**, **Reminder**); a request carrying its own offset still uses that offset for itself. |
| **Reminder** | An opt-in daily push notification sent at the learner's chosen local hour. It nudges them to continue learning, and when a **Daily streak** is at stake it says so. At most one a day, and none on a day that is already an **Active day**. |
| **Notification** | A push message aleph sends to a learner's phone or browser: **Path ready** (outline ready, refused or failed), **Reminder**, or **Brief published** (never **Skipped**), each independently switchable by the learner. It carries plain words and an opening target, never lesson or Brief content. |
| **Device** | One browser or **Home Screen app** where a learner allowed Notifications; an Account can have several. It belongs to whichever Account registered it last and is removed on sign-out or when reported gone. |
| **Bug report** | A short note a listed learner files about Aleph itself (a bug, idea or fix) with the Report bug bubble or Ctrl/⌘ + ., plus allowlisted diagnostics (route template, build, window size, recent API call shapes, error class names), never page content. Kept in Aleph only; open, done or won't do. Not learning activity. |

## Design

| Term | Meaning |
| --- | --- |
| **Nocturne** | Aleph's visual system — dark, teal, mobile-first — established in the mocks. New surfaces extend it. |
| **Mobile-first** | Every surface is designed for a phone first, desktop second. |
| **Landing page** | What a visitor without an account sees at `/`: what Aleph does, shown with the app's own components on example data, and one way in, sign-up. Signed in, `/` is Home. Every other protected route still sends a signed-out visitor to sign in. |
| **Home Screen app** | The existing web app added to an iPhone Home Screen, opening full-screen without browser controls. A presentation of the same client, not a separate native client. |
| **Sidebar** | The desktop-only left column (≥1024px) holding the Switcher and, on a lesson, the current path's condensed lesson list (the **path rail**). Absent on a phone, and never called "the rail" — that word is the tutor's surface. |

---

### Phase boundaries (so the vocabulary stays honest)

Some terms name things drawn in the mocks that are **not all built**. Use them, but know their
phase:

- **Home Screen app**, Web Push **Notifications**, subscription **Devices**, stored
  **Learner time zone**, and scheduled **Reminders**/Briefs — **shipped** (v1.46.0).
  Real-iPhone and operational acceptance were never recorded. The native iOS app
  was abandoned on 2026-11-22.
- **Tutor** in **lesson scope** — the in-lesson rail, its **Suggestions**, its **Tutor check**, one
  **Conversation** per lesson, and streamed replies. Lesson-scoped conversations replace
  Phase 2's original path-wide thread; existing lesson-chat history is not preserved.
  The tutor surface is **shipped and launched (Phase 2)** — AL-270
  flipped the `tutor` flag's global default on, so every learner sees it. Everything in "The
  tutor" above is built except where a row says otherwise.
- **Shape your path, learner-initiated** — the shaping rail, Proposals, Additions, Revisions,
  Apply/Undo, Change history: **shipped and launched** ([PRD](prds/phase-2b-shape-your-path.md) ·
  [TDD](tdds/phase-2b-shape-your-path.md)). Every term in the Shaping table above is
  implemented, and AL-370 flipped the `shaping` flag's global default on, so the surface is
  live for every learner rather than admins alone. Both flags remain registered as kill
  switches ([deploy.md](deploy.md#launching-a-flagged-phase-al-270--al-370)). "2B" names this
  slice, by owner re-scope — not the Q&A slice below.
- **Path scope** / scope switching / lesson citations as links / the **Shaky** badge on a lesson with
  missed Quick checks — the in-path *Q&A* tutor (**a later slice, sequenced against usage**;
  formerly called 2B, still specified in the Phase 2 PRD).
- **Quote** / selection-to-quote — cut from Phase 2 to keep the first slice simple; deferred with
  the Q&A slice above.
- **Summarized carried context** — Phase 2 carries a bounded window of the most recent turns and
  **drops** what falls out of it; summarizing older turns instead is a later upgrade behind the same
  context seam (Phase 2 TDD D6).
- **System-proposed path edits** — Aleph proposing changes unprompted from miss data, plus the
  destructive edit shapes (remove, reorder, touching engaged work): **Phase 4**, building on 2B's
  Proposal/Apply machinery.
- **Beat** / **Brief** / **Source** / **Cadence** / **Anchor day** / **Brief continuity** /
  **Skipped** — the analyst (**Phase 6**), defined in The analyst section above: **shipped and
  launched** ([PRD](prds/phase-6-analyst.md), [TDD](tdds/phase-6-analyst.md)), gated by
  `FeatureFlag.ANALYST`, which now defaults **on** after the dark-then-flip playbook
  ([deploy.md](deploy.md#launching-a-flagged-phase-al-270--al-370)).
  `FEATURE_FLAG_DEFAULTS=analyst:off` is the kill switch — it outranks the code default with no
  deploy and reaches admins too. No dedicated Nocturne mock, on the Phase 5 precedent (TDD §8) —
  the surfaces are specified against the existing tokens directly. A Brief's period genuinely is
  *since the last Brief* rather than a calendar slot,
  and **Skipped** genuinely is a first-class outcome (a `briefs` row with `kind = 'skipped'`,
  never a laundry slot for infrastructural failure) — both running, not merely decided.
  Reading a Brief is tracked (`briefs.read_at` and the `brief_read` event) but deliberately does
  not make an **Active day** or move a streak.
- **Brief prefetch** — making a Beat claimable a little before its Anchor day opens: **deferred**
  (PRD §7.1, Phase 6 TDD, "Not built"), unlike the rest of the analyst vocabulary above. Every
  first-slice Beat is researched while the learner waits; see **Cadence** and **Brief prefetch**
  in The analyst section for the reasoning.
- **Goal ring / daily minutes** — light gamification (**Phase 5**); **streaks
  shipped early, see the streaks PRD** ([PRD](prds/phase-5-streaks.md) ·
  [TDD](tdds/phase-5-streaks.md)), the same pull-forward move Phase 2B was.
  **Daily streak**, **Path streak**, **Active day** and **Best streak** above
  are built and **launched** — the `streaks` flag defaults on, having run the
  same dark-then-flip playbook as `tutor`/`shaping`, and stays registered as a
  kill switch.
- **Flow** / **Flow length** / **Flow scope** — the Flow section above: **built,
  shipped and default on** ([TDD](tdds/flow.md)). Unlike every flag above,
  Flow is **100% client-side** — no table, no route, no migration, gated purely
  in the client by `useFeatureFlag("flow")` rather than a router `404` — so the
  code default is now `FLAG_DEFAULTS[FeatureFlag.FLOW] = True` (#262).
  `FEATURE_FLAG_DEFAULTS=flow:off` outranks the code and admin defaults;
  an explicit per-user override still wins.
