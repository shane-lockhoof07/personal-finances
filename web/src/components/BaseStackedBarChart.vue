<!-- BaseStackedBarChart.vue -->
<template>
    <div :style="{ height: height }" class="chart-container">
      <v-chart
        v-chart-motion
        ref="chart"
        :key="chartKey"
        class="chart"
        :option="chartOption"
        autoresize
        @click="handleChartClick"
      />
    </div>
  </template>
  
  <script>
  // Import ECharts and Vue ECharts
  import * as echarts from 'echarts'
  import VChart from 'vue-echarts'
  import { useBreakpoints } from '@/composables/useBreakpoints'
  import { compactMoney, responsiveLegend } from '@/composables/chartFormat'

  export default {
    name: 'StackedBarChartComponent',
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
        default: () => []
      },
      categoryField: {
        type: String,
        required: true
      },
      stackedFields: {
        type: Array,
        default: () => ['spending', 'investments', 'rent']
      },
      stackedNames: {
        type: Array,
        default: () => ['Spending', 'Investments', 'Rent']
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
      stackedColors: {
        type: Array,
        default: () => ['#ff7675', '#74b9ff', '#55efc4'] // Red, Blue, Green
      },
      legendTextColor: {
        type: String,
        default: '#FFFFFF'
      },
      // When set, each data item may carry an array under this key holding
      // per-sub-item amounts, which the tooltip nests beneath its stack field.
      // Off by default so other charts keep the plain tooltip.
      breakdownField: {
        type: String,
        default: ''
      }
    },
    data() {
      return {
        chartKey: 0 // Used to force re-render when data changes
      }
    },
    computed: {
      chartOption() {
        // Ensure data is an array
        const safeData = Array.isArray(this.data) ? this.data : [];
        
        // Extract categories from data
        const categories = safeData.map(item => 
          item && typeof item === 'object' ? (item[this.categoryField] || '') : ''
        );
        
        // Create series for stacked items (spending, investments, rent)
        const stackedSeries = this.stackedFields.map((field, index) => {
          return {
            name: this.stackedNames[index] || field,
            type: 'bar',
            stack: 'total',
            emphasis: {
              focus: 'series'
            },
            data: safeData.map(item => 
              item && typeof item === 'object' ? (item[field] || 0) : 0
            ),
            itemStyle: {
              color: this.stackedColors[index] || undefined
            }
          }
        });
        
        // Combine stacked and income series
        const series = [...stackedSeries];
        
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

              const category = params[0].name;
              const stackedItems = params.filter(param =>
                this.stackedFields.includes(param.seriesName.toLowerCase()) ||
                this.stackedNames.includes(param.seriesName)
              );

              const total = stackedItems.reduce(
                (sum, param) => sum + (param.value || 0), 0
              );

              // Header first: the month, then the bolded stack total, so the
              // headline number is readable before the per-field detail.
              let result = `${category}<br/>`;
              if (stackedItems.length > 0) {
                result += `<strong>Total: ${this.formatCurrency(total)}</strong><br/>`;
              }

              const item = this.breakdownField
                ? (Array.isArray(this.data) ? this.data[params[0].dataIndex] : null)
                : null;
              const breakdown = item && Array.isArray(item[this.breakdownField])
                ? item[this.breakdownField]
                : null;

              stackedItems.forEach(param => {
                result += `${param.seriesName}: ${this.formatCurrency(param.value)}<br/>`;
                if (!breakdown) return;

                // Match the sub-rows back to this stack field by its data key,
                // skipping zero balances so an account only appears under the
                // field it actually contributes to.
                const fieldIndex = this.stackedNames.indexOf(param.seriesName);
                const field = fieldIndex >= 0
                  ? this.stackedFields[fieldIndex]
                  : param.seriesName.toLowerCase();

                breakdown.forEach(sub => {
                  const value = Number(sub[field]) || 0;
                  if (value === 0) return;
                  const label = sub.name ?? sub.account ?? '';
                  result +=
                    `<span style="padding-left:12px;opacity:0.85">` +
                    `${label}: ${this.formatCurrency(value)}</span><br/>`;
                });
              });

              return result;
            }
          },
          legend: responsiveLegend(this.isMobile, {
            data: [...this.stackedNames],
            textStyle: {
              color: this.legendTextColor,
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
          xAxis: {
            type: 'category',
            data: categories,
            axisLabel: {
              interval: 0,
              rotate: (this.isMobile || categories.length > 10) ? 45 : 0,
              fontSize: this.isMobile ? 10 : 12
            }
          },
          yAxis: {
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
        handler(newData) {
          // Add validation
          if (!Array.isArray(newData)) {
            console.warn('StackedBarChart: data prop is not an array', newData);
          }
          this.chartKey += 1; // Force re-render when data changes
        },
        deep: true
      }
    },
    methods: {
      handleChartClick(params) {
        if (params.componentType === 'series') {
          // Get the clicked bar data
          const dataIndex = params.dataIndex;
          const seriesName = params.seriesName;
          const value = params.value;
          const category = params.name;
          
          // Get full data item if valid index
          const item = Array.isArray(this.data) && dataIndex >= 0 && dataIndex < this.data.length 
            ? this.data[dataIndex] 
            : {};
          
          // Emit event with click data
          this.$emit('bar-click', {
            category,
            value,
            seriesName,
            dataIndex,
            fullData: item
          });
        }
      },
      
      formatCurrency(value) {
        return new Intl.NumberFormat('en-US', {
          style: 'currency',
          currency: 'USD',
          minimumFractionDigits: 0,
          maximumFractionDigits: 0
        }).format(value || 0);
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