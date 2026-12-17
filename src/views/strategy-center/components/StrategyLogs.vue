<template>
  <div class="strategy-logs strategy-tab-pane-inner" :class="{ 'theme-dark': isDark }">
    <div class="logs-toolbar">
      <div class="toolbar-left">
        <div class="log-filter-tabs">
          <div
            v-for="item in filterOptions"
            :key="item.value"
            class="log-filter-tab"
            :class="[
              'tab-' + item.value,
              { active: filterLevel === item.value }
            ]"
            @click="filterLevel = item.value"
          >
            <a-icon :type="item.icon" class="tab-icon" />
            <span class="tab-label">{{ item.label }}</span>
            <span v-if="item.value !== 'all' && countByLevel(item.value) > 0" class="tab-count">
              {{ countByLevel(item.value) > 99 ? '99+' : countByLevel(item.value) }}
            </span>
            <span v-if="item.value === 'all' && logs.length > 0" class="tab-count">
              {{ logs.length > 99 ? '99+' : logs.length }}
            </span>
          </div>
        </div>
      </div>
      <div class="toolbar-right">
        <a-switch
          :checked="autoRefresh"
          @change="toggleAutoRefresh"
          size="small"
        />
        <span class="auto-refresh-label">{{ $t('trading-assistant.logs.autoRefresh') }}</span>
      </div>
    </div>

    <div class="logs-container custom-scrollbar" ref="logsContainer">
      <div v-if="displayLogs.length === 0" class="logs-empty">
        <a-icon type="file-text" style="font-size: 32px; color: var(--qd-text-muted);" />
        <p>{{ $t('trading-assistant.logs.noLogs') }}</p>
      </div>
      <div
        v-for="(log, idx) in displayLogs"
        :key="log.id || idx"
        class="log-entry"
        :class="'level-' + normalizeLogLevel(log.level)"
      >
        <span class="log-time">{{ formatTime(log.timestamp) }}</span>
        <span
          class="log-level"
          :class="'log-level-' + normalizeLogLevel(log.level)"
        >
          {{ getLevelText(log.level) }}
        </span>
        <div v-if="isMarketDataError(log)" class="market-data-error">
          <div class="market-data-error-head">
            <a-icon :type="marketDataIcon(log)" />
            <strong>{{ marketDataReasonLabel(log) }}</strong>
            <span class="market-data-context">{{ marketDataContext(log) }}</span>
          </div>
          <div class="market-data-error-message">{{ log.message }}</div>
          <div class="market-data-error-action">
            <a-icon type="bulb" /> {{ marketDataAction(log) }}
          </div>
          <a-tooltip v-if="marketDataError(log).technical_detail" :title="marketDataError(log).technical_detail">
            <span class="market-data-technical">
              <a-icon type="code" /> {{ $t('trading-assistant.logs.marketData.technicalDetail') }}
            </span>
          </a-tooltip>
        </div>
        <span v-else class="log-message">
          {{ formatLogMessage(log) }}
          <a-tooltip v-if="log.exchange_error && log.exchange_error.technical_detail" :title="log.exchange_error.technical_detail">
            <span class="market-data-technical">
              <a-icon type="code" /> {{ $t('trading-assistant.logs.marketData.technicalDetail') }}
            </span>
          </a-tooltip>
        </span>
      </div>
    </div>
  </div>
</template>

<script>
import request from '@/utils/request'
import { mergeStrategyLogs } from '@/utils/strategyLogPage'
import { formatStrategyLogTime } from '@/utils/userTime'
import {
  normalizeStrategyLogLevel,
  STRATEGY_LOG_FILTERS,
  strategyLogLevelKey,
  translateStrategyRuntimeMessage
} from '@/utils/strategyLogs'

export default {
  name: 'StrategyLogs',
  props: {
    strategyId: { type: [Number, String], default: null },
    isDark: { type: Boolean, default: false }
  },
  data () {
    return {
      logs: [],
      filterLevel: 'all',
      autoRefresh: false,
      refreshTimer: null,
      loading: false,
      lastLogId: 0,
      logsRequestId: 0,
      logsController: null,
      pageActive: true
    }
  },
  computed: {
    filterOptions () {
      return STRATEGY_LOG_FILTERS.map(item => ({
        ...item,
        label: this.$t(strategyLogLevelKey(item.value))
      }))
    },
    filteredLogs () {
      if (this.filterLevel === 'all') return this.logs
      return this.logs.filter(l => this.normalizeLogLevel(l.level) === this.filterLevel)
    },
    /** Newest entries first (API returns id DESC). */
    displayLogs () {
      return this.filteredLogs.slice()
    }
  },
  watch: {
    strategyId: {
      handler (val) {
        this.cancelLogRequest()
        this.logs = []
        this.lastLogId = 0
        if (val) this.loadLogs()
      },
      immediate: true
    }
  },
  activated () {
    this.pageActive = true
    this.loadLogs()
    this.toggleAutoRefresh(this.autoRefresh)
  },
  deactivated () {
    this.pageActive = false
    this.stopAutoRefresh()
    this.cancelLogRequest()
  },
  beforeDestroy () {
    this.pageActive = false
    this.stopAutoRefresh()
    this.cancelLogRequest()
  },
  methods: {
    cancelLogRequest () {
      this.logsRequestId += 1
      if (this.logsController) this.logsController.abort()
      this.logsController = null
      this.loading = false
    },
    formatLogMessage (log) {
      const message = typeof log === 'string' ? log : log?.message
      return translateStrategyRuntimeMessage(
        message,
        (key, params) => this.$t(key, params),
        typeof log === 'object' ? log?.exchange_error : null
      )
    },

    async loadLogs () {
      if (!this.strategyId || this.loading || !this.pageActive || document.hidden) return
      const requestId = ++this.logsRequestId
      this.logsController = new AbortController()
      this.loading = true
      try {
        const res = await request({
          url: '/api/strategies/logs',
          method: 'get',
          params: { id: this.strategyId, limit: 200, after_id: this.lastLogId },
          signal: this.logsController.signal
        })
        if (requestId !== this.logsRequestId) return
        if (res && res.code === 1 && Array.isArray(res.data)) {
          const atTop = !this.$refs.logsContainer || this.$refs.logsContainer.scrollTop < 8
          if (res.data.length) this.logs = mergeStrategyLogs(this.logs, res.data)
          this.lastLogId = Math.max(this.lastLogId, Number(res.last_id || 0), ...res.data.map(row => Number(row.id)))
          if (atTop && res.data.length) this.$nextTick(() => this.scrollToTop())
        }
      } catch (e) {
        console.warn('Load logs failed:', e)
      } finally {
        if (requestId === this.logsRequestId) this.loading = false
      }
    },

    toggleAutoRefresh (checked) {
      this.stopAutoRefresh()
      this.autoRefresh = checked
      if (checked && this.pageActive) {
        this.refreshTimer = setInterval(() => this.loadLogs(), 5000)
      } else {
        this.stopAutoRefresh()
      }
    },

    stopAutoRefresh () {
      if (this.refreshTimer) {
        clearInterval(this.refreshTimer)
        this.refreshTimer = null
      }
    },

    scrollToTop () {
      const el = this.$refs.logsContainer
      if (el) el.scrollTop = 0
    },

    countByLevel (level) {
      return this.logs.filter(l => this.normalizeLogLevel(l.level) === level).length
    },

    formatTime (ts) {
      if (!ts) return ''
      const loc = this.$i18n.locale || 'zh-CN'
      const profileTz = (this.$store.getters.userInfo || {}).timezone
      return formatStrategyLogTime(ts, {
        locale: loc,
        timeZone: profileTz,
        fallback: String(ts)
      })
    },

    getLevelText (level) {
      const normalized = this.normalizeLogLevel(level)
      const key = strategyLogLevelKey(normalized)
      const translated = this.$t(key)
      return translated !== key ? translated : normalized
    },

    normalizeLogLevel (level) {
      return normalizeStrategyLogLevel(level)
    },

    isMarketDataError (log) {
      return log?.event_type === 'market_data_unavailable' && log?.market_data_error
    },

    marketDataError (log) {
      return log?.market_data_error || {}
    },

    marketDataReasonLabel (log) {
      const code = this.marketDataError(log).code || 'no_market_data'
      return this.$t(`trading-assistant.logs.marketData.reason.${code}`)
    },

    marketDataAction (log) {
      const code = this.marketDataError(log).code || 'no_market_data'
      return this.$t(`trading-assistant.logs.marketData.action.${code}`)
    },

    marketDataIcon (log) {
      const code = this.marketDataError(log).code
      if (code === 'region_restricted') return 'global'
      if (code === 'proxy_failure') return 'disconnect'
      if (code === 'symbol_not_found') return 'search'
      if (code === 'rate_limited') return 'clock-circle'
      return 'warning'
    },

    marketDataContext (log) {
      const item = this.marketDataError(log)
      return [item.exchange_id, item.symbol, item.market_type, item.timeframe]
        .filter(Boolean)
        .join(' · ')
    }
  }
}
</script>

<style lang="less" scoped>
.strategy-logs {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.logs-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 0;
  margin-bottom: 8px;
  gap: 12px;

  .toolbar-left {
    flex: 1;
    min-width: 0;
  }

  .toolbar-right {
    display: flex;
    align-items: center;
    gap: 6px;

    .auto-refresh-label {
      font-size: 12px;
      color: var(--qd-text-muted);
    }
  }
}

.log-filter-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  overflow: visible;
}

.log-filter-tab {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 12px;
  border-radius: var(--qd-radius);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.25s cubic-bezier(0.4, 0, 0.2, 1);
  user-select: none;
  border: 1px solid transparent;
  line-height: 1.5;

  .tab-icon {
    font-size: 13px;
    color: inherit;
    transition: transform 0.2s;
  }

  .tab-label {
    color: inherit;
    white-space: nowrap;
  }

  .tab-count {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 18px;
    height: 18px;
    padding: 0 5px;
    border-radius: var(--qd-radius);
    font-size: 11px;
    font-weight: 600;
    line-height: 1;
  }

  &:hover .tab-icon {
    transform: scale(1.15);
  }

  // All
  &.tab-all {
    color: var(--qd-text-secondary);
    background: var(--qd-surface-subtle);
    border-color: var(--qd-border);
    .tab-count { background: var(--qd-surface-hover); color: var(--qd-text-secondary); }
    &:hover { background: var(--qd-surface-hover); }
    &.active {
      color: var(--qd-accent);
      background: var(--qd-surface-hover);
      border-color: var(--qd-accent);
      .tab-count { background: var(--qd-accent-fill); color: var(--qd-on-primary); }
    }
  }

  // Trade
  &.tab-trade {
    color: var(--qd-gain);
    background: var(--qd-surface-subtle);
    border-color: color-mix(in srgb, var(--qd-gain) 35%, var(--qd-border));
    .tab-count { background: var(--qd-gain); color: var(--qd-gain); }
    &:hover { background: var(--qd-gain-soft); }
    &.active {
      color: #fff;
      background: var(--qd-gain);
      border-color: transparent;
      box-shadow: none;
      .tab-count { background: var(--qd-surface); color: #fff; }
    }
  }

  // Signal
  &.tab-signal {
    color: var(--qd-accent);
    background: var(--qd-surface-subtle);
    border-color: var(--qd-accent);
    .tab-count { background: var(--qd-accent-fill); color: var(--qd-accent); }
    &:hover { background: var(--qd-tint); }
    &.active {
      color: var(--qd-on-primary);
      background: var(--qd-accent-fill);
      border-color: transparent;
      box-shadow: none;
      .tab-count { background: var(--qd-surface); color: #fff; }
    }
  }

  // Warning
  &.tab-warning {
    color: var(--qd-warning);
    background: var(--qd-surface-hover);
    border-color: color-mix(in srgb, var(--qd-warning) 35%, var(--qd-border));
    .tab-count { background: var(--qd-warning); color: var(--qd-warning); }
    &:hover { background: var(--qd-warning-soft); }
    &.active {
      color: #fff;
      background: var(--qd-warning);
      border-color: transparent;
      box-shadow: none;
      .tab-count { background: var(--qd-surface); color: #fff; }
    }
  }

  // Error
  &.tab-error {
    color: var(--qd-loss);
    background: var(--qd-surface-subtle);
    border-color: color-mix(in srgb, var(--qd-loss) 35%, var(--qd-border));
    .tab-count { background: var(--qd-loss); color: var(--qd-loss); }
    &:hover { background: var(--qd-loss-soft); }
    &.active {
      color: #fff;
      background: var(--qd-loss);
      border-color: transparent;
      box-shadow: none;
      .tab-count { background: var(--qd-surface); color: #fff; }
    }
  }
}

.logs-container {
  flex: 1;
  min-height: 300px;
  max-height: 500px;
  overflow-y: auto;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius-md);
  padding: 8px;
  font-family: 'Fira Code', 'Consolas', monospace;
  font-size: 12px;
  line-height: 1.7;
  background: var(--qd-surface-subtle);
}

.logs-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 200px;
  color: var(--qd-text-muted);

  p {
    margin-top: 8px;
    font-family: inherit;
  }
}

.log-entry {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  padding: 2px 4px;
  border-radius: var(--qd-radius-sm);

  &:hover {
    background: var(--qd-surface-subtle);
  }

  &.level-error {
    background: var(--qd-loss-soft);
  }

  &.level-warning {
    background: var(--qd-warning-soft);
  }

  &.level-trade {
    background: var(--qd-gain-soft);
  }
}

.log-time {
  color: var(--qd-text-muted);
  white-space: nowrap;
  font-size: 11px;
  min-width: 65px;
}

.log-level {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  min-width: 42px;
  min-height: 20px;
  padding: 0 7px;
  border: 1px solid transparent;
  border-radius: var(--qd-radius-sm);
  font-size: 11px;
  font-weight: 600;
  line-height: 18px;
  white-space: nowrap;
}

.log-level-info {
  color: var(--qd-accent);
  background: var(--qd-surface-hover);
  border-color: var(--qd-accent);
}

.log-level-trade {
  color: var(--qd-gain);
  background: var(--qd-surface-subtle);
  border-color: color-mix(in srgb, var(--qd-gain) 35%, var(--qd-border));
}

.log-level-signal {
  color: var(--qd-accent);
  background: var(--qd-surface-subtle);
  border-color: var(--qd-accent);
}

.log-level-warning {
  color: var(--qd-warning);
  background: var(--qd-surface-hover);
  border-color: var(--qd-warning);
}

.log-level-error {
  color: var(--qd-loss);
  background: var(--qd-surface-subtle);
  border-color: color-mix(in srgb, var(--qd-loss) 35%, var(--qd-border));
}

.market-data-error {
  flex: 1;
  min-width: 0;
  padding: 9px 11px;
  border: 1px solid color-mix(in srgb, var(--qd-warning) 35%, var(--qd-border));
  border-radius: var(--qd-radius-md);
  background: var(--qd-warning-soft);
}

.market-data-error-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  color: var(--qd-warning);
}

.market-data-context {
  color: var(--qd-text-muted);
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 11px;
}

.market-data-error-message {
  margin-top: 4px;
  color: inherit;
}

.market-data-error-action {
  margin-top: 5px;
  color: var(--qd-warning);
  font-size: 12px;
}

.market-data-technical {
  display: inline-block;
  margin-top: 5px;
  color: var(--qd-text-muted);
  cursor: help;
  font-size: 11px;
}

.log-message {
  flex: 1;
  word-break: break-all;
}

.theme-dark {

  .log-filter-tab {
    &.tab-trade {
      &.active {
        border-color: transparent;
        box-shadow: none
      }
    }
    &.tab-signal {
      &.active {
        border-color: transparent;
        box-shadow: none
      }
    }
    &.tab-warning {
      &.active {
        border-color: transparent;
        box-shadow: none
      }
    }
    &.tab-error {
      &.active {
        border-color: transparent;
        box-shadow: none
      }
    }
  }

  .logs-empty {

    .anticon {
      color: var(--qd-text-muted) !important;
    }

    p {
      color: var(--qd-text-muted);
    }
  }

  .log-message {
    color: var(--qd-text);
  }
}
</style>
