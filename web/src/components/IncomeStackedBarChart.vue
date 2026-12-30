<!-- StackedBarChart.vue -->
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
  import '@/plugins/echarts'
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
        validator: (value) => Array.isArray(value)
      },
      categoryField: {
        type: String,
        required: true
      },
      stackedFields: {
        type: Array,
        default: () => ['spending', 'investments', 'rent']
      },
      incomeFields: {
        type: Array,
        default: () => ['disposableIncome', 'extraIncome']
      },
      stackedNames: {
        type: Array,
        default: () => ['Spending', 'Investments', 'Rent']
      },
      incomeNames: {
        type: Array,
        default: () => ['Disposable Income', 'Extra Income']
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
      incomeColors: {
        type: Array,
        default: () => ['#a29bfe', '#FFD700']
      },
      legendTextColor: {
        type: String,
        default: '#FFFFFF'
      },
      incomeCutoff: {
        type: Number,
        default: 5000
      }
    },
    data() {
      return {
        chartKey: 0 // Used to force re-render when data changes
      }
    },
    computed: {
      chartOption() {
        const categories = this.data.map(item => item[this.categoryField]);
        
        // Create series for stacked items (spending, investments, rent)
        const stackedSeries = this.stackedFields.map((field, index) => {
          return {
            name: this.stackedNames[index] || field,
            type: 'bar',
            stack: 'expenses',
            emphasis: {
              focus: 'series'
            },
            data: this.data.map(item => item[field] || 0),
            itemStyle: {
              color: this.stackedColors[index] || undefined
            }
          }
        });
        
        // Create a separate series for income
        const incomeSeries = this.incomeFields.map((field, index) => {
          return {
            name: this.incomeNames[index] || field,
            type: 'bar',
            stack: 'income',
            emphasis: {
              focus: 'series'
            },
            data: this.data.map(item => item[field] || 0),
            itemStyle: {
              color: this.incomeColors[index] || undefined
            }
          }
        });
        
        // Combine stacked and income series
        const series = [...stackedSeries, ...incomeSeries];
        
        return {
          tooltip: {
            trigger: 'axis',
            axisPointer: {
              type: 'shadow'
            },
            formatter: (params) => {
              if (params.length === 0) return '';
              
              const category = params[0].name;
              let result = `${category}<br/>`;
              
              // Process stacked items first
              let totalExpenses = 0;
              const stackedItems = params.filter(param => 
                this.stackedFields.includes(param.seriesName.toLowerCase()) || 
                this.stackedNames.includes(param.seriesName)
              );
              
              stackedItems.forEach(param => {
                // Format as currency
                const formattedValue = this.formatCurrency(param.value);
                result += `${param.seriesName}: ${formattedValue}<br/>`;
                totalExpenses += param.value || 0;
              });
              
              // Add total expenses
              if (stackedItems.length > 0) {
                result += `<strong>Total Expenses: ${this.formatCurrency(totalExpenses)}</strong><br/>`;
              }

              let totalIncome = 0;
              const stackedIncome = params.filter(param => 
                this.incomeFields.includes(param.seriesName.toLowerCase()) || 
                this.incomeNames.includes(param.seriesName)
              );
              
              stackedIncome.forEach(param => {
                // Format as currency
                const formattedValue = this.formatCurrency(param.value);
                result += `${param.seriesName}: ${formattedValue}<br/>`;
                totalIncome += param.value || 0;
              });
              
              // Add total expenses
              if (stackedIncome.length > 0) {
                result += `<strong>Total Income: ${this.formatCurrency(totalIncome)}</strong><br/>`;
              }
              
              // Add savings (income - expenses)
              if (totalIncome) {
                let disposableIncome = 0
                const cutoff = this.incomeCutoff
                if (totalIncome <= cutoff) {
                    disposableIncome = totalIncome
                } else {
                    disposableIncome = ((totalIncome - cutoff) * 0.48) + cutoff
                }
                const savings = (disposableIncome || 0) - totalExpenses;
                result += `<strong>Savings: ${this.formatCurrency(savings)}</strong>`;
              }
              
              return result;
            }
          },
          legend: responsiveLegend(this.isMobile, {
            data: [...this.stackedNames, ...this.incomeNames],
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
            // Room for the legend: six entries take two rows on a narrow
            // desktop window.
            bottom: this.isMobile ? 32 : 56,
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
        handler() {
          this.chartKey += 1 // Force re-render when data changes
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
          
          // Get full data item 
          const item = this.data[dataIndex];
          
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