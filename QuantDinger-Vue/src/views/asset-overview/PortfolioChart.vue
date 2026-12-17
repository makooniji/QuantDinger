<template>
  <div ref="plot" class="asset-plot" role="img" :aria-label="label"></div>
</template>
<script>
import { init, use } from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

use([LineChart, GridComponent, TooltipComponent, CanvasRenderer])
export default {
  name: 'PortfolioChart',
  props: {
    series: { type: Array, required: true },
    mode: { type: String, required: true },
    benchmark: { type: String, default: '' },
    locale: { type: String, required: true },
    dark: Boolean,
    label: { type: String, required: true }
  },
  watch: {
    locale: 'draw',
    dark () { this.$nextTick(this.draw) },
    label: 'draw',
    series: 'draw',
    mode: 'draw',
    benchmark: 'draw'
  },
  mounted () {
    this.plot = init(this.$refs.plot)
    this.observer = new ResizeObserver(() => this.plot && this.plot.resize())
    this.observer.observe(this.$refs.plot)
    this.draw()
  },
  beforeDestroy () { this.release() },
  beforeUnmount () { this.release() },
  methods: {
    release () {
      if (this.observer) this.observer.disconnect()
      if (this.plot) this.plot.dispose()
      this.plot = null
    },
    draw () {
      if (!this.plot || !this.series.length) return
      const metric = this.mode
      const total = metric === 'total'
      const data = this.series.map(p => {
        if (total) return p.total
        const v = metric === 'return' ? p.twr : p.drawdown
        return v == null ? null : v * 100
      })
      const theme = getComputedStyle(this.$refs.plot)
      const color = theme.getPropertyValue(metric === 'drawdown' ? '--red' : '--brand').trim()
      const lines = [{ name: this.label, type: 'line', showSymbol: false, data, color, lineStyle: { width: 2 }, areaStyle: { opacity: 0.1 } }]
      if (metric === 'return' && this.benchmark) {
        const k = this.benchmark
        const base = this.series[0][k]
        lines.push({
          type: 'line',
          name: k,
          showSymbol: false,
          color: '#9ba7bc',
          lineStyle: { type: 'dashed' },
          data: this.series.map(p => base && p[k] ? (p[k] / base - 1) * 100 : null)
        })
      }
      let low = Infinity
      let high = -Infinity
      for (const line of lines) {
        for (const value of line.data) {
          if (!Number.isFinite(value)) continue
          low = Math.min(low, value)
          high = Math.max(high, value)
        }
      }
      const range = high - low
      const precision = range > 0 ? Math.min(8, Math.max(2, 1 - Math.floor(Math.log10(range)))) : 2
      const percent = new Intl.NumberFormat(this.locale, { style: 'percent', minimumFractionDigits: precision, maximumFractionDigits: precision })
      const amount = new Intl.NumberFormat(this.locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
      const compact = new Intl.NumberFormat(this.locale, { notation: 'compact', maximumSignificantDigits: 4 })
      const axisColor = theme.getPropertyValue('--sub').trim()
      const gridColor = theme.getPropertyValue('--edge').trim()
      const stamp = new Intl.DateTimeFormat(this.locale, { timeZone: 'UTC', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
      const day = new Intl.DateTimeFormat(this.locale, { timeZone: 'UTC', month: 'short', day: 'numeric' })
      const format = v => v == null ? '—' : total ? amount.format(v) : percent.format(v / 100)
      this.plot.setOption({
        animation: false,
        grid: { left: 0, right: total ? 20 : 36, top: 10, bottom: 3, containLabel: true },
        tooltip: { trigger: 'axis', backgroundColor: theme.getPropertyValue('--sheet').trim(), borderColor: gridColor, textStyle: { color: theme.getPropertyValue('--ink').trim(), fontSize: 12 }, renderMode: 'richText', confine: true, valueFormatter: format },
        xAxis: {
          type: 'category',
          boundaryGap: false,
          axisTick: { show: false },
          axisLine: { show: false },
          axisLabel: { color: axisColor, hideOverlap: true, fontSize: 11, ...(total && this.series[this.series.length - 1].at - this.series[0].at > 172800 ? { formatter: (_, i) => day.format(this.series[i].at * 1000), interval: Math.max(0, Math.floor(this.series.length / 5) - 1) } : {}) },
          data: this.series.map(p => stamp.format(p.at * 1000))
        },
        yAxis: {
          type: 'value',
          scale: true,
          ...(high === 0 && low === 0 ? { min: -0.02, max: 0.02 } : {}),
          splitNumber: total ? 3 : 4,
          ...(total ? {} : { minInterval: 10 ** -precision }),
          axisLabel: { color: axisColor, fontSize: 11, formatter: total ? v => compact.format(v) : format },
          splitLine: { lineStyle: { color: gridColor } }
        },
        series: lines
      }, true)
    }
  }
}
</script>
