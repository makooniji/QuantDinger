<template>
  <section
    class="operations-workspace"
    :class="{ 'theme-dark': dark, 'is-empty': !loading && strategies.length === 0 }"
  >
    <a-alert v-if="loadError" type="warning" show-icon :message="$t('globalMarket.refreshError')" />

    <div v-if="!loading && strategies.length === 0" class="workspace-empty">
      <div class="workspace-empty__content">
        <span class="workspace-empty__icon" aria-hidden="true"><a-icon type="fund" /></span>
        <h2>{{ $t('strategyCenter.console.emptyTitle') }}</h2>
        <p>{{ $t('strategyCenter.console.emptyDescription') }}</p>
        <div class="workspace-empty__choices" :class="{ 'workspace-empty__choices--single': !marketplaceEnabled }">
          <button class="run-start-card run-start-card--primary" type="button" @click="$emit('open-workspace')">
            <span class="run-start-card__icon"><a-icon type="play-circle" /></span>
            <span class="run-start-card__copy">
              <strong>{{ $t('strategyOnboarding.useExisting') }}</strong>
              <small>{{ $t('strategyOnboarding.useExistingDescription') }}</small>
            </span>
            <a-icon type="arrow-right" class="run-start-card__arrow" />
          </button>
          <router-link v-if="marketplaceEnabled" class="run-start-card" :to="{ path: '/indicator-community', query: { asset_type: 'script_template' } }">
            <span class="run-start-card__icon"><a-icon type="shop" /></span>
            <span class="run-start-card__copy">
              <strong>{{ $t('strategyOnboarding.marketTitle') }}</strong>
              <small>{{ $t('strategyOnboarding.marketDescription') }}</small>
            </span>
            <a-icon type="arrow-right" class="run-start-card__arrow" />
          </router-link>
        </div>
        <ol class="workspace-empty__steps">
          <li><span class="workspace-empty__number" aria-hidden="true">1</span>{{ $t('trading-assistant.form.scriptSource') }}</li>
          <li><span class="workspace-empty__number" aria-hidden="true">2</span>{{ $t('trading-assistant.form.executionMode') }}</li>
          <li><span class="workspace-empty__number" aria-hidden="true">3</span>{{ $t('strategyCenter.console.runtimeStatus') }}</li>
        </ol>
      </div>
    </div>

    <template v-else>
      <aside class="strategy-master">
        <div class="master-command-bar">
          <span class="master-health" :class="{ 'is-warning': loadError }">
            <i></i>
            <span>{{ loadError ? $t('strategyCenter.console.systemDegraded') : $t('strategyCenter.console.systemHealthy') }}</span>
            <small v-if="refreshedAt">{{ formatTime(refreshedAt) }}</small>
          </span>
          <div class="master-actions">
            <a-button type="primary" size="small" icon="plus" @click="$emit('open-workspace')">{{ $t('strategyCenter.stats.createLive') }}</a-button>
            <a-button
              size="small"
              icon="reload"
              :aria-label="$t('common.refresh')"
              :title="$t('common.refresh')"
              :loading="loading"
              @click="$emit('refresh')"
            />
          </div>
        </div>
        <nav class="master-tabs" :aria-label="$t('strategyCenter.console.filterLabel')">
          <button
            v-for="tab in statusTabs"
            :key="tab.key"
            type="button"
            :class="{ active: statusTab === tab.key }"
            :aria-pressed="statusTab === tab.key"
            @click="statusTab = tab.key"
          >
            <span class="master-tab__label">{{ tab.label }}</span>
            <b class="master-tab__count">{{ tab.count }}</b>
          </button>
        </nav>
        <a-input-search
          v-model="keyword"
          allow-clear
          class="master-search"
          :placeholder="$t('strategyCenter.console.searchPlaceholder')"
        />

        <div class="master-columns">
          <span>{{ $t('strategyCenter.console.strategyAndSymbol') }}</span>
          <span>{{ $t('systemOverview.colStatus') }}</span>
          <span>{{ $t('strategyCenter.console.strategyTotalPnl') }}</span>
        </div>

        <div class="strategy-list" :class="{ 'is-loading': loading }">
          <button
            v-for="strategy in paginatedStrategies"
            :key="strategy.id"
            type="button"
            class="strategy-row"
            :class="{ selected: selectedId === strategy.id, attention: needsAttention(strategy) }"
            :aria-pressed="selectedId === strategy.id"
            @click="selectStrategy(strategy)"
          >
            <span class="row-main">
              <strong :title="strategy.strategy_name">{{ strategy.strategy_name || '-' }}</strong>
              <small>{{ strategyTargetLabel(strategy) || '-' }}<template v-if="timeframe(strategy)"> · {{ timeframe(strategy) }}</template><template v-if="liveExchangeName(strategy)"> · {{ liveExchangeName(strategy) }}</template></small>
            </span>
            <span class="row-status">
              <i :class="statusClass(strategy)"></i>{{ statusLabel(strategy) }}
              <em :class="executionMode(strategy)">{{ executionLabel(strategy) }}</em>
            </span>
            <span class="row-pnl" :class="pnlClass(strategyTotalPnl(strategy))">
              <strong>{{ formatPnl(strategyTotalPnl(strategy)) }}</strong>
              <small>{{ formatPnlPercent(strategyTotalReturn(strategy)) }}</small>
            </span>
          </button>
          <div v-if="!loading && filteredStrategies.length === 0" class="list-empty">
            <a-icon type="inbox" />
            <span>{{ $t('strategyCenter.console.noMatches') }}</span>
            <a-button v-if="statusTab !== 'all'" type="link" size="small" @click="statusTab = 'all'">
              {{ $t('systemOverview.filterAll') }}
            </a-button>
          </div>
        </div>
        <footer class="master-footer">
          <span>{{ $t('strategyCenter.console.strategyCount', { count: filteredStrategies.length }) }}</span>
          <a-pagination
            v-if="filteredStrategies.length > pageSize"
            simple
            :current="currentPage"
            :page-size="pageSize"
            :total="filteredStrategies.length"
            @change="handlePageChange"
          />
        </footer>
      </aside>

      <main v-if="selectedStrategy" class="strategy-detail">
        <header class="detail-header">
          <div>
            <div class="detail-title-line">
              <h2>{{ selectedStrategy.strategy_name || '-' }}</h2>
              <span class="detail-symbol">{{ strategyTargetLabel(selectedStrategy) }}</span>
              <span v-if="isPortfolioStrategy" class="portfolio-pill">
                <a-icon type="pie-chart" />{{ $t('strategyV2.portfolio') }}
              </span>
              <span class="status-pill" :class="statusClass(selectedStrategy)">{{ statusLabel(selectedStrategy) }}</span>
              <span class="execution-pill" :class="executionMode(selectedStrategy)">{{ executionLabel(selectedStrategy) }}</span>
              <span v-if="liveExchangeName(selectedStrategy)" class="exchange-pill">
                <a-icon type="bank" />{{ liveExchangeName(selectedStrategy) }}
              </span>
            </div>
            <p>
              <span>{{ $t('strategyCenter.console.startedAt') }} · {{ formatTime(health(selectedStrategy).started_at || selectedStrategy.started_at || selectedStrategy.created_at) }}</span>
              <span>{{ $t('liveMonitor.heartbeat') }} · {{ formatTime(lastActivity(selectedStrategy)) }}</span>
            </p>
          </div>
          <div :key="selectedStrategy.id" class="detail-actions">
            <a-button
              v-if="!isRunning(selectedStrategy) && !isStopping(selectedStrategy)"
              type="primary"
              icon="caret-right"
              :loading="controlLoadingId === selectedStrategy.id"
              @click="$emit('start', selectedStrategy)"
            >{{ $t('trading-assistant.startStrategy') }}</a-button>
            <a-popconfirm
              v-if="hasRetainedVirtualPosition"
              :title="$t('strategyCenter.console.settleVirtualPositionsConfirm')"
              :ok-text="$t('strategyCenter.console.settleVirtualPositions')"
              :cancel-text="$t('common.cancel')"
              :overlay-class-name="popconfirmClass"
              ok-type="danger"
              @confirm="$emit('stop', selectedStrategy, { closePositions: true })"
            >
              <a-button icon="stop" type="danger" ghost :loading="controlLoadingId === selectedStrategy.id">
                {{ $t('strategyCenter.console.settleVirtualPositions') }}
              </a-button>
            </a-popconfirm>
            <a-button v-if="isStopping(selectedStrategy)" disabled loading>{{ $t('liveMonitor.stopping') }}</a-button>
            <div v-else-if="isRunning(selectedStrategy)" class="pause-actions">
              <a-popconfirm
                :title="$t('strategyCenter.console.pauseConfirm')"
                :ok-text="$t('strategyCenter.console.pauseOnly')"
                :cancel-text="$t('common.cancel')"
                :overlay-class-name="popconfirmClass"
                @confirm="$emit('stop', selectedStrategy, { closePositions: false })"
              >
                <a-button icon="pause" :loading="controlLoadingId === selectedStrategy.id">
                  {{ $t('strategyCenter.console.pauseOnly') }}
                </a-button>
              </a-popconfirm>
              <a-popconfirm
                :title="isLiveFinancial ? $t('strategyCenter.console.stopAndCloseConfirm') : $t('strategyCenter.console.confirmVirtualSettlement')"
                :ok-text="$t('strategyCenter.console.stopAndClose')"
                :cancel-text="$t('common.cancel')"
                :overlay-class-name="popconfirmClass"
                ok-type="danger"
                @confirm="$emit('stop', selectedStrategy, { closePositions: true })"
              >
                <a-button icon="stop" type="danger" ghost :loading="controlLoadingId === selectedStrategy.id">
                  {{ $t('strategyCenter.console.stopAndClose') }}
                </a-button>
              </a-popconfirm>
            </div>
            <a-button icon="edit" :disabled="isRunning(selectedStrategy) || isStopping(selectedStrategy)" @click="$emit('edit', selectedStrategy)">{{ $t('trading-assistant.editStrategy') }}</a-button>
            <a-button
              class="delete-strategy-button"
              icon="delete"
              aria-haspopup="dialog"
              :disabled="!canDeleteStrategy"
              :loading="controlLoadingId === selectedStrategy.id"
              @click="deleteTargetId = selectedStrategy.id"
            >{{ $t('trading-assistant.deleteStrategy') }}</a-button>
          </div>
          <div class="runtime-status-bar" :aria-label="$t('strategyCenter.console.runtimeStatus')">
            <span>
              {{ $t('liveMonitor.health') }}
              <strong :class="healthClass(selectedStrategy)">{{ healthLabel(selectedStrategy) }}</strong>
            </span>
            <span>
              {{ $t('strategyCenter.console.latency') }}
              <strong>{{ runtimeLatency(selectedStrategy) }} ms</strong>
            </span>
            <span>
              {{ pendingWorkLabel(selectedStrategy) }}
              <strong>{{ health(selectedStrategy).pending_orders || 0 }}</strong>
            </span>
            <span v-if="needsAttention(selectedStrategy)" class="runtime-attention-reason">
              <a-icon type="info-circle" />
              {{ attentionReasonLabel(selectedStrategy) }}
            </span>
            <span v-else-if="stoppedReasonLabel(selectedStrategy)" class="runtime-stop-reason">
              <a-icon type="stop" />
              {{ stoppedReasonLabel(selectedStrategy) }}
            </span>
          </div>
        </header>

        <section class="metric-section financial-metrics">
          <div class="metric-section-head">
            <h3>
              <a-icon type="wallet" aria-hidden="true" />{{ $t('strategyCenter.console.financialOverview') }}
              <span class="metric-unit">{{ financialMetricSuffix }}</span>
            </h3>
            <span>{{ financialMetricContext }}</span>
          </div>
          <div class="financial-strip">
            <div>
              <span>{{ $t('strategyCenter.console.strategyCapital') }}</span>
              <strong>{{ formatLiveMoney(performanceSummary.capital) }}</strong>
            </div>
            <div class="primary-financial-card">
              <span>{{ $t('strategyCenter.console.currentEquity') }}</span>
              <strong>{{ formatLiveMoney(performanceSummary.latestEquity) }}</strong>
            </div>
            <div>
              <span>{{ $t('strategyCenter.console.cumulativeNetPnl') }}</span>
              <strong :class="hasFinancialLedger ? pnlClass(performanceSummary.netPnl) : ''">{{ formatLiveMoney(performanceSummary.netPnl, true) }}</strong>
            </div>
            <div>
              <span :title="$t('strategyCenter.console.currentExposureHint')">{{ $t('strategyCenter.console.currentExposure') }}</span>
              <strong>{{ formatLiveMoney(performanceSummary.grossExposure) }}</strong>
            </div>
            <div v-if="isPortfolioStrategy">
              <span>{{ $t('strategyCenter.console.currentPositions') }}</span>
              <strong>{{ positionSummary.count }}</strong>
              <small>{{ $t('strategyV2.portfolio') }}</small>
            </div>
            <div v-else>
              <span>{{ $t('strategyCenter.console.leverage') }}</span>
              <strong>{{ leverageDisplay }}</strong>
              <small v-if="isLiveFinancial">{{ leverageMarketLabel }}</small>
            </div>
          </div>
        </section>

        <section class="metric-section performance-metrics">
          <div class="metric-section-head">
            <h3><a-icon type="line-chart" aria-hidden="true" />{{ $t('strategyCenter.console.performanceOverview') }}</h3>
            <span>{{ $t('strategyCenter.console.realtimeData') }}</span>
          </div>
          <div class="performance-strip">
            <div>
              <span>{{ $t('strategyCenter.console.todayPnl') }}</span>
              <strong :class="hasFinancialLedger ? pnlClass(strategyPnl(selectedStrategy)) : ''">{{ formatLivePnl(strategyPnl(selectedStrategy)) }}</strong>
              <small
                v-if="hasFinancialLedger && selectedStrategy.today_pnl_estimated"
                :title="$t('strategyCenter.console.todayPnlEstimatedHint')"
              >{{ $t('strategyCenter.console.todayPnlEstimated') }}</small>
            </div>
            <div>
              <span>{{ $t('trading-assistant.performance.totalReturn') }}</span>
              <strong :class="hasFinancialLedger ? pnlClass(performanceSummary.totalReturn) : ''">{{ formatLivePercent(performanceSummary.totalReturn) }}</strong>
            </div>
            <div>
              <span>{{ $t('trading-assistant.performance.maxDrawdown') }}</span>
              <strong class="drawdown-value">{{ formatLivePercent(Math.abs(performanceSummary.maxDrawdown), false) }}</strong>
            </div>
            <div>
              <span>{{ $t('trading-assistant.performance.winRate') }}</span>
              <strong>{{ performanceSummary.completedTrades > 0 ? formatLivePercent(performanceSummary.winRate, false) : '—' }}</strong>
              <small v-if="hasFinancialLedger && performanceSummary.completedTrades">
                {{ $t('strategyCenter.console.winRateSample', { wins: performanceSummary.wins, total: performanceSummary.completedTrades }) }}
              </small>
            </div>
            <div>
              <span>{{ $t('strategyCenter.console.completedTrades') }}</span>
              <strong>{{ hasFinancialLedger && performanceSummary.completedTrades != null ? performanceSummary.completedTrades : '—' }}</strong>
            </div>
          </div>
        </section>

        <a-tabs v-model="detailTab" class="runtime-tabs" :animated="false">
          <a-tab-pane v-if="isGridStrategy" key="grid-orders" :tab="gridOrdersTabLabel">
            <grid-resting-orders
              v-if="detailTab === 'grid-orders'"
              :strategy-id="Number(selectedStrategy.id)"
              :is-dark="dark"
            />
          </a-tab-pane>
          <a-tab-pane key="overview" :tab="$t('strategyCenter.tabs.overview')">
            <section class="positions-panel panel-section overview-positions-panel">
              <div class="section-head">
                <h3><a-icon type="container" aria-hidden="true" />{{ $t('strategyCenter.console.currentPositions') }}</h3>
                <span>{{ $t('strategyCenter.console.realtimeData') }}</span>
              </div>
              <position-records
                v-if="detailTab === 'overview'"
                compact
                :strategy-id="Number(selectedStrategy.id)"
                :execution-mode="executionMode(selectedStrategy)"
                :market-type="tradingConfig(selectedStrategy).market_type || 'swap'"
                :leverage="tradingConfig(selectedStrategy).leverage || 1"
                :portfolio="isPortfolioStrategy"
                :is-dark="dark"
                @summary-change="positionSummary = $event"
                @ownership-reconciled="$emit('ownership-reconciled')"
              />
            </section>
            <section class="equity-panel panel-section overview-equity-panel">
              <div class="section-head">
                <h3><a-icon type="area-chart" aria-hidden="true" />{{ $t('strategyCenter.console.equityCurve') }}</h3>
                <span>{{ $t('strategyCenter.console.realtimeData') }}</span>
              </div>
              <div v-show="hasEquitySeries" ref="equityChart" class="equity-chart"></div>
              <div v-if="!detailLoading && !hasEquitySeries" class="section-empty">
                <a-icon type="line-chart" />
                <span>{{ $t('strategyCenter.console.noEquityData') }}</span>
              </div>
            </section>
          </a-tab-pane>
          <a-tab-pane key="trades" :tab="$t('trading-assistant.tabs.tradingRecords')">
            <trading-records
              v-if="detailTab === 'trades'"
              :strategy-id="Number(selectedStrategy.id)"
              :is-dark="dark"
              :bot-type="selectedStrategy.bot_type || ''"
              :portfolio="isPortfolioStrategy"
            />
          </a-tab-pane>
          <a-tab-pane v-if="aiDecisionFilterEnabled" key="ai-decisions" :tab="$t('aiDecisionFilter.tab')">
            <ai-decision-records
              v-if="detailTab === 'ai-decisions'"
              :strategy-id="Number(selectedStrategy.id)"
              :is-dark="dark"
            />
          </a-tab-pane>
          <a-tab-pane key="logs" :tab="$t('trading-assistant.tabs.logs')">
            <strategy-logs v-if="detailTab === 'logs'" :strategy-id="Number(selectedStrategy.id)" :is-dark="dark" />
          </a-tab-pane>
        </a-tabs>
      </main>

      <main v-else class="strategy-detail detail-empty">
        <a-spin v-if="loading && !strategies.length" />
        <span v-else>{{ $t(filteredStrategies.length ? 'trading-assistant.selectStrategy' : 'strategyCenter.console.noMatches') }}</span>
      </main>
    </template>
    <a-modal
      v-if="selectedStrategy"
      centered
      :width="424"
      :visible="deleteDialogOpen"
      :wrap-class-name="dark ? 'run-delete-dialog run-delete-dialog--dark qd-ui' : 'run-delete-dialog qd-ui'"
      transition-name="fade"
      ok-type="danger"
      :ok-text="$t('trading-assistant.deleteStrategy')"
      :cancel-text="$t('common.cancel')"
      @cancel="deleteTargetId = null"
      @ok="confirmDelete"
    >
      <span slot="title" class="run-delete-heading">
        <span class="run-delete-icon" aria-hidden="true"><a-icon type="delete" /></span>
        {{ $t('trading-assistant.deleteStrategy') }}
      </span>
      <p>{{ $t('trading-assistant.messages.deleteConfirm') }}</p>
      <div class="run-delete-target">
        <strong>{{ selectedStrategy.strategy_name || '-' }}</strong>
        <span>{{ [strategyTargetLabel(selectedStrategy), timeframe(selectedStrategy), executionLabel(selectedStrategy), liveExchangeName(selectedStrategy)].filter(Boolean).join(' · ') }}</span>
      </div>
    </a-modal>
    <strategy-review-assistant
      v-if="selectedStrategy"
      :strategy-id="Number(selectedStrategy.id)"
      :strategies="strategies"
      :is-dark="dark"
      @select-strategy="selectById"
    />
  </section>
</template>

<script>
import * as echarts from 'echarts'
import { getStrategyEquityCurve, getStrategyTrades } from '@/api/strategy'
import PositionRecords from './PositionRecords.vue'
import TradingRecords from './TradingRecords.vue'
import StrategyReviewAssistant from './StrategyReviewAssistant.vue'
import StrategyLogs from './StrategyLogs.vue'
import GridRestingOrders from './GridRestingOrders.vue'
import AiDecisionRecords from './AiDecisionRecords.vue'
import { getExchangeDisplayName } from '@/utils/exchangeCredential'
import {
  normalizeTimestampMilliseconds,
  strategyCapital,
  strategyExchangeId,
  strategyExecutionMode,
  strategyIsStopping,
  strategyLeverage,
  strategyLastActivity,
  strategyQuoteCurrency,
  strategySymbol,
  strategyTradingConfig,
  summarizeStrategyPerformance
} from '@/utils/strategyRuntime'

export default {
  name: 'LiveOperationsTable',
  components: { PositionRecords, TradingRecords, StrategyReviewAssistant, StrategyLogs, GridRestingOrders, AiDecisionRecords },
  props: {
    strategies: { type: Array, default: () => [] },
    loading: { type: Boolean, default: false },
    loadError: { type: Boolean, default: false },
    refreshedAt: { type: [Date, String, Number], default: '' },
    dark: { type: Boolean, default: false },
    initialStrategyId: { type: Number, default: 0 },
    controlLoadingId: { type: [Number, String], default: null },
    pendingStopIds: { type: Array, default: () => [] }
  },
  data () {
    return {
      selectedId: null,
      deleteTargetId: null,
      detailTab: 'overview',
      statusTab: 'all',
      keyword: '',
      currentPage: 1,
      pageSize: 10,
      curve: [],
      tradeStats: null,
      detailLoading: false,
      chart: null,
      detailRequestId: 0,
      positionSummary: { count: 0, cost: 0, marketValue: 0, unrealizedPnl: 0 }
    }
  },
  computed: {
    marketplaceEnabled () {
      return this.$store.state.features.config.marketplace_enabled !== false
    },
    canDeleteStrategy () {
      const strategy = this.selectedStrategy
      return Boolean(strategy && strategy.id && !this.controlLoadingId && !this.isRunning(strategy) && !this.isStopping(strategy))
    },
    deleteDialogOpen () {
      return this.canDeleteStrategy && this.deleteTargetId === this.selectedStrategy.id
    },
    popconfirmClass () {
      return this.dark
        ? 'live-operation-popconfirm live-operation-popconfirm--dark qd-ui'
        : 'live-operation-popconfirm qd-ui'
    },
    selectedStrategy () {
      return this.paginatedStrategies.find(item => item.id === this.selectedId) || null
    },
    isGridStrategy () {
      const strategy = this.selectedStrategy || {}
      const config = strategyTradingConfig(strategy)
      const manifest = config.strategy_manifest && typeof config.strategy_manifest === 'object' ? config.strategy_manifest : {}
      const metadata = manifest.metadata && typeof manifest.metadata === 'object' ? manifest.metadata : {}
      const declaredFamily = String(metadata.strategy_family || '').toLowerCase().replace(/-/g, '_')
      if (declaredFamily && !['robot', 'grid'].includes(declaredFamily)) return false
      const type = String(strategy.resolved_bot_type || strategy.bot_type || config.bot_type || config.executor_type || '').toLowerCase().replace(/-/g, '_')
      const template = String(strategy.template_key || config.template_key || '').toLowerCase()
      const params = config.bot_params && typeof config.bot_params === 'object' ? config.bot_params : {}
      const parameterKeys = Object.keys(params).map(key => String(key).toLowerCase().replace(/_/g, ''))
      const hasGridParameters = ['gridcount', 'lowerprice', 'upperprice'].every(key => parameterKeys.includes(key))
      const triggerMode = String(this.health(strategy).trigger_mode || '').toLowerCase()
      return type === 'grid' || hasGridParameters || template.includes('robot_v2_grid') || triggerMode === 'exchange_resting_orders'
    },
    isPortfolioStrategy () {
      return this.isPortfolio(this.selectedStrategy)
    },
    gridOrdersTabLabel () {
      return this.$t(this.executionMode(this.selectedStrategy || {}) === 'signal'
        ? 'strategyCenter.gridOrders.tabVirtual'
        : 'strategyCenter.gridOrders.tab')
    },
    aiDecisionFilterEnabled () {
      return Boolean(strategyTradingConfig(this.selectedStrategy || {}).ai_decision_filter)
    },
    runningStrategies () {
      return this.strategies.filter(this.isRunning)
    },
    attentionStrategies () {
      return this.strategies.filter(this.needsAttention)
    },
    statusTabs () {
      return [
        { key: 'running', label: this.$t('systemOverview.filterRunning'), count: this.runningStrategies.length },
        { key: 'attention', label: this.$t('liveMonitor.attention'), count: this.attentionStrategies.length },
        { key: 'all', label: this.$t('systemOverview.filterAll'), count: this.strategies.length }
      ]
    },
    filteredStrategies () {
      const source = this.statusTab === 'attention'
        ? this.attentionStrategies
        : this.statusTab === 'running' ? this.runningStrategies : this.strategies
      const term = this.keyword.trim().toLowerCase()
      return source.filter(item => !term || [item.strategy_name, item.id, this.symbol(item), this.strategyTargetLabel(item)].join(' ').toLowerCase().includes(term))
    },
    paginatedStrategies () {
      const start = (this.currentPage - 1) * this.pageSize
      return this.filteredStrategies.slice(start, start + this.pageSize)
    },
    hasEquitySeries () {
      return this.curve.filter(item => Number.isFinite(Number(item && (item.equity != null ? item.equity : item.value)))).length >= 2
    },
    performanceSummary () {
      return {
        ...summarizeStrategyPerformance({
          strategy: this.selectedStrategy,
          curve: this.curve
        }),
        ...(this.tradeStats || { completedTrades: null, wins: null, winRate: null }),
        grossExposure: Number(this.health(this.selectedStrategy).gross_exposure || 0)
      }
    },
    isLiveFinancial () {
      return this.selectedStrategy && this.executionMode(this.selectedStrategy) === 'live'
    },
    hasFinancialLedger () {
      return this.selectedStrategy && ['live', 'signal'].includes(this.executionMode(this.selectedStrategy))
    },
    hasRetainedVirtualPosition () {
      return Boolean(
        this.selectedStrategy &&
        !this.isRunning(this.selectedStrategy) &&
        !this.isStopping(this.selectedStrategy) &&
        this.executionMode(this.selectedStrategy) === 'signal' &&
        Math.abs(this.performanceSummary.grossExposure) > 1e-8
      )
    },
    financialCurrency () {
      return strategyQuoteCurrency(this.selectedStrategy)
    },
    financialMetricContext () {
      return this.isLiveFinancial
        ? this.$t('strategyCenter.console.netPnlBasis')
        : this.$t('strategyCenter.console.virtualAccountBasis')
    },
    financialMetricSuffix () {
      return this.isLiveFinancial
        ? this.financialCurrency
        : this.$t('strategyCenter.console.virtualAccount')
    },
    leverageDisplay () {
      if (!this.hasFinancialLedger) return '—'
      return `${strategyLeverage(this.selectedStrategy).toLocaleString(undefined, { maximumFractionDigits: 2 })}×`
    },
    leverageMarketLabel () {
      const marketType = String(this.tradingConfig(this.selectedStrategy).market_type || this.selectedStrategy.market_type || '').toLowerCase()
      return marketType === 'spot'
        ? this.$t('strategyCenter.console.spotMarket')
        : this.$t('strategyCenter.console.swapMarket')
    }
  },
  watch: {
    deleteDialogOpen (open) {
      if (!open) this.deleteTargetId = null
    },
    strategies: {
      immediate: true,
      handler (list, previous) {
        if (!Array.isArray(list) || !list.length) {
          this.clearSelection()
          return
        }
        this.clampCurrentPage()
        if (!previous?.length && !this.keyword && this.statusTab === 'all') {
          const preferred = this.initialStrategyId && list.find(item => Number(item.id) === Number(this.initialStrategyId))
          this.selectStrategy(preferred || list.find(item => this.isRunning(item)) || list[0])
        }
      }
    },
    initialStrategyId (id) {
      if (id) this.selectById(id)
    },
    selectedStrategy (strategy) {
      if (!strategy && this.selectedId != null) this.clearSelection()
    },
    refreshedAt () {
      if (this.selectedId) this.loadDetails(this.selectedId, { background: true })
    },
    statusTab () {
      this.handlePageChange(1)
    },
    keyword () {
      this.handlePageChange(1)
    },
    dark () {
      this.$nextTick(this.renderChart)
    },
    detailTab (value) {
      if (value === 'overview') this.$nextTick(this.renderChart)
    }
  },
  mounted () {
    window.addEventListener('resize', this.resizeChart)
  },
  deactivated () {
    this.deleteTargetId = null
  },
  beforeDestroy () {
    this.detailRequestId++
    window.removeEventListener('resize', this.resizeChart)
    if (this.chart) this.chart.dispose()
  },
  methods: {
    confirmDelete () {
      if (!this.deleteDialogOpen) return
      this.deleteTargetId = null
      this.$emit('delete', this.selectedStrategy)
    },
    clampCurrentPage () {
      const lastPage = Math.max(1, Math.ceil(this.filteredStrategies.length / this.pageSize))
      this.currentPage = Math.min(this.currentPage, lastPage)
    },
    handlePageChange (page) {
      this.currentPage = Number(page) || 1
      const list = this.$el && this.$el.querySelector('.strategy-list')
      if (list) list.scrollTop = 0
    },
    clearSelection () {
      this.selectedId = null
      this.detailRequestId++
      this.detailLoading = false
      this.curve = []
      this.tradeStats = null
      if (this.chart) this.chart.dispose()
      this.chart = null
    },
    selectById (id) {
      const strategy = this.strategies.find(item => Number(item.id) === Number(id))
      if (!strategy) return
      if (!this.filteredStrategies.includes(strategy)) {
        this.keyword = ''
        this.statusTab = 'all'
        this.$nextTick(() => this.selectById(id))
        return
      }
      this.selectStrategy(strategy)
    },
    selectStrategy (strategy) {
      if (!strategy || !strategy.id) return
      const index = this.filteredStrategies.findIndex(item => Number(item.id) === Number(strategy.id))
      if (index < 0) return
      this.currentPage = Math.floor(index / this.pageSize) + 1
      this.selectedId = strategy.id
      this.detailTab = 'overview'
      this.positionSummary = { count: 0, cost: 0, marketValue: 0, unrealizedPnl: 0 }
      this.loadDetails(strategy.id)
    },
    async loadDetails (id, { background = false } = {}) {
      if (background && this.detailLoading) return
      const requestId = ++this.detailRequestId
      this.detailLoading = true
      if (!background) {
        this.curve = []
        this.tradeStats = null
      }
      try {
        const isCurrent = () => requestId === this.detailRequestId && id === this.selectedId
        await Promise.all([
          getStrategyEquityCurve(id).then(res => {
            if (isCurrent() && res && res.code === 1 && Array.isArray(res.data)) this.curve = res.data
          }).catch(() => null),
          getStrategyTrades(id, this.$i18n && this.$i18n.locale, { page: 1, page_size: 1 }).then(res => {
            if (!isCurrent()) return
            const stats = res && res.code === 1 && res.data && res.data.trade_stats
            const completedTrades = stats && stats.completed_trades
            const wins = stats && stats.wins
            this.tradeStats = Number.isInteger(completedTrades) && Number.isInteger(wins) && wins >= 0 && wins <= completedTrades
              ? { completedTrades, wins, winRate: completedTrades ? wins / completedTrades : 0 }
              : null
          }).catch(() => {
            if (isCurrent()) this.tradeStats = null
          })
        ])
      } finally {
        if (requestId === this.detailRequestId) {
          this.detailLoading = false
          this.$nextTick(this.renderChart)
        }
      }
    },
    renderChart () {
      const el = this.$refs.equityChart
      if (this.chart && this.chart.getDom() !== el) {
        this.chart.dispose()
        this.chart = null
      }
      if (!el || !this.hasEquitySeries) {
        if (this.chart) this.chart.clear()
        return
      }
      if (!this.chart) this.chart = echarts.init(el, null, { renderer: 'canvas' })
      const styles = getComputedStyle(el)
      const textColor = styles.getPropertyValue('--sc-muted').trim()
      const lineColor = styles.getPropertyValue('--primary-color').trim() || '#1890ff'
      const divider = styles.getPropertyValue('--sc-border').trim()
      this.chart.setOption({
        animation: false,
        grid: { left: 14, right: 38, top: 20, bottom: 16, containLabel: true },
        tooltip: { trigger: 'axis', confine: true, backgroundColor: styles.getPropertyValue('--sc-surface').trim(), borderColor: divider, textStyle: { color: styles.getPropertyValue('--sc-text').trim() } },
        xAxis: { type: 'category', boundaryGap: false, data: this.curve.map(item => this.shortTime(item.timestamp || item.time || item.created_at)), axisLine: { lineStyle: { color: divider } }, axisLabel: { color: textColor, hideOverlap: true }, axisTick: { show: false } },
        yAxis: { type: 'value', scale: true, splitNumber: 4, axisLabel: { color: textColor }, splitLine: { lineStyle: { color: divider, type: 'dashed' } } },
        series: [{ type: 'line', data: this.curve.map(item => Number(item.equity || item.value || 0)), symbol: 'none', smooth: 0.22, lineStyle: { width: 2, color: lineColor }, itemStyle: { color: lineColor }, areaStyle: { color: lineColor, opacity: 0.06 } }]
      }, true)
      this.chart.resize()
    },
    resizeChart () { if (this.chart) this.chart.resize() },
    isRunning (strategy) { return String(strategy && strategy.status || '').toLowerCase() === 'running' },
    isStopping (strategy) {
      return strategyIsStopping(strategy) || this.pendingStopIds.includes(Number(strategy && strategy.id))
    },
    executionMode (strategy) { return strategyExecutionMode(strategy) },
    pendingWorkLabel (strategy) {
      return this.executionMode(strategy) === 'live'
        ? this.$t('liveMonitor.pendingOrders')
        : this.$t('strategyCenter.console.pendingSignals')
    },
    liveExchangeName (strategy) {
      if (this.executionMode(strategy) !== 'live') return ''
      const exchangeId = strategyExchangeId(strategy)
      return exchangeId ? getExchangeDisplayName(exchangeId) : ''
    },
    tradingConfig (strategy) { return strategyTradingConfig(strategy) },
    strategyManifest (strategy) {
      const config = this.tradingConfig(strategy || {})
      const raw = config.strategy_manifest || config.strategyManifest || (strategy && strategy.strategy_manifest) || {}
      return this.parseObject(raw)
    },
    parseObject (value) {
      if (value && typeof value === 'object') return value
      if (typeof value !== 'string' || !value.trim()) return {}
      try {
        const parsed = JSON.parse(value)
        return parsed && typeof parsed === 'object' ? parsed : {}
      } catch (_) {
        return {}
      }
    },
    isPortfolio (strategy) {
      if (!strategy) return false
      const manifest = this.strategyManifest(strategy)
      const config = this.tradingConfig(strategy)
      const strategyType = String(manifest.strategyType || manifest.strategy_type || config.strategy_type || strategy.strategy_type || '').toLowerCase()
      const rawSymbol = String(this.symbol(strategy) || '').toLowerCase()
      return strategyType === 'portfolio' || rawSymbol.startsWith('basket:') || rawSymbol.startsWith('universe:')
    },
    strategyTargetLabel (strategy) {
      if (!strategy) return ''
      const manifest = this.strategyManifest(strategy)
      const universe = this.parseObject(manifest.universe)
      if (universe.reference) return this.$t('strategyV2.dynamicUniverse', { reference: universe.reference })
      const instruments = Array.isArray(universe.instruments) ? universe.instruments : []
      if (instruments.length === 1) return String(instruments[0].symbol || this.symbol(strategy) || '')
      if (instruments.length > 1) return this.$t('strategyV2.symbolCount', { count: instruments.length })
      const rawSymbol = String(this.symbol(strategy) || '')
      return this.isPortfolio(strategy) ? rawSymbol.replace(/^(basket|universe):/i, '') : rawSymbol
    },
    executionLabel (strategy) { return this.executionMode(strategy) === 'live' ? this.$t('systemOverview.live') : this.$t('systemOverview.signal') },
    symbol (strategy) { return strategySymbol(strategy) },
    timeframe (strategy) {
      return String(strategyTradingConfig(strategy).timeframe || strategy.timeframe || '')
    },
    health (strategy) { return strategy && strategy.runtime_health || {} },
    healthState (strategy) {
      if (this.isStopping(strategy)) return 'stopping'
      if (!this.isRunning(strategy)) return 'inactive'
      const health = this.health(strategy)
      if (health.position_drift_blocked || Number(health.position_drift_count || 0) > 0) return 'degraded'
      return String(health.health || (this.isRunning(strategy) ? 'unknown' : 'inactive')).toLowerCase()
    },
    healthLabel (strategy) { return this.$t(`liveMonitor.${this.healthState(strategy)}`) },
    healthClass (strategy) { return `health-${this.healthState(strategy)}` },
    needsAttention (strategy) {
      if (!this.isRunning(strategy)) return false
      const health = this.health(strategy)
      if (typeof health.needs_attention === 'boolean') return health.needs_attention
      return ['degraded', 'stale', 'offline'].includes(this.healthState(strategy)) ||
        Number(health.failed_orders || 0) > 0 ||
        Boolean(health.position_drift_blocked) ||
        Number(health.position_drift_count || 0) > 0
    },
    attentionReasonLabel (strategy) {
      const health = this.health(strategy)
      const reasons = Array.isArray(health.attention_reasons) ? health.attention_reasons : []
      const reason = String(reasons[0] || health.last_error || '').trim().toLowerCase()
      const reasonKeys = {
        recent_order_failure: 'recentOrderFailure',
        position_drift: 'positionDrift',
        runtime_stale: 'runtimeStale',
        runtime_offline: 'runtimeOffline',
        runtime_unknown: 'runtimeUnknown',
        live_price_stale: 'priceUnavailable',
        live_price_unavailable: 'priceUnavailable',
        market_data_unavailable: 'priceUnavailable'
      }
      const suffix = reasonKeys[reason] || 'generic'
      return this.$t(`strategyCenter.console.healthReason.${suffix}`)
    },
    stoppedReasonLabel (strategy) {
      if (this.isRunning(strategy)) return ''
      const raw = String(this.health(strategy).stop_reason || '').trim().toLowerCase()
      if (!raw) return ''
      let suffix = ''
      if (raw.includes('liquidation')) suffix = 'liquidation'
      else if (raw.includes('exchange_adl') || /\badl\b/.test(raw)) suffix = 'adl'
      else if (raw.includes('equity_take_profit')) suffix = 'equityTakeProfit'
      else if (raw.includes('equity_stop_loss') || raw.includes('equity risk stopped')) suffix = 'equityStopLoss'
      else if (raw.includes('risk') || raw.includes('auto-stopped')) suffix = 'riskProtection'
      return suffix ? this.$t(`strategyCenter.console.stopReason.${suffix}`) : ''
    },
    statusClass (strategy) {
      if (this.isStopping(strategy)) return 'starting'
      if (this.needsAttention(strategy)) return 'warning'
      if (this.healthState(strategy) === 'starting') return 'starting'
      return this.isRunning(strategy) ? 'running' : 'stopped'
    },
    statusLabel (strategy) {
      if (this.isStopping(strategy)) return this.$t('liveMonitor.stopping')
      if (this.needsAttention(strategy) || this.healthState(strategy) === 'starting') return this.healthLabel(strategy)
      return this.isRunning(strategy) ? this.$t('systemOverview.running') : this.$t('systemOverview.stopped')
    },
    strategyPnl (strategy) {
      if (!strategy || strategy.today_pnl == null || strategy.today_pnl === '') return null
      const value = Number(strategy.today_pnl)
      return Number.isFinite(value) ? value : null
    },
    strategyTotalPnl (strategy) {
      if (!strategy || strategy.total_pnl == null || strategy.total_pnl === '') return null
      const value = Number(strategy.total_pnl)
      return Number.isFinite(value) ? value : null
    },
    strategyTotalReturn (strategy) {
      const pnl = this.strategyTotalPnl(strategy)
      const capital = strategyCapital(strategy)
      return pnl == null || !Number.isFinite(capital) || capital <= 0 ? null : pnl / capital
    },
    lastActivity (strategy) {
      return this.health(strategy).last_heartbeat_at || strategyLastActivity(strategy)
    },
    pnlClass (value) { const number = Number(value || 0); return number > 0 ? 'profit' : number < 0 ? 'loss' : '' },
    formatPnl (value) {
      if (value == null || value === '' || !Number.isFinite(Number(value))) return '—'
      const number = Number(value)
      return `${number > 0 ? '+' : ''}${number.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
    },
    formatPnlPercent (value) {
      if (value == null || value === '' || !Number.isFinite(Number(value))) return '—'
      const number = Number(value) * 100
      return `${number > 0 ? '+' : ''}${number.toFixed(2)}%`
    },
    formatPercent (value, signed = true) { const number = Number(value || 0) * 100; return `${signed && number > 0 ? '+' : ''}${number.toFixed(2)}%` },
    formatLiveMoney (value, signed = false) {
      if (!this.hasFinancialLedger) return '—'
      const number = Number(value || 0)
      return `${signed && number > 0 ? '+' : ''}${number.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
    },
    formatLivePnl (value) { return this.hasFinancialLedger ? this.formatPnl(value) : '—' },
    formatLivePercent (value, signed = true) { return this.hasFinancialLedger ? this.formatPercent(value, signed) : '—' },
    runtimeLatency (strategy) {
      const health = this.health(strategy)
      const value = health.latency_ms ?? health.loop_latency_ms
      return value == null || value === '' || !Number.isFinite(Number(value)) ? '-' : Number(value)
    },
    formatTime (value) {
      if (!value) return '-'
      const numeric = typeof value === 'number' || /^\d+(?:\.\d+)?$/.test(String(value).trim()) ? Number(value) : null
      const normalized = numeric != null && Number.isFinite(numeric) && numeric < 100000000000 ? numeric * 1000 : value
      const date = new Date(normalized)
      return Number.isNaN(date.getTime()) ? '-' : date.toLocaleString()
    },
    shortTime (value) { if (!value) return ''; const date = new Date(normalizeTimestampMilliseconds(value)); return Number.isNaN(date.getTime()) ? '' : date.toLocaleString(undefined, { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }) }
  }
}
</script>

<style lang="less" scoped>
.operations-workspace {
  display: grid;
  grid-template-columns: 330px minmax(0, 1fr);
  min-height: 720px;
  border: 1px solid var(--qd-border);
  background: var(--qd-surface);
  color: var(--qd-text);
  font-family: inherit;
  font-size: 14px;
  line-height: 1.5;
  -webkit-font-smoothing: antialiased;
}
.strategy-master { display: flex; flex-direction: column; min-width: 0; border-right: 1px solid var(--qd-border); background: var(--qd-surface-subtle); }
.master-command-bar { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 10px; }
.master-health { display: flex; align-items: center; min-width: 0; gap: 6px; color: var(--qd-gain); font-size: 11px; font-weight: 600; white-space: nowrap; }
.master-health i { flex: 0 0 auto; width: 6px; height: 6px; border-radius: 50%; background: var(--qd-gain); box-shadow: none; }
.master-health small { overflow: hidden; color: var(--qd-text-muted); font-size: 11px; font-weight: 400; text-overflow: ellipsis; }
.master-health.is-warning { color: var(--qd-warning); }
.master-health.is-warning i { background: var(--qd-warning); box-shadow: none; }
.master-actions { display: flex; align-items: center; flex: 0 0 auto; gap: 5px; }
.master-actions ::v-deep .ant-btn { display: inline-flex; align-items: center; justify-content: center; height: 28px; padding: 0 8px; border-radius: var(--qd-radius-md); font-size: 11px; line-height: 1; }
.master-actions ::v-deep .ant-btn > .anticon { display: inline-flex; align-items: center; justify-content: center; line-height: 1; }
.master-actions ::v-deep .ant-btn:last-child { width: 28px; padding: 0; }
.master-tabs { display: grid; grid-template-columns: repeat(3, 1fr); padding: 14px 14px 0; border-bottom: 1px solid var(--qd-border); }
.master-tabs button { position: relative; display: flex; justify-content: center; gap: 6px; padding: 11px 4px 13px; border: 0; background: transparent; color: var(--qd-text-secondary); font-size: 14px; font-weight: 500; cursor: pointer; }
.master-tabs button::after { content: ''; position: absolute; left: 18%; right: 18%; bottom: -1px; height: 2px; background: transparent; }
.master-tabs button.active { color: var(--qd-warning); font-weight: 600; }
.master-tabs button.active::after { background: var(--qd-warning); }
.master-tabs b { min-width: 19px; padding: 0 5px; border-radius: var(--qd-radius); background: var(--qd-surface-hover); color: var(--qd-text-secondary); font-size: 12px; font-weight: 600; font-variant-numeric: tabular-nums; }
.master-search { padding: 14px; }
.master-columns { display: grid; grid-template-columns: 1.3fr .8fr .72fr; gap: 8px; padding: 0 14px 9px; color: var(--qd-text-muted); font-size: 12px; font-weight: 500; }
.master-columns span:last-child { text-align: right; }
.strategy-list { flex: 1; min-height: 0; overflow-y: auto; padding: 0 8px; }
.strategy-row { position: relative; display: grid; grid-template-columns: 1.3fr .8fr .72fr; align-items: center; gap: 8px; width: 100%; min-height: 72px; padding: 12px 10px; border: 0; border-bottom: 1px solid var(--qd-border); background: transparent; text-align: left; cursor: pointer; }
.strategy-row::before { content: ''; position: absolute; left: 0; top: 12px; bottom: 12px; width: 2px; background: transparent; }
.strategy-row:hover { background: var(--qd-surface-subtle); }
.strategy-row.selected { background: var(--qd-surface-hover); }
.strategy-row.selected::before { background: var(--qd-warning); }
.strategy-row.attention::before { background: var(--qd-loss); }
.row-main, .row-status { display: flex; flex-direction: column; min-width: 0; gap: 4px; }
.row-main strong { display: -webkit-box; overflow: hidden; color: var(--qd-text); font-size: 14px; font-weight: 600; line-height: 1.35; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.row-main small { overflow: hidden; color: var(--qd-text-secondary); font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.row-status { position: relative; padding-left: 12px; color: var(--qd-text-secondary); font-size: 12px; font-weight: 500; }
.row-status > i { position: absolute; left: 0; top: 4px; width: 6px; height: 6px; border-radius: 50%; }
.row-status > i.running { background: var(--qd-gain); }.row-status > i.starting { background: var(--qd-warning); }.row-status > i.warning { background: var(--qd-loss); }.row-status > i.stopped { background: var(--qd-text-muted); }
.row-status em { width: max-content; padding: 1px 5px; border: 1px solid var(--qd-border); border-radius: var(--qd-radius-sm); color: var(--qd-text-secondary); font-size: 11px; font-style: normal; font-weight: 500; }.row-status em.live { border-color: color-mix(in srgb, var(--qd-warning) 35%, var(--qd-border)); color: var(--qd-warning); }
.row-pnl { display: flex; flex-direction: column; align-items: flex-end; gap: 2px; text-align: right; color: var(--qd-text-secondary); font-variant-numeric: tabular-nums; }
.row-pnl strong { font-size: 13px; font-weight: 600; }
.row-pnl small { color: currentColor; font-size: 11px; font-weight: 500; opacity: .82; }
.profit { color: var(--qd-gain) !important; }.loss { color: var(--qd-loss) !important; }
.list-empty, .section-empty { display: flex; align-items: center; justify-content: center; min-height: 180px; color: var(--qd-text-muted); }.section-empty.compact { min-height: 110px; }
.strategy-master footer { padding: 12px 16px; border-top: 1px solid var(--qd-border); color: var(--qd-text-muted); font-size: 12px; }
.strategy-detail { min-width: 0; padding: 18px; background: var(--qd-surface); }
.detail-header { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; padding-bottom: 16px; border-bottom: 1px solid var(--qd-border); }
.detail-title-line { display: flex; align-items: center; flex-wrap: wrap; gap: 9px; }.detail-title-line h2 { margin: 0; color: var(--qd-text); font-size: 21px; font-weight: 600; letter-spacing: -.01em; }.detail-symbol { color: var(--qd-text-secondary); font-size: 13px; font-weight: 500; }
.detail-header p { margin: 7px 0 0; color: var(--qd-text-secondary); font-size: 12px; font-variant-numeric: tabular-nums; display: flex; gap: 2px 16px; flex-wrap: wrap; }
.status-pill, .execution-pill, .exchange-pill, .portfolio-pill { padding: 2px 7px; border-radius: var(--qd-radius-sm); font-size: 12px; font-weight: 500; }.status-pill.running { color: var(--qd-gain); background: var(--qd-gain-soft); }.status-pill.starting { color: var(--qd-warning); background: var(--qd-warning-soft); }.status-pill.warning { color: var(--qd-loss); background: var(--qd-loss-soft); }.status-pill.stopped { color: var(--qd-text-secondary); background: var(--qd-surface-hover); }.execution-pill { border: 1px solid var(--qd-border); color: var(--qd-text-secondary); }.execution-pill.live { border-color: color-mix(in srgb, var(--qd-warning) 35%, var(--qd-border)); color: var(--qd-warning); }.exchange-pill, .portfolio-pill { display: inline-flex; align-items: center; gap: 5px; }.exchange-pill { border: 1px solid var(--qd-outline); color: var(--qd-accent); background: var(--qd-tint); }.portfolio-pill { border: 1px solid color-mix(in srgb, var(--qd-accent) 28%, transparent); color: var(--qd-accent); background: color-mix(in srgb, var(--qd-accent) 8%, transparent); }
.detail-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.pause-actions { display: inline-flex; gap: 8px; }
.delete-strategy-button:not([disabled]) { border-color: color-mix(in srgb, var(--qd-loss) 35%, var(--qd-border)); color: var(--qd-loss); }
.delete-strategy-button:not([disabled]):hover { border-color: var(--qd-loss); color: var(--qd-loss); }
.runtime-status-bar { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 20px; margin: 10px 2px 12px; color: var(--qd-text-secondary); font-size: 12px; }
.runtime-status-bar > span { display: inline-flex; align-items: center; gap: 6px; white-space: nowrap; }
.runtime-status-bar strong { color: var(--qd-text); font-size: 12px; font-weight: 600; font-variant-numeric: tabular-nums; }
.runtime-status-bar .runtime-attention-reason { flex: 1 1 260px; color: var(--qd-warning); white-space: normal; }
.runtime-status-bar .runtime-stop-reason { flex: 1 1 260px; color: var(--sc-negative); white-space: normal; }
.health-healthy { color: var(--qd-gain) !important; }.health-starting,.health-stopping { color: var(--qd-warning) !important; }.health-degraded,.health-stale { color: var(--qd-warning) !important; }.health-offline { color: var(--qd-loss) !important; }
.metric-section { margin-bottom: 12px; }
.metric-section-head { display: flex; align-items: center; justify-content: space-between; min-height: 28px; padding: 0 2px 6px; }
.metric-section-head h3 { margin: 0; color: var(--qd-text-secondary); font-size: 13px; font-weight: 600; }
.metric-section-head > span { color: var(--qd-text-muted); font-size: 11px; }
.financial-strip,.performance-strip { display: grid; gap: 10px; }
.financial-strip, .performance-strip { grid-template-columns: repeat(5, minmax(0, 1fr)); }
.financial-strip > div,.performance-strip > div { min-width: 0; padding: 11px 14px; border: 1px solid var(--qd-border); border-radius: var(--qd-radius-md); background: var(--qd-surface); }
.financial-strip > div { min-height: 84px; }
.performance-strip > div { min-height: 72px; }
.financial-strip span,.performance-strip span { display: block; margin-bottom: 4px; overflow: hidden; color: var(--qd-text-muted); font-size: 11px; font-weight: 500; text-overflow: ellipsis; white-space: nowrap; }
.financial-strip strong,.performance-strip strong { display: block; overflow: hidden; color: var(--qd-text); font-size: 16px; font-weight: 600; font-variant-numeric: tabular-nums; line-height: 1.35; text-overflow: ellipsis; white-space: nowrap; }
.financial-strip small,.performance-strip small { display: block; margin-top: 3px; color: var(--qd-text-muted); font-size: 11px; font-weight: 500; line-height: 1.3; }
.financial-strip .primary-financial-card { border-color: var(--qd-outline); background: var(--qd-tint); }
.financial-strip .primary-financial-card strong { font-size: 18px; }
.performance-strip .drawdown-value { color: var(--qd-warning); }
.panel-section { border: 1px solid var(--qd-border); background: var(--qd-surface); }.section-head { display: flex; align-items: center; justify-content: space-between; min-height: 48px; padding: 0 14px; border-bottom: 1px solid var(--qd-border); }.section-head h3 { margin: 0; color: var(--qd-text); font-size: 14px; font-weight: 600; }.section-head > span { color: var(--qd-text-muted); font-size: 12px; }
.equity-chart { height: 310px; }
.overview-equity-panel { margin-top: 12px; }
.overview-positions-panel ::v-deep .position-records { min-height: 0; }
.overview-positions-panel ::v-deep .positions-section { padding: 12px 14px 14px; }
.overview-positions-panel ::v-deep .strategy-tab-empty { min-height: 132px; border: 0; background: transparent; }
.workspace-empty { grid-column: 1 / -1; display: flex; flex-direction: column; align-items: center; justify-content: center; min-height: 620px; padding: 30px; text-align: center; }.workspace-empty > .anticon { margin-bottom: 18px; color: var(--qd-warning); font-size: 42px; }.workspace-empty h2 { margin: 0 0 8px; }.workspace-empty p { max-width: 430px; margin-bottom: 20px; color: var(--qd-text-muted); }.detail-empty { display: flex; align-items: center; justify-content: center; }
.theme-dark { border-color: var(--qd-border); background: var(--qd-surface); color: var(--qd-text);.master-search ::v-deep .ant-input { border-color: var(--qd-border); background: var(--qd-surface-subtle); color: var(--qd-text); }.master-search ::v-deep .ant-input-search-icon,.master-search ::v-deep .ant-input-clear-icon { color: var(--qd-text-secondary); }.master-search ::v-deep .ant-input-search-icon:hover,.master-search ::v-deep .ant-input-clear-icon:hover { color: var(--qd-text); }}
.theme-dark .execution-pill { color: var(--sc-muted); }
.theme-dark .execution-pill.live, .theme-dark .row-status em.live { color: var(--sc-warning); border-color: currentColor; }

/* Operational console layout */
.operations-workspace {
  grid-template-columns: 350px minmax(0, 1fr);
  height: 100%;
  min-height: 0;
  overflow: hidden;
  border-radius: var(--qd-radius);
  box-shadow: none;
}
.operations-workspace.is-empty { grid-template-columns: minmax(0, 1fr); }
.operations-workspace.is-empty .workspace-empty {
  grid-column: 1;
  width: 100%;
  height: 100%;
  min-height: 0;
  overflow-y: auto;
  justify-content: flex-start;
  padding: clamp(56px, 18vh, 240px) 24px 40px;
  background: var(--sc-surface);
}
.workspace-empty__content {
  width: 100%;
  max-width: 760px;
  margin: 0 auto;
}
.workspace-empty__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 48px;
  height: 48px;
  margin-bottom: 20px;
  border-radius: var(--qd-radius);
  background: color-mix(in srgb, var(--qd-accent) 8%, var(--sc-surface));
  color: var(--qd-accent);
  font-size: 24px;
}
.workspace-empty .workspace-empty__content h2 {
  margin: 0 0 10px;
  color: var(--sc-heading);
  font-size: clamp(22px, 2vw, 26px);
  font-weight: 600;
  line-height: 1.4;
}
.workspace-empty .workspace-empty__content p {
  max-width: 520px;
  margin: 0 auto;
  color: var(--sc-muted);
  font-size: 14px;
  line-height: 1.7;
}
.workspace-empty__steps {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  margin: 24px 0 0;
  padding: 0;
  list-style: none;

  li {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 10px;
    color: var(--sc-muted);
    font-size: 13px;
    line-height: 1.5;
  }
}
.workspace-empty__number {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 24px;
  width: 24px;
  height: 24px;
  border: 1px solid var(--sc-border);
  border-radius: 50%;
  background: var(--sc-surface-subtle);
  color: var(--sc-muted);
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.workspace-empty__choices {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  margin-top: 28px;

  &--single {
    grid-template-columns: minmax(0, 1fr);
    max-width: 400px;
    margin-right: auto;
    margin-left: auto;
  }
}
.run-start-card {
  display: grid;
  grid-template-columns: 38px minmax(0, 1fr) 14px;
  align-items: center;
  gap: 12px;
  min-height: 116px;
  padding: 20px;
  border: 1px solid var(--sc-border);
  border-radius: var(--qd-radius);
  background: var(--sc-surface);
  color: var(--sc-heading);
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: border-color .16s ease, background-color .16s ease;

  &--primary {
    border-color: color-mix(in srgb, var(--qd-accent) 32%, var(--sc-border));
    background: color-mix(in srgb, var(--qd-accent) 3%, var(--sc-surface));
  }
  &:hover {
    border-color: var(--qd-accent);
    background: color-mix(in srgb, var(--qd-accent) 5%, var(--sc-surface));
    color: var(--sc-heading);
  }
  &:focus-visible {
    outline: 2px solid var(--qd-accent);
    outline-offset: 3px;
  }
}
.run-start-card__icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  border-radius: var(--qd-radius);
  background: color-mix(in srgb, var(--qd-accent) 9%, var(--sc-surface));
  color: var(--qd-accent);
  font-size: 18px;
}
.run-start-card__copy {
  display: flex;
  flex-direction: column;
  gap: 6px;

  strong { font-size: 14px; font-weight: 600; line-height: 1.4; }
  small { color: var(--sc-muted); font-size: 12px; line-height: 1.6; }
}
.run-start-card__arrow {
  color: var(--sc-subtle);
  font-size: 14px;
}
@media (max-width: 600px) {
  .operations-workspace.is-empty .workspace-empty {
    padding: 36px 20px;
    min-height: 440px;
  }
  .workspace-empty__choices { grid-template-columns: 1fr; }
  .workspace-empty__steps {
    grid-template-columns: 1fr;
    gap: 16px;
    padding: 0 20px;
    text-align: left;

    li { justify-content: flex-start; }
  }
}
.strategy-master {
  min-height: 0;
  overflow: hidden;
  padding: 14px 12px 12px;
}
.master-tabs {
  gap: 4px;
  padding: 3px;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius-md);
  background: var(--qd-surface-hover);
}
.master-tabs button {
  min-width: 0;
  padding: 8px 5px;
  border-radius: var(--qd-radius-md);
  font-size: 13px;
}
.master-tabs button::after { display: none; }
.master-tabs button.active {
  background: var(--qd-surface);
  color: var(--qd-accent);
  box-shadow: none;
}
.master-tabs b {
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  line-height: 18px;
}
.master-search { padding: 12px 0; }
.master-search ::v-deep .ant-input { height: 36px; border-radius: var(--qd-radius-md); }
.master-columns { padding: 2px 10px 9px; }
.strategy-list {
  padding: 0;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius-md);
  background: var(--qd-surface);
}
.strategy-row {
  grid-template-columns: minmax(0, 1.65fr) .72fr .5fr;
  min-height: 82px;
  padding: 12px 10px;
}
.strategy-row::before { top: 0; bottom: 0; width: 3px; border-radius: 0 2px 2px 0; }
.strategy-row:last-child { border-bottom: 0; }
.strategy-row.selected {
  background: var(--qd-tint);
}
.strategy-row.selected::before { background: var(--qd-accent); }
.list-empty {
  flex-direction: column;
  gap: 8px;
  min-height: 210px;
  padding: 24px;
  text-align: center;
}
.list-empty > .anticon { color: var(--qd-text-muted); font-size: 24px; }
.strategy-master footer { margin-top: 10px; padding: 4px 4px 0; border: 0; }
.master-footer { display: flex; align-items: center; justify-content: space-between; gap: 8px; min-height: 28px; }
.master-footer > span { flex: 0 0 auto; white-space: nowrap; }
.master-footer ::v-deep .ant-pagination { margin: 0; color: inherit; font-size: 11px; }
.master-footer ::v-deep .ant-pagination-simple .ant-pagination-simple-pager { height: 24px; margin-right: 4px; line-height: 24px; }
.master-footer ::v-deep .ant-pagination-simple .ant-pagination-simple-pager input { width: 28px; height: 24px; padding: 0 3px; border-color: var(--sc-border); background: var(--sc-surface); color: var(--sc-text); }
.master-footer ::v-deep .ant-pagination-prev,
.master-footer ::v-deep .ant-pagination-next { min-width: 24px; height: 24px; line-height: 24px; }
.strategy-detail {
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
  padding: 20px;
  background: var(--qd-surface-subtle);
}
.detail-header {
  align-items: center;
  padding: 16px 18px;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius);
  background: var(--qd-surface);
}
.detail-title-line { gap: 8px; }
.detail-title-line h2 { font-size: 22px; }
.detail-actions ::v-deep .ant-btn { display: inline-flex; align-items: center; justify-content: center; height: 36px; border-radius: var(--qd-radius-md); line-height: 1; }
.detail-actions ::v-deep .ant-btn > .anticon { display: inline-flex; align-items: center; justify-content: center; line-height: 1; }
.runtime-tabs { margin-top: 12px; }
.runtime-tabs ::v-deep .ant-tabs-bar {
  margin: 0 0 12px;
  padding: 0 14px;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius-md);
  background: var(--qd-surface);
}
.runtime-tabs ::v-deep .ant-tabs-nav .ant-tabs-tab {
  margin-right: 26px;
  padding: 13px 2px;
  color: var(--qd-text-secondary);
  font-size: 13px;
  font-weight: 600;
}
.runtime-tabs ::v-deep .ant-tabs-nav .ant-tabs-tab-active {
  color: var(--qd-accent);
  font-weight: 600;
}
.runtime-tabs ::v-deep .ant-tabs-ink-bar { background: var(--qd-accent); }
.runtime-tabs ::v-deep .ant-tabs-content { overflow: visible; }
.runtime-tabs ::v-deep .strategy-tab-pane-inner {
  min-height: 300px;
  padding: 16px;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius);
  background: var(--qd-surface);
}
.runtime-tabs ::v-deep .strategy-tab-pane-inner .strategy-tab-empty {
  min-height: 250px;
  margin: 0;
  border: 0;
  background: transparent;
}
.panel-section {
  overflow: hidden;
  border-radius: var(--qd-radius);
  box-shadow: none;
}
.section-head { min-height: 50px; padding: 0 16px; }
.section-head h3 { font-size: 15px; }
.equity-chart { height: 300px; }
.section-empty {
  flex-direction: column;
  gap: 10px;
  min-height: 300px;
  background: var(--qd-surface-subtle);
}
.section-empty > .anticon {
  color: var(--qd-accent-text);
  font-size: 30px;
  opacity: .8;
}
.theme-dark.operations-workspace {
  box-shadow: none;
  .master-tabs button.active { box-shadow: none; }
  .runtime-tabs ::v-deep .ant-tabs-nav .ant-tabs-tab { color: var(--qd-text-secondary); }
  .runtime-tabs ::v-deep .ant-tabs-nav .ant-tabs-tab-active { color: var(--qd-accent); }
}
.runtime-tabs .overview-positions-panel ::v-deep .position-records .strategy-tab-empty.is-compact {
  min-height: 66px;
  padding: 14px;
  flex-direction: row;
  margin: 0;
  border: 0;
  background: transparent;
}
.overview-positions-panel ::v-deep .virtual-account-note:first-child { margin-top: 0; }
.runtime-tabs .overview-positions-panel ::v-deep .position-records.strategy-tab-pane-inner {
  min-height: 0 !important;
  padding: 0;
  border: 0;
  background: transparent;
}

.operations-workspace {
  border-color: var(--sc-border);
  border-radius: var(--sc-radius-lg, 10px);
  background: var(--sc-surface);
  color: var(--sc-text);
  box-shadow: var(--sc-shadow, 0 8px 24px rgba(24, 34, 48, .05));
  font-size: 13px;
  line-height: 1.5;
}
.strategy-master {
  border-color: var(--sc-border);
  background: var(--sc-surface-subtle);
}
.master-tabs {
  border-color: var(--sc-border);
  background: var(--sc-surface-muted);
}
.master-tabs button {
  min-height: 54px;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  color: var(--sc-muted);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.2;
  text-align: center;
}
.master-tab__label {
  display: flex;
  min-height: 28px;
  align-items: center;
  justify-content: center;
  overflow-wrap: anywhere;
}
.master-tabs .master-tab__count {
  min-width: 0;
  height: auto;
  padding: 0;
  color: var(--sc-subtle);
  background: transparent;
  font-size: 11px;
  font-weight: 600;
  line-height: 1;
}
.master-tabs button.active { background: var(--sc-surface); color: var(--qd-accent); }
.master-tabs button.active .master-tab__count { color: currentColor; opacity: .82; }
.master-columns { color: var(--sc-subtle); font-size: 11px; }
.strategy-list { border-color: var(--sc-border); background: var(--sc-surface); }
.strategy-row { border-color: var(--sc-border-soft); }
.strategy-row:hover { background: var(--sc-surface-subtle); }
.strategy-row.selected { background: var(--qd-tint); }
.row-main strong { color: var(--sc-heading); font-size: 13px; font-weight: 600; }
.row-main small, .row-status { color: var(--sc-muted); font-size: 11px; }
.row-status em { border-color: var(--sc-border); color: var(--sc-muted); font-size: 11px; }
.row-pnl { color: var(--sc-muted); }
.row-pnl strong { font-size: 12px; }
.row-pnl small { font-size: 11px; }
.profit { color: var(--sc-positive) !important; }
.loss { color: var(--sc-negative) !important; }
.strategy-master footer { color: var(--sc-muted); font-size: 11px; }
.strategy-detail { background: var(--sc-page); }
.detail-header {
  padding: 14px 16px;
  border-color: var(--sc-border);
  border-radius: var(--sc-radius-md, 8px);
  background: var(--sc-surface);
}
.detail-title-line h2 { color: var(--sc-heading); font-size: 20px; font-weight: 600; }
.detail-symbol, .detail-header p { color: var(--sc-muted); }
.status-pill, .execution-pill, .exchange-pill, .portfolio-pill { border-radius: var(--qd-radius-sm); font-size: 11px; }
.runtime-status-bar { margin: 9px 2px 10px; color: var(--sc-muted); font-size: 11px; }
.runtime-status-bar strong { color: var(--sc-text); font-size: 11px; }
.metric-section { margin-bottom: 10px; }
.metric-section-head { min-height: 25px; padding-bottom: 5px; }
.metric-section-head h3 { color: var(--sc-text); font-size: 12px; font-weight: 600; }
.metric-section-head > span { color: var(--sc-subtle); font-size: 11px; }
.financial-strip, .performance-strip { gap: 8px; }
.financial-strip > div, .performance-strip > div {
  padding: 10px 12px;
  border-color: var(--sc-border);
  border-radius: var(--sc-radius-md, 8px);
  background: var(--sc-surface);
}
.financial-strip > div { min-height: 76px; }
.performance-strip > div { min-height: 66px; }
.financial-strip span, .performance-strip span { color: var(--sc-muted); font-size: 11px; }
.financial-strip strong, .performance-strip strong { color: var(--sc-text); font-size: 16px; }
.financial-strip small, .performance-strip small { color: var(--sc-subtle); font-size: 11px; }
.financial-strip .primary-financial-card {
  border-color: var(--qd-outline);
  background: var(--qd-tint);
}
.financial-strip .primary-financial-card strong { font-size: 17px; }
.performance-strip .drawdown-value { color: var(--sc-warning); }
.runtime-tabs ::v-deep .ant-tabs-bar {
  border-color: var(--sc-border);
  border-radius: var(--sc-radius-md, 8px);
  background: var(--sc-surface);
}
.runtime-tabs ::v-deep .ant-tabs-nav .ant-tabs-tab { color: var(--sc-muted); font-size: 12px; }
.runtime-tabs ::v-deep .strategy-tab-pane-inner {
  border-color: var(--sc-border);
  border-radius: var(--sc-radius-md, 8px);
  background: var(--sc-surface);
}
.panel-section {
  border-color: var(--sc-border);
  border-radius: var(--sc-radius-md, 8px);
  background: var(--sc-surface);
  box-shadow: none;
}
.section-head { min-height: 46px; padding: 0 14px; border-color: var(--sc-border-soft); }
.section-head h3 { color: var(--sc-text); font-size: 14px; }
.section-head > span { color: var(--sc-muted); font-size: 11px; }
.section-empty { background: var(--sc-surface-subtle); color: var(--sc-subtle); }

.theme-dark.operations-workspace {
  border-color: var(--sc-border);
  background: var(--sc-surface);
  color: var(--sc-text);
  box-shadow: var(--sc-shadow);
  .strategy-master { border-color: var(--sc-border); background: var(--sc-page); }
  .master-tabs { border-color: var(--sc-border); background: var(--sc-surface); }
  .master-tabs button.active { background: var(--sc-surface-muted); }
  .master-tabs .master-tab__count { color: var(--sc-subtle); background: transparent; }
  .master-tabs button.active .master-tab__count { color: currentColor; }
  .master-health:not(.is-warning) { color: var(--sc-positive); }
  .master-health.is-warning { color: var(--sc-warning); }
  .master-health small { color: var(--sc-muted); }
  .strategy-list { border-color: var(--sc-border); background: var(--sc-surface); }
  .master-footer ::v-deep .ant-pagination-prev .ant-pagination-item-link,
  .master-footer ::v-deep .ant-pagination-next .ant-pagination-item-link { border-color: var(--sc-border); background: var(--sc-surface); color: var(--sc-muted); }
  .strategy-row { border-color: var(--sc-border-soft); }
  .strategy-row:hover { background: var(--sc-surface-subtle); }
  .row-main strong { color: var(--sc-heading); }
  .row-main small, .row-status, .row-pnl { color: var(--sc-muted); }
  .strategy-detail { background: var(--sc-page); }
  .detail-header,
  .panel-section { border-color: var(--sc-border); background: var(--sc-surface); }
  .runtime-tabs ::v-deep .strategy-tab-pane-inner { border-color: var(--sc-border); background: var(--sc-surface); }
  .financial-strip strong,
  .performance-strip strong,
  .runtime-status-bar strong,
  .section-head h3,
  .metric-section-head h3 { color: var(--sc-text); }
  .section-empty { background: var(--sc-page); }
}
@media (max-width: 1080px) { .operations-workspace { grid-template-columns: 290px minmax(0, 1fr); }.financial-strip,.performance-strip { grid-template-columns: repeat(3, 1fr); } }
@media (max-width: 760px) { .operations-workspace { display: block; height: auto; }.strategy-master { max-height: 430px; border-right: 0; border-bottom: 1px solid var(--qd-border); }.strategy-detail { overflow: visible; padding: 14px; }.detail-header { flex-direction: column; }.detail-actions { width: 100%; }.detail-actions .ant-btn { flex: 1; }.pause-actions { width: 100%; }.financial-strip,.performance-strip { grid-template-columns: repeat(2, 1fr); }.metric-section-head { align-items: flex-start; flex-direction: column; gap: 2px; }.equity-chart { height: 240px; } }
</style>

<style lang="less">
.ant-modal-wrap.run-delete-dialog {
  --sc-surface: var(--qd-surface);
  --sc-surface-muted: var(--qd-surface-hover);
  --sc-border: var(--qd-border);
  --sc-heading: var(--qd-text);
  --sc-muted: var(--qd-text-secondary);
  --sc-negative: var(--qd-loss);

  .ant-modal {
    top: 0 !important;
    max-width: ~"min(424px, calc(100vw - 32px))" !important;
    padding-bottom: 0;
  }
  .ant-modal-content {
    overflow: hidden;
    border: 1px solid var(--sc-border);
    border-radius: var(--qd-radius);
    background: var(--sc-surface);
    box-shadow: var(--qd-shadow-raised);
  }
  .ant-modal-header, .ant-modal-body, .ant-modal-footer {
    background: transparent;
    border: 0;
  }
  .ant-modal-header { padding: 20px 48px 0 20px; }
  .ant-modal-close { color: var(--sc-muted); }
  .ant-modal-close:hover { color: var(--sc-heading); }
  .run-delete-heading {
    display: flex;
    align-items: center;
    gap: 10px;
    color: var(--sc-heading);
    font-size: 17px;
    font-weight: 600;
    line-height: 24px;
  }
  .run-delete-icon {
    display: grid;
    flex: none;
    place-items: center;
    width: 36px;
    height: 36px;
    border-radius: var(--qd-radius);
    background: color-mix(in srgb, var(--sc-negative) 12%, transparent);
    color: var(--sc-negative);
    font-size: 18px;
    .anticon { display: flex; }
  }
  .ant-modal-body {
    padding: 14px 20px 0;
    color: var(--sc-muted);
    font-size: 13px;
    line-height: 21px;
    p { margin: 0 0 12px; }
  }
  .run-delete-target {
    display: grid;
    gap: 4px;
    padding: 12px 14px;
    border: 1px solid var(--sc-border);
    border-radius: var(--qd-radius-md);
    background: var(--sc-surface-muted);
    overflow-wrap: anywhere;
    strong { color: var(--sc-heading); font-size: 14px; font-weight: 600; }
    span { color: var(--sc-muted); font-size: 12px; line-height: 18px; }
  }
  .ant-modal-footer {
    padding: 20px;
    > div { display: flex; justify-content: flex-end; flex-wrap: wrap; gap: 10px; width: 100%; }
    .ant-btn {
      margin: 0;
      min-width: 80px;
      height: auto;
      min-height: 36px;
      padding: 6px 16px;
      border-color: var(--sc-border);
      border-radius: var(--qd-radius-md);
      background: var(--sc-surface);
      color: var(--sc-heading);
      box-shadow: none;
      white-space: normal;
      font-size: 13px;
      font-weight: 500;
      &:hover { background: var(--sc-surface-muted); }
      &.ant-btn-danger {
        border-color: transparent;
        background: var(--qd-loss);
        color: var(--qd-on-primary);
        &:hover { background: var(--qd-loss); }
      }
    }
  }
  button:focus-visible { outline: 2px solid var(--qd-accent); outline-offset: 2px; }
  @media (max-width: 768px) {
    .ant-modal-header { padding: 16px 44px 0 16px; }
    .ant-modal-body { padding-bottom: 6px !important; }
    .ant-modal-footer .ant-btn { flex: 1; min-height: 42px; }
  }
}

.live-operation-popconfirm--dark {
  .ant-popover-inner {
    border: 1px solid var(--qd-border);
    background: var(--qd-surface-hover);
    box-shadow: var(--qd-shadow-raised);
  }
  .ant-popover-message-title { color: var(--qd-text); }
  .ant-popover-message > .anticon { color: var(--qd-warning); }
  .ant-popover-buttons .ant-btn:not(.ant-btn-primary) {
    border-color: var(--qd-border-strong);
    background: var(--qd-surface-hover);
    color: var(--qd-text);
  }
  .ant-popover-buttons .ant-btn:not(.ant-btn-primary):hover {
    border-color: var(--qd-border-strong);
    color: var(--qd-text);
  }
  .ant-popover-arrow {
    border-color: var(--qd-border) !important;
    background: var(--qd-surface-hover);
  }
}
</style>
