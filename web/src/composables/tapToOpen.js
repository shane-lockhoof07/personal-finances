/**
 * Charts whose marks open a details dialog. With a mouse, hovering shows the
 * value and a click opens the dialog. A touch screen has no hover: its tap is
 * both, so the dialog covered the value before it could be read. There the
 * first tap on a mark shows its tooltip and a second tap on the same mark
 * opens the dialog.
 */

const SECOND_TAP_MS = 5000

/** True on a device whose main pointer cannot hover (a phone or tablet). */
export function isTouchScreen() {
  return typeof window !== 'undefined' && !!window.matchMedia &&
    window.matchMedia('(hover: none)').matches
}

/**
 * A gate for one chart: call it with a key for the tapped mark (its index,
 * or series and index); it answers whether this tap should open the dialog.
 */
export function createTapGate() {
  let lastKey = null
  let lastAt = 0
  return (key) => {
    if (!isTouchScreen()) return true
    const now = Date.now()
    if (key === lastKey && now - lastAt < SECOND_TAP_MS) {
      lastKey = null
      return true
    }
    lastKey = key
    lastAt = now
    return false
  }
}

/** A closing tooltip line telling touch users how to open the details. */
export function tapHint() {
  return isTouchScreen()
    ? '<div style="margin-top:4px;opacity:.7;font-size:11px">Tap again for details</div>'
    : ''
}
