"""Unit tests for :mod:`aleph.domains.starting_point` (prototype; see the TDD)."""

from __future__ import annotations

import pytest

from aleph.domains.grading import Outcome, ReasoningGrade
from aleph.domains.material import MaterialMode
from aleph.domains.starting_point import (
    Standing,
    StartingPointAnswer,
    Tier,
    assess,
    standing,
)

C, X = Outcome.CORRECT, Outcome.INCORRECT
SOLID, PARTIAL, MISSING = (
    ReasoningGrade.SOLID,
    ReasoningGrade.PARTIAL,
    ReasoningGrade.MISSING,
)


def pre(concept: str, outcome: Outcome | None, why: ReasoningGrade | None = None):
    return StartingPointAnswer(concept, Tier.PREREQUISITE, outcome, why)


def core(concept: str, outcome: Outcome | None, why: ReasoningGrade | None = None):
    return StartingPointAnswer(concept, Tier.CORE, outcome, why)


@pytest.mark.parametrize(
    ("outcome", "why", "expected"),
    [
        (C, SOLID, Standing.KNOWN),
        # A right option without a solid "why" might be a guess.
        (C, None, Standing.SHAKY),
        (C, PARTIAL, Standing.SHAKY),
        (C, MISSING, Standing.SHAKY),
        # A wrong option with part of the idea is shaky, not new.
        (X, PARTIAL, Standing.SHAKY),
        (X, MISSING, Standing.NEW),
        (X, None, Standing.NEW),
        (None, None, Standing.NEW),
    ],
)
def test_standing(outcome, why, expected) -> None:
    assert standing(core("x", outcome, why)) is expected


def test_missing_prerequisite_starts_new_even_when_core_is_known() -> None:
    result = assess(
        [
            pre("vectors", None),
            core("attention", C, SOLID),
            core("softmax", C, SOLID),
            core("heads", C, SOLID),
        ],
        mode=MaterialMode.START,
    )
    assert result.level == "new_to_it"
    assert result.guidance_lines == (
        "I already understand attention; softmax; heads: review briefly, "
        "don't re-teach.",
        "Before the Material, add short prep lessons on vectors.",
    )
    assert result.gaps == ("vectors",)
    assert result.suggest_mode is None


@pytest.mark.parametrize(
    ("known_core", "expected"),
    # Two thirds of three core questions is two: one known is not enough.
    [(1, "some_experience"), (2, "work_in_it"), (3, "work_in_it")],
)
def test_work_in_it_needs_known_prerequisites_and_two_thirds_of_core(
    known_core, expected
) -> None:
    answers = [pre("vectors", C, SOLID)] + [
        core(f"c{n}", C, SOLID if n < known_core else PARTIAL) for n in range(3)
    ]
    assert assess(answers, mode=MaterialMode.START).level == expected


def test_shaky_prerequisite_blocks_work_in_it() -> None:
    answers = [pre("vectors", C, PARTIAL)] + [core(f"c{n}", C, SOLID) for n in range(3)]
    result = assess(answers, mode=MaterialMode.START)
    assert result.level == "some_experience"
    assert result.gaps == ("vectors",)


def test_nothing_known_is_new_to_it() -> None:
    answers = [pre("vectors", C, PARTIAL), core("a", None), core("b", X)]
    assert assess(answers, mode=MaterialMode.START).level == "new_to_it"


def test_teach_this_suggests_start_from_this_instead_of_prep_lessons() -> None:
    result = assess(
        [pre("vectors", X, MISSING), core("attention", C, PARTIAL)],
        mode=MaterialMode.TEACH,
    )
    assert result.suggest_mode is MaterialMode.START
    assert result.guidance_lines == ("I'm shaky on attention: go slowly there.",)
    # The prerequisite is the gap searched first; a shaky core concept is not a
    # gap, because the Material teaches it anyway.
    assert result.gaps == ("vectors",)


def test_gaps_order_and_cap() -> None:
    result = assess(
        [
            core("c1", None),
            pre("p1", C, PARTIAL),
            pre("p2", None),
            core("c2", X),
        ],
        mode=MaterialMode.START,
    )
    assert result.gaps == ("p2", "p1", "c1")


def test_topic_alone_gets_prep_lessons_and_no_mode_change() -> None:
    result = assess([pre("vectors", None), core("attention", C, SOLID)], mode=None)
    assert result.suggest_mode is None
    assert result.guidance_lines == (
        "I already understand attention: review briefly, don't re-teach.",
        "Start with short prep lessons on vectors.",
    )
