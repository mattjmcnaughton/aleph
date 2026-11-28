# PRD: Starting point

**Status:** S1 (a Topic alone) built behind the dark `starting_point` flag;
S2–S4 not built. Product decisions agreed with Matt on 2026-11-28 (TDD,
"Decided with Matt").
**Design:** [TDD](../tdds/starting-point.md). Builds on
[Linked Material](linked-material.md) and the Quick check's **Reasoning** grading.

## Problem

A learner picks their own **Level** and writes their own **Guidance** before a
path is built. Both are guesses. "Some experience" hides very different
learners, and nobody writes "skip the first two sections, I know them" without
having read the Material. So a path built from Material often re-teaches what the
learner already knows, or assumes something they don't.

## What the learner can do

The check works on a Topic alone or with Material.

**On a Topic alone,** once the Topic is filled, a **Check what you know** link
sits under Level. Build stays the main button.

**With Material** (links or pasted text), the learner presses
**Read my Material**. Aleph reads it right away instead of at Build, lists what it
read (each item, with its section count), and marks any item it couldn't read,
just as Build does today.

Then a card offers **Check what you know**: about 5 questions, about 3 minutes.
It is optional, and **Skip** goes straight to Build as today.

The questions:

- **1–2 prerequisite questions** on what the Topic assumes the learner already
  knows.
- **3–4 core questions** on what the Material teaches, spread across its
  sections, or, on a Topic alone, on what a path on it at their Level would
  teach first.

Each question is multiple choice with an **I don't know yet** option, and a short
**Why?** box. The Why is optional, but only an answer with a good Why counts as
*known*; a right option alone counts as *shaky*. Answers are sent together at the
end.

The result, **Where you're starting**, shows:

- Each concept as **Know it**, **Shaky** or **New to you**, with the right answer
  and a sentence of feedback on their Why.
- **Suggested changes** to the form, each with a checkbox:
  - a different **Level**, when the answers support one;
  - **Guidance** lines added below their own, such as "I already understand
    attention; softmax: review briefly, don't re-teach." or "Before the Material,
    add short prep lessons on vectors.";
  - **Start from this** instead of **Teach this** (with Material only), when a
    prerequisite is missing and Teach this would stay inside the Material.
- **Material for your gaps:** up to 5 links Aleph found for the concepts they
  missed, each with the gap it covers and an **Add** button. Adding one reads it
  into their Material like any other link. On a Topic alone, it starts their
  Material, in Start from this.

**Use these** fills the form with the checked changes. Nothing is applied until
then, and the learner can still edit every field before **Build**
(Constitution §2). Build then works as today.

## What the result changes in the path

The path is built by today's outline and lessons from the form as submitted. The
check changes only the inputs the learner accepted:

- **Level** sets the outline's and lessons' depth, as today.
- **Guidance lines** ask the outline to give known concepts at most a short
  review, to go slowly on shaky ones, and, in Start from this, to add prep
  lessons before the Material.
- **Added Material** makes prep lessons on a gap grounded in a real source. In
  Teach this, it is the way to cover a missing prerequisite without leaving the
  Material.

Lessons are never hidden or skipped after the path exists: the outline simply
doesn't include what the learner already knows.

## Out of scope for the first slices

- Keeping the result on the path, or showing it to the tutor or the Learning
  summary.
- Re-taking the check, or a check after the path exists.
- Paper and PDF Material. The [papers design](https://ampcode.com/threads/T-01a21d61-597b-77c9-baef-909e8fc0576e)
  plugs into the same Material draft; the check needs nothing paper-specific.

## Success

- Judged by reading real paths built with and without the check from the same
  Topic or Material (Constitution §9): known concepts get a short review or none, and
  missing prerequisites get prep lessons or added Material.
- Of learners shown the card, the share who finish the check, and of those the
  share who press Use these and then Build.
- Cost stays under $0.10 per check (see the TDD).
