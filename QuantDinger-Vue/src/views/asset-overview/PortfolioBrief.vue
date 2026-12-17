<template>
  <section v-if="sample" class="tw-card tw-p-5 tw-text-sm">
    <h2 class="tw-card-title tw-text-lg">{{ tr('startTitle') }}</h2>
    <p class="tw-mb-4 tw-mt-1 tw-text-ink-secondary">{{ tr('quickGuide') }}</p>
    <div class="tw-flex tw-flex-wrap tw-items-center tw-gap-x-3 tw-gap-y-2">
      <button type="button" class="tw-btn tw-btn-primary" @click="$emit('entry', false)">{{ tr('addPosition') }}</button>
      <button type="button" class="tw-btn" @click="$emit('connect')">{{ tr('connectTitle') }}</button>
      <button type="button" class="tw-link" @click="$emit('entry', true)">{{ tr('practiceAction') }}</button>
    </div>
  </section>
  <section v-else-if="report" class="tw-card tw-px-5 tw-py-3.5 tw-text-sm" :aria-label="tr('dailyEntry')">
    <div class="tw-flex tw-flex-wrap tw-items-center tw-gap-x-3 tw-gap-y-1">
      <h2 class="tw-card-title">{{ tr('dailyEntry') }}</h2>
      <span v-if="paper" class="tw-tag tw-tag-warning">{{ tr('signal') }}</span>
      <span v-if="report.at" class="tw-text-xs tw-text-ink-secondary">{{ time(report.at) }}</span>
      <button v-if="lines.length" type="button" class="tw-link tw-ml-auto" :disabled="busy" @click="$emit('ask')">{{ tr('askBrief') }}</button>
    </div>
    <div v-if="summary" class="tw-mt-2">
      <div class="tw-flex tw-flex-wrap tw-justify-between tw-gap-x-3 tw-gap-y-1 tw-text-xs tw-text-ink-secondary">
        <span v-if="summary.start">{{ time(summary.start) }} – {{ time(summary.end) }}</span>
        <span :class="{ 'tw-font-semibold tw-text-ink': summary.included < summary.accounts }">{{ tr('accounts') }} {{ summary.included }}/{{ summary.accounts }}<template v-if="summary.included < summary.accounts"> · {{ tr('partial') }}</template></span>
      </div>
      <dl v-if="metrics.length" class="tw-mb-0 tw-mt-2 tw-grid tw-grid-cols-2 tw-gap-x-4 tw-gap-y-2 tw-rounded tw-bg-surface-subtle tw-px-3.5 tw-py-2.5 md:tw-grid-cols-4">
        <div v-for="item in metrics" :key="item.label" class="tw-min-w-0">
          <dt class="tw-text-xs tw-font-normal tw-text-ink-secondary">{{ item.label }}</dt>
          <dd class="tw-m-0 tw-break-words tw-text-lg tw-font-semibold" :class="item.tone">{{ item.value }}</dd>
        </div>
      </dl>
    </div>
    <div v-if="drivers.length" class="tw-mt-2 tw-flex tw-flex-wrap tw-items-center tw-gap-x-3 tw-gap-y-1">
      <span class="tw-text-ink-secondary">{{ tr('drivers', { currency: summary.currency }) }}</span>
      <button v-for="(row,i) in drivers" :key="i" type="button" class="tw-link tw-min-h-[32px]" @click="$emit('locate', row.symbol)">
        {{ row.symbol }} <b :class="row.tone">{{ row.value }}</b>
      </button>
    </div>
    <p v-if="report.failed" class="tw-mb-0 tw-mt-2 tw-text-ink-secondary" role="status">{{ tr('unavailable') }}</p>
    <p v-else-if="!lines.length" class="tw-mb-0 tw-mt-2 tw-text-ink-secondary" role="status">{{ tr('notifications', { time: reportTime }) }}</p>
    <div v-else class="tw-mt-2 tw-whitespace-pre-wrap tw-break-words tw-leading-6">
      <p v-for="(part,i) in sections" :key="i" class="tw-m-0" :class="i ? 'tw-mt-2 tw-text-ink-secondary' : 'tw-font-medium'"><b v-if="part.heading" class="tw-block tw-text-ink">{{ part.heading }}</b>{{ part.body }}</p>
    </div>
  </section>
</template>

<script>
export default {
  name: 'PortfolioBrief',
  props: {
    sample: Boolean,
    paper: Boolean,
    busy: Boolean,
    locale: { type: String, default: undefined },
    report: { type: Object, default: null },
    reportTime: { type: String, required: true },
    tr: { type: Function, required: true },
    time: { type: Function, required: true }
  },
  emits: ['connect', 'entry', 'ask', 'locate'],
  methods: {
    figure (label, n, percent = false) {
      const digits = percent ? 4 : 2
      const value = n.toLocaleString(this.locale, { minimumFractionDigits: 2, maximumFractionDigits: digits, signDisplay: 'exceptZero' })
      return { label, value: value + (percent ? '%' : ''), tone: n < 0 ? 'tw-text-loss' : n > 0 ? 'tw-text-gain' : '' }
    }
  },
  computed: {
    summary () {
      const summary = this.report?.summary
      return this.lines.length && summary?.accounts ? summary : null
    },
    metrics () {
      const s = this.summary
      if (!s) return []
      const result = []
      if (Number.isFinite(s.pnl)) result.push(this.figure(this.tr('gain') + ' · ' + s.currency, s.pnl))
      if (Number.isFinite(s.returnPct)) result.push(this.figure(this.tr('return') + ' · USD', s.returnPct, true))
      for (const symbol of ['SPY', 'BTC']) {
        const change = s.references?.[symbol]
        if (Number.isFinite(change)) result.push(this.figure(symbol + ' · USD', change, true))
      }
      return result
    },
    drivers () {
      return (this.summary?.drivers || []).filter(r => Number.isFinite(r.amount)).map(r => ({
        symbol: r.symbol, ...this.figure(r.symbol, r.amount)
      }))
    },
    sections () {
      return this.lines.map(line => {
        const found = line.match(/^(?:\[([^\]]{1,60})\]|【([^】]{1,60})】)\s*(.+)$/)
        return found ? { heading: found[1] || found[2], body: found[3] } : { body: line }
      })
    },
    lines () {
      const text = this.report?.failed ? '' : (this.report?.text || '').trim()
      const lines = text.split(/\r?\n/).map(line => line.trim()).filter(Boolean)
      const header = lines[0]?.split(' · ')
      const hasHeader = header?.length === 2 || (header?.length === 3 && /\d+\/\d+$/.test(header[2]))
      if (this.report?.at && lines.length > 1 && hasHeader && /^\d{4}-\d{2}-\d{2}T/.test(header[1])) {
        lines.shift()
      }
      return lines
    }
  }
}
</script>
