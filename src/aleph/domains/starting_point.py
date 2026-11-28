"""Starting point: what a Starting point's answers say about where a learner starts.

docs/tdds/starting-point.md D6. A Starting point asks a few questions about a
path's Topic, and its Material when there is one, before the path is built;
each answer is graded the way a Quick check's Attempt and Reasoning are
(``domains/grading.py``). This module turns those grades into a **Starting
point result**: a proposed Level, the concepts the learner already knows, is
shaky on, or is new to, the Guidance lines that say so, and whether *Teach
this* should become *Start from this* (with Material only). Everything here is
a proposal the New path form shows; the learner applies and edits it
(Constitution §2). The rule lives here, not in a prompt (Constitution §5).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Literal

from aleph.domains.grading import Outcome, ReasoningGrade
from aleph.domains.material import MaterialMode

if TYPE_CHECKING:
    from collections.abc import Sequence

# The API's Level values (``models.enums.Level``); domains may not import models.
StartingLevel = Literal["new_to_it", "some_experience", "work_in_it"]

# Gaps searched for suggested Material, most important first.
MAX_GAPS = 3
# Share of core questions a learner must know for "I work in it".
WORK_IN_IT_SHARE = 2 / 3


class Tier(StrEnum):
    """What a question probes: what the Material assumes, or what it teaches."""

    PREREQUISITE = "prerequisite"
    CORE = "core"


class Standing(StrEnum):
    """Where the learner stands on one question's concept."""

    KNOWN = "known"
    SHAKY = "shaky"
    NEW = "new"


@dataclass(frozen=True)
class StartingPointAnswer:
    """One graded answer.

    ``outcome`` is ``None`` for "I don't know yet". ``reasoning`` is ``None``
    when the learner gave no reasoning or grading it failed: either way the
    option alone cannot show the concept is known.
    """

    concept: str
    tier: Tier
    outcome: Outcome | None
    reasoning: ReasoningGrade | None = None


@dataclass(frozen=True)
class StartingPointResult:
    level: StartingLevel
    known: tuple[str, ...]
    shaky: tuple[str, ...]
    new: tuple[str, ...]
    gaps: tuple[str, ...]
    guidance_lines: tuple[str, ...]
    suggest_mode: MaterialMode | None


def standing(answer: StartingPointAnswer) -> Standing:
    """Known only when the right option comes with a solid "why"."""
    if answer.outcome is None:
        return Standing.NEW
    if answer.outcome is Outcome.CORRECT and answer.reasoning is ReasoningGrade.SOLID:
        return Standing.KNOWN
    if answer.outcome is Outcome.INCORRECT and answer.reasoning in (
        None,
        ReasoningGrade.MISSING,
    ):
        return Standing.NEW
    return Standing.SHAKY


def _unique(concepts: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(concepts))


def _level(answers: Sequence[StartingPointAnswer]) -> StartingLevel:
    prereqs = [standing(a) for a in answers if a.tier is Tier.PREREQUISITE]
    core = [standing(a) for a in answers if a.tier is Tier.CORE]
    if Standing.NEW in prereqs:
        return "new_to_it"
    known_core = core.count(Standing.KNOWN)
    if (
        core
        and all(s is Standing.KNOWN for s in prereqs)
        and known_core >= math.ceil(WORK_IN_IT_SHARE * len(core))
    ):
        return "work_in_it"
    if Standing.KNOWN not in prereqs and all(s is Standing.NEW for s in core):
        return "new_to_it"
    return "some_experience"


def assess(
    answers: Sequence[StartingPointAnswer], *, mode: MaterialMode | None
) -> StartingPointResult:
    """Derive the result a set of graded answers supports.

    ``mode`` is ``None`` for a check on a Topic alone, with no Material.
    """
    by: dict[Standing, list[StartingPointAnswer]] = {s: [] for s in Standing}
    for answer in answers:
        by[standing(answer)].append(answer)

    known_core = _unique([a.concept for a in by[Standing.KNOWN] if a.tier is Tier.CORE])
    shaky = _unique([a.concept for a in by[Standing.SHAKY]])
    new_prereqs = _unique(
        [a.concept for a in by[Standing.NEW] if a.tier is Tier.PREREQUISITE]
    )
    new_core = _unique([a.concept for a in by[Standing.NEW] if a.tier is Tier.CORE])

    lines: list[str] = []
    if known_core:
        lines.append(
            f"I already understand {'; '.join(known_core)}: review briefly, "
            "don't re-teach."
        )
    if shaky:
        lines.append(f"I'm shaky on {'; '.join(shaky)}: go slowly there.")
    suggest_mode = None
    if new_prereqs:
        if mode is MaterialMode.TEACH:
            # Teach this stays inside the Material, so a missing prerequisite
            # needs Material that covers it or a path that may go beyond it.
            suggest_mode = MaterialMode.START
        else:
            where = "Before the Material, add" if mode else "Start with"
            lines.append(f"{where} short prep lessons on {'; '.join(new_prereqs)}.")

    shaky_prereqs = [
        a.concept
        for a in by[Standing.SHAKY]
        if a.tier is Tier.PREREQUISITE and a.concept not in new_prereqs
    ]
    gaps = _unique([*new_prereqs, *shaky_prereqs, *new_core])[:MAX_GAPS]
    return StartingPointResult(
        level=_level(answers),
        known=_unique([a.concept for a in by[Standing.KNOWN]]),
        shaky=shaky,
        new=_unique([*new_prereqs, *new_core]),
        gaps=gaps,
        guidance_lines=tuple(lines),
        suggest_mode=suggest_mode,
    )
