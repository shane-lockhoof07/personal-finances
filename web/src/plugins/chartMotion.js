/**
 * plugins/chartMotion.js
 *
 * Experiment: v-chart-motion, put on a chart's element, replays the chart's
 * own draw-in animation each time it comes back into view (returning to a
 * tab, scrolling back to it), not only the first time it is drawn. Leaving
 * is animated in CSS (styles/motion.css), keyed on the class added here.
 *
 * Works for both chart libraries the app uses, found from the element rather
 * than passed in, because several components create their chart only after
 * their data arrives.
 */

const reducedMotion = () =>
  window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

// The chart libraries are loaded when something is replayed, by which time the
// chart itself has loaded them: every page would pay for them otherwise.
async function replay (el) {
  if (reducedMotion()) return

  // ECharts marks the element it draws in; vue-echarts draws in a child.
  const host = el.hasAttribute('_echarts_instance_')
    ? el
    : el.querySelector('[_echarts_instance_]')
  if (host) {
    const { getInstanceByDom } = await import('echarts/core')
    const ec = getInstanceByDom(host)
    if (!ec || ec.isDisposed()) return
    // ECharts has no "play again": clearing and setting the same option
    // draws it from scratch, with its entry animation.
    const option = ec.getOption()
    ec.clear()
    ec.setOption(option)
    return
  }

  const canvas = el.tagName === 'CANVAS' ? el : el.querySelector('canvas')
  if (!canvas) return
  const { Chart } = await import('chart.js')
  const cj = Chart.getChart(canvas)
  if (cj) {
    cj.reset()
    cj.update()
  }
}

export const chartMotion = {
  mounted (el) {
    el.classList.add('chart-motion')
    if (typeof IntersectionObserver === 'undefined') return
    // The first sighting is the library's own first draw; replay only after
    // the chart has been out of sight (a hidden tab, scrolled away).
    let wasHidden = false
    let seen = false
    el._chartMotionObserver = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) {
          wasHidden = true
        } else {
          if (seen && wasHidden) replay(el)
          seen = true
          wasHidden = false
        }
      }
    }, { threshold: 0.15 })
    el._chartMotionObserver.observe(el)
  },
  beforeUnmount (el) {
    el._chartMotionObserver?.disconnect()
  },
}
