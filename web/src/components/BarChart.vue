<!-- BarChart.vue -->
<template>
    <div :style="{ height: height }" class="chart-container">
      <v-chart
        v-chart-motion
        ref="chart"
        :key="chartKey"
        class="chart"
        :option="chartOption"
        autoresize
        @click="onChartClick"
      />
    </div>
  </template>
  
  <script>
  // Import ECharts and Vue ECharts
  import * as echarts from 'echarts'
  import VChart from 'vue-echarts'
  import { useBreakpoints } from '@/composables/useBreakpoints'
  import { compactMoney, responsiveLegend } from '@/composables/chartFormat'
  import { createTapGate, tapHint } from '@/composables/tapToOpen'

  export default {
    name: 'BarChartComponent',
    components: {
      VChart
    },
    setup() {
      const { isMobile } = useBreakpoints();
      return { isMobile };
    },
    props: {
      data: {
        type: Array,
        required: true,
        validator: (value) => Array.isArray(value)
      },
      categoryField: {
        type: String,
        required: true
      },
      valueFields: {
        type: Array,
        required: true,
        validator: (value) => Array.isArray(value)
      },
      seriesNames: {
        type: Array,
        default: () => []
      },
      title: {
        type: String,
        default: ''
      },
      subtitle: {
        type: String,
        default: ''
      },
      height: {
        type: String,
        default: '400px'
      },
      horizontal: {
        type: Boolean,
        default: false
      },
      colors: {
        type: Array,
        default: () => []
      },
      legendTextColor: {
        type: String,
        default: '#FFFFFF'
      },
      clickable: {
        type: Boolean,
        default: false
      }
    },
    data() {
      return {
        chartKey: 0, // Used to force re-render when data changes
        tapGate: createTapGate()
      }
    },
    methods: {
      onChartClick(params) {
        if (!this.clickable || params.componentType !== 'series') return
        if (!this.tapGate(params.dataIndex)) return
        const row = this.data[params.dataIndex]
        this.$emit('bar-click', {
          category: row[this.categoryField],
          spending: row[this.valueFields[0]],
          budget: row[this.valueFields[1]]
        })
      }
    },
    computed: {
      chartOption() {
        const categories = this.data.map(item => item[this.categoryField]);
        
        // Create the bar series - one for each value field
        const series = this.valueFields.map((field, index) => {
          return {
            name: this.seriesNames[index] || field,
            type: 'bar',
            barGap: '30%', // Gap between bars in the same category
            data: this.data.map(item => item[field]),
            itemStyle: this.colors[index] ? { color: this.colors[index] } : undefined,
            emphasis: this.clickable ? {
              focus: 'series'
            } : undefined
          }
        });
        
        const clickable = this.clickable

        return {
          tooltip: {
            trigger: 'axis',
            axisPointer: {
              type: 'shadow'
            },
            textStyle: {
              fontSize: this.isMobile ? 12 : 14
            },
            formatter: (params) => {
              if (params.length === 0) return '';

              let result = `${params[0].name}<br/>`;
              params.forEach(param => {
                // Format as currency with $ sign and no decimal places
                const formattedValue = new Intl.NumberFormat('en-US', {
                  style: 'currency',
                  currency: 'USD',
                  minimumFractionDigits: 0,
                  maximumFractionDigits: 0
                }).format(param.value);

                result += `${param.seriesName}: ${formattedValue}<br/>`;
              });
              return result + (clickable ? tapHint() : '');
            }
          },
          legend: responsiveLegend(this.isMobile, {
            data: this.valueFields.map((field, index) => this.seriesNames[index] || field),
            textStyle: {
              color: this.legendTextColor || '#333333',
              fontSize: this.isMobile ? 11 : 12
            },
            itemWidth: this.isMobile ? 20 : 25,
            itemHeight: this.isMobile ? 12 : 14
          }),
          grid: {
            left: this.isMobile ? 4 : 16,
            right: this.isMobile ? 8 : 24,
            bottom: this.isMobile ? 32 : 40, // room for the legend
            top: this.isMobile ? 12 : 16,
            containLabel: true
          },
          [this.horizontal ? 'yAxis' : 'xAxis']: {
            type: 'category',
            data: categories,
            axisLabel: {
              interval: 0,
              rotate: this.horizontal ? 0 : (this.isMobile || categories.length > 10) ? 45 : 0,
              fontSize: this.isMobile ? 10 : 12
            }
          },
          [this.horizontal ? 'xAxis' : 'yAxis']: {
            type: 'value',
            axisLabel: {
              formatter: compactMoney,
              fontSize: this.isMobile ? 10 : 12
            }
          },
          series
        }
      }
    },
    watch: {
      data: {
        handler() {
          this.chartKey += 1 // Force re-render when data changes
        },
        deep: true
      }
    }
  }
  </script>
  
  <style scoped>
  .chart-container {
    width: 100%;
    min-height: 300px;
  }
  
  .chart {
    height: 100%;
    width: 100%;
  }
  </style>