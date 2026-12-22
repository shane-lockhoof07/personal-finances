/**
 * plugins/tabSlider.js
 *
 * Experiment: an exaggerated, elastic tab underline. When a tab is picked,
 * the underline's leading end shoots past the new tab, the trailing end then
 * snaps across, and it wobbles into place.
 *
 * Vuetify animates the underline itself (a short 225ms slide) with no option
 * to change it, so this takes over: when a tab becomes selected, it reads
 * where Vuetify's animation starts (the old underline's position, encoded in
 * its first keyframe), cancels it and plays this one instead. If anything
 * about that changes in a Vuetify update, Vuetify's own slide simply stays.
 */

const reducedMotion = () =>
  window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

// Vuetify's first keyframe is `translateX(dx) scaleX(s)` around a left, right
// or centre origin: turn it back into the old underline's left and right.
function previousEdges (frame, next) {
  const m = /translateX\((-?[\d.e+-]+)px\)\s*scaleX\((-?[\d.e+-]+)\)/.exec(frame.transform || '')
  if (!m) return null
  const dx = parseFloat(m[1])
  const s = parseFloat(m[2])
  const w = next.width * s
  const origin = String(frame.transformOrigin || 'center')
  if (origin.startsWith('left')) return [next.left + dx, next.left + dx + w]
  if (origin.startsWith('right')) return [next.right + dx - w, next.right + dx]
  return null // origin centre: no movement, nothing to exaggerate
}

function stretch (slider) {
  const vuetify = slider.getAnimations().find(a => a.effect?.getKeyframes)
  if (!vuetify) return
  const first = vuetify.effect.getKeyframes()[0]
  // Measure the new underline at rest: while Vuetify's slide runs, its box
  // includes that slide's transform.
  vuetify.cancel()
  const next = slider.getBoundingClientRect()
  const prev = next.width && previousEdges(first, next)
  if (!prev) {
    vuetify.play() // nothing to exaggerate: let Vuetify's slide run after all
    return
  }

  const [pL, pR] = prev
  const { left: nL, right: nR, width: w } = next
  const dir = nL > pL ? 1 : -1 // 1: moving right
  const over = 0.25 * w + 16 // how far the leading end overshoots

  // Each frame is the underline's [left, right], drawn as a transform of the
  // new underline around its left edge.
  const frame = ([L, R], offset, easing) => ({
    transform: `translateX(${L - nL}px) scaleX(${Math.max(R - L, 1) / w})`,
    transformOrigin: 'left center',
    offset,
    easing,
  })
  const keyframes = dir > 0
    ? [
        frame([pL, pR], 0, 'cubic-bezier(0.5, 0, 0.2, 1)'),
        // Leading (right) end flies past the new tab; trailing end lags.
        frame([pL + 0.08 * (nL - pL), nR + over], 0.42, 'cubic-bezier(0.7, 0, 0.3, 1)'),
        // Trailing end snaps across, a little past; leading end springs back.
        frame([nL + 6, nR - 0.08 * w], 0.68, 'ease-in-out'),
        frame([nL - 2, nR + 4], 0.84, 'ease-in-out'),
        frame([nL, nR], 1),
      ]
    : [
        frame([pL, pR], 0, 'cubic-bezier(0.5, 0, 0.2, 1)'),
        frame([nL - over, pR - 0.08 * (pR - nR)], 0.42, 'cubic-bezier(0.7, 0, 0.3, 1)'),
        frame([nL + 0.08 * w, nR - 6], 0.68, 'ease-in-out'),
        frame([nL - 4, nR + 2], 0.84, 'ease-in-out'),
        frame([nL, nR], 1),
      ]
  slider.animate(keyframes, { duration: 560 })
}

export function installTabSlider () {
  if (typeof MutationObserver === 'undefined' || !document.body.animate) return
  new MutationObserver((mutations) => {
    if (reducedMotion()) return
    for (const m of mutations) {
      const el = m.target
      // A tab that has just become selected; Vuetify has already started its
      // slide on this tab's underline by the time the class lands.
      if (el.classList?.contains('v-tab--selected') && !(m.oldValue || '').includes('v-tab--selected')) {
        const slider = el.querySelector('.v-tab__slider')
        if (slider) stretch(slider)
      }
    }
  }).observe(document.body, {
    subtree: true,
    attributes: true,
    attributeFilter: ['class'],
    attributeOldValue: true,
  })
}
