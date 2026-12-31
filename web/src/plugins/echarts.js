/**
 * plugins/echarts.js
 *
 * ECharts with only what the app's charts use. Import it from here:
 * `import * as echarts from 'echarts'` brings in every chart type, map and
 * renderer, about twice the code.
 *
 * A chart that needs another series type, component or feature must add it
 * here. In a production build a missing one is simply not drawn, so look at the
 * console of `npm run dev`, which says what is missing.
 */
import { use } from 'echarts/core'
import { BarChart, LineChart, PieChart, SankeyChart } from 'echarts/charts'
import {
  DataZoomComponent,
  GraphicComponent,
  GridComponent,
  LegendComponent,
  TitleComponent,
  TooltipComponent,
} from 'echarts/components'
import { LabelLayout, LegacyGridContainLabel } from 'echarts/features'
import { CanvasRenderer } from 'echarts/renderers'

use([
  BarChart,
  LineChart,
  PieChart,
  SankeyChart,
  DataZoomComponent,
  GraphicComponent,
  GridComponent,
  LegendComponent,
  TitleComponent,
  TooltipComponent,
  LabelLayout,
  // The charts size their grids with `containLabel`, which ECharts 6 keeps
  // only as this optional feature.
  LegacyGridContainLabel,
  CanvasRenderer,
])

export { color, format, init } from 'echarts/core'
