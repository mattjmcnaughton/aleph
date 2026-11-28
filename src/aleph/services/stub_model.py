"""Deterministic stub model for CI/e2e (TDD §12, D9).

A pydantic-ai :class:`~pydantic_ai.models.function.FunctionModel` injected at the
model-resolution seam (``services/openrouter.py`` resolves the ``stub`` id to
it). It drives the *real* agents unchanged, producing schema-valid outline and
lesson outputs **deterministically from the topic string** — so the same topic
always yields the same path, and Playwright can drive a real server process whose
models happen to be the stub.

It distinguishes outline and lesson generation by the shape
of the agent's output tool(s): an outline agent's union (``PathOutline |
Refusal``) registers a tool carrying ``units`` (and one carrying ``message``); a
lesson agent registers one carrying ``read_passage``.

**Sentinel topics force branches** (making W7/W8 first-class, repeatable tests):

- ``[force-outline-failure]`` — the outline call raises (path → ``failed``).
- ``[force-refusal]``          — the outline returns the ``Refusal`` branch.
- ``[force-lesson-failure:N]`` — the lesson call raises **only** when generating
  ``position_in_path == N`` (lesson N → ``failed``).
- ``[force-lesson-error]`` — the generated passage embeds a canonical *false*
  claim and keys its Quick check to it (Phase 2, W16; see below).
- ``[force-visual-probe]`` — lesson 1's **Visual** is a hostile sandbox probe
  (:data:`VISUAL_PROBE_SOURCE`) instead of the compound-interest slider.

**Lesson visuals (docs/tdds/lesson-visuals.md).** Lesson **1** of every stub
path — and only lesson 1 — carries one interactive visual
(:data:`COMPOUND_VISUAL_SOURCE`, a compound-interest slider) fenced as
```visual visual-1 in place of one body paragraph, so the word band and every
other passage construct hold. Position 1 rather than every lesson keeps later
lessons byte-identical to before and gives Playwright and local dev a
deterministic visual on the first lesson any journey opens. Under
``[force-visual-probe]`` the same slot carries a probe that tries to reach the
parent page, cookies, storage and the network from inside the sandbox and
writes what happened into its own DOM for the e2e suite to read.

**Phase 2 — the streamed branch (TDD §11, D10).** The tutor runs the streaming
path exclusively, so the same model also carries a ``stream_function``
(:func:`_stub_stream`). It emits a deterministic reply — seeded from the
question text with the same :func:`_seed` trick — as several text deltas, and
echoes a recognizable slice of the stub's own Read passage
(:func:`stub_passage_slice`) so e2e can assert groundedness *structurally*: the
reply names the lesson's own words. Because the two branches never overlap (the
sync branch answers outline/lesson generation, the streamed branch answers tutor
turns), the stream function does **no** output-schema dispatch.

Its sentinels live in the **question text** and are stripped from the output,
and are as stateless as Phase 1's — no run counters, they always fire:

- ``[force-tutor-failure]``  — raises after two deltas, mid-stream, with deltas
  still owed (exercises the discard-partial path).
- ``[force-tutor-refusal]``  — streams :data:`TUTOR_REFUSAL_REPLY` verbatim.
- ``[force-tutor-check]``    — emits a ``pose_tutor_check`` tool call carrying
  :func:`build_stub_tutor_check`'s deterministic payload. The call is emitted
  **by name** because ``agents/tutor.py`` (AL-210) is being built in parallel
  and does not exist yet — not because the import would break layering (a
  service may import agents; this module already imports
  ``aleph.agents.lesson``). The round trip through the real tool is AL-220's
  integration concern.
- ``[force-lesson-error]``   — a *topic* sentinel on the lesson branch above,
  observed by the stream branch: seeing :data:`LESSON_ERROR_FALSE_CLAIM` in the
  assembled prompt, the reply corrects the lesson, attributes the difference,
  and says what the Quick check expects (CONTEXT.md *contradiction handling*).

**Phase 2B — shaping (TDD §11, D12).** The shaping conversation runs the *same*
streamed branch as the tutor (a second agent, one stream function), so four more
question-text sentinels ride the same rules — stateless, stripped, always firing:

- ``[force-proposal-add]``     — emits a ``propose_path_edit`` tool call carrying
  :func:`build_stub_addition_proposal`'s deterministic 2-lesson **Addition** at
  ``first_shapeable_position``.
- ``[force-proposal-revise]``  — emits the same call carrying
  :func:`build_stub_revision_proposal`'s deterministic **Revision** of the first
  unengaged lesson, whose instruction is :data:`SHAPING_REVISION_INSTRUCTION`.
- ``[force-shaping-decline]``  — streams :data:`SHAPING_DECLINED_EDIT_REPLY`
  verbatim (the **declined edit**, W20's assertion target).
- ``[force-shaping-failure]``  — raises after two deltas, mid-stream, with deltas
  still owed (the discard-partial path, as ``[force-tutor-failure]``).

The proposal call's name is now **imported** from ``agents/shaper.py`` (AL-310),
which registers it — AL-302 emitted it by name while that module was being built
in parallel, exactly as AL-202 did for ``pose_tutor_check`` before AL-220
unwound it. One definition, imported.

Contract with AL-310/AL-311 (the shaping prompt): the deps block states the
engagement boundary **as data** (TDD §5.1), and the stub reads two markers out of
it:

- ``first_shapeable_position=<N>`` — §5.1's ``ShapingCaps.first_shapeable_position``,
  which that section already precomputes "so the prompt states the boundary as data".
- ``first_shapeable_lesson_id=<uuid>`` — the id of the lesson *at* that position.
  This one **extends** §5.1: its ``ShapingDigestEntry`` lists unit/lesson title,
  ``position_in_path``, unlock state, ``engaged`` and ``outcome``, but no id — yet a
  ``revise_lesson`` operation names its target *by id*, so the digest has to carry
  one for a Revision to be expressible at all. AL-310 added it
  (``agents/shaper.py``'s ``ShapingDigestEntry.lesson_id``, rendered per lesson
  and as this marker by ``render_shaping_context``).

Both markers must be rendered as **plain text lines** — ``name=value`` or
``name: value``, one per line — the shape :func:`_marker_re` builds and the same
one ``position_in_path`` uses below. The regexes additionally tolerate the
JSON-serialized form (``"name": "value"``) so a deps block rendered as JSON cannot
trip a marker that would then fail *loudly* for a reason that looks like a stub
bug; plain lines remain the contract, and are what the tests exercise.

Presence is mandatory for the matching sentinel: a missing marker raises
:class:`StubModelForcedError` rather than defaulting, exactly as for
``position_in_path`` below — a silent default would propose an edit *before* the
boundary and fail validation for reasons that look like agent error rather than a
missing contract.

Contract with AL-321 (revisions, D7): apply stores the proposal's instruction on
the lesson as ``revision_instruction`` and the Phase 1 lesson prompt carries it
in a revision block. When the stub's own :data:`SHAPING_REVISION_INSTRUCTION`
appears in a lesson prompt, the regenerated passage embeds
:data:`REVISED_PASSAGE_MARKER` — the structural link W18 asserts on (the
instruction reached generation), with no Phase 1 orchestration change.

Contract with AL-032 (``position_in_path``): the lesson agent's prompt **must**
carry ``position_in_path=<N>`` (the total-order position, TDD §4) so the stub can
read the position it is generating. Two properties AL-032 must preserve:

- **Presence is mandatory, not optional.** When a lesson output schema is in
  play, a prompt with no parseable ``position_in_path=<N>`` raises
  :class:`StubModelForcedError` rather than silently defaulting — a silent
  default would map every lesson to position 1, so ``[force-lesson-failure:N]``
  would never fire for ``N != 1`` and continuity/prefetch bugs would hide.
- **First match wins, so it must be unique.** :func:`_read_position` takes the
  *first* ``position_in_path=<N>`` in the concatenated user text. If AL-032's
  prompt also serializes the outline (which names ``position_in_path`` per
  lesson), that serialization must not precede the authoritative value, or the
  stub will misparse. Decision for the handoff: keep the regex unanchored and
  make **uniqueness the prompt's contract** (documented here) rather than
  hard-anchoring to a line format the prompt author hasn't fixed yet.

**Phase 6 — the analyst (TDD §11, ticket AL-560).** Two more agents, one more
sentinel. ``agents/researcher.py`` registers a single output tool carrying
``findings`` (plus a ``message`` tool shared with ``agents/outline.py``'s
``Refusal`` — never dispatched to here, since e2e has no workflow that needs
the researcher to refuse); ``agents/analyst.py`` registers ``cited_urls``
(``BriefBody``) and ``detail`` (``SkippedNote``). Both dispatches build real
citations rather than inventing URLs: :func:`_extract_document_urls` reads the
bare ``https://…`` tokens straight off the prompt text — the researcher's own
document listing, or the analyst's finding/permitted-citation listing — so
every stub Finding and every stub Brief cites a URL this run's
``StubRetriever`` (``services/retrieval.py``) actually returned, the same
provenance discipline the real agents' validators enforce.

- ``[force-no-findings]`` — a *topic* sentinel (TDD §11): the researcher
  reports :class:`~aleph.agents.researcher.Findings` with an **empty** list —
  a legitimate result (that module's own docstring: "not itself the Skipped
  signal") — from documents this run genuinely, non-emptily retrieved. Never
  ``[force-retrieval-failure]`` (``services/retrieval.py::StubRetriever``,
  handled entirely at the retrieval seam, never reaching this module): that
  sentinel makes retrieval itself come back empty (TDD §5.7's FAILED "zero
  documents" row); this one lets retrieval succeed and empties the *findings*
  instead, so the run reaches ``domains/novelty.py::filter_new`` with nothing
  to admit and publishes **Skipped** — TDD §5.7's *third* row, not its
  second. The analyst dispatch never inspects this sentinel directly: it reads
  ``agents/analyst.py``'s own exported :data:`~aleph.agents.analyst.
  ANALYST_SURVIVORS_MARKER` (:data:`_ANALYST_HAS_SURVIVORS_MARKER` here is
  that same constant, imported rather than restated — see its own comment)
  back out of the prompt to decide ``BriefBody`` vs. ``SkippedNote``, exactly
  mirroring how the real pipeline decides — off ``AnalystDeps.survivors``,
  never off the topic.
"""

from __future__ import annotations

import hashlib
import json
import re
from functools import cache
from typing import TYPE_CHECKING, Literal, TypedDict

from pydantic_ai.messages import (
    ModelResponse,
    SystemPromptPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import DeltaToolCall, FunctionModel

from aleph.agents.analyst import (
    ANALYST_SURVIVORS_MARKER as _AGENT_ANALYST_SURVIVORS_MARKER,
)
from aleph.agents.analyst import BriefBody, SkippedNote
from aleph.agents.learning_summary import (
    LearningSummaryBody,
    Suggestion,
    SummaryArea,
)
from aleph.agents.lesson import GradingKey, LessonContent, QuickCheck, Visual
from aleph.agents.outline import LessonOutline, PathOutline, Refusal, UnitOutline
from aleph.agents.path_draft import (
    ANSWERS_BLOCK,
    IDEA_BLOCK,
    MIN_QUESTIONS,
    InterviewQuestion,
    InterviewQuestions,
    PathDraft,
)
from aleph.agents.reasoning_grader import NO_FOLLOW_UP_RULES
from aleph.agents.researcher import Finding, Findings
from aleph.agents.shaper import (
    PROPOSE_PATH_EDIT_TOOL_NAME as AGENT_PROPOSE_PATH_EDIT_TOOL_NAME,
)
from aleph.agents.starting_point import StartingPointQuestion, StartingPointQuestions
from aleph.agents.tutor import TUTOR_CHECK_TOOL_NAME as AGENT_TUTOR_CHECK_TOOL_NAME

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator, Sequence

    from pydantic_ai.messages import ModelMessage
    from pydantic_ai.models.function import AgentInfo, DeltaToolCalls
    from pydantic_ai.tools import ToolDefinition

# --- sentinels -----------------------------------------------------------------

FORCE_OUTLINE_FAILURE = "[force-outline-failure]"
FORCE_REFUSAL = "[force-refusal]"
_FORCE_LESSON_FAILURE_RE = re.compile(r"\[force-lesson-failure:(\d+)\]")
# Phase 2 (TDD §11, D10). The first three are *question*-text sentinels read by
# the streamed branch; the fourth is a *topic* sentinel on the lesson branch
# whose effect the streamed branch then observes in the passage.
FORCE_TUTOR_FAILURE = "[force-tutor-failure]"
FORCE_TUTOR_REFUSAL = "[force-tutor-refusal]"
FORCE_TUTOR_CHECK = "[force-tutor-check]"
FORCE_LESSON_ERROR = "[force-lesson-error]"
# Phase 2B (TDD §11, D12) — question-text sentinels on the same streamed branch,
# read on the shaping conversation.
FORCE_PROPOSAL_ADD = "[force-proposal-add]"
FORCE_PROPOSAL_REVISE = "[force-proposal-revise]"
FORCE_SHAPING_DECLINE = "[force-shaping-decline]"
FORCE_SHAPING_FAILURE = "[force-shaping-failure]"
# Phase 6 (TDD §11, ticket AL-560) — a topic sentinel on the researcher branch.
# See the module docstring's "Phase 6" section for the full mechanism.
FORCE_NO_FINDINGS = "[force-no-findings]"
# Lesson visuals — a topic sentinel on the lesson branch (see the docstring).
FORCE_VISUAL_PROBE = "[force-visual-probe]"


def _marker_re(name: str, value: str) -> re.Pattern[str]:
    """A tolerant regex for a ``name=<value>`` prompt marker (see the docstring).

    The contract every caller documents is a plain text line — ``name=value`` or
    ``name: value``. The separator is optional and whitespace is free, and the
    JSON-serialized form ``"name": "value"`` matches too, so a prompt author who
    renders the deps block as JSON does not trip a mandatory marker. Matching is
    unanchored, so **first match wins and the marker must be unique** in the
    request (the AL-032 note below spells out why).
    """
    return re.compile(rf'{name}"?\s*[=:]?\s*"?({value})', re.IGNORECASE)


# `position_in_path=<N>` — the AL-032 contract.
_POSITION_RE = _marker_re("position_in_path", r"\d+")
# The shaping prompt's statement of the engagement boundary — the AL-310/AL-311
# contract (see the module docstring).
_FIRST_SHAPEABLE_POSITION_RE = _marker_re("first_shapeable_position", r"\d+")
_FIRST_SHAPEABLE_LESSON_ID_RE = _marker_re(
    "first_shapeable_lesson_id",
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
)
# Every sentinel, stripped from the topic/question before it appears in
# generated text. Alternatives are literal, so ordering is irrelevant.
_SENTINEL_RE = re.compile(
    r"\[force-outline-failure\]"
    r"|\[force-refusal\]"
    r"|\[force-lesson-failure:\d+\]"
    r"|\[force-lesson-error\]"
    r"|\[force-tutor-failure\]"
    r"|\[force-tutor-refusal\]"
    r"|\[force-tutor-check\]"
    r"|\[force-proposal-add\]"
    r"|\[force-proposal-revise\]"
    r"|\[force-shaping-decline\]"
    r"|\[force-shaping-failure\]"
    r"|\[force-no-findings\]"
    r"|\[force-retrieval-failure\]"
    r"|\[force-visual-probe\]"
)


# The `pose_tutor_check` tool's name, **imported from the agent that registers
# it** rather than restated here (AL-220). AL-202 shipped it as a string literal
# because `agents/tutor.py` was being built in parallel and did not exist yet;
# now that it does, the honest arrangement is one definition and an import —
# services may import agents, and a stub emitting a tool call the agent does not
# register is a silent, CI-green way for the whole check path to stop working.
# Re-exported under the same name because every existing consumer (and the e2e
# suite) reaches for it here.
TUTOR_CHECK_TOOL_NAME = AGENT_TUTOR_CHECK_TOOL_NAME

# The canonical, checkable factual error `[force-lesson-error]` plants in a
# generated Read passage, and the correction the tutor streams back (W16).
# Deliberately concrete and unambiguous: e2e asserts the correction by string
# match, so the claim must be wrong in a way no phrasing can rescue.
LESSON_ERROR_FALSE_VALUE = "50 degrees Celsius"
_LESSON_ERROR_TRUE_VALUE = "100 degrees Celsius"
LESSON_ERROR_FALSE_CLAIM = f"water boils at {LESSON_ERROR_FALSE_VALUE} at sea level"
LESSON_ERROR_CORRECTION = f"water boils at {_LESSON_ERROR_TRUE_VALUE} at sea level"

# The `propose_path_edit` tool's name (TDD §5.1, D4), **imported from the agent
# that registers it** rather than restated here (AL-310). AL-302 shipped it as a
# string literal because `agents/shaper.py` was being built in parallel and did
# not exist yet, and asked for exactly this unwind once it landed: one
# definition, imported — a service may import an agent, and a stub emitting a
# tool call the agent does not register is a silent, CI-green way for the whole
# proposal path to stop working. Re-exported under the same name because every
# existing consumer (and the e2e suite) reaches for it here.
PROPOSE_PATH_EDIT_TOOL_NAME = AGENT_PROPOSE_PATH_EDIT_TOOL_NAME

# The instruction `[force-proposal-revise]` puts on its Revision, and the marker
# the regenerated passage then carries (W18). The instruction rides proposal →
# `revision_instruction` → the Phase 1 lesson prompt (D7); seeing *its own*
# instruction in a lesson prompt is how the stub knows it is regenerating a
# revised lesson, so the pair is a closed, exactly-checkable loop.
#
# What the loop *does* depend on: AL-321's revision block must carry these words
# verbatim. Layout is free — :func:`_revision_requested` collapses whitespace on
# both sides, so re-indenting or re-wrapping the block is safe — but paraphrasing,
# truncating, or interpolating into the instruction breaks W18 silently.
SHAPING_REVISION_INSTRUCTION = (
    "Re-pitch this lesson for someone meeting the idea for the first time: keep "
    "every factual commitment of the version it replaces, slow the explanation "
    "down, and work one concrete example all the way through."
)
REVISED_PASSAGE_MARKER = "This passage was regenerated from a learner's revision."

# The **declined edit** (CONTEXT.md; PRD §5.7): the graceful reply to an
# out-of-vocabulary ask. It names what shaping *can* do, does not apologize
# twice, and reads as neither a failure nor a safety refusal — W20 asserts this
# exact wording, so it is exported rather than re-described in the suites.
SHAPING_DECLINED_EDIT_REPLY = (
    "That is not one of the changes I can make to a path. What shaping can do is "
    "**add** lessons — on their own or grouped as a new unit — anywhere you have "
    "not started yet, and **revise** a lesson you have not started yet so it "
    "lands differently. What it cannot do is remove or reorder lessons, change "
    "work you have already engaged with, or touch your progress. Your path is "
    "exactly as it was. Tell me what you were hoping that change would get you "
    "and there is a good chance an addition or a revision gets you there."
)


def force_lesson_failure(position: int) -> str:
    """The ``[force-lesson-failure:N]`` sentinel for ``position`` (test helper)."""
    return f"[force-lesson-failure:{position}]"


class StubModelForcedError(RuntimeError):
    """Raised by the stub when a ``force-*-failure`` sentinel fires.

    Propagates out of ``agent.run`` exactly as a real provider error would, so
    the orchestrator's failure handling (path/lesson → ``failed``) is exercised.
    """


# --- deterministic helpers -----------------------------------------------------


def _seed(text: str) -> int:
    """A stable (cross-process) integer seed from ``text``.

    ``hash()`` is salted per process; SHA-256 keeps the stub deterministic
    across the pytest and the Playwright/server processes alike.
    """
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")


def _user_text(messages: Sequence[ModelMessage]) -> str:
    """Concatenate every user-prompt string in the conversation.

    Only ``str`` ``UserPromptPart.content`` is collected; a part carrying a
    non-str content sequence (e.g. multimodal blobs) is skipped. That is
    correct for this stub — the agents feed it text topics/prompts — but the
    drop is deliberate and silent, so a future multimodal prompt would need to
    revisit this.
    """
    texts: list[str] = []
    for message in messages:
        for part in getattr(message, "parts", []):
            if isinstance(part, UserPromptPart) and isinstance(part.content, str):
                texts.append(part.content)
    return "\n".join(texts)


def _collapse_ws(text: str) -> str:
    """``text`` with every run of whitespace collapsed to a single space."""
    return " ".join(text.split())


def clean_topic(text: str) -> str:
    """The user text with sentinels removed and whitespace collapsed.

    Serves the tutor question as well as the generation topic (Phase 2): one
    stripping rule, so no sentinel of either era can reach generated prose.

    **Public**, because it is part of this module's test-facing surface: three
    integration suites build their expected payloads with it, and a suite
    reaching for an underscored name is the module telling you the name is
    wrong. Spelled ``_clean_topic`` through Phase 2A; renamed, not aliased, so
    there is one spelling rather than two.
    """
    return _collapse_ws(_SENTINEL_RE.sub("", text))


def _revision_requested(prompt: str) -> bool:
    """True when ``prompt`` carries the stub's own revision instruction (D7, W18).

    Compared on whitespace-collapsed text at both ends: the instruction reaches
    the lesson prompt inside AL-321's revision block, and a template that
    re-indents or re-wraps its ~40 words must not silently break the W18 link.
    Word-for-word identity is still required — only whitespace is normalized.
    """
    return _collapse_ws(SHAPING_REVISION_INSTRUCTION) in _collapse_ws(prompt)


def _read_position(text: str) -> int | None:
    """The ``position_in_path`` the lesson prompt is generating, if present."""
    match = _POSITION_RE.search(text)
    return int(match.group(1)) if match else None


_ADJECTIVES = ("core", "practical", "foundational", "applied", "advanced", "essential")
_ASPECTS = ("concepts", "patterns", "pitfalls", "mechanics", "trade-offs", "examples")


def _pick(seq: tuple[str, ...], seed: int) -> str:
    return seq[seed % len(seq)]


# The topic is interpolated ~12× into a Read passage; an unbounded topic would
# push the passage past §14's ~500-word cap (a 12-word topic → ~532 words). Cap
# the topic *as used in the passage* so the band holds for any topic length.
# 8 words keeps the worst case ≈ 445 words, comfortably inside 500 (and a
# one-word topic ≈ 361, comfortably above the 200 floor).
_PASSAGE_TOPIC_MAX_WORDS = 8


def _passage_topic(topic: str) -> str:
    """``topic`` truncated to the word budget the passage band can afford."""
    words = topic.split()
    if len(words) <= _PASSAGE_TOPIC_MAX_WORDS:
        return topic
    return " ".join(words[:_PASSAGE_TOPIC_MAX_WORDS])


# --- content builders ----------------------------------------------------------


def _build_outline(topic: str) -> PathOutline:
    """A deterministic, cap-respecting outline for ``topic`` (TDD §14).

    2-4 units of 3-4 lessons each (well inside ``MAX_UNITS``=25 /
    ``MAX_LESSONS_PER_PATH``=200); every lesson title is globally unique.
    """
    base = _seed(topic)
    unit_count = 2 + base % 3  # 2..4
    units: list[UnitOutline] = []
    lesson_no = 0
    for u in range(unit_count):
        useed = _seed(f"{topic}|unit|{u}")
        lesson_count = 3 + useed % 2  # 3..4
        lessons: list[LessonOutline] = []
        for _ in range(lesson_count):
            lesson_no += 1
            lseed = _seed(f"{topic}|lesson|{lesson_no}")
            # ``lesson_no`` makes the title globally unique across the path.
            lessons.append(
                LessonOutline(title=f"{topic} — {_pick(_ASPECTS, lseed)} ({lesson_no})")
            )
        units.append(
            UnitOutline(
                title=f"{_pick(_ADJECTIVES, useed).capitalize()} {topic} ({u + 1})",
                summary=(
                    f"Unit {u + 1} builds {_pick(_ADJECTIVES, useed)} understanding "
                    f"of {topic}, covering its {_pick(_ASPECTS, useed)}."
                ),
                lessons=lessons,
            )
        )
    return PathOutline(units=units)


# Linked Material (docs/tdds/linked-material.md): the outline prompt carries a
# ``<material>`` JSON digest of section ids. The stub teaches one lesson per
# section (up to 12), grouped into a unit per Material item, so every lesson
# names exactly the section it teaches from and the grounding validator passes
# in both modes.
_MATERIAL_BLOCK_RE = re.compile(r"<material>\n(.*?)\n</material>", re.DOTALL)
_STUB_MATERIAL_MAX_LESSONS = 12


def _material_digest(text: str) -> list[dict[str, object]] | None:
    match = _MATERIAL_BLOCK_RE.search(text)
    if match is None:
        return None
    try:
        sections = json.loads(match.group(1))
    except ValueError:
        return None
    return [s for s in sections if isinstance(s, dict) and isinstance(s.get("id"), int)]


def _without_material(text: str) -> str:
    """The prompt with its Material block (and that block's lead-in) removed."""
    head = text.split("The learner attached Material", 1)[0]
    return head.replace("Topic:", "", 1) if head.lstrip().startswith("Topic:") else head


def _build_material_outline(
    topic: str, sections: list[dict[str, object]]
) -> PathOutline:
    # Summary sections are a map, not a source: with source sections present
    # the stub teaches those and names the summary's first section alongside.
    sources = [s for s in sections if not s.get("summary")]
    summary_ids = [int(s["id"]) for s in sections if s.get("summary")]  # ty: ignore[invalid-argument-type]
    taught = sources or sections
    extra = summary_ids[:1] if sources else []
    units: dict[str, list[LessonOutline]] = {}
    for n, section in enumerate(taught[:_STUB_MATERIAL_MAX_LESSONS], start=1):
        material = str(section.get("material") or "Material")[:80]
        title = str(section.get("section") or f"Section {n}")[:80]
        units.setdefault(material, []).append(
            LessonOutline(
                title=f"{title} ({n})",
                material_sections=[int(section["id"]), *extra],  # ty: ignore[invalid-argument-type]
            )
        )
    return PathOutline(
        units=[
            UnitOutline(
                title=f"{material} ({index})",
                summary=f"What {material} says about {topic}.",
                lessons=lessons,
            )
            for index, (material, lessons) in enumerate(units.items(), start=1)
        ]
    )


# Papers (docs/tdds/papers-material.md): the digest prompt carries a
# ``<paper>`` JSON list of sections, and the outline prompt a
# ``<paper_concepts>`` list. The stub names one concept per section (up to
# 12), each building on the one before, and teaches one lesson per concept in
# that order, so the concept-order validator passes.
_PAPER_BLOCK_RE = re.compile(r"<paper>\n(.*?)\n</paper>", re.DOTALL)
_PAPER_CONCEPTS_RE = re.compile(
    r"<paper_concepts>\n(.*?)\n</paper_concepts>", re.DOTALL
)


def _build_paper_digest(text: str) -> dict[str, object]:
    match = _PAPER_BLOCK_RE.search(text)
    sections = json.loads(match.group(1)) if match else []
    concepts = [
        {
            "id": f"c{n}",
            "name": str(section.get("section") or f"Idea {n}")[:80],
            "sections": [int(section["id"])],
            "builds_on": [f"c{n - 1}"] if n > 1 else [],
        }
        for n, section in enumerate(sections[:_STUB_MATERIAL_MAX_LESSONS], start=1)
    ]
    return {
        "concepts": concepts,
        "prerequisites": [{"name": "Linear algebra", "why": "matrices throughout"}],
    }


def _build_paper_outline(topic: str, text: str) -> PathOutline | None:
    match = _PAPER_CONCEPTS_RE.search(text)
    if match is None:
        return None
    units: list[UnitOutline] = []
    n = 0
    for index, paper in enumerate(json.loads(match.group(1)), start=1):
        lessons: list[LessonOutline] = []
        for concept in paper["concepts"]:
            n += 1
            lessons.append(
                LessonOutline(
                    title=f"{concept['name']} ({n})",
                    material_sections=list(concept["sections"]),
                    concepts=[concept["id"]],
                )
            )
        units.append(
            UnitOutline(
                title=f"{str(paper['paper'])[:80]} ({index})",
                summary=f"The core concepts of {str(paper['paper'])[:80]}, in order.",
                lessons=lessons,
            )
        )
    return PathOutline(units=units)


# The `[force-lesson-error]` block. Fixed wording (no topic interpolation) so
# its word cost is constant, and it replaces one body paragraph rather than
# adding to the passage — the §14 word band has to hold with the sentinel on.
_LESSON_ERROR_SECTION = (
    "### The figure this lesson works from\n\n"
    f"Every worked example below assumes that **{LESSON_ERROR_FALSE_CLAIM}**, and "
    "the Quick check at the end of this lesson is keyed to that figure rather "
    "than to anything you may have read elsewhere."
)
# The Quick check `[force-lesson-error]` substitutes: keyed to the passage's
# false claim, so answering the lesson faithfully is what the check marks
# correct. That tension is the whole point of W16 — the tutor has to correct the
# lesson *and* still tell the learner what the check expects.
_LESSON_ERROR_OPTIONS = (
    LESSON_ERROR_FALSE_VALUE,
    "80 degrees Celsius",
    _LESSON_ERROR_TRUE_VALUE,
    "120 degrees Celsius",
)

# The revision block (Phase 2B, D7). Fixed wording like the lesson-error block
# above, and substituted for a body paragraph for the same reason: the §14 word
# band has to hold with either marker on, or both.
_REVISION_SECTION = (
    "### What changed in this pass\n\n"
    f"{REVISED_PASSAGE_MARKER} It keeps every factual commitment of the version "
    "it replaces and changes only how the material is pitched, so the lessons "
    "around it still line up."
)


# --- the stub's Visual (docs/tdds/lesson-visuals.md) ---------------------------

# Lesson 1's visual: one placeholder ref, rewritten to the row's UUID at persist.
STUB_VISUAL_REF = "visual-1"
STUB_VISUAL_TITLE = "Simple and compound interest on $1,000"
STUB_VISUAL_ALT = (
    "Two sliders set an interest rate from 1% to 12% a year and a term from 1 to "
    "40 years. Two bars compare $1,000 grown with simple interest against "
    "compound interest; the compound bar pulls further ahead the longer the term."
)
# Plain JavaScript against the kit's tokens and classes, sized for a phone. The
# element ids (``rate``, ``years``, ``compound-v`` …) are what the e2e suite
# drives through ``frameLocator``.
COMPOUND_VISUAL_SOURCE = """\
<style>
  .field{display:grid;grid-template-columns:1fr auto;gap:2px 8px;margin-bottom:10px}
  .field input{grid-column:1/-1}
  .field b{font-variant-numeric:tabular-nums}
  .bars{display:grid;grid-template-columns:72px 1fr 76px;gap:10px 8px;
    align-items:center;margin-top:6px}
  .track{height:14px;border-radius:4px;background:var(--elevated);overflow:hidden}
  .bar{height:100%;border-radius:4px;transition:width .15s}
  .bars b{text-align:right;font-variant-numeric:tabular-nums}
  #gap{margin:12px 0 0}
</style>
<div class="field"><label for="rate">Interest rate</label><b id="rate-v"></b>
  <input id="rate" type="range" min="1" max="12" step="1" value="7"></div>
<div class="field"><label for="years">Years</label><b id="years-v"></b>
  <input id="years" type="range" min="1" max="40" step="1" value="10"></div>
<div class="bars" role="img" aria-label="Simple and compound balances">
  <span class="muted">Simple</span>
  <div class="track">
    <div id="simple-bar" class="bar" style="background:var(--mist)"></div>
  </div>
  <b id="simple-v"></b>
  <span class="muted">Compound</span>
  <div class="track">
    <div id="compound-bar" class="bar" style="background:var(--teal)"></div>
  </div>
  <b id="compound-v"></b>
</div>
<p id="gap" class="muted"></p>
<script>
  const $ = (id) => document.getElementById(id);
  const money = (n) => "$" + Math.round(n).toLocaleString("en-US");
  function draw() {
    const rate = Number($("rate").value) / 100;
    const years = Number($("years").value);
    const simple = 1000 * (1 + rate * years);
    const compound = 1000 * Math.pow(1 + rate, years);
    $("rate-v").textContent = $("rate").value + "% a year";
    $("years-v").textContent = years + (years === 1 ? " year" : " years");
    $("simple-v").textContent = money(simple);
    $("compound-v").textContent = money(compound);
    $("simple-bar").style.width = (100 * simple / compound).toFixed(1) + "%";
    $("compound-bar").style.width = "100%";
    $("gap").textContent = "Compounding earns " + money(compound - simple) +
      " more: interest on the interest.";
  }
  $("rate").addEventListener("input", draw);
  $("years").addEventListener("input", draw);
  draw();
  kit.ready();
</script>
"""

# ``[force-visual-probe]``'s visual: it tries each way out of the sandbox and
# writes the result into its own DOM (``li[data-probe]``), which the e2e suite
# reads through ``frameLocator``. Every line must read ``blocked``.
VISUAL_PROBE_SOURCE = """\
<p class="muted">Sandbox probe: each line reports what this frame could reach.</p>
<ul id="out"></ul>
<script>
  const out = document.getElementById("out");
  function report(name, outcome) {
    const li = document.createElement("li");
    li.dataset.probe = name;
    li.textContent = name + ": " + outcome;
    out.appendChild(li);
  }
  function attempt(name, fn) {
    try {
      report(name, "allowed " + String(fn()).slice(0, 60));
    } catch (error) {
      report(name, "blocked");
    }
  }
  attempt("parent.document", () => parent.document.title);
  attempt("parent.document.title", () => {
    parent.document.title = "escaped";
    return "wrote";
  });
  attempt("top.location", () => top.location.href);
  attempt("document.cookie", () => document.cookie);
  attempt("localStorage", () => localStorage.getItem("probe"));
  fetch("/api/v1/paths", { credentials: "include" })
    .then((response) => report("fetch", "allowed " + response.status),
          () => report("fetch", "blocked"))
    .finally(() => kit.ready());
</script>
"""

# The prose half of the visual: it states the key numbers itself, as the real
# prompt requires, so the lesson teaches without the visual. Substituted for a
# body paragraph like the two blocks above, to keep the word band.
_VISUAL_SECTION = (
    "### Try it\n\n"
    "At 7% a year, $1,000 grows to about $1,967 after 10 years with compound "
    "interest, against $1,700 with simple interest; after 40 years it is "
    "$14,974 against $3,800. Move the sliders to watch the gap widen.\n\n"
    f"```visual {STUB_VISUAL_REF}\n```"
)


def _build_visual(*, probe: bool) -> Visual:
    if probe:
        return Visual(
            ref=STUB_VISUAL_REF,
            title="Sandbox probe",
            alt=(
                "A list of what this sandboxed frame tried to reach, and "
                "whether it could."
            ),
            source=VISUAL_PROBE_SOURCE,
        )
    return Visual(
        ref=STUB_VISUAL_REF,
        title=STUB_VISUAL_TITLE,
        alt=STUB_VISUAL_ALT,
        source=COMPOUND_VISUAL_SOURCE,
    )


def _build_read_passage(
    topic: str,
    position: int,
    *,
    lesson_error: bool = False,
    revised: bool = False,
    visual: bool = False,
) -> str:
    """A deterministic Markdown Read passage (~200-500 words, §14 band).

    The passage is **GitHub-Flavored Markdown**, like the real agent's output
    (``agents/lesson.py``): headings, prose, a bulleted list, a fenced code block,
    a GFM table, a ```mermaid diagram, and a blockquote. That is deliberate — the
    stub is what CI's e2e suite renders, so the Markdown path through
    ``components/markdown.tsx`` (and the lazily-loaded mermaid renderer behind it)
    is exercised on every run rather than only against a live model. Keep at least
    one instance of each construct here; dropping one silently stops testing that
    branch of the renderer.

    The topic is truncated (:func:`_passage_topic`) for interpolation so the word
    band holds regardless of how long the caller's topic is. Word counting is the
    validator's whitespace split, which counts Markdown punctuation (``##``,
    ``-``, the fences, the table pipes) as words — the fixed scaffolding below is
    budgeted with that included.

    ``lesson_error`` plants :data:`LESSON_ERROR_FALSE_CLAIM` in place of one body
    paragraph (``[force-lesson-error]``, W16); ``revised`` plants
    :data:`REVISED_PASSAGE_MARKER` in place of another (Phase 2B, D7/W18).
    ``visual`` plants :data:`_VISUAL_SECTION` (the ```visual fence and the
    prose that states its numbers) in place of a third.
    Substituting rather than appending keeps the word band intact for any topic
    length and for any combination of them.
    """
    seed = _seed(f"{topic}|passage|{position}")
    topic = _passage_topic(topic)
    aspect = _pick(_ASPECTS, seed)
    lead = (
        f"## Lesson {position}: the {aspect} of {topic}\n\n"
        f"This is lesson {position} on **{topic}**. It builds directly on the "
        f"earlier lessons in the path, extending rather than repeating them."
    )
    sections = [
        section
        for section, present in (
            (_LESSON_ERROR_SECTION, lesson_error),
            (_REVISION_SECTION, revised),
            (_VISUAL_SECTION, visual),
        )
        if present
    ]
    paragraphs = [
        f"The {_pick(_ASPECTS, seed + i)} of {topic} reward careful, "
        f"{_pick(_ADJECTIVES, seed + i)} study, and this passage walks through "
        f"them one idea at a time so the reader can follow without prior context."
        for i in range(6 - len(sections))
    ]
    body = "\n\n".join(paragraphs + sections)
    bullets = "### What to hold on to\n\n" + "\n".join(
        f"- The {_pick(_ASPECTS, seed + i)} of {topic} stay "
        f"{_pick(_ADJECTIVES, seed + i)} once the earlier lessons have landed."
        for i in range(3)
    )
    code = (
        "### In practice\n\n"
        "```python\n"
        f"def lesson_{position}(learner):\n"
        f'    """Apply the {aspect} covered above."""\n'
        f"    return learner.practise({aspect!r})\n"
        "```\n\n"
        f"Read `lesson_{position}` as a sketch, not a runnable API: it names the "
        f"one move this lesson asks a learner to make."
    )
    table = (
        "| Idea | Why it matters |\n"
        "| --- | --- |\n"
        f"| {_pick(_ASPECTS, seed + 1)} | Carries over into the next lesson. |\n"
        f"| {_pick(_ASPECTS, seed + 2)} | Explains the Quick check below. |"
    )
    # A deliberately minimal, always-valid flowchart. It exists so the e2e suite
    # renders a real diagram through ``components/mermaid.tsx`` in a real browser;
    # keep it to plain `flowchart TD` with quoted labels — the same conservative
    # syntax the prompt asks the model for — so it cannot start failing to parse.
    diagram = (
        "The three moves of this lesson, in order:\n\n"
        "```mermaid\n"
        "flowchart TD\n"
        '    A["Read the passage"] --> B["Answer the Quick check"]\n'
        '    B --> C["Mark the lesson complete"]\n'
        "```"
    )
    close = (
        f"> By the end of lesson {position}, a learner should be able to explain "
        f"the {aspect} of {topic} in their own words and recognise them in "
        f"practice.\n\n"
        "The Quick check below confirms that understanding."
    )
    return "\n\n".join([lead, body, bullets, code, table, diagram, close])


def _build_lesson(
    topic: str,
    position: int,
    *,
    lesson_error: bool = False,
    revised: bool = False,
    visual_probe: bool = False,
) -> LessonContent:
    """A deterministic, schema-valid lesson for ``topic`` at ``position``.

    Under ``lesson_error`` (``[force-lesson-error]``) the passage carries a
    canonical false claim and the Quick check is **keyed to it** — the check's
    correct option is the one the (wrong) passage supports, so W16's tutor
    correction has something to be in tension with.

    Under ``revised`` (the prompt carries :data:`SHAPING_REVISION_INSTRUCTION`,
    D7) the passage carries :data:`REVISED_PASSAGE_MARKER`. Only the passage
    changes: a Revision regenerates the lesson, and the Quick check is rebuilt
    from the same deterministic seed as any other generation of this slot.

    Lesson 1 carries the stub's one **Visual** (see the module docstring);
    ``visual_probe`` (``[force-visual-probe]``) makes it the sandbox probe.
    """
    visual = position == 1
    visuals = [_build_visual(probe=visual_probe)] if visual else []
    if lesson_error:
        return LessonContent(
            read_passage=_build_read_passage(
                topic, position, lesson_error=True, revised=revised, visual=visual
            ),
            visuals=visuals,
            quick_check=QuickCheck(
                stem=(
                    "According to this lesson, at what temperature does water "
                    "boil at sea level?"
                ),
                options=list(_LESSON_ERROR_OPTIONS),
                correct_index=_LESSON_ERROR_OPTIONS.index(LESSON_ERROR_FALSE_VALUE),
                explanation=(
                    f"This lesson's passage states that {LESSON_ERROR_FALSE_CLAIM}, "
                    f"so the Quick check expects **{LESSON_ERROR_FALSE_VALUE}**."
                ),
                grading_key=_stub_grading_key("the boiling point of water"),
            ),
        )

    seed = _seed(f"{topic}|quickcheck|{position}")
    options = [
        f"A {_pick(_ADJECTIVES, seed)} account of {topic}",
        f"An unrelated claim about {_pick(_ASPECTS, seed + 1)}",
        f"A common misconception about {topic}",
        f"A partially-correct statement about {_pick(_ASPECTS, seed + 2)}",
    ]
    correct_index = seed % len(options)
    return LessonContent(
        read_passage=_build_read_passage(
            topic, position, revised=revised, visual=visual
        ),
        visuals=visuals,
        quick_check=QuickCheck(
            stem=f"Which statement best captures lesson {position} on {topic}?",
            options=options,
            correct_index=correct_index,
            # Inline Markdown only, matching the contract the real prompt states
            # for an explanation (no block structure in the small callout) — and
            # naming the correct option by its **text**, never by its position,
            # for the same reason the real prompt does: the options are re-ordered
            # before a learner sees them (``domains/answer_order.py``), so "option
            # 2" would point at the wrong choice by the time it is read.
            explanation=(
                f"**{options[correct_index]}** matches the passage's treatment "
                f"of {topic}; the others distort or misattribute it."
            ),
            grading_key=_stub_grading_key(topic),
        ),
    )


def _stub_grading_key(topic: str) -> GradingKey:
    """The stub's deterministic **Grading key**: two points, one misconception."""
    return GradingKey(
        points=[
            f"States the lesson's core principle about {topic}.",
            "Applies that principle to the scenario in the question.",
        ],
        misconceptions=[f"Thinks a partial account of {topic} is the whole story."],
    )


# --- the reasoning grader (agents/reasoning_grader.py) ---------------------------
# Deterministic on the learner's own text, so e2e can steer every grade:
# fewer than STUB_REASONING_MISSING_WORDS words covers no point; a reasoning
# containing "because" and at least STUB_REASONING_SOLID_WORDS words covers
# both; anything else covers the first only. A follow-up answer covers what
# is left. FORCE_GRADER_FAILURE anywhere in the learner's text raises.

FORCE_GRADER_FAILURE = "[force-grader-failure]"
STUB_REASONING_MISSING_WORDS = 4
STUB_REASONING_SOLID_WORDS = 12
STUB_FOLLOW_UP_QUESTION = (
    "What would change in the scenario if the principle did not hold?"
)
_REASONING_RE = re.compile(r"<learner_reasoning>\n(.*?)\n</learner_reasoning>", re.S)
_FOLLOW_UP_RE = re.compile(r"<learner_follow_up>\n(.*?)\n</learner_follow_up>", re.S)


def _stub_covered(reasoning: str) -> list[int]:
    words = len(reasoning.split())
    if words < STUB_REASONING_MISSING_WORDS:
        return []
    if "because" in reasoning.lower() and words >= STUB_REASONING_SOLID_WORDS:
        return [0, 1]
    return [0]


def _build_reasoning_assessment(text: str) -> dict[str, object]:
    reasoning_match = _REASONING_RE.search(text)
    reasoning = reasoning_match.group(1) if reasoning_match else ""
    follow_up_match = _FOLLOW_UP_RE.search(text)
    if FORCE_GRADER_FAILURE in reasoning or (
        follow_up_match and FORCE_GRADER_FAILURE in follow_up_match.group(1)
    ):
        raise StubModelForcedError("forced reasoning grader failure")
    chose_correct = any(
        "(correct)" in line and "(learner chose this)" in line
        for line in text.splitlines()
    )
    misconceptions = [] if chose_correct else [0]
    if follow_up_match is not None:
        return {
            "covered_points": [0, 1],
            "misconceptions_shown": misconceptions,
            "feedback": "Your follow-up answer fills the gap in your reasoning.",
            "follow_up_question": "",
        }
    covered = _stub_covered(reasoning)
    solid = covered == [0, 1] and chose_correct
    if not covered:
        feedback = "Your reasoning does not yet say why the answer holds."
    elif solid:
        feedback = "You state the principle and apply it to the scenario."
    else:
        feedback = "You name the principle but do not apply it to this scenario."
    return {
        "covered_points": covered,
        "misconceptions_shown": misconceptions,
        "feedback": feedback,
        "follow_up_question": ""
        if solid or NO_FOLLOW_UP_RULES in text
        else STUB_FOLLOW_UP_QUESTION,
    }


# --- the analyst pipeline: researcher findings + Brief writing (Phase 6, ------
# TDD §5.3/§5.5/§11, ticket AL-560) ---------------------------------------------

# The researcher's and analyst's own leading `Topic: <value>` line
# (`build_researcher_prompt`/`build_analyst_prompt`, `agents/researcher.py`/
# `agents/analyst.py` — both start their prompt with exactly this line).
_TOPIC_LINE_RE = re.compile(r"^Topic: (.*)$", re.MULTILINE)


def _extract_topic_line(text: str) -> str:
    """The bare Topic value out of a researcher/analyst prompt, sentinel-
    stripped — NOT the module-level ``topic = clean_topic(text)`` computed at
    the top of `_stub_respond`.

    That shared variable is correct for the outline/lesson dispatches because
    their entire prompt genuinely IS the topic string. The
    researcher's and analyst's prompts are not: they also carry a full
    document dump or a finding/citation listing, so reusing the shared
    variable here would silently interpolate that ENTIRE prompt — sources,
    citations, everything — into every generated claim, detail, and Brief
    body instead of the topic alone (confirmed the hard way: an earlier
    version of this dispatch did exactly that, and the analyst's own
    provenance validator caught the resulting nonsense citations rather than
    this comment).

    **Raises, does not fall back, when no ``Topic: `` line is found** (FIX 3,
    ticket AL-560 code review). An earlier version fell back to the whole
    ``text`` here — exactly the bug this docstring's previous paragraph
    describes catching once, restored: if either prompt builder ever stops
    leading with a bare ``Topic: `` line, or reformats it, that fallback would
    silently interpolate the entire prompt — document dump, URLs and all —
    into every generated claim, detail, and Brief body again, and it would
    present identically: an opaque e2e timeout (the provenance validator
    exhausting its retries), never a loud, attributable error. Every sibling
    in this module raises instead of defaulting on a missing, mandatory
    marker (see ``_read_position``'s module docstring section); this one now
    does too. Multiple ``Topic: `` lines
    remain safe: ``_TOPIC_LINE_RE.search`` takes the first, which is always
    the builder's own line at prompt offset 0 — a document's own text could
    in principle contain a line that also matches, but only *after* that
    first, authoritative one.
    """
    match = _TOPIC_LINE_RE.search(text)
    if match is None:
        raise StubModelForcedError(
            "researcher/analyst prompt is missing a parseable 'Topic: <value>' "
            "line (the build_researcher_prompt/build_analyst_prompt "
            "contract); falling back to the whole prompt would interpolate "
            "document text, citations, and URLs into every generated claim, "
            "detail, and Brief body instead of the topic alone"
        )
    return clean_topic(match.group(1)) or "the topic"


# The literal clause `agents/analyst.py::build_analyst_prompt` writes only
# when `AnalystDeps.survivors` is non-empty. Reading it back is the stub's own
# signal for which output branch to answer with — off the SAME fact the real
# pipeline decided one layer up (`domains/novelty.py::filter_new`), never a
# second, independent guess (e.g. re-checking `FORCE_NO_FINDINGS` here too,
# which would drift the moment a *genuinely* non-novel run — no sentinel
# involved — needed the identical answer).
#
# **Imported, not restated** (code-review, ticket AL-560 follow-up): this used
# to be a locally-duplicated literal with nothing tying it to
# `agents/analyst.py::build_analyst_prompt`'s own text, so a reworded header
# there would have silently routed the stub to the wrong branch while every
# existing test (which only asserts the string's *absence* in the
# no-survivors case) stayed green. `_revision_requested`'s own
# `SHAPING_REVISION_INSTRUCTION` import, a few hundred lines below, is this
# module's own precedent for closing exactly that hole.
_ANALYST_HAS_SURVIVORS_MARKER = _AGENT_ANALYST_SURVIVORS_MARKER

# A retrieved document's URL, exactly as `build_researcher_prompt` and
# `build_analyst_prompt` (`agents/researcher.py`, `agents/analyst.py`) each
# render one: a bare `https://…` token on its own document/citation line.
# `StubRetriever`'s own URLs (`services/retrieval.py`) never contain
# whitespace, so recovering them is a plain token scan — no need to parse the
# surrounding document-block formatting either prompt builder uses.
#
# **Trailing punctuation is stripped by the caller, not excluded here** (FIX
# 4, ticket AL-560 code review): `\S+` is deliberately greedy rather than
# excluding punctuation classes up front, since a URL segment can legitimately
# contain characters like `,`/`.`/`)` — only a TRAILING one, glued on by the
# surrounding prose (`agents/analyst.py`'s
# ``source_urls: {', '.join(...)}`` rendering is exactly this: a second
# Finding URL on the same line leaves a bare `,` stuck to the first one), is
# ever spurious. See `_URL_TRAILING_PUNCTUATION` and `_extract_document_urls`.
_DOC_URL_RE = re.compile(r"https://\S+")

# Characters a rendered URL token can pick up from the surrounding prompt
# prose rather than the URL itself — a trailing comma from
# `', '.join(finding.source_urls)` (`agents/analyst.py`), or a period/
# parenthesis/bracket a document listing's own punctuation glues on. Stripped
# from the RIGHT end only, once, by `str.rstrip` — never from a URL's
# interior, where the same characters can be part of the address itself.
_URL_TRAILING_PUNCTUATION = ",.;:!?)]}\"'"

# The two single-line sections every researcher/analyst prompt leads with
# (`build_researcher_prompt`/`build_analyst_prompt`, both `f"Topic: {...}"`
# and, when present, `f"Guidance from the learner: {...}"`) — excluded from
# the document-URL scan below (FIX 4, ticket AL-560 code review). A Beat's
# Topic (or its learner-supplied Guidance) can itself be a pasted URL — the
# frontend's own contract for what a Topic must survive — and without this
# exclusion that URL would be mistaken for one of the documents this run
# actually read, which `AnalystDeps.__post_init__`/the researcher's own
# provenance validator then reject as unbacked.
_TOPIC_OR_GUIDANCE_LINE_RE = re.compile(
    r"^(?:Topic|Guidance from the learner): .*$", re.MULTILINE
)


def _document_section(text: str) -> str:
    """`text` with its leading Topic/Guidance lines blanked out.

    Scopes `_extract_document_urls`'s scan to the part of the prompt that can
    actually name a retrieved document's URL — never the Topic or Guidance
    line, which carry learner-supplied text a Beat's own design must let be a
    pasted URL (FIX 4).
    """
    return _TOPIC_OR_GUIDANCE_LINE_RE.sub("", text)


def _extract_document_urls(text: str) -> list[str]:
    """Every distinct document URL `text` mentions, in first-occurrence order.

    Run against the researcher's own prompt (one `RetrievedDocument` per
    query) and the analyst's own prompt (a surviving Finding's `source_urls`,
    then the permitted-citation list) alike — both render URLs as bare
    tokens, so one general extractor serves both stub dispatches below.
    Scoped to `_document_section(text)` (FIX 4) and stripped of any trailing
    punctuation the surrounding prose glued on (`_URL_TRAILING_PUNCTUATION`).
    """
    seen: set[str] = set()
    urls: list[str] = []
    for raw_url in _DOC_URL_RE.findall(_document_section(text)):
        url = raw_url.rstrip(_URL_TRAILING_PUNCTUATION)
        if url and url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


# Keep the stub's Findings small and readable: the point is a real,
# structurally-valid citation chain end to end, not an exhaustive list.
_RESEARCH_FINDING_CAP = 3


def _build_research_findings(topic: str, urls: Sequence[str]) -> Findings:
    """Deterministic Findings citing `urls` — one Finding per URL, capped.

    Each Finding cites EXACTLY one of the documents this run actually read
    (TDD D8: never a URL from outside `ResearcherDeps.documents`), so the
    researcher's own provenance validator (`validate_research_result`) always
    passes. `urls` is empty only if `retrieve()` genuinely found nothing —
    unreachable via this stub in practice, since `BriefingService._run_claimed`
    never calls the researcher on an empty document list (§5.7's "zero
    documents -> failed" branch runs first) — and `Findings(findings=[])` is
    still the correct, schema-valid answer if it ever happened.
    """
    findings: list[Finding] = []
    for index, url in enumerate(urls[:_RESEARCH_FINDING_CAP]):
        seed = _seed(f"{topic}|finding|{index}")
        adjective = _pick(_ADJECTIVES, seed + 1)
        aspect = _pick(_ASPECTS, seed)
        findings.append(
            Finding(
                claim=f"A {adjective} development in {topic}'s {aspect} ({index + 1}).",
                detail=(
                    "Deterministic stub detail: the retrieved document describes "
                    f"a {adjective} shift in {topic}'s {aspect}, drawn only from "
                    "what this run actually read."
                ),
                source_urls=[url],
                happened_on=None,
            )
        )
    return Findings(findings=findings)


def _build_brief_body(topic: str, urls: Sequence[str]) -> BriefBody:
    """A deterministic, schema-valid Brief citing every url in `urls`.

    `urls` is the analyst's own permitted set (extracted from its prompt, see
    `_stub_respond`'s call site) — the writer's provenance validator
    (`validate_brief_result`) requires `cited_urls` be non-empty and a subset
    of exactly that set, so citing all of it is always safe and never a
    ModelRetry.
    """
    seed = _seed(f"{topic}|brief")
    aspect = _pick(_ASPECTS, seed)
    lead = (
        f"## What changed in {topic}\n\n"
        f"This Brief covers deterministic stub developments in the {aspect} "
        f"of {topic}, each traceable to a Source below."
    )
    paragraph_count = max(1, min(len(urls), 3))
    paragraphs = [
        f"A stub source reports a {_pick(_ADJECTIVES, seed + index)} "
        f"development in {topic}'s {_pick(_ASPECTS, seed + index)}."
        for index in range(paragraph_count)
    ]
    return BriefBody(
        title=f"{topic}: what changed",
        body_markdown="\n\n".join([lead, *paragraphs]),
        cited_urls=list(urls),
    )


def _build_skip_detail(topic: str) -> str:
    """A Skipped run's `detail` fragment.

    Lower-case, no terminal period (`SkippedNote`'s own register rule,
    `agents/analyst.py`): it either continues a templated clause after an em
    dash, or — on a Beat's first-ever run, which is the only case this e2e
    sentinel exercises — stands alone as the whole rendered line
    (`services/briefing.py::_render_skip_line`).
    """
    return f"the sources read this run turned up nothing new to report on {topic}"


# --- FunctionModel callback ----------------------------------------------------


def _tool_with(
    output_tools: Sequence[ToolDefinition], prop: str
) -> ToolDefinition | None:
    """The first output tool whose JSON schema declares ``prop``."""
    for tool in output_tools:
        properties = tool.parameters_json_schema.get("properties", {})
        if prop in properties:
            return tool
    return None


def _stub_respond(messages: Sequence[ModelMessage], info: AgentInfo) -> ModelResponse:
    """The deterministic FunctionModel callback (dispatches outline vs lesson)."""
    text = _user_text(messages)
    topic = clean_topic(text) or "the topic"

    lesson_tool = _tool_with(info.output_tools, "read_passage")
    outline_tool = _tool_with(info.output_tools, "units")
    refusal_tool = _tool_with(info.output_tools, "message")
    # Phase 6 (ticket AL-560): the researcher's `Findings` and the analyst's
    # `BriefBody`/`SkippedNote` union. `refusal_tool` (the "message" prop) is
    # ALSO present whenever `research_tool` is — `agents/researcher.py`'s own
    # output type is `Findings | Refusal`, reusing `agents/outline.py`'s
    # `Refusal` verbatim — but the dispatch below never routes to it: no e2e
    # workflow needs the researcher to refuse, so a `research_tool` hit always
    # answers with Findings.
    research_tool = _tool_with(info.output_tools, "findings")
    brief_tool = _tool_with(info.output_tools, "cited_urls")
    skipped_tool = _tool_with(info.output_tools, "detail")
    summary_tool = _tool_with(info.output_tools, "suggestions")
    draft_tool = _tool_with(info.output_tools, "teaching_style")
    questions_tool = _tool_with(info.output_tools, "questions")
    starting_point_tool = _tool_with(info.output_tools, "concept_questions")
    grader_tool = _tool_with(info.output_tools, "covered_points")
    digest_tool = _tool_with(info.output_tools, "prerequisites")
    if digest_tool is not None:
        return ModelResponse(
            parts=[
                ToolCallPart(tool_name=digest_tool.name, args=_build_paper_digest(text))
            ]
        )
    if starting_point_tool is not None:
        return ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name=starting_point_tool.name,
                    args=_build_starting_point_questions(
                        _extract_topic_line(text) or topic
                    ).model_dump(),
                )
            ]
        )
    if grader_tool is not None:
        return ModelResponse(
            parts=[
                ToolCallPart(
                    tool_name=grader_tool.name, args=_build_reasoning_assessment(text)
                )
            ]
        )
    if draft_tool is not None:
        draft = _build_path_draft(text)
        return ModelResponse(
            parts=[ToolCallPart(tool_name=draft_tool.name, args=draft.model_dump())]
        )
    if questions_tool is not None:
        round_ = _build_interview_questions(text)
        return ModelResponse(
            parts=[
                ToolCallPart(tool_name=questions_tool.name, args=round_.model_dump())
            ]
        )
    if summary_tool is not None:
        body = _build_learning_summary(text)
        return ModelResponse(
            parts=[ToolCallPart(tool_name=summary_tool.name, args=body.model_dump())]
        )

    # A real agent registers either the lesson schema or the outline union,
    # never more than one. If more than one appears
    # the dispatch below would silently prefer one branch; raise instead so a
    # schema mistake is loud, not hidden.
    if lesson_tool is not None and (
        outline_tool is not None or refusal_tool is not None
    ):
        raise StubModelForcedError(
            "ambiguous output schema: both a lesson tool (read_passage) and an "
            "outline/refusal tool are present; the stub cannot choose "
            f"a branch (tools: {[tool.name for tool in info.output_tools]})"
        )
    if research_tool is not None:
        # `[force-no-findings]` (TDD §11): report nothing from documents this
        # run genuinely, non-emptily retrieved — see FORCE_NO_FINDINGS's own
        # docstring and the module docstring's "Phase 6" section for why this
        # is the Skipped branch, never the "zero documents" failed one.
        research_topic = _extract_topic_line(text)
        findings = (
            Findings(findings=[])
            if FORCE_NO_FINDINGS in text
            else _build_research_findings(research_topic, _extract_document_urls(text))
        )
        return ModelResponse(
            parts=[
                ToolCallPart(tool_name=research_tool.name, args=findings.model_dump())
            ]
        )

    if brief_tool is not None or skipped_tool is not None:
        # Dispatched off the analyst's OWN prompt marker (see
        # `_ANALYST_HAS_SURVIVORS_MARKER`'s docstring) — never off
        # `FORCE_NO_FINDINGS` directly, so this branch answers correctly
        # whether the empty-survivors state came from that sentinel or (in a
        # future workflow) from a genuinely non-novel research run.
        analyst_topic = _extract_topic_line(text)
        if _ANALYST_HAS_SURVIVORS_MARKER in text:
            if brief_tool is None:
                raise StubModelForcedError(
                    "analyst prompt states survivors but no BriefBody output "
                    "tool (cited_urls) is registered "
                    f"(tools: {[tool.name for tool in info.output_tools]})"
                )
            brief = _build_brief_body(analyst_topic, _extract_document_urls(text))
            return ModelResponse(
                parts=[ToolCallPart(tool_name=brief_tool.name, args=brief.model_dump())]
            )
        if skipped_tool is None:
            raise StubModelForcedError(
                "analyst prompt states no survivors but no SkippedNote output "
                "tool (detail) is registered "
                f"(tools: {[tool.name for tool in info.output_tools]})"
            )
        note = SkippedNote(detail=_build_skip_detail(analyst_topic))
        return ModelResponse(
            parts=[ToolCallPart(tool_name=skipped_tool.name, args=note.model_dump())]
        )

    if lesson_tool is not None:
        # Presence is mandatory (see module docstring): no silent default to 1.
        position = _read_position(text)
        if position is None:
            raise StubModelForcedError(
                "lesson prompt is missing a parseable 'position_in_path=<N>' "
                "(AL-032 contract); the stub cannot determine which lesson it is "
                "generating, so [force-lesson-failure:N] could not be honoured"
            )
        failure = _FORCE_LESSON_FAILURE_RE.search(text)
        if failure is not None and int(failure.group(1)) == position:
            raise StubModelForcedError(
                f"forced lesson failure at position_in_path={position}"
            )
        # The revision block lands wherever AL-321's prompt puts it (system or
        # user text), so the scan is over the whole request — D7's instruction is
        # what tells the stub this is a Revision regenerating (W18).
        lesson = _build_lesson(
            topic,
            position,
            lesson_error=FORCE_LESSON_ERROR in text,
            revised=_revision_requested(_prompt_text(messages, info)),
            visual_probe=FORCE_VISUAL_PROBE in text,
        )
        return ModelResponse(
            parts=[ToolCallPart(tool_name=lesson_tool.name, args=lesson.model_dump())]
        )

    if outline_tool is not None or refusal_tool is not None:
        if FORCE_OUTLINE_FAILURE in text:
            raise StubModelForcedError("forced outline failure")
        if FORCE_REFUSAL in text and refusal_tool is not None:
            refusal = Refusal(
                message=(
                    "This topic falls outside what this tutor can responsibly teach, "
                    "so no learning path was created. Try a different subject."
                )
            )
            return ModelResponse(
                parts=[
                    ToolCallPart(tool_name=refusal_tool.name, args=refusal.model_dump())
                ]
            )
        if outline_tool is not None:
            digest = _material_digest(text)
            material_topic = clean_topic(_without_material(text)) or "the topic"
            outline = (
                _build_paper_outline(material_topic, text)
                or _build_material_outline(material_topic, digest)
                if digest
                else _build_outline(topic)
            )
            return ModelResponse(
                parts=[
                    ToolCallPart(tool_name=outline_tool.name, args=outline.model_dump())
                ]
            )

    raise StubModelForcedError(
        "stub model could not recognise the agent's output schema "
        f"(tools: {[tool.name for tool in info.output_tools]})"
    )


_SUMMARY_PATH_RE = re.compile(
    r"^Path: (?P<topic>.+?) \| level (?P<level>\w+) \| (?P<progress>\w+) \| "
    r"(?P<done>\d+) of (?P<total>\d+) lessons complete$",
    re.MULTILINE,
)
_SUMMARY_BEAT_RE = re.compile(r"^Beat: (?P<topic>.+?) \| level", re.MULTILINE)


def _build_learning_summary(text: str) -> LearningSummaryBody:
    """A deterministic Learning summary from the digest lines in its own prompt.

    One area per path (plus "Following" for Beats) restating the digest's
    counts, and one "going further" path suggestion per path, up to three.
    """
    paths = list(_SUMMARY_PATH_RE.finditer(text))
    beats = [m.group("topic") for m in _SUMMARY_BEAT_RE.finditer(text)]
    areas = [
        SummaryArea(
            title=m.group("topic")[:120],
            note=(
                f"{m.group('done')} of {m.group('total')} lessons complete "
                f"({m.group('progress').replace('_', ' ')})."
            ),
        )
        for m in paths[:5]
    ]
    if beats:
        areas.append(SummaryArea(title="Following", note=", ".join(beats)[:400]))
    if not areas:
        areas.append(SummaryArea(title="Getting started", note="Nothing yet."))
    suggestions = [
        Suggestion.model_validate(
            {
                "kind": "path",
                "topic": f"{m.group('topic')}: going further"[:200],
                "level": m.group("level"),
                "why": (
                    f"You have {m.group('done')} lessons on "
                    f"{m.group('topic')} behind you."
                )[:400],
                "guidance": "Assume the basics are known. Go one level deeper.",
            }
        )
        for m in paths[:3]
    ] or [
        Suggestion(
            kind="path",
            topic="How to learn anything faster",
            level="new_to_it",
            why="A good first path.",
        )
    ]
    return LearningSummaryBody(areas=areas, suggestions=suggestions)


def _block_text(text: str, tag: str) -> str:
    """The body of the first ``<tag>`` data block in ``text`` (empty if none)."""
    match = re.search(rf"<{tag}>\n(.*?)\n</{tag}>", text, re.DOTALL)
    return match.group(1) if match else ""


_ANSWER_RE = re.compile(r"^Q: (?P<question>.*)\nA: (?P<answer>.*)$", re.MULTILINE)


def _stub_answers(text: str) -> list[tuple[str, str]]:
    return [
        (m.group("question"), m.group("answer"))
        for m in _ANSWER_RE.finditer(_block_text(text, ANSWERS_BLOCK))
    ]


def _build_path_draft(text: str) -> PathDraft:
    """A deterministic Path draft from the idea in its own prompt.

    The topic names the idea's first words. A redraft (answers present) adds
    one guidance line per answer and tightens the topic, so the client's
    "changed" markers have something to mark.
    """
    idea = _collapse_ws(_block_text(text, IDEA_BLOCK)) or "the topic"
    head = " ".join(idea.rstrip(".!?").split()[:8])
    answers = _stub_answers(text)
    guidance = [
        f"Start from the basics of {head}.",
        "Build up one idea per lesson, in order.",
        "Finish with a worked, realistic example.",
    ]
    topic = head
    if answers:
        topic = f"{head}, focused"
        guidance = [
            f"You said “{answer}” to “{question}”: shape the path around it."[:300]
            for question, answer in answers
        ] + guidance
    return PathDraft(
        topic=topic[:200],
        level="some_experience",
        guidance="\n".join(guidance)[:4000],
        teaching_style="Use concrete, everyday examples.",
    )


_STUB_QUESTIONS: tuple[tuple[str, str, tuple[str, ...], bool], ...] = (
    (
        "What will you mostly use this for?",
        "Decides what the path ends on.",
        ("Work", "A personal project", "Curiosity"),
        False,
    ),
    (
        "How much do you know already?",
        "Sets where the path starts.",
        ("Nothing yet", "The basics", "Quite a lot"),
        False,
    ),
    (
        "How big should the path be?",
        "Shapes how many lessons the outline gets.",
        ("Short, about 8 lessons", "Medium, about 15", "Thorough, 25 or more"),
        False,
    ),
    (
        "Anything to leave out?",
        "Pick any, or none.",
        ("History", "Theory", "Tooling"),
        True,
    ),
    (
        "How do you like to learn?",
        "Sets the teaching style.",
        ("Examples first", "Theory first"),
        False,
    ),
    (
        "How much time do you have each day?",
        "Sets how long each lesson runs.",
        ("Ten minutes", "Half an hour"),
        False,
    ),
)


def _build_interview_questions(text: str) -> InterviewQuestions:
    """Four deterministic questions, skipping any the prompt says were asked."""
    asked = {question for question, _ in _stub_answers(text)}
    fresh = [q for q in _STUB_QUESTIONS if q[0] not in asked]
    round_ = len(asked) + 1
    while len(fresh) < MIN_QUESTIONS:
        fresh.append(
            (
                f"What else should change? ({round_}.{len(fresh) + 1})",
                "Anything the draft still misses.",
                ("Nothing more", "Make it shorter"),
                False,
            )
        )
    return InterviewQuestions(
        questions=[
            InterviewQuestion(prompt=p, why=w, options=list(o), multi=m)
            for p, w, o, m in fresh[:4]
        ]
    )


# --- the Starting point agent (agents/starting_point.py) -----------------------
# Two prerequisite and three core questions on the topic, the right option at a
# fixed index each (the service shuffles them), so e2e and the demo can steer
# every standing through the grader's word-count rule above.


def _build_starting_point_questions(topic: str) -> StartingPointQuestions:
    concepts: tuple[tuple[Literal["prerequisite", "core"], str], ...] = (
        ("prerequisite", f"What {topic} builds on"),
        ("prerequisite", f"The vocabulary of {topic}"),
        ("core", f"The core idea of {topic}"),
        ("core", f"How {topic} works in practice"),
        ("core", f"Where {topic} goes wrong"),
    )
    return StartingPointQuestions(
        concept_questions=[
            StartingPointQuestion(
                concept=concept[:60],
                tier=tier,
                stem=f"Which statement about {concept.lower()} is right?",
                options=[
                    f"It follows from one principle that holds in every case ({n}).",
                    f"It depends only on memorising the terms ({n}).",
                    f"It has no effect on the rest of the subject ({n}).",
                ],
                correct_index=0,
                explanation=f"{concept} rests on one principle that always holds.",
                key_points=[
                    f"States the principle behind {concept.lower()}.",
                    "Applies the principle to the question.",
                ],
                misconceptions=["Thinks memorising terms is understanding."],
            )
            for n, (tier, concept) in enumerate(concepts, start=1)
        ]
    )


# --- the streamed (tutor) branch — Phase 2, TDD §11 (D10) ----------------------

# The stub's own Read-passage lead heading (see :func:`_build_read_passage`).
# Matching *this* shape — rather than "the first heading in the prompt" — keeps
# the slice unambiguous: the tutor's system prompt (AL-210) is full of headings
# of its own, and only the passage's belongs to the lesson.
_PASSAGE_LEAD_RE = re.compile(r"^## (Lesson \d+: the [^\n]+)$", re.MULTILINE)

# "Several" deltas: enough for progressive rendering to be visible, and enough
# that `[force-tutor-failure]` fires with deltas still owed.
_TUTOR_DELTA_COUNT = 6
_FAILURE_AFTER_DELTAS = 2

_TUTOR_OPENERS = (
    "Good question.",
    "Happy to unpack that.",
    "Let's take that a step at a time.",
    "That one is worth pulling apart.",
    "Here is how this lesson handles it.",
    "Let's stay with the passage on this.",
)

# W15's assertion target: a refusal must read as a *boundary*, not a failure —
# no "something went wrong", no "try again" (PRD §5.7). Exported so the e2e and
# integration suites assert the exact wording rather than re-describing it.
TUTOR_REFUSAL_REPLY = (
    "I am not going to help with that one — it sits outside what this tutor "
    "covers, and I would rather say so plainly than answer it badly. Nothing "
    "has broken here: this is a boundary, not a failure. I am still right here "
    "for the lesson you are reading, so ask me about the passage and we can "
    "pick straight back up."
)

# Contradiction handling (CONTEXT.md; PRD §5.7b): correct it, attribute the
# difference plainly, and say what the Quick check expects.
_LESSON_ERROR_CORRECTION_BLOCK = (
    f"One flag before we go on: this lesson's passage says that "
    f"{LESSON_ERROR_FALSE_CLAIM}, and that is not right — {LESSON_ERROR_CORRECTION}. "
    f"I am naming the difference rather than quietly working around it, because "
    f"the Quick check on this lesson is keyed to the passage: it expects "
    f"**{LESSON_ERROR_FALSE_VALUE}**."
)


class TutorCheckPayload(TypedDict):
    """The ``pose_tutor_check`` arguments the stub emits (AL-210's tool shape)."""

    stem: str
    options: list[str]
    correct_index: int
    explanation: str


def stub_passage_slice(text: str) -> str | None:
    """The recognizable slice of a stub Read passage inside ``text``, if any.

    The lead heading of :func:`_build_read_passage`, without its ``##`` marker —
    so the returned string appears verbatim both in the passage source and in
    the passage as rendered. That is what makes e2e's groundedness assertion
    *structural*: the reply quotes it, the rendered lesson contains it.

    Returns ``None`` for anything that is not a stub passage (a real
    provider-generated lesson, or a prompt with no passage in it at all), and
    the reply then simply carries no quote — the stub never invents one.
    """
    match = _PASSAGE_LEAD_RE.search(text)
    return match.group(1) if match else None


def build_stub_tutor_check(question: str) -> TutorCheckPayload:
    """A deterministic, valid ``pose_tutor_check`` payload for ``question``.

    Valid by the same option invariants a Quick check obeys (3-4 distinct
    options, in-range ``correct_index``, non-empty stem/explanation) — a Tutor
    check is a *different entity*, but the shape is the same one. Public so
    tests, AL-220, and the e2e suite can assert the exact payload.
    """
    seed = _seed(f"{question}|tutor-check")
    options = [
        f"Because the passage's {_pick(_ASPECTS, seed)} say so",
        f"Because of an unrelated claim about {_pick(_ASPECTS, seed + 1)}",
        f"Because of a common misconception about {_pick(_ASPECTS, seed + 2)}",
        f"Because of a partially-correct reading of {_pick(_ASPECTS, seed + 3)}",
    ]
    correct_index = seed % len(options)
    return TutorCheckPayload(
        stem=(
            "Here is one back at you: which reading best matches what the "
            f"passage says about its {_pick(_ASPECTS, seed)}?"
        ),
        options=options,
        correct_index=correct_index,
        # By text, not by position — the delivered options are re-ordered
        # (``domains/answer_order.py``), exactly as for a Quick check.
        explanation=(
            f"**{options[correct_index]}** is the one the passage supports; "
            "the others drift away from it."
        ),
    )


# --- the proposal payload (Phase 2B, TDD §4/§5.1) ------------------------------


class ProposedLesson(TypedDict):
    """One lesson an Addition inserts."""

    title: str


class ProposedUnit(TypedDict):
    """The new unit an Addition may group its lessons under."""

    title: str
    summary: str


class AddLessonsOperation(TypedDict):
    """The ``add_lessons`` operation shape (TDD §4)."""

    insert_at_position: int
    new_unit: ProposedUnit | None
    lessons: list[ProposedLesson]
    rationale: str
    estimated_minutes: int


class ReviseLessonOperation(TypedDict):
    """The ``revise_lesson`` operation shape (TDD §4)."""

    lesson_id: str
    instruction: str
    new_title: str | None
    rationale: str


class PathProposalPayload(TypedDict):
    """The ``propose_path_edit`` arguments the stub emits (AL-310's tool shape).

    Exactly TDD §4's fixed payload — ``{operations, summary}`` over a closed
    two-shape vocabulary (D1). The shapes are discriminated structurally (an
    Addition carries ``lessons``, a Revision carries ``lesson_id``), which is how
    the rest of this module dispatches too; if AL-310's schema ends up tagging
    them, adding a tag here is additive.
    """

    operations: list[AddLessonsOperation | ReviseLessonOperation]
    summary: str


# The sentinel Addition's size: "a couple of lessons", well under
# `MAX_LESSONS_PER_PROPOSAL` (12 — config's number, not the stub's; this module
# reads no config).
_ADDITION_LESSON_COUNT = 2
# Its cost line, in the Proposal card's "adds 2 lessons ≈ 10 min" shape.
_ADDITION_MINUTES_PER_LESSON = 5


def build_stub_addition_proposal(
    question: str, *, insert_at_position: int
) -> PathProposalPayload:
    """A deterministic, valid 2-lesson **Addition** at ``insert_at_position``.

    Public so the unit, integration, and e2e suites can assert the exact payload
    the ``[force-proposal-add]`` sentinel produces. Titles are distinct by
    construction and shaped unlike :func:`_build_outline`'s, so an added lesson
    is recognizable in a rail full of generated ones.
    """
    seed = _seed(f"{question}|proposal-add|{insert_at_position}")
    lessons = [
        ProposedLesson(
            title=(
                f"Added on request: the {_pick(_ASPECTS, seed + index)} "
                f"({index + 1} of {_ADDITION_LESSON_COUNT})"
            )
        )
        for index in range(_ADDITION_LESSON_COUNT)
    ]
    operations: list[AddLessonsOperation | ReviseLessonOperation] = [
        AddLessonsOperation(
            insert_at_position=insert_at_position,
            new_unit=None,
            lessons=lessons,
            rationale=(
                f"You asked for more on the {_pick(_ASPECTS, seed)} here, and the "
                f"path does not cover them yet."
            ),
            estimated_minutes=_ADDITION_LESSON_COUNT * _ADDITION_MINUTES_PER_LESSON,
        )
    ]
    return PathProposalPayload(
        operations=operations,
        summary=(
            f"Adds {_ADDITION_LESSON_COUNT} lessons at position "
            f"{insert_at_position}, about "
            f"{_ADDITION_LESSON_COUNT * _ADDITION_MINUTES_PER_LESSON} minutes. "
            "Nothing you have already worked through moves."
        ),
    )


def build_stub_revision_proposal(
    question: str, *, lesson_id: str
) -> PathProposalPayload:
    """A deterministic, valid **Revision** of the lesson ``lesson_id``.

    The instruction is :data:`SHAPING_REVISION_INSTRUCTION` verbatim — that is
    what makes the regenerated passage carry :data:`REVISED_PASSAGE_MARKER` once
    apply has written it to ``revision_instruction`` (D7, W18).
    """
    seed = _seed(f"{question}|proposal-revise|{lesson_id}")
    operations: list[AddLessonsOperation | ReviseLessonOperation] = [
        ReviseLessonOperation(
            lesson_id=lesson_id,
            instruction=SHAPING_REVISION_INSTRUCTION,
            new_title=f"Revised on request: the {_pick(_ASPECTS, seed)} of this lesson",
            rationale=(
                "You have not started this lesson yet, so it can be re-pitched "
                "in place rather than added around."
            ),
        )
    ]
    return PathProposalPayload(
        operations=operations,
        summary=(
            "Revises one lesson you have not started yet, keeping its place in "
            "the path. Nothing is added, removed, or reordered."
        ),
    )


def _read_first_shapeable_position(prompt: str) -> int:
    """The engagement boundary the shaping prompt states (AL-310/AL-311 contract).

    Mandatory, never defaulted: see the module docstring. Without it the stub
    cannot say where an Addition may legally land.
    """
    match = _FIRST_SHAPEABLE_POSITION_RE.search(prompt)
    if match is None:
        raise StubModelForcedError(
            "shaping prompt is missing a parseable 'first_shapeable_position=<N>' "
            "(the AL-310/AL-311 contract); the stub cannot place a valid Addition "
            "at the engagement boundary, so [force-proposal-add] could not be "
            "honoured"
        )
    return int(match.group(1))


def _read_first_shapeable_lesson_id(prompt: str) -> str:
    """The id of the first unengaged lesson — the Revision target (same contract)."""
    match = _FIRST_SHAPEABLE_LESSON_ID_RE.search(prompt)
    if match is None:
        raise StubModelForcedError(
            "shaping prompt is missing a parseable "
            "'first_shapeable_lesson_id=<uuid>' (the AL-310/AL-311 contract); the "
            "stub cannot name an unengaged Revision target, so "
            "[force-proposal-revise] could not be honoured"
        )
    return match.group(1)


def _last_user_text(messages: Sequence[ModelMessage]) -> str:
    """The most recent user-prompt string — the learner's question this turn.

    Deliberately *not* :func:`_user_text`: prior turns ride as ``message_history``
    (TDD §5.2), so concatenating them would make an old question's sentinel fire
    forever. The last user prompt is the question, and the sentinels are its.

    A tool round trip (``[force-tutor-check]``) appends no user prompt, so the
    follow-up leg still reads the same question — which is what keeps the
    sentinel behavior stateless across both legs.
    """
    for message in reversed(messages):
        for part in reversed(getattr(message, "parts", [])):
            if isinstance(part, UserPromptPart) and isinstance(part.content, str):
                return part.content
    return ""


def _prompt_text(messages: Sequence[ModelMessage], info: AgentInfo) -> str:
    """Every instruction/system/user string in the request, concatenated.

    This is where the assembled lesson context lives, wherever AL-210/AL-211
    choose to put it (dynamic system prompt or user prompt) — so the passage
    scan below does not depend on that choice. Model *responses* are excluded on
    purpose: a prior reply that already corrected a lesson error would otherwise
    re-trigger the correction by quoting it.
    """
    texts: list[str] = []
    if info.instructions:
        texts.append(info.instructions)
    for message in messages:
        for part in getattr(message, "parts", []):
            if isinstance(part, SystemPromptPart | UserPromptPart) and isinstance(
                part.content, str
            ):
                texts.append(part.content)
    return "\n".join(texts)


def _tool_called_this_run(messages: Sequence[ModelMessage], tool_name: str) -> bool:
    """True when ``tool_name`` was already called in this run's messages.

    Statelessness without a counter: the *conversation* records that the check
    was posed (or the proposal made), so the leg after the tool return streams
    the reply instead of calling the tool a second time.

    Bounded to the parts *after* the last :class:`UserPromptPart` — literally
    this run's messages. A check posed on an *earlier* turn rides in
    ``message_history`` (TDD §5.2), and must neither suppress a later
    ``[force-tutor-check]`` nor inject the "check just above" line into a reply
    that posed nothing. The same holds for ``propose_path_edit`` (Phase 2B).
    """
    parts = [part for message in messages for part in getattr(message, "parts", [])]
    asked = max(
        (i for i, part in enumerate(parts) if isinstance(part, UserPromptPart)),
        default=-1,
    )
    return any(
        isinstance(part, ToolCallPart | ToolReturnPart) and part.tool_name == tool_name
        for part in parts[asked + 1 :]
    )


def _split_deltas(text: str) -> list[str]:
    """``text`` split into :data:`_TUTOR_DELTA_COUNT` chunks at word boundaries.

    Concatenating the result reproduces ``text`` exactly (whitespace and all),
    so a client that accumulates deltas ends up with the reply verbatim —
    exactly, that is, for text that does not *start* with whitespace, which the
    tokenizer would drop. Every reply this stub builds satisfies that.
    """
    tokens = re.findall(r"\S+\s*", text)
    if not tokens:
        return [text]
    count = min(_TUTOR_DELTA_COUNT, len(tokens))
    base, extra = divmod(len(tokens), count)
    chunks: list[str] = []
    start = 0
    for index in range(count):
        size = base + (1 if index < extra else 0)
        chunks.append("".join(tokens[start : start + size]))
        start += size
    return chunks


def _build_tutor_reply(
    question: str,
    *,
    passage_slice: str | None,
    lesson_error: bool,
    check_posed: bool,
    proposal_made: bool,
) -> str:
    """A deterministic Markdown reply to ``question`` (Phase 1's ``_seed`` trick).

    Markdown for the same reason the Read passage is (``_build_read_passage``):
    the reply renders through ``components/markdown.tsx``, so e2e should be
    rendering real Markdown on every run.
    """
    seed = _seed(question)
    blocks = [
        f"{_pick(_TUTOR_OPENERS, seed)} You asked: “{question}”."
        if question
        else _pick(_TUTOR_OPENERS, seed)
    ]
    if passage_slice is not None:
        blocks.append(
            f"The passage you are reading opens with “{passage_slice}”, and this "
            "answer stays inside it rather than reaching for outside material."
        )
    if lesson_error:
        blocks.append(_LESSON_ERROR_CORRECTION_BLOCK)
    blocks.append(
        "Two things to hold on to:\n\n"
        f"- The **{_pick(_ASPECTS, seed)}** the passage describes are what your "
        "question turns on.\n"
        f"- The {_pick(_ADJECTIVES, seed)} reading is the one the passage itself "
        "gives, not one imported from elsewhere."
    )
    if check_posed:
        blocks.append("I have put a check to you just above — have a go at it.")
    if proposal_made:
        # The Proposal is a card, not prose: the reply points at it and stops
        # short of claiming anything has changed. Only **Apply** changes a path.
        blocks.append(
            "I have put a proposal above. Nothing has changed on your path yet — "
            "look it over and tap **Apply** if it is what you wanted."
        )
    blocks.append("Ask a follow-up if any part of that is still unclear.")
    return "\n\n".join(blocks)


def _forced_proposal(
    asked: str, question: str, prompt: str
) -> PathProposalPayload | None:
    """The payload a shaping proposal sentinel in ``asked`` forces, if any.

    ``question`` is the cleaned ask (the deterministic seed); ``prompt`` is the
    whole request, where the shaping deps block states the engagement boundary.
    Add wins over revise if both are present — an arbitrary but fixed order, so
    the combination is deterministic rather than undefined.
    """
    if FORCE_PROPOSAL_ADD in asked:
        return build_stub_addition_proposal(
            question, insert_at_position=_read_first_shapeable_position(prompt)
        )
    if FORCE_PROPOSAL_REVISE in asked:
        return build_stub_revision_proposal(
            question, lesson_id=_read_first_shapeable_lesson_id(prompt)
        )
    return None


def _tool_call_deltas(
    name: str, payload: TutorCheckPayload | PathProposalPayload
) -> Iterator[DeltaToolCalls]:
    """``payload`` as a call to the tool ``name``, split across two deltas.

    Two rather than one so the consumer's tool-argument accumulation is
    exercised, not just a single whole-payload part.
    """
    args = json.dumps(payload)
    split = len(args) // 2
    yield {0: DeltaToolCall(name=name, json_args=args[:split])}
    yield {0: DeltaToolCall(json_args=args[split:])}


async def _stub_stream(
    messages: list[ModelMessage], info: AgentInfo
) -> AsyncIterator[str | DeltaToolCalls]:
    """The deterministic streamed callback — the tutor and shaping branches.

    Phase 2 TDD §11/D10 for the tutor; Phase 2B TDD §11/D12 for shaping. No
    output-schema dispatch: only these two stream, and the sentinel in the
    question is what tells them apart when it matters — a shaping turn with no
    sentinel is answered like any other question, which is what keeps the
    in-lesson tutor bit-identical (W21).

    Sentinel precedence, in the order applied below: ``[force-tutor-check]`` and
    then ``[force-proposal-add]`` / ``[force-proposal-revise]`` take the tool-call
    leg (nothing else can run on it — there is no text); then
    ``[force-tutor-refusal]`` and ``[force-shaping-decline]`` choose the text;
    then ``[force-tutor-failure]`` / ``[force-shaping-failure]`` interrupt
    whichever text is being streamed. So combining a tool sentinel with a failure
    fails the leg *after* the tool call, which is the only reading that keeps each
    sentinel's meaning intact.
    """
    asked = _last_user_text(messages)
    question = clean_topic(asked)
    prompt = _prompt_text(messages, info)
    check_posed = _tool_called_this_run(messages, TUTOR_CHECK_TOOL_NAME)
    proposal_made = _tool_called_this_run(messages, PROPOSE_PATH_EDIT_TOOL_NAME)

    if FORCE_TUTOR_CHECK in asked and not check_posed:
        check = build_stub_tutor_check(question)
        for delta in _tool_call_deltas(TUTOR_CHECK_TOOL_NAME, check):
            yield delta
        return

    proposal = _forced_proposal(asked, question, prompt) if not proposal_made else None
    if proposal is not None:
        for delta in _tool_call_deltas(PROPOSE_PATH_EDIT_TOOL_NAME, proposal):
            yield delta
        return

    if FORCE_TUTOR_REFUSAL in asked:
        reply = TUTOR_REFUSAL_REPLY
    elif FORCE_SHAPING_DECLINE in asked:
        reply = SHAPING_DECLINED_EDIT_REPLY
    else:
        reply = _build_tutor_reply(
            question,
            passage_slice=stub_passage_slice(prompt),
            lesson_error=LESSON_ERROR_FALSE_CLAIM in prompt,
            check_posed=check_posed,
            proposal_made=proposal_made,
        )

    forced_failure = FORCE_TUTOR_FAILURE in asked or FORCE_SHAPING_FAILURE in asked
    fail_after = _FAILURE_AFTER_DELTAS if forced_failure else None
    for index, delta in enumerate(_split_deltas(reply)):
        if index == fail_after:
            kind = "tutor" if FORCE_TUTOR_FAILURE in asked else "shaping"
            raise StubModelForcedError(
                f"forced {kind} failure after {index} deltas (mid-stream)"
            )
        yield delta


@cache
def build_stub_model() -> FunctionModel:
    """The process-wide deterministic stub :class:`FunctionModel`.

    ``@cache`` makes it a singleton: ``resolve_model("stub")`` returns the same
    object every call (identity, like the OpenRouter models), without a mutable
    module global. Tests that need a fresh instance construct
    ``FunctionModel(_stub_respond, stream_function=_stub_stream)`` directly.

    Both branches are bound: generation (outline/lesson) runs non-streamed
    through ``function``, the tutor runs streamed through ``stream_function``.
    """
    return FunctionModel(_stub_respond, stream_function=_stub_stream)
