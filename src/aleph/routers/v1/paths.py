"""Paths API: create/list/poll/retry/delete a learning path (AL-050, TDD §6).

The learner-facing surface over the generation orchestrator (§5.4). Layering
(CLAUDE.md): this router calls the ``services`` orchestrator + read seam + the
``repositories`` data layer — never the agents or the DB directly. Every route is
session-cookie protected (``get_current_user`` → ``401`` via the shared envelope)
and addresses by UUID; a resource owned by another learner reads as ``404``
(never ``403`` — its existence is not disclosed, TDD §6), resolved once by the
shared ``OwnedPath`` dependency.

**Trigger + poll (§5.4/D5).** ``POST /paths`` and ``POST /paths/{id}/retry``
*trigger* generation and return ``202`` immediately; the client polls
``GET /paths/{id}`` until ``status`` resolves (``ready``/``failed``/``refused``).
No route blocks on a model call. The poll target is itself a trigger: reading a
path spawns the same idempotent resume, so a chain lost to a crash self-heals
within one poll.

**The orchestrator is the module-level singleton** (``generation_orchestrator``):
AL-041's lifespan binds its ``spawn``/``model_slot`` seams in place, so importing
it here routes every background trigger through the task registry (strong refs,
shutdown cancel) and the process-wide concurrency semaphore. It is deliberately
not reconstructed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated
from uuid import UUID  # noqa: TC003 - FastAPI resolves route-param annotations.

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import (  # noqa: TC002 - FastAPI resolves annotations.
    AsyncSession,
)

from aleph import events
from aleph.authz import is_admin
from aleph.config import settings
from aleph.db import get_session
from aleph.dependencies import get_current_user, require_same_origin
from aleph.domains.material import MaterialKind
from aleph.domains.progression import resume_path
from aleph.dtos.account import SharedDTO
from aleph.dtos.material import MaterialDTO
from aleph.dtos.path_import import ImportPathRequest, ImportPathResponse
from aleph.dtos.paths import (
    CreatePathRequest,
    CreatePathResponse,
    LessonSummaryDTO,
    NextLessonDTO,
    PathDetailResponse,
    PathListResponse,
    PathProgressDTO,
    PathSourceDTO,
    PathSummaryDTO,
    UnitDTO,
    UpdatePathRequest,
    UpdateTeachingStyleRequest,
)
from aleph.models import (  # noqa: TC001 - FastAPI resolves annotations.
    Path,
    User,
)
from aleph.repositories import (
    LessonRepository,
    PathRepository,
)
from aleph.routers.v1.model_keys import ModelKeyRequired
from aleph.services import path_import, search_keys
from aleph.services.generation import generation_orchestrator
from aleph.services.material import (
    MaterialItem,
    MaterialSnapshot,
    MaterialUnreadableError,
    default_paper_reader,
    failure_details,
    read_snapshot,
)
from aleph.services.paths_read import load_path_detail
from aleph.services.public_profiles import PublicProfileService
from aleph.services.rate_limit import build_daily_rate_limiter
from aleph.services.retrieval import RetrievalUnavailableError

if TYPE_CHECKING:
    from aleph.domains.public_profiles import Credit
    from aleph.repositories import NextLesson, PathGenerationProgress
    from aleph.services.paths_read import PathDetailView

router = APIRouter(prefix="/api/v1", tags=["paths"])

CurrentUser = Annotated[User, Depends(get_current_user)]
Session = Annotated[AsyncSession, Depends(get_session)]


@dataclass(frozen=True)
class ModelOverrides:
    """A create request's validated outline/lesson model choices (AL-052, §5.3).

    ``None`` on a field means "use the configured default" — the orchestrator
    falls back to ``MODEL_DEFAULT``.
    """

    model_outline: str | None
    model_lesson: str | None


def validate_model_override(
    model_id: str | None, *, is_admin: bool, allowed: tuple[str, ...]
) -> str | None:
    """Enforce the picker rules on one requested model id (TDD §5.3, habagou).

    An absent override is always fine. Present, it is **admin-only** (the hidden
    picker is cosmetic; this is the real gate) and **allowlist-bound**:

    * a non-admin override → ``403 forbidden`` (checked first, so a non-admin
      never learns the allowlist shape);
    * an off-``MODEL_ALLOWLIST`` id → ``422 validation_error`` naming the allowed
      ids.

    Both render through the shared envelope (``app.py`` maps ``403``→``forbidden``
    and ``422``→``validation_error``).

    Public because Phase 2's tutor takes the same picker as a **per-message**
    override (§5.3) and the epic's rule is that shared rules are shared code:
    ``routers/v1/tutor.py`` imports this rather than respelling three lines that
    decide who may spend money on which model.
    """
    if model_id is None:
        return None
    if not is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="model selection requires an admin account",
        )
    if model_id not in allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"model must be one of: {', '.join(allowed)}",
        )
    return model_id


def resolve_model_overrides(
    body: CreatePathRequest, *, is_admin: bool, allowed: tuple[str, ...]
) -> ModelOverrides:
    """Validate both picker fields on a create request (AL-052, §5.3/D14).

    The single enforcement seam ``POST /paths`` calls before any billed work:
    each present override is admin-only and allowlist-bound (see
    :func:`validate_model_override`). Pure over ``(is_admin, allowed)`` so the rules
    are unit-testable without a request or DB (``tests/unit/test_model_picker``).
    """
    return ModelOverrides(
        model_outline=validate_model_override(
            body.model_outline, is_admin=is_admin, allowed=allowed
        ),
        model_lesson=validate_model_override(
            body.model_lesson, is_admin=is_admin, allowed=allowed
        ),
    )


def _path_not_found() -> HTTPException:
    """A ``404`` for a path the caller does not own or that does not exist.

    Ownership failures return ``404`` (not ``403``) so a learner cannot probe
    which UUIDs belong to others (TDD §6). Rendered through the shared envelope
    as ``{"error": {"code": "not_found", ...}}``.
    """
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="path not found")


async def get_owned_path(path_id: UUID, user: CurrentUser, session: Session) -> Path:
    """Resolve ``path_id`` only if it belongs to the caller, else ``404``.

    The single ownership seam behind ``GET``/``retry``/``DELETE`` (TDD §6): each
    resolves the owned row once through this dependency rather than repeating the
    fetch-or-404 triplet. ``get_current_user`` runs first, so an anonymous
    request is rejected with ``401`` before ownership is ever considered.
    """
    path = await PathRepository(session).get_for_user(path_id=path_id, user_id=user.id)
    if path is None:
        raise _path_not_found()
    return path


OwnedPath = Annotated[Path, Depends(get_owned_path)]


def _progress_dto(progress: PathGenerationProgress) -> PathProgressDTO:
    """Map the repository roll-up to its wire DTO.

    Explicit construction (not ``model_validate(from_attributes=True)``) is the
    single chosen mapping style here: it keeps the DTO decoupled from the
    ``PathGenerationProgress`` shape (whose ``total``/``generated`` are derived
    properties over ``by_state``) rather than binding the wire contract to it.
    """
    return PathProgressDTO(
        total_lessons=progress.total_lessons,
        generated_lessons=progress.generated_lessons,
        completed_lessons=progress.completed_lessons,
    )


@router.post(
    "/paths", status_code=status.HTTP_202_ACCEPTED, dependencies=[ModelKeyRequired]
)
async def create_path(
    body: CreatePathRequest, user: CurrentUser, session: Session
) -> CreatePathResponse:
    """Create a path and trigger its outline → ``202 {id}`` (W1; rate-limited).

    An admin may pin the outline/lesson model per-path via ``model_outline``/
    ``model_lesson`` (the picker, §5.3/D14). Those overrides are enforced
    **first** — admin-only (``403``), allowlist-bound (``422``) — so an
    unauthorized or off-allowlist request is rejected before any quota is spent;
    the validated choices travel on the persisted row so the DB-driven
    resume/reconcile routes the chosen model (§5.4/D6), not just the first task.

    ``guidance`` (CONTEXT.md: *Guidance*) is the learner's optional free text
    steering the outline's shape — a second generation input alongside
    ``topic``/``level``, passed straight through to the orchestrator, which
    persists it on the row so the outline (and any DB-driven re-run of it)
    reads it. There is no picker-style enforcement on it: unlike the model
    overrides it is available to every learner, not admin-gated. The optional
    ``teaching_style`` (CONTEXT.md: *Teaching style*) is persisted the same way
    and read by lesson generation.

    The daily per-account cap is then checked *before* the billed work (admins
    exempt, TDD §10); a breach raises ``429`` with the ``rate_limited`` envelope.
    On pass the orchestrator inserts the ``pending`` row, spawns the outline task,
    and returns immediately — the client polls ``GET /paths/{id}`` for the
    outcome.
    """
    admin = is_admin(user, settings)
    overrides = resolve_model_overrides(
        body, is_admin=admin, allowed=settings.allowlist_ids
    )
    limiter = build_daily_rate_limiter(session)
    await limiter.check_path_creation(user_id=user.id, is_admin=admin)
    # Credit only (Public profiles TDD D7): kept when the source is public now,
    # otherwise dropped and the create goes ahead exactly as without it.
    credit = await PublicProfileService(session).path_credit(body.source_path_id)
    # Web search and reading links run on the learner's own Exa key: without
    # one, refuse them up front rather than create a path that can't use them.
    # arXiv papers are read from arXiv itself, so they need no Exa key.
    if (
        body.search_outline
        or body.search_lessons
        or any(
            item.kind in (MaterialKind.ARTICLE, MaterialKind.DOCS)
            for item in body.material or ()
        )
    ):
        await search_keys.require_key(session, user)
    material = await _read_material(body, user, session)
    path = await generation_orchestrator.create_path(
        user_id=user.id,
        topic=body.topic,
        level=body.level,
        guidance=body.guidance,
        teaching_style=body.teaching_style,
        search_outline=body.search_outline,
        search_lessons=body.search_lessons,
        model_outline=overrides.model_outline,
        model_lesson=overrides.model_lesson,
        source_path_id=credit.item_id if credit is not None else None,
        material=material,
    )
    return CreatePathResponse(id=path.id)


async def _read_material(
    body: CreatePathRequest, user: User, session: AsyncSession
) -> MaterialSnapshot | None:
    """Read the request's Material before any path exists (CONTEXT.md).

    ``422`` with a coded reason per item when any item cannot be read, so the
    client can mark the item; ``503`` when the reader itself is unavailable,
    which is an outage and never an empty snapshot (Constitution §4).
    """
    if not body.material or body.material_mode is None:
        return None
    items = [
        MaterialItem(kind=item.kind, url=item.url, title=item.title, text=item.text)
        for item in body.material
    ]
    try:
        return await read_snapshot(
            items,
            body.material_mode,
            await search_keys.material_reader_for_user(session, user.id),
            default_paper_reader(),
        )
    except MaterialUnreadableError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, detail=failure_details(exc.failures)
        ) from exc
    except RetrievalUnavailableError as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Material can't be read right now. Try again in a few minutes.",
        ) from exc


@router.post("/paths/import", status_code=status.HTTP_201_CREATED)
async def import_path(
    body: ImportPathRequest, user: CurrentUser, session: Session
) -> ImportPathResponse:
    """Store a fully written path (``services/path_import.py``) -> ``201 {id}``.

    The content passes generation's own validators (``422`` naming the first
    rule broken and where) and counts against the daily path cap like
    ``POST /paths``. The path is ``ready`` with every lesson generated, so no
    model is ever called for it.
    """
    limiter = build_daily_rate_limiter(session)
    await limiter.check_path_creation(
        user_id=user.id, is_admin=is_admin(user, settings)
    )
    try:
        path = await path_import.import_path(
            session, settings, user_id=user.id, body=body
        )
    except path_import.ImportInvalidError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc
    return ImportPathResponse(id=path.id)


@router.get("/paths")
async def list_paths(user: CurrentUser, session: Session) -> PathListResponse:
    """The "Your paths" switcher: topic, level, status, progress, resume (§6).

    Three queries regardless of path count: the learner's paths (**most recently
    worked first**) with their **effective** status, a single grouped progress
    roll-up over all of them, and one ``DISTINCT ON`` for every path's available
    lesson. ``status`` is effective (a stale ``generating`` reads as ``failed``),
    matching the detail poll — so the switcher and the path view never disagree on
    a crashed outline.

    The ordering is the repository's (last activity desc, nulls last); this route
    does not re-sort. ``last_activity_at`` ships on each row from the same
    roll-up that produced the sort key, so the list and the field it is sorted
    by cannot drift apart.
    """
    paths = await PathRepository(session).list_for_user_with_effective_status(
        user_id=user.id
    )
    lessons = LessonRepository(session)
    path_ids = [path.id for path, _ in paths]
    summaries = await lessons.progress_summaries(path_ids)
    next_lessons = await lessons.next_lessons(path_ids)
    return PathListResponse(
        resume_path_id=resume_path(path_ids, next_lessons.keys()),
        paths=[
            PathSummaryDTO(
                id=path.id,
                topic=path.topic,
                title=path.display_title,
                level=path.level,
                status=effective_status,
                progress=_progress_dto(summaries[path.id]),
                last_activity_at=summaries[path.id].last_completed_at,
                next_lesson=_next_lesson_dto(next_lessons.get(path.id)),
                shared=path.shared,
            )
            for path, effective_status in paths
        ],
    )


def _next_lesson_dto(next_lesson: NextLesson | None) -> NextLessonDTO | None:
    """A path with nothing left to do carries no resume target (``None``)."""
    if next_lesson is None:
        return None
    return NextLessonDTO(
        id=next_lesson.id,
        title=next_lesson.title,
        position_in_path=next_lesson.position_in_path,
    )


async def path_source(session: AsyncSession, path: Path) -> Credit | None:
    """The path's Copy credit, re-checked on every read (TDD D7)."""
    return await PublicProfileService(session).path_credit(path.source_path_id)


def path_detail_response(
    path: Path, view: PathDetailView, *, source: Credit | None
) -> PathDetailResponse:
    """Translate the composed read-seam view + owned row to the wire DTO.

    Public because Phase 2B's **Apply** answers with the refreshed path in the
    same shape ``GET /paths/{id}`` does (TDD §5.6/§8: the client swaps its ghost
    rows for real rows by dropping the body into the outline query it already
    polls). One translation, so the two can never disagree about what a path
    looks like on the wire.
    """
    return PathDetailResponse(
        id=path.id,
        topic=path.topic,
        title=path.display_title,
        guidance=path.guidance,
        teaching_style=path.teaching_style,
        search_outline=path.search_outline,
        search_lessons=path.search_lessons,
        level=path.level,
        status=view.status,
        refusal_message=view.refusal_message,
        progress=_progress_dto(view.progress),
        units=[
            UnitDTO(
                id=unit.id,
                title=unit.title,
                summary=unit.summary,
                position=unit.position,
                lessons=[
                    LessonSummaryDTO(
                        id=lesson.id,
                        title=lesson.title,
                        position_in_path=lesson.position_in_path,
                        position_in_unit=lesson.position_in_unit,
                        generation_state=lesson.generation_state,
                        unlock_state=lesson.unlock_state,
                    )
                    for lesson in unit.lessons
                ],
            )
            for unit in view.units
        ],
        shared=path.shared,
        source=(
            PathSourceDTO(
                display_name=source.display_name,
                handle=source.handle,
                path_id=source.item_id,
            )
            if source is not None
            else None
        ),
        material_mode=path.material_mode,
        materials=[
            MaterialDTO(kind=item.kind, title=item.title, url=item.url)
            for item in view.materials
        ],
    )


@router.get("/paths/{path_id}")
async def get_path(path: OwnedPath, session: Session) -> PathDetailResponse:
    """Poll target: effective status, outline, per-lesson state + unlock, progress.

    Ownership is resolved by ``OwnedPath`` (``404`` otherwise). The composition —
    poll-as-trigger resume, effective status/refusal/progress snapshot, and the
    outline with each lesson's effective generation state and derived unlock
    state — lives in ``services.paths_read.load_path_detail`` (the read seam
    AL-051 reuses); this route only translates the result to the DTO. A ``None``
    view means the path was deleted between the ownership read and the poll (a
    raced delete) → ``404``.
    """
    view = await load_path_detail(session, generation_orchestrator, path.id)
    if view is None:
        raise _path_not_found()
    return path_detail_response(path, view, source=await path_source(session, path))


@router.patch("/paths/{path_id}")
async def update_path(
    body: UpdatePathRequest, path: OwnedPath, session: Session
) -> PathDetailResponse:
    """Rename a path's display label (CONTEXT.md: *Path title*).

    Display only: ``topic`` — the generation input — is never touched, and the
    rename itself writes only ``title``, nothing more (there is no other field
    to write, so there is nothing else this route could accidentally do —
    ``UpdatePathRequest``'s docstring). Ownership via ``OwnedPath`` (``404``
    for a path the caller does not own or that does not exist; ``401`` first
    for anonymous, same as every other route). Safe at **any** path status —
    ``pending``/``generating``/``ready``/``failed``/``refused`` all rename the
    same way, since renaming never touches the generation state machine.

    **Why the refresh.** ``path`` is the ORM instance ``OwnedPath`` loaded
    *before* this write. With SQLAlchemy's default ``synchronize_session``,
    the ORM-enabled Core ``UPDATE`` in
    :meth:`~aleph.repositories.paths.PathRepository.set_title` would in fact
    already patch ``path.title`` on commit — its ``WHERE`` is a
    Python-evaluatable literal-id equality, so the response would be correct
    even without this call. The explicit ``session.refresh(path)`` is kept
    anyway: it does not make this route depend on that ``synchronize_session``
    implementation detail (a future non-evaluatable criterion on ``set_title``
    would silently fall back to no synchronization), and it also picks up the
    DB-side ``updated_at`` the ``UPDATE`` just wrote.

    **The response is not just the rename.** It is built through the same
    read seam ``GET /paths/{id}`` uses (``load_path_detail`` below) — which is
    the poll-as-trigger (§5.4/D5): a rename spawns the same idempotent resume
    a ``GET`` would, including billable lesson generation to fill the prefetch
    window, if the path's generation state has work to resume. That is
    intentional (it matches ``GET``, which is also unlimited) and is why this
    route returns the same ``PathDetailResponse`` shape ``GET /paths/{id}``
    does (via the same ``load_path_detail`` + :func:`path_detail_response` the
    poll route uses) — the client drops the body straight into the query it
    already polls, exactly as Phase 2B's Apply does
    (``path_detail_response``'s docstring).
    """
    await PathRepository(session).set_title(path.id, title=body.title)
    await session.commit()
    await session.refresh(path)
    view = await load_path_detail(session, generation_orchestrator, path.id)
    if view is None:
        raise _path_not_found()
    return path_detail_response(path, view, source=await path_source(session, path))


@router.put("/paths/{path_id}/teaching-style")
async def update_teaching_style(
    body: UpdateTeachingStyleRequest, path: OwnedPath, session: Session
) -> PathDetailResponse:
    """Replace or clear a path's Teaching style (CONTEXT.md: *Teaching style*).

    **Forward-only.** The write is the whole effect: nothing is reset or
    regenerated. Lesson generation reads the column when each lesson runs, so
    lessons generated after this commit use the new style, and lessons already
    written (including ones prefetched ahead of the learner) keep theirs.

    Ownership via ``OwnedPath`` (``404`` otherwise); safe at any path status.
    Answers with the same ``PathDetailResponse`` ``GET /paths/{id}`` does, built
    through the same read seam, for the same reasons ``update_path`` gives.
    """
    await PathRepository(session).set_teaching_style(
        path.id, teaching_style=body.teaching_style
    )
    await session.commit()
    await session.refresh(path)
    view = await load_path_detail(session, generation_orchestrator, path.id)
    if view is None:
        raise _path_not_found()
    return path_detail_response(path, view, source=await path_source(session, path))


@router.put("/paths/{path_id}/shared", dependencies=[Depends(require_same_origin)])
async def set_path_shared(
    body: SharedDTO, path: OwnedPath, user: CurrentUser, session: Session
) -> SharedDTO:
    """Show or hide this path on the owner's Public profile (TDD §4).

    Ownership via ``OwnedPath`` (``404`` for another learner's path); the
    Origin check guards a write that publishes data (SR 5).
    """
    await PublicProfileService(session).set_path_shared(path.id, shared=body.shared)
    return SharedDTO(shared=body.shared)


@router.post(
    "/paths/{path_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[ModelKeyRequired],
)
async def retry_path(
    path: OwnedPath, user: CurrentUser, session: Session
) -> CreatePathResponse:
    """Retry a ``failed`` outline → ``202 {id}`` (W8; trigger + poll; rate-limited).

    Ownership via ``OwnedPath`` (``404`` otherwise). This is a billed trigger that
    inserts no row, so it carries its **own** daily cap
    (``check_outline_generation``, admins exempt) *before* triggering — a breach
    raises ``429`` with the ``rate_limited`` envelope. The cap counts paths with
    an outline attempt today and bounds cross-path retry storms; a same-path retry
    loop is bounded only by claim serialization + client patience (see
    ``services.rate_limit``).

    On pass the re-claim is *triggered*, not awaited, through the orchestrator's
    public ``trigger_outline_retry`` (the registry-bound ``spawn`` seam create
    uses), so the request returns immediately and the client polls
    ``GET /paths/{id}`` for the result — never blocking the HTTP worker on a model
    call (§5.4/D5). ``retry_outline`` re-claims only a ``pending``/``failed``
    outline; on a terminal ``ready``/``refused``/fresh-``generating`` path the
    claim is a **silent no-op** (a refusal is terminal — the learner starts a new
    topic, §5.5), so a stray retry still returns ``202`` but changes nothing,
    rather than being an error to model in the route.
    """
    limiter = build_daily_rate_limiter(session)
    await limiter.check_outline_generation(
        user_id=user.id, is_admin=is_admin(user, settings)
    )
    generation_orchestrator.trigger_outline_retry(path.id)
    return CreatePathResponse(id=path.id)


@router.delete("/paths/{path_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_path(path: OwnedPath, session: Session) -> Response:
    """Hard-delete a path; the cascade tears down its whole tree (W5, §4).

    Ownership via ``OwnedPath`` (``404`` otherwise). ``DELETE paths`` cascades to
    units, lessons, quick checks, and attempts (ON DELETE CASCADE); other paths
    are untouched. Not undoable (the UI confirms); doubles as reset (CONTEXT.md).
    """
    await PathRepository(session).delete(path.id)
    await session.commit()
    # After the delete commits (W5, PRD §5.7). ``account_id`` comes off the owned
    # row rather than a separate ``CurrentUser`` dep — ownership is already proven.
    events.emit_path_deleted(account_id=path.user_id, path_id=path.id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
