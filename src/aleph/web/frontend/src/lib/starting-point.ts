// Pure helpers for the Starting point card (docs/tdds/starting-point.md).

/**
 * The learner's Guidance with the accepted lines added below it, each on its
 * own line. A line already present is not added twice, and a line that would
 * push the text past `max` is dropped whole: the learner's own text is never
 * cut.
 */
export function appendGuidance(guidance: string, lines: string[], max: number): string {
  let text = guidance.trimEnd();
  for (const line of lines) {
    if (text.split("\n").some((existing) => existing.trim() === line)) continue;
    const next = text ? `${text}\n${line}` : line;
    if (next.length > max) break;
    text = next;
  }
  return text;
}
