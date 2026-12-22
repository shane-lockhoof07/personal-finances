/**
 * plugins/index.js
 *
 * Automatically included in `./src/main.js`
 */

// Plugins
import vuetify from './vuetify'
import router from '@/router'
import { chartMotion } from './chartMotion'
import { installTabSlider } from './tabSlider'

export function registerPlugins (app) {
  app
    .use(vuetify)
    .use(router)
    .directive('chart-motion', chartMotion)
  installTabSlider()
}
