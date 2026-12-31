<template>
  <div class="chart-container" :style="{ height }">
    <div ref="chart" v-chart-motion class="chart"></div>
  </div>
</template>

<script>
import * as echarts from '@/plugins/echarts';
import { shortMoney } from '@/composables/chartFormat';

// The card surface and the text inks of the dark theme.
const SURFACE = '#212121';
const TEXT = '#EFEFEF';
const MUTED = '#9C9C9C';

// Color by role: income is neutral, money kept is aqua/blue, money spent is
// orange (everyday) / yellow (fixed) / magenta (wants).
const NODE_COLORS = {
  'Income': '#8A8A8A',
  'Investments & Savings': '#00A888',
  'Savings': '#00A888',
  'Investments': '#338CED',
  'Spending': '#E76624',
  'Discretionary': '#E76624',
  'Essential': '#E76624',
  'Non-Essential': '#E24D8B',
  'Non-Discretionary': '#D28E05',
  'Rent': '#D28E05'
};
const FALLBACK_COLOR = '#9887EF';
const FLOW_OPACITY = 0.35;
const nodeColor = (name) => NODE_COLORS[name] || FALLBACK_COLOR;

// Top-to-bottom order: money kept above money spent. Rent comes before the
// day-to-day spending, which keeps the small flows below the big ones.
const ORDER = [
  'Income',
  'Investments & Savings', 'Spending',
  'Savings', 'Investments',
  'Non-Discretionary', 'Rent',
  'Discretionary', 'Essential', 'Non-Essential'
];
const rank = (name) => {
  const i = ORDER.indexOf(name);
  return i === -1 ? ORDER.length : i;
};

// A node with one flow in and the same amount out ("Non-Discretionary" ->
// "Rent") only adds a step: link straight through to the named end.
function collapsePassThroughs(nodes, links) {
  let ls = links.map(l => ({ ...l }));
  for (const node of nodes) {
    const ins = ls.filter(l => l.target === node.name);
    const outs = ls.filter(l => l.source === node.name);
    if (ins.length === 1 && outs.length === 1 && Number(ins[0].value) === Number(outs[0].value)) {
      ls = ls.filter(l => l !== ins[0] && l !== outs[0]);
      ls.push({ source: ins[0].source, target: outs[0].target, value: outs[0].value });
    }
  }
  const used = new Set(ls.flatMap(l => [l.source, l.target]));
  return { nodes: nodes.filter(n => used.has(n.name)), links: ls };
}

// ECharts' own layout picks each column's top-to-bottom order, and with this
// data it crosses flows. Here the order is fixed instead:
// 1. Each node gets a column: its distance from income, end nodes all last.
// 2. A flow that skips columns goes through a hidden "relay" node in each
//    column it skips, so every column holds the whole amount and lines up.
// 3. Each column is sorted by where its flows come from, then by ORDER,
//    which leaves no two flows crossing.
// The result is drawn with layoutIterations 0, which keeps this order.
const RELAY = '​'; // a relay is named after where it leads, plus this mark
function arrangeColumns(nodes, links) {
  const names = nodes.map(n => n.name);
  const outs = new Map(names.map(n => [n, links.filter(l => l.source === n)]));
  const ins = new Map(names.map(n => [n, links.filter(l => l.target === n)]));

  const column = new Map();
  const place = (name) => {
    if (column.has(name)) return column.get(name);
    column.set(name, 0); // guards against a loop in the data
    const c = Math.max(0, ...ins.get(name).map(l => place(l.source) + 1));
    column.set(name, c);
    return c;
  };
  names.forEach(place);
  const last = Math.max(0, ...column.values());
  names.forEach(n => { if (outs.get(n).length === 0) column.set(n, last); });

  // Relays: the final node a flow leads to decides its sort key.
  const sortName = new Map(names.map(n => [n, n]));
  const relayOf = new Map(); // relay name -> the flow it carries
  const laid = [];
  for (const l of links) {
    let from = l.source;
    for (let c = column.get(l.source) + 1; c < column.get(l.target); c++) {
      let relay = `${l.target}${RELAY.repeat(c)}`;
      while (relayOf.has(relay) || column.has(relay)) relay += RELAY;
      relayOf.set(relay, l);
      column.set(relay, c);
      sortName.set(relay, l.target);
      laid.push({ source: from, target: relay, value: l.value });
      from = relay;
    }
    laid.push({ source: from, target: l.target, value: l.value });
  }

  const order = [];
  const position = new Map();
  for (let c = 0; c <= last; c++) {
    const here = [...column.keys()].filter(n => column.get(n) === c);
    const fromIndex = (n) => {
      const src = laid.filter(l => l.target === n).map(l => position.get(l.source) ?? 0);
      return src.length ? Math.min(...src) : 0;
    };
    here.sort((a, b) => fromIndex(a) - fromIndex(b) || rank(sortName.get(a)) - rank(sortName.get(b)));
    here.forEach((n, i) => { position.set(n, i); order.push(n); });
  }
  return { order, links: laid, relayOf, sortName };
}

export default {
  name: 'SankeyChart',
  props: {
    sankeyData: {
      type: Object,
      required: true,
      // Expected format: { nodes: [{name: 'Income'}, ...], links: [{source: 'Income', target: 'Spending', value: 1000}, ...] }
    },
    height: {
      type: String,
      default: '1400px'
    },
    title: {
      type: String,
      default: 'Cash Flow'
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
    // A phone-width chart keeps room on the right for the last column's labels.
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
      if (!this.chart || !this.sankeyData || !this.sankeyData.nodes || !this.sankeyData.links) return;

      const narrow = this.narrow;
      const { nodes: rawNodes, links } = collapsePassThroughs(this.sankeyData.nodes, this.sankeyData.links);

      // Everything is shown as a share of income: the flows out of the nodes
      // that nothing flows into.
      const targets = new Set(links.map(l => l.target));
      const income = links
        .filter(l => !targets.has(l.source))
        .reduce((sum, l) => sum + (Number(l.value) || 0), 0);
      const share = (value) => (income > 0 ? `${Math.round((value / income) * 100)}%` : '');
      const money = (value) => `$${Math.round(value).toLocaleString()}`;

      // Fix the top-to-bottom order of every column (see arrangeColumns).
      const { order, links: laid, relayOf, sortName } = arrangeColumns(rawNodes, links);
      const ribbon = (name, alpha) => echarts.color.modifyAlpha(nodeColor(name), alpha);
      const nodes = order.map((name) => {
        if (!relayOf.has(name)) {
          return { name, itemStyle: { color: nodeColor(name) } };
        }
        // A relay is drawn as more of the flow passing through it.
        const leadsTo = sortName.get(name);
        return {
          name,
          itemStyle: { color: ribbon(leadsTo, FLOW_OPACITY), borderRadius: 0 },
          label: { show: false },
          tooltip: { show: false }
        };
      });
      // Tooltips name the real ends of a flow, not the relays on its way.
      const realSource = (name) => (relayOf.has(name) ? relayOf.get(name).source : name);
      const realTarget = (name) => (relayOf.has(name) ? relayOf.get(name).target : name);

      // Labels sit over the flows: a ring in the card's color keeps them readable.
      const ring = { textBorderColor: SURFACE, textBorderWidth: 3 };

      const option = {
        title: {
          text: this.title,
          left: 'center',
          top: 8,
          textStyle: {
            color: TEXT,
            fontSize: narrow ? 16 : 18,
            fontWeight: 'bold'
          }
        },
        tooltip: {
          trigger: 'item',
          triggerOn: 'mousemove',
          confine: true,
          formatter: (params) => {
            const pct = share(params.value);
            const tail = pct ? ` <span style="color:${MUTED}">· ${pct} of income</span>` : '';
            if (params.dataType === 'edge') {
              return `${realSource(params.data.source)} → ${realTarget(params.data.target)}<br/><b>${money(params.value)}</b>${tail}`;
            }
            return `${params.name}<br/><b>${money(params.value)}</b>${tail}`;
          },
          backgroundColor: 'rgba(40,40,40,0.95)',
          borderColor: '#444',
          textStyle: { color: TEXT }
        },
        series: [
          {
            type: 'sankey',
            data: nodes,
            // A flow takes the color of where the money ends up.
            links: laid.map(l => ({ ...l, lineStyle: { color: nodeColor(sortName.get(l.target)) } })),
            // Hovering anything fades all but its whole path, relays included.
            // The path keeps its own opacity, so a relay never shows as a band.
            emphasis: {
              focus: 'trajectory'
            },
            lineStyle: {
              curveness: 0.5,
              opacity: FLOW_OPACITY
            },
            label: {
              position: 'right',
              distance: 6,
              ...ring,
              formatter: (params) => {
                const pct = share(params.value);
                const tail = narrow || !pct ? '' : `  {pct|${pct}}`;
                return `{name|${params.name}}\n{value|${shortMoney(params.value)}}${tail}`;
              },
              rich: {
                name: { color: MUTED, fontSize: narrow ? 10 : 12, lineHeight: narrow ? 14 : 16, ...ring },
                value: { color: TEXT, fontSize: narrow ? 12 : 14, fontWeight: 'bold', lineHeight: narrow ? 16 : 18, ...ring },
                pct: { color: MUTED, fontSize: narrow ? 10 : 12, fontWeight: 'normal', ...ring }
              }
            },
            itemStyle: {
              borderWidth: 0,
              borderRadius: 2
            },
            labelLayout: { moveOverlap: 'shiftY' },
            layoutIterations: 0,
            nodeGap: narrow ? 22 : 26,
            nodeWidth: narrow ? 10 : 14,
            left: narrow ? 4 : 16,
            // The last column's labels sit to the right of its nodes:
            // "Non-Essential" and "$4,481  50%" need this much whatever the width.
            right: narrow ? 84 : 120,
            top: narrow ? 44 : 56,
            bottom: narrow ? 28 : 16,
            nodeAlign: 'justify',
            orient: 'horizontal',
            draggable: false
          }
        ]
      };

      this.chart.setOption(option, true);
    },
    // Method to export chart as image (for email use)
    exportAsImage(type = 'png') {
      if (!this.chart) return null;
      return this.chart.getDataURL({
        type: type,
        pixelRatio: 2,
        backgroundColor: SURFACE
      });
    }
  },
  watch: {
    sankeyData: {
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
