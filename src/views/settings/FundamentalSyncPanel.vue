<template>
  <section class="fundamental-panel" :class="{ 'fundamental-dark': dark }">
    <div class="fundamental-config">
      <header class="fundamental-heading">
        <h4>{{ $t('fundamentalSync.title') }}</h4>
        <a-popover overlay-class-name="qd-ui" :trigger="['hover', 'focus', 'click']" placement="bottomLeft">
          <template slot="content"><div class="fundamental-tip">{{ $t('dataGovernance.fundamentalNotice') }}</div></template>
          <button type="button" class="fundamental-info" :aria-label="$t('dataGovernance.fundamentalNotice')"><a-icon type="info-circle" /></button>
        </a-popover>
      </header>
      <div class="fundamental-controls">
        <label>{{ $t('dataGovernance.market') }}
          <a-select :get-popup-container="popupContainer" v-model="market" @change="marketChanged">
            <a-select-option v-for="item in markets" :key="item" :value="item">{{ $t('dataGovernance.' + item) }}</a-select-option>
          </a-select>
        </label>
        <div class="fundamental-control">
          <div class="fundamental-label"><span id="fundamental-as-of-label">{{ $t('fundamentalSync.asOf') }}</span>
            <a-popover overlay-class-name="qd-ui" :trigger="['hover', 'focus', 'click']" placement="bottomLeft">
              <template slot="content"><div class="fundamental-tip">{{ $t('fundamentalSync.dateNotice') }}</div></template>
              <button type="button" class="fundamental-info" :aria-label="$t('fundamentalSync.dateNotice')"><a-icon type="info-circle" /></button>
            </a-popover>
          </div>
          <a-date-picker aria-labelledby="fundamental-as-of-label" :get-calendar-container="popupContainer" v-model="asOf" :allow-clear="false" @change="selectionChanged" />
        </div>
        <label>{{ $t('fundamentalSync.mode') }}
          <a-select :get-popup-container="popupContainer" v-model="mode" @change="modeChanged">
            <a-select-option value="history" :disabled="market === 'CNStock'">{{ $t('fundamentalSync.history') }}</a-select-option>
            <a-select-option value="current">{{ $t('fundamentalSync.current') }}</a-select-option>
          </a-select>
        </label>
      </div>
      <div class="fundamental-preferences">
        <div class="field-selector fundamental-control">
          <div class="fundamental-label">
            <span id="fundamental-fields-label">{{ $t('fundamentalSync.acceptanceFields') }}</span>
            <a-popover overlay-class-name="qd-ui" :trigger="['hover', 'focus', 'click']" placement="bottomLeft">
              <template slot="content"><div class="fundamental-tip">{{ $t('fundamentalSync.collectionNotice', { count: availableFields.length }) }}</div></template>
              <button type="button" class="fundamental-info" :aria-label="$t('fundamentalSync.collectionNotice', { count: availableFields.length })"><a-icon type="info-circle" /></button>
            </a-popover>
            <button type="button" class="fundamental-select-all" @click="selectAllFields">{{ $t('fundamentalSync.selectAllFields') }}</button>
          </div>
          <a-select
            aria-labelledby="fundamental-fields-label"
            v-model="fields"
            mode="multiple"
            :get-popup-container="popupContainer"
            :max-tag-count="2"
            :max-tag-placeholder="hiddenFieldLabel"
            @change="selectionChanged">
            <a-select-option v-for="field in availableFields" :key="field" :value="field">{{ fieldLabel(field) }}</a-select-option>
          </a-select>
        </div>
        <div class="fundamental-control">
          <span class="fundamental-label">{{ $t('fundamentalSync.executionOptions') }}</span>
          <div class="fundamental-options">
            <a-checkbox v-model="forceFull" :disabled="saving || running">{{ $t('fundamentalSync.forceFull') }}</a-checkbox>
            <a-checkbox :checked="scheduled" :disabled="!market || saving || !fields.length" @change="scheduleChanged">{{ $t('fundamentalSync.daily') }}</a-checkbox>
            <a-checkbox :checked="includeNew" :disabled="saving" @change="inclusionChanged">{{ $t('dataGovernance.includeNew') }}</a-checkbox>
          </div>
        </div>
      </div>
      <div class="fundamental-footer">
        <a-popover overlay-class-name="qd-ui" :trigger="['hover', 'focus', 'click']" placement="topLeft">
          <template slot="content"><div class="fundamental-tip"><p>{{ $t('fundamentalSync.incrementalNotice') }}</p><p>{{ $t('fundamentalSync.workerNotice') }}</p></div></template>
          <button type="button" class="fundamental-help"><a-icon type="question-circle" />{{ $t('fundamentalSync.help') }}</button>
        </a-popover>
        <div class="fundamental-actions">
          <a-button v-if="running" :loading="saving" @click="cancel">{{ $t('common.cancel') }}</a-button>
          <a-button :disabled="!market" :loading="loading" @click="load">{{ $t('fundamentalSync.refresh') }}</a-button>
          <a-button :disabled="!job || running || !failures.length || job.retryable_failed === 0" :loading="saving" @click="start(true)">{{ $t('fundamentalSync.retry') }}</a-button>
          <a-button type="primary" :disabled="!market || running || !fields.length" :loading="saving" @click="start(false)">{{ $t('dataGovernance.syncMarket') }}</a-button>
        </div>
      </div>
    </div>
    <a-alert v-if="error" type="error" show-icon :message="error" />
    <div v-if="job" class="fundamental-progress">
      <div class="fundamental-status-heading">
        <strong>{{ $t('fundamentalSync.job') }} #{{ job.id }}</strong>
        <a-tag :color="job.status === 'failed' || job.status === 'partial' ? 'orange' : job.status === 'complete' ? 'green' : 'blue'">{{ $t('fundamentalSync.status.' + job.status) }}</a-tag>
      </div>
      <p>{{ $t('fundamentalSync.policy.' + (job.refresh_policy || 'full')) }} · {{ $t('fundamentalSync.skipped') }} {{ job.skipped_count || 0 }}</p>
      <a-progress :percent="progress" :status="job.status === 'failed' ? 'exception' : running ? 'active' : 'normal'" />
      <span class="fundamental-progress-count">{{ completed }}/{{ job.total }} · {{ $t('fundamentalSync.failed') }} {{ (job.counts || {}).failed || 0 }}</span>
      <a-alert v-if="excludedFailures" type="warning" show-icon :message="$t('fundamentalSync.marketMismatch', { count: excludedFailures })" />
      <a-collapse v-if="failures.length">
        <a-collapse-panel key="failures" :header="$t('fundamentalSync.failures')">
          <div v-for="item in failures" :key="item.market + item.symbol" class="fundamental-failure">
            <strong>{{ item.market }}:{{ item.symbol }}</strong>
            <span>{{ item.out_of_scope || item.error === 'fundamentalSync.marketMismatch' ? $t('fundamentalSync.marketMismatch', { count: 1 }) : item.error_detail || $t(item.error) }}</span>
            <small>{{ $t('fundamentalSync.attempts', { count: item.attempts }) }}</small>
          </div>
        </a-collapse-panel>
      </a-collapse>
    </div>
    <div v-if="coverage" class="fundamental-coverage">
      <div class="fundamental-coverage-heading">
        <div><h4>{{ $t('fundamentalSync.coverage') }}</h4>
          <div class="fundamental-coverage-count"><strong>{{ coverage.ready }}<small> / {{ coverage.total }}</small></strong><span>{{ coverage.as_of }}</span></div>
          <div class="fundamental-state-summary">
            <span v-for="item in coverageSummary" :key="item.state"><i :class="'state-' + item.state" />{{ $t('fundamentalSync.' + item.state) }} {{ item.count }}</span>
          </div>
        </div>
        <a-checkbox v-model="onlyMissing">{{ $t('fundamentalSync.onlyMissing') }}</a-checkbox>
      </div>
      <details v-if="missingByField.length" class="fundamental-field-breakdown">
        <summary>{{ $t('fundamentalSync.missingByField') }}</summary>
        <a-tag v-for="entry in missingByField" :key="entry.field" class="fundamental-field-tag">{{ fieldLabel(entry.field) }} {{ entry.count }}</a-tag>
      </details>
      <p>{{ $t('dataGovernance.coverageNotice', { days: coverage.stale_after_days || 200 }) }}</p>
      <a-table
        :columns="columns"
        :data-source="coverageRows"
        :row-key="row => row.market + ':' + row.symbol"
        :pagination="{ current: page, pageSize: 20, total: coverage.filtered_total, onChange: changePage }"
        :scroll="{ x: 1000 }"
        size="small">
        <template slot="symbol" slot-scope="value, row"><strong>{{ value }}</strong><small v-if="row.name && row.name !== value" class="fundamental-company">{{ row.name }}</small></template>
        <template slot="state" slot-scope="_, row">
          <a-tooltip :title="$t('fundamentalSync.' + rowState(row)) + (row.stale ? ' · ' + $t('fundamentalSync.ageDays', { count: row.age_days }) : '')"><a-tag tabindex="0" :class="['fundamental-state-tag', 'state-tag-' + rowState(row)]">{{ $t('fundamentalSync.' + rowState(row)) }}</a-tag></a-tooltip>
        </template>
        <template slot="missing" slot-scope="values">
          <span v-if="!values.length">—</span>
          <a-popover overlay-class-name="qd-ui" v-else :trigger="['hover', 'focus', 'click']" :title="$t('fundamentalSync.missingFields')" placement="topLeft">
            <template slot="content">
              <div class="fundamental-field-details" :class="{ 'fundamental-dark': dark }">
                <a-tag v-for="field in values" :key="field" class="fundamental-field-tag">{{ fieldLabel(field) }}</a-tag>
              </div>
            </template>
            <button type="button" class="fundamental-missing-summary" :aria-label="values.map(fieldLabel).join(', ')">
              <span>{{ fieldLabel(values[0]) }}</span>
              <span v-if="values.length > 1" class="fundamental-missing-count">+{{ values.length - 1 }}</span>
            </button>
          </a-popover>
        </template>
        <template slot="availability" slot-scope="value">{{ value ? $t('fundamentalSync.availability.' + value) : '—' }}</template>
      </a-table>
    </div>
  </section>
</template>

<script>
import moment from 'moment'
import { getMarketFundamentals, syncMarketFundamentals, scheduleMarketFundamentals, cancelMarketFundamentals } from '@/api/factor'

const ALL_FUNDAMENTAL_FIELDS = [
  'revenue', 'net_income', 'net_income_ttm', 'book_value', 'shareholder_equity',
  'total_debt', 'free_cash_flow', 'shares_outstanding', 'market_cap', 'pe_ratio',
  'pb_ratio', 'return_on_equity', 'revenue_growth', 'debt_to_equity',
  'total_assets', 'total_liabilities', 'current_assets', 'current_liabilities', 'cash_and_equivalents', 'inventory', 'gross_profit', 'operating_income', 'operating_cash_flow', 'capital_expenditure', 'ebitda', 'earnings_per_share'
]

function defaultAsOf (mode) {
  if (mode === 'current') return moment()
  const value = moment().subtract(1, 'day')
  while ([0, 6].includes(value.day())) value.subtract(1, 'day')
  return value
}

export default {
  name: 'FundamentalSyncPanel',
  props: { dark: { type: Boolean, default: false }, universes: { type: Array, default: () => [] } },
  data () {
    return {
      market: 'HKStock',
      markets: ['HKStock', 'USStock', 'CNStock'],
      page: 1,
      asOf: defaultAsOf('history'),
      mode: 'history',
      fields: [...ALL_FUNDAMENTAL_FIELDS],
      forceFull: false,
      result: null,
      loading: false,
      saving: false,
      error: '',
      onlyMissing: true,
      timer: null,
      lastCoverageAt: 0,
      requestVersion: 0
    }
  },
  computed: {
    job () { return this.result && this.result.job },
    coverage () { return this.result && this.result.coverage },
    availableFields () { return (this.coverage && (this.coverage.collected_fields || this.coverage.available_fields)) || ALL_FUNDAMENTAL_FIELDS },
    includeNew () { return this.result && this.result.schedule ? Boolean(this.result.schedule.include_new) : true },
    scheduled () { return Boolean(this.result && this.result.schedule && this.result.schedule.enabled) },
    running () { return this.job && ['queued', 'running'].includes(this.job.status) },
    failures () { return this.job ? this.job.items.filter(item => item.status === 'failed') : [] },
    excludedFailures () {
      if (!this.job || this.job.retryable_failed == null) return 0
      return Math.max(0, (this.job.counts.failed || 0) - this.job.retryable_failed)
    },
    completed () { return this.job ? (this.job.counts.success || 0) + (this.job.counts.failed || 0) : 0 },
    progress () { return this.job && this.job.total ? Math.floor(this.completed * 10000 / this.job.total) / 100 : this.job && this.job.status === 'complete' ? 100 : 0 },
    coverageRows () { return this.coverage ? this.coverage.items.filter(item => !this.onlyMissing || !item.ready) : [] },
    missingByField () {
      return Object.entries((this.coverage && this.coverage.partial_missing_fields) || {})
        .map(([field, count]) => ({ field, count }))
        .sort((a, b) => b.count - a.count || a.field.localeCompare(b.field))
    },
    coverageSummary () {
      if (!this.coverage) return []
      const counts = this.coverage.counts || {}
      return ['ready', 'partial', 'stale', 'no_data'].filter(state => counts[state]).map(state => ({ state, count: counts[state] }))
    },
    columns () {
      return [
        { title: this.$t('fundamentalSync.symbol'), dataIndex: 'symbol', scopedSlots: { customRender: 'symbol' }, width: 100, ellipsis: true },
        { title: this.$t('fundamentalSync.state'), key: 'state', width: 180, scopedSlots: { customRender: 'state' } },
        { title: this.$t('fundamentalSync.missingFields'), dataIndex: 'missing', width: 220, scopedSlots: { customRender: 'missing' } },
        { title: this.$t('fundamentalSync.period'), dataIndex: 'period_end', width: 120, ellipsis: true },
        { title: this.$t('fundamentalSync.available'), dataIndex: 'available_at', width: 120, ellipsis: true },
        { title: this.$t('fundamentalSync.availabilityBasis'), dataIndex: 'availability_basis', width: 180, ellipsis: true, scopedSlots: { customRender: 'availability' } },
        { title: this.$t('fundamentalSync.source'), dataIndex: 'source', width: 140, ellipsis: true }
      ]
    }
  },
  watch: { onlyMissing () { this.selectionChanged() } },
  mounted () { this.load() },
  beforeDestroy () { clearTimeout(this.timer); this.requestVersion++ },
  methods: {
    changePage (page) { this.page = page; return this.load() },
    popupContainer (trigger) { return trigger.parentNode },
    fieldLabel (field) { return this.$t('fundamentalField.' + field) },
    hiddenFieldLabel () { return this.$t('fundamentalSync.moreFields', { count: Math.max(0, this.fields.length - 2) }) },
    selectAllFields () {
      if (this.fields.length === this.availableFields.length) return
      this.fields = [...this.availableFields]
      this.selectionChanged()
    },
    rowState (row) {
      if (row.state) return row.state
      return row.ready ? 'ready' : row.stale ? 'stale' : row.period_end ? 'partial' : 'no_data'
    },
    marketChanged () {
      this.mode = this.market === 'CNStock' ? 'current' : 'history'
      this.asOf = defaultAsOf(this.mode)
      this.forceFull = false
      this.selectionChanged()
    },
    modeChanged () {
      this.asOf = defaultAsOf(this.mode)
      this.selectionChanged()
    },
    selectionChanged () { this.page = 1; this.result = null; this.loading = false; this.error = ''; this.requestVersion++; return this.load() },
    async load (progressOnly = false) {
      clearTimeout(this.timer)
      if (!this.market || !this.fields.length) return
      const version = ++this.requestVersion
      this.loading = true
      try {
        const poll = progressOnly === true && this.running && this.coverage && Date.now() - this.lastCoverageAt < 60000
        const response = await getMarketFundamentals(this.market, poll ? { progress_only: true } : { as_of: this.asOf.format('YYYY-MM-DD'), mode: this.mode, fields: this.fields.join(','), page: this.page, page_size: 20, only_missing: this.onlyMissing })
        if (version !== this.requestVersion) return
        if (response.code !== 1) throw new Error(response.msg)
        if (poll && !response.data.coverage) {
          const job = response.data.job
          if (!job || job.id !== this.job.id || !['queued', 'running'].includes(job.status)) return this.load()
          this.result = { ...this.result, job }
        } else {
          this.result = response.data
          this.lastCoverageAt = Date.now()
        }
        this.error = ''
      } catch (err) {
        if (version === this.requestVersion) this.error = this.$t((err.response && err.response.data && err.response.data.msg) || err.message || 'fundamentalSync.loadFailed')
      } finally {
        if (version === this.requestVersion) {
          this.loading = false
          if (this.running) this.timer = setTimeout(() => this.load(true), 5000)
        }
      }
    },
    async cancel () {
      this.saving = true
      try {
        const response = await cancelMarketFundamentals(this.market)
        if (response.code !== 1) throw new Error(response.msg)
        await this.load()
      } catch (err) { this.error = this.$t((err.response && err.response.data && err.response.data.msg) || err.message || 'fundamentalSync.loadFailed') } finally { this.saving = false }
    },
    async start (retry) {
      this.saving = true
      try {
        const response = await syncMarketFundamentals(this.market, { auto_update: false, include_new: this.includeNew, mode: this.mode, fields: this.fields, retry_job: retry ? this.job.id : undefined, incremental: !this.forceFull })
        if (response.code !== 1) throw new Error(response.msg)
        await this.load()
      } catch (err) { this.error = this.$t((err.response && err.response.data && err.response.data.msg) || err.message || 'fundamentalSync.loadFailed') } finally { this.saving = false }
    },
    async inclusionChanged (event) {
      return this.scheduleChanged({ target: { checked: this.scheduled } }, event.target.checked)
    },
    async scheduleChanged (event, includeNew = this.includeNew) {
      this.saving = true
      try {
        const response = await scheduleMarketFundamentals(this.market, { include_new: includeNew, enabled: event.target.checked, mode: this.mode, fields: this.fields })
        if (response.code !== 1) throw new Error(response.msg)
        await this.load()
      } catch (err) { this.error = this.$t((err.response && err.response.data && err.response.data.msg) || err.message || 'fundamentalSync.loadFailed') } finally { this.saving = false }
    }
  }
}
</script>

<style scoped lang="less">
.fundamental-company { display: block; max-width: 180px; white-space: normal; opacity: .7; }
.fundamental-panel {
  --sync-bg: var(--qd-surface);
  --sync-surface: var(--qd-surface);
  --sync-border: var(--qd-border);
  --sync-text: var(--qd-text);
  --sync-muted: var(--qd-text-secondary);
  --sync-disabled: var(--qd-text-muted);
  --sync-hover: var(--qd-surface-hover);
  margin-top: 0;
  color: var(--sync-text);
  h4 { margin: 0; font-size: 14px; font-weight: 600; color: var(--sync-text); }
  p { margin: 8px 0 0; line-height: 1.7; color: var(--sync-muted); font-size: 13px; }
}
.fundamental-heading { display: flex; gap: 4px; align-items: center; margin-bottom: 16px; }
.fundamental-config, .fundamental-progress, .fundamental-coverage { padding: 16px; border: 1px solid var(--sync-border); border-radius: var(--qd-radius-md); background: var(--sync-bg); }
.fundamental-controls { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, .85fr) minmax(0, 1.3fr); gap: 16px; }
.fundamental-controls label, .fundamental-control { display: flex; flex-direction: column; gap: 8px; min-width: 0; position: relative; font-size: 13px; font-weight: 500; }
.fundamental-label { display: flex; align-items: center; gap: 4px; min-height: 20px; }
.fundamental-controls /deep/ .ant-select, .fundamental-controls /deep/ .ant-calendar-picker, .field-selector /deep/ .ant-select { width: 100%; min-width: 0; font-weight: 400; }
.fundamental-preferences { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 24px; margin-top: 20px; }
.fundamental-info, .fundamental-select-all, .fundamental-help { border: 0; background: transparent; font: inherit; cursor: pointer; }
.fundamental-info { display: inline-flex; align-items: center; justify-content: center; width: 20px; height: 20px; padding: 0; color: var(--sync-muted); flex-shrink: 0; }
.fundamental-info:hover, .fundamental-help:hover { color: var(--qd-accent); }
.fundamental-select-all { margin-left: auto; padding: 0; color: var(--qd-accent); font-size: 12px; white-space: nowrap; }
.fundamental-info:focus-visible, .fundamental-select-all:focus-visible, .fundamental-help:focus-visible { outline: 2px solid var(--qd-accent); outline-offset: 2px; }
.fundamental-tip { max-width: ~"min(400px, 75vw)"; font-size: 13px; line-height: 1.7; }
.fundamental-tip p { margin: 0; }
.fundamental-tip p + p { margin-top: 12px; }
.fundamental-options { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 24px; min-height: 32px; }
.fundamental-options /deep/ .ant-checkbox-wrapper { font-size: 13px; font-weight: 400; }
.fundamental-options /deep/ .ant-checkbox-wrapper + .ant-checkbox-wrapper { margin-left: 0; }
.fundamental-footer { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-top: 20px; padding-top: 12px; border-top: 1px solid var(--sync-border); }
.fundamental-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.fundamental-help { display: inline-flex; align-items: center; gap: 6px; padding: 4px 0; color: var(--sync-muted); font-size: 12px; text-align: left; }
.fundamental-progress { margin: 16px 0; background: var(--sync-surface); }
.fundamental-status-heading, .fundamental-coverage-heading { display: flex; justify-content: space-between; align-items: center; gap: 16px; }
.fundamental-status-heading /deep/ .ant-tag { margin: 0; }
.fundamental-progress /deep/ .ant-progress { margin: 8px 0 4px; }
.fundamental-progress-count { font-size: 13px; color: var(--sync-muted); font-variant-numeric: tabular-nums; }
.fundamental-progress /deep/ .ant-collapse { margin-top: 14px; }
.fundamental-failure { display: grid; grid-template-columns: minmax(140px, .6fr) minmax(220px, 2fr) auto; gap: 12px; align-items: baseline; padding: 8px 0; border-bottom: 1px solid var(--sync-border); }
.fundamental-failure:last-child { border-bottom: 0; }
.fundamental-failure span, .fundamental-failure small { color: var(--sync-muted); overflow-wrap: anywhere; }
.fundamental-coverage { margin-top: 16px; }
.fundamental-coverage-count { display: flex; flex-wrap: wrap; align-items: baseline; gap: 16px; margin-top: 8px; font-variant-numeric: tabular-nums; }
.fundamental-coverage-count strong { font-size: 24px; font-weight: 600; line-height: 1.3; color: var(--sync-text); }
.fundamental-coverage-count small { font-size: 16px; font-weight: 400; color: var(--sync-muted); }
.fundamental-coverage-count span { color: var(--sync-muted); font-size: 12px; }
.fundamental-state-summary { display: flex; flex-wrap: wrap; gap: 8px 16px; margin-top: 8px; color: var(--sync-muted); font-size: 12px; }
.fundamental-field-breakdown { margin-top: 10px; }
.fundamental-field-breakdown summary { cursor: pointer; color: var(--sync-muted); font-size: 13px; }
.fundamental-field-breakdown[open] summary { margin-bottom: 6px; }
.fundamental-state-summary span { display: inline-flex; align-items: center; gap: 6px; }
.fundamental-state-summary i { width: 7px; height: 7px; border-radius: 50%; background: var(--sync-disabled); }
.fundamental-state-summary .state-ready { background: var(--qd-gain); }
.fundamental-state-summary .state-partial { background: var(--qd-warning); }
.fundamental-state-summary .state-stale { background: var(--qd-loss); }
.fundamental-state-tag, .fundamental-field-tag { margin: 2px 6px 2px 0; }
.fundamental-state-tag { background: var(--qd-surface-subtle); border-color: var(--qd-border); color: var(--qd-text-secondary); }
.fundamental-state-tag.state-tag-ready { background: var(--qd-gain-soft); border-color: color-mix(in srgb, var(--qd-gain) 35%, var(--qd-border)); color: var(--qd-gain); }
.fundamental-state-tag.state-tag-partial { background: var(--qd-warning-soft); border-color: color-mix(in srgb, var(--qd-warning) 35%, var(--qd-border)); color: var(--qd-warning); }
.fundamental-state-tag.state-tag-stale { background: var(--qd-loss-soft); border-color: color-mix(in srgb, var(--qd-loss) 35%, var(--qd-border)); color: var(--qd-loss); }
.fundamental-field-tag { background: var(--qd-surface-subtle); border-color: var(--qd-border); color: var(--qd-text-secondary); }
.fundamental-coverage /deep/ .ant-table-wrapper { margin-top: 12px; }
.fundamental-missing-summary { display: flex; align-items: center; gap: 8px; width: 100%; padding: 4px 0; border: 0; background: transparent; color: var(--sync-text); text-align: left; cursor: pointer; font: inherit; }
.fundamental-missing-summary > span:first-child { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.fundamental-missing-count { flex-shrink: 0; padding: 0 6px; border: 1px solid var(--sync-border); border-radius: var(--qd-radius-sm); color: var(--sync-muted); font-variant-numeric: tabular-nums; }
.fundamental-missing-summary:hover, .fundamental-missing-summary:focus-visible { color: var(--qd-accent); }
.fundamental-missing-summary:focus-visible { outline: 2px solid var(--qd-accent); outline-offset: 2px; }
.fundamental-field-details { display: flex; flex-wrap: wrap; gap: 4px; max-width: ~"min(360px, 75vw)"; max-height: 240px; overflow-y: auto; }
.fundamental-field-details .fundamental-field-tag { margin: 0; white-space: normal; }
.fundamental-panel /deep/ .ant-table { font-size: 13px; font-variant-numeric: tabular-nums; }
.fundamental-panel /deep/ .ant-table-thead > tr > th { font-size: 12px; }
.fundamental-state-tag { display: inline-block; max-width: 100%; overflow: hidden; vertical-align: middle; text-overflow: ellipsis; }
.fundamental-panel /deep/ .ant-checkbox-wrapper, .fundamental-panel /deep/ .ant-progress-text { color: var(--sync-text); }
.fundamental-panel /deep/ .ant-progress-inner { background: var(--sync-border); }
.fundamental-panel /deep/ .ant-table { color: var(--sync-text); }
.fundamental-panel /deep/ .ant-table-small { border-color: var(--sync-border); }
.fundamental-panel /deep/ .ant-table-thead > tr > th { background: var(--sync-surface); color: var(--sync-muted); border-color: var(--sync-border); }
.fundamental-panel /deep/ .ant-table-tbody > tr > td { border-color: var(--sync-border); padding: 8px 12px; vertical-align: middle; }
@media (max-width: 1000px) { .fundamental-preferences { grid-template-columns: minmax(0, 1fr); gap: 16px; } }
@media (max-width: 640px) {
  .fundamental-controls { grid-template-columns: minmax(0, 1fr); gap: 16px; }
  .fundamental-config, .fundamental-progress, .fundamental-coverage { padding: 16px; }
  .fundamental-coverage-heading { align-items: flex-start; flex-direction: column; }
  .fundamental-actions /deep/ .ant-btn { flex: 1 1 auto; }
  .fundamental-failure { grid-template-columns: 1fr; gap: 4px; }
}
</style>
