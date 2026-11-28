// The Aleph brand mark and lockup. `AlephGlyph` is the single source of the mark;
// every surface that needs it (top-chrome lockup, sign-in, empty states, the
// tutor rail) renders it through here rather than hand-building one.
//
// The mark is "Point": Borges' Aleph, the point in space that contains all
// points. Three circles, tangent at one spot low in the frame, converge on a
// solid point. It is the same drawing as `public/icons/aleph-icon.svg` (the Home
// Screen icon) and `public/icons/aleph.svg` (the favicon), and it needs no font.
//
// The mark carries an **accent**, not a fixed colour: teal is the brand's and the
// path's, iris is the tutor's (PRD §5.10). Both are variants of one component for
// the reason this file exists at all: a second hand-built mark drifts.

const GLYPH_SIZES = {
  "2xs": "h-5 w-5", // 20px: the mark beside a tutor message
  xs: "h-7 w-7", // 28px: the tutor rail's header mark, the lockup
  sm: "h-9 w-9", // 36px
  md: "h-12 w-12", // 48px: empty-state illustration
  lg: "h-16 w-16", // 64px: sign-in
} as const;

/** The mark's colour: the whole accent, in one string. */
const GLYPH_ACCENTS = {
  teal: "text-teal",
  iris: "text-iris",
} as const;

export type AlephGlyphSize = keyof typeof GLYPH_SIZES;
export type AlephGlyphAccent = keyof typeof GLYPH_ACCENTS;

/** The mark on its own: the point and its rings, in the accent colour. */
export function AlephGlyph({
  size = "sm",
  accent = "teal",
}: {
  size?: AlephGlyphSize;
  accent?: AlephGlyphAccent;
}) {
  return (
    <svg
      viewBox="103 97 306 306"
      aria-hidden="true"
      // `shrink-0` matters only where the mark sits in a flex row beside prose
      // (the tutor's message bubbles); everywhere else it is inert.
      className={`inline-block shrink-0 ${GLYPH_ACCENTS[accent]} ${GLYPH_SIZES[size]}`}
    >
      <g fill="none" stroke="currentColor" strokeWidth="28">
        <circle cx="256" cy="250" r="136" strokeOpacity="0.3" />
        <circle cx="256" cy="296" r="90" strokeOpacity="0.6" />
      </g>
      <circle cx="256" cy="338" r="62" fill="currentColor" />
    </svg>
  );
}

/** Brand lockup: the mark beside the wordmark, set in the reading face. */
export function AlephLogo() {
  return (
    <span className="inline-flex items-center gap-2.5">
      <AlephGlyph size="xs" />
      <span className="font-serif text-[1.1875rem] font-medium tracking-[-0.01em] text-porcelain">
        Aleph
      </span>
    </span>
  );
}
