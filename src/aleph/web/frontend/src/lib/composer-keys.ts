// Shared send gesture for the rail composers (tutor and shaping alike), and the
// same contract every one of Matt's apps with an agent chat box follows:
//
//  - Enter sends, with or without Cmd, Ctrl or Alt. Shift+Enter is left to the
//    textarea, which starts a new line at the caret.
//  - Enter that confirms an input-method candidate never sends. Mid-composition
//    the characters live in the IME's buffer, not in the controlled `value`, so
//    sending there would post the stale prefix and eat the commit chord. Safari
//    reports that Enter only as `keyCode === 229`.
//  - On a touch screen return starts a new line and the Send button sends: a
//    phone keyboard has no Shift+Enter, so return is its only way to break a line.
//
// Pair it with a box that grows with its text up to a max height and a Send
// button that is always shown on touch screens.

import type { KeyboardEvent } from "react";

/**
 * Wire this to a composer `<textarea>`'s `onKeyDown`. Disabled/streaming
 * composers need no guard here: the rails' own `send` already refuses while
 * `status === "streaming"`, so this simply calls it.
 */
export function sendOnEnter(event: KeyboardEvent<HTMLTextAreaElement>, send: () => void): void {
  if (event.key !== "Enter" || event.shiftKey) return;
  if (event.nativeEvent.isComposing || event.keyCode === 229) return;
  if (window.matchMedia?.("(pointer: coarse)").matches) return;
  event.preventDefault();
  send();
}
