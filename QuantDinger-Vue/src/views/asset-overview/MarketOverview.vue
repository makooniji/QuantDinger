<template>
  <section class="tw-card" :aria-label="tr('marketOverview')" :aria-busy="loading">
    <div class="tw-flex tw-flex-wrap tw-items-center tw-justify-between tw-gap-2 tw-px-4 tw-pt-3 md:tw-px-[18px]">
      <h2 class="tw-card-title">
        {{ tr('marketOverview') }}
        <time v-if="updated" class="tw-text-xs tw-font-normal tw-text-ink-secondary" :title="updated.toLocaleString(locale)">{{ updated.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' }) }}</time>
        <span v-if="failed && quotes.length" class="tw-tag tw-tag-warning">{{ tr('delayedQuotes') }}</span>
      </h2>
      <div class="tw-flex tw-flex-wrap tw-gap-1" role="group" :aria-label="tr('marketOverview')">
        <button
          v-for="(label,kind) in groups"
          :key="kind"
          class="tw-min-h-[26px] tw-rounded-sm tw-px-2 tw-text-xs tw-text-ink-secondary hover:tw-text-ink aria-pressed:tw-bg-surface-hover aria-pressed:tw-font-semibold aria-pressed:tw-text-ink"
          :aria-pressed="group===kind"
          type="button"
          @click="selectGroup(kind)">{{ tr(label) }}</button>
      </div>
    </div>
    <ul v-if="quotes.length" :key="group" class="quotes">
      <li v-for="quote in quotes" :key="quote.key">
        <span class="tw-block tw-truncate tw-text-ink-secondary" :title="quote.label">{{ quote.label }}</span>
        <strong class="tw-block tw-break-words tw-text-[15px] tw-font-semibold">{{ quote.price }} <small v-if="quote.unit" class="tw-text-2xs tw-font-normal tw-text-ink-secondary">{{ quote.unit }}</small></strong>
        <span :class="{ 'tw-text-gain': quote.tone === 'up', 'tw-text-loss': quote.tone === 'down' }">{{ quote.change }}</span>
      </li>
    </ul>
    <div v-else class="tw-flex tw-min-h-[86px] tw-items-center tw-justify-center tw-gap-3 tw-text-ink-secondary" role="status">
      {{ tr(loading ? 'loading' : 'noQuotes') }}
      <button v-if="!loading" type="button" class="tw-link" @click="refresh()">{{ tr('refresh') }}</button>
    </div>
  </section>
</template>

<script>
import { getMarketOverview } from '@/api/global-market'
import { marketQuotes, quoteDate } from './marketQuotes.mjs'

export default {
  name: 'MarketOverview',
  props: {
    locale: { type: String, required: true },
    tr: { type: Function, required: true }
  },
  data () {
    return { groups: { indices: 'indexDay', forex: 'fxDay', commodities: 'commoditiesDay', crypto: 'cryptoDay' }, group: 'indices', feed: {}, loading: false, failed: false, timer: null, lastFetch: 0 }
  },
  computed: {
    quotes () { return marketQuotes(this.feed[this.group], this.group, this.locale) },
    updated () { return quoteDate(this.feed.timestamp) }
  },
  mounted () { return this.start() },
  activated () { return this.start() },
  deactivated () { this.stop() },
  beforeDestroy () { this.stop() },
  methods: {
    start () {
      if (this.timer != null) return
      this.timer = setInterval(this.check, 60000)
      document.addEventListener('visibilitychange', this.check)
      return this.check()
    },
    stop () {
      clearInterval(this.timer)
      clearTimeout(this._retry)
      this.timer = null
      document.removeEventListener('visibilitychange', this.check)
    },
    check () {
      if (!document.hidden && Date.now() - this.lastFetch >= 60000) return this.refresh()
    },
    selectGroup (kind) {
      this.group = kind
      clearTimeout(this._retry)
      if (!this.quotes.length && !this.loading) {
        const delay = Math.max(0, 1500 - (Date.now() - this.lastFetch))
        this._retry = setTimeout(() => this.refresh(), delay)
      }
    },
    async refresh (attempt = 0) {
      if (this.loading) return
      clearTimeout(this._retry)
      this.loading = true
      this.lastFetch = Date.now()
      try {
        const { data } = await getMarketOverview()
        if (!data || !Object.keys(this.groups).some(k => marketQuotes(data[k], k, this.locale).length)) {
          throw new Error('No quotes available')
        }
        this.feed = data
        this.failed = false
      } catch {
        this.failed = true
      } finally {
        this.loading = false
        if (this.timer != null && !document.hidden && !this.quotes.length && attempt < 2) {
          this._retry = setTimeout(() => this.refresh(attempt + 1), 1800 * (attempt + 1))
        }
      }
    }
  }
}
</script>

<style scoped>
/* Dividers are shadows clipped at the edges, so any column count works. */
.quotes { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); margin: 10px 0 0; padding: 0; overflow: hidden; border-radius: 0 0 var(--qd-radius) var(--qd-radius); list-style: none; }
.quotes li { min-width: 0; padding: 10px 18px 12px; box-shadow: -1px 0 0 var(--qd-border), 0 -1px 0 var(--qd-border); }
@media (max-width: 1199px) {
  .quotes { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
@media (max-width: 767px) {
  .quotes { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .quotes li { padding-inline: 16px; }
}
</style>
