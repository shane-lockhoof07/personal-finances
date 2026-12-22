/**
 * plugins/vuetify.js
 *
 * Framework documentation: https://vuetifyjs.com`
 */

// Styles
import '@mdi/font/css/materialdesignicons.css'
// Served from the app itself: no font requests to third parties.
import 'roboto-fontface/css/roboto/roboto-fontface.css'
import 'vuetify/styles'
// Experiment: frosted-glass surfaces over a gradient.
import '@/styles/glass.css'
import '@/styles/motion.css'

// Composables
import { createVuetify } from 'vuetify'

// https://vuetifyjs.com/en/introduction/why-vuetify/#feature-guides
export default createVuetify({
  theme: {
    defaultTheme: 'dark',
  },
})
