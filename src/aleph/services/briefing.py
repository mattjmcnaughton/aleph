"""Briefing: the arrival drain, the claim, the research pipeline (TDD §3/§5.6).

This is AL-521 — **the phase's correctness heart** (epic #163). It is
``services/generation.py``'s pattern, one workload over (TDD §2's extension
map: "a new ``services/briefing.py`` in the same shape rather than a sixth
concern on a 1 250-line class"), never its object: :class:`BriefingService`
owns claim -> run -> persist -> emit (``brief_research_completed``, AL-540)
for one Beat's research run, exactly the shape
``GenerationOrchestrator`` already establishes.

**The two entry points, and how they compose (TDD §3, §5.6) — CORRECTED by
code-review FIX 1 on AL-521; the paragraph below describes the current,
fixed shape, not the TDD's original pseudocode ordering.**

* :meth:`BriefingService.drain_claimable` — the arrival trigger (D15). Reads
  the caller's own ``session`` (a side effect of a read the learner already
  wanted — listing or opening Beats), derives ``local_today`` **once** (D5,
  the single owner of "today" — the ``services/progress_read.py`` seam,
  reused), evaluates :func:`aleph.domains.cadence.is_claimable` per Beat
  (bounded by ``MAX_BEATS_PER_LEARNER``, and pre-filtered to claim-eligible
  research states — FIX 3, see
  :meth:`~aleph.repositories.beats.BeatRepository.list_claim_eligible_for_user`),
  and then, **for each claimable Beat, in order**: checks the research cap
  (FIX 4 — before *every* claim, not once for the whole drain; non-raising,
  see :func:`aleph.services.rate_limit.DailyRateLimiter.
  brief_research_capacity_available`), **claims it synchronously, in its own
  short transaction, and commits that transaction** (FIX 1's ordering; the
  transaction itself is second-pass code-review FIX C on AL-521, see below),
  and only then spawns :meth:`run_research` through the injected ``spawn``
  seam (``TaskRegistry``, unchanged) — passing the fence the claim just won.

  **Why the claim moved here (FIX 1).** The TDD's original ordering spawned
  first and claimed inside the spawned task. A Beat's pre-claim state
  (``idle``) is *also* its post-success state — unlike a path's ``pending``,
  which is a non-terminal poll state — and the detail poll
  (``lib/polling.ts``) stops on any terminal state, ``idle`` included. So the
  original ordering had a real window: the handler could drain, spawn, and
  return ``research_state: "idle"`` before the spawned task had been given
  the event loop to claim — the client's first poll would see a terminal
  state and never start polling, and the Brief would land with nothing on
  screen to show it. Claiming here, before the spawn, makes the response
  (and the request's own subsequent read, on the same session) deterministically
  ``researching``.

  **Claiming inside its own transaction, not the caller's (FIX C, second-pass
  code-review on AL-521, correcting the paragraph above).** FIX 1 required
  only that the claim be committed and visible before the spawn — under
  Postgres' default READ COMMITTED isolation, a commit on *any* connection is
  visible to the very next statement on *any other* connection, so that
  guarantee never needed to be a commit on the caller's own ``session``.
  Committing the caller's session was a second, unrequired effect: it broke
  the pattern every other claim in this codebase follows —
  ``services/generation.py::_claim_and_generate`` opens a short transaction via
  ``self._session_factory`` precisely so a service never commits a unit of
  work it does not own — and it is a real hazard once a router sits in front
  of this (AL-522): a handler that creates a Beat and then drains it would
  have the drain's commit make the Beat creation durable *mid-handler*, so a
  later failure (DTO construction, a cap check, the response envelope) could
  no longer be undone by the router's own rollback. The claim now runs
  through ``self._session_factory()`` — the exact shape
  :meth:`BriefingService._claim` (``run_research``'s self-claim path) and
  every fenced mark below already use — and the caller's ``session`` is used
  for reads only (the eligibility list, the cadence read, the rate-limit
  check). **One thing this does NOT fix by itself**: ``db.py``'s
  ``async_session``/``new_session`` are constructed with
  ``expire_on_commit=False``, which happens to keep any ORM identities the
  caller already holds from expiring when the claim's *own* session commits.
  That is what would otherwise be the other half of this hazard (a
  caller-held ``Beat`` instance going stale mid-handler); it holds today
  because of that one shared setting, not because this method arranges it,
  and should not be relied on if that setting ever changes.
* :meth:`BriefingService.run_research` — the pipeline target. Called two
  ways: with a pre-won ``fence`` (the arrival drain, above — the claim
  already happened, this method never re-claims) or with none (a direct
  call, e.g. tests and a future retry-driven entry point — self-claims
  exactly as before, permit-before-claim, ``run_outline_task``'s own
  ordering). Either way the permit (``MAX_CONCURRENT_BRIEF_RESEARCH``, D14)
  gates only the actual pipeline work (retrieval + the two model calls), never
  the claim itself. ``local_today`` rides the spawn (D4a): the Brief's
  ``published_on`` is the date the *arrival* decided, never one a background
  frame would have to re-derive.

**The pipeline inside one claimed run** (TDD §3's pseudocode, §5.3-§5.5):
plan (pure, ``services/retrieval.py::build_query_plan``) -> retrieve (I/O,
``services/retrieval.py::retrieve`` — **the only path from a ``Retriever`` to
a model**, see ``tests/unit/test_briefing_service.py``'s guard test) -> find
(model, ``agents/researcher.py``) -> gate (pure,
``domains/novelty.py::filter_new``) -> write (model, ``agents/analyst.py``)
-> validate (pure, the agents' own layer-2 validators, already run inside
``agent.run``) -> persist.

**Failure mapping is TDD §5.7's table, implemented row by row** — see each
branch's inline comment below; the load-bearing row is "zero documents after
the §5.2 filters -> failed, never Skipped", which is checked as its own
branch **before** the researcher is ever called (§5.7: "we found nothing to
read" is not "nothing happened").

**Two inherited contracts, satisfied here (not restated as new rules).**

1. ``AnalystDeps`` enforces at construction that every URL in every
   survivor's ``source_urls`` has a matching ``RetrievedDocument`` in
   ``documents``. Satisfied by filtering *this run's* retrieved documents to
   exactly the URLs any survivor cites (:func:`_documents_for_survivors`) —
   never a narrower "only new" set, and never the researcher's full batch
   unfiltered.
2. ``SkippedNote.detail`` is a sentence fragment; the service templates the
   "Nothing material since Brief #N" clause and owns the join
   (:func:`_render_skip_line`) — the Brief *number* never comes from the
   model (a model-invented "#4" is a provenance error nobody would catch).

**A Source's metadata is never model-written (TDD §5.5).** The writer emits
``cited_urls`` only; :func:`_materialize_sources` joins publisher/title/date
from the *retrieved* ``RetrievedDocument``s by URL, never from anything the
model said in prose — this is what the adversarial provenance test
(``tests/integration/test_briefing.py``) exercises directly.

**Open threads — bounded to the latest PUBLISHED Brief, decoupled from the
gate's input (code-review FIX 6 on AL-521, corrected again by second-pass
code-review FIX B — the paragraph below describes the current, fixed
source, not FIX 6's original "latest entry" one).**
``AnalystDeps.open_threads`` is built from ``BriefRepository.
latest_published``'s own ``claims`` — the latest PUBLISHED Brief's claims
only — never from ``prior_claims_for_beat`` (D9's own novelty-gate input, the
Beat's *whole* history), and, since FIX B, never from the latest *entry*
either. Three states this field can be wrong in, all now avoided:
**inverted** (the analyst prompt asking it to write about exactly the claims
the novelty gate just guaranteed it has no *new* evidence for — the gate's
whole job is dropping findings that restate them), **unbounded** (hundreds of
strings injected into the analyst prompt on an old, long-running Beat,
growing with the Beat's age rather than staying flat), and — FIX 6's own
defect, found by the second pass — **erased by the first quiet week and every
one after it**: a Skipped row's ``claims`` is always ``[]``
(``create_skipped``'s own shape), so bounding to the latest *entry* means
``open_threads`` goes empty the moment a single Skip happens and STAYS empty
through every consecutive Skip after it, because each Skip's own claims are
``[]`` too — exactly TDD §5.4's own motivating example (Brief #4's still-open
consultation) becoming unreachable after week 2, forever, on the single most
common path this feature has (a quiet Beat). Keying on the latest
**published** Brief instead keeps both of FIX 6's original goals (bounded —
one entry's claims, not the whole history; decoupled from the gate's own
input) while fixing this: a run of Skips carries the last real report's
claims forward through every one of them, exactly matching
``_render_skip_line``'s own ``latest_published_number`` — the two clauses of
one skip line, and the SkippedNote flowing under them, now share one data
source rather than two that quietly drift apart. ``latest_published`` is
already loaded once per run (see :meth:`_load_context`), so this costs no
extra query; the old, now-redundant ``BriefRepository.
latest_entry_claims_for_beat`` read is gone.

**A Brief with no Sources is not publishable — enforced at the persist
boundary (FIX 5).** ``_materialize_sources``'s own defensive ``continue``
(a cited URL with no matching document) can degenerate to ``[]``; that ``[]``
must never reach :meth:`_persist_published` — see the guard in
:meth:`_run_claimed`, just before the publish branch.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import structlog

from aleph import events
from aleph.agents.analyst import (
    AnalystDeps,
    SkippedNote,
    build_analyst_agent,
    build_analyst_prompt,
)
from aleph.agents.outline import Refusal
from aleph.agents.researcher import (
    ResearcherDeps,
    build_researcher_agent,
    build_researcher_prompt,
)
from aleph.authz import is_admin as user_is_admin
from aleph.config import settings as global_settings
from aleph.db import new_session
from aleph.domains.cadence import is_claimable
from aleph.domains.novelty import filter_new
from aleph.models import BeatResearchState
from aleph.repositories import BeatRepository, BriefRepository, NewSource
from aleph.repositories.users import UserRepository
from aleph.services.generation import AGENT_LEVEL, usage_tokens
from aleph.services.model_keys import resolve_for_user
from aleph.services.notifications import NotificationService, notification_service
from aleph.services.openrouter import resolve_model
from aleph.services.rate_limit import build_daily_rate_limiter
from aleph.services.retrieval import (
    RetrievalUnavailableError,
    build_query_plan,
    retrieve,
)

if TYPE_CHECKING:
    import uuid
    from collections.abc import Callable, Coroutine, Sequence
    from contextlib import AbstractAsyncContextManager
    from datetime import date
    from typing import Any

    from pydantic_ai.models import Model
    from sqlalchemy.ext.asyncio import AsyncSession

    from aleph.agents.researcher import Finding, RetrievedDocument
    from aleph.config import Settings
    from aleph.models import Level
    from aleph.services.retrieval import Retriever

    SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]
    Spawn = Callable[[Coroutine[Any, Any, Any]], Any]
    ResolveModel = Callable[[str], Model]
    # The seam ``services/lifecycle.py`` wraps to enforce D14's OWN bound
    # (``MAX_CONCURRENT_BRIEF_RESEARCH``) — never ``max_concurrent_generations``
    # (``GenerationOrchestrator``'s own ``ModelSlot``, a *different* semaphore
    # so research can never starve lesson generation). Same shape otherwise:
    # entering the context manager for the span of one claim + pipeline run.
    ModelSlot = Callable[[], AbstractAsyncContextManager[Any]]

logger = structlog.get_logger(__name__)

# Learner-facing failure text (``services/generation.py``'s advisory 9
# precedent verbatim): never the raw provider/exception text, which is logged
# with full context instead. Stored on ``beats.research_error`` and, per the
# TDD §6 payload sketch, never rendered on the wire beyond a generic label —
# kept generic anyway, the same discipline every pipeline in this codebase
# follows for its DB-column error text.
_RETRIEVAL_FAILED_MESSAGE = "Couldn't reach sources. Please retry."
_NO_DOCUMENTS_MESSAGE = "Couldn't reach sources. Please retry."
_RESEARCH_TIMEOUT_MESSAGE = "Research timed out. Please retry."
_RESEARCH_FAILED_MESSAGE = "Research failed. Please retry."
# FIX 5 (AL-521 review): the persist-boundary guard's own message — a Brief
# with no Sources is not publishable (TDD §5.5/§5.7), distinguished from the
# generic failure text so an operator reading `research_error` can tell this
# branch from an ordinary pipeline failure without the DB row leaking any
# model/provider internals.
_NO_SOURCES_MESSAGE = "Couldn't verify any sources. Please retry."
# FIX 9 (AL-521 review): a programming-error invariant violation (AnalystDeps
# construction, an unrecognized Level) is not a provider blip — see the
# dedicated except clause in `_run_claimed`. Still generic/non-leaky (no
# exception text, no stack trace) so nothing internal reaches a learner-facing
# render; the distinguishing detail lives in the structured log instead
# (`brief_research_invariant_violation`).
# FIX F (second-pass code review on AL-521): reworded — this failure is
# documented (`_InvariantViolationError`'s docstring) as one that "will fail
# IDENTICALLY on every retry", so the old "Please retry." text was inviting a
# retry that burns retrieval plus a full researcher model call and a cap unit
# before failing at the same line again. No other wording change: still
# generic, still no internals.
_INVARIANT_VIOLATION_MESSAGE = "Research couldn't finish because of an internal error."


class _InvariantViolationError(Exception):
    """Wraps a ``ValueError``/``KeyError`` raised while constructing
    ``AnalystDeps`` or resolving ``AGENT_LEVEL[context.level]`` — second-pass
    code-review FIX E on AL-521, narrowing FIX 9's original
    ``except (ValueError, KeyError)`` clause.

    FIX 9's clause was meant to catch invariant violations
    (``AnalystDeps.__post_init__``'s ``ValueError``, an unrecognized
    ``Level``'s ``KeyError``) but, spanning the *whole* pipeline ``try``
    block, also caught anything else that happened to raise a ``ValueError``
    subclass along the way — and ``pydantic_core.ValidationError`` is exactly
    that, as is ``json.JSONDecodeError``. Both are reachable inside the
    guarded block: ``retrieve()`` runs there, and a real ``Retriever`` parses
    a provider payload and constructs ``RetrievedDocument``s from it. A
    malformed or truncated search-API response — the textbook provider blip
    that MIGHT succeed on retry — was therefore being logged and stored as an
    invariant violation ("internal error"), exactly the misclassification
    this fix exists to keep out of that bucket.

    Only :meth:`BriefingService._run_claimed`'s two named call sites raise
    this (each wraps its own ``ValueError``/``KeyError`` and re-raises this
    type, preserving the original via ``__cause__``); nothing else in the
    pipeline can, so catching this type instead of the bare exception classes
    is the whole fix. Learner-facing behavior is unchanged either way (both
    branches still resolve to ``failed``) — this is observability-only, but
    it is the signal an operator reads the first day a provider hiccups.
    """


class _ContextLoadError(Exception):
    """Wraps any exception :meth:`BriefingService._load_context` raises,
    carrying the Beat's ``account_id`` when it was already resolved before
    the failure (FIX 1, code-review on AL-540).

    **Why this exists.** ``_load_context`` — and the entire persist section
    at the tail of :meth:`BriefingService._run_claimed` — used to sit
    OUTSIDE every ``try``/``except`` in that method. An exception from either
    one (a Neon pool blip mid-query, mid-transaction) escaped straight to
    :meth:`BriefingService.run_research`'s own blanket handler, which marks
    the run ``failed`` **without emitting** ``brief_research_completed`` —
    proven by a probe that monkeypatches a context-load or persist-stage call
    to raise and observes ``state=failed, events=0``. Every Phase 6 query
    (`brief_skip_rate.sql`'s ``total_runs``, `brief_read_rate.sql`'s
    denominator, `cost_per_read_brief.sql`'s spend) is blind to a run that
    resolves this way, and the blindness is correlated with infra trouble —
    exactly when the dashboard is being read.

    This type is what lets a context-load failure route through the same
    :meth:`~BriefingService._fail` every other failure branch in the pipeline
    already uses: by the time ``_load_context`` raises past the point where
    it has fetched the Beat row, ``beat.user_id`` is already known, so it
    rides along on this exception rather than being lost. The one case with
    genuinely no ``account_id`` to carry — the Beat's own fetch failing, or
    the Beat having vanished — mirrors the existing "Beat vanished" branch's
    reasoning: there is no account to stamp an event with, so only the DB
    mark happens, exactly as that branch already accepts.
    """

    def __init__(self, account_id: uuid.UUID | None) -> None:
        super().__init__("context load failed")
        self.account_id = account_id


class _UnconfiguredRetriever:
    """The default ``Retriever`` until AL-523's ``ExaRetriever`` ships.

    Constructing :class:`BriefingService` must do no I/O and never fail — the
    ``generation_orchestrator`` precedent — so
    this is what keeps the module-level singleton importable before a live
    retrieval adapter exists. Calling it raises immediately rather than
    returning ``[]``: a silent empty result here would be indistinguishable
    from "genuinely no results", which is exactly the conflation
    ``services/retrieval.py``'s own "a miss raises" rule (§5.2) exists to
    prevent — extended here to "no adapter is even wired". A caller (a test,
    or AL-522/523's eventual production wiring) always passes a real
    ``retriever=`` explicitly.
    """

    async def search(
        self, queries: Sequence[str], *, since: date | None = None
    ) -> list[RetrievedDocument]:
        del queries, since
        msg = (
            "BriefingService has no live Retriever configured — AL-523's "
            "ExaRetriever has not shipped yet. Construct "
            "BriefingService(retriever=...) explicitly (a "
            "StubRetriever in tests, ExaRetriever in production once it lands)."
        )
        raise RetrievalUnavailableError(msg)


@dataclass(frozen=True)
class _ResearchContext:
    """Everything one claimed research run needs, loaded from the DB once.

    ``prior_claims`` and ``open_thread_claims`` are deliberately two
    different reads (FIX 6, code-review on AL-521, corrected by second-pass
    FIX B): ``prior_claims`` is D9's own novelty-gate input, the Beat's
    *whole* claim history; the analyst's ``open_threads`` is built from
    ``open_thread_claims`` instead — the latest **PUBLISHED** Brief's claims
    only (``BriefRepository.latest_published(...).claims``), never the latest
    *entry*'s, since an entry may be a Skipped row whose claims are always
    ``[]``. See the module docstring's "Open threads" section for why the two
    fields must not be the same list, and why "latest entry" was wrong.
    """

    account_id: uuid.UUID
    topic: str
    guidance: str | None
    level: Level
    model_research: str | None
    model_brief: str | None
    last_entry_on: date | None
    prior_urls: frozenset[str]
    prior_claims: tuple[str, ...]
    open_thread_claims: tuple[str, ...]
    latest_published_number: int | None


@dataclass
class _RunStats:
    """The §15 funnel, accumulated as one claimed run progresses (AL-540).

    Every field is the **best-known value at the point the run stopped** —
    initialized to zero/``0`` and filled in as each pipeline stage
    completes, never backfilled after the fact. A run that fails before the
    researcher is ever called (e.g. zero documents after §5.2's filters)
    genuinely never produced any findings or survivors, so ``0`` there is
    the honest count, not a placeholder standing in for "unknown" — exactly
    :func:`~aleph.events.emit_brief_research_completed`'s own contract.

    ``started`` is a ``time.perf_counter()`` mark taken at the top of
    :meth:`BriefingService.run_research`, **before the ``MAX_CONCURRENT_
    BRIEF_RESEARCH`` permit is even acquired** (FIX 2, code-review on
    AL-540 — corrected from an earlier version that took the mark after the
    permit, inside :meth:`_run_claimed`). TDD §9 answers "Wait tolerance's
    duration half" with this field — the learner watches the researching
    state through the semaphore wait, not just the pipeline that follows it,
    so a third arrival queued behind a full permit pool has that queueing
    counted here too. Still "the run", never "the request" (the arrival that
    spawned this task already returned before this object existed).
    """

    started: float
    queries: int = 0
    documents_retrieved: int = 0
    documents_after_filters: int = 0
    findings: int = 0
    survivors: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    def record_raw_documents(self, count: int) -> None:
        """The ``retrieve()`` callback target (``record_raw_count``) — a
        bound method so ``retrieve()`` needs no knowledge of ``_RunStats``,
        only a plain ``Callable[[int], None]``."""
        self.documents_retrieved = count

    def add_usage(self, run: object) -> None:
        """Add one model call's token usage to the running total — the two
        calls a claimed run can make (researcher, analyst) are summed,
        because D14a's cost ceiling is arithmetic over the whole run."""
        prompt, completion, total = usage_tokens(run)
        self.prompt_tokens += prompt
        self.completion_tokens += completion
        self.total_tokens += total

    def elapsed_ms(self) -> int:
        return round((time.perf_counter() - self.started) * 1000)


def _local_today(tz_offset_minutes: int, now: datetime | None) -> date:
    """The arrival's local day (D5) — ``services/progress_read.py``'s exact
    arithmetic, reused rather than re-derived: ``(now - offset).date()``.
    """
    resolved_now = now if now is not None else datetime.now(UTC)
    return (resolved_now - timedelta(minutes=tz_offset_minutes)).date()


def _render_skip_line(prior_published_number: int | None, detail: str) -> str:
    """Render a Skipped rail line from the templated clause + the model's
    fragment (TDD §5.4, ``agents/analyst.py``'s ``SkippedNote`` contract).

    ``detail`` is a sentence *fragment* — no leading capital, no terminal
    period — meant to continue after an em dash; the Brief *number* the
    templated clause names is never model-written (a hallucinated "#4" is a
    provenance error nobody would catch), so it is threaded in here from
    ``BriefRepository.latest_published`` instead.

    Four cases, matching the class docstring exactly:

    - A prior published Brief exists and ``detail`` is non-empty: joined with
      " — " ("Nothing material since Brief #4 — the consultation is still
      open").
    - A prior published Brief exists and ``detail`` is empty: the templated
      clause alone, with no dangling " — ".
    - No prior published Brief (a first-ever run that skips) and ``detail``
      is non-empty: ``detail`` alone — there is no Brief number to name.
    - Neither: the empty string. ``briefs.skip_line`` is ``NOT NULL`` (the
      ``ck_briefs_skipped_shape`` CHECK), so "nothing to say" renders as
      ``""``, never ``NULL``.
    """
    prefix = (
        f"Nothing material since Brief #{prior_published_number}"
        if prior_published_number is not None
        else ""
    )
    if prefix and detail:
        return f"{prefix} — {detail}"
    return prefix or detail


def _documents_for_survivors(
    documents: Sequence[RetrievedDocument], survivors: Sequence[Finding]
) -> list[RetrievedDocument]:
    """The ``AnalystDeps.documents`` this run's survivors are allowed to cite.

    **Inherited contract 1** (earlier tickets' reviews): ``AnalystDeps``
    enforces at construction that every URL in every survivor's
    ``source_urls`` has a matching ``RetrievedDocument``. Satisfied here by
    filtering *this run's* retrieved ``documents`` down to exactly the URLs
    any survivor cites — never the researcher's full batch unfiltered (which
    would let the analyst cite a finding the novelty gate dropped) and never
    a narrower "only new" set (which would raise: the researcher's own
    validator means a finding can only cite what it read *this* run, so a
    surviving finding's URLs are always a subset of ``documents`` — including
    a URL cited before, if the finding also cites a genuinely new one, per
    ``domains/novelty.py``'s "every URL already cited" — not "any" — rule).
    """
    survivor_urls = {url for finding in survivors for url in finding.source_urls}
    return [document for document in documents if document.url in survivor_urls]


def _materialize_sources(
    cited_urls: Sequence[str], documents: Sequence[RetrievedDocument]
) -> list[NewSource]:
    """``brief_sources`` rows, joined from the *retrieved* documents by URL.

    **A Source's metadata is never model-written** (TDD §5.5): the writer's
    ``BriefBody.cited_urls`` are bare URLs, and publisher/title/publication
    date are read off the matching ``RetrievedDocument`` here — never parsed
    from anything the model said in prose. A cited URL with no matching
    document (structurally unreachable given ``AnalystDeps``'s own
    construction-time invariant, TDD §5.4/§5.5) or a document ``retrieve()``
    somehow left undated (also unreachable: §5.2 drops undated documents
    before any model sees them) is skipped defensively rather than raised —
    this function never invents a Source's metadata from nothing.

    **Deduplicated, preserving first-occurrence order (FIX 5, code review on
    AL-521).** ``cited_urls`` is a plain ``list[str]`` with no uniqueness
    guarantee anywhere upstream of here — neither agent's own validator
    checks for repeats — so a model listing the same URL twice would
    otherwise become two ``brief_sources`` rows citing the same URL at two
    different positions (``UNIQUE (brief_id, position)`` does not catch that:
    the two positions are distinct) and the Sources block would render the
    same Source twice. A repeated URL is folded to its first occurrence
    before the join below.
    """
    by_url = {document.url: document for document in documents}
    sources: list[NewSource] = []
    seen: set[str] = set()
    for url in cited_urls:
        if url in seen:
            continue
        seen.add(url)
        document = by_url.get(url)
        if document is None or document.published_on is None:
            continue
        sources.append(
            NewSource(
                url=document.url,
                publisher=document.publisher,
                title=document.title,
                published_on=document.published_on,
            )
        )
    return sources


class BriefingService:
    """Drives one Beat's research run through claim -> pipeline -> persist.

    Constructed with injectable seams — ``session_factory``, ``spawn``,
    ``resolve_model_fn``, ``retriever``, ``config`` — exactly
    ``GenerationOrchestrator``'s shape (TDD §2:
    "reuse the pattern, not the code"), so tests swap ``_spawn`` for a
    drainable collector, ``_resolve_model`` for the deterministic stub, and
    ``_retriever`` for a ``StubRetriever``/fake, the same
    way ``tests/integration/conftest.py``'s ``CollectingSpawn``/``stub_resolver``
    already do for lesson generation.
    """

    def __init__(
        self,
        *,
        session_factory: SessionFactory = new_session,
        spawn: Spawn = asyncio.create_task,
        resolve_model_fn: ResolveModel = resolve_model,
        config: Settings = global_settings,
        retriever: Retriever | None = None,
        research_timeout_seconds: float | None = None,
        stale_after_seconds: float | None = None,
        model_slot: ModelSlot = contextlib.nullcontext,
        notifications: NotificationService = notification_service,
    ) -> None:
        self._session_factory = session_factory
        self._notifications = notifications
        self._spawn = spawn
        self._resolve_model = resolve_model_fn
        self._config = config
        # The runtime seams ``services/lifecycle.py`` rebinds in the app
        # lifespan (mirrors ``GenerationOrchestrator.bind_runtime``): the
        # spawn (-> the SAME ``TaskRegistry`` generation uses, TDD §2's
        # "the registry ... reused as-is") and the model slot (-> D14's OWN
        # semaphore, never generation's). Defaults are unbound production
        # values so the service is fully usable — and testable — with no
        # lifecycle at all.
        self._model_slot = model_slot
        self._base_spawn = spawn
        self._base_model_slot = model_slot
        self._retriever: Retriever = (
            retriever if retriever is not None else _UnconfiguredRetriever()
        )
        # The runtime seam AL-52x's production wiring rebinds (see
        # ``bind_runtime``/``reset_runtime`` below): the construction-time
        # retriever — a real one if a caller passed one (tests), the loud
        # ``_UnconfiguredRetriever`` otherwise — is what shutdown restores.
        self._base_retriever = self._retriever
        self._timeout = (
            research_timeout_seconds
            if research_timeout_seconds is not None
            else config.brief_research_timeout_seconds
        )
        self._stale = (
            stale_after_seconds
            if stale_after_seconds is not None
            else config.brief_research_stale_after_seconds
        )

    # -- runtime wiring (services/lifecycle.py) ----------------------------- #

    def bind_runtime(
        self,
        *,
        spawn: Spawn,
        model_slot: ModelSlot,
        retriever: Retriever | None = None,
    ) -> None:
        """Rebind the spawn, model-slot, and (optionally) retriever seams.

        Mirrors ``GenerationOrchestrator.bind_runtime`` exactly, including
        the "mutate in place" reasoning: ``services/lifecycle.py`` calls this
        on the module-level :data:`briefing_service` singleton, so a rebind
        of the module attribute would not reach references already imported.

        ``retriever`` closes the AL-521/AL-523 handoff gap: production
        wiring (``services/lifecycle.py``) passes a live ``ExaRetriever``
        when ``EXA_API_KEY`` is configured, leaving ``_UnconfiguredRetriever``
        bound (its loud raise, TDD §5.7) when it is not — startup must
        succeed either way (TDD §12). ``None`` (the default) leaves whatever
        is already bound untouched, so a caller that only wants to rebind
        ``spawn``/``model_slot`` (existing tests) is unaffected.
        """
        self._spawn = spawn
        self._model_slot = model_slot
        if retriever is not None:
            self._retriever = retriever

    def reset_runtime(self) -> None:
        """Restore the unbound construction-time seams (lifespan shutdown)."""
        self._spawn = self._base_spawn
        self._model_slot = self._base_model_slot
        self._retriever = self._base_retriever

    # -- repository construction ---------------------------------------------#

    def _beats(self, session: AsyncSession) -> BeatRepository:
        return BeatRepository(session, stale_after_seconds=self._stale)

    async def trigger_initial(
        self,
        beat_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        local_today: date,
        is_admin: bool = False,
    ) -> None:
        """Claim only the newly deployed Beat, never drain its siblings."""
        async with self._session_factory() as session:
            await UserRepository(session).lock_by_id(user_id)
            beat = await self._beats(session).lock(beat_id)
            if beat is None or beat.user_id != user_id:
                return
            # A racing tick may already have settled this new Beat. Do not
            # turn its healthy idle state into a second initial run.
            if await BriefRepository(session).last_published_on_by_beat([beat_id]):
                return
            limiter = build_daily_rate_limiter(session, config=self._config)
            if not await limiter.brief_research_capacity_available(
                user_id=user_id, is_admin=is_admin
            ):
                return
            fence = await self._beats(session).claim_research(beat_id)
            await session.commit()
        if fence is not None:
            self._spawn(self.run_research(beat_id, local_today, fence=fence))

    # -- the arrival drain (TDD §5.6/D15) ------------------------------------ #

    async def drain_claimable(
        self,
        session: AsyncSession,
        *,
        user_id: uuid.UUID,
        tz_offset_minutes: int,
        is_admin: bool = False,
        now: datetime | None = None,
    ) -> None:
        """Evaluate cadence for ``user_id``'s Beats, claim what is due, and
        spawn its research — claim-before-spawn (code-review FIX 1 on
        AL-521; see the module docstring's "how they compose" section for
        why this ordering matters).

        Runs against the caller's own ``session`` (the read the learner
        already wanted — TDD §5.6/§7's "a GET with a side effect"):
        ``local_today`` is derived exactly once (D5) and carried into every
        spawned :meth:`run_research` call (D4a) — never re-derived by the
        background frame that eventually runs it.

        Bounded by ``MAX_BEATS_PER_LEARNER`` (D14) and pre-filtered to
        claim-eligible research states (FIX 3, via ``BeatRepository.
        list_claim_eligible_for_user`` — a Beat already ``researching``,
        ``failed``, or ``refused`` never reaches the cadence check at all).
        For each Beat the cadence still says is due, **in order**: the
        research rate cap is checked (FIX 4 — before *this* claim, not once
        for the whole drain, so capacity spent by an earlier claim in this
        same loop is reflected before the next one; non-raising — hitting
        ``RATE_LIMIT_BRIEF_RESEARCH_PER_DAY`` degrades to "no more research
        this time" rather than turning a beats-list ``GET`` into a ``429``,
        TDD §7's explicit rule, and stops the whole loop rather than
        skipping just that Beat, since the cap can only ever get tighter as
        the loop claims more), then the Beat is claimed **synchronously, in
        its own short transaction via ``self._session_factory()``, and
        committed there** (FIX 1's ordering, corrected by second-pass
        code-review FIX C on AL-521 — see the class docstring's "Claiming
        inside its own transaction" note for why the caller's own ``session``
        is never the one committed) before the spawn ever happens — and only
        a WON claim is spawned (:meth:`run_research`, passed the fence this
        call just won). The claim is still durable and visible before the
        spawn (FIX 1's own requirement): Postgres' default READ COMMITTED
        isolation means a commit on *any* connection is visible to the very
        next statement on *any other* connection, including this session's
        own subsequent reads, so committing the caller's session was never
        required for that guarantee. A lost claim (raced by a concurrent
        drain, or a state that changed between the eligibility read above and
        now) spawns nothing at all — FIX 3's other half, on top of the
        query-level filter above.
        """
        local_today = _local_today(tz_offset_minutes, now)
        beats_repo = self._beats(session)
        beats = await beats_repo.list_claim_eligible_for_user(
            user_id=user_id, limit=self._config.max_beats_per_learner
        )
        if not beats:
            return

        last_entries = await BriefRepository(session).last_published_on_by_beat(
            [beat.id for beat in beats]
        )
        claimable_ids = [
            beat.id
            for beat in beats
            if is_claimable(
                last_entries.get(beat.id), beat.anchor_weekday, today=local_today
            )
        ]
        if not claimable_ids:
            return

        limiter = build_daily_rate_limiter(session, config=self._config)
        for beat_id in claimable_ids:
            if not await limiter.brief_research_capacity_available(
                user_id=user_id, is_admin=is_admin
            ):
                return
            # FIX C (second-pass code review on AL-521): the claim runs in
            # its OWN short transaction, on a session this service opened and
            # owns — never a commit on the CALLER's session. See the class
            # docstring's "Claiming inside its own transaction" note.
            async with self._session_factory() as claim_session:
                fence = await self._beats(claim_session).claim_research(beat_id)
                await claim_session.commit()
            if fence is None:
                # Lost the race (a concurrent drain claimed it first, or its
                # state changed since the eligibility read above) — never
                # spawn a task for a claim that did not win (FIX 1/FIX 3).
                continue
            self._spawn(self.run_research(beat_id, local_today, fence=fence))

    # -- the explicit retry claim (POST /beats/{id}/retry, D3, AL-522) ------- #

    async def trigger_retry(self, beat_id: uuid.UUID, local_today: date) -> None:
        """Claim synchronously, then fire-and-forget the pipeline alone
        (code-review FIX 9 on AL-530, correcting this method's original
        all-in-one-spawned shape).

        The router's public entry point for ``POST /beats/{id}/retry`` — the
        **only** path that re-claims a real ``failed`` run (D3). The claim
        itself — ``claim_research_for_retry``, a fast, atomic ``UPDATE`` on
        its own short transaction (never the caller's session, the drain's
        own ``FIX C`` shape in :meth:`drain_claimable`) — is **awaited
        here**, before this coroutine returns, so it is durable and visible
        by the time it does. Only the actual pipeline (retrieval + the two
        model calls) is handed to the spawn seam; the claim is not, on
        purpose. This is what lets the router re-read the Beat *after*
        awaiting this call and see ``researching`` rather than the stale,
        pre-claim ``failed`` its own request started with — the identical
        fix ``_drain`` + ``session.refresh`` already gives the two ``GET``
        routes (AL-522's own code-review FIX 1). Before this fix the claim
        rode inside the spawned task alongside the pipeline
        (``GenerationOrchestrator.trigger_outline_retry``'s shape, copied one
        step too far): the request routinely returned before the claim had
        even run, so its ``202`` body still read ``failed`` — worse than the
        paths precedent it copied, because the Beats arrival drain
        deliberately never re-claims a ``failed`` Beat, so a client reading
        a terminal-looking ``failed`` body stops polling for good.

        Home Screen T8 rechecks capacity while holding the account lock, in
        the same transaction as the claim. This serializes retries with job
        and initial claims and preserves the account -> Beat lock order.

        A lost race (the Beat already resolved by a concurrent caller, or
        its state changed since the router read it) is a silent no-op,
        mirroring ``retry_outline``'s own posture — nothing is spawned for a
        claim that did not win.
        """
        async with self._session_factory() as session:
            current = await self._beats(session).get(beat_id)
            if current is None:
                return
            # Same account -> Beat lock order as initial and scheduled claims.
            # Serialize budget checks too; a retry racing a job cannot overspend.
            user = await UserRepository(session).lock_by_id(current.user_id)
            current = await self._beats(session).lock(beat_id)
            if (
                user is None
                or current is None
                or current.research_state != BeatResearchState.FAILED
            ):
                return
            await build_daily_rate_limiter(
                session, config=self._config
            ).check_brief_research_retry(
                user_id=user.id, is_admin=user_is_admin(user, self._config)
            )
            fence = await self._beats(session).claim_research_for_retry(beat_id)
            await session.commit()
        if fence is None:
            return
        self._spawn(self.run_research(beat_id, local_today, fence=fence))

    # -- the claimed pipeline (TDD §3/§5.3-§5.5/§5.7) ------------------------ #

    async def run_research(
        self,
        beat_id: uuid.UUID,
        local_today: date,
        *,
        fence: datetime | None = None,
    ) -> None:
        """Plan -> retrieve -> find -> gate -> write -> persist, against an
        already-claimed Beat.

        ``fence`` is the claim token :meth:`drain_claimable` already won
        (code-review FIX 1 on AL-521) — the normal production path from the
        arrival trigger. When ``fence`` is ``None`` (a direct call — tests,
        and a future retry-driven entry point) this method self-claims
        first, exactly as it always has: the permit
        (``MAX_CONCURRENT_BRIEF_RESEARCH``, D14) is acquired **before** the
        claim — ``run_outline_task``'s own reasoning, one workload over — and
        the claim itself is the atomic, idle-or-stale-only ``UPDATE`` reused
        unchanged from ``repositories/beats.py`` (D3); a lost race is a
        silent no-op. Either way, the permit gates only the pipeline work
        itself (retrieval + the two model calls) — never the claim, which
        FIX 1 requires to already be resolved (or resolved here) before any
        model or retrieval I/O begins.

        **The clock starts here, before the permit is even acquired** (FIX 2,
        code-review on AL-540 — corrected from an earlier version that
        started it inside ``_run_claimed``, after the permit was already
        held). ``duration_ms`` is supposed to answer "how long does the
        learner watch the researching state" (TDD §9); with
        ``MAX_CONCURRENT_BRIEF_RESEARCH`` at 2, a third concurrent arrival
        can queue on the semaphore for most of the 180s timeout before this
        method's body ever runs, and the old mark reported a healthy ~40s for
        that run regardless — exactly backwards for a metric whose entire job
        is catching a saturated pool.

        Any escape from the claimed body (an infra blip after the model ran,
        a persist error) is recorded ``failed`` — and, since AL-540's FIX 1,
        emits ``brief_research_completed`` with an ``outcome="failed"`` too,
        not just marked silently — by :meth:`_run_claimed`'s own outer guard.
        The blanket ``except Exception`` here stays as the last-resort
        fallback (mirroring ``run_outline_task``'s own invariant: this method
        never leaks an unretrieved exception, and a row never wedges in
        ``researching`` until the stale window when a fenced mark could have
        recorded the real cause) — it is best-effort and does **not** itself
        emit, since by the time an exception reaches here ``_run_claimed``
        has already tried to mark and emit under the same fence.
        """
        started = time.perf_counter()
        async with self._model_slot():
            if fence is None:
                fence = await self._claim(beat_id)
                if fence is None:
                    return
            try:
                await self._run_claimed(
                    beat_id, local_today, fence=fence, started=started
                )
            except Exception:
                logger.exception("brief_research_task_failed", beat_id=str(beat_id))
                with contextlib.suppress(Exception):
                    await self._mark_failed(beat_id, fence, _RESEARCH_FAILED_MESSAGE)

    async def _claim(self, beat_id: uuid.UUID) -> datetime | None:
        async with self._session_factory() as session:
            fence = await self._beats(session).claim_research(beat_id)
            await session.commit()
        return fence

    async def _run_claimed(
        self,
        beat_id: uuid.UUID,
        local_today: date,
        *,
        fence: datetime,
        started: float,
    ) -> None:
        # AL-540: "the run", never "the request" — `started` is a mark
        # `run_research` already took before this run's `MAX_CONCURRENT_
        # BRIEF_RESEARCH` permit was even acquired (FIX 2, code-review), so
        # duration_ms covers the semaphore wait, context load, and persist —
        # everything the learner actually watches through.
        stats = _RunStats(started=started)
        # FIX 1 (code-review on AL-540): `_load_context` is wrapped here so a
        # context-load failure routes through `_fail` and emits, exactly like
        # every other branch below — see `_ContextLoadError`'s own docstring
        # for the defect this closes (previously: `state=failed, events=0`).
        try:
            context = await self._load_context(beat_id)
        except _ContextLoadError as exc:
            logger.exception("brief_research_context_load_failed", beat_id=str(beat_id))
            if exc.account_id is not None:
                await self._fail(
                    beat_id,
                    fence,
                    _RESEARCH_FAILED_MESSAGE,
                    account_id=exc.account_id,
                    stats=stats,
                )
            else:
                # No Beat row was ever resolved (the vanished-beat precedent
                # just below) — no account_id survives to stamp an event
                # with, so only the DB mark happens.
                await self._mark_failed(beat_id, fence, _RESEARCH_FAILED_MESSAGE)
            return
        if context is None:
            # The Beat vanished (deleted) between the claim and now — a
            # referential-breakage case with no row left to mark, mirroring
            # ``services/generation.py``'s own vanished-lesson posture. No
            # ``account_id`` survives to stamp an event either.
            logger.warning("brief_research_beat_vanished", beat_id=str(beat_id))
            return
        account_id = context.account_id

        try:
            async with asyncio.timeout(self._timeout):
                # -- plan (pure) + retrieve (I/O, D14a's ONLY cost ceiling) -- #
                plan = build_query_plan(
                    context.topic,
                    context.guidance,
                    since=context.last_entry_on,
                    max_queries=self._config.brief_retrieval_max_queries,
                )
                stats.queries = len(plan.queries)
                documents = await retrieve(
                    self._retriever,
                    plan,
                    max_documents=self._config.brief_retrieval_max_documents,
                    text_budget_chars=self._config.brief_retrieval_text_budget_chars,
                    record_raw_count=stats.record_raw_documents,
                )
                stats.documents_after_filters = len(documents)

                # §5.7's LOAD-BEARING row: zero documents after the §5.2
                # filters is a FAILED run, never Skipped — checked, and
                # returned on, before the researcher is ever called. "We
                # found nothing to read" is not "nothing happened" (PRD
                # §4.2); every other system in this codebase treats an empty
                # result as an empty success, and this is deliberately not
                # one of them.
                if not documents:
                    await self._fail(
                        beat_id,
                        fence,
                        _NO_DOCUMENTS_MESSAGE,
                        account_id=account_id,
                        stats=stats,
                    )
                    return

                # -- find (model): documents -> Findings | Refusal ---------- #
                researcher_deps = ResearcherDeps(
                    topic=context.topic,
                    guidance=context.guidance,
                    documents=documents,
                )
                researcher_run = await build_researcher_agent().run(
                    build_researcher_prompt(researcher_deps),
                    deps=researcher_deps,
                    model=await resolve_for_user(
                        self._resolve_model,
                        context.model_research
                        if context.model_research is not None
                        else self._config.model_default,
                        account_id,
                        session_factory=self._session_factory,
                        config=self._config,
                    ),
                )
                stats.add_usage(researcher_run)
                research_output = researcher_run.output
                if isinstance(research_output, Refusal):
                    # PRD §2's safety branch: terminal, never retried — an
                    # over-the-boundary Topic is not an infrastructural
                    # failure (TDD D3).
                    if await self._mark_refused(
                        beat_id, fence, research_output.message
                    ):
                        self._emit_research_completed(
                            account_id=account_id,
                            beat_id=beat_id,
                            outcome="refused",
                            stats=stats,
                        )
                    return

                stats.findings = len(research_output.findings)

                # -- gate (pure, D9): Skipped is "no survivors", computed
                # here and nowhere else --------------------------------------
                survivors = filter_new(
                    research_output.findings,
                    context.prior_urls,
                    context.prior_claims,
                )
                stats.survivors = len(survivors)
                analyst_documents = _documents_for_survivors(documents, survivors)

                # -- write (model): survivors -> BriefBody | SkippedNote ---- #
                # FIX 6 (AL-521 review), corrected by second-pass FIX B:
                # `open_threads` comes from `open_thread_claims` (the latest
                # PUBLISHED Brief's claims, bounded) — NEVER `prior_claims`
                # (D9's own, unbounded gate input, used above) and never the
                # latest ENTRY's (a Skipped row's claims are always `[]`).
                # See the module docstring's "Open threads" section.
                #
                # FIX E (second-pass code review on AL-521): this
                # construction — the ONLY place `AnalystDeps.__post_init__`'s
                # `ValueError` or `AGENT_LEVEL[...]`'s `KeyError` can
                # originate — is wrapped in its own try/except and re-raised
                # as `_InvariantViolationError`, narrower than catching
                # `(ValueError, KeyError)` across the whole pipeline below
                # (see `_InvariantViolationError`'s docstring for why that was too
                # broad).
                try:
                    analyst_deps = AnalystDeps(
                        topic=context.topic,
                        level=AGENT_LEVEL[context.level],
                        guidance=context.guidance,
                        documents=analyst_documents,
                        survivors=survivors,
                        open_threads=list(context.open_thread_claims),
                    )
                except (ValueError, KeyError) as exc:
                    raise _InvariantViolationError(str(exc)) from exc
                analyst_run = await build_analyst_agent().run(
                    build_analyst_prompt(analyst_deps),
                    deps=analyst_deps,
                    model=await resolve_for_user(
                        self._resolve_model,
                        context.model_brief
                        if context.model_brief is not None
                        else self._config.model_default,
                        account_id,
                        session_factory=self._session_factory,
                        config=self._config,
                    ),
                )
                stats.add_usage(analyst_run)
        except RetrievalUnavailableError:
            # §5.7's first row: visible, retryable, never a published Brief
            # and never Skipped.
            await self._fail(
                beat_id,
                fence,
                _RETRIEVAL_FAILED_MESSAGE,
                account_id=account_id,
                stats=stats,
            )
            return
        except TimeoutError:
            await self._fail(
                beat_id,
                fence,
                _RESEARCH_TIMEOUT_MESSAGE,
                account_id=account_id,
                stats=stats,
            )
            return
        except _InvariantViolationError as exc:
            # FIX 9 (AL-521 review), narrowed by second-pass FIX E: a
            # PROGRAMMING-error invariant violation, not a provider blip —
            # `AnalystDeps.__post_init__`'s `ValueError` (an invariant its
            # author deliberately made loud: "failing here, before a single
            # model call, is the whole point") and `AGENT_LEVEL[context.
            # level]`'s `KeyError` both land here rather than in the blanket
            # handler below. Catching `_InvariantViolationError` specifically
            # (rather than the bare `(ValueError, KeyError)` FIX 9 originally
            # used) is what keeps a provider-shaped `ValueError` subclass
            # raised from inside `retrieve()` or an agent's `.run()` —
            # `pydantic_core.ValidationError`, `json.JSONDecodeError` — out of
            # this branch: only `_InvariantViolationError`'s own two call sites
            # can raise it, so nothing upstream can land here by accident.
            # The blanket handler stays (it is the house pattern, and
            # `failed` is not auto-claimable, TDD D3, so a bug here cannot
            # become an infinitely-retried billed run) — but a contract
            # breach that will fail IDENTICALLY on every retry deserves to be
            # distinguishable from an infra blip that might not. Logged under
            # its own event name, with the ORIGINAL exception's TYPE (via
            # `__cause__` — never its message, avoiding internals in a
            # structured log field that is not this codebase's operator-only
            # surface either) so an operator can tell the two apart; the
            # stored `research_error` is a differently-worded but equally
            # generic, non-leaky message — nothing here reaches a
            # learner-facing render (AL-522) any more specifically than the
            # ordinary failure text does.
            cause = exc.__cause__
            logger.exception(
                "brief_research_invariant_violation",
                beat_id=str(beat_id),
                error_type=type(cause).__name__ if cause is not None else "unknown",
            )
            await self._fail(
                beat_id,
                fence,
                _INVARIANT_VIOLATION_MESSAGE,
                account_id=account_id,
                stats=stats,
            )
            return
        except Exception:  # noqa: BLE001 - §5.5/§5.7: any agent/infra error -> failed
            # Covers a researcher/analyst retry-budget exhaustion
            # (``UnexpectedModelBehavior``) alongside any other provider or
            # infra error — §5.7's "writer exhausts validator retries ->
            # failed" row, generalized the way ``run_outline_task``'s own
            # blanket ``except Exception`` is.
            logger.exception("brief_research_pipeline_failed", beat_id=str(beat_id))
            await self._fail(
                beat_id,
                fence,
                _RESEARCH_FAILED_MESSAGE,
                account_id=account_id,
                stats=stats,
            )
            return

        # -- persist (§5.4/§5.5/§5.6): the ONLY output that survived
        # validation determines the branch; no partial Brief is ever written.
        #
        # FIX 1 (code-review on AL-540): `_render_skip_line`,
        # `_persist_skipped`, `_materialize_sources`, and `_persist_published`
        # — the whole persist section — used to sit OUTSIDE every try/except
        # in this method, so a persist-stage exception (a Neon pool blip mid-
        # transaction) escaped straight to `run_research`'s blanket handler,
        # which marks the run failed WITHOUT emitting (proof: a probe that
        # monkeypatches a persist method to raise observed `state=failed,
        # events=0`). `account_id` is already known here (the context load
        # above succeeded), so a persist-stage failure can now route through
        # `_fail` and get its event, exactly like the pipeline's own failure
        # branches above.
        #
        # The emit call for a SUCCESSFUL persist stays OUTSIDE this try
        # (below): a raising telemetry sink there must not re-mark an
        # already-published Brief as failed — the property the reviewer
        # already cleared for this branch. It is safe to leave unguarded
        # regardless: `_mark_failed`'s own atomic fence-and-state `UPDATE`
        # (`WHERE research_state = RESEARCHING AND research_started_at =
        # fence`) is a no-op the instant the Beat has moved to `idle`, so even
        # an accidental second `_fail` call here could never flip a genuinely
        # published Brief back to failed, and `_fail`'s own
        # `if await self._mark_failed(...):` guard means that no-op mark
        # never triggers a second, contradicting event either (no double-
        # emission on a lost/already-resolved fence).
        result = analyst_run.output
        try:
            if isinstance(result, SkippedNote):
                skip_line = _render_skip_line(
                    context.latest_published_number, result.detail
                )
                persisted = await self._persist_skipped(
                    beat_id, fence, local_today=local_today, skip_line=skip_line
                )
                outcome = "skipped"
            else:
                sources = _materialize_sources(result.cited_urls, documents)
                if not sources:
                    # FIX 5 (AL-521 review): "a Brief with no Sources is not
                    # publishable" (TDD §5.5/§5.7), enforced at the PERSIST
                    # boundary rather than merely assumed true because
                    # upstream invariants make it currently-true.
                    # Structurally unreachable today — `AnalystDeps`'s
                    # construction-time invariant plus both agents' output
                    # validators already guarantee a non-empty, resolvable
                    # `cited_urls` — which is exactly why this is a hard
                    # guard rather than trusting `_materialize_sources`'s own
                    # defensive `continue`: that `continue` turns the one
                    # observable symptom (a cited URL with no matching
                    # document) into silence, and silence here would mean a
                    # zero-Source Brief gets PUBLISHED.
                    logger.error(
                        "brief_research_zero_sources_at_persist",
                        beat_id=str(beat_id),
                        cited_url_count=len(result.cited_urls),
                    )
                    await self._fail(
                        beat_id,
                        fence,
                        _NO_SOURCES_MESSAGE,
                        account_id=account_id,
                        stats=stats,
                    )
                    return
                number = (context.latest_published_number or 0) + 1
                persisted = await self._persist_published(
                    beat_id,
                    fence,
                    local_today=local_today,
                    number=number,
                    title=result.title,
                    body_markdown=result.body_markdown,
                    claims=[finding.claim for finding in survivors],
                    sources=sources,
                )
                outcome = "published"
        except Exception:  # noqa: BLE001 - FIX 1: any persist-stage error -> failed, WITH the event
            logger.exception("brief_research_persist_failed", beat_id=str(beat_id))
            await self._fail(
                beat_id,
                fence,
                _RESEARCH_FAILED_MESSAGE,
                account_id=account_id,
                stats=stats,
            )
            return

        if persisted:
            self._emit_research_completed(
                account_id=account_id, beat_id=beat_id, outcome=outcome, stats=stats
            )
        else:
            # Lost the fence between the model call and the persist (a stale
            # re-claim raced in) — the loser drops silently, mirroring
            # ``GenerationOrchestrator._persist_outline``'s own rollback-and-
            # drop for the identical race. No event either: the winner of the
            # race already emitted (or will emit) its own
            # ``brief_research_completed`` — the ``outline_generated``
            # fenced-win precedent.
            logger.warning("brief_research_lost_fence_on_persist", beat_id=str(beat_id))

    # -- context load (own session, TDD §5.3/§5.4's inputs) ------------------ #

    async def _load_context(self, beat_id: uuid.UUID) -> _ResearchContext | None:
        """Load ``_ResearchContext``, or ``None`` if the Beat vanished.

        **Any other failure raises** :class:`_ContextLoadError` (FIX 1,
        code-review on AL-540), never a bare exception — everything after the
        Beat's own fetch runs inside its own ``try`` so the wrapped error
        still carries ``beat.user_id`` for the caller to stamp a failed-run
        event with. See :class:`_ContextLoadError`'s own docstring for why.
        """
        async with self._session_factory() as session:
            beat = await self._beats(session).get(beat_id)
            if beat is None:
                return None
            try:
                briefs = BriefRepository(session)
                last_entries = await briefs.last_published_on_by_beat([beat_id])
                prior_urls = await briefs.prior_source_urls_for_beat(beat_id)
                prior_claims = await briefs.prior_claims_for_beat(beat_id)
                # FIX 6 (AL-521 review), corrected by second-pass FIX B: a
                # SEPARATE, bounded read from `prior_claims` above (D9's own,
                # deliberately unbounded gate input) — but bounded to the
                # latest PUBLISHED Brief's claims, never the latest ENTRY's
                # (a Skipped row's claims are always `[]`, D2).
                # `latest_published` already answers `latest_published_number`
                # below, so this costs no extra query. See
                # `_ResearchContext`'s docstring.
                latest_published = await briefs.latest_published(beat_id)
                open_thread_claims = (
                    tuple(latest_published.claims)
                    if latest_published is not None
                    else ()
                )
                return _ResearchContext(
                    account_id=beat.user_id,
                    topic=beat.topic,
                    guidance=beat.guidance,
                    level=beat.level,
                    model_research=beat.model_research,
                    model_brief=beat.model_brief,
                    last_entry_on=last_entries.get(beat_id),
                    prior_urls=frozenset(prior_urls),
                    prior_claims=tuple(prior_claims),
                    open_thread_claims=open_thread_claims,
                    latest_published_number=(
                        latest_published.number
                        if latest_published is not None
                        else None
                    ),
                )
            except Exception as exc:
                # FIX 1 (code-review on AL-540): `beat` is already resolved
                # at this point, so its `user_id` survives into
                # `_ContextLoadError` for `_run_claimed` to stamp a failed-run
                # event with, instead of the error escaping this method as a
                # bare exception no caller can attribute to an account.
                raise _ContextLoadError(account_id=beat.user_id) from exc

    # -- fenced marks (own session each, TDD §5.4's short-transaction
    # discipline, mirrored from ``GenerationOrchestrator``) ------------------ #

    async def _mark_failed(
        self, beat_id: uuid.UUID, fence: datetime, error: str
    ) -> bool:
        async with self._session_factory() as session:
            ok = await self._beats(session).mark_failed(
                beat_id, fence=fence, error=error
            )
            await self._commit_or_rollback(session, ok=ok)
        return ok

    async def _fail(
        self,
        beat_id: uuid.UUID,
        fence: datetime,
        error: str,
        *,
        account_id: uuid.UUID,
        stats: _RunStats,
    ) -> None:
        """:meth:`_mark_failed`, plus the ``failed`` ``brief_research_completed``
        (AL-540).

        **Every one of TDD §5.7's failure branches that has an ``account_id``
        to stamp routes through here** — including, since code-review FIX 1
        on AL-540, the context-load and persist-stage failures that used to
        mark a run failed silently, with no event at all (the earlier
        docstring here claimed this was already universally true; a probe
        monkeypatching a persist method or a context-load query to raise
        proved it false: `state=failed, events=0`). The one case that still
        cannot come through here is the same one that predates this fix —
        the Beat vanishing before any account is ever resolved (see
        :meth:`_run_claimed`'s vanished-beat branch and
        :class:`_ContextLoadError`'s own docstring) — because there is
        genuinely no account to stamp an event with, not because this method
        was skipped.

        Emitted only on a fenced win, the ``outline_generated``/
        ``lesson_generated`` precedent: a lost race's mark is a silent no-op
        (:meth:`_mark_failed` returns ``False``), and so is its event — the
        winner of that race reports its own outcome. This is also what makes
        it safe for FIX 1's new persist-stage ``except`` block to call this
        unconditionally on any persist error: if the persist actually
        succeeded and only a later step raised, the Beat is already ``idle``,
        so the atomic fence-and-state ``UPDATE`` inside :meth:`_mark_failed`
        matches zero rows and no double mark, and no double event, ever
        happens.
        """
        if await self._mark_failed(beat_id, fence, error):
            self._emit_research_completed(
                account_id=account_id, beat_id=beat_id, outcome="failed", stats=stats
            )

    @staticmethod
    def _emit_research_completed(
        *, account_id: uuid.UUID, beat_id: uuid.UUID, outcome: str, stats: _RunStats
    ) -> None:
        """The one call site every terminal branch of :meth:`_run_claimed`
        funnels through (AL-540) — ``duration_ms`` is read off ``stats`` here,
        as late as possible, so it reflects the full run up to (and
        including) the fenced mark/persist that just resolved it."""
        events.emit_brief_research_completed(
            account_id=account_id,
            beat_id=beat_id,
            outcome=outcome,
            duration_ms=stats.elapsed_ms(),
            queries=stats.queries,
            documents_retrieved=stats.documents_retrieved,
            documents_after_filters=stats.documents_after_filters,
            findings=stats.findings,
            survivors=stats.survivors,
            prompt_tokens=stats.prompt_tokens,
            completion_tokens=stats.completion_tokens,
            total_tokens=stats.total_tokens,
        )

    async def _mark_refused(
        self, beat_id: uuid.UUID, fence: datetime, message: str
    ) -> bool:
        async with self._session_factory() as session:
            ok = await self._beats(session).mark_refused(
                beat_id, fence=fence, message=message
            )
            await self._commit_or_rollback(session, ok=ok)
        return ok

    @staticmethod
    async def _commit_or_rollback(session: AsyncSession, *, ok: bool) -> None:
        if ok:
            await session.commit()
        else:
            await session.rollback()

    async def _persist_published(
        self,
        beat_id: uuid.UUID,
        fence: datetime,
        *,
        local_today: date,
        number: int,
        title: str,
        body_markdown: str,
        claims: Sequence[str],
        sources: Sequence[NewSource],
    ) -> bool:
        """Mark ``idle`` then insert the published Brief, atomically.

        The mark runs **first**, mirroring
        ``GenerationOrchestrator._persist_outline``: a lost fence (a stale
        re-claim slipped in) makes ``mark_idle`` return ``False``, so this
        rolls back *before* inserting a Brief the loser has no business
        writing, rather than racing a winner's own insert.
        """
        async with self._session_factory() as session:
            marked = await self._beats(session).mark_idle(beat_id, fence=fence)
            if not marked:
                await session.rollback()
                return False
            brief = await BriefRepository(session).create_published(
                beat_id=beat_id,
                number=number,
                published_at=datetime.now(UTC),
                published_on=local_today,
                title=title,
                body_markdown=body_markdown,
                claims=claims,
                sources=sources,
            )
            await session.commit()
            brief_id = brief.id
        # Outside the publication transaction. Even an injected notifier failure
        # must not escape into the research pipeline's persist-stage _fail path.
        try:
            await self._notifications.brief_published(brief_id)
        except Exception:
            NotificationService._log_failure()
        return True

    async def _persist_skipped(
        self,
        beat_id: uuid.UUID,
        fence: datetime,
        *,
        local_today: date,
        skip_line: str,
    ) -> bool:
        """Mark ``idle`` then insert the Skipped entry, atomically (see
        :meth:`_persist_published`'s docstring for the ordering reason)."""
        async with self._session_factory() as session:
            marked = await self._beats(session).mark_idle(beat_id, fence=fence)
            if not marked:
                await session.rollback()
                return False
            await BriefRepository(session).create_skipped(
                beat_id=beat_id,
                published_at=datetime.now(UTC),
                published_on=local_today,
                skip_line=skip_line,
            )
            await session.commit()
            return True


# A module-level default instance, mirroring ``generation_orchestrator``:
# production wiring constructed once, cheaply
# (no I/O — ``build_researcher_agent``/``build_analyst_agent`` bind no model,
# TDD D7), that ``services/lifecycle.py`` binds and the beats router imports
# directly. Its ``retriever`` starts as the safe, import-time-inert
# ``_UnconfiguredRetriever`` placeholder — ``services/lifecycle.py::start``
# rebinds it to a live ``ExaRetriever`` when ``EXA_API_KEY`` is configured
# (the AL-521/AL-523 handoff gap this closes), and ``stop`` restores this
# placeholder so a Beat's research fails loudly rather than silently if the
# app is ever used with the lifecycle un-started.
briefing_service = BriefingService()
