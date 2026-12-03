import { ref, onMounted, onUnmounted } from 'vue'

/**
 * Composable for responsive breakpoint detection
 * Aligns with Vuetify breakpoints:
 * - Mobile: < 600px
 * - Tablet: 600px - 959px
 * - Desktop: >= 960px
 */
export function useBreakpoints() {
  const windowWidth = ref(window.innerWidth)

  const isMobile = ref(window.innerWidth < 600)
  const isTablet = ref(window.innerWidth >= 600 && window.innerWidth < 960)
  const isDesktop = ref(window.innerWidth >= 960)

  const updateBreakpoints = () => {
    windowWidth.value = window.innerWidth
    isMobile.value = window.innerWidth < 600
    isTablet.value = window.innerWidth >= 600 && window.innerWidth < 960
    isDesktop.value = window.innerWidth >= 960
  }

  onMounted(() => {
    window.addEventListener('resize', updateBreakpoints)
  })

  onUnmounted(() => {
    window.removeEventListener('resize', updateBreakpoints)
  })

  return {
    windowWidth,
    isMobile,
    isTablet,
    isDesktop
  }
}
