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
    <p v-if="report.failed" class="tw-mb-0 tw-mt-2 tw-text-ink-secondary" role="status">{{ tr('unavailable') }}</p>
    <p v-else-if="!lines.length" class="tw-mb-0 tw-mt-2 tw-text-ink-secondary" role="status">{{ tr('notifications', { time: reportTime }) }}</p>
    <div v-else class="tw-mt-2 tw-whitespace-pre-wrap tw-break-words tw-leading-6">
      <p v-for="(line,i) in lines" :key="i" class="tw-m-0" :class="i ? 'tw-text-ink-secondary' : 'tw-font-medium'">{{ line }}</p>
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
    report: { type: Object, default: null },
    reportTime: { type: String, required: true },
    tr: { type: Function, required: true },
    time: { type: Function, required: true }
  },
  emits: ['connect', 'entry', 'ask'],
  computed: {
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
