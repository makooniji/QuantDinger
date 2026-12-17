<template>
  <div class="indicator-ide qd-ui" :class="{ 'theme-dark': isDarkTheme }">
    <!-- Main split panels -->
    <div ref="ideMain" class="ide-main" :class="{ 'is-workspace-resizing': workspaceResizing }">
      <button
        v-if="!codeDrawerVisible"
        type="button"
        class="ide-code-rail"
        :title="$t('indicatorIde.showCode')"
        :aria-label="$t('indicatorIde.showCode')"
        @click="toggleCodeDrawer"
      >
        <a-icon type="code" class="ide-code-rail__icon" />
        <a-icon type="right" class="ide-code-rail__arrow" />
      </button>
      <!-- Left panel (collapsible drawer) -->
      <div
        v-show="codeDrawerVisible"
        ref="editorFullscreenEl"
        class="ide-left"
        :class="{ 'ide-panel--fullscreen': editorFullscreen }"
        :style="codePanelWidthStyle"
      >
        <!-- Code Editor -->
        <div class="code-panel">
          <div class="panel-title">
            <div class="panel-title__collapse">
              <a-tooltip :title="$t('indicatorIde.hideCode')">
                <a-button
                  class="code-panel-collapse"
                  size="small"
                  :aria-label="$t('indicatorIde.hideCode')"
                  @click="toggleCodeDrawer"
                >
                  <a-icon type="double-left" />
                </a-button>
              </a-tooltip>
            </div>
            <div class="panel-title__trailing">
              <div class="panel-title-actions" @click.stop>
                <div class="panel-title-icon-actions">
                  <a-tooltip :title="$t('dashboard.indicator.create')">
                    <a-button size="small" :loading="creatingIndicator" @click="handleCreateIndicator"><a-icon type="plus" /></a-button>
                  </a-tooltip>
                  <a-tooltip :title="$t('dashboard.indicator.action.delete')">
                    <a-button
                      size="small"
                      :disabled="!selectedIndicatorId"
                      :loading="deletingIndicator"
                      @click="handleDeleteIndicator"
                    ><a-icon type="delete" /></a-button>
                  </a-tooltip>
                  <a-tooltip v-if="marketplaceEnabled" :title="selectedIndicatorIsPurchased ? $t('indicatorIde.publishBlockedPurchased') : $t('dashboard.indicator.action.publish')">
                    <a-button size="small" :disabled="!selectedIndicatorId || selectedIndicatorIsPurchased" @click="handlePublishIndicator"><a-icon type="cloud-upload" /></a-button>
                  </a-tooltip>
                  <a-tooltip :title="$t('indicatorIde.saveAsNew')">
                    <a-button size="small" :disabled="!userId || selectedIndicatorCodeHidden || !currentCode" @click="openSaveAsIndicatorModal"><a-icon type="copy" /></a-button>
                  </a-tooltip>
                  <a-tooltip :title="editorFullscreen ? $t('indicatorIde.exitFullscreen') : $t('indicatorIde.fullscreenEditor')">
                    <a-button size="small" @click="toggleEditorFullscreen"><a-icon :type="editorFullscreen ? 'fullscreen-exit' : 'fullscreen'" /></a-button>
                  </a-tooltip>
                  <a-tooltip :title="chartIndicatorRunning ? $t('indicatorIde.stopIndicatorOnChart') : $t('indicatorIde.runIndicatorOnChart')">
                    <a-button
                      size="small"
                      :disabled="chartIndicatorToggleDisabled"
                      @click="toggleChartIndicatorRun"
                    >
                      <a-icon :type="chartIndicatorRunning ? 'pause-circle' : 'play-circle'" />
                    </a-button>
                  </a-tooltip>
                  <a-tooltip :title="$t('indicatorIde.codeVersionHistory')">
                    <a-button size="small" :disabled="!selectedIndicatorId" @click="openCodeVersionDrawer"><a-icon type="history" /></a-button>
                  </a-tooltip>
                </div>
                <a-tag v-if="codeDirty && !selectedIndicatorCodeHidden" color="orange" size="small">{{ $t('indicatorIde.modified') }}</a-tag>
                <a-tooltip :title="selectedIndicatorCodeHidden ? $t('indicatorIde.saveBlockedHiddenCode') : $t('indicatorIde.saveShortcutHint')">
                  <a-button
                    class="ide-save-button"
                    type="primary"
                    size="small"
                    :loading="savingIndicator"
                    :disabled="!selectedIndicatorId || !codeDirty || selectedIndicatorCodeHidden"
                    @click="saveIndicator"
                  >
                    {{ $t('indicatorIde.save') }}
                  </a-button>
                </a-tooltip>
              </div>
            </div>
          </div>
          <div ref="codePanelBody" class="code-panel-body">
            <div class="code-editor-section">
              <div class="code-editor-wrapper">
                <div ref="codeEditor" class="code-editor-area"></div>
                <div v-if="selectedIndicatorCodeHidden" class="code-hidden-mask">
                  <a-icon type="lock" />
                  <strong>{{ $t('indicatorIde.hiddenCodeTitle') }}</strong>
                  <span>{{ $t('indicatorIde.hiddenCodeDesc') }}</span>
                </div>
                <transition name="fade">
                  <div
                    v-if="aiGenerating"
                    class="code-ai-overlay"
                  >
                    <div class="code-ai-overlay-inner">
                      <a-icon type="loading" spin style="font-size: 22px; color: var(--qd-accent);" />
                      <span>{{ $t('indicatorIde.generating') }}</span>
                      <div class="code-ai-overlay-dots">
                        <span class="dot dot1"></span><span class="dot dot2"></span><span class="dot dot3"></span>
                      </div>
                    </div>
                    <div class="code-ai-overlay-tip">{{ ideAiCurrentTip }}</div>
                  </div>
                </transition>
              </div>
              <details
                v-if="aiDebugSummary"
                class="ai-debug-card"
                :class="`ai-debug-card--${aiDebugState()}`"
              >
                <summary class="ai-debug-card__header">
                  <span class="ai-debug-card__badge"><a-icon :type="aiDebugStateIcon()" /></span>
                  <span class="ai-debug-card__headline">
                    <span class="ai-debug-card__tag">{{ $t('indicatorIde.aiQaTag') }}</span>
                    <span class="ai-debug-card__title">{{ aiDebugStateLabel() }}</span>
                  </span>
                  <a-icon type="down" class="ai-debug-card__expand" />
                  <button
                    type="button"
                    class="ai-debug-card__dismiss"
                    :aria-label="$t('common.close')"
                    @click.prevent="aiDebugSummary = null"
                  ><a-icon type="close" /></button>
                </summary>
                <div class="ai-debug-card__details">
                  <div v-if="aiDebugSummary.title" class="ai-debug-card__body ai-debug-card__report-title">{{ aiDebugSummary.title }}</div>
                  <div class="ai-debug-card__chips">
                    <span v-if="aiDebugSummary.fixed_messages.length" class="ai-debug-chip ai-debug-chip--success">
                      <a-icon type="check" /> {{ aiDebugSummary.fixed_messages.length }} {{ $t('indicatorIde.fixed') }}
                    </span>
                    <span v-if="aiDebugSummary.remaining_messages.length" class="ai-debug-chip ai-debug-chip--warning">
                      <a-icon type="eye" /> {{ aiDebugSummary.remaining_messages.length }} {{ $t('indicatorIde.toWatch') }}
                    </span>
                  </div>
                  <div v-if="aiDebugSummary.returned_text" class="ai-debug-card__body">{{ aiDebugSummary.returned_text }}</div>
                  <div v-if="aiDebugSummary.fixed_messages.length" class="ai-debug-card__group ai-debug-card__group--fixed">
                    <div class="ai-debug-card__group-label"><a-icon type="check-circle" /> {{ $t('indicatorIde.autoFixed') }}</div>
                    <div v-for="(msg, idx) in aiDebugSummary.fixed_messages" :key="`fixed-${idx}`" class="ai-debug-card__item">
                      <span class="ai-debug-card__bullet ai-debug-card__bullet--green"></span>{{ msg }}
                    </div>
                  </div>
                  <div v-if="aiDebugSummary.remaining_messages.length" class="ai-debug-card__group ai-debug-card__group--remaining">
                    <div class="ai-debug-card__group-label"><a-icon type="warning" /> {{ $t('indicatorIde.needAttention') }}</div>
                    <div v-for="(msg, idx) in aiDebugSummary.remaining_messages" :key="`remaining-${idx}`" class="ai-debug-card__item">
                      <span class="ai-debug-card__bullet ai-debug-card__bullet--orange"></span>{{ msg }}
                    </div>
                  </div>
                </div>
              </details>
              <div class="ide-guide-bar">
                <div class="ide-guide-copy">
                  <a-icon type="book" />
                  <span>{{ $t('indicatorIde.devGuideTooltip') }}</span>
                </div>
                <div class="ide-guide-actions">
                  <a-popover overlay-class-name="qd-ui" v-if="codeQualityChecked && sortedCodeQualityHints.length" placement="topRight" trigger="hover">
                    <template slot="content">
                      <ul class="code-quality-popover-list">
                        <li
                          v-for="(h, idx) in sortedCodeQualityHints"
                          :key="idx"
                          :class="qualityHintClass(h)"
                        >{{ formatQualityHint(h) }}</li>
                      </ul>
                    </template>
                    <span class="code-quality-top-status" :class="codeQualityTopStatusClass">
                      <a-icon :type="codeQualityTopStatusIcon" />
                      <span>{{ codeQualityTopStatusText }}</span>
                    </span>
                  </a-popover>
                  <span v-else-if="codeQualityChecked" class="code-quality-top-status code-quality-top-status--success">
                    <a-icon type="check-circle" />
                    <span>{{ $t('indicatorIde.codeQualityAllGood') }}</span>
                  </span>
                  <a-button
                    size="small"
                    class="code-quality-top-button"
                    :loading="codeQualityLoading"
                    @click="runCodeQualityCheck"
                  ><a-icon v-if="!codeQualityLoading" type="safety-certificate" /> {{ $t('indicatorIde.codeQualityRecheck') }}</a-button>
                  <a href="https://www.quantdinger.com/doc/trading/INDICATOR_DEV_GUIDE.html" target="_blank" rel="noopener noreferrer" class="ide-guide-link" @click.stop>
                    {{ $t('indicatorIde.devGuide') }} <a-icon type="arrow-right" />
                  </a>
                </div>
              </div>
            </div>

          </div>
        </div>
      </div>

      <div
        v-show="codeDrawerVisible && !editorFullscreen && !chartFullscreen"
        class="ide-workspace-resizer"
        :class="{ 'is-resizing': workspaceResizing }"
        role="separator"
        aria-orientation="vertical"
        tabindex="0"
        :aria-label="$t('indicatorIde.resizeWorkspace')"
        :aria-valuenow="Math.round(workspaceSplitRatio)"
        :title="$t('indicatorIde.resizeWorkspaceHint')"
        @mousedown="startWorkspaceResize"
        @dblclick="resetWorkspaceSplit"
        @keydown.left.prevent="adjustWorkspaceSplit(-2)"
        @keydown.right.prevent="adjustWorkspaceSplit(2)"
      >
        <span class="ide-workspace-resizer__line"></span>
        <span class="ide-workspace-resizer__grip"><i></i><i></i><i></i></span>
      </div>

      <div class="ide-right ide-right--workspace">
        <div class="ide-workspace-pane ide-workspace-pane--chart">
          <div
            ref="chartFullscreenEl"
            class="ide-chart-fs-root"
            :class="{ 'ide-panel--fullscreen': chartFullscreen }"
          >
            <div class="ide-chart-fs-row">
              <div ref="chartPanel" class="chart-panel">
                <div
                  :key="chartFullscreen ? 'chart-toolbar-fullscreen' : 'chart-toolbar-windowed'"
                  class="chart-panel-toolbar"
                >
                  <div class="chart-panel-toolbar-top">
                    <span class="chart-panel-toolbar-title">{{ $t('indicatorIde.chartWindow') }}</span>
                    <div class="chart-panel-toolbar-top-actions">
                      <a-button
                        size="small"
                        class="chart-tool-button chart-panel-action-btn chart-panel-signal-alert-btn"
                        :disabled="!selectedIndicatorId"
                        :title="$t('indicatorIde.signalAlert.title')"
                        :aria-label="$t('indicatorIde.signalAlert.title')"
                        @click="openSignalAlertModal"
                      >
                        <a-icon type="bell" />
                        <span>{{ $t('indicatorIde.signalAlert.title') }}</span>
                        <em v-if="runningSignalAlertCount > 0">{{ runningSignalAlertCount }}</em>
                      </a-button>
                      <a-tooltip
                        placement="bottom"
                        :title="selectedIndicatorCodeHidden ? $t('indicatorIde.aiConvertHiddenBlocked') : $t('indicatorIde.aiConvertToStrategy')"
                      >
                        <span class="chart-panel-action-wrap">
                          <a-button
                            size="small"
                            class="chart-tool-button chart-panel-action-btn chart-panel-convert-strategy-btn"
                            :disabled="!selectedIndicatorId || selectedIndicatorCodeHidden"
                            :aria-label="$t('indicatorIde.aiConvertToStrategy')"
                            @click="handleCreateStrategyFromIndicator"
                          >
                            <a-icon type="deployment-unit" />
                            <span>{{ $t('indicatorIde.aiConvertToStrategy') }}</span>
                          </a-button>
                        </span>
                      </a-tooltip>
                      <a-tooltip :title="chartFullscreen ? $t('indicatorIde.exitFullscreen') : $t('indicatorIde.fullscreenChart')">
                        <a-button
                          size="small"
                          class="chart-tool-button chart-panel-fs-btn"
                          :aria-label="chartFullscreen ? $t('indicatorIde.exitFullscreen') : $t('indicatorIde.fullscreenChart')"
                          @click="toggleChartFullscreen"
                        ><a-icon :type="chartFullscreen ? 'fullscreen-exit' : 'fullscreen'" /></a-button>
                      </a-tooltip>
                      <a-dropdown
                        :trigger="['click']"
                        placement="bottomRight"
                        :get-popup-container="chartToolbarGetPopupContainer"
                        :overlay-class-name="isDarkTheme ? 'qd-ui ide-chart-layout-menu ide-chart-layout-menu--dark' : 'qd-ui ide-chart-layout-menu'"
                      >
                        <a-tooltip :title="$t('indicatorIde.multiChart.layout')">
                          <a-button
                            size="small"
                            class="chart-tool-button ide-chart-layout-trigger"
                            :aria-label="$t('indicatorIde.multiChart.layout')"
                          >
                            <span class="ide-chart-layout-icon" :class="`ide-chart-layout-icon--${chartLayoutMode}`">
                              <span v-for="cell in chartLayoutMode" :key="cell"></span>
                            </span>
                          </a-button>
                        </a-tooltip>
                        <a-menu slot="overlay" :selected-keys="[String(chartLayoutMode)]" @click="onChartLayoutMenuClick">
                          <a-menu-item v-for="mode in chartLayoutOptions" :key="String(mode.value)">
                            <span class="ide-chart-layout-menu-item">
                              <span class="ide-chart-layout-icon" :class="`ide-chart-layout-icon--${mode.value}`">
                                <span v-for="cell in mode.value" :key="cell"></span>
                              </span>
                              <span>{{ mode.label }}</span>
                            </span>
                          </a-menu-item>
                        </a-menu>
                      </a-dropdown>
                    </div>
                  </div>
                  <div class="chart-panel-toolbar-controls">
                    <div class="ide-toolbar-group ide-toolbar-group--watchlist">
                      <span class="ide-toolbar-label">{{ $t('indicatorIde.toolbar.watchlist') }}</span>
                      <a-select
                        :value="toolbarSelectedKey"
                        option-label-prop="label"
                        class="ide-toolbar-select ide-toolbar-select--watchlist chart-panel-watchlist-select"
                        :placeholder="$t('backtest-center.config.watchlistPlaceholder')"
                        size="small"
                        show-search
                        :loading="loadingWatchlist"
                        :filter-option="filterWatchlistOption"
                        option-filter-prop="children"
                        :dropdown-class-name="isDarkTheme ? 'qd-ui ide-watchlist-dropdown ide-watchlist-dropdown--dark' : 'qd-ui ide-watchlist-dropdown'"
                        :get-popup-container="chartToolbarGetPopupContainer"
                        @change="handleWatchlistChange"
                        @dropdownVisibleChange="onWatchlistDropdownVisibleChange"
                      >
                        <a-select-option
                          v-for="w in toolbarWatchlistOptions"
                          :key="watchlistAssetKey(w)"
                          :value="watchlistAssetKey(w)"
                          :label="w.symbol"
                          :title="[w.symbol, watchlistContextLabel(w)].join(' · ')"
                        >
                          <span class="wl-opt-tag" :class="'wl-mkt-' + (w.market || '').toLowerCase()">{{ marketLabel(w.market) }}</span>
                          <strong class="wl-opt-symbol">{{ w.symbol }}</strong>
                          <a-tag v-if="isExchangeEquityProduct(w)" color="blue" class="wl-product-tag">
                            {{ productTypeLabel(w.product_type) }}
                          </a-tag>
                          <span class="wl-opt-name">{{ watchlistContextLabel(w) }}</span>
                        </a-select-option>
                        <a-select-option key="__add__" value="__add__" class="add-option">
                          <div class="ide-watchlist-add-row">
                            <a-icon type="plus" /> {{ $t('watchlistAssets.add') }}
                          </div>
                        </a-select-option>
                      </a-select>
                    </div>
                    <div v-if="market === 'Crypto'" class="ide-toolbar-group ide-toolbar-group--venue">
                      <span class="ide-toolbar-label">{{ $t('marketContext.source') }}</span>
                      <div class="ide-market-context-controls">
                        <a-select
                          v-model="cryptoExchangeId"
                          size="small"
                          class="ide-toolbar-select ide-toolbar-select--exchange"
                          :disabled="!cryptoExchangeIds.length"
                          :get-popup-container="chartToolbarGetPopupContainer"
                          @change="handleCryptoExchangeChange"
                        >
                          <a-select-option v-for="exchangeId in cryptoExchangeIds" :key="exchangeId" :value="exchangeId">
                            {{ exchangeId.toUpperCase() }}
                          </a-select-option>
                        </a-select>
                        <a-select
                          v-if="canSwitchCryptoMarketType"
                          v-model="cryptoMarketType"
                          size="small"
                          class="ide-toolbar-select ide-toolbar-select--market-type"
                          :get-popup-container="chartToolbarGetPopupContainer"
                          @change="handleCryptoMarketTypeChange"
                        >
                          <a-select-option value="spot">{{ $t('marketContext.spot') }}</a-select-option>
                          <a-select-option value="swap">{{ $t('marketContext.swap') }}</a-select-option>
                        </a-select>
                        <span v-else class="ide-market-type-fixed">
                          {{ currentCryptoMarketTypeLabel }}
                          <a-icon v-if="cryptoCapabilitiesLoading" type="loading" />
                          <small v-else-if="!cryptoProductContexts.length" :title="$t('marketContext.chartOnlyHint')">{{ $t('marketContext.chartOnly') }}</small>
                        </span>
                      </div>
                    </div>
                    <div class="ide-toolbar-group ide-toolbar-group--chart-type">
                      <span class="ide-toolbar-label">{{ $t('indicatorIde.chartType.label') }}</span>
                      <a-dropdown
                        :trigger="['click']"
                        placement="bottomLeft"
                        :get-popup-container="chartToolbarGetPopupContainer"
                        :overlay-class-name="isDarkTheme ? 'qd-ui ide-chart-type-dropdown ide-chart-type-dropdown--dark' : 'qd-ui ide-chart-type-dropdown'"
                      >
                        <a-button
                          size="small"
                          class="ide-chart-type-trigger"
                          :title="currentChartTypeLabel"
                          :aria-label="currentChartTypeLabel"
                        >
                          <span class="ide-chart-type-icon" :class="`ide-chart-type-icon--${chartCandleType}`" aria-hidden="true">
                            <i></i><i></i><i></i>
                          </span>
                          <a-icon type="down" />
                        </a-button>
                        <a-menu slot="overlay" :selected-keys="[chartCandleType]" @click="onChartTypeMenuClick">
                          <a-menu-item v-for="option in chartTypeOptions" :key="option.value">
                            <span class="ide-chart-type-menu-item">
                              <span class="ide-chart-type-icon" :class="`ide-chart-type-icon--${option.value}`" aria-hidden="true">
                                <i></i><i></i><i></i>
                              </span>
                              <span>{{ option.label }}</span>
                            </span>
                          </a-menu-item>
                        </a-menu>
                      </a-dropdown>
                    </div>
                    <div class="ide-toolbar-group ide-toolbar-group--preset-indicator">
                      <span class="ide-toolbar-label">{{ $t('indicatorIde.toolbar.addToChart') }}</span>
                      <a-dropdown
                        :trigger="['click']"
                        placement="bottomLeft"
                        :get-popup-container="chartToolbarGetPopupContainer"
                        :overlay-class-name="isDarkTheme ? 'qd-ui ide-preset-indicator-dropdown ide-preset-indicator-dropdown--dark' : 'qd-ui ide-preset-indicator-dropdown'"
                        @visibleChange="syncChartPresetIndicatorOptions"
                      >
                        <a-tooltip :title="$t('indicatorIde.toolbar.addToChart')">
                          <a-button
                            size="small"
                            class="ide-preset-indicator-trigger"
                            :aria-label="$t('indicatorIde.toolbar.addToChart')"
                            aria-haspopup="menu"
                          >
                            <svg
                              class="ide-add-chart-icon"
                              viewBox="0 0 24 24"
                              fill="none"
                              stroke="currentColor"
                              stroke-width="1.6"
                              stroke-linecap="round"
                              stroke-linejoin="round"
                              aria-hidden="true"
                              focusable="false"
                            >
                              <path d="M3 3v18h18M6 16l4-5 4 3 4-4M18 2v6M15 5h6" />
                            </svg>
                            <a-icon type="down" class="ide-preset-indicator-chevron" />
                          </a-button>
                        </a-tooltip>
                        <a-menu slot="overlay" @click="onChartPresetIndicatorClick">
                          <a-menu-item v-for="option in chartPresetIndicatorOptions" :key="option.id">
                            <span class="ide-chart-preset-menu-item">
                              <span>{{ option.labelKey ? $t(option.labelKey) : option.name }}</span>
                              <a-icon v-if="isChartPresetIndicatorActive(option.id)" type="check" />
                            </span>
                          </a-menu-item>
                        </a-menu>
                      </a-dropdown>
                    </div>
                    <div class="ide-toolbar-group ide-toolbar-group--tf">
                      <span class="ide-toolbar-label">{{ $t('indicatorIde.toolbar.timeframe') }}</span>
                      <a-radio-group
                        v-model="timeframe"
                        button-style="solid"
                        size="small"
                        class="tf-group ide-tf-seg ide-tf-seg--chart"
                      >
                        <a-radio-button value="1m">1m</a-radio-button>
                        <a-radio-button value="5m">5m</a-radio-button>
                        <a-radio-button value="15m">15m</a-radio-button>
                        <a-radio-button value="30m">30m</a-radio-button>
                        <a-radio-button value="1H">1H</a-radio-button>
                        <a-radio-button value="4H">4H</a-radio-button>
                        <a-radio-button value="1D">1D</a-radio-button>
                        <a-radio-button value="1W">1W</a-radio-button>
                      </a-radio-group>
                    </div>
                    <div class="ide-toolbar-group ide-toolbar-group--indicator">
                      <span class="ide-toolbar-label">{{ $t('indicatorIde.toolbar.indicator') }}</span>
                      <a-dropdown
                        :trigger="['click']"
                        placement="bottomLeft"
                        :visible="indicatorDropdownVisible"
                        :get-popup-container="chartToolbarGetPopupContainer"
                        @visibleChange="onIndicatorDropdownVisibleChange"
                        :overlay-class-name="isDarkTheme ? 'qd-ui ide-indicator-multiselect-dropdown ide-indicator-multiselect-dropdown--dark' : 'qd-ui ide-indicator-multiselect-dropdown'"
                      >
                        <a-button
                          size="small"
                          class="ide-toolbar-select ide-toolbar-select--indicator ide-indicator-multiselect-trigger"
                          :loading="loadingIndicators"
                        >
                          <span class="ide-indicator-trigger-text">{{ indicatorToolbarSummary }}</span>
                          <a-icon type="down" />
                        </a-button>
                        <div slot="overlay" class="ide-indicator-overlay" @mousedown.stop @click.stop>
                          <div class="ide-indicator-overlay-hint">{{ $t('indicatorIde.chartPickHint') }}</div>
                          <div class="ide-indicator-search-wrap">
                            <a-input
                              ref="indicatorSearchInput"
                              v-model="indicatorSearchQuery"
                              size="small"
                              allow-clear
                              :placeholder="$t('community.searchPlaceholder')"
                              :aria-label="$t('community.searchPlaceholder')"
                              @mousedown.stop
                              @click.stop
                              @keydown.stop
                            >
                              <a-icon slot="prefix" type="search" />
                            </a-input>
                          </div>
                          <button v-if="marketplaceEnabled" type="button" class="ide-indicator-market-entry" @click="openIndicatorMarketPicker">
                            <span><a-icon type="shop" /> {{ $t('indicatorIde.marketPicker.open') }}</span>
                            <a-icon type="right" />
                          </button>
                          <a-spin v-if="loadingIndicators" size="small" style="padding: 12px;" />
                          <div v-else-if="!indicators.length" class="ide-indicator-overlay-empty">{{ $t('indicatorIde.noIndicatorsYet') }}</div>
                          <div v-else-if="!filteredIndicators.length" class="ide-indicator-overlay-empty">{{ $t('aiAssetAnalysis.search.noResults') }}</div>
                          <div v-else class="ide-indicator-overlay-list">
                            <div
                              v-for="ind in filteredIndicators"
                              :key="'ind-row-' + ind.id"
                              class="ide-indicator-row"
                            >
                              <a-checkbox
                                :checked="(chartVisibleIndicatorIds || []).some(x => Number(x) === Number(ind.id))"
                                @change="e => onChartIndicatorCheckChange(ind.id, e.target.checked)"
                              />
                              <span
                                class="ide-indicator-name"
                                :class="{ active: Number(selectedIndicatorId) === Number(ind.id) }"
                                @click="selectEditorIndicator(ind.id)"
                              >{{ indicatorDisplayName(ind) }}</span>
                              <a-tag
                                v-if="Number(ind.is_buy) === 1"
                                color="purple"
                                class="ide-indicator-purchased-tag"
                              >{{ $t('indicatorIde.purchasedBadge') }}</a-tag>
                            </div>
                          </div>
                        </div>
                      </a-dropdown>
                    </div>
                    <div class="ide-toolbar-group ide-toolbar-group--params">
                      <span class="ide-toolbar-label">{{ $t('indicatorIde.paramPanel.shortTitle') }}</span>
                      <a-button
                        size="small"
                        class="ide-param-trigger"
                        :type="currentIndicatorParamSpecs.length ? 'primary' : 'default'"
                        :disabled="!selectedIndicatorId"
                        :title="$t('indicatorIde.paramPanel.button')"
                        :aria-label="$t('indicatorIde.paramPanel.button')"
                        @click="openIndicatorParamsDrawer"
                      >
                        <span>{{ $t('indicatorIde.paramPanel.button') }}</span>
                        <span v-if="currentIndicatorParamSpecs.length" class="ide-param-count">{{ currentIndicatorParamSpecs.length }}</span>
                      </a-button>
                    </div>
                  </div>
                </div>
                <div class="chart-panel-inner">
                  <div class="ide-chart-layout" :class="`ide-chart-layout--${chartLayoutMode}`">
                    <div
                      v-for="(pane, paneIndex) in visibleChartPanes"
                      :key="pane.id"
                      class="ide-chart-pane"
                      :class="{ active: pane.id === activeChartPaneId }"
                      @mousedown="activateChartPane(pane.id)"
                    >
                      <button
                        type="button"
                        class="ide-chart-pane-header"
                        :aria-label="$t('indicatorIde.multiChart.activatePane', { n: paneIndex + 1 })"
                        @click.stop="activateChartPane(pane.id)"
                      >
                        <span class="ide-chart-pane-index">{{ paneIndex + 1 }}</span>
                        <strong>{{ pane.symbol }}</strong>
                        <span v-if="pane.market === 'Crypto'" class="ide-chart-pane-context">
                          {{ String(pane.exchangeId || '').toUpperCase() }} · {{ $t(pane.marketType === 'swap' ? 'marketContext.swap' : 'marketContext.spot') }}
                        </span>
                        <span class="ide-chart-pane-timeframe">{{ pane.timeframe }}</span>
                        <span v-if="pane.activeIndicators && pane.activeIndicators.length" class="ide-chart-pane-indicators">
                          {{ $t('indicatorIde.multiChart.indicatorCount', { n: pane.activeIndicators.length }) }}
                        </span>
                      </button>
                      <div class="ide-chart-pane-body">
                        <kline-chart
                          :ref="chartPaneRefName(pane.id)"
                          :symbol="pane.symbol"
                          :market="pane.market"
                          :exchange-id="pane.market === 'Crypto' ? pane.exchangeId : ''"
                          :market-type="pane.market === 'Crypto' ? pane.marketType : 'spot'"
                          :instrument-id="pane.market === 'Crypto' ? pane.instrumentId : ''"
                          :timeframe="pane.timeframe"
                          :theme="chartTheme"
                          :candle-type="pane.candleType"
                          :activeIndicators="pane.activeIndicators"
                          :quick-trade-positions="pane.id === activeChartPaneId ? quickTradeChartPositions : []"
                          :show-indicator-library-trigger="false"
                          :userId="userId"
                          :realtime-enabled="Boolean(pane.symbol)"
                          @indicator-toggle="payload => handlePaneIndicatorToggle(pane.id, payload)"
                          @price-change="payload => handlePanePriceChange(pane.id, payload)"
                        />
                      </div>
                    </div>
                  </div>
                </div>
                <section
                  v-if="liveTradingEnabled && quickTradeDrawerVisible"
                  ref="quickTradeFloat"
                  class="ide-quick-float"
                  :class="{
                    'is-minimized': quickTradeMinimized,
                    'is-pinned': quickTradePinned,
                    'is-dragging': quickTradeDragging,
                    'is-resizing': quickTradeResizing
                  }"
                  :style="quickTradeFloatingStyle"
                >
                  <div class="ide-quick-float__body">
                    <quick-trade-panel
                      key="ide-floating-qt"
                      embedded
                      embedded-ide
                      embedded-dock
                      side-dock
                      floating-console
                      :console-minimized="quickTradeMinimized"
                      :visible="true"
                      :symbol="qtSymbol"
                      :asset-id="currentAssetId"
                      :preset-side="qtSide"
                      :preset-price="qtPrice"
                      source="indicator"
                      :market="market"
                      :exchange-id="market === 'Crypto' ? cryptoExchangeId : ''"
                      symbol-locked
                      :market-type="market === 'Crypto' ? cryptoMarketType : 'spot'"
                      :available-market-types="availableCryptoMarketTypes"
                      :instrument-id="market === 'Crypto' ? currentInstrumentId : ''"
                      :product-type="market === 'Crypto' ? currentProductType : ''"
                      :api-family="market === 'Crypto' ? currentApiFamily : ''"
                      :overlay-get-container="ideQtOverlayGetContainer"
                      @order-success="onQuickTradeSuccess"
                      @update:symbol="handleQuickTradeSymbolChange"
                      @exchange-change="handleQuickTradeExchangeChange"
                      @market-type-change="handleCryptoMarketTypeChange"
                      @position-overlay-change="handleQuickTradePositionOverlayChange"
                    >
                      <template #console-header="consoleState">
                        <header class="ide-quick-float__titlebar" @mousedown="startQuickTradeDrag">
                          <div class="ide-quick-float__identity">
                            <span class="ide-quick-float__brand"><a-icon type="thunderbolt" theme="filled" /> {{ $t('quickTrade.title') }}</span>
                            <span v-if="!quickTradeMinimized" class="ide-quick-float__symbol">{{ market === 'Crypto' ? `${cryptoExchangeId.toUpperCase()} · ${qtSymbol}` : `${qtSymbol} · ${$t(market === 'Futures' ? 'marketContext.product.futures' : 'marketContext.spot')}` }}</span>
                          </div>
                          <div v-if="market === 'Crypto' && !quickTradeMinimized && consoleState.canSwitchMarketType" class="ide-quick-float__modes" @mousedown.stop>
                            <button type="button" :class="{ active: consoleState.tradeMode === 'spot' }" @click="consoleState.selectTradeMode('spot')">{{ $t('quickTrade.spot') }}</button>
                            <button type="button" :class="{ active: consoleState.tradeMode === 'swap' }" @click="consoleState.selectTradeMode('swap')">{{ $t('quickTrade.contractBadge') }}</button>
                          </div>
                          <span v-if="consoleState.connected && !quickTradeMinimized" class="ide-quick-float__connected"><a-badge status="success" />{{ $t('quickTrade.connected') }}</span>
                          <div class="ide-quick-float__actions" @mousedown.stop>
                            <a-tooltip :title="quickTradePinned ? $t('quickTrade.floating.unpin') : $t('quickTrade.floating.pin')">
                              <button type="button" :class="{ active: quickTradePinned }" :aria-label="quickTradePinned ? $t('quickTrade.floating.unpin') : $t('quickTrade.floating.pin')" :aria-pressed="quickTradePinned ? 'true' : 'false'" @click="toggleQuickTradePin"><a-icon type="pushpin" theme="filled" /></button>
                            </a-tooltip>
                            <a-tooltip :title="quickTradeMinimized ? $t('quickTrade.floating.restore') : $t('quickTrade.floating.minimize')">
                              <button type="button" :aria-label="quickTradeMinimized ? $t('quickTrade.floating.restore') : $t('quickTrade.floating.minimize')" @click="quickTradeMinimized = !quickTradeMinimized"><a-icon :type="quickTradeMinimized ? 'border' : 'minus'" /></button>
                            </a-tooltip>
                            <a-tooltip :title="$t('indicatorIde.hideQuickTrade')">
                              <button type="button" :aria-label="$t('indicatorIde.hideQuickTrade')" @click="closeQuickTradeFloat"><a-icon type="close" /></button>
                            </a-tooltip>
                          </div>
                        </header>
                      </template>
                    </quick-trade-panel>
                  </div>
                  <template v-if="!quickTradeMinimized">
                    <span class="ide-quick-float__resize ide-quick-float__resize--east" aria-hidden="true" @mousedown.stop.prevent="startQuickTradeResize($event, 'east')" />
                    <span class="ide-quick-float__resize ide-quick-float__resize--south" aria-hidden="true" @mousedown.stop.prevent="startQuickTradeResize($event, 'south')" />
                    <span class="ide-quick-float__resize ide-quick-float__resize--corner" aria-hidden="true" @mousedown.stop.prevent="startQuickTradeResize($event, 'corner')" />
                  </template>
                </section>
                <button
                  v-else-if="liveTradingEnabled"
                  type="button"
                  class="ide-quick-float-launcher"
                  :title="$t('indicatorIde.showQuickTrade')"
                  :aria-label="$t('indicatorIde.showQuickTrade')"
                  @click="toggleQuickTradeDrawer"
                >
                  <a-icon type="thunderbolt" theme="filled" />
                  <span>{{ $t('quickTrade.title') }}</span>
                </button>
              </div>
            </div>
          </div>
        </div>

        <button
          v-if="codeDrawerVisible && !selectedIndicatorCodeHidden && (!liveTradingEnabled || !quickTradeDrawerVisible || quickTradeMinimized)"
          v-show="!aiPanelExpanded"
          ref="indicatorAiLauncher"
          class="indicator-ai-launcher"
          type="button"
          aria-haspopup="dialog"
          aria-controls="indicator-ai-dialog"
          :aria-busy="aiGenerating ? 'true' : 'false'"
          :aria-expanded="aiPanelExpanded ? 'true' : 'false'"
          @click="openIndicatorAiPanel"
        >
          <a-icon v-if="aiGenerating" type="loading" spin />
          <QuantCatIcon v-else />
          <span>{{ $t('indicatorIde.aiCollaborate') }}</span>
        </button>

        <div
          v-show="codeDrawerVisible && !selectedIndicatorCodeHidden && aiPanelExpanded"
          id="indicator-ai-dialog"
          ref="indicatorAiDialog"
          role="dialog"
          tabindex="-1"
          :aria-label="$t('indicatorIde.aiCollaborate')"
          class="ai-workspace-section indicator-ai-floating"
          @keydown.esc.stop="closeIndicatorAiPanel"
        >

          <!-- Indicator-bound AI collaboration workspace -->
          <div ref="aiGeneratorPanel" class="ai-gen-panel">
            <div class="ai-gen-header">
              <a-icon type="code" />
              <span>{{ $t('indicatorIde.aiCollaborate') }}</span>
              <span v-if="selectedIndicatorId && !selectedIndicatorCodeHidden" class="ai-memory-badge">
                <a-icon type="link" /> {{ $t('indicatorIde.aiMemoryActive') }}
              </span>
              <a-button
                v-if="aiMessages.length || aiCandidate"
                type="link"
                size="small"
                class="ai-clear-button"
                :disabled="aiGenerating"
                @click.stop="clearAiWorkspace"
              >{{ $t('indicatorIde.aiClearConversation') }}</a-button>
              <a-button
                size="small"
                class="indicator-ai-close"
                :title="$t('common.close')"
                :aria-label="$t('common.close')"
                @click="closeIndicatorAiPanel"
              ><a-icon type="close" /></a-button>
            </div>
            <div
              v-show="aiPanelExpanded"
              class="ai-gen-body"
              :class="{ 'is-empty': !aiWorkspaceLoading && !aiMessages.length }"
            >
              <div v-if="!selectedIndicatorId || selectedIndicatorCodeHidden" class="ai-workspace-blocked">
                <a-icon :type="selectedIndicatorCodeHidden ? 'lock' : 'save'" />
                <span>{{ selectedIndicatorCodeHidden ? $t('indicatorIde.aiHiddenSourceUnavailable') : $t('indicatorIde.aiNoSavedIndicator') }}</span>
              </div>
              <template v-else>
                <div ref="aiConversation" class="ai-conversation">
                  <div v-if="aiWorkspaceLoading" class="ai-workspace-loading"><a-icon type="loading" spin /></div>
                  <div v-else-if="!aiMessages.length" class="ai-conversation-empty">
                    <div class="ai-conversation-empty__intro">
                      <a-icon type="code" />
                      <div class="ai-conversation-empty__copy">
                        <strong>{{ $t('indicatorIde.aiConversationEmptyTitle') }}</strong>
                      </div>
                    </div>
                    <div class="ai-quick-prompts">
                      <button v-for="item in aiQuickPrompts" :key="item.label" type="button" @click="useAiQuickPrompt(item)">
                        <span>{{ item.label }}</span>
                      </button>
                    </div>
                  </div>
                  <div
                    v-for="messageItem in aiMessages"
                    :key="messageItem.localId || messageItem.id"
                    :class="[
                      'ai-message',
                      `ai-message--${messageItem.role || 'assistant'}`,
                      { 'ai-message--has-candidate': isActiveAiCandidateMessage(messageItem) }
                    ]"
                  >
                    <div class="ai-message__role">
                      {{ messageItem.role === 'user' ? $t('indicatorIde.aiYou') : 'AI' }}
                      <span v-if="messageItem.role !== 'user' && messageItem.message_type === 'discussion'" class="ai-message__badge">{{ $t('indicatorIde.aiDiscussionBadge') }}</span>
                      <span v-else-if="messageItem.role !== 'user' && messageItem.message_type === 'candidate'" class="ai-message__badge ai-message__badge--candidate">{{ $t('indicatorIde.aiCandidateBadge') }}</span>
                    </div>
                    <div class="ai-message__content" v-html="renderAiMessage(messageItem)" />
                    <AiMessageFooter v-if="messageItem.role !== 'user'" :usage="messageItem.ai_usage" :content="aiMessageText(messageItem)" />
                    <div
                      v-if="isActiveAiCandidateMessage(messageItem)"
                      class="ai-message-candidate"
                      :class="{ 'ai-message-candidate--warning': !aiCandidateValidationPassed }"
                    >
                      <div class="ai-message-candidate__status">
                        <a-icon :type="aiCandidateValidationPassed ? 'check-circle' : 'exclamation-circle'" />
                        <span>{{ aiCandidateValidationPassed ? $t('indicatorIde.aiCandidateValid') : $t('indicatorIde.aiCandidateNeedsReview') }}</span>
                      </div>
                      <div class="ai-candidate-actions">
                        <a-button size="small" @click="previewAiCandidate"><a-icon type="eye" /> {{ $t('indicatorIde.aiPreview') }}</a-button>
                        <a-button size="small" type="primary" :disabled="!aiCandidateValidationPassed" @click="applyAiCandidate"><a-icon type="check" /> {{ $t('indicatorIde.aiApply') }}</a-button>
                        <a-button size="small" type="link" @click="discardAiCandidate">{{ $t('indicatorIde.aiDiscard') }}</a-button>
                      </div>
                    </div>
                  </div>
                  <div v-if="aiGenerating" class="ai-message ai-message--assistant ai-message--thinking">
                    <div class="ai-message__role">AI</div>
                    <div class="ai-message__content"><a-icon type="loading" spin /> {{ $t('indicatorIde.aiThinking') }}</div>
                  </div>
                </div>

                <AiComposer
                  ref="indicatorAiPrompt"
                  v-model="aiPrompt"
                  class="indicator-ai-composer"
                  :placeholder="$t('indicatorIde.aiPromptPlaceholder')"
                  :loading="aiGenerating"
                  @input="aiInteractionMode = 'auto'"
                  @submit="handleAIGenerate">
                  <AiModelSelect slot="model" v-model="aiSelectedModel" :reasoning.sync="aiReasoning" allow-reasoning :disabled="aiGenerating" />
                </AiComposer>
              </template>
            </div>
          </div>
        </div>
      </div>

    </div>

    <!-- Add symbol modal -->
    <add-watchlist-modal
      :visible="showAddModal"
      :markets="ideAddMarketKeys"
      :watchlist="watchlist"
      :initial-market="market"
      @close="showAddModal = false"
      @added="reloadWatchlistOnly"
    />

    <a-modal
      :title="$t('indicatorIde.paramPanel.title')"
      :visible="paramDrawerVisible"
      :width="760"
      :footer="null"
      centered
      :get-container="ideModalGetContainer"
      :wrap-class-name="isDarkTheme ? 'qd-ui ide-modal-wrap ide-modal-wrap--dark ide-param-modal-wrap' : 'qd-ui ide-modal-wrap ide-param-modal-wrap'"
      @cancel="paramDrawerVisible = false"
    >
      <div class="ide-param-drawer">
        <div class="ide-param-drawer__hero">
          <div>
            <span>{{ $t('indicatorIde.paramPanel.currentIndicator') }}</span>
            <strong>{{ selectedIndicatorDisplayName }}</strong>
          </div>
          <a-tag :color="selectedIndicatorCodeHidden ? 'gold' : 'green'">
            {{ selectedIndicatorCodeHidden ? $t('indicatorIde.paramPanel.hiddenSource') : $t('indicatorIde.paramPanel.visibleSource') }}
          </a-tag>
        </div>

        <a-empty
          v-if="!currentIndicatorParamSpecs.length"
          class="ide-param-empty"
          :description="$t('indicatorIde.paramPanel.noParams')"
        />

        <div v-else class="ide-param-list">
          <div
            v-for="spec in currentIndicatorParamSpecs"
            :key="spec.name"
            class="ide-param-item"
          >
            <div class="ide-param-item__head">
              <div>
                <strong>{{ spec.label || spec.name }}</strong>
                <code>{{ spec.name }}</code>
              </div>
              <a-tag size="small">{{ spec.type }}</a-tag>
            </div>
            <p v-if="spec.description" class="ide-param-item__desc">{{ spec.description }}</p>

            <a-switch
              v-if="spec.type === 'bool'"
              :checked="!!indicatorParamDraft[spec.name]"
              @change="val => onIndicatorParamDraftChange(spec, val)"
            />
            <a-select
              v-else-if="spec.values && spec.values.length"
              :value="indicatorParamDraft[spec.name]"
              size="small"
              class="ide-param-item__control"
              @change="val => onIndicatorParamDraftChange(spec, val)"
            >
              <a-select-option
                v-for="opt in spec.values"
                :key="String(opt)"
                :value="opt"
              >{{ opt }}</a-select-option>
            </a-select>
            <a-input-number
              v-else-if="spec.type === 'int' || spec.type === 'float'"
              :value="indicatorParamDraft[spec.name]"
              :min="spec.min"
              :max="spec.max"
              :step="spec.step || (spec.type === 'int' ? 1 : 0.1)"
              :precision="spec.type === 'int' ? 0 : undefined"
              class="ide-param-item__control"
              size="small"
              @change="val => onIndicatorParamDraftChange(spec, val)"
            />
            <a-input
              v-else
              :value="indicatorParamDraft[spec.name]"
              class="ide-param-item__control"
              size="small"
              @change="e => onIndicatorParamDraftChange(spec, e.target.value)"
            />

            <div class="ide-param-item__meta">
              <span>{{ $t('indicatorIde.paramPanel.defaultValue') }}: <b>{{ formatIndicatorParamValue(spec.defaultValue) }}</b></span>
              <span v-if="spec.rangeText">{{ spec.rangeText }}</span>
            </div>
          </div>
        </div>

        <div class="ide-param-drawer__footer">
          <div class="ide-param-drawer__secondary-actions">
            <a-button class="ide-param-action-btn ide-param-action-btn--quiet" size="small" @click="resetIndicatorParamsToDeclared">
              <a-icon type="reload" />
              {{ $t('indicatorIde.paramPanel.reset') }}
            </a-button>
            <a-button
              class="ide-param-action-btn ide-param-action-btn--quiet"
              size="small"
              :disabled="!currentIndicatorParamSpecs.length"
              @click="saveIndicatorParamDefaults"
            >
              <a-icon type="save" />
              {{ $t('indicatorIde.paramPanel.saveDefault') }}
            </a-button>
            <a-tooltip :title="selectedIndicatorCodeHidden ? $t('indicatorIde.paramPanel.writeBlockedHidden') : $t('indicatorIde.paramPanel.writeBackHint')">
              <a-button
                class="ide-param-action-btn ide-param-action-btn--secondary"
                size="small"
                :disabled="!currentIndicatorParamSpecs.length || selectedIndicatorCodeHidden"
                @click="writeIndicatorParamsToCode"
              >
                <a-icon type="edit" />
                {{ $t('indicatorIde.paramPanel.writeBack') }}
              </a-button>
            </a-tooltip>
          </div>
          <a-button
            type="primary"
            class="ide-param-action-btn ide-param-action-btn--apply"
            size="small"
            :disabled="!currentIndicatorParamSpecs.length"
            @click="applyIndicatorParams"
          >
            <a-icon type="play-circle" />
            {{ $t('indicatorIde.paramPanel.apply') }}
          </a-button>
        </div>
      </div>
    </a-modal>

    <a-modal
      :title="$t('indicatorIde.signalAlert.title')"
      :visible="signalAlertModalVisible"
      :width="880"
      :footer="null"
      centered
      :get-container="ideModalGetContainer"
      :wrap-class-name="isDarkTheme ? 'qd-ui ide-modal-wrap ide-modal-wrap--dark ide-signal-alert-modal-wrap' : 'qd-ui ide-modal-wrap ide-signal-alert-modal-wrap'"
      @cancel="closeSignalAlertModal"
    >
      <div class="ide-signal-alert-modal">
        <a-tabs v-model="signalAlertActiveTab" class="ide-signal-alert-tabs">
          <a-tab-pane key="create" :tab="signalAlertEditingId ? $t('indicatorIde.signalAlert.editCondition') : $t('indicatorIde.signalAlert.setupCondition')">
            <div class="signal-alert-current-card">
              <div>
                <span>{{ $t('indicatorIde.signalAlert.currentIndicator') }}</span>
                <strong>{{ selectedIndicatorDisplayName }}</strong>
              </div>
              <a-tag
                class="signal-alert-source-tag"
                :class="selectedIndicatorCodeHidden ? 'signal-alert-source-tag--hidden' : 'signal-alert-source-tag--visible'"
              >
                {{ selectedIndicatorCodeHidden ? $t('indicatorIde.signalAlert.sourceHidden') : $t('indicatorIde.signalAlert.sourceVisible') }}
              </a-tag>
            </div>

            <div class="signal-alert-form-grid">
              <div class="signal-alert-field signal-alert-field--wide">
                <label>{{ $t('indicatorIde.signalAlert.selectSymbol') }}</label>
                <a-select
                  v-model="signalAlertForm.watchlistKey"
                  size="small"
                  show-search
                  :filter-option="filterWatchlistOption"
                  option-filter-prop="children"
                  :get-popup-container="ideModalGetContainer"
                  @change="onSignalAlertWatchlistChange"
                >
                  <a-select-option
                    v-for="w in signalAlertWatchlistOptions"
                    :key="`${w.market}:${w.symbol}`"
                    :value="`${w.market}:${w.symbol}`"
                  >
                    <span class="wl-opt-tag" :class="'wl-mkt-' + (w.market || '').toLowerCase()">{{ marketLabel(w.market) }}</span>
                    <strong class="wl-opt-symbol">{{ w.symbol }}</strong>
                    <span v-if="w.name" class="wl-opt-name">{{ w.name }}</span>
                  </a-select-option>
                </a-select>
              </div>
              <div class="signal-alert-field">
                <label>{{ $t('indicatorIde.signalAlert.timeframe') }}</label>
                <a-select v-model="signalAlertForm.timeframe" size="small" :get-popup-container="ideModalGetContainer">
                  <a-select-option v-for="tf in signalAlertTimeframes" :key="tf" :value="tf">{{ tf }}</a-select-option>
                </a-select>
              </div>
            </div>

            <div class="signal-alert-block">
              <div class="signal-alert-block__head">
                <strong>{{ $t('indicatorIde.signalAlert.triggerSignals') }}</strong>
                <span>{{ $t('indicatorIde.signalAlert.triggerHint') }}</span>
              </div>
              <a-checkbox-group v-model="signalAlertForm.signalKeys" class="signal-alert-check-grid">
                <a-checkbox
                  v-for="opt in signalAlertSignalOptions"
                  :key="opt.key"
                  :value="opt.key"
                >{{ opt.label }}</a-checkbox>
              </a-checkbox-group>
            </div>

            <div class="signal-alert-block">
              <div class="signal-alert-block__head">
                <strong>{{ $t('indicatorIde.signalAlert.channels') }}</strong>
                <span>{{ $t('indicatorIde.signalAlert.channelsHint') }}</span>
              </div>
              <div class="signal-alert-delivery-row">
                <a-checkbox-group v-model="signalAlertForm.channels" class="signal-alert-channel-row">
                  <a-checkbox value="browser">{{ $t('indicatorIde.signalAlert.browser') }}</a-checkbox>
                  <a-checkbox value="email">{{ $t('indicatorIde.signalAlert.email') }}</a-checkbox>
                  <a-checkbox value="telegram">{{ $t('indicatorIde.signalAlert.telegram') }}</a-checkbox>
                  <a-checkbox value="webhook">{{ $t('indicatorIde.signalAlert.webhook') }}</a-checkbox>
                </a-checkbox-group>
                <IndicatorSignalSound v-if="signalAlertForm.channels.includes('browser')" compact />
              </div>
              <div v-if="signalAlertForm.channels.includes('email')" class="signal-alert-target-row">
                <a-input v-model="signalAlertForm.email" :placeholder="$t('indicatorIde.signalAlert.emailPlaceholder')" />
              </div>
              <div v-if="signalAlertForm.channels.includes('telegram')" class="signal-alert-target-row signal-alert-target-row--split">
                <a-input v-model="signalAlertForm.telegramChatId" :placeholder="$t('indicatorIde.signalAlert.telegramChatIdPlaceholder')" />
                <a-input v-model="signalAlertForm.telegramBotToken" :placeholder="$t('indicatorIde.signalAlert.telegramBotTokenPlaceholder')" />
              </div>
              <div v-if="signalAlertForm.channels.includes('webhook')" class="signal-alert-target-row">
                <a-input v-model="signalAlertForm.webhookUrl" :placeholder="$t('indicatorIde.signalAlert.webhookUrlPlaceholder')" />
              </div>
            </div>

            <div class="signal-alert-actions">
              <a-button :disabled="signalAlertSaving" @click="resetSignalAlertForm">
                <a-icon type="reload" />
                <span>{{ $t('indicatorIde.signalAlert.reset') }}</span>
              </a-button>
              <a-button type="primary" :loading="signalAlertSaving" @click="submitSignalAlertTask">
                <a-icon v-if="!signalAlertSaving" :type="signalAlertEditingId ? 'save' : 'plus'" />
                <span>{{ signalAlertEditingId ? $t('indicatorIde.signalAlert.saveChanges') : $t('indicatorIde.signalAlert.createTask') }}</span>
              </a-button>
            </div>
          </a-tab-pane>
          <a-tab-pane key="tasks" :tab="$t('indicatorIde.signalAlert.activeTasks')">
            <a-spin :spinning="signalAlertLoading">
              <a-empty v-if="!signalAlertTasks.length" :description="$t('indicatorIde.signalAlert.emptyTasks')" />
              <div v-else class="signal-alert-task-list">
                <div
                  v-for="task in signalAlertTasks"
                  :key="task.id"
                  class="signal-alert-task-card"
                  :class="{ paused: task.status === 'paused' }"
                >
                  <div class="signal-alert-task-card__main">
                    <div class="signal-alert-task-card__title">
                      <strong>{{ task.indicator_name || selectedIndicatorDisplayName }}</strong>
                      <a-tag :color="task.status === 'running' ? 'green' : 'orange'">{{ task.status === 'running' ? $t('indicatorIde.signalAlert.running') : $t('indicatorIde.signalAlert.paused') }}</a-tag>
                    </div>
                    <div class="signal-alert-task-card__meta">
                      <span>{{ task.market }} · {{ task.symbol }} · {{ task.timeframe }}</span>
                      <span>{{ $t('indicatorIde.signalAlert.triggerCount', { count: task.trigger_count || 0 }) }}</span>
                      <span v-if="task.last_error" class="danger">{{ $t('indicatorIde.signalAlert.error', { error: task.last_error }) }}</span>
                    </div>
                    <div class="signal-alert-task-card__chips">
                      <a-tag v-for="key in (task.signal_keys || [])" :key="key">{{ signalAlertKeyLabel(key) }}</a-tag>
                      <a-tag v-for="ch in (task.channels || [])" :key="ch" color="blue">{{ signalAlertChannelLabel(ch) }}</a-tag>
                    </div>
                  </div>
                  <div class="signal-alert-task-card__actions">
                    <a-button size="small" @click="editSignalAlertTask(task)">{{ $t('indicatorIde.signalAlert.edit') }}</a-button>
                    <a-button size="small" @click="toggleSignalAlertTask(task)">
                      {{ task.status === 'running' ? $t('indicatorIde.signalAlert.pause') : $t('indicatorIde.signalAlert.resume') }}
                    </a-button>
                    <a-button size="small" @click="testSignalAlertTask(task)">{{ $t('indicatorIde.signalAlert.test') }}</a-button>
                    <a-button size="small" type="danger" ghost @click="deleteSignalAlertTask(task)">{{ $t('indicatorIde.signalAlert.delete') }}</a-button>
                  </div>
                </div>
              </div>
            </a-spin>
          </a-tab-pane>
        </a-tabs>
      </div>
    </a-modal>

    <a-drawer
      :title="$t('indicatorIde.codeVersionHistory')"
      :visible="showCodeVersionDrawer"
      :width="560"
      :get-container="ideModalGetContainer"
      :wrap-class-name="isDarkTheme ? 'qd-ui ide-drawer-wrap ide-drawer-wrap--dark' : 'qd-ui ide-drawer-wrap'"
      @close="closeCodeVersionDrawer"
    >
      <div class="code-version-toolbar">
        <span>{{ selectedIndicatorDisplayName }}</span>
        <a-button size="small" icon="reload" :loading="codeVersionLoading" @click="loadCodeVersions">
          {{ $t('dashboard.indicator.backtest.historyRefresh') }}
        </a-button>
      </div>
      <a-spin :spinning="codeVersionLoading">
        <a-empty v-if="!codeVersions.length" :description="$t('indicatorIde.codeVersionEmpty')" />
        <div v-else class="code-version-list">
          <div v-for="item in codeVersions" :key="item.id" class="code-version-item">
            <div class="code-version-item__main">
              <strong>{{ $t('indicatorIde.codeVersionNo', { version: item.version_no }) }}</strong>
              <span>{{ formatCodeVersionTime(item.created_at) }}</span>
              <small>{{ item.name || selectedIndicatorObj && selectedIndicatorObj.name || '' }}</small>
            </div>
            <div class="code-version-item__actions">
              <a-button size="small" :loading="previewingCodeVersionId === item.id" @click="previewCodeVersion(item)">
                {{ $t('indicatorIde.codeVersionPreview') }}
              </a-button>
              <a-button size="small" type="primary" :loading="restoringCodeVersionId === item.id" @click="confirmRestoreCodeVersion(item)">
                {{ $t('indicatorIde.codeVersionRestore') }}
              </a-button>
            </div>
          </div>
        </div>
      </a-spin>
    </a-drawer>

    <a-modal
      :visible="!!codeVersionPreview"
      :footer="null"
      :width="'min(880px, 92vw)'"
      :destroy-on-close="true"
      :get-container="ideModalGetContainer"
      :wrap-class-name="isDarkTheme ? 'qd-ui indicator-version-preview-modal indicator-version-preview-modal--dark' : 'qd-ui indicator-version-preview-modal'"
      @cancel="closeCodeVersionPreview"
    >
      <template slot="title">
        <span class="code-version-preview__title">
          <a-icon type="code" />
          {{ codeVersionPreview ? $t('indicatorIde.codeVersionPreviewTitle', { version: codeVersionPreview.version_no }) : $t('indicatorIde.codeVersionPreview') }}
        </span>
      </template>
      <div v-if="codeVersionPreview" class="code-version-preview">
        <div class="code-version-preview__meta">
          <div>
            <span class="code-version-preview__badge">{{ $t('indicatorIde.codeVersionNo', { version: codeVersionPreview.version_no }) }}</span>
            <strong>{{ codeVersionPreview.name || selectedIndicatorDisplayName }}</strong>
          </div>
          <span class="code-version-preview__time">{{ formatCodeVersionTime(codeVersionPreview.created_at) }}</span>
        </div>
        <div class="code-version-viewer">
          <div v-for="(line, index) in codeVersionPreviewLines" :key="index" class="code-version-viewer__line">
            <span class="code-version-viewer__number">{{ index + 1 }}</span>
            <code>{{ line || ' ' }}</code>
          </div>
        </div>
      </div>
    </a-modal>
    <a-modal
      :title="publishIndicator && publishIndicator.publish_to_community ? $t('dashboard.indicator.publish.editTitle') : $t('dashboard.indicator.publish.title')"
      :visible="showPublishModal"
      :width="620"
      :confirmLoading="publishing"
      :okText="publishIndicator && publishIndicator.publish_to_community ? $t('dashboard.indicator.publish.update') : $t('dashboard.indicator.publish.confirm')"
      :cancelText="$t('dashboard.indicator.editor.cancel')"
      :get-container="ideModalGetContainer"
      :wrap-class-name="isDarkTheme ? 'qd-ui ide-modal-wrap ide-modal-wrap--dark ide-publish-modal-wrap' : 'qd-ui ide-modal-wrap ide-publish-modal-wrap'"
      @ok="handleConfirmPublish"
      @cancel="showPublishModal = false; publishIndicator = null"
    >
      <div class="publish-form publish-market-form">
        <div class="publish-summary-card">
          <div class="publish-summary-icon">
            <a-icon type="shop" />
          </div>
          <div class="publish-summary-main">
            <div class="publish-summary-label">{{ $t('dashboard.indicator.publish.title') }}</div>
            <div class="publish-summary-name">{{ publishIndicator && publishIndicator.name }}</div>
          </div>
          <a-tag class="publish-summary-tag">{{ $t('community.title') }}</a-tag>
        </div>

        <div class="publish-note">
          <a-icon type="info-circle" />
          <span>{{ $t('dashboard.indicator.publish.hint') }}</span>
        </div>

        <div class="publish-section">
          <div class="publish-section-title">{{ $t('dashboard.indicator.publish.pricingType') }}</div>
          <a-radio-group v-model="publishPricingType" class="publish-pricing-group">
            <a-radio-button value="free">
              <a-icon type="gift" />
              {{ $t('dashboard.indicator.publish.free') }}
            </a-radio-button>
            <a-radio-button value="paid">
              <a-icon type="pay-circle" />
              {{ $t('dashboard.indicator.publish.paid') }}
            </a-radio-button>
          </a-radio-group>
          <div v-if="publishPricingType === 'paid'" class="publish-price-box">
            <div class="field-label">{{ $t('dashboard.indicator.publish.price') }}</div>
            <a-input-number v-model="publishPrice" :min="0" :precision="2" class="publish-price-input" />
          </div>
        </div>

        <div class="publish-option-grid">
          <div class="publish-option-card" :class="{ active: publishVipFree }">
            <div class="publish-option-head">
              <span>{{ $t('dashboard.indicator.publish.vipFree') }}</span>
              <a-switch v-model="publishVipFree" />
            </div>
            <div class="publish-hint">{{ $t('dashboard.indicator.publish.vipFreeHint') }}</div>
          </div>
          <div class="publish-option-card" :class="{ active: publishCodeHidden }">
            <div class="publish-option-head">
              <span>{{ $t('dashboard.indicator.publish.hideCode') }}</span>
              <a-switch v-model="publishCodeHidden" />
            </div>
            <div class="publish-hint">{{ $t('dashboard.indicator.publish.hideCodeHint') }}</div>
          </div>
        </div>

        <div class="publish-section">
          <div class="publish-section-title">{{ $t('dashboard.indicator.publish.description') }}</div>
          <a-textarea
            v-model="publishDescription"
            :rows="4"
            class="publish-description-input"
            :placeholder="$t('dashboard.indicator.publish.descriptionPlaceholder')"
          />
        </div>

        <div v-if="publishIndicator && publishIndicator.publish_to_community" class="publish-unpublish-row">
          <a-button type="danger" ghost @click="handleUnpublish" :loading="unpublishing">
            {{ $t('dashboard.indicator.publish.unpublish') }}
          </a-button>
        </div>
      </div>
    </a-modal>
    <a-modal
      :title="$t('indicatorIde.saveAsModalTitle')"
      :visible="showSaveAsModal"
      :confirmLoading="savingAs"
      :okText="$t('indicatorIde.saveAsConfirm')"
      :cancelText="$t('dashboard.indicator.editor.cancel')"
      :get-container="ideModalGetContainer"
      :wrap-class-name="isDarkTheme ? 'qd-ui ide-modal-wrap ide-modal-wrap--dark' : 'qd-ui ide-modal-wrap'"
      @ok="confirmSaveAsIndicator"
      @cancel="showSaveAsModal = false"
    >
      <div class="field-label" style="margin-bottom: 8px;">{{ $t('indicatorIde.saveAsNameLabel') }}</div>
      <a-input
        v-model="saveAsName"
        :placeholder="$t('indicatorIde.saveAsNamePlaceholder')"
        @pressEnter="confirmSaveAsIndicator"
      />
    </a-modal>
    <a-modal
      :title="$t('indicatorIde.aiCandidatePreviewTitle')"
      :visible="aiPreviewVisible"
      :footer="null"
      width="760px"
      :get-container="ideModalGetContainer"
      :wrap-class-name="isDarkTheme ? 'qd-ui ide-modal-wrap ide-modal-wrap--dark ai-candidate-preview-modal' : 'qd-ui ide-modal-wrap ai-candidate-preview-modal'"
      @cancel="aiPreviewVisible = false"
    >
      <div class="ai-preview-toolbar">
        <span>{{ $t('indicatorIde.aiPreviewHint') }}</span>
        <a-button size="small" type="primary" :disabled="!aiCandidateValidationPassed" @click="applyAiCandidate">{{ $t('indicatorIde.aiApply') }}</a-button>
      </div>
      <pre class="ai-candidate-code-preview">{{ (aiCandidate && aiCandidate.code) || '' }}</pre>
    </a-modal>
    <indicator-market-picker
      :visible="indicatorMarketVisible"
      :dark="isDarkTheme"
      :get-container="ideModalGetContainer"
      @close="indicatorMarketVisible = false"
      @acquired="handleMarketIndicatorAcquired"
    />
  </div>
</template>

<script>
import CodeMirror from 'codemirror'
import 'codemirror/lib/codemirror.css'
import 'codemirror/mode/python/python'
import 'codemirror/theme/monokai.css'
import 'codemirror/theme/eclipse.css'
import 'codemirror/addon/edit/closebrackets'
import 'codemirror/addon/edit/matchbrackets'
import 'codemirror/addon/selection/active-line'
import moment from 'moment'
import storage from 'store'
import multiTabEvents from '@/components/MultiTab/events'
import { routeCacheKey } from '@/components/MultiTab/cacheControl.mjs'
import { ACCESS_TOKEN } from '@/store/mutation-types'
import { baseMixin } from '@/store/app-mixin'
import request from '@/utils/request'
import { loadEnabledMarketOptions, firstMarketValue } from '@/utils/marketModules'
import { CRYPTO_EXCHANGE_IDS, marketContextKey, normalizeExchangeId, normalizeMarketType } from '@/utils/marketContext'
import { normalizeEnabledTradingVenues } from '@/utils/tradingVenueConfig'
import { getUserInfo } from '@/api/login'
import { castIndicatorParamValue, parseIndicatorParamSpecs } from '@/utils/indicatorParams.mjs'
import { getNotificationSettings } from '@/api/user'
import { getWatchlist, getSymbolCapabilities } from '@/api/market'
import AddWatchlistModal from '@/components/Watchlist/AddWatchlistModal.vue'
import QuantCatIcon from '@/components/QuantCatIcon.vue'
import { groupWatchlistAssets, watchlistAssetKey, watchlistContextLabel } from '@/utils/watchlistAssets'
import { getPublicSettingsConfig } from '@/api/settings'
import { extractIndicatorSignalLabels } from '@/utils/indicatorSignalOptions'
import { extractIndicatorMetadataString } from '@/utils/indicatorMetadata'
import { renderSafeMarkdown } from '@/utils/safeMarkdown'
import { clampFloatingPanelPosition, snapFloatingPanelPosition } from '@/utils/floatingPanel.mjs'
import { applyCodeEditsToCodeMirror, applyExactCodeEdits, candidateCodeEditOperations, setCodeMirrorValueWithHighlight } from '@/utils/codeEdits'
import KlineChart from '@/views/indicator-analysis/components/KlineChart.vue'
import QuickTradePanel from '@/components/QuickTradePanel/QuickTradePanel'
import IndicatorMarketPicker from './components/IndicatorMarketPicker.vue'
import { Modal } from 'ant-design-vue'
import message from 'ant-design-vue/es/message'

const TF_MAX_DAYS = {
  '1m': 30,
  '5m': 180,
  '15m': 365,
  '30m': 365,
  '1H': 730,
  '4H': 1460,
  '1D': 3650,
  '1W': 7300
}

const DEFAULT_WORKSPACE_SPLIT_RATIO = 28
const LEGACY_WORKSPACE_SPLIT_RATIO = 38

function ideUiCacheStorageKey (userId) {
  const u = userId != null && userId !== '' ? String(userId) : '0'
  return `qd_indicator_ide_ui_v2_${u}`
}

function cryptoMarketSourceStorageKey (userId) {
  const u = userId != null && userId !== '' ? String(userId) : '0'
  return `qd_indicator_crypto_market_source_v2_${u}`
}

function ideSelectionStorageKey (userId) {
  const u = userId != null && userId !== '' ? String(userId) : '0'
  return `qd_indicator_ide_selection_v2_${u}`
}

function indicatorParamDefaultsStorageKey (userId) {
  const u = userId != null && userId !== '' ? String(userId) : '0'
  return `qd_indicator_param_defaults_v2_${u}`
}

function chartTypeStorageKey (userId) {
  const u = userId != null && userId !== '' ? String(userId) : '0'
  return `qd_indicator_chart_type_v1_${u}`
}

const supportedChartTypes = new Set([
  'candle_solid',
  'candle_stroke',
  'candle_up_stroke',
  'candle_down_stroke',
  'ohlc',
  'line',
  'area',
  'hlc_area',
  'heikin_ashi',
  'renko',
  'range',
  'dinger'
])

export default {
  name: 'IndicatorIDE',
  mixins: [baseMixin],
  components: { AiComposer: () => import('@/components/AiComposer.vue'), IndicatorSignalSound: () => import('@/components/IndicatorSignalSound.vue'), AiModelSelect: () => import('@/components/AiModelSelect.vue'), AiMessageFooter: () => import('@/components/AiMessageFooter.vue'), QuantCatIcon, KlineChart, QuickTradePanel, IndicatorMarketPicker, AddWatchlistModal },
  data () {
    return {
      userId: null,
      indicators: [],
      loadingIndicators: false,
      selectedIndicatorId: undefined,
      chartVisibleIndicatorIds: [],
      indicatorDropdownVisible: false,
      indicatorSearchQuery: '',
      indicatorMarketVisible: false,
      indicatorsLoadedAt: 0,
      editorFullscreen: false,
      chartFullscreen: false,
      currentCode: '',
      codeDirty: false,
      cmInstance: null,

      codeDrawerVisible: true,
      codePanelExpanded: true,
      paramsPanelExpanded: true,

      market: 'Crypto',
      symbol: 'BTC/USDT',
      currentAssetId: 0,
      timeframe: '1D',
      chartCandleType: 'candle_solid',
      cryptoExchangeId: 'binance',
      cryptoMarketType: 'spot',
      currentInstrumentId: '',
      currentProductType: 'crypto',
      currentApiFamily: 'spot',
      currentUnderlyingMarket: '',
      currentUnderlyingSymbol: '',
      availableCryptoMarketTypes: ['spot'],
      cryptoProductContexts: [],
      cryptoCapabilitiesLoading: false,
      cryptoCapabilityRequest: 0,
      cryptoExchangeIds: [...CRYPTO_EXCHANGE_IDS],
      watchlist: [],
      loadingWatchlist: false,
      selectedWatchlistKey: 'Crypto:BTC/USDT',

      activeIndicators: [],
      chartLayoutMode: 1,
      activeChartPaneId: 'pane-1',
      chartPanes: [],
      chartWorkspaceReady: false,
      applyingChartPaneState: false,
      chartPresetIndicatorOptions: [],
      chartIndicatorRunning: true,
      quickTradeDrawerVisible: false,
      quickTradeMinimized: false,
      quickTradePinned: false,
      quickTradeDragging: false,
      quickTradeResizing: false,
      quickTradePosition: null,
      quickTradeSize: null,
      quickTradeChartPositions: [],
      paramDrawerVisible: false,
      indicatorParamOverrides: {},
      indicatorParamDraft: {},
      signalAlertModalVisible: false,
      signalAlertActiveTab: 'create',
      signalAlertLoading: false,
      signalAlertSaving: false,
      signalAlertDefaultsLoading: false,
      signalAlertDefaultsLoaded: false,
      signalAlertTasks: [],
      signalAlertEditingId: null,
      signalAlertNotificationDefaults: {
        channels: ['browser'],
        email: '',
        telegramChatId: '',
        telegramBotToken: '',
        webhookUrl: '',
        webhookToken: '',
        webhookSigningSecret: ''
      },
      signalAlertTimeframes: ['1m', '5m', '15m', '30m', '1H', '4H', '1D', '1W'],
      signalAlertForm: {
        watchlistKey: 'Crypto:BTC/USDT',
        market: 'Crypto',
        symbol: 'BTC/USDT',
        symbolName: 'Bitcoin',
        timeframe: '1D',
        signalKeys: ['any'],
        channels: ['browser'],
        email: '',
        telegramChatId: '',
        telegramBotToken: '',
        webhookUrl: '',
        webhookToken: '',
        webhookSigningSecret: ''
      },

      // AI generation
      aiPanelExpanded: false,
      aiPrompt: '',
      aiInteractionMode: 'auto',
      aiGenerating: false,
      aiSelectedModel: '',
      aiReasoning: '',
      aiWorkspaceLoading: false,
      aiMessages: [],
      aiThread: null,
      aiCandidate: null,
      aiPreviewVisible: false,
      aiRequestBaseCode: '',
      aiWorkspaceLoadToken: 0,
      aiDebugSummary: null,
      ideAiTipIndex: 0,
      ideAiTipTimer: null,
      ideAiTips: [
        'Understanding your intent and mapping it to chart-only indicator logic...',
        'Periods, thresholds, switches, and visual preferences should be exposed with @param.',
        'Signals are generated as one-bar events by default so alerts do not repeat.',
        'Persistent regimes belong in plots, lamp rows, or sparse layers rather than repeated markers.',
        'Indicator code stays visual-only; backtest and live execution belong to Strategy API V2.',
        'The generated output is checked for length alignment, sandbox safety, and stable pandas usage.'
      ],
      codeQualityHints: [],
      codeQualityLoading: false,
      codeQualityChecked: false,
      workspaceSplitRatio: DEFAULT_WORKSPACE_SPLIT_RATIO,
      workspaceResizing: false,

      // Quick Trade drawer reuse
      qtSymbol: 'BTC/USDT',
      qtSide: '',
      qtPrice: 0,

      creatingIndicator: false,
      savingIndicator: false,
      deletingIndicator: false,
      showPublishModal: false,
      showSaveAsModal: false,
      saveAsName: '',
      savingAs: false,
      publishIndicator: null,
      publishing: false,
      unpublishing: false,
      publishPricingType: 'free',
      publishPrice: 10,
      publishDescription: '',
      publishVipFree: false,
      publishCodeHidden: false,

      showAddModal: false,
      addMarketTab: 'Crypto',
      showHistoryDrawer: false,
      historyIndicatorId: null,
      showCodeVersionDrawer: false,
      codeVersionLoading: false,
      codeVersions: [],
      codeVersionPreview: null,
      previewingCodeVersionId: null,
      restoringCodeVersionId: null,

      ideAddMarketKeys: []

    }
  },
  computed: {
    codePanelWidthStyle () {
      if (!this.codeDrawerVisible || this.editorFullscreen) return null
      return {
        flexBasis: `${this.workspaceSplitRatio}%`,
        width: `${this.workspaceSplitRatio}%`
      }
    },
    marketplaceEnabled () {
      return this.$store.state.features.config.marketplace_enabled !== false
    },
    liveTradingEnabled () {
      return this.$store.state.features.config.live_trading_enabled !== false &&
        (this.market !== 'Crypto' || this.cryptoProductContexts.some(item =>
          item.market_type === this.cryptoMarketType && normalizeExchangeId(item.exchange_id) === this.cryptoExchangeId))
    },
    codeVersionPreviewLines () {
      const code = this.codeVersionPreview && this.codeVersionPreview.code
      return String(code || '').replace(/\r\n/g, '\n').split('\n')
    },
    sortedCodeQualityHints () {
      const order = { error: 0, warn: 1, info: 2 }
      return [...(this.codeQualityHints || [])].sort(
        (a, b) => (order[a.severity] ?? 9) - (order[b.severity] ?? 9)
      )
    },
    codeQualityTopStatusClass () {
      const severity = String((this.sortedCodeQualityHints[0] && this.sortedCodeQualityHints[0].severity) || 'info').toLowerCase()
      return {
        'code-quality-top-status--error': severity === 'error' || severity === 'fatal',
        'code-quality-top-status--warn': severity === 'warn' || severity === 'warning',
        'code-quality-top-status--info': !['error', 'fatal', 'warn', 'warning'].includes(severity)
      }
    },
    codeQualityTopStatusIcon () {
      const severity = String((this.sortedCodeQualityHints[0] && this.sortedCodeQualityHints[0].severity) || 'info').toLowerCase()
      if (severity === 'error' || severity === 'fatal') return 'close-circle'
      if (severity === 'warn' || severity === 'warning') return 'exclamation-circle'
      return 'info-circle'
    },
    codeQualityTopStatusText () {
      const first = this.sortedCodeQualityHints[0]
      if (!first) return this.$t('indicatorIde.codeQualityAllGood')
      const suffix = this.sortedCodeQualityHints.length > 1 ? ` (+${this.sortedCodeQualityHints.length - 1})` : ''
      return `${this.formatQualityHint(first)}${suffix}`
    },
    ideAiCurrentTip () {
      return this.ideAiTips[this.ideAiTipIndex] || ''
    },
    aiQuickPrompts () {
      return [
        { label: this.$t('indicatorIde.aiQuickExplain'), mode: 'discussion', icon: 'file-search' },
        { label: this.$t('indicatorIde.aiQuickParameters'), mode: 'modify', icon: 'sliders' },
        { label: this.$t('indicatorIde.aiQuickSignals'), mode: 'modify', icon: 'filter' },
        { label: this.$t('indicatorIde.aiQuickVisuals'), mode: 'modify', icon: 'bg-colors' }
      ]
    },
    aiCandidateValidationPassed () {
      return !!(this.aiCandidate && this.aiCandidate.validation && this.aiCandidate.validation.success)
    },
    isDarkTheme () {
      return this.navTheme === 'dark' || this.navTheme === 'realdark'
    },
    chartTheme () {
      return this.isDarkTheme ? 'dark' : 'light'
    },
    chartLayoutOptions () {
      return [
        { value: 1, label: this.$t('indicatorIde.multiChart.single') },
        { value: 2, label: this.$t('indicatorIde.multiChart.dual') },
        { value: 4, label: this.$t('indicatorIde.multiChart.quad') }
      ]
    },
    visibleChartPanes () {
      return (this.chartPanes || []).slice(0, this.chartLayoutMode)
    },
    chartTypeOptions () {
      return [
        { value: 'candle_solid', label: this.$t('indicatorIde.chartType.candleSolid') },
        { value: 'dinger', label: this.$t('indicatorIde.chartType.dinger') },
        { value: 'candle_stroke', label: this.$t('indicatorIde.chartType.candleStroke') },
        { value: 'candle_up_stroke', label: this.$t('indicatorIde.chartType.candleUpStroke') },
        { value: 'candle_down_stroke', label: this.$t('indicatorIde.chartType.candleDownStroke') },
        { value: 'ohlc', label: this.$t('indicatorIde.chartType.ohlc') },
        { value: 'line', label: this.$t('indicatorIde.chartType.line') },
        { value: 'area', label: this.$t('indicatorIde.chartType.area') },
        { value: 'hlc_area', label: this.$t('indicatorIde.chartType.hlcArea') },
        { value: 'heikin_ashi', label: this.$t('indicatorIde.chartType.heikinAshi') },
        { value: 'renko', label: this.$t('indicatorIde.chartType.renko') },
        { value: 'range', label: this.$t('indicatorIde.chartType.range') }
      ]
    },
    currentChartTypeLabel () {
      const current = this.chartTypeOptions.find(option => option.value === this.chartCandleType)
      return current ? current.label : this.$t('indicatorIde.chartType.candleSolid')
    },
    ideQtOverlayGetContainer () {
      return (trigger) => this.chartToolbarGetPopupContainer(trigger)
    },
    quickTradeFloatingStyle () {
      const style = this.quickTradePosition
        ? {
          left: `${this.quickTradePosition.x}px`,
          top: `${this.quickTradePosition.y}px`
        }
        : { top: '10px', right: '12px' }
      if (!this.quickTradeMinimized && this.quickTradeSize) {
        style.width = `${this.quickTradeSize.width}px`
        style.height = `${this.quickTradeSize.height}px`
      }
      return style
    },
    klineRealtimeEnabled () {
      return !!(this.symbol && String(this.symbol).trim())
    },
    canSwitchCryptoMarketType () {
      return this.market === 'Crypto' && this.availableCryptoMarketTypes.includes('spot') && this.availableCryptoMarketTypes.includes('swap')
    },
    currentCryptoMarketTypeLabel () {
      return this.$t(this.cryptoMarketType === 'swap' ? 'marketContext.swap' : 'marketContext.spot')
    },
    selectedIndicatorObj () {
      return this.selectedIndicatorId
        ? this.indicators.find(i => Number(i.id) === Number(this.selectedIndicatorId))
        : null
    },
    filteredIndicators () {
      const query = String(this.indicatorSearchQuery || '').trim().toLowerCase()
      if (!query) return this.indicators
      return this.indicators.filter(indicator => {
        const values = [
          indicator && indicator.id,
          indicator && indicator.name,
          indicator && indicator.short_name,
          indicator && indicator.shortName,
          indicator && indicator.display_name,
          indicator && indicator.description,
          this.indicatorDisplayName(indicator)
        ]
        return values.some(value => String(value || '').toLowerCase().includes(query))
      })
    },
    selectedIndicatorIsPurchased () {
      const o = this.selectedIndicatorObj
      if (!o) return false
      return Number(o.is_buy) === 1
    },
    selectedIndicatorCodeHidden () {
      const o = this.selectedIndicatorObj
      if (!o) return false
      return this.isIndicatorCodeHidden(o)
    },
    selectedIndicatorParamCode () {
      const ind = this.selectedIndicatorObj
      if (!ind) return ''
      return this.getIndicatorExecutableCode(ind, undefined)
    },
    currentIndicatorParamSpecs () {
      return this.parseIndicatorParamSpecs(this.selectedIndicatorParamCode || '')
    },
    currentIndicatorParamValues () {
      const ind = this.selectedIndicatorObj
      if (!ind) return {}
      return this.resolveIndicatorRuntimeParams(ind, this.selectedIndicatorParamCode)
    },
    selectedIndicatorDisplayName () {
      return this.indicatorDisplayName(this.selectedIndicatorObj)
    },
    runningSignalAlertCount () {
      return (this.signalAlertTasks || []).filter(item => item && item.status === 'running').length
    },
    signalAlertWatchlistOptions () {
      const list = Array.isArray(this.watchlist) ? [...this.watchlist] : []
      const currentKey = `${this.market}:${this.symbol}`
      const exists = list.some(w => `${w.market}:${w.symbol}` === currentKey)
      if (!exists && this.symbol) {
        list.unshift({ market: this.market, symbol: this.symbol, name: this.qtSymbol === this.symbol ? '' : this.qtSymbol })
      }
      return list
    },
    currentWatchlistContext () {
      return {
        asset_id: this.currentAssetId,
        market: this.market,
        symbol: this.symbol,
        exchange_id: this.market === 'Crypto' ? this.cryptoExchangeId : '',
        market_type: this.market === 'Crypto' ? this.cryptoMarketType : 'spot',
        instrument_id: this.currentInstrumentId,
        product_type: this.currentProductType,
        underlying_market: this.currentUnderlyingMarket,
        underlying_symbol: this.currentUnderlyingSymbol
      }
    },
    toolbarWatchlistOptions () {
      const list = [...this.watchlist]
      const current = this.currentWatchlistContext
      if (current.market && current.symbol && !list.some(item => watchlistAssetKey(item) === watchlistAssetKey(current))) {
        list.unshift(current)
      }
      return groupWatchlistAssets(list, current).map(group => group.item)
    },
    toolbarSelectedKey () {
      const current = this.currentWatchlistContext
      const row = this.toolbarWatchlistOptions.find(item => watchlistAssetKey(item) === watchlistAssetKey(current))
      return row ? watchlistAssetKey(row) : undefined
    },
    signalAlertSignalOptions () {
      return this.extractSignalAlertOptions(this.selectedIndicatorParamCode || this.currentCode)
    },
    chartIndicatorToggleDisabled () {
      if (this.chartIndicatorRunning) return false
      if (!this.chartVisibleIndicatorIds.length) return true
      return !this.chartVisibleIndicatorIds.some((rawId) => {
        const id = Number(rawId)
        const ind = this.indicators.find(i => Number(i.id) === id)
        const code = this.getIndicatorExecutableCode(ind)
        return code && String(code).trim()
      })
    },
    indicatorToolbarSummary () {
      const ed = this.selectedIndicatorObj
      const edLabel = this.indicatorDisplayName(ed)
      const n = (this.chartVisibleIndicatorIds && this.chartVisibleIndicatorIds.length) || 0
      if (!this.indicators.length) return this.$t('indicatorIde.noIndicatorsYet')
      if (!n) return `${edLabel} · ${this.$t('indicatorIde.indicatorPickPlaceholder')}`
      return `${edLabel} · ${this.$t('indicatorIde.indicatorCountOnChart', { n })}`
    }
  },
  created: async function () {
    multiTabEvents.$on('cache-evict', this.handleTabCacheEviction)
    await this.loadMarketModules()
    await this.loadTradingVenueConfig()
    await this.loadUserId()
    this.restoreChartTypePreference()
    await this.initializeCryptoMarketSource()
    this.loadIndicatorParamDefaults()
    await this.loadIndicators()
    await this.loadWatchlist()
    this.restoreIdeUiState()
    this.restoreIdeSelectionPreference()
    this.applyPortfolioSymbol()
    this._portfolioReady = true
    this.initializeChartWorkspace()
    await this.refreshCryptoSymbolCapabilities()
    this.applyIndicatorRouteSelection()
    this.autoSelectFirstIndicator()
    this.loadSignalAlertNotificationDefaults()
    this.loadSignalAlertTasks()
    this.applyCopilotDraft()
  },
  mounted () {
    this._fullscreenListener = () => this.onGlobalFullscreenChange()
    this._saveShortcutListener = (event) => this.handleGlobalSaveShortcut(event)
    document.addEventListener('fullscreenchange', this._fullscreenListener)
    document.addEventListener('webkitfullscreenchange', this._fullscreenListener)
    window.addEventListener('keydown', this._saveShortcutListener)
    this._quickTradeResizeListener = () => {
      this.clampQuickTradeFloat()
      this.clampWorkspaceSplit()
    }
    window.addEventListener('resize', this._quickTradeResizeListener)
    this.$nextTick(() => {
      this.initCodeMirror()
      this.clampWorkspaceSplit()
      this.ensureChartReady()
      this.applyIdeOverlayContainers()
      this.syncChartPresetIndicatorOptions()
    })
  },
  async activated () {
    this.reloadWatchlistOnly()
    this.$nextTick(() => {
      this.ensureChartReady()
      this.applyIdeOverlayContainers()
    })
    await this.loadTradingVenueConfig({ refreshCapabilities: true })
    if (this._saveShortcutListener) {
      window.addEventListener('keydown', this._saveShortcutListener)
    }
    if (this._portfolioReady && this.applyPortfolioSymbol()) await this.refreshCryptoSymbolCapabilities()
    this.refreshIndicatorRouteSelection()
  },
  deactivated () {
    if (this._saveShortcutListener) {
      window.removeEventListener('keydown', this._saveShortcutListener)
    }
  },
  beforeDestroy () {
    this.stopWorkspaceResize()
    this.stopQuickTradeDrag()
    this.stopQuickTradeResize()
    if (this._persistIdeUiTimer) {
      clearTimeout(this._persistIdeUiTimer)
      this._persistIdeUiTimer = null
    }
    if (!this._skipPersistOnDestroy) this.persistIdeUiState()
    multiTabEvents.$off('cache-evict', this.handleTabCacheEviction)
    if (this.cmInstance) {
      this.cmInstance.toTextArea()
      this.cmInstance = null
    }
    if (this.ideAiTipTimer) clearInterval(this.ideAiTipTimer)
    if (this._fullscreenListener) {
      document.removeEventListener('fullscreenchange', this._fullscreenListener)
      document.removeEventListener('webkitfullscreenchange', this._fullscreenListener)
      this._fullscreenListener = null
    }
    if (this._saveShortcutListener) {
      window.removeEventListener('keydown', this._saveShortcutListener)
      this._saveShortcutListener = null
    }
    if (this._quickTradeResizeListener) {
      window.removeEventListener('resize', this._quickTradeResizeListener)
      this._quickTradeResizeListener = null
    }
    if (this._workspaceResizeFrame) {
      cancelAnimationFrame(this._workspaceResizeFrame)
      this._workspaceResizeFrame = null
    }
    try {
      message.destroy()
      message.config({ getContainer: () => document.body })
    } catch (_) {}
  },
  methods: {
    chartPaneRefName (paneId) {
      return `klineChartPane_${String(paneId || '').replace(/[^a-zA-Z0-9_-]/g, '_')}`
    },
    getChartRef (paneId = this.activeChartPaneId) {
      const refValue = this.$refs[this.chartPaneRefName(paneId)]
      return Array.isArray(refValue) ? refValue[0] : refValue
    },
    cloneRuntimeIndicators (items) {
      if (!Array.isArray(items)) return []
      return items.filter(Boolean).map(item => ({
        ...item,
        params: item.params && typeof item.params === 'object' ? { ...item.params } : {},
        style: item.style && typeof item.style === 'object' ? { ...item.style } : item.style
      }))
    },
    currentChartPaneSnapshot (paneId = this.activeChartPaneId) {
      return {
        id: paneId,
        market: this.market,
        symbol: this.symbol,
        assetId: this.currentAssetId,
        exchangeId: this.cryptoExchangeId,
        marketType: this.cryptoMarketType,
        instrumentId: this.currentInstrumentId,
        productType: this.currentProductType,
        apiFamily: this.currentApiFamily,
        underlyingMarket: this.currentUnderlyingMarket,
        underlyingSymbol: this.currentUnderlyingSymbol,
        availableMarketTypes: Array.isArray(this.availableCryptoMarketTypes) ? [...this.availableCryptoMarketTypes] : ['spot'],
        timeframe: this.timeframe,
        candleType: this.chartCandleType,
        activeIndicators: this.cloneRuntimeIndicators(this.activeIndicators),
        visibleIndicatorIds: [...(this.chartVisibleIndicatorIds || [])],
        indicatorRunning: this.chartIndicatorRunning !== false
      }
    },
    createChartPane (paneId, source = {}) {
      const base = {
        ...this.currentChartPaneSnapshot(paneId),
        ...source,
        id: paneId
      }
      base.visibleIndicatorIds = Array.isArray(source.visibleIndicatorIds)
        ? source.visibleIndicatorIds.map(Number).filter(id => !isNaN(id))
        : [...(base.visibleIndicatorIds || [])]
      base.activeIndicators = this.hydrateChartPaneIndicators(
        Array.isArray(source.activeIndicators) ? source.activeIndicators : base.activeIndicators,
        base.visibleIndicatorIds,
        paneId
      )
      return base
    },
    hydrateChartPaneIndicators (items, visibleIndicatorIds, paneId) {
      const nonPython = this.normalizePersistedChartIndicators(items)
      const pythonBlocks = []
      const seen = new Set()
      for (const rawId of visibleIndicatorIds || []) {
        const id = Number(rawId)
        if (!id || seen.has(id)) continue
        seen.add(id)
        const indicator = this.indicators.find(item => Number(item.id) === id)
        if (!indicator) continue
        const built = this.buildIdePythonIndicatorForChart(
          indicator,
          this.getIndicatorExecutableCode(indicator),
          paneId
        )
        if (built) pythonBlocks.push(built)
      }
      return [...nonPython, ...pythonBlocks]
    },
    initializeChartWorkspace () {
      const allowedModes = [1, 2, 4]
      if (!allowedModes.includes(Number(this.chartLayoutMode))) this.chartLayoutMode = 1
      const restored = Array.isArray(this.chartPanes) ? this.chartPanes.slice(0, 4) : []
      const panes = []
      for (let index = 0; index < 4; index++) {
        const paneId = `pane-${index + 1}`
        const source = restored.find(item => item && item.id === paneId) || restored[index]
        panes.push(this.createChartPane(paneId, source || (index ? panes[0] : {})))
      }
      this.chartPanes = panes
      if (!panes.some(item => item.id === this.activeChartPaneId) || !panes.slice(0, this.chartLayoutMode).some(item => item.id === this.activeChartPaneId)) {
        this.activeChartPaneId = 'pane-1'
      }
      this.chartWorkspaceReady = true
      this.applyChartPaneState(this.activeChartPaneId)
      window.setTimeout(() => this.refreshVisibleChartIndicators(), 900)
    },
    syncActivePaneFromWorkspace () {
      if (!this.chartWorkspaceReady || this.applyingChartPaneState) return
      const index = this.chartPanes.findIndex(item => item.id === this.activeChartPaneId)
      if (index < 0) return
      this.$set(this.chartPanes, index, this.currentChartPaneSnapshot(this.activeChartPaneId))
    },
    applyChartPaneState (paneId) {
      const pane = this.chartPanes.find(item => item.id === paneId)
      if (!pane) return
      this.applyingChartPaneState = true
      this.activeChartPaneId = pane.id
      this.market = pane.market || 'Crypto'
      this.symbol = pane.symbol || ''
      this.currentAssetId = Number(pane.assetId || 0)
      this.cryptoExchangeId = pane.exchangeId || this.cryptoExchangeId
      this.cryptoMarketType = pane.marketType || 'spot'
      this.currentInstrumentId = pane.instrumentId || ''
      this.currentProductType = pane.productType || (this.market === 'Crypto' ? 'crypto' : '')
      this.currentApiFamily = pane.apiFamily || (this.market === 'Crypto' ? 'spot' : '')
      this.currentUnderlyingMarket = pane.underlyingMarket || ''
      this.currentUnderlyingSymbol = pane.underlyingSymbol || ''
      this.availableCryptoMarketTypes = Array.isArray(pane.availableMarketTypes) && pane.availableMarketTypes.length
        ? [...pane.availableMarketTypes]
        : ['spot']
      this.timeframe = pane.timeframe || '1D'
      this.chartCandleType = supportedChartTypes.has(pane.candleType) ? pane.candleType : 'candle_solid'
      this.chartVisibleIndicatorIds = [...(pane.visibleIndicatorIds || [])]
      this.chartIndicatorRunning = pane.indicatorRunning !== false
      this.activeIndicators = this.hydrateChartPaneIndicators(
        pane.activeIndicators,
        this.chartIndicatorRunning ? this.chartVisibleIndicatorIds : [],
        pane.id
      )
      this.qtSymbol = this.symbol
      this.refreshCryptoSymbolCapabilities().catch(error => {
        console.warn('Chart pane capability refresh failed', error?.name)
      })
      this.selectedWatchlistKey = marketContextKey({
        market: this.market,
        symbol: this.symbol,
        exchange_id: this.cryptoExchangeId,
        market_type: this.cryptoMarketType,
        instrument_id: this.currentInstrumentId
      })
      this.$nextTick(() => {
        this.applyingChartPaneState = false
        this.syncActivePaneFromWorkspace()
        this.ensureChartReady()
        this.syncChartPresetIndicatorOptions()
      })
    },
    activateChartPane (paneId) {
      if (!paneId || paneId === this.activeChartPaneId || this.applyingChartPaneState) return
      this.syncActivePaneFromWorkspace()
      this.applyChartPaneState(paneId)
      this.schedulePersistIdeUiState()
    },
    setChartLayoutMode (mode) {
      const nextMode = Number(mode)
      if (![1, 2, 4].includes(nextMode) || nextMode === this.chartLayoutMode) return
      this.syncActivePaneFromWorkspace()
      this.chartLayoutMode = nextMode
      const visible = this.chartPanes.slice(0, nextMode)
      if (!visible.some(item => item.id === this.activeChartPaneId)) {
        this.applyChartPaneState(visible[0] && visible[0].id)
      }
      this.schedulePersistIdeUiState()
      this.$nextTick(() => {
        this.ensureChartReady()
        window.setTimeout(() => this.refreshVisibleChartIndicators(), 900)
      })
    },
    onChartLayoutMenuClick ({ key }) {
      this.setChartLayoutMode(Number(key))
    },
    async refreshVisibleChartIndicators () {
      for (const pane of this.visibleChartPanes) {
        const chart = this.getChartRef(pane.id)
        if (!chart || typeof chart.updateIndicators !== 'function') continue
        try {
          await chart.updateIndicators()
        } catch (_) {}
      }
    },
    serializeChartPanes () {
      this.syncActivePaneFromWorkspace()
      return (this.chartPanes || []).slice(0, 4).map(pane => ({
        ...pane,
        activeIndicators: this.normalizePersistedChartIndicators(pane.activeIndicators),
        visibleIndicatorIds: [...(pane.visibleIndicatorIds || [])]
      }))
    },
    handlePanePriceChange (paneId, payload) {
      if (paneId === this.activeChartPaneId) this.handleChartPriceChange(payload)
    },
    handlePaneIndicatorToggle (paneId, payload) {
      if (paneId !== this.activeChartPaneId) this.applyChartPaneState(paneId)
      this.handleIndicatorToggle(payload)
    },
    syncChartPresetIndicatorOptions () {
      this.$nextTick(() => {
        const chart = this.getChartRef()
        const options = chart && chart.indicatorButtons
        this.chartPresetIndicatorOptions = Array.isArray(options) ? options.slice() : []
      })
    },
    onChartPresetIndicatorClick ({ key }) {
      const option = this.chartPresetIndicatorOptions.find(item => item.id === key)
      const chart = this.getChartRef()
      if (!option || !chart || typeof chart.handleIndicatorButtonClick !== 'function') return
      chart.handleIndicatorButtonClick(option)
    },
    isChartPresetIndicatorActive (indicatorId) {
      if (indicatorId === 'vol') return true
      return (this.activeIndicators || []).some(item => item && item.id === indicatorId)
    },
    restoreChartTypePreference () {
      const saved = storage.get(chartTypeStorageKey(this.userId))
      if (supportedChartTypes.has(saved)) this.chartCandleType = saved
    },
    onChartTypeMenuClick ({ key }) {
      if (!supportedChartTypes.has(key)) return
      this.chartCandleType = key
      storage.set(chartTypeStorageKey(this.userId), key)
    },
    handleTabCacheEviction (route) {
      const key = routeCacheKey(route)
      const path = route && typeof route === 'object' ? route.path : ''
      if (key !== 'IndicatorIDE' && path !== '/indicator-ide') return

      this._skipPersistOnDestroy = true
      if (this._persistIdeUiTimer) {
        clearTimeout(this._persistIdeUiTimer)
        this._persistIdeUiTimer = null
      }
      if (!this.userId) return
      storage.remove(ideUiCacheStorageKey(this.userId))
      storage.remove(ideSelectionStorageKey(this.userId))
    },
    workspaceSplitBounds () {
      const container = this.$refs.ideMain
      const width = container ? container.getBoundingClientRect().width : 0
      if (!width) return { min: 28, max: 68 }
      const usableWidth = Math.max(1, width - 10)
      const codeMin = Math.min(380, Math.max(320, usableWidth * 0.28))
      const chartMin = Math.min(520, Math.max(360, usableWidth * 0.36))
      const min = Math.max(24, (codeMin / usableWidth) * 100)
      const max = Math.min(72, 100 - ((chartMin / usableWidth) * 100))
      return min <= max ? { min, max } : { min: 36, max: 64 }
    },
    clampWorkspaceSplit (ratio = this.workspaceSplitRatio) {
      const bounds = this.workspaceSplitBounds()
      this.workspaceSplitRatio = Math.max(bounds.min, Math.min(bounds.max, Number(ratio) || DEFAULT_WORKSPACE_SPLIT_RATIO))
      this.scheduleWorkspaceResizeRefresh()
    },
    adjustWorkspaceSplit (delta) {
      this.clampWorkspaceSplit(Number(this.workspaceSplitRatio || DEFAULT_WORKSPACE_SPLIT_RATIO) + Number(delta || 0))
      this.schedulePersistIdeUiState()
    },
    resetWorkspaceSplit () {
      this.clampWorkspaceSplit(DEFAULT_WORKSPACE_SPLIT_RATIO)
      this.schedulePersistIdeUiState()
    },
    scheduleWorkspaceResizeRefresh () {
      if (this._workspaceResizeFrame) return
      this._workspaceResizeFrame = requestAnimationFrame(() => {
        this._workspaceResizeFrame = null
        if (this.cmInstance) this.cmInstance.refresh()
        this.ensureChartReady()
      })
    },
    startWorkspaceResize (event) {
      if (event && event.button !== 0) return
      const container = this.$refs.ideMain
      if (!container) return
      const rect = container.getBoundingClientRect()
      if (!rect.width) return
      if (event) event.preventDefault()
      this.workspaceResizing = true
      this._workspaceResizeMove = (moveEvent) => {
        const raw = ((moveEvent.clientX - rect.left) / rect.width) * 100
        this.clampWorkspaceSplit(raw)
      }
      this._workspaceResizeEnd = () => this.stopWorkspaceResize(true)
      document.body.classList.add('qd-workspace-resizing')
      window.addEventListener('mousemove', this._workspaceResizeMove)
      window.addEventListener('mouseup', this._workspaceResizeEnd, { once: true })
    },
    stopWorkspaceResize (persist = false) {
      if (this._workspaceResizeMove) window.removeEventListener('mousemove', this._workspaceResizeMove)
      if (this._workspaceResizeEnd) window.removeEventListener('mouseup', this._workspaceResizeEnd)
      this._workspaceResizeMove = null
      this._workspaceResizeEnd = null
      this.workspaceResizing = false
      if (typeof document !== 'undefined') document.body.classList.remove('qd-workspace-resizing')
      if (persist) this.schedulePersistIdeUiState()
      this.scheduleWorkspaceResizeRefresh()
    },
    focusIndicatorAiPrompt () {
      this.$nextTick(() => {
        const input = this.$refs.indicatorAiPrompt && this.$refs.indicatorAiPrompt.$el
        const textarea = input && (input.tagName === 'TEXTAREA' ? input : input.querySelector('textarea'))
        if (textarea && !textarea.disabled) textarea.focus()
        else if (this.$refs.indicatorAiDialog) this.$refs.indicatorAiDialog.focus()
      })
    },
    openIndicatorAiPanel () {
      if (!this.codeDrawerVisible || this.selectedIndicatorCodeHidden) return
      this.aiPanelExpanded = true
      this.$nextTick(this.scrollAiConversationToBottom)
      this.focusIndicatorAiPrompt()
    },
    closeIndicatorAiPanel () {
      this.aiPanelExpanded = false
      this.$nextTick(() => {
        if (this.$refs.indicatorAiLauncher) this.$refs.indicatorAiLauncher.focus()
      })
    },
    toggleCodeDrawer () {
      this.indicatorDropdownVisible = false
      this.codeDrawerVisible = !this.codeDrawerVisible
      this.$nextTick(() => {
        this.ensureChartReady()
      })
    },
    async loadMarketModules () {
      const options = await loadEnabledMarketOptions({ includeFeatures: ['research'] })
      this.ideAddMarketKeys = options.map(item => item.value)
      if (!this.ideAddMarketKeys.includes(this.addMarketTab)) {
        this.addMarketTab = firstMarketValue(options)
      }
      if (!this.ideAddMarketKeys.includes(this.market)) {
        this.market = this.addMarketTab || firstMarketValue(options)
      }
    },
    async loadTradingVenueConfig ({ refreshCapabilities = false } = {}) {
      let enabledVenueIds = [...CRYPTO_EXCHANGE_IDS]
      try {
        const res = await getPublicSettingsConfig()
        enabledVenueIds = normalizeEnabledTradingVenues(res && res.data && res.data.enabled_trading_venues)
          .filter(exchangeId => CRYPTO_EXCHANGE_IDS.includes(exchangeId))
      } catch (_) { /* keep the full list when the public config is unavailable */ }

      const previousExchangeId = normalizeExchangeId(this.cryptoExchangeId)
      this.cryptoExchangeIds = enabledVenueIds
      const nextExchangeId = enabledVenueIds.includes(previousExchangeId)
        ? previousExchangeId
        : (enabledVenueIds[0] || '')

      if (nextExchangeId === previousExchangeId) return
      this.cryptoExchangeId = nextExchangeId
      this.currentInstrumentId = ''
      if (refreshCapabilities && this.market === 'Crypto') {
        await this.refreshCryptoSymbolCapabilities()
        this.persistCryptoMarketSource()
      }
    },
    applyCopilotDraft () {
      const q = this.$route && this.$route.query ? this.$route.query : {}
      let prompt = ''
      let code = ''
      try {
        prompt = q.aiPrompt ? decodeURIComponent(String(q.aiPrompt)) : ''
      } catch (_) {
        prompt = String(q.aiPrompt || '')
      }
      if (!prompt) {
        try {
          prompt = sessionStorage.getItem('qd_copilot_indicator_prompt') || ''
          if (prompt) sessionStorage.removeItem('qd_copilot_indicator_prompt')
        } catch (_) {}
      }
      try {
        code = sessionStorage.getItem('qd_copilot_indicator_code') || ''
        if (code) sessionStorage.removeItem('qd_copilot_indicator_code')
      } catch (_) {}
      if (code) {
        prompt = ''
        try { sessionStorage.removeItem('qd_copilot_indicator_prompt') } catch (_) {}
      }
      if (prompt) {
        this.aiPrompt = prompt
        this.aiPanelExpanded = true
        this.codeDrawerVisible = true
        this.codePanelExpanded = true
      }
      if (code) {
        this.currentCode = code
        this.codeDirty = true
        this.codeDrawerVisible = true
        this.codePanelExpanded = true
        this.$nextTick(() => {
          if (this.cmInstance) {
            this.cmInstance.setValue(code)
            this.cmInstance.refresh()
          }
        })
      }
    },
    // ===== Data loading =====
    async loadUserId () {
      try {
        const res = await getUserInfo()
        if (res && res.data) this.userId = res.data.id || res.data.user_id || 1
      } catch (_) {
        this.userId = 1
      }
    },

    restoreIdeUiState () {
      if (!this.userId) return
      try {
        const raw = storage.get(ideUiCacheStorageKey(this.userId))
        if (raw == null || raw === '') return
        const s = typeof raw === 'string' ? JSON.parse(raw) : raw
        if (!s || typeof s !== 'object') return
        let hadChartVisibleKey = false
        if (Array.isArray(s.activeIndicators)) {
          this.activeIndicators = this.normalizePersistedChartIndicators(s.activeIndicators)
        }
        if (Array.isArray(s.chartVisibleIndicatorIds)) {
          hadChartVisibleKey = true
          const valid = s.chartVisibleIndicatorIds
            .map(Number)
            .filter(id => !isNaN(id) && this.indicators.some(i => Number(i.id) === id))
          this.chartVisibleIndicatorIds = valid
        }
        if (s.timeframe && Object.prototype.hasOwnProperty.call(TF_MAX_DAYS, s.timeframe)) {
          this.timeframe = s.timeframe
        }
        if ([1, 2, 4].includes(Number(s.chartLayoutMode))) {
          this.chartLayoutMode = Number(s.chartLayoutMode)
        }
        if (Array.isArray(s.chartPanes)) {
          this.chartPanes = s.chartPanes.slice(0, 4)
        }
        if (typeof s.activeChartPaneId === 'string' && s.activeChartPaneId) {
          this.activeChartPaneId = s.activeChartPaneId
        }
        if (typeof s.quickTradeDrawerVisible === 'boolean') {
          this.quickTradeDrawerVisible = this.liveTradingEnabled && s.quickTradeDrawerVisible
        }
        if (typeof s.quickTradeMinimized === 'boolean') this.quickTradeMinimized = s.quickTradeMinimized
        if (typeof s.quickTradePinned === 'boolean') this.quickTradePinned = s.quickTradePinned
        if (typeof s.codeDrawerVisible === 'boolean') this.codeDrawerVisible = s.codeDrawerVisible
        if (Number.isFinite(Number(s.workspaceSplitRatio))) {
          const persistedRatio = Number(s.workspaceSplitRatio)
          const restoredRatio = Math.abs(persistedRatio - LEGACY_WORKSPACE_SPLIT_RATIO) < 0.01
            ? DEFAULT_WORKSPACE_SPLIT_RATIO
            : persistedRatio
          this.workspaceSplitRatio = Math.max(24, Math.min(72, restoredRatio))
        }
        if (s.quickTradePosition && Number.isFinite(Number(s.quickTradePosition.x)) && Number.isFinite(Number(s.quickTradePosition.y))) {
          this.quickTradePosition = {
            x: Number(s.quickTradePosition.x),
            y: Number(s.quickTradePosition.y)
          }
        }
        if (s.quickTradeSize && Number.isFinite(Number(s.quickTradeSize.width)) && Number.isFinite(Number(s.quickTradeSize.height))) {
          this.quickTradeSize = {
            width: Math.max(320, Number(s.quickTradeSize.width)),
            height: Math.max(360, Number(s.quickTradeSize.height))
          }
        }
        if (s.market && s.symbol) {
          this.market = String(s.market)
          this.symbol = String(s.symbol)
          this.currentInstrumentId = String(s.instrument_id || s.instrumentId || '')
          this.qtSymbol = this.symbol
          this.selectedWatchlistKey = marketContextKey({
            market: this.market,
            symbol: this.symbol,
            exchange_id: this.cryptoExchangeId,
            market_type: this.cryptoMarketType,
            instrument_id: this.currentInstrumentId
          })
        } else if (s.selectedWatchlistKey && typeof s.selectedWatchlistKey === 'string') {
          const [m, sym] = s.selectedWatchlistKey.split(':')
          if (m && sym) {
            this.market = m
            this.symbol = sym
            this.qtSymbol = sym
            this.selectedWatchlistKey = s.selectedWatchlistKey
          }
        }
        if (s.selectedIndicatorId != null && s.selectedIndicatorId !== '') {
          const id = Number(s.selectedIndicatorId)
          if (!isNaN(id) && this.indicators.some(i => Number(i.id) === id)) {
            this.selectedIndicatorId = id
            this.onIndicatorChange(id)
          }
        }
        if (!hadChartVisibleKey && !this.chartVisibleIndicatorIds.length && this.selectedIndicatorId != null) {
          this.chartVisibleIndicatorIds = [Number(this.selectedIndicatorId)]
          this.syncSelectedIndicatorToChart()
        }
        this.reconcileIdeMarketFromWatchlist()
      } catch (_) { /* ignore corrupt cache */ }
    },

    schedulePersistIdeUiState () {
      if (this._persistIdeUiTimer) clearTimeout(this._persistIdeUiTimer)
      this._persistIdeUiTimer = setTimeout(() => {
        this._persistIdeUiTimer = null
        this.persistIdeUiState()
      }, 250)
    },

    persistIdeUiState () {
      if (!this.userId) return
      try {
        const payload = {
          timeframe: this.timeframe,
          activeIndicators: this.serializeChartIndicators(),
          chartLayoutMode: this.chartLayoutMode,
          activeChartPaneId: this.activeChartPaneId,
          chartPanes: this.serializeChartPanes(),
          quickTradeDrawerVisible: this.liveTradingEnabled && this.quickTradeDrawerVisible,
          quickTradeMinimized: this.quickTradeMinimized,
          quickTradePinned: this.quickTradePinned,
          quickTradePosition: this.quickTradePosition,
          quickTradeSize: this.quickTradeSize,
          codeDrawerVisible: this.codeDrawerVisible,
          workspaceSplitRatio: this.workspaceSplitRatio
        }
        storage.set(ideUiCacheStorageKey(this.userId), JSON.stringify(payload))
      } catch (_) { /* ignore quota */ }
    },
    restoreIdeSelectionPreference () {
      if (!this.userId) return
      try {
        const raw = storage.get(ideSelectionStorageKey(this.userId))
        if (raw == null || raw === '') return
        const saved = typeof raw === 'string' ? JSON.parse(raw) : raw
        if (!saved || typeof saved !== 'object') return

        const market = String(saved.market || '')
        const symbol = String(saved.symbol || '')
        const savedContext = {
          asset_id: Number(saved.assetId || saved.asset_id || 0),
          market,
          symbol,
          exchange_id: saved.exchangeId || saved.exchange_id,
          market_type: saved.marketType || saved.market_type,
          instrument_id: saved.instrumentId || saved.instrument_id,
          product_type: saved.productType || saved.product_type,
          api_family: saved.apiFamily || saved.api_family,
          underlying_market: saved.underlyingMarket || saved.underlying_market,
          underlying_symbol: saved.underlyingSymbol || saved.underlying_symbol
        }
        const selectedRow = this.watchlist.find(item =>
          (savedContext.asset_id > 0 && Number(item.asset_id) === savedContext.asset_id) ||
          watchlistAssetKey(item) === watchlistAssetKey(savedContext))
        if (market && symbol && selectedRow) {
          this.market = market
          this.symbol = symbol
          this.currentAssetId = Number(selectedRow.asset_id || 0)
          this.qtSymbol = symbol
          this.selectedWatchlistKey = watchlistAssetKey(selectedRow)
          this.cryptoExchangeId = market === 'Crypto'
            ? this.normalizeCryptoExchange(saved.exchangeId || saved.exchange_id)
            : this.cryptoExchangeId
          this.cryptoMarketType = market === 'Crypto'
            ? normalizeMarketType(saved.marketType || saved.market_type, 'Crypto')
            : this.cryptoMarketType
          this.currentInstrumentId = String(saved.instrumentId || saved.instrument_id || '')
          this.applyCurrentProductContext(selectedRow || savedContext)
        }

        const indicatorId = Number(saved.indicatorId)
        if (indicatorId && this.indicators.some(item => Number(item.id) === indicatorId)) {
          this.selectedIndicatorId = indicatorId
          const visibleIds = Array.isArray(saved.visibleIndicatorIds)
            ? saved.visibleIndicatorIds
              .map(Number)
              .filter(id => this.indicators.some(item => Number(item.id) === id))
            : []
          this.chartVisibleIndicatorIds = visibleIds.length ? visibleIds : [indicatorId]
          this.onIndicatorChange(indicatorId)
        }
      } catch (_) { /* ignore corrupt preference */ }
    },
    persistIdeSelectionPreference () {
      if (!this.userId) return
      try {
        storage.set(ideSelectionStorageKey(this.userId), JSON.stringify({
          market: this.market,
          symbol: this.symbol,
          assetId: this.currentAssetId,
          exchangeId: this.market === 'Crypto' ? this.cryptoExchangeId : '',
          marketType: this.market === 'Crypto' ? this.cryptoMarketType : 'spot',
          instrumentId: this.currentInstrumentId,
          productType: this.currentProductType,
          apiFamily: this.currentApiFamily,
          underlyingMarket: this.currentUnderlyingMarket,
          underlyingSymbol: this.currentUnderlyingSymbol,
          indicatorId: this.selectedIndicatorId,
          visibleIndicatorIds: this.chartVisibleIndicatorIds
        }))
      } catch (_) { /* ignore quota */ }
    },
    normalizePersistedChartIndicators (items) {
      if (!Array.isArray(items)) return []
      return items
        .filter(item => item && item.id && item.id !== 'selected-python-indicator' && item.type !== 'python' && !String(item.id).startsWith('ide-py-'))
        .map(item => ({
          id: item.id,
          instanceId: item.instanceId || `${item.id}_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`,
          name: item.name,
          shortName: item.shortName,
          type: item.type,
          visible: item.visible !== false,
          params: item.params && typeof item.params === 'object' ? { ...item.params } : {},
          style: item.style && typeof item.style === 'object'
            ? { color: item.style.color || '', lineWidth: Number(item.style.lineWidth || 2) }
            : { color: '', lineWidth: 2 }
        }))
    },
    serializeChartIndicators () {
      return this.normalizePersistedChartIndicators(this.activeIndicators)
    },

    async loadIndicators ({ background = false } = {}) {
      if (!this.userId) return
      if (this._indicatorLoadPromise) return this._indicatorLoadPromise
      const showLoading = !background || !this.indicators.length
      if (showLoading) this.loadingIndicators = true
      this._indicatorLoadPromise = (async () => {
        const res = await request({ url: '/api/indicator/getIndicators', method: 'get', params: { userid: this.userId } })
        if (res && res.data && Array.isArray(res.data)) {
          this.indicators = res.data.map(item => ({ ...item, type: 'python' }))
          this.indicatorsLoadedAt = Date.now()
        }
      })()
      try {
        await this._indicatorLoadPromise
      } catch (e) {
        console.warn('Load indicators failed:', e)
      } finally {
        this._indicatorLoadPromise = null
        if (showLoading) this.loadingIndicators = false
        this.pruneChartVisibleIndicatorIds()
        if (!background) this.applyIndicatorRouteSelection()
      }
    },
    applyIndicatorRouteSelection () {
      const query = this.$route && this.$route.query ? this.$route.query : {}
      const raw = query.indicator_id || query.indicatorId
      if (!raw) return
      const targetId = Number(raw)
      if (!targetId || !this.indicators.some(item => Number(item.id) === targetId)) return
      this.selectedIndicatorId = targetId
      this.chartVisibleIndicatorIds = [targetId]
      this.onIndicatorChange(targetId)
    },
    applyPortfolioSymbol () {
      const q = this.$route?.query || {}
      if (q.fromPortfolio !== '1' || !['Crypto', 'HKStock', 'USStock', 'CNStock', 'Forex', 'Futures'].includes(q.market) ||
          typeof q.symbol !== 'string' || !/^[A-Z0-9^][A-Z0-9. /_:=+^-]{0,49}$/.test(q.symbol)) return false
      this.currentAssetId = 0
      this.market = q.market
      this.symbol = q.symbol
      this.qtSymbol = q.symbol
      if (q.market === 'Crypto') this.cryptoMarketType = q.market_type === 'swap' ? 'swap' : 'spot'
      this.applyCurrentProductContext({ market_type: this.cryptoMarketType })
      this.selectedWatchlistKey = this.toolbarSelectedKey
      return true
    },
    async refreshIndicatorRouteSelection () {
      const query = this.$route && this.$route.query ? this.$route.query : {}
      const raw = query.indicator_id || query.indicatorId
      if (!raw) return
      if (this.loadingIndicators) return
      await this.loadIndicators()
    },
    pruneChartVisibleIndicatorIds () {
      const set = new Set(this.indicators.map(i => Number(i.id)))
      this.chartVisibleIndicatorIds = (this.chartVisibleIndicatorIds || []).filter(id => set.has(Number(id)))
    },
    async loadWatchlist () {
      if (!this.userId) return
      this.loadingWatchlist = true
      try {
        const res = await getWatchlist({ userid: this.userId })
        if (res && res.code === 1 && res.data) this.watchlist = res.data
        this.reconcileIdeMarketFromWatchlist()
      } catch (_) { /* silent */ } finally {
        this.loadingWatchlist = false
      }
    },

    reconcileIdeMarketFromWatchlist () {
      const row = (this.watchlist || []).find(w =>
        (this.currentAssetId > 0 && Number(w.asset_id) === this.currentAssetId) ||
        (w.market === this.market && w.symbol === this.symbol &&
          String(w.product_type || 'crypto') === String(this.currentProductType || 'crypto')))
      if (row) {
        this.currentAssetId = Number(row.asset_id || 0)
        this.selectedWatchlistKey = watchlistAssetKey(row)
        this.market = String(row.market)
        this.symbol = String(row.symbol)
        this.applyCurrentProductContext(row)
        this.qtSymbol = this.symbol
        this.refreshCryptoSymbolCapabilities().catch(() => undefined)
      }
    },

    autoSelectFirstIndicator () {
      if (this.indicators.length > 0 && !this.selectedIndicatorId) {
        this.selectedIndicatorId = this.indicators[0].id
        if (!this.chartVisibleIndicatorIds.length) {
          this.chartVisibleIndicatorIds = [Number(this.indicators[0].id)]
        }
        this.onIndicatorChange(this.indicators[0].id)
      }
    },
    ensureChartReady () {
      this.$nextTick(() => {
        setTimeout(() => {
          for (const pane of this.visibleChartPanes) {
            const chart = this.getChartRef(pane.id)
            if (!chart || !pane.symbol) continue
            if (!chart.chartRef && typeof chart.initChart === 'function') {
              chart.initChart()
            }
          }
          if (this.selectedIndicatorId) this.syncSelectedIndicatorToChart()
        }, 300)
      })
    },

    // ===== CodeMirror =====
    initCodeMirror () {
      const el = this.$refs.codeEditor
      if (!el) return
      if (this.cmInstance) {
        this.cmInstance.toTextArea()
        this.cmInstance = null
      }
      const textarea = document.createElement('textarea')
      el.innerHTML = ''
      el.appendChild(textarea)
      this.cmInstance = CodeMirror.fromTextArea(textarea, {
        mode: 'python',
        theme: this.isDarkTheme ? 'monokai' : 'eclipse',
        lineNumbers: true,
        lineWrapping: true,
        autoCloseBrackets: true,
        matchBrackets: true,
        styleActiveLine: true,
        tabSize: 4,
        indentUnit: 4,
        indentWithTabs: false,
        extraKeys: {
          'Ctrl-S': () => this.saveIndicatorFromShortcut(),
          'Cmd-S': () => this.saveIndicatorFromShortcut()
        }
      })
      this.cmInstance.setValue(this.currentCode)
      this.cmInstance.on('change', (cm) => {
        const val = cm.getValue()
        if (val !== this.currentCode) {
          this.currentCode = val
          this.codeDirty = true
          this.codeQualityChecked = false
          this.codeQualityHints = []
        }
      })
      this.cmInstance.refresh()
      this.applyCodeMirrorReadOnly()
    },
    applyCodeMirrorReadOnly () {
      if (!this.cmInstance) return
      const ro = this.selectedIndicatorCodeHidden
      this.cmInstance.setOption('readOnly', ro)
      this.cmInstance.refresh()
    },
    castIndicatorParamValue,
    parseIndicatorParamSpecs (code) {
      return parseIndicatorParamSpecs(code, this.$t('indicatorIde.paramPanel.range'))
    },
    parseIndicatorParamRaw (code) {
      const params = {}
      for (const spec of this.parseIndicatorParamSpecs(code || '')) {
        params[spec.name] = spec.defaultValue
      }
      return params
    },
    normalizeIndicatorParamMap (params, specs = this.currentIndicatorParamSpecs) {
      const out = {}
      for (const spec of specs || []) {
        const hasValue = params && Object.prototype.hasOwnProperty.call(params, spec.name)
        out[spec.name] = this.castIndicatorParamValue(hasValue ? params[spec.name] : spec.defaultValue, spec.type)
      }
      return out
    },
    loadIndicatorParamDefaults () {
      if (!this.userId) return
      try {
        const raw = storage.get(indicatorParamDefaultsStorageKey(this.userId))
        const parsed = typeof raw === 'string' ? JSON.parse(raw) : raw
        this.indicatorParamOverrides = parsed && typeof parsed === 'object' ? parsed : {}
      } catch (_) {
        this.indicatorParamOverrides = {}
      }
    },
    persistIndicatorParamDefaults () {
      if (!this.userId) return
      try {
        storage.set(indicatorParamDefaultsStorageKey(this.userId), JSON.stringify(this.indicatorParamOverrides || {}))
      } catch (_) { /* ignore quota */ }
    },
    resolveIndicatorRuntimeParams (indicator, code) {
      if (!indicator) return {}
      const specs = this.parseIndicatorParamSpecs(code || this.getIndicatorExecutableCode(indicator, undefined) || '')
      const defaults = {}
      specs.forEach(spec => { defaults[spec.name] = spec.defaultValue })
      const id = indicator.id != null ? String(indicator.id) : ''
      const saved = id && this.indicatorParamOverrides && this.indicatorParamOverrides[id]
        ? this.indicatorParamOverrides[id]
        : {}
      return this.normalizeIndicatorParamMap({ ...defaults, ...saved }, specs)
    },
    resetIndicatorParamDraft (preferCurrent = true) {
      const source = preferCurrent ? this.currentIndicatorParamValues : {}
      this.indicatorParamDraft = this.normalizeIndicatorParamMap(source)
    },
    openIndicatorParamsDrawer () {
      this.resetIndicatorParamDraft(true)
      this.paramDrawerVisible = true
    },
    onIndicatorParamDraftChange (spec, value) {
      const next = {
        ...this.indicatorParamDraft,
        [spec.name]: this.castIndicatorParamValue(value, spec.type)
      }
      this.indicatorParamDraft = this.normalizeIndicatorParamMap(next)
    },
    applyIndicatorParams () {
      if (!this.selectedIndicatorObj || !this.currentIndicatorParamSpecs.length) return
      const id = String(this.selectedIndicatorObj.id)
      const next = this.normalizeIndicatorParamMap(this.indicatorParamDraft)
      this.$set(this.indicatorParamOverrides, id, next)
      this.syncSelectedIndicatorToChart()
      this.$message.success(this.$t('indicatorIde.paramPanel.applySuccess'))
    },
    saveIndicatorParamDefaults () {
      if (!this.selectedIndicatorObj || !this.currentIndicatorParamSpecs.length) return
      const id = String(this.selectedIndicatorObj.id)
      const next = this.normalizeIndicatorParamMap(this.indicatorParamDraft)
      this.$set(this.indicatorParamOverrides, id, next)
      this.persistIndicatorParamDefaults()
      this.syncSelectedIndicatorToChart()
      this.$message.success(this.$t('indicatorIde.paramPanel.saveSuccess'))
    },
    resetIndicatorParamsToDeclared () {
      if (!this.selectedIndicatorObj) return
      const id = String(this.selectedIndicatorObj.id)
      const defaults = this.normalizeIndicatorParamMap({})
      this.indicatorParamDraft = defaults
      this.$delete(this.indicatorParamOverrides, id)
      this.persistIndicatorParamDefaults()
      this.syncSelectedIndicatorToChart()
    },
    writeIndicatorParamsToCode () {
      if (this.selectedIndicatorCodeHidden || !this.currentIndicatorParamSpecs.length) return
      const nextCode = this.applyIndicatorParamsToCode(this.currentCode || '', this.normalizeIndicatorParamMap(this.indicatorParamDraft))
      if (nextCode === this.currentCode) {
        this.$message.info(this.$t('indicatorIde.applyCandidateNoChanges'))
        return
      }
      this.currentCode = nextCode
      this.codeDirty = true
      if (this.cmInstance) this.cmInstance.setValue(nextCode)
      this.syncSelectedIndicatorToChart(nextCode)
      this.$message.success(this.$t('indicatorIde.paramPanel.writeSuccess'))
    },
    formatIndicatorParamValue (value) {
      if (typeof value === 'boolean') return value ? 'true' : 'false'
      if (value == null || value === '') return '--'
      return String(value)
    },
    extractSignalAlertOptions (code) {
      return [
        { key: 'any', label: this.$t('indicatorIde.signalAlert.allSignals') },
        ...extractIndicatorSignalLabels(code).map(label => ({
          key: `text:${label.toLowerCase()}`,
          label
        }))
      ]
    },
    signalAlertKeyLabel (key) {
      const found = this.signalAlertSignalOptions.find(item => item.key === key)
      if (found) return found.label
      const raw = String(key || '')
      if (raw === 'any') return this.$t('indicatorIde.signalAlert.allSignals')
      return raw.replace(/^text:/, '')
    },
    signalAlertChannelLabel (channel) {
      const map = {
        browser: this.$t('indicatorIde.signalAlert.browser'),
        email: this.$t('indicatorIde.signalAlert.email'),
        telegram: this.$t('indicatorIde.signalAlert.telegram'),
        webhook: this.$t('indicatorIde.signalAlert.webhook')
      }
      return map[channel] || channel
    },
    async loadSignalAlertNotificationDefaults () {
      if (this._signalAlertDefaultsPromise) return this._signalAlertDefaultsPromise
      this.signalAlertDefaultsLoading = true
      this._signalAlertDefaultsPromise = (async () => {
        try {
          const res = await getNotificationSettings()
          if (res && res.code === 1 && res.data) {
            const supported = new Set(['browser', 'email', 'telegram', 'webhook'])
            const configuredChannels = Array.isArray(res.data.default_channels)
              ? res.data.default_channels.map(channel => String(channel || '').toLowerCase()).filter(channel => supported.has(channel))
              : []
            this.signalAlertNotificationDefaults = {
              channels: configuredChannels.length ? Array.from(new Set(configuredChannels)) : ['browser'],
              email: res.data.email || '',
              telegramChatId: res.data.telegram_chat_id || '',
              telegramBotToken: res.data.telegram_bot_token || '',
              webhookUrl: res.data.webhook_url || '',
              webhookToken: res.data.webhook_token || '',
              webhookSigningSecret: res.data.webhook_signing_secret || ''
            }
          }
        } catch (error) {
          // Profile defaults are optional; task creation remains available.
        } finally {
          this.signalAlertDefaultsLoaded = true
          this.signalAlertDefaultsLoading = false
        }
      })()
      try {
        return await this._signalAlertDefaultsPromise
      } finally {
        this._signalAlertDefaultsPromise = null
      }
    },
    resetSignalAlertForm () {
      const ind = this.selectedIndicatorObj || {}
      const current = this.signalAlertWatchlistOptions.find(w => `${w.market}:${w.symbol}` === `${this.market}:${this.symbol}`) || {}
      const defaults = this.signalAlertNotificationDefaults || {}
      this.signalAlertEditingId = null
      this.signalAlertForm = {
        watchlistKey: `${this.market}:${this.symbol}`,
        market: this.market,
        symbol: this.symbol,
        symbolName: current.name || '',
        timeframe: this.timeframe,
        signalKeys: ['any'],
        channels: Array.isArray(defaults.channels) && defaults.channels.length ? [...defaults.channels] : ['browser'],
        email: defaults.email || '',
        telegramChatId: defaults.telegramChatId || '',
        telegramBotToken: defaults.telegramBotToken || '',
        webhookUrl: defaults.webhookUrl || '',
        webhookToken: defaults.webhookToken || '',
        webhookSigningSecret: defaults.webhookSigningSecret || ''
      }
      if (!ind.id) return
      const opts = this.signalAlertSignalOptions
      if (opts && opts.length === 2 && opts[1].key !== 'any') {
        this.signalAlertForm.signalKeys = [opts[1].key]
      }
    },
    async openSignalAlertModal () {
      if (!this.selectedIndicatorId) {
        this.$message.warning(this.$t('indicatorIde.signalAlert.selectIndicatorWarning'))
        return
      }
      if (!this.signalAlertDefaultsLoaded) await this.loadSignalAlertNotificationDefaults()
      this.resetSignalAlertForm()
      this.signalAlertActiveTab = 'create'
      this.signalAlertModalVisible = true
      this.loadSignalAlertTasks()
    },
    closeSignalAlertModal () {
      this.signalAlertModalVisible = false
      this.signalAlertEditingId = null
    },
    onSignalAlertWatchlistChange (value) {
      const [market, ...symbolParts] = String(value || '').split(':')
      const symbol = symbolParts.join(':')
      const item = this.signalAlertWatchlistOptions.find(w => `${w.market}:${w.symbol}` === value) || {}
      this.signalAlertForm.market = market || this.market
      this.signalAlertForm.symbol = symbol || this.symbol
      this.signalAlertForm.symbolName = item.name || ''
    },
    buildSignalAlertPayload () {
      const form = this.signalAlertForm || {}
      const params = this.currentIndicatorParamValues || {}
      return {
        indicator_id: this.selectedIndicatorId,
        indicator_name: this.selectedIndicatorDisplayName,
        market: form.market || this.market,
        symbol: form.symbol || this.symbol,
        symbol_name: form.symbolName || '',
        timeframe: form.timeframe || this.timeframe,
        signal_keys: Array.isArray(form.signalKeys) && form.signalKeys.length ? form.signalKeys : ['any'],
        channels: Array.isArray(form.channels) && form.channels.length ? form.channels : ['browser'],
        targets: {
          email: form.email || '',
          telegram_chat_id: form.telegramChatId || '',
          telegram_bot_token: form.telegramBotToken || '',
          webhook_url: form.webhookUrl || '',
          webhook_token: form.webhookToken || '',
          webhook_signing_secret: form.webhookSigningSecret || ''
        },
        params
      }
    },
    async loadSignalAlertTasks () {
      this.signalAlertLoading = true
      try {
        const res = await request({
          url: '/api/indicator/signal-alerts',
          method: 'get'
        })
        if (res && res.code === 1) {
          this.signalAlertTasks = Array.isArray(res.data) ? res.data : []
        } else {
          this.$message.error((res && res.msg) || this.$t('indicatorIde.signalAlert.loadFailed'))
        }
      } catch (e) {
        this.$message.error((e && e.message) || this.$t('indicatorIde.signalAlert.loadFailed'))
      } finally {
        this.signalAlertLoading = false
      }
    },
    async submitSignalAlertTask () {
      if (!this.selectedIndicatorId) return
      const payload = this.buildSignalAlertPayload()
      if (!payload.symbol) {
        this.$message.warning(this.$t('indicatorIde.signalAlert.selectSymbolWarning'))
        return
      }
      if (payload.channels.includes('email') && !payload.targets.email) {
        this.$message.warning(this.$t('indicatorIde.signalAlert.fillEmail'))
        return
      }
      if (payload.channels.includes('telegram') && !payload.targets.telegram_chat_id) {
        this.$message.warning(this.$t('indicatorIde.signalAlert.fillTelegram'))
        return
      }
      if (payload.channels.includes('webhook') && !payload.targets.webhook_url) {
        this.$message.warning(this.$t('indicatorIde.signalAlert.fillWebhook'))
        return
      }
      this.signalAlertSaving = true
      try {
        const res = await request({
          url: this.signalAlertEditingId
            ? `/api/indicator/signal-alerts/${this.signalAlertEditingId}`
            : '/api/indicator/signal-alerts',
          method: this.signalAlertEditingId ? 'put' : 'post',
          data: payload
        })
        if (res && res.code === 1) {
          this.$message.success(this.signalAlertEditingId ? this.$t('indicatorIde.signalAlert.updated') : this.$t('indicatorIde.signalAlert.created'))
          this.signalAlertEditingId = null
          this.signalAlertActiveTab = 'tasks'
          await this.loadSignalAlertTasks()
        } else {
          this.$message.error((res && res.msg) || this.$t('indicatorIde.signalAlert.saveFailed'))
        }
      } catch (e) {
        this.$message.error((e && e.message) || this.$t('indicatorIde.signalAlert.saveFailed'))
      } finally {
        this.signalAlertSaving = false
      }
    },
    editSignalAlertTask (task) {
      if (!task) return
      this.signalAlertEditingId = task.id
      const key = `${task.market}:${task.symbol}`
      const defaults = this.signalAlertNotificationDefaults || {}
      const targets = task.targets || {}
      this.signalAlertForm = {
        watchlistKey: key,
        market: task.market || this.market,
        symbol: task.symbol || this.symbol,
        symbolName: task.symbol_name || '',
        timeframe: task.timeframe || this.timeframe,
        signalKeys: Array.isArray(task.signal_keys) && task.signal_keys.length ? [...task.signal_keys] : ['any'],
        channels: Array.isArray(task.channels) && task.channels.length ? [...task.channels] : ['browser'],
        email: targets.email || defaults.email || '',
        telegramChatId: targets.telegram_chat_id || defaults.telegramChatId || '',
        telegramBotToken: targets.telegram_bot_token || defaults.telegramBotToken || '',
        webhookUrl: targets.webhook_url || defaults.webhookUrl || '',
        webhookToken: targets.webhook_token || defaults.webhookToken || '',
        webhookSigningSecret: targets.webhook_signing_secret || defaults.webhookSigningSecret || ''
      }
      this.signalAlertActiveTab = 'create'
    },
    async toggleSignalAlertTask (task) {
      if (!task || !task.id) return
      const action = task.status === 'running' ? 'pause' : 'resume'
      try {
        const res = await request({
          url: `/api/indicator/signal-alerts/${task.id}/${action}`,
          method: 'post'
        })
        if (res && res.code === 1) {
          this.$message.success(action === 'pause' ? this.$t('indicatorIde.signalAlert.pausedMessage') : this.$t('indicatorIde.signalAlert.resumedMessage'))
          await this.loadSignalAlertTasks()
        } else {
          this.$message.error((res && res.msg) || this.$t('indicatorIde.signalAlert.actionFailed'))
        }
      } catch (e) {
        this.$message.error((e && e.message) || this.$t('indicatorIde.signalAlert.actionFailed'))
      }
    },
    async testSignalAlertTask (task) {
      if (!task || !task.id) return
      try {
        const res = await request({
          url: `/api/indicator/signal-alerts/${task.id}/test`,
          method: 'post'
        })
        if (res && res.code === 1) {
          const triggered = res.data && res.data.triggered
          this.$message.info(triggered ? this.$t('indicatorIde.signalAlert.testTriggered') : this.$t('indicatorIde.signalAlert.testNoSignal'))
          await this.loadSignalAlertTasks()
        } else {
          this.$message.error((res && res.msg) || this.$t('indicatorIde.signalAlert.testFailed'))
        }
      } catch (e) {
        this.$message.error((e && e.message) || this.$t('indicatorIde.signalAlert.testFailed'))
      }
    },
    deleteSignalAlertTask (task) {
      if (!task || !task.id) return
      Modal.confirm({
        title: this.$t('indicatorIde.signalAlert.deleteConfirmTitle'),
        content: this.$t('indicatorIde.signalAlert.deleteConfirmContent', { symbol: task.symbol || '', timeframe: task.timeframe || '' }),
        okText: this.$t('indicatorIde.signalAlert.delete'),
        cancelText: this.$t('dashboard.indicator.editor.cancel'),
        okType: 'danger',
        getContainer: () => this.resolveIdeFullscreenMountNode() || document.body,
        onOk: async () => {
          const res = await request({
            url: `/api/indicator/signal-alerts/${task.id}`,
            method: 'delete'
          })
          if (res && res.code === 1) {
            this.$message.success(this.$t('indicatorIde.signalAlert.deleted'))
            await this.loadSignalAlertTasks()
          } else {
            this.$message.error((res && res.msg) || this.$t('indicatorIde.signalAlert.deleteFailed'))
          }
        }
      })
    },
    onIndicatorChange (id) {
      const ind = this.indicators.find(i => Number(i.id) === Number(id))
      if (ind) {
        this.currentCode = ind.code || ''
        this.codeDirty = false
        if (this.cmInstance) {
          this.cmInstance.setValue(this.currentCode)
        }
        this.syncSelectedIndicatorToChart()
        this.resetIndicatorParamDraft(true)
        this.loadAiWorkspace(id)
      } else {
        this.currentCode = ''
        this.codeDirty = false
        this.chartVisibleIndicatorIds = []
        if (this.cmInstance) {
          this.cmInstance.setValue('')
        }
        this.syncSelectedIndicatorToChart()
        this.indicatorParamDraft = {}
        this.resetAiWorkspaceState()
      }
      this.$nextTick(() => this.applyCodeMirrorReadOnly())
    },
    isIndicatorCodeHidden (indicator) {
      const o = indicator || {}
      return Number(o.code_hidden || 0) === 1 || (Number(o.is_buy || 0) === 1 && Number(o.is_encrypted || 0) === 1)
    },
    getIndicatorExecutableCode (indicator, codeOverride) {
      const ind = indicator || {}
      if (this.isIndicatorCodeHidden(ind)) {
        return String(ind.runtime_code || ind.runtimeCode || ind.run_code || '')
      }
      if (typeof codeOverride === 'string') return codeOverride
      if (Number(this.selectedIndicatorId) === Number(ind.id)) {
        return this.currentCode || ind.code || ''
      }
      return ind.code || ''
    },
    extractIndicatorNameFromCode (code) {
      const raw = String(code || '')
      if (!raw.trim()) return ''
      const assignmentName = extractIndicatorMetadataString(raw, 'my_indicator_name')
      if (assignmentName) return assignmentName
      const outputName = raw.match(/['"]name['"]\s*:\s*(['"])(.*?)\1/)
      if (outputName && outputName[2] && outputName[2].trim()) {
        return outputName[2].trim()
      }
      return ''
    },
    extractIndicatorDescriptionFromCode (code) {
      return extractIndicatorMetadataString(code, 'my_indicator_description')
    },
    indicatorDisplayName (indicator) {
      const ind = indicator || {}
      if (!ind.id && !ind.name) return '--'
      const code = this.getIndicatorExecutableCode(ind, undefined)
      const codeName = this.extractIndicatorNameFromCode(code)
      return codeName || ind.name || (`Indicator #${ind.id}`)
    },
    resolveIndicatorNameForSave (indicator, code) {
      const ind = indicator || {}
      const codeName = this.extractIndicatorNameFromCode(code)
      return codeName || ind.name || (ind.id ? `Indicator #${ind.id}` : 'New Indicator')
    },
    resolveIndicatorDescriptionForSave (indicator, code) {
      const storedDescription = String((indicator && indicator.description) || '').trim()
      return storedDescription || this.extractIndicatorDescriptionFromCode(code)
    },
    isIdePythonActiveItem (item) {
      if (!item) return false
      if (item.type === 'python') return true
      if (item.id === 'selected-python-indicator') return true
      if (String(item.id || '').startsWith('ide-py-')) return true
      return false
    },
    buildIdePythonIndicatorForChart (ind, codeForChart, paneId = this.activeChartPaneId) {
      if (!ind) return null
      const code = codeForChart != null ? codeForChart : (ind.code || '')
      if (!code || !String(code).trim()) return null
      const chartId = `ide-py-${ind.id}`
      const runtimeParams = this.resolveIndicatorRuntimeParams(ind, code)
      return {
        ...ind,
        id: chartId,
        instanceId: chartId,
        originalId: ind.id,
        type: 'python',
        code,
        params: runtimeParams,
        calculate: async (klineData, params = {}) => {
          const chart = this.getChartRef(paneId)
          if (!chart || typeof chart.executePythonStrategy !== 'function') return null
          return chart.executePythonStrategy(code, klineData, { ...runtimeParams, ...(params || {}) }, {
            ...ind,
            originalId: ind.id,
            id: ind.id,
            userId: this.userId
          })
        }
      }
    },
    syncSelectedIndicatorToChart (codeOverride) {
      const nonPython = this.activeIndicators.filter(item => !this.isIdePythonActiveItem(item))
      const pythonBlocks = []
      if (this.chartIndicatorRunning) {
        const seen = new Set()
        for (const rawId of this.chartVisibleIndicatorIds || []) {
          const id = Number(rawId)
          if (isNaN(id) || seen.has(id)) continue
          seen.add(id)
          const ind = this.indicators.find(i => Number(i.id) === id)
          if (!ind) continue
          const code = this.getIndicatorExecutableCode(ind, Number(this.selectedIndicatorId) === id ? codeOverride : undefined)
          const built = this.buildIdePythonIndicatorForChart(ind, code, this.activeChartPaneId)
          if (built) pythonBlocks.push(built)
        }
      }
      this.activeIndicators = [...nonPython, ...pythonBlocks]
      this.$nextTick(() => {
        const chart = this.getChartRef()
        if (chart && typeof chart.updateIndicators === 'function') {
          chart.updateIndicators()
        }
      })
    },
    toggleChartIndicatorRun () {
      if (!this.chartIndicatorRunning && this.chartIndicatorToggleDisabled) return
      if (!this.chartIndicatorRunning && !this.chartVisibleIndicatorIds.length && this.selectedIndicatorId != null) {
        this.chartVisibleIndicatorIds = [Number(this.selectedIndicatorId)]
      }
      this.chartIndicatorRunning = !this.chartIndicatorRunning
      this.syncSelectedIndicatorToChart()
    },
    onWatchlistDropdownVisibleChange (visible) {
      if (visible && !this.loadingWatchlist) this.loadWatchlist()
    },
    onIndicatorDropdownVisibleChange (visible) {
      this.indicatorDropdownVisible = visible
      if (!visible) {
        this.indicatorSearchQuery = ''
        return
      }
      this.$nextTick(() => {
        const input = this.$refs.indicatorSearchInput
        if (input && typeof input.focus === 'function') input.focus()
      })
      if (this.loadingIndicators) return
      if (!this.indicators.length) {
        this.loadIndicators()
        return
      }
      if (Date.now() - Number(this.indicatorsLoadedAt || 0) > 30000) {
        this.loadIndicators({ background: true })
      }
    },
    openIndicatorMarketPicker () {
      this.indicatorDropdownVisible = false
      this.indicatorMarketVisible = true
    },
    async handleMarketIndicatorAcquired ({ item }) {
      await this.loadIndicators({ background: true })
      const marketId = Number(item && item.id)
      const name = String((item && item.name) || '')
      const local = this.indicators.find(indicator => Number(indicator.source_indicator_id) === marketId) ||
        [...this.indicators].reverse().find(indicator => Number(indicator.is_buy) === 1 && String(indicator.name || '') === name)
      if (!local) return
      this.selectedIndicatorId = local.id
      this.chartVisibleIndicatorIds = [Number(local.id)]
      this.onIndicatorChange(local.id)
      this.persistIdeSelectionPreference()
    },
    onChartIndicatorCheckChange (rawId, checked) {
      const id = Number(rawId)
      if (isNaN(id)) return
      if (checked) {
        if (!this.chartVisibleIndicatorIds.includes(id)) {
          this.chartVisibleIndicatorIds = [...this.chartVisibleIndicatorIds, id]
        }
      } else {
        this.chartVisibleIndicatorIds = this.chartVisibleIndicatorIds.filter(x => Number(x) !== id)
      }
      this.syncSelectedIndicatorToChart()
      this.persistIdeSelectionPreference()
    },
    selectEditorIndicator (rawId) {
      this.indicatorDropdownVisible = false
      this.selectedIndicatorId = rawId
      const id = Number(rawId)
      if (!isNaN(id)) {
        this.chartVisibleIndicatorIds = [id]
      }
      this.onIndicatorChange(rawId)
      this.persistIdeSelectionPreference()
    },
    resolveIdeFullscreenMountNode () {
      const fs = document.fullscreenElement || document.webkitFullscreenElement
      const ch = this.$refs.chartFullscreenEl
      const ed = this.$refs.editorFullscreenEl
      if (ch && fs === ch) return ch
      if (ed && fs === ed) return ed
      return null
    },
    ideModalGetContainer () {
      return this.resolveIdeFullscreenMountNode() || document.body
    },
    applyIdeOverlayContainers () {
      const mount = this.resolveIdeFullscreenMountNode()
      const target = mount || document.body
      try {
        message.destroy()
        message.config({ getContainer: () => target })
      } catch (_) {}
    },
    chartToolbarGetPopupContainer () {
      const fs = document.fullscreenElement || document.webkitFullscreenElement
      const ch = this.$refs.chartFullscreenEl
      if (ch && fs === ch) return ch
      if (this.chartFullscreen && ch) return ch
      return document.body
    },
    async toggleEditorFullscreen () {
      const el = this.$refs.editorFullscreenEl
      if (!el) return
      try {
        const fsEl = document.fullscreenElement || document.webkitFullscreenElement
        if (fsEl === el) {
          if (document.exitFullscreen) await document.exitFullscreen()
          else if (document.webkitExitFullscreen) await document.webkitExitFullscreen()
        } else if (el.requestFullscreen) await el.requestFullscreen()
        else if (el.webkitRequestFullscreen) await el.webkitRequestFullscreen()
      } catch (e) {
        console.warn('fullscreen', e)
      }
      this.$nextTick(() => this.onGlobalFullscreenChange())
    },
    async toggleChartFullscreen () {
      const el = this.$refs.chartFullscreenEl
      if (!el) return
      try {
        const fsEl = document.fullscreenElement || document.webkitFullscreenElement
        if (fsEl === el) {
          if (document.exitFullscreen) await document.exitFullscreen()
          else if (document.webkitExitFullscreen) await document.webkitExitFullscreen()
        } else if (el.requestFullscreen) await el.requestFullscreen()
        else if (el.webkitRequestFullscreen) await el.webkitRequestFullscreen()
      } catch (e) {
        console.warn('fullscreen', e)
      }
      this.$nextTick(() => this.onGlobalFullscreenChange())
    },
    onGlobalFullscreenChange () {
      const fs = document.fullscreenElement || document.webkitFullscreenElement
      const ed = this.$refs.editorFullscreenEl
      const ch = this.$refs.chartFullscreenEl
      this.editorFullscreen = !!(ed && fs === ed)
      this.chartFullscreen = !!(ch && fs === ch)
      this.applyIdeOverlayContainers()
      this.$nextTick(() => {
        if (this.cmInstance) this.cmInstance.refresh()
        const chart = this.getChartRef()
        const inst = chart && chart.chartRef
        if (inst && typeof inst.resize === 'function') {
          try { inst.resize() } catch (_) {}
        }
      })
    },
    handleIndicatorToggle ({ action, indicator }) {
      if (!indicator || (!indicator.id && !indicator.instanceId)) return
      const targetInstanceId = indicator.instanceId || indicator.id
      const parseIdeDbId = (s) => {
        const m = String(s || '').match(/^ide-py-(\d+)$/)
        return m ? Number(m[1]) : null
      }
      if (action === 'remove') {
        const dbId = parseIdeDbId(indicator.id) || parseIdeDbId(targetInstanceId)
        if (dbId != null && !isNaN(dbId)) {
          this.chartVisibleIndicatorIds = this.chartVisibleIndicatorIds.filter(x => Number(x) !== dbId)
        } else if (String(indicator.id) === 'selected-python-indicator' || String(targetInstanceId) === 'selected-python-indicator') {
          if (this.selectedIndicatorId != null) {
            this.chartVisibleIndicatorIds = this.chartVisibleIndicatorIds.filter(x => Number(x) !== Number(this.selectedIndicatorId))
          }
        }
      }
      if (action === 'add') {
        this.activeIndicators = [...this.activeIndicators, { ...indicator, instanceId: targetInstanceId, calculate: null }]
      } else if (action === 'update') {
        this.activeIndicators = this.activeIndicators.map(item => {
          if ((item.instanceId || item.id) !== targetInstanceId) return item
          return {
            ...item,
            ...indicator,
            instanceId: targetInstanceId,
            params: indicator.params && typeof indicator.params === 'object' ? { ...indicator.params } : (item.params || {}),
            style: indicator.style && typeof indicator.style === 'object'
              ? { color: indicator.style.color || '', lineWidth: Number(indicator.style.lineWidth || 2) }
              : (item.style || { color: '', lineWidth: 2 }),
            calculate: null
          }
        })
      } else if (action === 'remove') {
        this.activeIndicators = this.activeIndicators.filter(item => (item.instanceId || item.id) !== targetInstanceId)
      }
      this.syncSelectedIndicatorToChart()
    },

    // ===== Save =====
    openSaveAsIndicatorModal () {
      const base =
        (this.selectedIndicatorObj && this.selectedIndicatorObj.name) ||
        this.$t('indicatorIde.saveAsDefaultName')
      this.saveAsName = `${base}${this.$t('indicatorIde.nameCopySuffix')}`
      this.showSaveAsModal = true
    },
    async confirmSaveAsIndicator () {
      if (!this.userId) return
      const name = (this.saveAsName || '').trim()
      if (!name) {
        this.$message.warning(this.$t('indicatorIde.saveAsNameRequired'))
        return
      }
      const code = this.cmInstance ? this.cmInstance.getValue() : this.currentCode
      if (!code || !String(code).trim()) {
        this.$message.warning(this.$t('indicatorIde.saveAsNeedCode'))
        return
      }
      this.savingAs = true
      try {
        const res = await request({
          url: '/api/indicator/saveIndicator',
          method: 'post',
          data: { userid: this.userId, id: 0, code, name }
        })
        if (res && res.code === 1) {
          await this.loadIndicators()
          const newId = (res.data && res.data.id) || null
          let targetId = newId
          if (!targetId && this.indicators.length) {
            targetId = this.indicators.reduce((maxId, item) => Math.max(maxId, Number(item.id) || 0), 0)
          }
          if (targetId) {
            const tid = Number(targetId)
            if (!this.chartVisibleIndicatorIds.includes(tid)) {
              this.chartVisibleIndicatorIds = [...this.chartVisibleIndicatorIds, tid]
            }
            this.selectedIndicatorId = targetId
            this.onIndicatorChange(targetId)
            this.codeDirty = false
            this.showSaveAsModal = false
            this.$message.success(this.$t('indicatorIde.saveAsSuccess'))
          } else {
            this.$message.error(this.$t('indicatorIde.saveAsFailed'))
          }
        } else {
          this.$message.error((res && res.msg) || this.$t('indicatorIde.saveAsFailed'))
        }
      } catch (e) {
        this.$message.error(this.$t('indicatorIde.saveAsFailed') + ': ' + (e.message || ''))
      } finally {
        this.savingAs = false
      }
    },
    handleGlobalSaveShortcut (event) {
      if (!event || (!event.ctrlKey && !event.metaKey) || String(event.key || '').toLowerCase() !== 's') return
      if (this.$route && this.$route.path === '/strategy-ide' && this.$route.query && this.$route.query.tab === 'script') return
      event.preventDefault()
      this.saveIndicatorFromShortcut()
    },
    saveIndicatorFromShortcut () {
      if (!this.selectedIndicatorId || !this.userId) return
      if (this.selectedIndicatorCodeHidden) {
        this.$message.warning(this.$t('indicatorIde.saveBlockedHiddenCode'))
        return
      }
      if (!this.codeDirty) {
        this.$message.info(this.$t('indicatorIde.noChangesToSave'))
        return
      }
      this.saveIndicator()
    },

    async saveIndicator () {
      if (!this.selectedIndicatorId || !this.userId) return false
      if (this.savingIndicator) return false
      if (this.selectedIndicatorCodeHidden) {
        this.$message.warning(this.$t('indicatorIde.saveBlockedHiddenCode'))
        return false
      }
      const indicator = this.selectedIndicatorObj || {}
      const code = this.cmInstance ? this.cmInstance.getValue() : this.currentCode
      const nextName = this.resolveIndicatorNameForSave(indicator, code)
      const nextDescription = this.resolveIndicatorDescriptionForSave(indicator, code)
      this.savingIndicator = true
      try {
        const res = await request({
          url: '/api/indicator/saveIndicator',
          method: 'post',
          data: {
            id: this.selectedIndicatorId,
            code,
            name: nextName,
            description: nextDescription,
            allowEmptyDraft: true,
            userid: this.userId,
            publishToCommunity: !!indicator.publish_to_community,
            pricingType: indicator.pricing_type || 'free',
            price: Number(indicator.price || 0),
            vipFree: !!indicator.vip_free,
            codeHidden: !!indicator.is_encrypted
          }
        })
        if (res && res.code === 1) {
          this.currentCode = code
          this.codeDirty = false
          this.$message.success(this.$t('indicatorIde.saved'))
          const ind = this.indicators.find(i => i.id === this.selectedIndicatorId)
          if (ind) {
            ind.code = code
            ind.name = nextName
            ind.description = nextDescription
          }
          this.syncSelectedIndicatorToChart(code)
          if (this.showCodeVersionDrawer) this.loadCodeVersions()
          return true
        } else {
          const m = (res && res.msg) || ''
          if (m === 'purchased_asset_cannot_publish') {
            this.$message.warning(this.$t('indicatorIde.publishBlockedPurchased'))
          } else {
            this.$message.error(m || this.$t('indicatorIde.saveFailed'))
          }
          return false
        }
      } catch (e) {
        const data = e && e.response && e.response.data
        const m = (data && data.msg) || ''
        if (m === 'purchased_asset_cannot_publish') {
          this.$message.warning(this.$t('indicatorIde.publishBlockedPurchased'))
        } else {
          this.$message.error((e && e.message) || this.$t('indicatorIde.saveFailed'))
        }
        return false
      } finally {
        this.savingIndicator = false
      }
    },
    openCodeVersionDrawer () {
      if (!this.selectedIndicatorId) return
      this.showCodeVersionDrawer = true
      this.closeCodeVersionPreview()
      this.loadCodeVersions()
    },
    async loadCodeVersions () {
      if (!this.selectedIndicatorId) return
      this.codeVersionLoading = true
      try {
        const res = await request({
          url: '/api/indicator/versions',
          method: 'get',
          params: { indicatorId: this.selectedIndicatorId }
        })
        if (res && res.code === 1) {
          this.codeVersions = Array.isArray(res.data) ? res.data : []
        } else {
          this.$message.error((res && res.msg) || this.$t('indicatorIde.codeVersionLoadFailed'))
        }
      } catch (e) {
        this.$message.error((e && e.message) || this.$t('indicatorIde.codeVersionLoadFailed'))
      } finally {
        this.codeVersionLoading = false
      }
    },
    async previewCodeVersion (item) {
      if (!item || !item.id) return
      this.previewingCodeVersionId = item.id
      try {
        const res = await request({
          url: `/api/indicator/versions/${item.id}`,
          method: 'get'
        })
        if (this.previewingCodeVersionId !== item.id) return
        if (res && res.code === 1) {
          this.codeVersionPreview = res.data || null
        } else {
          this.$message.error((res && res.msg) || this.$t('indicatorIde.codeVersionLoadFailed'))
        }
      } catch (e) {
        if (this.previewingCodeVersionId !== item.id) return
        this.$message.error((e && e.message) || this.$t('indicatorIde.codeVersionLoadFailed'))
      } finally {
        if (this.previewingCodeVersionId === item.id) this.previewingCodeVersionId = null
      }
    },
    closeCodeVersionPreview () {
      this.codeVersionPreview = null
    },
    closeCodeVersionDrawer () {
      this.showCodeVersionDrawer = false
      this.previewingCodeVersionId = null
      this.closeCodeVersionPreview()
    },
    confirmRestoreCodeVersion (item) {
      if (!item || !item.id) return
      Modal.confirm({
        title: this.$t('indicatorIde.codeVersionRestoreTitle'),
        content: this.$t('indicatorIde.codeVersionRestoreContent', { version: item.version_no }),
        okText: this.$t('indicatorIde.codeVersionRestore'),
        cancelText: this.$t('dashboard.indicator.editor.cancel'),
        getContainer: () => this.resolveIdeFullscreenMountNode() || document.body,
        onOk: () => this.restoreCodeVersion(item)
      })
    },
    async restoreCodeVersion (item) {
      if (!item || !item.id) return
      this.restoringCodeVersionId = item.id
      try {
        const res = await request({
          url: '/api/indicator/versions/restore',
          method: 'post',
          data: { versionId: item.id }
        })
        if (res && res.code === 1 && res.data) {
          const nextCode = res.data.code || ''
          this.currentCode = nextCode
          this.codeDirty = false
          if (this.cmInstance) {
            this.cmInstance.setValue(nextCode)
            this.cmInstance.refresh()
          }
          const ind = this.indicators.find(i => Number(i.id) === Number(this.selectedIndicatorId))
          if (ind) {
            ind.code = nextCode
            ind.name = res.data.name || ind.name
            ind.description = res.data.description || ind.description
          }
          this.syncSelectedIndicatorToChart(nextCode)
          this.$message.success(this.$t('indicatorIde.codeVersionRestored'))
          this.closeCodeVersionPreview()
          await this.loadCodeVersions()
        } else {
          this.$message.error((res && res.msg) || this.$t('indicatorIde.codeVersionRestoreFailed'))
        }
      } catch (e) {
        this.$message.error((e && e.message) || this.$t('indicatorIde.codeVersionRestoreFailed'))
      } finally {
        this.restoringCodeVersionId = null
      }
    },
    formatCodeVersionTime (value) {
      if (!value) return '--'
      const m = moment(value)
      return m.isValid() ? m.format('YYYY-MM-DD HH:mm:ss') : String(value)
    },

    handleDeleteIndicator () {
      if (!this.selectedIndicatorId || !this.userId) return
      const ind = this.selectedIndicatorObj
      const name = (ind && ind.name) || ('#' + this.selectedIndicatorId)
      const h = this.$createElement
      const children = [
        h('p', { style: { margin: '0 0 8px' } }, [
          this.$t('dashboard.indicator.delete.confirmContent', { name })
        ])
      ]
      if (this.codeDirty) {
        children.push(
          h('p', { style: { margin: 0, color: 'var(--qd-warning)', fontSize: '13px' } }, [
            this.$t('indicatorIde.deleteUnsavedHint')
          ])
        )
      }
      Modal.confirm({
        title: this.$t('dashboard.indicator.delete.confirmTitle'),
        content: h('div', children),
        okText: this.$t('dashboard.indicator.delete.confirmOk'),
        cancelText: this.$t('dashboard.indicator.delete.confirmCancel'),
        okType: 'danger',
        getContainer: () => this.resolveIdeFullscreenMountNode() || document.body,
        onOk: () => this.confirmDeleteIndicator()
      })
    },

    async confirmDeleteIndicator () {
      if (!this.selectedIndicatorId || !this.userId) return
      const id = this.selectedIndicatorId
      this.deletingIndicator = true
      try {
        const res = await request({
          url: '/api/indicator/deleteIndicator',
          method: 'post',
          data: { id }
        })
        if (res && res.code === 1) {
          this.$message.success(this.$t('dashboard.indicator.delete.success'))
          this.chartVisibleIndicatorIds = this.chartVisibleIndicatorIds.filter(x => Number(x) !== Number(id))
          await this.loadIndicators()
          if (this.indicators.length > 0) {
            const first = this.indicators[0]
            this.selectedIndicatorId = first.id
            if (!this.chartVisibleIndicatorIds.length) {
              this.chartVisibleIndicatorIds = [Number(first.id)]
            }
            this.onIndicatorChange(first.id)
          } else {
            this.selectedIndicatorId = undefined
            this.chartVisibleIndicatorIds = []
            this.onIndicatorChange(undefined)
          }
        } else {
          this.$message.error((res && res.msg) || this.$t('dashboard.indicator.delete.failed'))
        }
      } catch (e) {
        const data = e && e.response && e.response.data
        this.$message.error((data && data.msg) || (e && e.message) || this.$t('dashboard.indicator.delete.failed'))
      } finally {
        this.deletingIndicator = false
      }
    },

    handleAIGenerateEnterKey (e) {
      if (e.ctrlKey || e.metaKey) {
        e.preventDefault()
        const target = e.target
        if (!target || typeof target.selectionStart !== 'number') {
          this.aiPrompt = `${this.aiPrompt || ''}\n`
          return
        }
        const start = target.selectionStart
        const end = target.selectionEnd
        const prompt = this.aiPrompt || ''
        this.aiPrompt = `${prompt.slice(0, start)}\n${prompt.slice(end)}`
        this.$nextTick(() => {
          target.selectionStart = start + 1
          target.selectionEnd = start + 1
        })
        return
      }
      e.preventDefault()
      if (!this.aiGenerating && this.aiPrompt && this.aiPrompt.trim()) this.handleAIGenerate()
    },
    resetAiWorkspaceState () {
      this.aiWorkspaceLoadToken += 1
      this.aiWorkspaceLoading = false
      this.aiMessages = []
      this.aiThread = null
      this.aiCandidate = null
      this.aiPreviewVisible = false
      this.aiRequestBaseCode = ''
      this.aiDebugSummary = null
    },
    async loadAiWorkspace (indicatorId) {
      const id = Number(indicatorId)
      const indicator = this.indicators.find(item => Number(item.id) === id)
      if (!id || !indicator || this.isIndicatorCodeHidden(indicator)) {
        this.resetAiWorkspaceState()
        return
      }
      const token = ++this.aiWorkspaceLoadToken
      this.aiWorkspaceLoading = true
      this.aiMessages = []
      this.aiThread = null
      this.aiCandidate = null
      try {
        const res = await request({ url: `/api/indicator/aiWorkspace/${id}`, method: 'get' })
        if (token !== this.aiWorkspaceLoadToken || Number(this.selectedIndicatorId) !== id) return
        if (res && res.code === 1 && res.data) {
          this.aiThread = res.data.thread || null
          this.aiMessages = Array.isArray(res.data.messages) ? res.data.messages : []
          const candidate = res.data.candidate
          if (candidate && candidate.candidate_code) {
            this.aiCandidate = {
              id: candidate.id,
              code: candidate.candidate_code,
              baseCodeHash: candidate.base_code_hash || '',
              baseCodeMatchesCurrent: candidate.base_code_matches_current !== false,
              validation: candidate.validation || {},
              summary: candidate.summary || {}
            }
          }
          this.$nextTick(this.scrollAiConversationToBottom)
        }
      } catch (e) {
        if (token === this.aiWorkspaceLoadToken) {
          this.$message.error((e && e.message) || this.$t('indicatorIde.aiWorkspaceLoadFailed'))
        }
      } finally {
        if (token === this.aiWorkspaceLoadToken) this.aiWorkspaceLoading = false
      }
    },
    scrollAiConversationToBottom () {
      const el = this.$refs.aiConversation
      if (el) el.scrollTop = el.scrollHeight
    },
    isActiveAiCandidateMessage (messageItem) {
      if (!this.aiCandidate || !messageItem || messageItem.role === 'user' || messageItem.message_type !== 'candidate') return false
      const candidateMessages = this.aiMessages.filter(item => item && item.role !== 'user' && item.message_type === 'candidate')
      const latestCandidateMessage = candidateMessages[candidateMessages.length - 1]
      const messageChangeId = Number(messageItem.change_id || 0)
      const candidateId = Number(this.aiCandidate.id || 0)
      if (messageChangeId && candidateId && messageChangeId === candidateId) return true
      return latestCandidateMessage === messageItem
    },
    useAiQuickPrompt (item) {
      const prompt = item && typeof item === 'object' ? item.label : item
      this.aiPrompt = String(prompt || '')
      this.aiInteractionMode = (item && item.mode) || 'auto'
      this.focusIndicatorAiPrompt()
    },
    clearAiWorkspace () {
      if (!this.selectedIndicatorId) return
      Modal.confirm({
        title: this.$t('indicatorIde.aiClearConversation'),
        content: this.$t('indicatorIde.aiClearConversationConfirm'),
        okText: this.$t('indicatorIde.aiClearConversation'),
        cancelText: this.$t('dashboard.indicator.editor.cancel'),
        getContainer: () => this.resolveIdeFullscreenMountNode() || document.body,
        onOk: async () => {
          const res = await request({ url: `/api/indicator/aiWorkspace/${this.selectedIndicatorId}`, method: 'delete' })
          if (res && res.code === 1) {
            this.aiMessages = []
            this.aiCandidate = null
            this.aiThread = null
            this.aiDebugSummary = null
          }
        }
      })
    },
    previewAiCandidate () {
      if (!this.aiCandidate || !this.aiCandidate.code) return
      this.aiPreviewVisible = true
      this.syncSelectedIndicatorToChart(this.aiCandidate.code)
      this.$message.info(this.$t('indicatorIde.aiPreviewing'))
    },
    applyAiCandidate () {
      if (!this.aiCandidate || !this.aiCandidate.code || !this.aiCandidateValidationPassed) return
      if (this.aiCandidateHasSourceConflict()) {
        Modal.confirm({
          title: this.$t('indicatorIde.aiEditorChangedTitle'),
          content: this.$t('indicatorIde.aiEditorChangedDesc'),
          okText: this.$t('indicatorIde.aiApply'),
          cancelText: this.$t('dashboard.indicator.editor.cancel'),
          getContainer: () => this.resolveIdeFullscreenMountNode() || document.body,
          onOk: () => this.applyAiCandidateCode(true)
        })
        return
      }
      this.applyAiCandidateCode()
    },
    aiCandidateHasSourceConflict (candidate = this.aiCandidate) {
      if (!candidate) return false
      const currentEditorCode = this.cmInstance ? this.cmInstance.getValue() : this.currentCode
      return candidate.baseCodeMatchesCurrent === false ||
        (!!this.codeDirty && (!candidate.baseCode || currentEditorCode !== candidate.baseCode))
    },
    async autoApplyAiCandidate () {
      if (!this.aiCandidate || !this.aiCandidate.code || !this.aiCandidateValidationPassed) return false
      if (this.aiCandidateHasSourceConflict()) return false
      await this.applyAiCandidateCode()
      return true
    },
    markLatestAiCandidateApplied () {
      for (let index = this.aiMessages.length - 1; index >= 0; index -= 1) {
        const item = this.aiMessages[index]
        if (!item || item.role === 'user' || item.message_type !== 'candidate') continue
        this.$set(item, 'change_status', 'applied')
        this.$set(item, 'content', this.$t('indicatorIde.aiApplied'))
        break
      }
    },
    async applyAiCandidateCode (forceFullReplacement = false) {
      const candidate = this.aiCandidate
      if (!candidate || !candidate.code) return
      const operations = candidateCodeEditOperations(candidate)
      let nextCode = candidate.code
      let useCodeEdits = !forceFullReplacement && operations.length > 0 && this.cmInstance
      if (useCodeEdits) {
        try {
          const preview = applyExactCodeEdits(this.cmInstance.getValue(), operations)
          useCodeEdits = preview.code === candidate.code
        } catch (_) {
          useCodeEdits = false
        }
      }
      if (this.cmInstance) {
        if (useCodeEdits) nextCode = applyCodeEditsToCodeMirror(this.cmInstance, operations)
        else nextCode = setCodeMirrorValueWithHighlight(this.cmInstance, candidate.code)
        this.cmInstance.refresh()
      }
      this.currentCode = nextCode
      this.codeDirty = true
      this.aiPreviewVisible = false
      this.syncSelectedIndicatorToChart(nextCode)
      await this.fetchCodeQualityHints(nextCode)
      if (candidate.id) {
        await request({
          url: `/api/indicator/aiWorkspace/changes/${candidate.id}/status`,
          method: 'post',
          data: { status: 'applied' }
        }).catch(() => {})
      }
      this.markLatestAiCandidateApplied()
      this.aiCandidate = null
      this.$message.success(this.$t('indicatorIde.aiApplied'))
    },
    async discardAiCandidate () {
      const candidate = this.aiCandidate
      if (!candidate) return
      if (candidate.id) {
        try {
          await request({
            url: `/api/indicator/aiWorkspace/changes/${candidate.id}/status`,
            method: 'post',
            data: { status: 'discarded' }
          })
        } catch (e) {}
      }
      this.aiCandidate = null
      this.aiPreviewVisible = false
      this.syncSelectedIndicatorToChart(this.currentCode)
    },
    async handleAIGenerate () {
      if (this.selectedIndicatorCodeHidden) {
        this.$message.warning(this.$t('indicatorIde.saveBlockedHiddenCode'))
        return
      }
      if (!this.selectedIndicatorId) {
        this.$message.warning(this.$t('indicatorIde.aiNoSavedIndicator'))
        return
      }
      if (!this.aiPrompt || !this.aiPrompt.trim()) {
        this.$message.warning(this.$t('indicatorIde.aiPromptRequired'))
        return
      }
      const userPrompt = this.aiPrompt.trim()
      const requestMode = this.aiInteractionMode || 'auto'
      this.aiGenerating = true
      this.aiDebugSummary = null
      let existingCode = ''
      if (this.cmInstance) existingCode = this.cmInstance.getValue() || ''
      this.aiRequestBaseCode = existingCode
      this.aiMessages.push({ role: 'user', content: userPrompt, message_type: requestMode === 'modify' ? 'change_request' : 'question', localId: `user-${Date.now()}` })
      this.aiPrompt = ''
      this.aiInteractionMode = 'auto'
      this.$nextTick(this.scrollAiConversationToBottom)
      let generatedCode = ''
      let workspaceMeta = null
      let aiUsage = null
      try {
        const url = '/api/indicator/aiGenerate'
        const token = storage.get(ACCESS_TOKEN)
        const lang = (this.$i18n && this.$i18n.locale) || 'en-US'
        const paramDefaults = this.parseIndicatorParamRaw(existingCode || this.currentCode || '')
        const requestBody = {
          model: this.aiSelectedModel,
          reasoning_choice: this.aiReasoning || undefined,
          prompt: userPrompt,
          source: 'indicator_ide',
          interactionMode: requestMode,
          context: {
            source: 'indicator_ide',
            market: this.market || '',
            symbol: this.symbol || '',
            timeframe: this.timeframe || '',
            indicatorId: this.selectedIndicatorId || '',
            indicatorName: this.selectedIndicatorDisplayName || '',
            indicatorDescription: (this.selectedIndicatorObj && this.selectedIndicatorObj.description) || '',
            paramDefaults
          }
        }
        if (existingCode.trim()) requestBody.existingCode = existingCode

        const response = await fetch(url, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Authorization: token ? `Bearer ${token}` : '',
            'Access-Token': token || '',
            Token: token || '',
            'X-App-Lang': lang,
            'Accept-Language': lang
          },
          body: JSON.stringify(requestBody),
          credentials: 'include'
        })
        if (!response.ok) {
          const text = await response.text().catch(() => '')
          throw new Error(text || `HTTP error! status: ${response.status}`)
        }
        if (!response.body || typeof response.body.getReader !== 'function') {
          throw new Error('AI service did not return a readable stream')
        }
        const reader = response.body.getReader()
        const decoder = new TextDecoder()
        let buffer = ''
        while (true) {
          const { done, value } = await reader.read()
          if (done) break
          buffer += decoder.decode(value, { stream: true })
          const lines = buffer.split('\n\n')
          buffer = lines.pop() || ''
          for (const line of lines) {
            if (!line.trim() || !line.startsWith('data: ')) continue
            const data = line.substring(6)
            if (data === '[DONE]') break
            try {
              const json = JSON.parse(data)
              if (json.ai_usage) aiUsage = json.ai_usage
              if (json.error) {
                throw new Error(json.error)
              }
              if (json.debug && json.debug.human_summary) {
                this.aiDebugSummary = this.normalizeAiDebugSummary(json.debug.human_summary)
              }
              if (json.workspace) workspaceMeta = json.workspace
              if (json.content) {
                generatedCode += json.content
              }
            } catch (err) {
              if (err instanceof Error && err.message) {
                throw err
              }
            }
          }
        }
        const replyType = (workspaceMeta && workspaceMeta.reply_type) || 'candidate'
        if (replyType === 'discussion') {
          const assistantMessage = workspaceMeta && workspaceMeta.assistant_message
          const answer = (assistantMessage && assistantMessage.content) || generatedCode.trim()
          if (answer) {
            this.aiMessages.push(assistantMessage || {
              role: 'assistant',
              content: answer,
              message_type: 'discussion',
              localId: `assistant-${Date.now()}`
            })
            this.$nextTick(this.scrollAiConversationToBottom)
          } else {
            this.$message.warning(this.$t('indicatorIde.aiNoAnswer'))
          }
        } else if (generatedCode) {
          const cleanedCode = this.cleanMarkdownCodeBlocks(generatedCode)
          const assistantMessage = workspaceMeta && workspaceMeta.assistant_message
          this.aiMessages.push(assistantMessage || {
            role: 'assistant',
            content: this.$t('indicatorIde.aiCandidateAssistantText'),
            message_type: 'candidate',
            localId: `assistant-${Date.now()}`
          })
          this.aiCandidate = {
            id: workspaceMeta && workspaceMeta.change_id,
            code: cleanedCode,
            baseCode: existingCode,
            baseCodeHash: (workspaceMeta && workspaceMeta.base_code_hash) || '',
            validation: (workspaceMeta && workspaceMeta.validation) || {},
            summary: (workspaceMeta && workspaceMeta.summary) || {}
          }
          const autoApplied = await this.autoApplyAiCandidate()
          if (!autoApplied) this.$message.success(this.$t('indicatorIde.aiCandidateReady'))
          this.$nextTick(this.scrollAiConversationToBottom)
        } else if (!generatedCode) {
          this.$message.warning(this.$t('indicatorIde.aiNoCode'))
        }
      } catch (error) {
        const errMsg = (error && error.message) || this.$t('indicatorIde.aiGenerateFailed')
        if (/insufficient|credit/i.test(errMsg)) {
          this.$message.warning(errMsg)
        } else {
          this.$message.error(errMsg)
        }
        this.aiMessages.push({ role: 'assistant', content: errMsg, localId: `error-${Date.now()}` })
        this.$nextTick(this.scrollAiConversationToBottom)
      } finally {
        this.aiGenerating = false
        const lastMessage = this.aiMessages[this.aiMessages.length - 1]
        if (aiUsage && lastMessage && lastMessage.role === 'assistant') this.$set(lastMessage, 'ai_usage', aiUsage)
      }
    },
    aiMessageText (messageItem) {
      const item = messageItem && typeof messageItem === 'object'
        ? messageItem
        : { content: messageItem }
      return item.change_status === 'applied'
        ? this.$t('indicatorIde.aiApplied')
        : String(item.content || '')
    },
    renderAiMessage (messageItem) {
      return renderSafeMarkdown(this.aiMessageText(messageItem))
    },
    normalizeAiDebugSummary (summary) {
      if (!summary || typeof summary !== 'object') return null
      const fixedMessages = Array.isArray(summary.fixed_messages) ? summary.fixed_messages.filter(Boolean) : []
      const remainingMessages = Array.isArray(summary.remaining_messages) ? summary.remaining_messages.filter(Boolean) : []
      const normalized = {
        title: summary.title ? String(summary.title) : '',
        returned_text: summary.returned_text ? String(summary.returned_text) : '',
        fixed_messages: fixedMessages,
        remaining_messages: remainingMessages
      }
      if (!normalized.title && !normalized.returned_text && !fixedMessages.length && !remainingMessages.length) {
        return null
      }
      return normalized
    },
    aiDebugAlertType (summary = this.aiDebugSummary) {
      if (!summary) return 'info'
      if ((summary.remaining_messages || []).length) return 'warning'
      if ((summary.fixed_messages || []).length) return 'success'
      return 'info'
    },
    aiDebugState (summary = this.aiDebugSummary) {
      return this.aiDebugAlertType(summary)
    },
    aiDebugStateIcon (summary = this.aiDebugSummary) {
      const state = this.aiDebugState(summary)
      if (state === 'warning') return 'exclamation-circle'
      if (state === 'success') return 'check-circle'
      return 'info-circle'
    },
    aiDebugStateLabel (summary = this.aiDebugSummary) {
      const state = this.aiDebugState(summary)
      if (state === 'warning') return this.$t('indicatorIde.aiQaStateWarning') || 'Needs review'
      if (state === 'success') return this.$t('indicatorIde.aiQaStateSuccess') || 'Auto fixed'
      return this.$t('indicatorIde.aiQaStatePassed') || 'QA passed'
    },
    aiDebugStateTagColor (summary = this.aiDebugSummary) {
      const state = this.aiDebugState(summary)
      if (state === 'warning') return 'orange'
      if (state === 'success') return 'green'
      return 'blue'
    },
    qualityHintClass (h) {
      const s = (h && h.severity) || 'info'
      return {
        'quality-hint--error': s === 'error',
        'quality-hint--warn': s === 'warn',
        'quality-hint--info': s === 'info'
      }
    },
    formatQualityHint (h) {
      if (!h || !h.code) return ''
      if (h.code === 'PARAM_DEFAULT_MISMATCH') {
        const items = Array.isArray(h.params && h.params.items) ? h.params.items : []
        const details = items
          .map(item => {
            const name = item && item.name ? item.name : '-'
            const declared = item && item.declared !== undefined ? item.declared : '-'
            const fallback = item && item.fallback !== undefined ? item.fallback : '-'
            return `${name}: @param=${declared}, params.get=${fallback}`
          })
          .join('; ')
        const key = 'indicatorIde.quality.PARAM_DEFAULT_MISMATCH'
        const msg = this.$t(key, { details })
        return msg === key ? `Parameter default mismatch${details ? `: ${details}` : ''}` : msg
      }
      const key = `indicatorIde.quality.${h.code}`
      const msg = this.$t(key, h.params || {})
      return msg === key ? String(h.code) : msg
    },
    async requestCodeQualityHints (code, options = {}) {
      const c = (code != null ? String(code) : '').trim()
      if (!c) {
        return []
      }
      const res = await request({
        url: '/api/indicator/codeQualityHints',
        method: 'post',
        data: {
          code: c,
          runtimeCheck: options.runtimeCheck !== false
        }
      })
      if (res && res.code === 1 && res.data && Array.isArray(res.data.hints)) {
        return res.data.hints
      }
      throw new Error((res && res.msg) || 'Code quality check failed')
    },
    async fetchCodeQualityHints (code) {
      const c = (code != null ? String(code) : '').trim()
      if (!c) {
        this.codeQualityHints = []
        this.codeQualityChecked = false
        return
      }
      this.codeQualityLoading = true
      try {
        this.codeQualityHints = await this.requestCodeQualityHints(c)
        this.codeQualityChecked = true
      } catch (e) {
        this.codeQualityHints = []
        this.codeQualityChecked = false
      } finally {
        this.codeQualityLoading = false
      }
    },
    async ensureCodeQualityBeforePublish (code, options = {}) {
      const c = (code != null ? String(code) : '').trim()
      if (!c) {
        this.codeQualityHints = [{ severity: 'error', code: 'EMPTY_CODE', params: {} }]
        this.codeQualityChecked = true
        this.codeDrawerVisible = true
        this.codePanelExpanded = true
        this.$message.error(this.$t('indicatorIde.publishQualityBlockedWithReason', { reason: this.formatQualityHint(this.codeQualityHints[0]) }))
        return false
      }
      this.codeQualityLoading = true
      try {
        this.codeQualityHints = await this.requestCodeQualityHints(c, options)
        this.codeQualityChecked = true
      } catch (e) {
        this.codeQualityChecked = false
        this.$message.error(this.$t('indicatorIde.publishQualityCheckFailed') + (e && e.message ? `: ${e.message}` : ''))
        return false
      } finally {
        this.codeQualityLoading = false
      }
      const blockers = (this.codeQualityHints || []).filter(h => {
        const severity = String((h && h.severity) || '').toLowerCase()
        return severity === 'error' || severity === 'fatal'
      })
      if (blockers.length) {
        this.codeDrawerVisible = true
        this.codePanelExpanded = true
        const reason = this.formatQualityHint(blockers[0])
        this.$message.error(reason
          ? this.$t('indicatorIde.publishQualityBlockedWithReason', { reason })
          : this.$t('indicatorIde.publishQualityBlocked'))
        return false
      }
      if (!options.silentSuccess) {
        this.$message.success(this.$t('indicatorIde.publishQualityPassed'))
      }
      return true
    },
    async runCodeQualityCheck () {
      const code = this.cmInstance ? (this.cmInstance.getValue() || '') : (this.currentCode || '')
      await this.fetchCodeQualityHints(code)
      if (!this.codeQualityHints.length) {
        this.$message.success(this.$t('indicatorIde.codeQualityAllGood'))
      }
    },
    cleanMarkdownCodeBlocks (code) {
      if (!code || typeof code !== 'string') return code
      if (!/```/.test(code)) return code
      let c = code.trim()
      c = c.replace(/^```[\w]*\s*\n?/i, '')
      if (c.startsWith('```')) c = c.replace(/^```\s*\n?/g, '')
      if (c.endsWith('```')) c = c.replace(/\n?```\s*$/g, '')
      c = c.replace(/^\s*```[\w]*\s*$/gm, '')
      c = c.replace(/^\s*```\s*$/gm, '')
      c = c.replace(/\n{3,}/g, '\n\n')
      return c.trim()
    },

    // ===== Quick Trade =====
    isQuickTradeMarketSupported () {
      return ['Crypto', 'USStock', 'HKStock', 'Futures'].includes(this.market)
    },
    toggleQuickTradeDrawer () {
      if (!this.liveTradingEnabled) {
        this.closeQuickTradeFloat()
        this.$message.warning(this.$t('strategyV2.liveTradingDisabled'))
        return
      }
      if (!this.quickTradeDrawerVisible && !this.isQuickTradeMarketSupported()) {
        this.$message.warning(this.$t('quickTrade.unsupportedMarket'))
        return
      }
      if (!this.quickTradeDrawerVisible) {
        this.qtSymbol = this.symbol || ''
        this.qtSide = ''
        this.quickTradeMinimized = false
      }
      this.quickTradeDrawerVisible = !this.quickTradeDrawerVisible
      if (this.quickTradeDrawerVisible) {
        this.$nextTick(() => this.clampQuickTradeFloat())
      }
    },
    closeQuickTradeFloat () {
      this.stopQuickTradeDrag()
      this.quickTradeDrawerVisible = false
      this.quickTradeMinimized = false
      this.quickTradeChartPositions = []
    },
    toggleQuickTradePin () {
      this.quickTradePinned = !this.quickTradePinned
      if (this.quickTradePinned) this.stopQuickTradeDrag()
      this.schedulePersistIdeUiState()
    },
    startQuickTradeDrag (event) {
      if (this.quickTradePinned || this.quickTradeResizing || !event || event.button !== 0) return
      const panel = this.$refs.quickTradeFloat
      const container = this.$refs.chartPanel
      if (!panel || !container) return
      const panelRect = panel.getBoundingClientRect()
      const containerRect = container.getBoundingClientRect()
      event.preventDefault()
      this.quickTradeDragging = true
      this._quickTradeDragOffset = {
        x: event.clientX - panelRect.left,
        y: event.clientY - panelRect.top
      }
      this._quickTradeDragBounds = containerRect
      this._quickTradeDragMove = moveEvent => this.moveQuickTradeFloat(moveEvent)
      this._quickTradeDragEnd = () => this.stopQuickTradeDrag(true)
      window.addEventListener('mousemove', this._quickTradeDragMove)
      window.addEventListener('mouseup', this._quickTradeDragEnd, { once: true })
    },
    moveQuickTradeFloat (event) {
      const panel = this.$refs.quickTradeFloat
      const bounds = this._quickTradeDragBounds
      const offset = this._quickTradeDragOffset
      if (!panel || !bounds || !offset) return
      this.quickTradePosition = clampFloatingPanelPosition({
        x: event.clientX - bounds.left - offset.x,
        y: event.clientY - bounds.top - offset.y,
        containerWidth: bounds.width,
        containerHeight: bounds.height,
        panelWidth: panel.offsetWidth,
        panelHeight: panel.offsetHeight
      })
    },
    stopQuickTradeDrag (persist = false) {
      if (this._quickTradeDragMove) window.removeEventListener('mousemove', this._quickTradeDragMove)
      if (this._quickTradeDragEnd) window.removeEventListener('mouseup', this._quickTradeDragEnd)
      this._quickTradeDragMove = null
      this._quickTradeDragEnd = null
      this._quickTradeDragOffset = null
      this._quickTradeDragBounds = null
      if (this.quickTradeDragging) this.quickTradeDragging = false
      if (persist) {
        this.snapQuickTradeFloat()
        this.schedulePersistIdeUiState()
      }
    },
    startQuickTradeResize (event, direction = 'corner') {
      if (this.quickTradeMinimized || !event || event.button !== 0) return
      const panel = this.$refs.quickTradeFloat
      const container = this.$refs.chartPanel
      if (!panel || !container) return
      const panelRect = panel.getBoundingClientRect()
      const containerRect = container.getBoundingClientRect()
      const position = {
        x: panelRect.left - containerRect.left,
        y: panelRect.top - containerRect.top
      }
      const inset = 10
      const maxWidth = Math.max(320, containerRect.width - position.x - inset)
      const maxHeight = Math.max(360, containerRect.height - position.y - inset)
      const minWidth = Math.min(620, maxWidth)
      const minHeight = Math.min(520, maxHeight)
      event.preventDefault()
      event.stopPropagation()
      this.stopQuickTradeDrag()
      this.quickTradePosition = position
      this.quickTradeSize = {
        width: Math.min(panelRect.width, maxWidth),
        height: Math.min(panelRect.height, maxHeight)
      }
      this.quickTradeResizing = true
      this._quickTradeResizeStart = {
        x: event.clientX,
        y: event.clientY,
        width: this.quickTradeSize.width,
        height: this.quickTradeSize.height,
        minWidth,
        minHeight,
        maxWidth,
        maxHeight,
        direction
      }
      this._quickTradePanelResizeMove = moveEvent => this.moveQuickTradeResize(moveEvent)
      this._quickTradePanelResizeEnd = () => this.stopQuickTradeResize(true)
      document.body.classList.add('qd-quick-trade-resizing')
      window.addEventListener('mousemove', this._quickTradePanelResizeMove)
      window.addEventListener('mouseup', this._quickTradePanelResizeEnd, { once: true })
    },
    moveQuickTradeResize (event) {
      const start = this._quickTradeResizeStart
      if (!start || !event) return
      const resizeWidth = start.direction === 'east' || start.direction === 'corner'
      const resizeHeight = start.direction === 'south' || start.direction === 'corner'
      const width = resizeWidth
        ? Math.max(start.minWidth, Math.min(start.maxWidth, start.width + event.clientX - start.x))
        : start.width
      const height = resizeHeight
        ? Math.max(start.minHeight, Math.min(start.maxHeight, start.height + event.clientY - start.y))
        : start.height
      this.quickTradeSize = { width, height }
    },
    stopQuickTradeResize (persist = false) {
      if (this._quickTradePanelResizeMove) window.removeEventListener('mousemove', this._quickTradePanelResizeMove)
      if (this._quickTradePanelResizeEnd) window.removeEventListener('mouseup', this._quickTradePanelResizeEnd)
      this._quickTradePanelResizeMove = null
      this._quickTradePanelResizeEnd = null
      this._quickTradeResizeStart = null
      this.quickTradeResizing = false
      if (typeof document !== 'undefined') document.body.classList.remove('qd-quick-trade-resizing')
      if (persist) this.schedulePersistIdeUiState()
    },
    snapQuickTradeFloat () {
      const panel = this.$refs.quickTradeFloat
      const container = this.$refs.chartPanel
      if (!panel || !container || !this.quickTradePosition) return
      this.quickTradePosition = snapFloatingPanelPosition(this.quickTradePosition, {
        containerWidth: container.clientWidth,
        containerHeight: container.clientHeight,
        panelWidth: panel.offsetWidth,
        panelHeight: panel.offsetHeight,
        inset: 10
      })
    },
    clampQuickTradeFloat () {
      if (!this.quickTradeDrawerVisible) return
      this.$nextTick(() => {
        const panel = this.$refs.quickTradeFloat
        const container = this.$refs.chartPanel
        if (!panel || !container) return
        if (this.quickTradeSize && !this.quickTradeMinimized) {
          const position = this.quickTradePosition || {
            x: Math.max(10, container.clientWidth - panel.offsetWidth - 12),
            y: 10
          }
          const maxWidth = Math.max(320, container.clientWidth - position.x - 10)
          const maxHeight = Math.max(360, container.clientHeight - position.y - 10)
          this.quickTradeSize = {
            width: Math.max(Math.min(620, maxWidth), Math.min(maxWidth, Number(this.quickTradeSize.width) || panel.offsetWidth)),
            height: Math.max(Math.min(520, maxHeight), Math.min(maxHeight, Number(this.quickTradeSize.height) || panel.offsetHeight))
          }
        }
        if (!this.quickTradePosition) return
        this.quickTradePosition = clampFloatingPanelPosition({
          ...this.quickTradePosition,
          containerWidth: container.clientWidth,
          containerHeight: container.clientHeight,
          panelWidth: panel.offsetWidth,
          panelHeight: panel.offsetHeight,
          inset: 10
        })
      })
    },
    onQuickTradeSuccess (result = {}) {
      this.$message.success(this.$t('quickTrade.orderSuccess'))
      const protectionStatus = String(result.protection_status || '')
      if (protectionStatus === 'failed') {
        this.$notification.warning({
          message: this.$t('quickTrade.protectionFailedTitle'),
          description: result.protection_error || this.$t('quickTrade.protectionFailedHint')
        })
      } else if (protectionStatus === 'pending_fill') {
        this.$message.info(this.$t('quickTrade.protectionPendingFill'))
      }
    },
    handleQuickTradePositionOverlayChange (payload = {}) {
      const payloadSymbol = String(payload.symbol || '')
      if (payloadSymbol && payloadSymbol !== String(this.qtSymbol || this.symbol || '')) return
      this.quickTradeChartPositions = Array.isArray(payload.positions) ? payload.positions : []
    },
    handleChartPriceChange (payload) {
      const value = payload && typeof payload === 'object' ? payload.price : payload
      const price = Number(String(value == null ? '' : value).replace(/,/g, ''))
      if (Number.isFinite(price) && price > 0) this.qtPrice = price
    },
    handleQuickTradeSymbolChange (newSymbol) {
      if (newSymbol) {
        this.qtSymbol = newSymbol
        if (this.market === 'Futures') {
          this.symbol = newSymbol
          this.currentAssetId = 0
          this.syncActivePaneFromWorkspace()
        }
      }
    },
    async handleCreateIndicator () {
      if (!this.userId) {
        this.$message.error(this.$t('dashboard.indicator.error.pleaseLogin'))
        return
      }
      const proceed = () => this._createIndicatorInIde()
      if (this.codeDirty) {
        Modal.confirm({
          title: this.$t('indicatorIde.newIndicatorUnsavedTitle'),
          content: this.$t('indicatorIde.newIndicatorUnsavedContent'),
          okText: this.$t('indicatorIde.newIndicatorConfirmOk'),
          cancelText: this.$t('indicatorIde.newIndicatorConfirmCancel'),
          getContainer: () => this.resolveIdeFullscreenMountNode() || document.body,
          onOk: proceed
        })
      } else {
        await proceed()
      }
    },
    async _createIndicatorInIde () {
      const code = ''
      this.creatingIndicator = true
      try {
        const res = await request({
          url: '/api/indicator/saveIndicator',
          method: 'post',
          data: {
            userid: this.userId,
            id: 0,
            code,
            allowEmptyDraft: true
          }
        })
        if (res && res.code === 1) {
          await this.loadIndicators()
          const targetId = Number(res.data && res.data.id)
          let createdIndicator = Number.isFinite(targetId) && targetId > 0
            ? this.indicators.find(item => Number(item.id) === targetId)
            : null
          if (!createdIndicator && Number.isFinite(targetId) && targetId > 0) {
            await this.loadIndicators({ background: true })
            createdIndicator = this.indicators.find(item => Number(item.id) === targetId)
          }
          if (createdIndicator) {
            const tid = targetId
            if (!this.chartVisibleIndicatorIds.includes(tid)) {
              this.chartVisibleIndicatorIds = [...this.chartVisibleIndicatorIds, tid]
            }
            this.selectedIndicatorId = targetId
            createdIndicator.code = code
            // A newly-created indicator owns a fresh AI workspace. Select and
            // load it immediately so the previous indicator's conversation can
            // never remain visible until a manual save/reselect cycle.
            this.onIndicatorChange(targetId)
            this.aiPanelExpanded = true
            this.$message.success(this.$t('indicatorIde.newIndicatorCreated'))
          } else {
            this.$message.error(this.$t('indicatorIde.newIndicatorFailed'))
          }
        } else {
          this.$message.error((res && res.msg) || this.$t('indicatorIde.newIndicatorFailed'))
        }
      } catch (e) {
        this.$message.error(this.$t('indicatorIde.newIndicatorFailed') + ': ' + (e.message || ''))
      } finally {
        this.creatingIndicator = false
      }
    },
    async handlePublishIndicator () {
      if (!this.selectedIndicatorObj) return
      if (this.selectedIndicatorIsPurchased) {
        this.$message.warning(this.$t('indicatorIde.publishBlockedPurchased'))
        return
      }
      if (this.selectedIndicatorCodeHidden) {
        this.$message.warning(this.$t('indicatorIde.saveBlockedHiddenCode'))
        return
      }
      const indicator = this.selectedIndicatorObj || {}
      const code = this.cmInstance ? this.cmInstance.getValue() : (this.currentCode || indicator.code || '')
      if (!indicator.publish_to_community) {
        const qualityOk = await this.ensureCodeQualityBeforePublish(code, { runtimeCheck: false })
        if (!qualityOk) return
      }
      if (this.codeDirty) {
        const saved = await this.saveIndicator()
        if (!saved) return
      }
      const name = this.resolveIndicatorNameForSave(indicator, code)
      const description = this.resolveIndicatorDescriptionForSave(indicator, code)
      this.publishIndicator = { ...indicator, name, code }
      this.publishPricingType = indicator.pricing_type || 'free'
      this.publishPrice = indicator.price || 10
      this.publishDescription = description
      this.publishVipFree = !!indicator.vip_free
      this.publishCodeHidden = !!indicator.is_encrypted
      this.showPublishModal = true
    },
    buildIndicatorToStrategyContext () {
      const indicator = this.selectedIndicatorObj || {}
      const code = String(this.cmInstance ? this.cmInstance.getValue() : (this.currentCode || indicator.code || '')).trim()
      const params = this.parseIndicatorParamRaw(code || '')
      return {
        indicatorId: indicator.id || this.selectedIndicatorId || '',
        name: this.resolveIndicatorNameForSave(indicator, code),
        description: this.resolveIndicatorDescriptionForSave(indicator, code),
        code,
        params,
        market: this.market || '',
        symbol: this.symbol || '',
        exchange_id: this.market === 'Crypto' ? this.cryptoExchangeId : '',
        market_type: this.market === 'Crypto' ? this.cryptoMarketType : 'spot',
        instrument_id: this.currentInstrumentId || '',
        timeframe: this.timeframe || '',
        codeHidden: !!this.selectedIndicatorCodeHidden
      }
    },
    handleCreateStrategyFromIndicator () {
      const indicator = this.selectedIndicatorObj
      if (!indicator) {
        this.$message.warning(this.$t('indicatorIde.signalAlert.selectIndicatorWarning'))
        return
      }
      if (this.selectedIndicatorCodeHidden) {
        this.$message.warning(this.$t('indicatorIde.aiConvertHiddenBlocked'))
        return
      }
      const context = this.buildIndicatorToStrategyContext()
      if (!context.code) {
        this.$message.warning(this.$t('dashboard.indicator.editor.codeRequired'))
        return
      }
      const storageKey = `qd_indicator_to_strategy_${Date.now()}`
      try {
        sessionStorage.setItem(storageKey, JSON.stringify(context))
      } catch (_) {}
      this.$router.push({
        path: '/strategy-ide',
        query: {
          tab: 'script',
          convert: 'indicator',
          convert_key: storageKey,
          market: this.market || '',
          symbol: this.symbol || '',
          exchange_id: this.market === 'Crypto' ? this.cryptoExchangeId : '',
          market_type: this.market === 'Crypto' ? this.cryptoMarketType : 'spot',
          instrument_id: this.currentInstrumentId || '',
          timeframe: this.timeframe || '',
          source_indicator_id: String(indicator.id || '')
        }
      })
    },
    async captureIndicatorMarketplacePreview (name) {
      const chart = this.getChartRef()
      if (!chart || typeof chart.captureMarketPreview !== 'function') return ''
      try {
        return await chart.captureMarketPreview({
          title: name,
          context: '',
          waitForRender: false
        })
      } catch (error) {
        console.warn('Indicator marketplace preview capture failed:', error)
        return ''
      }
    },
    async handleConfirmPublish () {
      if (!this.userId || !this.publishIndicator) return
      const code = this.cmInstance ? this.cmInstance.getValue() : (this.currentCode || this.publishIndicator.code || '')
      const name = this.resolveIndicatorNameForSave(this.publishIndicator, code)
      const publishStartedAt = Date.now()
      const publishTimings = {}
      this.publishing = true
      try {
        const qualityOk = await this.ensureCodeQualityBeforePublish(code, {
          silentSuccess: true,
          runtimeCheck: false
        })
        publishTimings.quality = Date.now() - publishStartedAt
        if (!qualityOk) return
        const previewImageData = await this.captureIndicatorMarketplacePreview(name)
        publishTimings.preview = Date.now() - publishStartedAt - publishTimings.quality
        const res = await request({
          url: '/api/indicator/saveIndicator',
          method: 'post',
          data: {
            userid: this.userId,
            id: this.publishIndicator.id,
            code,
            name,
            description: this.publishDescription,
            publishToCommunity: true,
            pricingType: this.publishPricingType,
            price: this.publishPricingType === 'paid' ? this.publishPrice : 0,
            vipFree: this.publishPricingType === 'paid' ? this.publishVipFree : false,
            codeHidden: this.publishCodeHidden
          }
        })
        publishTimings.save = Date.now() - publishStartedAt - publishTimings.quality - publishTimings.preview
        if (res && res.code === 1) {
          let generatedPreviewImage = ''
          if (previewImageData) {
            try {
              const previewRes = await request({
                url: '/api/indicator/preview-image',
                method: 'post',
                data: {
                  indicatorId: this.publishIndicator.id,
                  imageData: previewImageData
                }
              })
              generatedPreviewImage = previewRes && previewRes.code === 1
                ? String((previewRes.data && previewRes.data.preview_image) || '')
                : ''
            } catch (error) {
              console.warn('Indicator marketplace preview upload failed:', error)
            }
          }
          publishTimings.upload = Date.now() - publishStartedAt - publishTimings.quality - publishTimings.preview - publishTimings.save
          this.$message.success(this.$t('dashboard.indicator.publish.success'))
          const ind = this.indicators.find(i => Number(i.id) === Number(this.publishIndicator.id))
          if (ind) {
            ind.name = name
            ind.code = code
            ind.description = this.publishDescription
            ind.pricing_type = this.publishPricingType
            ind.price = this.publishPricingType === 'paid' ? this.publishPrice : 0
            ind.vip_free = this.publishPricingType === 'paid' ? this.publishVipFree : false
            ind.is_encrypted = this.publishCodeHidden ? 1 : 0
            if (generatedPreviewImage) ind.preview_image = generatedPreviewImage
          }
          this.showPublishModal = false
          this.publishIndicator = null
          await this.loadIndicators()
          publishTimings.refresh = Date.now() - publishStartedAt - publishTimings.quality - publishTimings.preview - publishTimings.save - publishTimings.upload
          console.info('[Indicator publish timing]', JSON.stringify(publishTimings))
        } else {
          this.$message.error((res && res.msg) || this.$t('dashboard.indicator.publish.failed'))
        }
      } catch (error) {
        this.$message.error(this.$t('dashboard.indicator.publish.failed') + ': ' + (error.message || ''))
      } finally {
        this.publishing = false
      }
    },
    async handleUnpublish () {
      if (!this.userId || !this.publishIndicator) return
      this.unpublishing = true
      try {
        const res = await request({
          url: '/api/indicator/saveIndicator',
          method: 'post',
          data: {
            userid: this.userId,
            id: this.publishIndicator.id,
            code: this.currentCode || this.publishIndicator.code,
            name: this.publishIndicator.name,
            description: this.publishIndicator.description,
            publishToCommunity: false,
            pricingType: 'free',
            price: 0,
            vipFree: false
          }
        })
        if (res && res.code === 1) {
          this.$message.success(this.$t('dashboard.indicator.publish.unpublishSuccess'))
          this.showPublishModal = false
          this.publishIndicator = null
          await this.loadIndicators()
        } else {
          this.$message.error((res && res.msg) || this.$t('dashboard.indicator.publish.unpublishFailed'))
        }
      } catch (error) {
        this.$message.error(this.$t('dashboard.indicator.publish.unpublishFailed'))
      } finally {
        this.unpublishing = false
      }
    },

    // ===== Equity chart =====
    watchlistContextKey (item) {
      return marketContextKey(item)
    },
    watchlistAssetKey (item) {
      return watchlistAssetKey(item)
    },
    filterWatchlistOption (input, option) {
      const query = String(input || '').trim().toLowerCase()
      if (!query) return true
      const props = option && option.componentOptions && option.componentOptions.propsData
        ? option.componentOptions.propsData
        : {}
      const attrs = option && option.data && option.data.attrs ? option.data.attrs : {}
      const childText = []
      const visit = node => {
        if (!node) return
        if (typeof node === 'string') {
          childText.push(node)
          return
        }
        if (node.text) childText.push(node.text)
        if (node.componentOptions && node.componentOptions.children) node.componentOptions.children.forEach(visit)
        if (node.children) node.children.forEach(visit)
      }
      if (option && option.componentOptions && option.componentOptions.children) {
        option.componentOptions.children.forEach(visit)
      }
      const text = [props.value, props.label, props.title, attrs.title, ...childText]
        .filter(value => value != null)
        .join(' ')
        .toLowerCase()
      if (String(props.value || '').toLowerCase() === '__add__') return true
      return text.includes(query)
    },
    watchlistContextLabel (item) {
      return watchlistContextLabel(item, key => this.$t(key))
    },
    async reloadWatchlistOnly () {
      if (!this.userId) return
      try {
        const res = await getWatchlist({ userid: this.userId })
        if (res && res.code === 1 && Array.isArray(res.data)) this.watchlist = res.data
      } catch (_) { /* Preserve the current chart and cached list on refresh failure. */ }
    },
    async handleWatchlistChange (val) {
      if (val === '__add__') {
        this.showAddModal = true
        return
      }
      if (!val) return
      this.selectedWatchlistKey = val
      if (val) {
        const row = this.toolbarWatchlistOptions.find(
          w => w && w.market && w.symbol && watchlistAssetKey(w) === val
        )
        if (row) {
          this.currentAssetId = Number(row.asset_id || 0)
          this.market = String(row.market)
          this.symbol = String(row.symbol)
          this.applyCurrentProductContext(row)
        } else {
          const legacyValue = String(val).split('|')[0]
          const i = legacyValue.indexOf(':')
          if (i > 0) {
            this.market = legacyValue.slice(0, i)
            this.symbol = legacyValue.slice(i + 1)
          }
        }
        this.qtSymbol = this.symbol
      } else {
        this.market = ''
        this.symbol = ''
      }
      await this.refreshCryptoSymbolCapabilities()
      this.persistIdeSelectionPreference()
    },
    getMarketColor (m) {
      const colors = { Crypto: 'orange', USStock: 'blue', CNStock: 'magenta', HKStock: 'red', Forex: 'green', Futures: 'purple' }
      return colors[m] || 'default'
    },
    marketLabel (m) {
      if (!m) return ''
      const key = 'dashboard.indicator.market.' + m
      const t = this.$t(key)
      return t !== key ? t : m
    },
    isExchangeEquityProduct (item) {
      return ['tokenized_equity', 'stock_perpetual', 'direct_equity'].includes(String(item && item.product_type || '').toLowerCase())
    },
    productTypeLabel (productType) {
      const key = `marketContext.product.${String(productType || 'crypto').toLowerCase()}`
      const translated = this.$t(key)
      return translated !== key ? translated : String(productType || '')
    },
    async handleCryptoExchangeChange (value) {
      this.quickTradeChartPositions = []
      this.cryptoExchangeId = this.normalizeCryptoExchange(value)
      this.applyCurrentProductContext({ market_type: this.cryptoMarketType })
      this.cryptoProductContexts = []
      this.availableCryptoMarketTypes = []
      this.syncActivePaneFromWorkspace()
      this.persistCryptoMarketSource()
      this.persistIdeSelectionPreference()
      await this.refreshCryptoSymbolCapabilities()
    },
    handleQuickTradeExchangeChange (context) {
      if (this.market !== 'Crypto') return
      const exchangeId = this.normalizeCryptoExchange(context && context.exchangeId ? context.exchangeId : context)
      if (exchangeId === this.cryptoExchangeId) return
      this.handleCryptoExchangeChange(exchangeId)
    },
    handleCryptoMarketTypeChange (value) {
      this.quickTradeChartPositions = []
      const nextMarketType = normalizeMarketType(value, 'Crypto')
      if (!this.availableCryptoMarketTypes.includes(nextMarketType)) return
      this.cryptoMarketType = nextMarketType
      const context = (this.cryptoProductContexts || []).find(item => item.market_type === nextMarketType)
      this.applyCurrentProductContext(context || { market_type: nextMarketType })
      this.syncActivePaneFromWorkspace()
      this.persistCryptoMarketSource()
      this.persistIdeSelectionPreference()
    },

    applyCurrentProductContext (context = {}) {
      this.currentInstrumentId = String(context.instrument_id || context.instrumentId || '')
      this.currentProductType = String(context.product_type || context.productType || 'crypto').toLowerCase()
      this.currentApiFamily = String(context.api_family || context.apiFamily || context.market_type || this.cryptoMarketType || 'spot').toLowerCase()
      this.currentUnderlyingMarket = String(context.underlying_market || context.underlyingMarket || '')
      this.currentUnderlyingSymbol = String(context.underlying_symbol || context.underlyingSymbol || '')
    },

    async refreshCryptoSymbolCapabilities () {
      const requestId = ++this.cryptoCapabilityRequest
      const paneId = this.activeChartPaneId
      const symbol = this.symbol
      const assetId = Number(this.currentAssetId || 0)
      const exchangeId = this.normalizeCryptoExchange(this.cryptoExchangeId)
      this.cryptoCapabilitiesLoading = false
      this.cryptoProductContexts = []
      this.availableCryptoMarketTypes = this.market === 'Crypto' ? [] : ['spot']
      if (this.market !== 'Crypto' || !symbol || !exchangeId) return
      const current = () => requestId === this.cryptoCapabilityRequest &&
        paneId === this.activeChartPaneId && this.market === 'Crypto' &&
        assetId === Number(this.currentAssetId || 0) && symbol === this.symbol &&
        exchangeId === this.cryptoExchangeId
      this.cryptoCapabilitiesLoading = true
      try {
        const res = await getSymbolCapabilities({ asset_id: assetId, market: 'Crypto', symbol, exchange_id: exchangeId })
        if (!current()) return
        const data = res?.code === 1 ? res.data : null
        const contexts = (Array.isArray(data?.contexts) ? data.contexts : []).filter(item =>
          normalizeExchangeId(item.exchange_id) === exchangeId &&
          ['spot', 'swap'].includes(item.market_type) && data.market_types?.includes(item.market_type))
        if (!contexts.length) return
        this.cryptoProductContexts = contexts
        this.availableCryptoMarketTypes = [...new Set(contexts.map(item => item.market_type))]
        const context = contexts.find(item => item.market_type === this.cryptoMarketType) || contexts[0]
        this.cryptoMarketType = context.market_type
        this.applyCurrentProductContext(context)
        this.persistCryptoMarketSource()
      } catch {
        // An unavailable catalog must not redirect a public chart to another venue.
      } finally {
        if (current()) {
          this.cryptoCapabilitiesLoading = false
          this.syncActivePaneFromWorkspace()
          this.persistIdeSelectionPreference()
        }
      }
    },

    normalizeCryptoExchange (value) {
      const normalized = normalizeExchangeId(value)
      if (this.cryptoExchangeIds.includes(normalized)) return normalized
      return this.cryptoExchangeIds[0] || ''
    },
    async initializeCryptoMarketSource () {
      try {
        const raw = storage.get(cryptoMarketSourceStorageKey(this.userId))
        const cached = typeof raw === 'string' ? JSON.parse(raw) : raw
        if (cached && typeof cached === 'object') {
          const exchangeId = normalizeExchangeId(cached.exchangeId || cached.exchange_id)
          const marketType = normalizeMarketType(cached.marketType || cached.market_type, 'Crypto')
          if (this.cryptoExchangeIds.includes(exchangeId) && ['spot', 'swap'].includes(marketType)) {
            this.cryptoExchangeId = exchangeId
            this.cryptoMarketType = marketType
            return
          }
        }
      } catch (_) { /* ignore corrupt preference */ }

      let defaultExchange = 'binance'
      try {
        const res = await getPublicSettingsConfig()
        const value = res && res.code === 1 && res.data && res.data.crypto_public_default_exchange
        defaultExchange = this.normalizeCryptoExchange(value)
      } catch (_) { /* keep fallback */ }
      this.cryptoExchangeId = defaultExchange
      this.cryptoMarketType = 'spot'
    },
    persistCryptoMarketSource () {
      if (!this.userId) return
      const exchangeId = this.normalizeCryptoExchange(this.cryptoExchangeId)
      const marketType = normalizeMarketType(this.cryptoMarketType, 'Crypto')
      this.cryptoExchangeId = exchangeId
      this.cryptoMarketType = marketType
      try {
        storage.set(cryptoMarketSourceStorageKey(this.userId), JSON.stringify({
          exchangeId,
          marketType
        }))
      } catch (_) { /* ignore quota */ }
    }
  },
  watch: {
    liveTradingEnabled (enabled) {
      if (!enabled && this.quickTradeDrawerVisible) {
        this.closeQuickTradeFloat()
        this.schedulePersistIdeUiState()
      }
    },
    activeIndicators: {
      deep: true,
      handler () {
        this.syncActivePaneFromWorkspace()
        this.schedulePersistIdeUiState()
      }
    },
    market () {
      this.quickTradeChartPositions = []
      this.syncActivePaneFromWorkspace()
      this.schedulePersistIdeUiState()
    },
    cryptoExchangeId () {
      this.quickTradeChartPositions = []
      this.syncActivePaneFromWorkspace()
      this.ensureChartReady()
      this.schedulePersistIdeUiState()
    },
    cryptoMarketType () {
      this.quickTradeChartPositions = []
      this.syncActivePaneFromWorkspace()
      this.ensureChartReady()
      this.schedulePersistIdeUiState()
    },
    selectedIndicatorId () {
      this.schedulePersistIdeUiState()
    },
    '$route.query.indicator_id' () {
      this.refreshIndicatorRouteSelection()
    },
    '$route.query.indicatorId' () {
      this.refreshIndicatorRouteSelection()
    },
    chartVisibleIndicatorIds: {
      deep: true,
      handler () {
        this.syncActivePaneFromWorkspace()
        this.schedulePersistIdeUiState()
      }
    },
    selectedWatchlistKey () {
      this.schedulePersistIdeUiState()
    },
    selectedIndicatorIsPurchased () {
      this.$nextTick(() => this.applyCodeMirrorReadOnly())
    },
    selectedIndicatorCodeHidden (hidden) {
      if (hidden) this.resetAiWorkspaceState()
      this.$nextTick(() => this.applyCodeMirrorReadOnly())
    },
    isDarkTheme () {
      if (this.cmInstance) this.cmInstance.setOption('theme', this.isDarkTheme ? 'monokai' : 'eclipse')
    },
    '$i18n.locale' () {
      this.$nextTick(() => {
        this.ensureChartReady()
      })
    },
    codeDrawerVisible () {
      if (!this.codeDrawerVisible) this.aiPanelExpanded = false
      this.schedulePersistIdeUiState()
      this.$nextTick(() => {
        this.clampWorkspaceSplit()
        if (this.cmInstance) this.cmInstance.refresh()
        this.ensureChartReady()
      })
    },
    quickTradeDrawerVisible () {
      this.schedulePersistIdeUiState()
      this.$nextTick(() => {
        this.ensureChartReady()
        this.clampQuickTradeFloat()
        window.setTimeout(() => this.ensureChartReady(), 220)
      })
    },
    quickTradeMinimized () {
      this.schedulePersistIdeUiState()
      this.$nextTick(() => this.clampQuickTradeFloat())
    },
    paramsPanelExpanded () {
      this.$nextTick(() => this.ensureChartReady())
    },
    symbol () {
      this.quickTradeChartPositions = []
      this.qtSymbol = this.symbol
      this.syncActivePaneFromWorkspace()
      this.ensureChartReady()
      this.schedulePersistIdeUiState()
    },
    timeframe () {
      this.syncActivePaneFromWorkspace()
      this.ensureChartReady()
      this.schedulePersistIdeUiState()
    },
    chartCandleType () {
      this.syncActivePaneFromWorkspace()
      this.schedulePersistIdeUiState()
    },
    aiGenerating (val) {
      if (val) {
        this.ideAiTipIndex = 0
        this.ideAiTipTimer = setInterval(() => {
          this.ideAiTipIndex = (this.ideAiTipIndex + 1) % this.ideAiTips.length
        }, 3000)
      } else {
        if (this.ideAiTipTimer) {
          clearInterval(this.ideAiTipTimer)
          this.ideAiTipTimer = null
        }
      }
    }
  }
}
</script>

<style lang="less" scoped>

.indicator-ide {
  display: flex;
  flex-direction: column;
  height: var(--ide-shell-height, calc(100vh - 64px));
  min-height: 0;
  max-height: var(--ide-shell-height, calc(100vh - 64px));
  width: 100%;
  padding: 0;
  overflow: hidden;
  background: var(--qd-surface);
  box-sizing: border-box;
}

.chart-panel-toolbar-top-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
.chart-panel-action-btn {
  height: 30px !important;
  padding: 0 12px !important;
  border-radius: var(--qd-radius-md) !important;
  display: inline-flex !important;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 600;
  box-shadow: none;
}
.chart-panel-convert-strategy-btn {
  min-width: 92px;
}
.chart-panel-signal-alert-btn {
  min-width: 78px;
  border-color: var(--qd-outline) !important;
  color: var(--qd-accent) !important;
  background: color-mix(in srgb, var(--qd-accent) 9%, transparent) !important;
  em {
    min-width: 16px;
    height: 16px;
    line-height: 16px;
    border-radius: 999px;
    font-style: normal;
    font-size: 11px;
    text-align: center;
    color: var(--qd-on-primary);
    background: var(--qd-accent-fill);
  }
  &:hover,
  &:focus {
    border-color: var(--qd-accent) !important;
    color: var(--qd-accent) !important;
  }
}
@media (max-width: 1180px) {
  .chart-panel-action-btn {
    width: 28px;
    min-width: 28px !important;
    padding: 0 !important;
    justify-content: center;

    span {
      display: none;
    }
  }
  .chart-panel-convert-strategy-btn {
    min-width: 28px;
  }
  .chart-panel-signal-alert-btn {
    min-width: 28px;
    em {
      position: absolute;
      top: -5px;
      right: -5px;
      min-width: 14px;
      height: 14px;
      line-height: 14px;
      font-size: 11px;
    }
  }
}
.ide-toolbar-group {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 5px;
  min-width: 0;
  padding: 0;
  border-radius: 0;
  background: transparent;
  border: 0;
  box-shadow: none;
}
.ide-toolbar-label {
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--qd-text-secondary);
  line-height: 1;
  white-space: nowrap;
}
.ide-toolbar-select {
  min-width: 0;
  ::v-deep .ant-select-selection {
    height: 30px;
    border-radius: var(--qd-radius-md);
    border-color: var(--qd-border);
    box-shadow: none;
    transition: border-color 0.15s, box-shadow 0.15s;
  }
  ::v-deep .ant-select-selection__rendered {
    line-height: 28px;
  }
  ::v-deep .ant-select-selection:hover,
  ::v-deep .ant-select-focused .ant-select-selection {
    border-color: var(--qd-accent);
    box-shadow: var(--qd-focus-ring);
  }
}
.ide-toolbar-select--watchlist {
  width: 220px;
  max-width: 36vw;
}
.ide-market-context-controls {
  display: flex;
  gap: 6px;
}
.ide-toolbar-select--exchange {
  width: 112px;
}
.ide-toolbar-select--market-type {
  width: 104px;
}
.ide-market-type-fixed {
  display: inline-flex;
  min-width: 74px;
  height: 30px;
  align-items: center;
  justify-content: center;
  padding: 0 10px;
  color: var(--qd-text-secondary);
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius-md);
  background: var(--qd-surface-subtle);
  font-size: 12px;
  font-weight: 600;
}
.ide-toolbar-select--indicator {
  width: 220px;
  max-width: 42vw;
}
.ide-toolbar-group--chart-type {
  flex: 0 0 auto;
}
.ide-chart-type-trigger {
  width: 64px;
  min-width: 64px;
  height: 30px;
  padding: 0 9px;
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
  color: var(--qd-text-secondary);
  border-color: var(--qd-border);
  border-radius: var(--qd-radius-md);
  box-shadow: none;
}
.ide-chart-type-icon {
  position: relative;
  flex: 0 0 24px;
  width: 24px;
  height: 18px;
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  color: currentColor;
  overflow: visible;

  i {
    position: relative;
    z-index: 1;
    width: 4px;
    height: 9px;
    display: block;
    border: 1px solid currentColor;
    background: currentColor;
    box-sizing: border-box;
  }
  i::before {
    content: '';
    position: absolute;
    top: -4px;
    bottom: -4px;
    left: 50%;
    border-left: 1px solid currentColor;
    transform: translateX(-50%);
  }
  i:nth-child(1) { height: 7px; }
  i:nth-child(2) { height: 12px; }
  i:nth-child(3) { height: 8px; }
}
.ide-chart-type-icon--candle_stroke i {
  background: transparent;
}
.ide-chart-type-icon--candle_up_stroke i:nth-child(1),
.ide-chart-type-icon--candle_up_stroke i:nth-child(3) {
  background: transparent;
}
.ide-chart-type-icon--candle_down_stroke i:nth-child(2) {
  background: transparent;
}
.ide-chart-type-icon--ohlc {
  i {
    width: 1px;
    height: 14px !important;
    border: 0;
    background: currentColor;
  }
  i::before,
  i::after {
    content: '';
    position: absolute;
    width: 3px;
    border-top: 1px solid currentColor;
  }
  i::before {
    top: 4px;
    left: -3px;
    bottom: auto;
    transform: none;
  }
  i::after {
    right: -3px;
    bottom: 4px;
  }
}
.ide-chart-type-icon--area {
  background: currentColor;
  clip-path: polygon(0 72%, 28% 48%, 49% 62%, 76% 20%, 100% 38%, 100% 100%, 0 100%);
  opacity: .9;
  i { display: none; }
}
.ide-chart-type-icon--line,
.ide-chart-type-icon--hlc_area {
  display: block;
  height: 18px;
  background: none;

  &::before {
    content: '';
    position: absolute;
    inset: 3px 0 2px;
    border-top: 2px solid currentColor;
    transform: skewY(-22deg) translateY(5px);
  }
  i { display: none; }
}
.ide-chart-type-icon--hlc_area {
  background: transparent;
  clip-path: polygon(0 72%, 28% 48%, 49% 62%, 76% 20%, 100% 38%, 100% 100%, 0 100%);
}
.ide-chart-type-icon--heikin_ashi i {
  border-radius: 1px;
}
.ide-chart-type-icon--heikin_ashi i:nth-child(1) { height: 11px; background: transparent; }
.ide-chart-type-icon--heikin_ashi i:nth-child(2) { height: 15px; }
.ide-chart-type-icon--heikin_ashi i:nth-child(3) { height: 10px; background: transparent; }
.ide-chart-type-icon--dinger {
  background: currentColor;
  clip-path: polygon(0 100%, 0 45%, 33% 0, 60% 45%, 80% 20%, 100% 60%, 100% 100%);
  i { display: none; }
}

.ide-chart-type-icon--renko {
  display: block;
  width: 24px;
  height: 18px;
  overflow: visible;

  i {
    position: absolute;
    width: 7px;
    height: 7px !important;
    border: 1px solid currentColor;
    background: transparent;
    transform: none;
  }
  i::before { display: none; }
  i:nth-child(1) { left: 1px; bottom: 1px; }
  i:nth-child(2) { left: 8px; top: 1px; }
  i:nth-child(3) { right: 1px; bottom: 1px; }
}
.ide-chart-type-icon--range {
  i { width: 5px; border-radius: 1px; }
  i:nth-child(1) { height: 6px; align-self: flex-end; }
  i:nth-child(2) { height: 10px; }
  i:nth-child(3) { height: 14px; align-self: flex-start; }
}
.ide-preset-indicator-trigger {
  width: 64px;
  min-width: 64px;
  height: 30px !important;
  padding: 0 9px !important;
  justify-content: center;
  display: inline-flex !important;
  align-items: center;
  gap: 5px;
  border-radius: var(--qd-radius-md) !important;
  color: var(--qd-text-secondary);
  border-color: var(--qd-border);
  box-shadow: none;
  font-size: 12px;
}
.ide-preset-indicator-chevron {
  margin-left: 5px;
  font-size: 11px;
}
.ide-add-chart-icon {
  display: block;
  width: 19px;
  height: 19px;
  flex-shrink: 0;
}
.ide-chart-preset-menu-item {
  min-width: 150px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18px;
}
.ide-indicator-multiselect-trigger {
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  height: 30px;
  padding: 0 10px;
  border-radius: var(--qd-radius-md);
  .ide-indicator-trigger-text {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    margin-right: 6px;
    font-size: 12px;
    text-align: left;
  }
}
.ide-toolbar-group--indicator {
  flex-wrap: wrap;
  align-items: center;
  row-gap: 6px;
}
.ide-toolbar-group--params {
  min-width: 0;
}
.ide-param-trigger {
  min-width: 54px;
  height: 30px !important;
  padding: 0 13px !important;
  border-radius: var(--qd-radius-md) !important;
  display: inline-flex !important;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 600;
  gap: 6px;
}
.ide-param-count {
  display: inline-flex;
  min-width: 17px;
  height: 17px;
  align-items: center;
  justify-content: center;
  padding: 0 5px;
  border-radius: 999px;
  font-size: 11px;
  line-height: 17px;
  color: var(--qd-accent-text);
  background: var(--qd-surface);
}
.ide-signal-alert-modal {
  .ant-tabs-bar {
    margin-bottom: 14px;
    border-bottom-color: var(--qd-border);
  }
  .ant-tabs-tab {
    font-weight: 600;
  }
  .ant-tabs-tab-active {
    color: var(--qd-accent);
  }
  .ant-tabs-ink-bar {
    background: var(--qd-accent-fill);
  }
}
.signal-alert-current-card,
.signal-alert-block,
.signal-alert-field,
.signal-alert-task-card {
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius);
  background: var(--qd-surface);
}
.signal-alert-current-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  padding: 14px 16px;
  background:
    transparent;
  span {
    display: block;
    margin-bottom: 4px;
    color: var(--qd-text-muted);
    font-size: 12px;
  }
  strong {
    display: block;
    max-width: 560px;
    overflow: hidden;
    color: var(--qd-text);
    font-size: 15px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .ant-tag {
    display: inline-flex;
    align-items: center;
    height: 28px;
    margin: 0;
    border-radius: var(--qd-radius-md);
    font-weight: 600;
  }
  .signal-alert-source-tag--hidden {
    color: var(--qd-warning);
    background: var(--qd-warning-soft);
    border-color: var(--qd-warning);
  }
  .signal-alert-source-tag--visible {
    color: var(--qd-gain);
    background: var(--qd-gain-soft);
    border-color: var(--qd-gain);
  }
}
.signal-alert-form-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 170px;
  gap: 10px;
  margin-bottom: 12px;
}
.signal-alert-field {
  min-width: 0;
  padding: 10px 12px;
  label {
    display: block;
    margin-bottom: 7px;
    color: var(--qd-text-secondary);
    font-size: 12px;
    font-weight: 600;
  }
  .ant-select {
    width: 100%;
  }
}
.signal-alert-block {
  margin-bottom: 12px;
  padding: 13px 14px;
}
.signal-alert-block__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 10px;
  strong {
    color: var(--qd-text);
    font-size: 14px;
  }
  span {
    color: var(--qd-text-muted);
    font-size: 12px;
    line-height: 1.5;
    text-align: right;
  }
}
.signal-alert-check-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px 12px;
  width: 100%;
  .ant-checkbox-wrapper {
    margin: 0;
    overflow: hidden;
    color: var(--qd-text-secondary);
    font-weight: 600;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}
.signal-alert-delivery-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px 24px;
}
.signal-alert-channel-row {
  display: flex;
  flex-wrap: wrap;
  gap: 12px 20px;
  .ant-checkbox-wrapper {
    margin: 0;
    color: var(--qd-text-secondary);
    font-weight: 600;
  }
}
.signal-alert-target-row {
  margin-top: 10px;
  .ant-input {
    height: 34px;
    padding-top: 5px;
    padding-bottom: 5px;
  }
}
.signal-alert-target-row--split {
  display: grid;
  grid-template-columns: 1fr 1.4fr;
  gap: 8px;
}
.signal-alert-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 12px;
  padding-top: 8px;
  .ant-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 96px;
    height: 40px;
    padding: 0 20px;
    border-radius: var(--qd-radius-md);
    font-size: 14px;
    font-weight: 500;
    box-shadow: none;
  }
  .ant-btn-primary { min-width: 132px; }
  .anticon { font-size: 16px; }
}
.signal-alert-task-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: 440px;
  overflow: auto;
  padding-right: 4px;
}
.signal-alert-task-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 13px 14px;
  transition: border-color 0.18s ease, background 0.18s ease;
  &.paused {
    opacity: 0.78;
  }
}
.signal-alert-task-card__main {
  min-width: 0;
}
.signal-alert-task-card__title {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
  strong {
    max-width: 420px;
    overflow: hidden;
    color: var(--qd-text);
    font-size: 14px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}
.signal-alert-task-card__meta,
.signal-alert-task-card__chips {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 10px;
  color: var(--qd-text-muted);
  font-size: 12px;
}
.signal-alert-task-card__meta {
  margin-bottom: 6px;
  .danger {
    color: var(--qd-loss);
  }
}
.signal-alert-task-card__actions {
  display: flex;
  flex-shrink: 0;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 6px;
}

@media (max-width: 860px) {
  .signal-alert-form-grid,
  .signal-alert-target-row--split {
    grid-template-columns: 1fr;
  }
  .signal-alert-check-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .signal-alert-task-card {
    align-items: stretch;
    flex-direction: column;
  }
}
.ide-purchased-hint {
  margin: 0 0 10px 0;
  border-radius: var(--qd-radius-md);
}
.ide-watchlist-add-row {
  text-align: center;
  color: var(--qd-accent);
  font-weight: 500;
}
.tf-group {
  flex-shrink: 0;
  ::v-deep .ant-radio-button-wrapper {
    padding: 0 9px;
    font-size: 12px;
    height: 30px;
    line-height: 28px;
    border-color: var(--qd-border);
    color: var(--qd-text-secondary);
  }
  ::v-deep .ant-radio-button-wrapper:first-child {
    border-radius: 8px 0 0 8px;
  }
  ::v-deep .ant-radio-button-wrapper:last-child {
    border-radius: 0 8px 8px 0;
  }
}
.ide-tf-seg {
  font-variant-numeric: tabular-nums;
}

// ===== Main =====
.ide-main {
  display: flex;
  flex: 1 1 auto;
  overflow: hidden;
  min-height: 0;
  align-items: stretch;
  &.is-workspace-resizing {
    cursor: col-resize;
    user-select: none;
  }
}

.ide-code-rail {
  flex: 0 0 30px;
  width: 30px;
  min-width: 30px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 0;
  cursor: pointer;
  user-select: none;
  font: inherit;
  border-top: 0;
  border-bottom: 0;
  border-left: 0;
  border-right: 1px solid var(--qd-border);
  background: var(--qd-surface-subtle);
  color: var(--qd-text-muted);
  transition: background 0.16s ease, color 0.16s ease;
  &:hover {
    background: var(--qd-tint);
    color: var(--qd-accent);
  }
  &:focus-visible {
    outline: 2px solid var(--primary-color-ring, color-mix(in srgb, var(--qd-accent) 35%, transparent));
    outline-offset: -2px;
  }
}
.ide-code-rail__icon {
  font-size: 14px;
}
.ide-code-rail__arrow {
  font-size: 11px;
}

.ide-left {
  width: 38%;
  min-width: 320px;
  max-width: none;
  height: 100%;
  max-height: 100%;
  display: flex;
  flex-direction: column;
  min-height: 0;
  border-right: 1px solid var(--qd-border);
  overflow: hidden;
  flex: 0 0 38%;
  background: var(--qd-surface-subtle);
  position: sticky;
  top: 0;
  align-self: flex-start;
  &.ide-panel--fullscreen {
    width: 100% !important;
    min-width: 0 !important;
    max-width: none !important;
    height: 100vh !important;
    max-height: 100vh !important;
    position: relative;
    top: auto;
    align-self: stretch;
    border-right: none;
  }
}

.ide-workspace-resizer {
  position: relative;
  z-index: 7;
  flex: 0 0 10px;
  width: 10px;
  min-width: 10px;
  height: 100%;
  cursor: col-resize;
  outline: none;
  background: var(--qd-surface-subtle);
  transition: background .16s ease;
}
.ide-workspace-resizer__line {
  position: absolute;
  inset: 0 auto 0 50%;
  width: 1px;
  transform: translateX(-50%);
  background: var(--qd-surface-hover);
  transition: width .16s ease, background .16s ease, box-shadow .16s ease;
}
.ide-workspace-resizer__grip {
  position: absolute;
  top: 50%;
  left: 50%;
  width: 18px;
  height: 48px;
  transform: translate(-50%, -50%);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius);
  color: var(--qd-text-muted);
  background: var(--qd-surface);
  box-shadow: none;
  transition: color .16s ease, border-color .16s ease, background .16s ease, box-shadow .16s ease;
  i {
    display: block;
    width: 3px;
    height: 3px;
    border-radius: 50%;
    background: currentColor;
  }
}
.ide-workspace-resizer:hover,
.ide-workspace-resizer:focus-visible,
.ide-workspace-resizer.is-resizing {
  background: var(--qd-tint);
  .ide-workspace-resizer__line {
    width: 2px;
    background: var(--qd-accent-fill);
    box-shadow: var(--qd-focus-ring);
  }
  .ide-workspace-resizer__grip {
    color: var(--qd-accent);
    border-color: var(--qd-outline);
    background: var(--qd-tint);
    box-shadow: none;
  }
}

// ===== Code Panel =====
.code-panel {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  &.collapsed { flex: 0 0 auto; }
}
.code-panel-body {
  position: relative;
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
  &.is-resizing { user-select: none; }
  &.ai-is-collapsed .code-editor-section {
    flex: 1 1 auto !important;
    max-height: none;
  }
}
.code-editor-section {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  min-height: 180px;
  max-height: none;
  overflow: hidden;
}
.code-editor-wrapper { flex: 1; min-height: 0; position: relative; overflow: hidden; display: flex; flex-direction: column; }
.code-hidden-mask {
  position: absolute;
  inset: 0;
  z-index: 9;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 28px;
  text-align: center;
  color: var(--qd-text-secondary);
  background:
    transparent;
  .anticon {
    width: 42px;
    height: 42px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    border-radius: 50%;
    color: var(--qd-accent);
    background: color-mix(in srgb, var(--qd-accent) 14%, transparent);
    border: 1px solid color-mix(in srgb, var(--qd-accent) 36%, transparent);
    box-shadow: none;
    font-size: 20px;
  }
  strong {
    font-size: 15px;
    color: var(--qd-text);
  }
  span {
    max-width: 280px;
    font-size: 12px;
    line-height: 1.7;
    color: var(--qd-text);
  }
}

// ===== AI Loading Overlay on code editor =====
.code-ai-overlay {
  position: absolute;
  inset: 0;
  z-index: 10;
  background: var(--qd-surface);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
}
.code-ai-overlay-inner {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  color: var(--qd-accent);
}
.code-ai-overlay-dots {
  display: flex; gap: 4px;
  .dot { width: 6px; height: 6px; border-radius: 50%; background: var(--qd-accent-fill); animation: ide-dot-bounce 1.4s ease-in-out infinite; }
  .dot1 { animation-delay: 0s; }
  .dot2 { animation-delay: 0.2s; }
  .dot3 { animation-delay: 0.4s; }
}
.code-ai-overlay-tip {
  font-size: 11px;
  color: var(--qd-text-muted);
  max-width: 220px;
  text-align: center;
  animation: tip-fade 3s ease-in-out infinite;
}
@keyframes ide-dot-bounce {
  0%, 80%, 100% { transform: scale(0.5); opacity: 0.3; }
  40% { transform: scale(1); opacity: 1; }
}
@keyframes tip-fade {
  0%, 100% { opacity: 0.4; }
  50% { opacity: 1; }
}
.fade-enter-active, .fade-leave-active { transition: opacity 0.3s; }
.fade-enter, .fade-leave-to { opacity: 0; }

.panel-title {
  container-type: inline-size;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: nowrap;
  min-height: 38px;
  padding: 5px 10px;
  font-size: 12px;
  font-weight: 600;
  color: var(--qd-text);
  border-bottom: 1px solid var(--qd-border);
  flex-shrink: 0;
  user-select: none;
  transition: color 0.15s;
}
.panel-title__trailing {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: 1;
  min-width: 0;
  justify-content: flex-end;
}
.panel-title__collapse {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  flex: 0 0 auto;
}
.panel-title-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  flex: 1;
  min-width: 0;
  flex-wrap: wrap;
}
.panel-title-icon-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
  flex-wrap: wrap;
}
@container (max-width: 302px) {
  .panel-title-icon-actions { gap: 2px; }
  .panel-title-actions { gap: 4px; }
}
.panel-title__collapse,
.panel-title-icon-actions {
  ::v-deep .ant-btn-sm {
    width: 26px;
    min-width: 26px;
    height: 26px;
    padding: 0;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    border-radius: var(--qd-radius-md);
    font-size: 13px;
    border-color: var(--qd-border);
    &:hover { border-color: var(--qd-accent); color: var(--qd-accent); }
    &[disabled] { opacity: 0.35; }
  }
}
.panel-title__collapse ::v-deep .anticon > svg,
.panel-title-icon-actions ::v-deep .anticon > svg,
.chart-panel-toolbar-top-actions ::v-deep .anticon > svg {
  display: block;
}
.panel-title-actions ::v-deep .ant-btn.ide-save-button {
  flex: 0 0 auto;
  min-width: 54px;
  height: 26px;
  padding: 0 10px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  border-radius: var(--qd-radius-md);
  font-size: 12px;
  font-weight: 600;
}
.code-version-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  font-size: 13px;
  color: var(--qd-text-secondary);
  span {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}
.code-version-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.code-version-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 12px;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius-md);
  background: var(--qd-surface);
}
.code-version-item__main {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
  strong { color: var(--qd-text); }
  span, small {
    color: var(--qd-text-secondary);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}
.code-version-item__actions {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
}
.code-version-preview {
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius);
  overflow: hidden;
  background: var(--qd-surface);
  box-shadow: none;
}

.code-version-preview__title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
}

.code-version-preview__title .anticon {
  color: var(--qd-accent);
}

.code-version-preview__meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  min-height: 52px;
  padding: 10px 14px;
  border-bottom: 1px solid var(--qd-border);
  background: var(--qd-surface-subtle);
  color: var(--qd-text-secondary);
  font-size: 12px;
}

.code-version-preview__meta > div {
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 10px;
}

.code-version-preview__meta strong {
  overflow: hidden;
  color: var(--qd-text);
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.code-version-preview__badge {
  flex: 0 0 auto;
  padding: 2px 7px;
  border: 1px solid var(--qd-outline);
  border-radius: 999px;
  color: var(--qd-accent);
  background: var(--qd-tint);
  font-size: 11px;
  font-weight: 600;
}

.code-version-preview__time {
  flex: 0 0 auto;
  font-variant-numeric: tabular-nums;
}

.code-version-viewer {
  max-height: calc(100vh - 260px);
  min-height: 420px;
  overflow: auto;
  padding: 10px 0 14px;
  background: var(--qd-surface);
  color: var(--qd-text);
  font-size: 13px;
  line-height: 1.65;
  scrollbar-color: var(--qd-border-strong) transparent;
  scrollbar-width: thin;
  tab-size: 2;
}

.code-version-viewer::-webkit-scrollbar {
  width: 6px;
  height: 6px;
}

.code-version-viewer::-webkit-scrollbar-thumb {
  border: 1px solid transparent;
  border-radius: 999px;
  background: var(--qd-border-strong);
  background-clip: padding-box;
}

.code-version-viewer__line {
  display: flex;
  width: max-content;
  min-width: 100%;
  min-height: 21px;
}

.code-version-viewer__line:hover {
  background: var(--qd-surface-hover);
}

.code-version-viewer__number {
  position: sticky;
  left: 0;
  z-index: 1;
  flex: 0 0 50px;
  padding-right: 13px;
  border-right: 1px solid var(--qd-border);
  color: var(--qd-text-muted);
  background: var(--qd-surface);
  text-align: right;
  user-select: none;
}

.code-version-viewer code {
  display: block;
  padding: 0 18px;
  color: inherit;
  font-family: "Fira Code", "SFMono-Regular", Consolas, "Liberation Mono", monospace;
  font-weight: 400;
  white-space: pre;
}
.ide-param-drawer {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-height: 100%;
}
.ide-param-drawer__hero {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 14px;
  border-radius: var(--qd-radius);
  background:
    transparent;
  border: 1px solid var(--qd-outline);
  span {
    display: block;
    margin-bottom: 4px;
    font-size: 12px;
    color: var(--qd-text-secondary);
  }
  strong {
    display: block;
    max-width: 260px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--qd-text);
  }
}
.ide-param-boundary {
  border-radius: var(--qd-radius-md);
}
.ide-param-empty {
  margin: 32px 0;
}
.ide-param-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-bottom: 68px;
}
.ide-param-item {
  padding: 12px;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius);
  background: var(--qd-surface);
  box-shadow: none;
}
.ide-param-item__head {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 8px;
  strong {
    display: block;
    max-width: 280px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--qd-text);
    font-size: 13px;
  }
  code {
    display: inline-block;
    margin-top: 3px;
    padding: 1px 5px;
    border-radius: var(--qd-radius-sm);
    font-size: 11px;
    color: var(--qd-accent);
    background: color-mix(in srgb, var(--qd-accent) 10%, transparent);
  }
}
.ide-param-item__desc {
  margin: 0 0 10px;
  color: var(--qd-text-secondary);
  font-size: 12px;
  line-height: 1.5;
}
.ide-param-item__control {
  width: 100%;
}
.ide-param-item__meta {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  margin-top: 8px;
  color: var(--qd-text-muted);
  font-size: 11px;
  b {
    color: var(--qd-text-secondary);
    font-weight: 600;
  }
}
.ide-param-drawer__footer {
  position: sticky;
  bottom: 0;
  z-index: 2;
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 8px;
  margin: auto -24px -24px;
  padding: 12px 24px;
  background: var(--qd-surface);
  border-top: 1px solid var(--qd-border);
}
.ide-guide-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 5px 12px;
  font-size: 11px;
  color: var(--qd-text-muted);
  background: transparent;
  border-top: 1px solid var(--qd-border);
  flex-shrink: 0;
}
.ide-guide-copy,
.ide-guide-actions {
  display: flex;
  align-items: center;
  min-width: 0;
  gap: 6px;
}
.ide-guide-copy {
  overflow: hidden;
  > .anticon { flex: 0 0 auto; color: var(--qd-text-muted); font-size: 12px; }
  > span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
}
.ide-guide-actions { flex: 0 0 auto; }
.code-quality-top-button {
  display: inline-flex !important;
  align-items: center;
  gap: 4px;
  height: 24px !important;
  padding: 0 8px !important;
  border-radius: var(--qd-radius-md) !important;
  color: var(--qd-text-secondary) !important;
  font-size: 11px !important;
}
.code-quality-top-status {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  max-width: 190px;
  height: 22px;
  padding: 0 7px;
  overflow: hidden;
  border: 1px solid var(--qd-border);
  border-radius: 999px;
  font-size: 11px;
  white-space: nowrap;
  cursor: help;
  > span { overflow: hidden; text-overflow: ellipsis; }
}
.code-quality-top-status--success { color: var(--qd-gain); border-color: color-mix(in srgb, var(--qd-gain) 35%, var(--qd-border)); background: var(--qd-surface-subtle); }
.code-quality-top-status--error { color: var(--qd-loss); border-color: color-mix(in srgb, var(--qd-loss) 35%, var(--qd-border)); background: var(--qd-surface-subtle); }
.code-quality-top-status--warn { color: var(--qd-warning); border-color: color-mix(in srgb, var(--qd-warning) 35%, var(--qd-border)); background: var(--qd-surface-hover); }
.code-quality-top-status--info { color: var(--qd-accent); border-color: var(--qd-accent); background: var(--qd-surface-hover); }
.code-quality-popover-list {
  max-width: 420px;
  margin: 0;
  padding-left: 18px;
  font-size: 11px;
  line-height: 1.6;
  li + li { margin-top: 4px; }
}
.ide-guide-link {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 1px 8px;
  font-size: 11px;
  font-weight: 500;
  color: var(--qd-accent);
  background: var(--qd-tint);
  border: 1px solid var(--qd-outline);
  border-radius: var(--qd-radius);
  text-decoration: none;
  transition: all 0.2s;
  white-space: nowrap;
  &:hover {
    color: var(--qd-on-primary);
    background: var(--qd-accent-fill);
    border-color: var(--qd-accent);
  }
}

.code-ai-resizer {
  position: relative;
  z-index: 4;
  flex: 0 0 10px;
  width: 100%;
  padding: 0;
  border: 0;
  border-top: 1px solid var(--qd-border);
  border-bottom: 1px solid var(--qd-border);
  outline: none;
  background: var(--qd-surface-subtle);
  cursor: row-resize;
  transition: border-color 0.15s, background 0.15s;
  &:hover,
  &:focus,
  .is-resizing & {
    border-color: var(--qd-outline);
    background: var(--qd-tint);
  }
}
.code-ai-resizer__grip {
  position: absolute;
  top: 50%;
  left: 50%;
  width: 38px;
  height: 3px;
  border-radius: 999px;
  background: var(--qd-border-strong);
  transform: translate(-50%, -50%);
  box-shadow: none;
}
.ai-workspace-section {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  min-height: 240px;
  overflow: hidden;
  background: var(--qd-surface-subtle);
  &.is-collapsed {
    flex: 0 0 42px;
    min-height: 42px;
    max-height: 42px;
  }
}

// ===== Code Editor Scrollbar =====
.code-editor-area {
  flex: 1;
  overflow: auto;
  &::-webkit-scrollbar { width: 5px; height: 5px; }
  &::-webkit-scrollbar-thumb { background: var(--qd-border-strong); border-radius: var(--qd-radius-sm); }
  &::-webkit-scrollbar-track { background: transparent; }
  ::v-deep .CodeMirror {
    height: 100%;
    font-size: 12px;
    font-family: 'Fira Code', 'Consolas', 'Monaco', monospace;
    line-height: 1.55;
  }
  ::v-deep .CodeMirror-linebackground.ai-code-edit-line {
    background: var(--qd-tint);
    background: color-mix(in srgb, var(--qd-accent) 18%, transparent);
    animation: indicator-ai-code-edit-highlight 8s ease-out forwards;
  }
  ::v-deep .ai-code-edit-wrap {
    box-shadow: inset 3px 0 0 var(--qd-accent);
  }
  ::v-deep .CodeMirror-vscrollbar,
  ::v-deep .CodeMirror-hscrollbar {
    &::-webkit-scrollbar { width: 5px; height: 5px; }
    &::-webkit-scrollbar-thumb { background: var(--qd-border-strong); border-radius: var(--qd-radius-sm); }
    &::-webkit-scrollbar-track { background: transparent; }
  }
}

@keyframes indicator-ai-code-edit-highlight {
  0%, 72% { opacity: 1; }
  100% { opacity: 0; }
}

// ===== AI Panel =====
.ai-gen-panel {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
  background: var(--qd-surface);
  &.is-collapsed {
    flex: 0 0 42px;
    min-height: 42px;
  }
}
.ai-gen-header {
  display: flex;
  align-items: center;
  gap: 7px;
  min-height: 42px;
  padding: 7px 10px;
  font-size: 12px;
  font-weight: 600;
  color: var(--qd-text);
  border-bottom: 1px solid var(--qd-border);
  background: var(--qd-surface);
  cursor: pointer;
  user-select: none;
  transition: background 0.15s;
  &:hover { background: var(--qd-surface-subtle); }
  > .anticon:first-child {
    width: 24px;
    height: 24px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    border-radius: var(--qd-radius-md);
    color: var(--qd-accent);
    background: var(--qd-tint);
  }
}
.ai-gen-body {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: 0;
  overflow: hidden;
  background: var(--qd-surface);
}
.ai-memory-badge {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 1px 6px;
  border-radius: 999px;
  color: var(--qd-accent);
  background: var(--qd-tint);
  border: 1px solid var(--qd-outline);
  font-size: 11px;
  font-weight: 500;
}
.ai-clear-button { height: 20px !important; padding: 0 3px !important; font-size: 11px !important; }
.ai-conversation {
  flex: 1 1 auto;
  height: auto;
  min-height: 84px;
  max-height: none;
  padding: 10px 10px 6px;
  overflow-y: auto;
  resize: none;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
  scrollbar-width: thin;
}
.ai-workspace-loading,
.ai-conversation-empty,
.ai-workspace-blocked {
  min-height: 84px;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: flex-start;
  gap: 8px;
  color: var(--qd-text-muted);
  text-align: left;
  font-size: 11px;
}
.ai-conversation-empty {
  min-height: 100%;
  align-items: center;
  justify-content: center;
  gap: 14px;
  padding: 24px 16px;
  box-sizing: border-box;
  text-align: center;
}
.ai-conversation-empty__intro {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 9px;
  width: 100%;
  max-width: 560px;
  > .anticon {
    font-size: 28px;
    color: var(--qd-accent);
  }
}
.ai-conversation-empty__copy {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 5px;
  strong {
    color: var(--qd-text);
    font-size: 13px;
    font-weight: 600;
    line-height: 1.4;
  }
  span {
    max-width: 520px;
    color: var(--qd-text-muted);
    font-size: 11px;
    line-height: 1.55;
  }
}
.ai-workspace-blocked > .anticon {
  flex: 0 0 26px;
  width: 26px;
  height: 26px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--qd-radius-md);
  font-size: 14px;
  color: var(--qd-accent);
  background: color-mix(in srgb, var(--qd-accent) 9%, transparent);
}
.ai-quick-prompts {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  width: 100%;
  max-width: 720px;
}
.ai-quick-prompts button {
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 0;
  min-height: 38px;
  padding: 7px 14px;
  border: 1px solid var(--qd-border);
  border-radius: 999px;
  color: var(--qd-text-secondary);
  background: var(--qd-surface);
  font-size: 11px;
  line-height: 1.35;
  text-align: center;
  cursor: pointer;
  transition: color 0.15s, border-color 0.15s, background 0.15s, transform 0.15s;
  &:hover {
    color: var(--qd-accent);
    border-color: var(--qd-outline);
    background: var(--qd-tint);
  }
  &:focus-visible {
    outline: 2px solid color-mix(in srgb, var(--qd-accent) 48%, transparent);
    outline-offset: 2px;
  }
  span {
    display: -webkit-box;
    min-width: 0;
    overflow: hidden;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
  }
}
.ai-message { max-width: 92%; margin-bottom: 10px; }
.ai-message--user { margin-left: auto; }
.ai-message__role { margin: 0 4px 3px; color: var(--qd-text-muted); font-size: 11px; }
.ai-message--user .ai-message__role { text-align: right; }
.ai-message__content {
  padding: 8px 10px;
  border-radius: 10px 10px 10px 3px;
  color: var(--qd-text-secondary);
  background: var(--qd-surface-hover);
  font-size: 11px;
  line-height: 1.55;
  white-space: normal;
  word-break: break-word;
}
.ai-message__content ::v-deep p { margin: 0 0 7px; }
.ai-message__content ::v-deep p:last-child { margin-bottom: 0; }
.ai-message__content ::v-deep h3,
.ai-message__content ::v-deep h4,
.ai-message__content ::v-deep h5 { margin: 9px 0 4px; color: inherit; font-size: 12px; line-height: 1.45; }
.ai-message__content ::v-deep ul,
.ai-message__content ::v-deep ol { margin: 5px 0 7px; padding-left: 19px; }
.ai-message__content ::v-deep li { margin: 2px 0; }
.ai-message__content ::v-deep blockquote { margin: 7px 0; padding: 5px 8px; border-left: 3px solid var(--qd-accent); color: var(--qd-text-secondary); background: var(--qd-gain-soft); }
.ai-message__content ::v-deep hr { margin: 7px 0; border: 0; border-top: 1px solid var(--qd-border-strong); }
.ai-message__content ::v-deep code {
  padding: 1px 4px;
  border-radius: var(--qd-radius-sm);
  color: var(--qd-warning);
  background: var(--qd-warning-soft);
  font-family: 'Fira Code', Consolas, monospace;
  font-size: 11px;
}
.ai-message__content ::v-deep .qd-markdown-code {
  margin: 6px 0;
  padding: 8px;
  overflow-x: auto;
  border-radius: var(--qd-radius-md);
  color: var(--qd-text);
  background: var(--qd-surface-subtle);
  font: 11px/1.5 'Fira Code', Consolas, monospace;
  white-space: pre;
}
.ai-message__content ::v-deep .qd-markdown-code code { padding: 0; color: inherit; background: transparent; }
.ai-message__content ::v-deep a { color: var(--qd-accent); text-decoration: underline; }
.ai-message__content ::v-deep .qd-markdown-table-wrap { max-width: 100%; margin: 7px 0; overflow-x: auto; }
.ai-message__content ::v-deep .qd-markdown-table { width: 100%; border-collapse: collapse; font-size: 11px; }
.ai-message__content ::v-deep .qd-markdown-table th,
.ai-message__content ::v-deep .qd-markdown-table td { padding: 5px 6px; border: 1px solid var(--qd-border-strong); text-align: left; }
.ai-message--user .ai-message__content {
  border-radius: 10px 10px 3px 10px;
  color: var(--qd-text);
  background: var(--qd-tint);
  border: 1px solid var(--qd-outline);
}
.ai-message--has-candidate .ai-message__content {
  border-radius: 10px 10px 0 0;
}
.ai-message--thinking { opacity: 0.75; }
.ai-message__badge {
  display: inline-flex;
  align-items: center;
  margin-left: 5px;
  padding: 1px 5px;
  border-radius: 999px;
  color: var(--qd-accent);
  background: var(--qd-surface-hover);
  font-size: 11px;
  font-weight: 500;
}
.ai-message__badge--candidate { color: var(--qd-gain); background: var(--qd-surface-subtle); }
.ai-message-candidate {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  border-top: 1px solid color-mix(in srgb, var(--qd-gain) 35%, var(--qd-border));
  border-radius: 0 0 10px 3px;
  background: var(--qd-surface-subtle);
}
.ai-message-candidate--warning { border-color: color-mix(in srgb, var(--qd-warning) 35%, var(--qd-border)); background: var(--qd-surface-hover); }
.ai-message-candidate__status { display: flex; align-items: center; gap: 6px; color: var(--qd-gain); font-size: 11px; }
.ai-message-candidate--warning .ai-message-candidate__status { color: var(--qd-warning); }
.ai-candidate-actions { display: flex; align-items: center; gap: 4px; flex-shrink: 0; }
.ai-candidate-actions .ant-btn { font-size: 11px; padding: 0 7px; }
.ai-preview-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 10px; color: var(--qd-text-secondary); font-size: 12px; }
.ai-candidate-code-preview {
  max-height: 62vh;
  margin: 0;
  padding: 14px;
  overflow: auto;
  border-radius: var(--qd-radius-md);
  color: var(--qd-text);
  background: var(--qd-surface-subtle);
  font: 12px/1.55 'Fira Code', 'Consolas', monospace;
  white-space: pre;
}
.ai-helper-links {
  margin-top: 6px;
  font-size: 11px;
}

.quality-hint--error { color: var(--qd-loss); }
.quality-hint--warn { color: var(--qd-warning); }
.quality-hint--info { color: var(--primary-color-active); }

.ai-debug-card {
  flex: 0 0 auto;
  min-width: 0;
  margin: 6px 12px;
  padding: 0;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius);
  background: var(--qd-surface);
  overflow: hidden;
  font-size: 12px;
}
.ai-debug-card--success { border-color: color-mix(in srgb, var(--qd-gain) 35%, var(--qd-border)); }
.ai-debug-card--warning { border-color: color-mix(in srgb, var(--qd-warning) 35%, var(--qd-border)); }

.ai-debug-card__header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 5px 8px;
  cursor: pointer;
  list-style: none;
  background: var(--qd-tint);
  border-bottom: 1px solid var(--qd-border);
}
.ai-debug-card__header::-webkit-details-marker { display: none; }
.ai-debug-card__header:focus-visible,
.ai-debug-card__dismiss:focus-visible { outline: 2px solid var(--qd-accent); outline-offset: -2px; }
.ai-debug-card__expand { flex: 0 0 auto; color: var(--qd-text-muted); }
.ai-debug-card[open] .ai-debug-card__expand { transform: rotate(180deg); }
.ai-debug-card__details {
  max-height: ~"min(240px, 30vh)";
  overflow: auto;
  overflow-wrap: anywhere;
  padding-bottom: 8px;
}
.ai-debug-card__report-title { font-weight: 600; }
.ai-debug-card--success .ai-debug-card__header {
  background: var(--qd-gain-soft);
}
.ai-debug-card--warning .ai-debug-card__header {
  background: var(--qd-warning-soft);
}

.ai-debug-card__badge {
  width: 26px; height: 26px;
  display: flex; align-items: center; justify-content: center;
  border-radius: var(--qd-radius-md); flex-shrink: 0; font-size: 13px;
  background: var(--qd-tint); color: var(--qd-accent);
}
.ai-debug-card--success .ai-debug-card__badge { background: var(--qd-gain-soft); color: var(--qd-gain); }
.ai-debug-card--warning .ai-debug-card__badge { background: var(--qd-warning-soft); color: var(--qd-warning); }

.ai-debug-card__headline {
  flex: 1; min-width: 0; display: flex; align-items: center; gap: 6px;
}
.ai-debug-card__tag {
  font-size: 11px; font-weight: 600; letter-spacing: 0.5px; text-transform: uppercase;
  color: var(--qd-accent); white-space: nowrap;
}
.ai-debug-card--success .ai-debug-card__tag { color: var(--qd-gain); }
.ai-debug-card--warning .ai-debug-card__tag { color: var(--qd-warning); }

.ai-debug-card__title {
  font-size: 12px; font-weight: 600; color: var(--qd-text);
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.ai-debug-card__dismiss {
  flex-shrink: 0; cursor: pointer; font-size: 12px; color: var(--qd-text-muted);
  border: 0; background: transparent;
  padding: 2px; border-radius: var(--qd-radius-sm); transition: all 0.15s;
  &:hover { color: var(--qd-text-secondary); background: var(--qd-surface-hover); }
}

.ai-debug-card__chips {
  display: flex; flex-wrap: wrap; gap: 5px; padding: 8px 10px 0;
}
.ai-debug-chip {
  display: inline-flex; align-items: center; gap: 3px;
  padding: 2px 8px; border-radius: var(--qd-radius); font-size: 11px; font-weight: 600;
  background: var(--qd-tint); color: var(--qd-accent);
}
.ai-debug-chip--success { background: var(--qd-gain-soft); color: var(--qd-gain); }
.ai-debug-chip--warning { background: var(--qd-warning-soft); color: var(--qd-warning); }
.ai-debug-chip--info { background: var(--qd-tint); color: var(--qd-accent); }

.ai-debug-card__body {
  padding: 8px 10px 0; line-height: 1.6; color: var(--qd-text-secondary);
}

.ai-debug-card__group {
  padding: 6px 10px;
  &:last-child { padding-bottom: 10px; }
}
.ai-debug-card__group-label {
  font-size: 11px; font-weight: 600; margin-bottom: 4px; display: flex; align-items: center; gap: 4px;
  color: var(--qd-text-secondary);
}
.ai-debug-card__group--remaining .ai-debug-card__group-label { color: var(--qd-text-secondary); }

.ai-debug-card__item {
  display: flex; align-items: baseline; gap: 6px;
  padding: 2px 0; font-size: 11px; line-height: 1.5; color: var(--qd-text-secondary);
}
.ai-debug-card__bullet {
  width: 5px; height: 5px; border-radius: 50%; flex-shrink: 0; margin-top: 5px;
}
.ai-debug-card__bullet--green { background: var(--qd-gain); }
.ai-debug-card__bullet--orange { background: var(--qd-warning); }

// ===== Params =====
.params-scroll {
  flex: none;
  min-height: 0;
  overflow-x: hidden;
  overflow-y: visible;
  padding: 10px 12px;
  &::-webkit-scrollbar { width: 4px; }
  &::-webkit-scrollbar-thumb { background: var(--qd-border-strong); border-radius: var(--qd-radius-sm); }
}
.params-scroll--right { padding: 12px 16px 10px; min-width: 0; }

.param-section {
  margin-bottom: 0;
  padding: 12px 12px 12px;
  border-bottom: none;
  border-radius: var(--qd-radius);
  background: var(--qd-surface);
  border: 1px solid var(--qd-border);
  box-shadow: none;
  min-width: 0;
  min-height: 0;
  height: auto;
  max-height: none;
  overflow: hidden;
  ::v-deep .ant-row {
    align-items: flex-start;
  }
}

.params-layout {
  display: flex;
  flex-direction: column;
  gap: 12px;
  width: 100%;
  min-width: 0;
  box-sizing: border-box;
}
.params-row-three {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  width: 100%;
  min-width: 0;
  align-items: stretch;
}
.params-row-three > .param-section--top {
  align-self: stretch;
  min-height: 0;
  display: flex;
  flex-direction: column;
  height: 100%;
}
.params-row-full {
  width: 100%;
  min-width: 0;
  flex: 0 0 auto;
  box-sizing: border-box;
}
.strict-mode-card {
  padding: 10px 12px;
  margin-bottom: 12px;
  border-radius: var(--qd-radius);
  border: 1px solid color-mix(in srgb, var(--qd-warning) 35%, var(--qd-border));
  background: var(--qd-surface-subtle);
  transition: border-color 0.2s ease, background 0.2s ease, box-shadow 0.2s ease;
  &--on {
    border-color: var(--qd-outline);
    background: var(--qd-surface-subtle);
    box-shadow: none;
  }
}
.strict-mode-card__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 6px;
}
.strict-mode-card__title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
  font-size: 12px;
  font-weight: 600;
  color: var(--qd-text);
  ::v-deep .ant-tag {
    margin: 0;
    line-height: 18px;
    font-size: 11px;
    border-radius: var(--qd-radius-sm);
  }
}
.strict-mode-card__hint {
  margin: 0;
  font-size: 11px;
  line-height: 1.55;
  color: var(--qd-text-secondary);
}
.strict-mode-direction {
  .param-label {
    margin-bottom: 6px;
  }
}

.direction-radio-group {
  display: grid !important;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  width: 100%;
  min-width: 0;
  ::v-deep .ant-radio-button-wrapper {
    flex: none !important;
    min-width: 0 !important;
    text-align: center;
    height: auto;
    min-height: 34px;
    line-height: 1.25;
    padding: 6px 4px !important;
    font-size: 11px;
    font-weight: 500;
    border-radius: var(--qd-radius-md) !important;
    border: 1px solid var(--qd-border) !important;
    background: var(--qd-surface);
    color: var(--qd-text-secondary);
    transition: all 0.2s ease;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    margin-left: 0 !important;
    &::before { display: none !important; }
    &:hover {
      color: var(--qd-text);
      border-color: var(--qd-border-strong) !important;
    }
    .anticon { margin-right: 3px; }
  }
  ::v-deep .ant-radio-button-wrapper-checked {
    color: var(--qd-on-status) !important;
    border-color: transparent !important;
    box-shadow: none !important;
    &[value="long"],
    &:nth-child(1) {
      background: var(--qd-gain) !important;
    }
    &[value="short"],
    &:nth-child(2) {
      background: var(--qd-loss) !important;
    }
    &[value="both"],
    &:nth-child(3) {
      background: var(--qd-accent-fill) !important;
    }
  }
}
.param-strategy-hint {
  margin-top: 10px;
  font-size: 11px;
  color: var(--qd-text-muted);
  line-height: 1.5;
}
.strategy-directive-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11.5px;
  padding: 3px 6px;
  border-radius: var(--qd-radius-sm);
  cursor: pointer;
  transition: background 0.15s;
  &:hover { background: var(--qd-tint); }
  &.is-set { color: var(--qd-text); }
}
.strategy-directive-label {
  color: var(--qd-text-secondary);
  margin-right: 8px;
  white-space: nowrap;
}
.strategy-directive-value {
  font-weight: 600;
  color: var(--qd-text);
  font-variant-numeric: tabular-nums;
  &.is-empty { color: var(--qd-text-muted); font-weight: 400; font-style: italic; }
}
.param-label {
  font-size: 11px;
  font-weight: 600;
  color: var(--qd-text-secondary);
  margin-bottom: 8px;
  letter-spacing: 0.02em;
}
.field-label { font-size: 11px; color: var(--qd-text-secondary); margin-bottom: 4px; font-weight: 600; }
.date-presets {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  ::v-deep .ant-btn-sm {
    border-radius: 999px;
    padding: 0 12px;
    height: 28px;
    font-size: 12px;
    font-weight: 600;
    border-color: var(--qd-border);
    color: var(--qd-text-secondary);
  }
  ::v-deep .ant-btn-primary.ant-btn-sm {
    border-color: transparent;
    background: var(--qd-accent-fill);
    box-shadow: none;
  }
}

@media (max-width: 360px) {
  .direction-radio-group {
    grid-template-columns: 1fr;
  }
}

// ===== Right Panel =====
.ide-right {
  flex: 1 1 0;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}
.ide-right--workspace {
  position: relative;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
  align-self: stretch;
  flex: 1 1 0;
  height: 100%;
  max-height: 100%;
}
.ide-workspace-pane--chart {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.ide-quick-drawer {
  width: clamp(370px, 28vw, 440px);
  flex: 0 0 clamp(370px, 28vw, 440px);
  display: flex;
  flex-direction: row;
  min-width: 0;
  min-height: 0;
  border-left: 1px solid var(--qd-border);
  background: var(--qd-surface-subtle);
  overflow: hidden;
  box-shadow: var(--qd-shadow-raised);
  transition: width 180ms ease, flex-basis 180ms ease;
}
.ide-quick-drawer--collapsed {
  width: 34px;
  flex-basis: 34px;
  background: var(--qd-surface);
}
.ide-quick-drawer-content {
  flex: 1 1 auto;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.ide-quick-drawer-rail {
  width: 34px;
  min-width: 34px;
  flex: 0 0 34px;
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: flex-start;
  gap: 8px;
  padding: 12px 0;
  color: var(--qd-text-secondary);
  font: inherit;
  border: 0;
  border-left: 1px solid var(--qd-border);
  background: var(--qd-surface);
  cursor: pointer;
  transition: color 0.2s, background 0.2s, box-shadow 0.2s;
  span {
    writing-mode: vertical-rl;
    text-orientation: mixed;
    max-height: 120px;
    overflow: hidden;
    font-size: 11px;
    font-weight: 600;
    line-height: 1.2;
    letter-spacing: 0;
  }
  &:hover {
    color: var(--qd-accent);
    background: var(--qd-tint);
  }
  &.is-open {
    color: var(--qd-accent);
    background: var(--qd-tint);
    box-shadow: inset 2px 0 0 var(--qd-accent);
  }
  &:focus-visible {
    outline: 2px solid var(--qd-accent);
    outline-offset: -2px;
  }
}
.ide-quick-drawer-rail__arrow {
  width: 20px;
  height: 20px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--qd-radius-md);
  font-size: 12px;
  background: var(--qd-surface-hover);
}
.ide-quick-panel-head {
  width: 100%;
  min-height: 52px;
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 10px 7px 12px;
  background: var(--qd-surface);
  border-bottom: 1px solid var(--qd-border);
  color: inherit;
  font: inherit;
  text-align: left;
  transition: background 160ms ease;
}
.ide-quick-panel-head-main {
  min-width: 0;
  flex: 1;
  display: flex;
  align-items: center;
  padding: 0;
  color: inherit;
  font: inherit;
  text-align: left;
  border: 0;
  background: transparent;
}
.ide-quick-panel-head-copy {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  min-width: 0;
  gap: 2px;
}
.ide-quick-panel-head-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--qd-text);
  letter-spacing: 0.02em;
}
.ide-quick-panel-head-meta {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 11px;
  font-weight: 600;
  color: var(--qd-text-secondary);
}
.ide-quick-panel-head-icon {
  font-size: 16px;
  color: var(--qd-accent);
}
.ide-quick-panel-head-actions {
  display: flex;
  align-items: center;
  gap: 7px;
  flex: 0 0 auto;
}
.ide-quick-ai-filter {
  min-height: 28px;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 0 9px;
  color: var(--qd-text-secondary);
  font-size: 11px;
  font-weight: 600;
  white-space: nowrap;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius-md);
  background: var(--qd-surface);
  transition: border-color .18s ease, color .18s ease, background .18s ease;
  > .anticon { color: var(--qd-text-muted); }
  &:hover,
  &:focus-within { border-color: var(--qd-accent); }
  &.is-enabled {
    color: var(--qd-gain);
    border-color: color-mix(in srgb, var(--qd-gain) 35%, var(--qd-border));
    background: var(--qd-gain-soft);
    > .anticon { color: var(--qd-gain); }
  }
}
.ide-quick-panel-toggle {
  width: 30px;
  height: 30px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  border-radius: var(--qd-radius-md);
  border: 0;
  color: var(--qd-text-secondary);
  background: var(--qd-surface-hover);
  cursor: pointer;
  &:focus-visible {
    outline: 2px solid var(--qd-accent);
    outline-offset: 2px;
  }
}
@media (max-width: 760px) {
  .ide-quick-ai-filter > span:not(.ant-switch) { display: none; }
}
.ide-quick-panel-body {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: 0;
  ::v-deep .quick-trade-panel-root {
    flex: 1;
    min-height: 0;
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }
  ::v-deep .quick-trade-embedded {
    flex: 1;
    min-height: 0;
    overflow-y: hidden;
    overflow-x: hidden;
  }
}

.ide-chart-fs-root {
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
  background: var(--qd-surface);
  align-self: stretch;
  position: relative;
  z-index: 3;
  &.ide-panel--fullscreen {
    height: 100vh !important;
    max-height: 100vh !important;
    overflow: visible !important;
    z-index: 5;
    .ide-chart-fs-row {
      flex: 1;
      min-height: 0;
      overflow: visible;
    }
    .chart-panel {
      overflow: visible;
    }
    .chart-panel-inner {
      overflow: hidden;
      flex: 1;
      min-height: 0;
    }
  }
}
.ide-chart-fs-row {
  display: flex;
  flex-direction: row;
  flex: 1;
  min-height: 0;
  min-width: 0;
  overflow: hidden;
  align-items: stretch;
  position: relative;
}
.chart-panel {
  position: relative;
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  background: var(--qd-surface);
  .chart-panel-toolbar {
    flex-shrink: 0;
    display: flex;
    flex-direction: row;
    align-items: flex-start;
    gap: 8px;
    min-height: 42px;
    padding: 5px 8px;
    border-bottom: 1px solid var(--qd-border);
    background: var(--qd-surface-subtle);
  }
  .chart-panel-toolbar-top {
    order: 2;
    margin-left: auto;
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 8px;
    min-height: 30px;
  }
  .chart-panel-toolbar-controls {
    order: 1;
    flex: 1 1 auto;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    min-width: 0;
    .ide-toolbar-group {
      flex: 0 0 auto;
      min-width: 0;
      min-height: 30px;
      box-sizing: border-box;
    }
    .ide-toolbar-group--watchlist { order: 1; }
    .ide-toolbar-group--venue { order: 2; }
    .ide-toolbar-group--tf {
      order: 3;
      flex: 0 0 auto;
      min-width: 0;
      max-width: 100%;
    }
    .ide-toolbar-group--chart-type { order: 4; }
    .ide-toolbar-group--preset-indicator { order: 5; }
    .ide-toolbar-group--indicator {
      order: 6;
      flex: 0 0 190px;
      min-width: 140px;
      align-items: center;
      .ide-indicator-multiselect-trigger {
        width: 100%;
        max-width: none;
      }
    }
    .ide-toolbar-group--params { order: 7; }
  }
  .chart-panel-watchlist-select {
    width: 208px;
    min-width: 160px;
    max-width: 24vw;
  }
  .ide-tf-seg--chart {
    display: inline-flex;
    flex-wrap: nowrap;
    overflow-x: auto;
    width: auto;
    -webkit-overflow-scrolling: touch;
    padding-bottom: 2px;
    ::v-deep .ant-radio-button-wrapper {
      flex-shrink: 0;
    }
  }
  .chart-panel-toolbar-title {
    display: none;
  }
  .chart-panel-fs-btn {
    width: 28px;
    height: 28px;
    padding: 0;
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }
  .chart-panel-inner {
    flex: 1;
    min-height: 0;
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }
  .ide-chart-layout {
    flex: 1;
    min-width: 0;
    min-height: 0;
    display: grid;
    background: var(--qd-border-strong);
    gap: 1px;
  }
  .ide-chart-layout--1 { grid-template-columns: minmax(0, 1fr); }
  .ide-chart-layout--2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .ide-chart-layout--4 {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    grid-template-rows: repeat(2, minmax(0, 1fr));
  }
  .ide-chart-pane {
    min-width: 0;
    min-height: 0;
    position: relative;
    display: flex;
    flex-direction: column;
    overflow: hidden;
    background: var(--qd-surface);
    box-shadow: none;
    transition: box-shadow 120ms ease;
  }
  .ide-chart-pane.active {
    z-index: 1;
    box-shadow: var(--qd-focus-ring);
  }
  .ide-chart-pane-header {
    flex: 0 0 28px;
    width: 100%;
    min-width: 0;
    padding: 0 9px;
    border: 0;
    border-bottom: 1px solid var(--qd-border);
    display: flex;
    align-items: center;
    gap: 7px;
    color: var(--qd-text-secondary);
    background: var(--qd-surface-subtle);
    cursor: pointer;
    text-align: left;
  }
  .ide-chart-pane-header strong {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--qd-text);
  }
  .ide-chart-pane-index {
    width: 18px;
    height: 18px;
    border-radius: var(--qd-radius-sm);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex: 0 0 18px;
    font-size: 11px;
    font-weight: 600;
    color: var(--qd-text-muted);
    background: var(--qd-surface-hover);
  }
  .ide-chart-pane.active .ide-chart-pane-index {
    color: var(--qd-on-primary);
    background: var(--qd-accent-fill);
  }
  .ide-chart-pane-context,
  .ide-chart-pane-timeframe,
  .ide-chart-pane-indicators {
    flex: 0 0 auto;
    color: var(--qd-text-muted);
    font-size: 11px;
    white-space: nowrap;
  }
  .ide-chart-pane-timeframe {
    margin-left: auto;
    color: var(--qd-accent);
    font-weight: 600;
  }
  .ide-chart-pane-body {
    flex: 1;
    min-width: 0;
    min-height: 0;
    display: flex;
    overflow: hidden;
  }
  .ide-chart-layout--1 .ide-chart-pane-header { display: none; }
  ::v-deep .chart-left,
  ::v-deep .chart-wrapper,
  ::v-deep .chart-content-area,
  ::v-deep .kline-chart-container {
    height: 100% !important;
    min-height: 0 !important;
  }
  ::v-deep .chart-left {
    width: 100% !important;
    flex: 1 1 100% !important;
    border-right: none !important;
  }
}

.ide-chart-layout-trigger {
  width: 48px;
  min-width: 48px !important;
  height: 30px !important;
  padding: 0 8px !important;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius-md) !important;
  box-sizing: border-box;
  display: inline-flex !important;
  align-items: center;
  justify-content: center;
  gap: 7px;
  line-height: 1;
  vertical-align: middle;
  color: var(--qd-text-muted);
  background: var(--qd-surface);
  cursor: pointer;
  box-shadow: none;
  transition: color .16s ease, border-color .16s ease, background .16s ease;
}
.ide-chart-layout-trigger:hover,
.ide-chart-layout-trigger:focus-visible {
  color: var(--qd-accent);
  border-color: var(--qd-accent);
  outline: none;
}
.ide-chart-layout-icon {
  width: 22px;
  height: 16px;
  display: grid;
  gap: 2px;
}
.ide-chart-layout-icon--1 { grid-template-columns: 1fr; }
.ide-chart-layout-icon--2 { grid-template-columns: repeat(2, 1fr); }
.ide-chart-layout-icon--4 {
  grid-template-columns: repeat(2, 1fr);
  grid-template-rows: repeat(2, 1fr);
}
.ide-chart-layout-icon > span {
  min-width: 0;
  min-height: 0;
  border: 1px solid currentColor;
  border-radius: 1px;
  background: currentColor;
  opacity: 0.72;
}
.ide-chart-layout-chevron {
  font-size: 11px;
}
.ide-chart-layout-menu-item {
  min-width: 112px;
  display: inline-flex;
  align-items: center;
  gap: 10px;
}
::v-deep .ide-chart-layout-menu .ant-dropdown-menu-item-selected {
  color: var(--qd-accent);
  background: color-mix(in srgb, var(--qd-accent) 10%, transparent);
}

.ide-quick-float {
  position: absolute;
  z-index: 18;
  width: min(760px, calc(100% - 24px));
  height: min(860px, calc(100% - 70px));
  min-width: min(620px, calc(100% - 24px));
  min-height: min(520px, calc(100% - 70px));
  max-width: calc(100% - 12px);
  max-height: calc(100% - 12px);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius);
  background: var(--qd-surface);
  box-shadow: var(--qd-shadow-raised);
  transition: width .18s ease, height .18s ease, box-shadow .18s ease;
  &.is-minimized {
    width: 244px;
    height: 54px;
    min-width: 0;
    min-height: 0;
    max-height: 54px;
  }
  &.is-dragging,
  &.is-resizing {
    user-select: none;
    transition: none;
  }
}
.ide-quick-float__resize {
  position: absolute;
  z-index: 7;
  display: block;
  touch-action: none;
  &--east {
    top: 48px;
    right: 0;
    bottom: 16px;
    width: 8px;
    cursor: ew-resize;
  }
  &--south {
    right: 16px;
    bottom: 0;
    left: 16px;
    height: 8px;
    cursor: ns-resize;
  }
  &--corner {
    right: 0;
    bottom: 0;
    width: 18px;
    height: 18px;
    cursor: nwse-resize;
    &::after {
      position: absolute;
      right: 4px;
      bottom: 4px;
      width: 8px;
      height: 8px;
      content: '';
      border-right: 2px solid var(--qd-accent-text);
      border-bottom: 2px solid var(--qd-accent-text);
      border-radius: 0 0 2px;
      opacity: .72;
    }
  }
}
.ide-quick-float__titlebar {
  position: sticky;
  top: 0;
  z-index: 2;
  height: 42px;
  flex: 0 0 42px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 0 8px 0 12px;
  color: var(--qd-text);
  border-bottom: 1px solid var(--qd-border);
  background: var(--qd-surface);
  font-family: inherit;
  font-size: 13px;
  line-height: 1.35;
  letter-spacing: 0;
  -webkit-font-smoothing: antialiased;
  font-variant-numeric: tabular-nums;
  cursor: grab;
  .is-dragging & { cursor: grabbing; }
  .is-pinned & { cursor: default; }
}
.ide-quick-float__identity {
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 8px;
}
.ide-quick-float__modes {
  display: flex;
  padding: 3px;
  border-radius: var(--qd-radius-md);
  background: var(--bg-secondary);
  button { border: 1px solid transparent; background: transparent; color: var(--qd-text-secondary); padding: 4px 11px; border-radius: var(--qd-radius-md); cursor: pointer; font-family: inherit; font-size: 13px; font-weight: 600; line-height: 1.35; white-space: nowrap; }
  button.active { color: var(--qd-accent); border-color: var(--qd-accent); background: color-mix(in srgb, var(--qd-accent) 8%, transparent); }
}
.ide-quick-float__connected { display: flex; align-items: center; white-space: nowrap; color: var(--qd-gain); font-size: 12px; font-weight: 500; margin-left: auto; }
@media (max-width: 480px) {
  .ide-quick-float__connected { display: none; }
  .ide-quick-float__modes button { padding: 4px 6px; }
  .ide-quick-float__titlebar { gap: 5px; }
}
.ide-quick-float__brand {
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 17px;
  font-weight: 600;
  line-height: 1;
  .anticon { color: var(--qd-accent); }
}
.ide-quick-float__symbol {
  min-width: 0;
  overflow: hidden;
  color: var(--qd-text-secondary);
  font-size: 13px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ide-quick-float__actions {
  flex: 0 0 auto;
  display: flex;
  align-items: center;
  gap: 2px;
  button {
    width: 28px;
    height: 28px;
    padding: 0;
    color: var(--qd-text-secondary);
    border: 0;
    border-radius: var(--qd-radius-md);
    background: transparent;
    cursor: pointer;
    &:hover,
    &.active {
      color: var(--qd-accent);
      background: color-mix(in srgb, var(--qd-accent) 9%, transparent);
    }
  }
}
.ide-quick-float__body {
  min-height: 0;
  flex: 1 1 auto;
  overflow: auto;
}
.ide-quick-float-launcher {
  position: absolute;
  z-index: 16;
  top: 96px;
  right: 14px;
  height: 38px;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 0 13px;
  color: var(--qd-on-primary);
  border: 1px solid var(--qd-border);
  border-radius: 999px;
  background: var(--qd-accent-fill);
  box-shadow: none;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer
}

@media (max-width: 760px) {
  .ide-quick-float {
    top: 52px !important;
    right: 8px !important;
    left: 8px !important;
    width: auto;
    height: calc(100% - 60px) !important;
    min-width: 0;
    min-height: 0;
    max-height: calc(100% - 60px);
    transform: none !important;
  }
  .ide-quick-float.is-minimized {
    right: 8px !important;
    left: auto !important;
    width: 224px;
    height: 54px !important;
  }
  .ide-quick-float__resize { display: none; }
}

.chart-panel-toolbar-controls .ide-toolbar-group {
  flex-direction: row;
  align-items: center;
  gap: 0;
}
.chart-panel-toolbar-controls .ide-toolbar-label {
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}
.chart-panel-toolbar .chart-panel-action-btn,
.chart-panel-toolbar .chart-panel-fs-btn {
  width: 30px;
  min-width: 30px !important;
  height: 30px !important;
  padding: 0 !important;
  justify-content: center;
  border-radius: var(--qd-radius-md) !important;
  box-shadow: none;
}
.chart-panel-toolbar .chart-panel-action-btn > span {
  display: none;
}
.chart-panel-toolbar .chart-panel-signal-alert-btn {
  position: relative;
}
.chart-panel-toolbar .chart-panel-signal-alert-btn em {
  position: absolute;
  top: -4px;
  right: -4px;
  min-width: 14px;
  height: 14px;
  padding: 0 3px;
  line-height: 14px;
  font-size: 11px;
}
.chart-panel-toolbar .ide-toolbar-group--params {
  min-width: 0;
}
.chart-panel-toolbar .ide-param-trigger {
  width: auto;
  min-width: 54px;
  padding: 0 13px !important;
}

@media (max-width: 1500px) {
  .chart-panel .chart-panel-toolbar-controls .ide-toolbar-group--indicator {
    flex-basis: 150px;
    min-width: 118px;
  }
  .chart-panel .chart-panel-watchlist-select {
    width: 180px;
  }
  .chart-panel .ide-toolbar-select--exchange { width: 90px; }
  .chart-panel .ide-toolbar-select--market-type { width: 86px; }
}

@media (max-width: 1180px) {
  .chart-panel .chart-panel-toolbar {
    overflow: visible;
  }
  .chart-panel .chart-panel-toolbar-controls {
    flex: 1 1 auto;
  }
  .chart-panel .chart-panel-toolbar-top {
    flex: 0 0 auto;
  }
}

@media (max-width: 1380px) {
  .ide-quick-drawer {
    width: clamp(350px, 34vw, 410px);
    flex-basis: clamp(350px, 34vw, 410px);
  }
  .ide-quick-drawer--collapsed {
    width: 34px;
    flex-basis: 34px;
  }
}

@media (max-width: 1120px) {
  .ide-quick-drawer {
    position: absolute;
    z-index: 8;
    top: 0;
    right: 0;
    bottom: 0;
    width: min(400px, calc(100% - 48px));
    box-shadow: var(--qd-shadow-raised);
  }
  .ide-quick-drawer--collapsed {
    width: 34px;
  }
}

.result-panel {
  flex: 1 1 0;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: visible;
  padding: 0 18px 0;
  position: relative;
  z-index: 1;
}
.params-card {
  flex-shrink: 0;
  flex-grow: 0;
  display: flex;
  flex-direction: column;
  align-items: stretch;
  margin: 12px 0 14px;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius-md);
  background: var(--qd-surface);
  box-shadow: none;
  overflow: hidden;
  min-height: 0;
}
.params-card-header,
.workbench-panel-header {
  flex-shrink: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 46px;
  padding: 10px 16px;
  cursor: pointer;
  user-select: none;
  background: var(--primary-color-soft);
  border-bottom: 1px solid var(--primary-color-ring);
  transition: background 0.15s;
  &:hover {
    background: var(--primary-color-soft-strong);
  }
}
.workbench-panel-header {
  cursor: default;
}
.params-card-title,
.workbench-panel-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--qd-text);
  .anticon,
  ::v-deep .anticon {
    color: var(--qd-accent);
    font-size: 15px;
  }
}
.workbench-panel-meta {
  min-width: 0;
  max-width: 58%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 11px;
  color: var(--qd-text-secondary);
}
.params-card-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  ::v-deep .ant-btn-sm {
    border-radius: var(--qd-radius-md);
    font-weight: 600;
  }
  ::v-deep .ant-btn-primary.ant-btn-sm {
    box-shadow: none;
  }
  > .anticon {
    font-size: 14px;
    color: var(--qd-text-muted);
    cursor: pointer;
    padding: 4px;
    border-radius: var(--qd-radius-md);
    transition: color 0.15s, background 0.15s;
    &:hover { color: var(--qd-accent); background: var(--primary-color-soft); }
  }
}
.result-running {
  display: flex; flex-direction: column; align-items: center; justify-content: center; min-height: 180px; gap: 10px;
  .running-time { font-size: 24px; font-weight: 300; color: var(--qd-accent); font-variant-numeric: tabular-nums; }
  .running-tip { font-size: 12px; color: var(--qd-text-muted); }
}
.result-empty {
  display: flex; flex-direction: column; align-items: center; justify-content: center; min-height: 180px; gap: 10px;
  p { font-size: 12px; color: var(--qd-text-muted); margin: 0; }
}
.result-data {
  .metrics-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(108px, 1fr));
    gap: 10px;
    margin-bottom: 16px;
  }
  .metric-card {
    background: var(--qd-surface);
    border-radius: var(--qd-radius);
    padding: 12px 8px;
    text-align: center;
    border: 1px solid var(--qd-border);
    box-shadow: none;
    transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
    &:hover {
      box-shadow: none;
      border-color: var(--primary-color-ring);
    }
    .metric-label { font-size: 11px; color: var(--qd-text-secondary); margin-bottom: 6px; text-transform: uppercase; letter-spacing: 0.35px; font-weight: 600; }
    .metric-value { font-size: 17px; font-weight: 600; font-variant-numeric: tabular-nums; color: var(--qd-text); line-height: 1.2; }
    &.positive .metric-value { color: var(--qd-gain); }
    &.negative .metric-value { color: var(--qd-loss); }
  }
}
.publish-form {
  .publish-hint {
    margin-top: 6px;
    font-size: 12px;
    color: var(--qd-text-muted);
  }
}

.add-item-active { background: var(--qd-surface-hover) !important; }

.date-presets ::v-deep .ant-btn-primary,
.date-presets ::v-deep .ant-btn-primary:hover,
.date-presets ::v-deep .ant-btn-primary:focus,
.date-presets ::v-deep .ant-btn-primary:active {
  color: var(--qd-on-primary);
}

// ===== Watchlist option (selected value in toolbar) =====
::v-deep .wl-opt-tag {
  display: inline-block;
  font-size: 11px;
  font-weight: 600;
  line-height: 16px;
  padding: 0 4px;
  border-radius: var(--qd-radius-sm);
  color: var(--qd-text-secondary);
  margin-right: 4px;
  vertical-align: middle;
}
::v-deep .wl-opt-symbol { font-weight: 600; font-size: 12px; }
::v-deep .wl-opt-name { color: var(--qd-text-muted); font-size: 11px; margin-left: 3px; }

// ===== Dark Theme =====

.indicator-ide .chart-panel-toolbar-top-actions {
  gap: 6px;

  .chart-panel-action-wrap { display: inline-flex; }

  .chart-tool-button {
    display: inline-flex !important;
    align-items: center;
    justify-content: center;
    width: 30px;
    min-width: 30px !important;
    height: 30px !important;
    padding: 0 !important;
    border: 1px solid var(--qd-border) !important;
    border-radius: var(--qd-radius-md) !important;
    background: var(--qd-surface) !important;
    color: var(--qd-text-secondary) !important;
    box-shadow: none !important;
    font-size: 15px;

    &:not(:disabled):hover,
    &:not(:disabled):focus-visible {
      color: var(--qd-accent) !important;
      border-color: var(--qd-accent) !important;
      background: color-mix(in srgb, var(--qd-accent) 8%, var(--qd-surface)) !important;
    }
    &:focus-visible {
      outline: 2px solid var(--qd-accent);
      outline-offset: 2px;
    }
    &:disabled {
      opacity: .4;
      cursor: not-allowed;
    }
  }

  .ide-chart-layout-icon {
    display: grid !important;
    flex: 0 0 16px;
    width: 16px;
    height: 16px;

    > span { background: transparent; opacity: 1; }
  }
}
</style>

<style lang="less" scoped>
/* Shared typography hierarchy for the indicator workspace. */
.indicator-ide {
  --ide-font-ui: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif;
  --ide-type-title: 13px;
  --ide-type-body: 12px;
  --ide-type-caption: 11px;
  --ide-weight-regular: 400;
  --ide-weight-medium: 500;
  --ide-weight-semibold: 600;
  font-family: var(--ide-font-ui);
  font-size: var(--ide-type-body);
  font-weight: var(--ide-weight-regular);
  letter-spacing: 0;
  -webkit-font-smoothing: antialiased;
  text-rendering: optimizeLegibility;

  button,
  input,
  textarea,
  select {
    font-family: inherit;
    letter-spacing: 0;
  }

  .panel-title,
  .chart-panel-toolbar-title,
  .ai-gen-header,
  .ide-quick-panel-head-title {
    color: var(--qd-text);
    font-size: var(--ide-type-title);
    font-weight: var(--ide-weight-semibold);
    line-height: 1.35;
    letter-spacing: 0;
    text-transform: none;
  }

  .ide-toolbar-label,
  .ide-guide-bar,
  .ai-helper-tip,
  .ide-quick-panel-head-meta {
    color: var(--qd-text-muted);
    font-size: var(--ide-type-caption);
    font-weight: var(--ide-weight-medium);
    line-height: 1.35;
    letter-spacing: 0;
    text-transform: none;
  }

  .chart-panel-action-btn,
  .panel-title-actions ::v-deep .ant-btn.ide-save-button,
  .code-quality-top-button,
  .ide-guide-link,
  .ai-quick-prompts button {
    font-size: var(--ide-type-body) !important;
    font-weight: var(--ide-weight-semibold);
    letter-spacing: 0;
    text-transform: none;
  }

  .ide-toolbar-select,
  .ide-indicator-multiselect-trigger,
  .tf-group,
  .chart-panel-toolbar-controls {
    ::v-deep .ant-select-selection,
    ::v-deep .ant-select-selection-selected-value,
    ::v-deep .ant-select-selection__placeholder,
    ::v-deep .ant-radio-button-wrapper {
      font-family: var(--ide-font-ui);
      font-size: var(--ide-type-body);
      font-weight: var(--ide-weight-medium);
      letter-spacing: 0;
      text-transform: none;
    }
  }

  .ai-conversation-empty,
  .ai-workspace-blocked,
  .ai-message__content {
    font-size: var(--ide-type-body);
    font-weight: var(--ide-weight-regular);
    line-height: 1.55;
  }

  .ai-message__content ::v-deep h3,
  .ai-message__content ::v-deep h4,
  .ai-message__content ::v-deep h5 {
    font-size: var(--ide-type-body);
    font-weight: var(--ide-weight-semibold);
  }

  .ai-message__role,
  .ai-message__badge,
  .ai-memory-badge,
  .code-quality-top-status {
    font-size: var(--ide-type-caption);
    font-weight: var(--ide-weight-medium);
    letter-spacing: 0;
    text-transform: none;
  }

  .code-editor-area ::v-deep .CodeMirror,
  .code-version-viewer code,
  .ai-message__content ::v-deep code,
  .ai-message__content ::v-deep .qd-markdown-code {
    font-family: "Fira Code", "SFMono-Regular", Consolas, "Liberation Mono", monospace;
  }

  .panel-title__collapse ::v-deep .ant-btn-sm,
  .panel-title-icon-actions ::v-deep .ant-btn-sm {
    border-radius: var(--qd-radius-sm) !important;
  }

  .panel-title-actions ::v-deep .ant-btn.ide-save-button,
  .code-quality-top-button,
  .ide-guide-link,
  .ide-market-type-fixed,
  .ide-chart-type-trigger,
  .ide-preset-indicator-trigger,
  .ide-indicator-multiselect-trigger,
  .ide-param-trigger,
  .ide-chart-layout-trigger,
  .chart-panel-toolbar .chart-panel-action-btn,
  .chart-panel-toolbar .chart-panel-fs-btn,
  .ide-quick-float__actions button {
    border-radius: var(--qd-radius-md) !important;
  }

  .panel-title-actions ::v-deep .ant-btn.ide-save-button {
    height: 26px !important;
    box-sizing: border-box;
  }

  .code-quality-top-button,
  .ide-guide-link {
    height: 24px !important;
    box-sizing: border-box;
    padding-top: 0 !important;
    padding-bottom: 0 !important;
  }

  .ide-toolbar-select ::v-deep .ant-select-selection {
    border-radius: var(--qd-radius-md) !important;
  }

  .tf-group ::v-deep .ant-radio-button-wrapper:first-child {
    border-radius: var(--qd-radius-md) 0 0 var(--qd-radius-md) !important;
  }

  .tf-group ::v-deep .ant-radio-button-wrapper:last-child {
    border-radius: 0 var(--qd-radius-md) var(--qd-radius-md) 0 !important;
  }

  .ide-quick-float-launcher {
    border-radius: var(--qd-radius) !important;
  }
}

.indicator-ide .ai-gen-header > .anticon:first-child {
  color: var(--qd-text-secondary);
  background: transparent;
  border-radius: 0;
}
.indicator-ide .ai-conversation-empty__intro > .anticon { font-size: 24px; color: var(--qd-text-muted); }
.indicator-ide .ai-conversation-empty__copy strong { font-size: 14px; font-weight: 500; }
.indicator-ide .ai-conversation-empty__copy span { font-size: 12px; line-height: 1.65; }
.indicator-ide .ai-gen-panel .ai-quick-prompts button {
  font-size: 12px !important;
  font-weight: 400;
  border-radius: var(--qd-radius-md);
  border: 1px solid var(--qd-border-strong);
  &:hover { transform: none; border-color: var(--qd-border-strong); }
}

.indicator-ide .indicator-ai-floating {
  position: absolute;
  left: 24px;
  bottom: 24px;
  z-index: 100;
  width: ~"min(460px, calc(100% - 48px))";
  height: ~"min(680px, calc(100% - 48px))";
  min-height: 0;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius);
  box-shadow: none;
  .ai-gen-header { cursor: default; flex: 0 0 auto; }
  .ai-memory-badge { flex-shrink: 1; min-width: 0; }
  .indicator-ai-close { margin-left: auto; color: inherit; background: transparent; border: 0; box-shadow: none; flex-shrink: 0; }
  .ai-conversation-empty { gap: 16px; padding: 24px 8px; }
  .ai-conversation-empty__intro { gap: 16px; }
  .ai-conversation-empty__intro > .anticon { font-size: 28px; }
  .ai-conversation-empty__copy strong { font-size: 15px; line-height: 1.6; }
  .ai-quick-prompts { gap: 12px; margin-top: 8px; }
  .ai-quick-prompts button { min-height: 52px; padding: 12px; font-size: 13px !important; line-height: 1.6; white-space: normal; overflow-wrap: anywhere; }
}
@import "../../components/ai-assistant.less";
.indicator-ide .indicator-ai-launcher {
  .ai-assistant-launcher();
  position: absolute;
  left: 24px;
  bottom: 24px;
  z-index: 100;
}

@media (max-width: 480px) {
  .indicator-ide .indicator-ai-floating { left: 12px; bottom: 12px; width: calc(100% - 24px); height: calc(100% - 24px); }
  .indicator-ide .indicator-ai-launcher { left: 16px; bottom: 16px; }
}
</style>

<style lang="less">
.indicator-version-preview-modal .ant-modal {
  top: 44px;
  padding-bottom: 44px;
}

.indicator-version-preview-modal .ant-modal-content {
  overflow: hidden;
  border-radius: var(--qd-radius);
  box-shadow: var(--qd-shadow-raised);
}

.indicator-version-preview-modal .ant-modal-header {
  padding: 16px 20px;
}

.indicator-version-preview-modal .ant-modal-body {
  padding: 14px;
  background: var(--qd-surface-hover);
}

@media (max-width: 720px) {
  .indicator-version-preview-modal .ant-modal {
    top: 16px;
    padding-bottom: 16px;
  }

  .indicator-version-preview-modal .ant-modal-body {
    padding: 8px;
  }

  .indicator-version-preview-modal .code-version-preview__meta {
    align-items: flex-start;
    flex-direction: column;
    gap: 5px;
  }

  .indicator-version-preview-modal .code-version-viewer {
    min-height: 320px;
    max-height: calc(100vh - 210px);
  }
}

.ide-publish-modal-wrap {
  .ant-modal-content {
    overflow: hidden;
    border-radius: var(--qd-radius);
    background: var(--qd-surface);
  }
  .ant-modal-header {
    padding: 18px 24px;
    border-bottom: 1px solid var(--qd-border);
    background: var(--qd-surface);
  }
  .ant-modal-title {
    font-size: 17px;
    font-weight: 600;
    color: var(--qd-text);
  }
  .ant-modal-close-x {
    width: 58px;
    height: 58px;
    line-height: 58px;
  }
  .ant-modal-body {
    padding: 18px 24px 20px;
    background: var(--qd-surface-subtle);
  }
  .ant-modal-footer {
    padding: 14px 24px;
    border-top: 1px solid var(--qd-border);
    background: var(--qd-surface);
    .ant-btn {
      min-width: 88px;
      height: 34px;
      border-radius: var(--qd-radius-md);
      font-weight: 600;
    }
    .ant-btn-primary {
      background: var(--qd-accent-fill);
      border-color: var(--qd-accent);
    }
  }
  .publish-market-form {
    display: flex;
    flex-direction: column;
    gap: 14px;
  }
  .publish-summary-card {
    display: flex;
    align-items: center;
    gap: 12px;
    min-height: 74px;
    padding: 14px;
    border: 1px solid var(--primary-color-ring);
    border-radius: var(--qd-radius);
    background: var(--primary-color-soft);
  }
  .publish-summary-icon {
    width: 42px;
    height: 42px;
    border-radius: var(--qd-radius);
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    color: var(--qd-on-primary);
    background: var(--qd-accent-fill);
    font-size: 18px;
  }
  .publish-summary-main {
    flex: 1;
    min-width: 0;
  }
  .publish-summary-label {
    margin-bottom: 3px;
    font-size: 12px;
    font-weight: 600;
    color: var(--qd-text-secondary);
  }
  .publish-summary-name {
    overflow: hidden;
    color: var(--qd-text);
    font-size: 16px;
    font-weight: 600;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .publish-summary-tag {
    margin: 0;
    height: 24px;
    line-height: 22px;
    border-radius: 999px;
    font-weight: 600;
  }
  .publish-note {
    display: flex;
    align-items: flex-start;
    gap: 9px;
    padding: 10px 12px;
    border: 1px solid var(--qd-border);
    border-radius: var(--qd-radius-md);
    background: var(--qd-surface);
    color: var(--qd-text-secondary);
    font-size: 13px;
    line-height: 1.55;
    .anticon {
      margin-top: 3px;
      color: var(--qd-accent);
    }
  }
  .publish-section {
    padding: 14px;
    border: 1px solid var(--qd-border);
    border-radius: var(--qd-radius);
    background: var(--qd-surface);
  }
  .publish-section-title {
    margin-bottom: 10px;
    color: var(--qd-text);
    font-size: 13px;
    font-weight: 600;
  }
  .publish-pricing-group {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
    width: 100%;
    .ant-radio-button-wrapper {
      height: 40px;
      line-height: 38px;
      padding: 0 14px;
      border: 1px solid var(--qd-border);
      border-radius: var(--qd-radius-md) !important;
      color: var(--qd-text-secondary);
      text-align: center;
      font-weight: 600;
      background: var(--qd-surface);
      box-shadow: none;
      &::before {
        display: none;
      }
      .anticon {
        margin-right: 6px;
      }
      &:hover {
        color: var(--qd-accent-text);
        border-color: var(--qd-accent);
      }
      &.ant-radio-button-wrapper-checked {
        color: var(--qd-on-primary);
        border-color: var(--qd-accent-fill);
        background: var(--qd-accent-fill);
        box-shadow: none;
      }
    }
  }
  .publish-price-box {
    margin-top: 12px;
  }
  .publish-price-input {
    width: 100%;
  }
  .publish-option-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
  }
  .publish-option-card {
    min-height: 112px;
    padding: 13px;
    border: 1px solid var(--qd-border);
    border-radius: var(--qd-radius);
    background: var(--qd-surface);
    transition: border-color 0.18s ease, background 0.18s ease, box-shadow 0.18s ease;
    &.active {
      border-color: var(--qd-accent);
      background: var(--primary-color-soft);
      box-shadow: var(--qd-focus-ring);
    }
  }
  .publish-option-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    margin-bottom: 8px;
    color: var(--qd-text);
    font-size: 13px;
    font-weight: 600;
  }
  .publish-hint {
    margin-top: 0;
    color: var(--qd-text-secondary);
    font-size: 12px;
    line-height: 1.55;
  }
  .publish-description-input {
    min-height: 104px;
    resize: vertical;
  }
  .publish-unpublish-row {
    display: flex;
    justify-content: flex-start;
  }
}

.ide-param-modal-wrap {
  .ant-modal-content {
    overflow: hidden;
    border-radius: var(--qd-radius);
  }
  .ant-modal-body {
    padding: 18px;
  }
  .ide-param-drawer {
    gap: 14px;
  }
  .ide-param-drawer__hero {
    border-radius: var(--qd-radius);
    align-items: center;
    .ant-tag {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
      height: 28px;
      line-height: 26px;
      margin: 0;
      padding: 0 10px;
      border-radius: var(--qd-radius-md);
      font-size: 12px;
      font-weight: 600;
    }
  }
  .ide-param-list {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 12px;
    max-height: ~"min(54vh, 520px)";
    overflow: auto;
    padding: 0 2px 2px;
  }
  .ide-param-item {
    min-width: 0;
  }
  .ide-param-item__head strong {
    max-width: 220px;
  }
  .ide-param-item__head .ant-tag {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    align-self: flex-start;
    flex-shrink: 0;
    min-width: 34px;
    height: 24px;
    line-height: 22px;
    margin: 0;
    padding: 0 8px;
    border-radius: var(--qd-radius-md);
    font-size: 11px;
    font-weight: 600;
  }
  .ide-param-drawer__footer {
    position: static;
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 10px 14px;
    margin: 4px 0 0;
    padding: 12px 0 0;
    background: transparent;
    border-top: 1px solid var(--qd-border);
  }
  .ide-param-drawer__secondary-actions {
    min-width: 0;
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 6px;
  }
  .ide-param-action-btn.ant-btn {
    height: 36px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    padding: 0 13px;
    border-radius: var(--qd-radius-md);
    font-family: var(--ide-font-ui);
    font-size: 12px;
    font-weight: 600;
    line-height: 1;
    letter-spacing: 0;
    box-shadow: none;
    white-space: nowrap;
    .anticon {
      margin: 0;
      font-size: 13px;
    }
    &.ide-param-action-btn--quiet {
      color: var(--qd-text-secondary);
      border-color: transparent;
      background: transparent;
      &:hover,
      &:focus {
        color: var(--qd-accent);
        border-color: color-mix(in srgb, var(--qd-accent) 28%, transparent);
        background: color-mix(in srgb, var(--qd-accent) 6%, transparent);
      }
    }
    &.ide-param-action-btn--secondary {
      color: var(--qd-text-secondary);
      border-color: var(--qd-border);
      background: var(--qd-surface);
      &:hover,
      &:focus {
        color: var(--qd-accent);
        border-color: var(--qd-accent);
      }
    }
    &.ide-param-action-btn--apply {
      min-width: 164px;
      padding: 0 20px;
      font-size: 13px;
      font-weight: 600;
      box-shadow: none;
    }
  }
}

@media (max-width: 860px) {
  .ide-param-modal-wrap {
    .ant-modal {
      max-width: calc(100vw - 24px);
    }
    .ide-param-list {
      grid-template-columns: 1fr;
      max-height: 56vh;
    }
    .ide-param-drawer__footer {
      align-items: stretch;
      flex-direction: column-reverse;
    }
    .ide-param-drawer__secondary-actions {
      display: flex;
    }
    .ide-param-drawer__secondary-actions .ide-param-action-btn.ant-btn {
      flex: 1 1 140px;
    }
    .ide-param-action-btn--apply.ant-btn {
      width: 100%;
    }
  }
}

/* ===== Watchlist dropdown ===== */
.ide-watchlist-dropdown {
  .ant-select-dropdown-menu-item {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 6px 12px;
    font-size: 13px;
  }
  .wl-opt-tag {
    display: inline-block;
    font-size: 11px;
    font-weight: 600;
    line-height: 18px;
    padding: 0 6px;
    border-radius: var(--qd-radius-sm);
    flex-shrink: 0;
    color: var(--qd-text-secondary);
    letter-spacing: 0.3px;
  }
  .wl-opt-symbol {
    font-weight: 600;
    font-size: 13px;
    color: var(--qd-text);
  }
  .wl-opt-name {
    color: var(--qd-text-muted);
    font-size: 11px;
    flex-shrink: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .ant-select-dropdown-menu-item-selected {
    background: var(--qd-surface-hover);
    .wl-opt-symbol { color: var(--qd-accent); }
  }
  .ant-select-dropdown-menu-item-active:not(.ant-select-dropdown-menu-item-selected) {
    background: var(--qd-surface-subtle);
  }
}
.ide-indicator-multiselect-dropdown {
  z-index: 10050 !important;
  .ant-dropdown-menu {
    padding: 0;
    border-radius: var(--qd-radius-md);
    overflow: hidden;
    box-shadow: var(--qd-shadow-raised);
  }
}
.ide-indicator-overlay {
  min-width: 260px;
  max-width: 420px;
  max-height: 320px;
  overflow: auto;
  padding: 8px 0;
  background: var(--qd-surface);
}
.ide-indicator-overlay-hint {
  padding: 0 12px 8px;
  font-size: 11px;
  color: var(--qd-text-muted);
  line-height: 1.4;
}
.indicator-ai-composer { margin: 0 12px 12px; }
.ide-indicator-search-wrap {
  padding: 0 8px 8px;

  ::v-deep .ant-input {
    height: 30px;
    border-radius: var(--qd-radius-md);
  }
}
.ide-indicator-market-entry {
  display: flex;
  width: calc(100% - 16px);
  height: 34px;
  align-items: center;
  justify-content: space-between;
  margin: 0 8px 8px;
  padding: 0 10px;
  border: 1px solid color-mix(in srgb, var(--qd-accent) 30%, transparent);
  border-radius: var(--qd-radius-md);
  outline: none;
  background: var(--qd-tint);
  color: var(--qd-accent);
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;

  span {
    display: inline-flex;
    align-items: center;
    gap: 7px;
  }

  &:hover,
  &:focus-visible {
    border-color: color-mix(in srgb, var(--qd-accent) 52%, transparent);
    background: var(--qd-tint);
  }
}
.ide-indicator-overlay-empty {
  padding: 12px;
  font-size: 12px;
  color: var(--qd-text-muted);
}
.ide-indicator-overlay-list {
  padding: 0 4px;
}
.ide-indicator-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  border-radius: var(--qd-radius-md);
  &:hover {
    background: var(--qd-surface-subtle);
  }
}
.ide-indicator-name {
  flex: 1;
  min-width: 0;
  font-size: 12px;
  cursor: pointer;
  color: var(--qd-text);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  &.active {
    color: var(--qd-accent);
    font-weight: 600;
  }
}
.ide-indicator-purchased-tag {
  margin-left: 0;
  font-size: 11px;
  line-height: 16px;
  padding: 0 4px;
  flex-shrink: 0;
}
</style>

<style lang="less">
.ide-add-source-row {
  display: flex;
  gap: 8px;
  margin-top: 12px;
}

.ide-exchange-product-hint {
  margin-top: 10px;
}

.ant-select-dropdown.ide-qt-select-dropdown {
  z-index: 10060 !important;
}
.ant-modal-wrap.profile-exchange-modal {
  z-index: 10070 !important;
}
.ant-select-dropdown.profile-exchange-select-dropdown,
.ant-select-dropdown.profile-exchange-select-dropdown-dark {
  z-index: 10080 !important;
}

.ide-chart-type-dropdown {
  min-width: 172px;
  .ant-dropdown-menu {
    padding: 6px;
    border-radius: var(--qd-radius-md);
  }
  .ant-dropdown-menu-item {
    min-height: 34px;
    display: flex;
    align-items: center;
    border-radius: var(--qd-radius-md);
    font-size: 12px;
  }
  .ant-dropdown-menu-item-selected {
    color: var(--qd-accent);
    background: color-mix(in srgb, var(--qd-accent) 12%, transparent);
  }
}
.ide-chart-type-menu-item {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}
.ide-preset-indicator-dropdown {
  min-width: 180px;
  .ant-dropdown-menu {
    padding: 6px;
    border-radius: var(--qd-radius-md);
  }
  .ant-dropdown-menu-item {
    min-height: 34px;
    display: flex;
    align-items: center;
    border-radius: var(--qd-radius-md);
    font-size: 12px;
  }
}

@supports selector(:has(*)) {
  .ant-layout-content:has(.indicator-ide),
  .ant-pro-basicLayout-content:has(.indicator-ide) {
    margin: 0 !important;
    padding: 0 !important;
  }
}
</style>
