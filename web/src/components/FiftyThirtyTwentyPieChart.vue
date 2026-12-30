<template>
  <div class="chart-container" :style="{ height }">
    <div ref="chart" v-chart-motion class="chart"></div>
    <div
      v-show="tooltip.show"
      class="ftt-tooltip"
      :style="{ left: tooltip.x + 'px', top: tooltip.y + 'px' }"
      v-html="tooltip.html"
    ></div>
  </div>
</template>

<script>
import * as echarts from "@/plugins/echarts";
import { shortMoney } from "@/composables/chartFormat";

export default {
  name: "FiftyThirtyTwentyPieChart",
  props: {
    data: {
      type: Object,
      required: true,
      // Expected format: { needs, wants, savings, income } (all Numbers).
      //
      // The inner pie always fills the full circle:
      //   - savings >= 0: Needs / Wants / Savings by true % of income.
      //   - savings  < 0: Needs at its true %, Wants fills the remainder,
      //     savings is omitted.
      // The outer ring draws a partial arc ONLY for a bucket whose true % of
      // income exceeds the room its inner slice was given. That arc starts at
      // the same angle as the inner slice and spans the bucket's true % of the
      // circle, so the overhang sits on top of the inner pie and visualizes the
      // overspend (e.g. wants 60% over an inner slice of 50%).
    },
    height: {
      type: String,
      default: "500px",
    },
  },
  data() {
    return {
      chart: null,
      resizeObserver: null,
      // Custom hover tooltip. The chart is hand-drawn with `graphic` sectors,
      // which ECharts' tooltip component does not cover, so we position a DOM
      // overlay ourselves from the sectors' mouse events.
      tooltip: { show: false, x: 0, y: 0, html: "" },
      colors: {
        Needs: "#4ECDC4",
        Wants: "#FFA07A",
        "Savings/Investments": "#52B788",
      },
    };
  },
  mounted() {
    this.initChart();
    window.addEventListener("resize", this.resizeChart);
    // The container often has zero/incorrect dimensions at mount time (card
    // animates in, data loads async). A ResizeObserver lets ECharts pick up the
    // real size as soon as the container settles, so the geometry — which is
    // computed from the chart's pixel size — is built against the true bounds
    // instead of a tiny initial box.
    if (typeof ResizeObserver !== "undefined") {
      this.resizeObserver = new ResizeObserver(() => {
        this.resizeChart();
      });
      this.resizeObserver.observe(this.$refs.chart);
    }
  },
  beforeUnmount() {
    window.removeEventListener("resize", this.resizeChart);
    if (this.resizeObserver) {
      this.resizeObserver.disconnect();
      this.resizeObserver = null;
    }
    if (this.chart) {
      this.chart.dispose();
    }
  },
  methods: {
    initChart() {
      this.chart = echarts.init(this.$refs.chart);
      this.updateChart();
    },
    resizeChart() {
      if (this.chart) {
        this.chart.resize();
        // Geometry is pixel-based off the chart size, so recompute on resize.
        this.updateChart();
      }
    },
    // Convert a clockwise-from-top angle (degrees) into the Canvas/zrender
    // angle (radians) used by the sector shape and for positioning points.
    // zrender draws on a y-down canvas where angle 0 is the +x axis and a
    // positive angle goes clockwise on screen, so 12 o'clock is -90deg.
    toRad(degFromTop) {
      return ((degFromTop - 90) * Math.PI) / 180;
    },
    updateChart() {
      if (!this.chart || !this.data) return;

      const needs = this.data.needs || 0;
      const wants = this.data.wants || 0;
      const savings = this.data.savings || 0;
      const income = this.data.income || 0;

      // Percentages as a share of income.
      const pctOf = (value) => (income > 0 ? (value / income) * 100 : 0);

      const width = this.chart.getWidth();
      const heightPx = this.chart.getHeight();
      // The full labels are often wider than their slices, so they go in a row
      // below the pie and the slices carry only their percentage.
      const legendHeight = 44;
      const pieHeight = heightPx - legendHeight;
      const cx = width / 2;
      const cy = pieHeight / 2;
      const maxR = Math.min(width, pieHeight) / 2;

      // Radii: a hole in the middle, the inner pie band, then the outer
      // over-extension band sitting on the rim. Leave a small fixed margin off
      // maxR so the over-extension ring (the outermost element) doesn't clip
      // against the box edge.
      const rEdge = maxR * 0.94;
      const rHole = rEdge * 0.18;
      const rInner = rEdge * 0.78; // outer edge of the inner pie
      const rOuter = rEdge; // outer edge of the over-extension ring

      // --- Build the inner pie slices (each sized as a % of the full circle).
      // pctShare = the bucket's share of the inner pie (sums to 100).
      const slices = [];
      if (savings >= 0) {
        // All three buckets, by true % of income (they sum to ~100%).
        slices.push({ name: "Needs", bucket: "needs", pctShare: pctOf(needs), value: needs });
        slices.push({ name: "Wants", bucket: "wants", pctShare: pctOf(wants), value: wants });
        slices.push({
          name: "Savings/Investments",
          bucket: "savings",
          pctShare: pctOf(savings),
          value: savings,
        });
      } else {
        // Overspending: Needs at its true %, Wants fills the remainder.
        const needsShare = Math.min(100, Math.max(0, pctOf(needs)));
        slices.push({ name: "Needs", bucket: "needs", pctShare: needsShare, value: needs });
        slices.push({
          name: "Wants",
          bucket: "wants",
          pctShare: 100 - needsShare,
          value: wants,
        });
      }

      // Space the labels below the pie by their own widths: equal columns are
      // too narrow for "Savings/Investments" on a small phone.
      const legendItems = slices.map((slice) => {
        const value = `${shortMoney(slice.value)} (${pctOf(slice.value).toFixed(1)}%)`;
        const textWidth = Math.max(
          echarts.format.getTextRect(slice.name, "bold 11px sans-serif").width,
          echarts.format.getTextRect(value, "12px sans-serif").width,
        );
        return { value, textWidth };
      });
      const legendWidth = legendItems.reduce((sum, item) => sum + item.textWidth, 0);
      const legendGap = Math.max(4, Math.min(40, (width - legendWidth) / slices.length));
      let legendX = (width - legendWidth - legendGap * (slices.length - 1)) / 2;

      // Walk the slices clockwise from the top, recording each slice's start
      // angle so the outer ring can begin at the same place.
      let angleCursor = 0; // degrees clockwise from top
      const graphics = [];

      for (const [index, slice] of slices.entries()) {
        const sweep = (slice.pctShare / 100) * 360;
        const startDeg = angleCursor;
        const endDeg = angleCursor + sweep;
        const color = this.colors[slice.name];

        // The bucket's TRUE % of income (used by the over-extension arc and the
        // hover tooltip). Built once and shared by every element of this slice.
        const truePct = pctOf(slice.value);
        const tooltipHtml = this.sliceTooltipHtml(slice.name, slice.value, truePct, color, slice.bucket);
        const hoverHandlers = {
          onmouseover: (e) => this.showTooltip(tooltipHtml, e),
          onmousemove: (e) => this.showTooltip(tooltipHtml, e),
          onmouseout: () => this.hideTooltip(),
        };

        // Inner pie sector.
        graphics.push({
          type: "sector",
          shape: {
            cx,
            cy,
            r0: rHole,
            r: rInner,
            // Sweep clockwise from startDeg to endDeg (both clockwise-from-top).
            startAngle: this.toRad(startDeg),
            endAngle: this.toRad(endDeg),
            clockwise: true,
          },
          style: {
            fill: color,
            stroke: "#1e1e1e",
            lineWidth: 2,
          },
          silent: false,
          z: 1,
          ...hoverHandlers,
        });

        // Outer over-extension arc: only when the bucket's TRUE % of income
        // exceeds the room its inner slice received.
        if (truePct > slice.pctShare + 0.001) {
          const trueSweep = (truePct / 100) * 360;
          graphics.push({
            type: "sector",
            shape: {
              cx,
              cy,
              r0: rInner,
              r: rOuter,
              startAngle: this.toRad(startDeg),
              endAngle: this.toRad(startDeg + trueSweep),
              clockwise: true,
            },
            style: {
              // Semi-transparent so the overhang reads as sitting on top.
              fill: color,
              opacity: 0.85,
              stroke: "#1e1e1e",
              lineWidth: 1,
            },
            z: 2,
            ...hoverHandlers,
          });
        }

        const legendItem = legendItems[index];
        graphics.push({
          type: "text",
          x: legendX + legendItem.textWidth / 2,
          y: heightPx - legendHeight / 2,
          style: {
            text: `{name|${slice.name}}\n{value|${legendItem.value}}`,
            align: "center",
            verticalAlign: "middle",
            rich: {
              name: { fill: color, fontSize: 11, fontWeight: "bold", lineHeight: 16, align: "center" },
              value: { fill: "#FFFFFF", fontSize: 12, lineHeight: 16, align: "center" },
            },
          },
          z: 3,
        });
        legendX += legendItem.textWidth + legendGap;

        // Percentage at the slice mid-angle, inside the inner pie. Skip slices
        // too thin to hold it; the row below still lists them.
        if (sweep >= 24) {
          const midDeg = startDeg + sweep / 2;
          const midRad = this.toRad(midDeg);
          const labelR = rInner * 0.72;
          // Same y-down convention as the sector angles (see toRad).
          const lx = cx + Math.cos(midRad) * labelR;
          const ly = cy + Math.sin(midRad) * labelR;
          graphics.push({
            type: "text",
            x: lx,
            y: ly,
            style: {
              text: `${truePct.toFixed(1)}%`,
              textAlign: "center",
              textVerticalAlign: "middle",
              fill: "#FFFFFF",
              fontSize: 12,
              fontWeight: "bold",
              lineHeight: 16,
            },
            z: 3,
          });
        }

        angleCursor = endDeg;
      }

      // setOption(replaceMerge) to fully replace graphics each render.
      this.chart.setOption(
        {
          graphic: { elements: graphics },
        },
        { replaceMerge: ["graphic"] },
      );
    },

    // Categories are stored lowercase; display them the way the rest of the
    // app does (SpendingInfoView, Reports, CatTransactions all title-case).
    toProperCase(str) {
      return String(str ?? "")
        .split(" ")
        .map((word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase())
        .join(" ");
    },

    fmtDollars(value) {
      return (value || 0).toLocaleString(undefined, {
        minimumFractionDigits: 0,
        maximumFractionDigits: 0,
      });
    },

    sliceTooltipHtml(name, value, truePct, color, bucket) {
      const header =
        `<span class="ftt-dot" style="background:${color}"></span>` +
        `<strong>${name}</strong><br>$${this.fmtDollars(value)} (${truePct.toFixed(1)}%)`;

      // Per-category breakdown for this bucket (from the backend). Sorted desc
      // already; skip zero/negative entries so the list stays meaningful.
      const items = ((this.data.breakdown || {})[bucket] || []).filter(
        (it) => Number(it.amount) !== 0,
      );
      if (!items.length) return header;

      const rows = items
        .map(
          (it) =>
            `<div class="ftt-row"><span>${this.toProperCase(it.name)}</span>` +
            `<span>$${this.fmtDollars(it.amount)}</span></div>`,
        )
        .join("");
      return `${header}<div class="ftt-breakdown">${rows}</div>`;
    },

    showTooltip(html, event) {
      // Position relative to the chart container. zrender events expose offsetX/
      // offsetY (relative to the canvas, which fills the container).
      const offsetX = event.offsetX != null ? event.offsetX : 0;
      const offsetY = event.offsetY != null ? event.offsetY : 0;
      this.tooltip = { show: true, html, x: offsetX + 14, y: offsetY + 14 };
    },

    hideTooltip() {
      this.tooltip.show = false;
    },
  },
  watch: {
    data: {
      handler() {
        this.updateChart();
      },
      deep: true,
    },
  },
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

.ftt-tooltip {
  position: absolute;
  pointer-events: none;
  z-index: 10;
  background: rgba(30, 30, 30, 0.95);
  color: #fff;
  padding: 6px 10px;
  border-radius: 4px;
  font-size: 12px;
  line-height: 1.4;
  white-space: nowrap;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.4);
}

.ftt-tooltip :deep(.ftt-dot),
.ftt-dot {
  display: inline-block;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  margin-right: 6px;
  vertical-align: baseline;
}

.ftt-tooltip :deep(.ftt-breakdown) {
  margin-top: 6px;
  padding-top: 6px;
  border-top: 1px solid rgba(255, 255, 255, 0.2);
}

.ftt-tooltip :deep(.ftt-row) {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  font-size: 11px;
  line-height: 1.5;
  color: rgba(255, 255, 255, 0.85);
}
</style>
