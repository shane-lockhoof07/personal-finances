import { computed } from 'vue'
import { useDisplay } from 'vuetify'

/**
 * Responsive breakpoints, read from Vuetify's display state (one shared
 * listener, already correct on the first render):
 * - Mobile:  < 600px   (every iPhone in portrait: 375-440pt wide)
 * - Tablet:  600-959px (phones in landscape, narrow desktop windows)
 * - Desktop: >= 960px
 * - Wide:    >= 1280px (room for the permanent nav drawer beside the page;
 *                       a half-screen window on a 1920 monitor is 960 wide)
 */
export function useBreakpoints() {
  const display = useDisplay()

  const windowWidth = computed(() => display.width.value)
  const windowHeight = computed(() => display.height.value)
  const isMobile = computed(() => display.xs.value)
  const isTablet = computed(() => display.sm.value)
  const isDesktop = computed(() => display.mdAndUp.value)
  const isWide = computed(() => display.lgAndUp.value)

  /**
   * A chart height for this window: `desktop` px on desktop windows tall
   * enough for it, shrinking on short windows (a 720px laptop screen) so a
   * chart and its heading fit on screen together, and `mobile` px on phones.
   */
  const chartHeight = (desktop = 500, mobile = 340) =>
    computed(() => {
      if (isMobile.value) return `${mobile}px`
      // Leave room for the app bar, the tab bar and the card's own heading.
      const fit = Math.round(windowHeight.value - 220)
      return `${Math.max(Math.min(desktop, fit), Math.min(desktop, 360))}px`
    })

  return {
    windowWidth,
    windowHeight,
    isMobile,
    isTablet,
    isDesktop,
    isWide,
    chartHeight,
  }
}
