<template>
    <div class="chart-container" :style="{ height }">
      <div ref="chart" v-chart-motion class="chart"></div>
    </div>
  </template>
  
  <script>
  import * as echarts from '@/plugins/echarts';
  import { responsiveLegend } from '@/composables/chartFormat';
  
  export default {
    name: 'BaseLineChart',
    props: {
      data: {
        type: Array,
        required: true
      },
      xField: {
        type: String,
        required: true
      },
      series: {
        type: Array,
        required: true
      },
      colors: {
        type: Array,
        default: () => ['#74b9ff', '#55efc4', '#ff7675', '#a29bfe', '#fab1a0', '#81ecec', '#ffeaa7', '#dfe6e9']
      },
      height: {
        type: String,
        default: '400px'
      },
      title: {
        type: String,
        default: ''
      },
      xAxisName: {
        type: String,
        default: ''
      },
      yAxisName: {
        type: String,
        default: ''
      },
      formatYAxis: {
        type: Function,
        default: value => value
      },
      // The tooltip's values; the axis's format when not given.
      formatTooltip: {
        type: Function,
        default: null
      }
    },
    data() {
      return {
        chart: null,
        narrow: false
      };
    },
    mounted() {
      this.initChart();
      // Follow the container, not the window: it also changes size when the
      // nav drawer opens or closes, which fires no window resize.
      this.resizeObserver = new ResizeObserver(() => this.resizeChart());
      this.resizeObserver.observe(this.$refs.chart);
    },
    beforeUnmount() {
      if (this.resizeObserver) this.resizeObserver.disconnect();
      if (this.chart) {
        this.chart.dispose();
      }
    },
    methods: {
      initChart() {
        this.chart = echarts.init(this.$refs.chart);
        this.narrow = this.isNarrow();
        this.updateChart();
      },
      // A phone-width chart: a smaller title, no point markers, and a legend
      // on one scrolling row with room kept for it below the year labels.
      isNarrow() {
        return this.$refs.chart.clientWidth < 560;
      },
      resizeChart() {
        if (!this.chart) return;
        this.chart.resize();
        const narrow = this.isNarrow();
        if (narrow !== this.narrow) {
          this.narrow = narrow;
          this.updateChart();
        }
      },
      updateChart() {
        if (!this.chart) return;
  
        const xAxisData = this.data.map(item => item[this.xField]);
        
        const seriesData = this.series.map((serie, index) => {
          return {
            name: serie.name,
            type: 'line',
            data: this.data.map(item => item[serie.field]),
            smooth: true,
            showSymbol: !this.narrow,
            lineStyle: {
              width: this.narrow ? 2 : 3
            },
            emphasis: {
              focus: 'series',
              lineStyle: {
                width: 5
              }
            },
            itemStyle: {
              color: this.colors[index % this.colors.length]
            }
          };
        });
  
        const option = {
          title: {
            text: this.title,
            left: 'center',
            textStyle: {
              color: '#FFFFFF',
              fontSize: this.narrow ? 13 : 18,
              width: this.$refs.chart.clientWidth - 16,
              overflow: 'truncate'
            }
          },
          tooltip: {
            trigger: 'axis',
            formatter: (params) => {
              let tooltip = `<div style="font-weight: bold; margin-bottom: 5px;">Year: ${params[0].name}</div>`;
              
              // Sort params by value to keep consistent order
              params.sort((a, b) => b.value - a.value);
              
              params.forEach(param => {
                // Make the hovered series bold
                const isBold = param.seriesIndex === params[0].seriesIndex;
                const style = isBold ? 'font-weight: bold;' : '';
                
                // Color marker
                const colorSpan = `<span style="display:inline-block;margin-right:5px;border-radius:50%;width:10px;height:10px;background-color:${param.color};"></span>`;
                
                tooltip += `<div style="${style}padding: 3px 0">${colorSpan}${param.seriesName}: ${(this.formatTooltip || this.formatYAxis)(param.value)}</div>`;
              });
              
              return tooltip;
            },
            backgroundColor: 'rgba(50,50,50,0.9)',
            borderColor: '#333',
            textStyle: {
              color: '#fff'
            }
          },
          legend: responsiveLegend(this.narrow, {
            data: this.series.map(serie => serie.name),
            bottom: 0,
            textStyle: {
              color: '#FFFFFF'
            }
          }),
          // Fixed room for the title above and the legend below (a share of
          // the height left the legend on top of the year labels on a phone,
          // where it also wraps to two rows).
          grid: {
            left: this.narrow ? 4 : 16,
            right: this.narrow ? 12 : 24,
            bottom: this.narrow ? 36 : 64,
            top: this.narrow ? 36 : 48,
            containLabel: true
          },
          xAxis: {
            type: 'category',
            boundaryGap: true,
            data: xAxisData,
            name: '',
            nameLocation: 'middle',
            nameGap: 30,
            nameTextStyle: {
              color: '#FFFFFF'
            },
            axisLabel: {
              color: '#FFFFFF'
            },
            axisLine: {
              lineStyle: {
                color: '#FFFFFF'
              }
            }
          },
          yAxis: {
            type: 'value',
            name: '',
            nameLocation: 'middle',
            nameGap: 50,
            nameTextStyle: {
              color: '#FFFFFF'
            },
            axisLabel: {
              formatter: this.formatYAxis,
              color: '#FFFFFF',
              fontSize: this.narrow ? 10 : 12
            },
            axisLine: {
              lineStyle: {
                color: '#FFFFFF'
              }
            }
          },
          series: seriesData
        };
  
        this.chart.setOption(option);
      }
    },
    watch: {
      data: {
        handler() {
          this.updateChart();
        },
        deep: true
      },
      series: {
        handler() {
          this.updateChart();
        },
        deep: true
      }
    }
  };
  </script>
  
  <style scoped>
  .chart-container {
    width: 100%;
    position: relative;
  }
  
  .chart {
    width: 100%;
    height: 100%;
  }
  </style>