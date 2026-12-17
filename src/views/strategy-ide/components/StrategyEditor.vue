<template>
  <div class="strategy-editor" :class="{ 'theme-dark': isDark }">
    <div v-if="$slots.toolbar" class="editor-top-toolbar">
      <slot name="toolbar"></slot>
    </div>
    <div
      class="editor-layout"
      :class="{
        'editor-layout--split': isSplitSideMode,
        'editor-layout--split-no-params': isSplitSideMode && !hasStrategyConfiguration
      }"
    >
      <div class="code-col">
        <div class="code-section" :class="{ 'code-section--first-run': firstRunEmpty && !hiddenSource }">
          <div class="section-header">
            <div class="section-title-wrap">
              <span class="section-title">
                <a-icon type="code" /> {{ $t('trading-assistant.editor.title') }}
              </span>
              <a-tag v-if="selectedTemplate" color="blue" class="current-template-tag">
                {{ getTemplateTitle(selectedTemplate) }}
              </a-tag>
              <a-tag v-else-if="isBlankScript && !hiddenSource && !(value || '').trim()" color="default" class="current-template-tag">
                {{ $t('trading-assistant.editor.blankTemplate') }}
              </a-tag>
            </div>
            <slot name="code-tools"></slot>
            <div class="section-actions">
              <span
                v-if="lastVerificationState"
                class="verification-status"
                :class="`verification-status--${lastVerificationState}`"
              >
                <a-icon :type="lastVerificationState === 'passed' ? 'check-circle' : 'exclamation-circle'" />
                {{ lastVerificationState === 'passed' ? $t('trading-assistant.editor.verifySuccess') : $t('trading-assistant.editor.verifyFailed') }}
              </span>
              <a-button
                type="link"
                size="small"
                @click="handleVerify"
                :title="$t('trading-assistant.editor.verify')"
                :aria-label="$t('trading-assistant.editor.verify')"
                :loading="verifying"
                :disabled="hiddenSource || readonly"
                class="verify-btn"
              >
                <a-icon type="check-circle" />
                <span class="verify-label">{{ $t('trading-assistant.editor.verify') }}</span>
              </a-button>
              <a
                class="developer-guide-link"
                :title="$t('dashboard.indicator.editor.guide')"
                :aria-label="$t('dashboard.indicator.editor.guide')"
                href="https://www.quantdinger.com/doc/trading/STRATEGY_DEV_GUIDE.html"
                target="_blank"
                rel="noopener noreferrer"
              >
                <a-icon type="book" />
                <span class="developer-guide-label">{{ $t('dashboard.indicator.editor.guide') }}</span>
              </a>
            </div>
          </div>
          <div v-if="hiddenSource" class="code-hidden-mask">
            <a-icon type="lock" />
            <strong>{{ hiddenTitle || $t('trading-assistant.editor.hiddenCodeTitle') }}</strong>
            <span>{{ hiddenDescription || $t('trading-assistant.editor.hiddenCodeDesc') }}</span>
          </div>
          <div v-else ref="editorContainer" class="code-editor-container"></div>
          <div v-if="firstRunEmpty && !hiddenSource" class="strategy-first-run">
            <div class="strategy-first-run__content" :class="{ 'strategy-first-run__content--without-market': !marketplaceEnabled }">
              <span class="strategy-first-run__eyebrow">
                <a-icon type="rocket" /> Strategy API V2
              </span>
              <h2>{{ $t('strategyIde.onboarding.title') }}</h2>
              <p>{{ $t('strategyIde.onboarding.description') }}</p>

              <div class="strategy-first-run__actions" :style="{ '--entry-columns': marketplaceEnabled ? 3 : 2 }">
                <button type="button" class="strategy-start-card strategy-start-card--primary" @click="openTemplatePicker">
                  <span class="strategy-start-card__icon"><a-icon type="appstore" /></span>
                  <span class="strategy-start-card__copy">
                    <strong>{{ $t('strategyIde.onboarding.templateTitle') }}</strong>
                    <small>{{ $t('strategyIde.onboarding.templateDescription') }}</small>
                  </span>
                  <a-icon type="arrow-right" class="strategy-start-card__arrow" />
                </button>
                <button type="button" class="strategy-start-card" @click="startWithAi">
                  <span class="strategy-start-card__icon"><a-icon type="robot" /></span>
                  <span class="strategy-start-card__copy">
                    <strong>{{ $t('strategyIde.onboarding.aiTitle') }}</strong>
                    <small>{{ $t('strategyIde.onboarding.aiDescription') }}</small>
                  </span>
                  <a-icon type="arrow-right" class="strategy-start-card__arrow" />
                </button>
                <router-link v-if="marketplaceEnabled" class="strategy-start-card" :to="{ path: '/indicator-community', query: { asset_type: 'script_template' } }">
                  <span class="strategy-start-card__icon"><a-icon type="shop" /></span>
                  <span class="strategy-start-card__copy">
                    <strong>{{ $t('strategyOnboarding.marketTitle') }}</strong>
                    <small>{{ $t('strategyOnboarding.marketDescription') }}</small>
                  </span>
                  <a-icon type="arrow-right" class="strategy-start-card__arrow" />
                </router-link>
              </div>

              <button type="button" class="strategy-first-run__blank" @click="startBlankStrategy">
                <a-icon type="code" />
                <span>
                  <strong>{{ $t('strategyIde.onboarding.blankTitle') }}</strong>
                  <small>{{ $t('strategyIde.onboarding.blankDescription') }}</small>
                </span>
              </button>

              <div class="strategy-first-run__workflow">
                <a-icon type="check-circle" />
                {{ $t('strategyIde.onboarding.workflowHint') }}
              </div>
            </div>
          </div>
        </div>
        <div v-if="!isSplitSideMode && $slots['ai-workspace']" class="strategy-ai-workspace-host">
          <slot name="ai-workspace"></slot>
        </div>
      </div>

      <div v-if="!isSplitSideMode || hasStrategyConfiguration" class="side-col">
        <div v-if="isSplitSideMode" class="side-tabs side-tabs--split">
          <div class="split-param-pane">
            <div class="params-panel">
              <div v-if="hasRuntimeControls && assetType === 'script'" class="runtime-setup">
                <div class="runtime-setup__head">
                  <div class="runtime-setup__copy">
                    <strong>{{ $t('strategyBuilder.setupTitle') }}</strong>
                  </div>
                  <span v-if="runtimeCapabilities.hasInstrument" class="runtime-market-badge">
                    <a-icon type="global" /> {{ runtimeMarketLabel }}
                  </span>
                </div>
                <div class="runtime-setup__grid">
                  <label v-if="runtimeCapabilities.hasInstrument" class="runtime-field runtime-field--wide">
                    <span class="runtime-field__label">
                      <span>{{ $t('strategyBuilder.symbol') }}</span>
                      <small v-if="runtimeWatchlistCount">
                        <a-icon type="star" theme="filled" />
                        {{ $t('universeManager.tabs.watchlist') }} {{ runtimeWatchlistCount }}
                      </small>
                    </span>
                    <a-select
                      show-search
                      option-label-prop="label"
                      :filter-option="filterRuntimeSymbolOption"
                      :value="runtimeSymbolValue"
                      :loading="runtimeSymbolLoading"
                      :placeholder="$t('strategyBuilder.symbolPlaceholder')"
                      :dropdown-class-name="isDark ? 'qd-ui watchlist-select-dropdown watchlist-select-dropdown--dark' : 'qd-ui watchlist-select-dropdown'"
                      @change="handleRuntimeSymbolChange"
                      @dropdownVisibleChange="handleRuntimeSymbolDropdown"
                    >
                      <a-select-option
                        v-for="option in runtimeSymbolOptions"
                        :key="option.value"
                        :value="option.value"
                        :label="option.symbol"
                        :title="[option.symbol, option.context_label].filter(Boolean).join(' · ')"
                      >
                        <span class="runtime-symbol-option">
                          <span class="runtime-symbol-market" :class="'runtime-symbol-market--' + String(option.market || '').toLowerCase()">
                            {{ runtimeOptionMarketLabel(option.market) }}
                          </span>
                          <strong>{{ option.symbol }}</strong>
                          <span class="runtime-symbol-context">{{ option.context_label }}</span>
                        </span>
                      </a-select-option>
                      <a-select-option key="__add__" value="__add__" class="runtime-symbol-add-option">
                        <span class="runtime-symbol-add-row">
                          <a-icon type="plus" />
                          <span>{{ $t('watchlistAssets.add') }}</span>
                        </span>
                      </a-select-option>
                    </a-select>
                  </label>
                  <label v-if="runtimeCapabilities.hasExchange" class="runtime-field runtime-field--wide">
                    <span>{{ $t('strategyBuilder.exchange') }}</span>
                    <a-select :value="runtimeConfig.exchange_id" @change="emitRuntimeChange('exchange_id', $event)">
                      <a-select-option v-for="option in runtimeExchangeOptions" :key="option.value" :value="option.value">
                        {{ option.label }}
                      </a-select-option>
                    </a-select>
                  </label>
                  <label
                    v-if="runtimeCapabilities.hasProduct"
                    class="runtime-field runtime-field--wide"
                  >
                    <span>{{ $t('strategyBuilder.product') }}</span>
                    <a-radio-group v-if="runtimeProductCanSwitch" class="runtime-product-switch" :value="runtimeConfig.market_type" button-style="solid" @change="emitRuntimeChange('market_type', $event.target.value)">
                      <a-radio-button value="spot">{{ $t('strategyBuilder.spot') }}</a-radio-button>
                      <a-radio-button value="swap">{{ $t('strategyBuilder.swap') }}</a-radio-button>
                    </a-radio-group>
                    <a-tag v-else class="runtime-product-fixed">
                      {{ runtimeConfig.market_type === 'swap' ? $t('strategyBuilder.swap') : $t('strategyBuilder.spot') }}
                    </a-tag>
                  </label>
                  <label v-if="runtimeCapabilities.hasTimeframe" class="runtime-field" :class="{ 'runtime-field--wide': !runtimeCapabilities.hasDirection }">
                    <span>{{ $t('strategyBuilder.timeframe') }}</span>
                    <a-select :value="runtimeConfig.timeframe" @change="emitRuntimeChange('timeframe', $event)">
                      <a-select-option v-for="timeframe in runtimeTimeframes" :key="timeframe" :value="timeframe">{{ timeframe }}</a-select-option>
                    </a-select>
                  </label>
                  <label v-if="runtimeCapabilities.hasDirection" class="runtime-field">
                    <span>{{ $t('strategyBuilder.direction') }}</span>
                    <a-select :value="runtimeConfig.trade_direction" @change="emitRuntimeChange('trade_direction', $event)">
                      <a-select-option value="long">{{ $t('strategyBuilder.long') }}</a-select-option>
                      <a-select-option value="short">{{ $t('strategyBuilder.short') }}</a-select-option>
                      <a-select-option value="both">{{ $t('strategyBuilder.both') }}</a-select-option>
                    </a-select>
                  </label>
                </div>
                <div v-if="runtimeCapabilities.hasProduct && runtimeConfig.market_category === 'Crypto' && runtimeConfig.market_type === 'spot'" class="runtime-setup__hint">
                  <a-icon type="info-circle" /> {{ $t('strategyBuilder.spotLongOnly') }}
                </div>
              </div>
              <div v-if="hasStrategyCode && activeParamTemplate" class="params-toolbar">
                <div class="params-toolbar__summary">
                  <div class="panel-intro__title">
                    <span>{{ activeParamTemplateTitle }}</span>
                    <a-tooltip v-if="activeParamTemplateDesc" :title="activeParamTemplateDesc">
                      <button type="button" class="params-description-trigger" :aria-label="activeParamTemplateDesc">
                        <a-icon type="exclamation-circle" />
                      </button>
                    </a-tooltip>
                    <span v-if="activeParamTemplate" class="runtime-market-badge params-count-tag">
                      <a-icon type="sliders" />
                      {{ (activeParamTemplate.params || []).length }} {{ $t('trading-assistant.editor.paramsTab') }}
                    </span>
                  </div>
                </div>
                <div v-if="activeParamTemplate" class="params-actions">
                  <a-button size="small" @click="resetTemplateParams">
                    {{ $t('trading-assistant.editor.resetTemplateParams') }}
                  </a-button>
                  <a-button
                    v-if="!hiddenSource"
                    size="small"
                    type="primary"
                    @click="applySelectedTemplateToCode"
                    :disabled="!templateDirty || readonly"
                  >
                    {{ $t('trading-assistant.editor.applyTemplateParams') }}
                  </a-button>
                  <a-tag v-else color="blue" class="params-live-tag">
                    {{ $t('trading-assistant.editor.hiddenParamsLive') }}
                  </a-tag>
                </div>
              </div>
              <template v-if="hasStrategyCode && activeParamTemplate">
                <div class="param-list">
                  <div v-for="param in activeParamTemplate.params" :key="param.name" class="param-item">
                    <div class="param-item__label-row">
                      <span class="param-item__label">{{ getParamLabel(param) }}</span>
                      <span class="param-item__type">{{ getParamTypeLabel(param.type) }}</span>
                    </div>
                    <div v-if="getParamDescription(param)" class="param-item__desc">{{ getParamDescription(param) }}</div>
                    <a-input-number
                      v-if="param.type === 'percent'"
                      :value="templateParamValues[param.name]"
                      :min="param.min"
                      :max="param.max"
                      :step="param.step || 1"
                      :precision="getParamPrecision(param)"
                      :formatter="formatPercentInput"
                      :parser="parsePercentInput"
                      style="width: 100%"
                      @change="handleNumericParamChange(param, $event)"
                    />
                    <a-input-number
                      v-else-if="param.type === 'number' || param.type === 'integer'"
                      :value="templateParamValues[param.name]"
                      :min="param.min"
                      :max="param.max"
                      :step="param.step || 1"
                      :precision="param.type === 'integer' ? 0 : getParamPrecision(param)"
                      style="width: 100%"
                      @change="handleNumericParamChange(param, $event)"
                    />
                    <a-select
                      v-else-if="param.type === 'select'"
                      :value="templateParamValues[param.name]"
                      style="width: 100%"
                      @change="handleSelectParamChange(param, $event)"
                    >
                      <a-select-option
                        v-for="option in (param.options || [])"
                        :key="option.value"
                        :value="option.value">
                        {{ getOptionLabel(param, option) }}
                      </a-select-option>
                    </a-select>
                    <div v-else-if="param.type === 'boolean'" class="param-item__switch">
                      <a-switch
                        :checked="!!templateParamValues[param.name]"
                        @change="handleBooleanParamChange(param, $event)"
                      />
                      <span>{{ templateParamValues[param.name] ? $t('common.yes') : $t('common.no') }}</span>
                    </div>
                    <a-input
                      v-else
                      :value="templateParamValues[param.name]"
                      @input="handleTextParamChange(param, $event.target.value)"
                    />
                  </div>
                </div>
              </template>
              <div v-else-if="!hasRuntimeControls" class="params-empty-guide">
                <a-empty :description="$t('trading-assistant.editor.paramsEmpty')" />
              </div>
            </div>
          </div>
        </div>
        <a-tabs
          v-else
          v-model="activeTab"
          size="small"
          class="side-tabs"
          :animated="false"
        >
          <a-tab-pane v-if="!isSplitSideMode" key="templates" :tab="$t('trading-assistant.editor.templateTab')" :force-render="true">
            <div class="panel-intro panel-intro--compact">
              <div class="panel-intro__title">{{ templatePickerTitle }}</div>
              <div class="panel-intro__desc">{{ templatePickerDescription }}</div>
            </div>

            <div
              class="blank-card"
              :class="{ active: isBlankScript }"
              @click="loadBlankTemplate"
            >
              <div class="blank-card__body">
                <div class="blank-card__title">{{ $t('trading-assistant.editor.blankTemplate') }}</div>
                <div class="blank-card__desc">{{ blankTemplateDescription }}</div>
              </div>
              <a-icon v-if="isBlankScript" type="check-circle" theme="filled" class="blank-card__check" />
            </div>

            <div class="template-section-label">
              {{ templateSectionTitle }}
            </div>

            <a-empty v-if="!visibleTemplates.length" class="template-empty" :description="$t('trading-assistant.editor.templateEmpty')" />
            <div v-else class="template-grid">
              <div
                v-for="tpl in visibleTemplates"
                :key="tpl.key"
                class="template-card"
                :class="[`template-card--${tpl.accent || 'blue'}`, { active: selectedTemplateKey === tpl.key, disabled: readonly }]"
                @click="loadTemplate(tpl.key, { focusParams: true, resetParams: true })"
              >
                <div class="template-card__head">
                  <span class="template-card__icon">
                    <a-icon :type="safeTemplateIcon(tpl)" />
                  </span>
                  <span class="template-card__name">{{ getTemplateTitle(tpl) }}</span>
                </div>
                <div class="template-card__desc">{{ getTemplateDesc(tpl) }}</div>
                <div class="template-card__meta">
                  <span>{{ (tpl.params || []).length }} {{ $t('trading-assistant.editor.paramsTab') }}</span>
                  <span>{{ $t('strategyV2.apiBadge') }}</span>
                  <span v-if="templateTaLibLabel(tpl)">{{ templateTaLibLabel(tpl) }}</span>
                </div>
                <div class="template-card__foot">
                  <span class="template-card__action">
                    {{ $t('trading-assistant.template.useTemplate') }}
                    <a-icon type="arrow-right" />
                  </span>
                </div>
              </div>
            </div>
          </a-tab-pane>

          <a-tab-pane key="params" :tab="$t('trading-assistant.editor.paramsTab')" :force-render="true">
            <div class="params-panel">
              <div class="panel-intro">
                <div class="panel-intro__title">
                  {{ activeParamTemplateTitle }}
                </div>
                <div class="panel-intro__desc">
                  {{ activeParamTemplateDesc }}
                </div>
              </div>
              <template v-if="activeParamTemplate">
                <div class="param-list">
                  <div v-for="param in activeParamTemplate.params" :key="param.name" class="param-item">
                    <div class="param-item__label-row">
                      <span class="param-item__label">{{ getParamLabel(param) }}</span>
                      <span class="param-item__type">{{ getParamTypeLabel(param.type) }}</span>
                    </div>
                    <div v-if="getParamDescription(param)" class="param-item__desc">{{ getParamDescription(param) }}</div>
                    <a-input-number
                      v-if="param.type === 'percent'"
                      :value="templateParamValues[param.name]"
                      :min="param.min"
                      :max="param.max"
                      :step="param.step || 1"
                      :precision="getParamPrecision(param)"
                      :formatter="formatPercentInput"
                      :parser="parsePercentInput"
                      style="width: 100%"
                      @change="handleNumericParamChange(param, $event)"
                    />
                    <a-input-number
                      v-else-if="param.type === 'number' || param.type === 'integer'"
                      :value="templateParamValues[param.name]"
                      :min="param.min"
                      :max="param.max"
                      :step="param.step || 1"
                      :precision="param.type === 'integer' ? 0 : getParamPrecision(param)"
                      style="width: 100%"
                      @change="handleNumericParamChange(param, $event)"
                    />
                    <a-select
                      v-else-if="param.type === 'select'"
                      :value="templateParamValues[param.name]"
                      style="width: 100%"
                      @change="handleSelectParamChange(param, $event)"
                    >
                      <a-select-option
                        v-for="option in (param.options || [])"
                        :key="option.value"
                        :value="option.value">
                        {{ getOptionLabel(param, option) }}
                      </a-select-option>
                    </a-select>
                    <div v-else-if="param.type === 'boolean'" class="param-item__switch">
                      <a-switch
                        :checked="!!templateParamValues[param.name]"
                        @change="handleBooleanParamChange(param, $event)"
                      />
                      <span>{{ templateParamValues[param.name] ? $t('common.yes') : $t('common.no') }}</span>
                    </div>
                    <a-input
                      v-else
                      :value="templateParamValues[param.name]"
                      @input="handleTextParamChange(param, $event.target.value)"
                    />
                  </div>
                </div>
                <div class="params-actions">
                  <a-button @click="resetTemplateParams">
                    {{ $t('trading-assistant.editor.resetTemplateParams') }}
                  </a-button>
                  <a-button
                    v-if="!hiddenSource"
                    type="primary"
                    @click="applySelectedTemplateToCode"
                    :disabled="!templateDirty || readonly"
                  >
                    {{ $t('trading-assistant.editor.applyTemplateParams') }}
                  </a-button>
                  <a-tag v-else color="blue" class="params-live-tag">
                    {{ $t('trading-assistant.editor.hiddenParamsLive') }}
                  </a-tag>
                </div>
              </template>
            </div>
            <div v-if="!activeParamTemplate" class="params-empty-guide">
              <a-empty :description="$t('trading-assistant.editor.paramsEmpty')" />
            </div>
          </a-tab-pane>

        </a-tabs>
      </div>
      <div
        v-if="isSplitSideMode && $slots['ai-workspace']"
        class="strategy-ai-workspace-host strategy-ai-workspace-host--primary"
      >
        <slot name="ai-workspace"></slot>
      </div>
    </div>
    <a-modal
      :visible="showTemplatePicker"
      :footer="null"
      :width="980"
      :destroy-on-close="false"
      :get-container="templateModalGetContainer"
      :wrap-class-name="isDark ? 'qd-ui script-template-picker script-template-picker--dark' : 'qd-ui script-template-picker'"
      @cancel="showTemplatePicker = false"
    >
      <div slot="title" class="template-modal-heading">
        <span class="template-modal-heading__icon"><a-icon type="appstore" /></span>
        <div class="template-modal-heading__copy">
          <strong>{{ templatePickerTitle }}</strong>
          <small>{{ templatePickerDescription }}</small>
        </div>
        <span class="template-modal-heading__count">{{ visibleTemplates.length + 1 }}</span>
      </div>

      <div class="template-grid template-grid--modal">
        <div
          class="template-card template-card--blank"
          :class="{ active: isBlankScript }"
          role="button"
          tabindex="0"
          @click="loadBlankTemplate"
          @keydown.enter="loadBlankTemplate"
          @keydown.space.prevent="loadBlankTemplate"
        >
          <div class="template-card__head">
            <span class="template-card__icon"><a-icon type="code" /></span>
            <span class="template-card__name">{{ $t('trading-assistant.editor.blankTemplate') }}</span>
            <a-icon v-if="isBlankScript" type="check-circle" theme="filled" class="template-card__check" />
          </div>
          <div class="template-card__desc">{{ blankTemplateDescription }}</div>
          <div class="template-card__meta">
            <span>{{ $t('strategyIde.onboarding.blankMeta') }}</span>
            <span>Strategy API V2</span>
          </div>
          <div class="template-card__foot">
            <span class="template-card__action">
              {{ $t('strategyIde.onboarding.useBlank') }}
              <a-icon type="arrow-right" />
            </span>
          </div>
        </div>
        <div
          v-for="tpl in visibleTemplates"
          :key="tpl.key"
          class="template-card"
          :data-testid="`strategy-template-${tpl.key}`"
          :class="[`template-card--${tpl.accent || 'blue'}`, { active: selectedTemplateKey === tpl.key, disabled: readonly }]"
          role="button"
          tabindex="0"
          @click="loadTemplate(tpl.key, { focusParams: true, resetParams: true })"
          @keydown.enter="loadTemplate(tpl.key, { focusParams: true, resetParams: true })"
          @keydown.space.prevent="loadTemplate(tpl.key, { focusParams: true, resetParams: true })"
        >
          <div class="template-card__head">
            <span class="template-card__icon">
              <a-icon :type="safeTemplateIcon(tpl)" />
            </span>
            <span class="template-card__name">{{ getTemplateTitle(tpl) }}</span>
            <a-icon v-if="selectedTemplateKey === tpl.key" type="check-circle" theme="filled" class="template-card__check" />
          </div>
          <div class="template-card__desc">{{ getTemplateDesc(tpl) }}</div>
          <div class="template-card__meta">
            <span>{{ (tpl.params || []).length }} {{ $t('trading-assistant.editor.paramsTab') }}</span>
            <span>{{ $t('strategyV2.apiBadge') }}</span>
            <span v-if="templateTaLibLabel(tpl)">{{ templateTaLibLabel(tpl) }}</span>
          </div>
          <div class="template-card__foot">
            <span class="template-card__action">
              {{ $t('trading-assistant.template.useTemplate') }}
              <a-icon type="arrow-right" />
            </span>
          </div>
        </div>
      </div>
    </a-modal>
  </div>
</template>

<script>
import { message } from 'ant-design-vue'
import request from '@/utils/request'
import CodeMirror from 'codemirror'
import 'codemirror/lib/codemirror.css'
import 'codemirror/mode/python/python'
import 'codemirror/theme/monokai.css'
import 'codemirror/theme/eclipse.css'
import 'codemirror/addon/edit/closebrackets'
import 'codemirror/addon/edit/matchbrackets'
import 'codemirror/addon/selection/active-line'
import {
  setScriptTemplateCatalog,
  getScriptTemplateByKey,
  buildTemplateCode,
  buildTemplateParamValues,
  extractScriptParamsFromCode,
  buildScriptCodeWithParamValues,
  applyStrategyRuntimeConfigToCode
} from './scriptTemplateCatalog'
import { getScriptTemplateList } from '@/api/strategy'
import {
  strategyParameterDescription,
  strategyParameterLabel,
  strategyParameterOptionLabel
} from '@/utils/strategyParameterPresentation'
import { ratioPercentInputFormatter, ratioPercentInputParser } from '@/utils/numberFormat'
import { applyCodeEditsToCodeMirror, setCodeMirrorValueWithHighlight } from '@/utils/codeEdits'

export default {
  name: 'StrategyEditor',
  props: {
    value: { type: String, default: '' },
    isDark: { type: Boolean, default: false },
    userId: { type: [Number, String], default: 1 },
    strategyId: { type: [Number, String], default: null },
    scriptSourceId: { type: [Number, String], default: null },
    assetType: { type: String, default: 'script' },
    visible: { type: Boolean, default: false },
    initialTemplateKey: { type: String, default: '' },
    initialParamSchema: { type: Object, default: () => ({}) },
    initialParamValues: { type: Object, default: () => ({}) },
    hiddenSource: { type: Boolean, default: false },
    hiddenTitle: { type: String, default: '' },
    hiddenDescription: { type: String, default: '' },
    readonly: { type: Boolean, default: false },
    consumeCopilotDraft: { type: Boolean, default: true },
    sideMode: { type: String, default: 'tabs' },
    runtimeConfig: { type: Object, default: () => ({}) },
    runtimeExchangeOptions: { type: Array, default: () => [] },
    runtimeSymbolOptions: { type: Array, default: () => [] },
    runtimeSymbolLoading: { type: Boolean, default: false },
    runtimeWatchlistCount: { type: Number, default: 0 },
    runtimeCapabilities: { type: Object, default: () => ({}) },
    runtimeAvailableMarketTypes: { type: Array, default: () => ['spot', 'swap'] },
    firstRunEmpty: { type: Boolean, default: false }
  },
  data () {
    return {
      activeTab: 'templates',
      lastVerificationState: '',
      showTemplatePicker: false,
      verifying: false,
      editor: null,
      templates: [],
      loadingTemplates: false,
      selectedTemplateKey: '',
      inferredParamTemplate: null,
      templateParamValues: {},
      templateDirty: false,
      runtimeTimeframes: ['1m', '5m', '15m', '30m', '1H', '4H', '1D', '1W'],
      refreshTimer: null,
      refreshTimers: []
    }
  },
  computed: {
    marketplaceEnabled () {
      return this.$store.state.features.config.marketplace_enabled !== false
    },
    isSplitSideMode () {
      return this.sideMode === 'split'
    },
    hasStrategyCode () {
      return this.hiddenSource || !!String(this.value || '').trim()
    },
    hasRuntimeControls () {
      return this.hasStrategyCode && !!this.runtimeCapabilities.hasControls
    },
    hasStrategyConfiguration () {
      return this.hasRuntimeControls || !!this.activeParamTemplate
    },
    runtimeProductCanSwitch () {
      return [...new Set((this.runtimeAvailableMarketTypes || []).map(value => String(value || '').toLowerCase()))]
        .filter(value => value === 'spot' || value === 'swap')
        .length > 1
    },
    runtimeSymbolValue () {
      const market = String(this.runtimeConfig.market_category || '')
      const symbol = String(this.runtimeConfig.symbol || '').toUpperCase()
      const assetId = Number(this.runtimeConfig.asset_id || 0)
      const exact = this.runtimeSymbolOptions.find(option => (
        String(option.market || '') === market &&
        (assetId > 0
          ? Number(option.asset_id || 0) === assetId
          : String(option.symbol || '').toUpperCase() === symbol)
      ))
      return exact ? exact.value : symbol
    },
    runtimeMarketLabel () {
      const market = String(this.runtimeConfig.market_category || '')
      const key = `dashboard.analysis.market.${market}`
      const translated = this.$t(key)
      return translated === key ? market : translated
    },
    visibleTemplates () {
      const expected = this.assetType === 'portfolio_strategy' ? 'portfolio_strategy' : 'script'
      return this.templates.filter(template => template.assetType === expected)
    },
    templatePickerTitle () {
      return this.$t(this.assetType === 'portfolio_strategy'
        ? 'trading-assistant.editor.portfolioTemplateIntroTitle'
        : 'trading-assistant.editor.ctaTemplateIntroTitle')
    },
    templatePickerDescription () {
      return this.$t(this.assetType === 'portfolio_strategy'
        ? 'trading-assistant.editor.portfolioTemplateIntroDesc'
        : 'trading-assistant.editor.ctaTemplateIntroDesc')
    },
    templateSectionTitle () {
      return this.$t(this.assetType === 'portfolio_strategy'
        ? 'trading-assistant.editor.portfolioTemplateSection'
        : 'trading-assistant.editor.ctaTemplateSection')
    },
    blankTemplateDescription () {
      return this.$t(this.assetType === 'portfolio_strategy'
        ? 'trading-assistant.editor.portfolioBlankTemplateDesc'
        : 'trading-assistant.editor.ctaBlankTemplateDesc')
    },
    selectedTemplate () {
      return getScriptTemplateByKey(this.selectedTemplateKey)
    },
    activeParamTemplate () {
      return this.selectedTemplate || this.inferredParamTemplate
    },
    activeParamTemplateTitle () {
      if (this.selectedTemplate) return this.getTemplateTitle(this.selectedTemplate)
      if (this.inferredParamTemplate) return this.inferredParamTemplate.title || this.$t('trading-assistant.editor.codeParamsTitle')
      return this.$t('trading-assistant.editor.codeParamsTitle')
    },
    activeParamTemplateDesc () {
      if (this.selectedTemplate) return this.getTemplateDesc(this.selectedTemplate)
      if (this.inferredParamTemplate) return this.inferredParamTemplate.desc || this.$t('trading-assistant.editor.codeParamsDesc')
      return this.$t('trading-assistant.editor.codeParamsDesc')
    },
    isBlankScript () {
      return !this.selectedTemplateKey
    }
  },
  mounted () {
    if (this.isSplitSideMode && this.activeTab === 'templates') {
      this.activeTab = 'params'
    }
    this.$nextTick(() => {
      if (!this.hiddenSource) {
        this.initEditor()
      }
      this.bootstrapTemplates()
      if (this.consumeCopilotDraft) {
        this.applyCopilotDraft()
      }
    })
    window.addEventListener('resize', this.scheduleEditorRefresh)
  },
  beforeDestroy () {
    window.removeEventListener('resize', this.scheduleEditorRefresh)
    this.clearRefreshTimers()
    this.destroyEditor()
  },
  watch: {
    value (newVal) {
      this.lastVerificationState = ''
      if (this.hiddenSource) return
      if (this.editor && this.editor.getValue() !== newVal) {
        this.editor.setValue(newVal || '')
        this.scheduleEditorRefresh()
      }
      if (!this.selectedTemplateKey) {
        this.refreshInferredParamsFromCode(newVal)
      }
    },
    isDark () {
      if (this.editor) {
        this.editor.setOption('theme', this.isDark ? 'monokai' : 'eclipse')
      }
      this.scheduleEditorRefresh()
    },
    readonly (value) {
      if (this.editor) {
        this.editor.setOption('readOnly', value ? 'nocursor' : false)
      }
    },
    hiddenSource (value) {
      if (value) {
        this.destroyEditor()
        this.applyExternalParamState()
      } else {
        this.$nextTick(() => {
          this.initEditor()
        })
      }
    },
    visible (val) {
      if (val) {
        this.$nextTick(() => {
          this.scheduleEditorRefresh()
          try {
            window.dispatchEvent(new Event('resize'))
          } catch (e) {}
        })
      }
    },
    initialTemplateKey (key) {
      if (this.hiddenSource) {
        this.applyExternalParamState()
        return
      }
      if (key && key !== this.selectedTemplateKey) {
        this.applyInitialTemplateKey(key, {
          preserveExistingCode: !!String(this.value || this.getCode() || '').trim()
        })
      } else if (!key) {
        this.selectedTemplateKey = ''
        this.refreshInferredParamsFromCode(this.getCode())
      }
    },
    initialParamSchema: {
      deep: true,
      handler () {
        if (this.hiddenSource) this.applyExternalParamState()
      }
    },
    initialParamValues: {
      deep: true,
      handler () {
        if (this.hiddenSource) this.applyExternalParamState()
      }
    },
    sideMode () {
      if (this.isSplitSideMode && this.activeTab === 'templates') {
        this.activeTab = 'params'
      }
      this.scheduleEditorRefresh()
    },
    assetType () {
      const selected = this.selectedTemplate
      if (selected && selected.assetType !== (this.assetType === 'portfolio_strategy' ? 'portfolio_strategy' : 'script')) {
        this.selectedTemplateKey = ''
        this.templateParamValues = {}
        this.templateDirty = false
      }
    }
  },
  methods: {
    async bootstrapTemplates () {
      await this.loadScriptTemplates()
      if (this._isDestroyed || this._isBeingDestroyed) return
      if (this.hiddenSource) {
        this.applyExternalParamState()
        return
      }
      if (this.initialTemplateKey) {
        this.applyInitialTemplateKey(this.initialTemplateKey, {
          preserveExistingCode: !!String(this.value || '').trim()
        })
      }
    },
    async loadScriptTemplates () {
      this.loadingTemplates = true
      try {
        const res = await getScriptTemplateList()
        const data = res && res.data
        const items = Array.isArray(data)
          ? data
          : ((data && data.items) || [])
        this.templates = [...setScriptTemplateCatalog(items)]
      } catch (e) {
        this.templates = [...setScriptTemplateCatalog([])]
      } finally {
        this.loadingTemplates = false
      }
    },
    templateModalGetContainer () {
      return this.$el || document.body
    },
    applyCopilotDraft () {
      if (this.hiddenSource) return
      let code = ''
      try {
        code = sessionStorage.getItem('qd_strategy_source') || ''
        if (code) sessionStorage.removeItem('qd_strategy_source')
      } catch (_) {}
      if (code) {
        this.activeTab = 'ai'
        this.setCode(code)
        this.templateDirty = true
      }
    },
    initEditor () {
      if (this.hiddenSource) return
      if (!this.$refs.editorContainer) return
      this.editor = CodeMirror(this.$refs.editorContainer, {
        value: String(this.value || ''),
        mode: 'python',
        theme: this.isDark ? 'monokai' : 'eclipse',
        lineNumbers: true,
        autoCloseBrackets: true,
        matchBrackets: true,
        styleActiveLine: true,
        tabSize: 4,
        indentUnit: 4,
        indentWithTabs: false,
        lineWrapping: false,
        readOnly: this.readonly ? 'nocursor' : false,
        fixedGutter: true,
        viewportMargin: Infinity,
        gutters: ['CodeMirror-linenumbers']
      })
      this.editor.on('change', () => {
        const code = this.editor.getValue()
        this.$emit('input', code)
        if (!this.selectedTemplateKey) {
          this.refreshInferredParamsFromCode(code, { preserveValues: true })
        }
      })
      this.refreshInferredParamsFromCode(this.editor.getValue())
      this.scheduleEditorRefresh()
    },

    destroyEditor () {
      if (!this.editor) return
      if (typeof this.editor.toTextArea === 'function') {
        this.editor.toTextArea()
      }
      this.editor = null
    },

    refreshEditorLayout () {
      if (!this.editor) return
      this.editor.refresh()
      const scroller = this.editor.getScrollerElement && this.editor.getScrollerElement()
      if (scroller && scroller.scrollLeft !== 0) {
        scroller.scrollLeft = 0
      }
    },

    clearRefreshTimers () {
      if (this.refreshTimer) {
        clearTimeout(this.refreshTimer)
        this.refreshTimer = null
      }
      this.refreshTimers.forEach((id) => clearTimeout(id))
      this.refreshTimers = []
    },

    scheduleEditorRefresh () {
      this.clearRefreshTimers()
      ;[0, 60, 280].forEach((delay) => {
        const timerId = setTimeout(() => this.refreshEditorLayout(), delay)
        this.refreshTimers.push(timerId)
      })
    },

    applyInitialTemplateKey (key, { preserveExistingCode = true } = {}) {
      const template = getScriptTemplateByKey(key)
      if (template) {
        if (preserveExistingCode && String(this.value || this.getCode() || '').trim()) {
          this.selectedTemplateKey = key
          this.inferredParamTemplate = null
          this.templateParamValues = buildTemplateParamValues(template, this.initialParamValues)
          this.templateDirty = false
          this.activeTab = 'params'
          return
        }
        this.loadTemplate(key, { focusParams: true, resetParams: true })
        return
      }
      const hasExistingCode = !!(this.value && String(this.value).trim())
      if (!hasExistingCode) {
        this.loadBlankTemplate({ silent: true })
        return
      }
      this.selectedTemplateKey = ''
      this.refreshInferredParamsFromCode(this.value || this.getCode(), { preserveValues: false })
      this.templateDirty = false
    },

    buildSchemaTemplateFromProps () {
      const schema = this.initialParamSchema && typeof this.initialParamSchema === 'object'
        ? this.initialParamSchema
        : {}
      const params = Array.isArray(schema.params) ? schema.params : []
      if (!params.length) return null
      return {
        key: '__hidden_source_params__',
        title: this.$t('trading-assistant.editor.hiddenParamsTitle'),
        desc: this.$t('trading-assistant.editor.hiddenParamsDesc'),
        params: params.filter(item => item && item.name)
      }
    },

    applyExternalParamState () {
      const values = this.initialParamValues && typeof this.initialParamValues === 'object'
        ? this.initialParamValues
        : {}
      const schemaTemplate = this.buildSchemaTemplateFromProps()
      const template = !schemaTemplate && this.initialTemplateKey ? getScriptTemplateByKey(this.initialTemplateKey) : null
      if (schemaTemplate) {
        this.selectedTemplateKey = ''
        this.inferredParamTemplate = schemaTemplate
        this.templateParamValues = buildTemplateParamValues(schemaTemplate, values)
      } else if (template) {
        this.selectedTemplateKey = this.initialTemplateKey
        this.inferredParamTemplate = null
        this.templateParamValues = buildTemplateParamValues(template, values)
      } else {
        this.selectedTemplateKey = ''
        this.inferredParamTemplate = null
        this.templateParamValues = {}
      }
      this.templateDirty = false
      this.activeTab = 'params'
    },

    emitTemplateParams () {
      const paramSchema = this.activeParamTemplate && Array.isArray(this.activeParamTemplate.params)
        ? { params: this.activeParamTemplate.params }
        : (this.initialParamSchema || {})
      this.$emit('template-change', {
        key: this.selectedTemplate ? this.selectedTemplateKey : (this.initialTemplateKey || ''),
        params: { ...this.templateParamValues },
        param_schema: paramSchema
      })
    },

    loadBlankTemplate ({ silent = false } = {}) {
      if (this.hiddenSource) return
      this.selectedTemplateKey = ''
      this.inferredParamTemplate = null
      this.templateParamValues = {}
      this.templateDirty = false
      this.setCode('')
      this.$emit('template-change', { key: '', params: {} })
      this.$emit('starter-selected', 'blank')
      this.activeTab = this.isSplitSideMode ? 'params' : 'templates'
      this.showTemplatePicker = false
      if (!silent) {
        this.scheduleEditorRefresh()
      }
    },

    openTemplatePicker () {
      if (this.readonly || this.hiddenSource) return
      this.showTemplatePicker = true
    },

    startWithAi () {
      this.$emit('start-ai')
    },

    startBlankStrategy () {
      this.$emit('starter-selected', 'blank')
      this.scheduleEditorRefresh()
    },

    openTemplateEntry () {
      if (this.isSplitSideMode) {
        this.openTemplatePicker()
        return
      }
      this.activeTab = 'templates'
    },

    loadTemplate (key, { focusParams = false, resetParams = true } = {}) {
      if (this.readonly || this.hiddenSource) return
      const template = getScriptTemplateByKey(key)
      if (!template) return
      this.selectedTemplateKey = key
      this.inferredParamTemplate = null
      if (resetParams || !this.templateParamValues || Object.keys(this.templateParamValues).length === 0) {
        this.templateParamValues = buildTemplateParamValues(template)
      }
      this.templateDirty = true
      this.applySelectedTemplateToCode({ silent: true })
      this.$emit('starter-selected', 'template')
      if (focusParams) {
        this.activeTab = 'params'
      }
      this.showTemplatePicker = false
      this.scheduleEditorRefresh()
    },

    getCode () {
      return this.editor ? this.editor.getValue() : this.value
    },

    setCode (code) {
      if (this.readonly || this.hiddenSource) return
      const nextCode = String(code || '')
      this.$emit('input', nextCode)
      if (this.editor) {
        if (this.editor.getValue() !== nextCode) {
          this.editor.setValue(nextCode)
        }
      }
      this.scheduleEditorRefresh()
    },

    applyCodeEdits (operations) {
      if (this.readonly || this.hiddenSource || !this.editor) return null
      const nextCode = applyCodeEditsToCodeMirror(this.editor, operations)
      this.$emit('input', nextCode)
      this.scheduleEditorRefresh()
      return nextCode
    },

    setCodeWithHighlight (code) {
      if (this.readonly || this.hiddenSource || !this.editor) return null
      const nextCode = setCodeMirrorValueWithHighlight(this.editor, code)
      this.$emit('input', nextCode)
      this.scheduleEditorRefresh()
      return nextCode
    },

    applySelectedTemplateToCode ({ silent = false } = {}) {
      if (this.hiddenSource) {
        this.templateDirty = false
        this.emitTemplateParams()
        return
      }
      if (this.readonly) return
      const template = this.activeParamTemplate
      if (!template) return
      const parameterizedCode = this.selectedTemplate
        ? buildTemplateCode(this.selectedTemplate, this.templateParamValues)
        : buildScriptCodeWithParamValues(this.getCode(), template.params, this.templateParamValues)
      const code = this.assetType === 'script'
        ? applyStrategyRuntimeConfigToCode(parameterizedCode, this.runtimeConfig)
        : parameterizedCode
      this.setCode(code)
      this.templateDirty = false
      this.$emit('template-change', {
        key: this.selectedTemplate ? this.selectedTemplateKey : '',
        params: { ...this.templateParamValues }
      })
      if (!silent) {
        message.success(this.$t('trading-assistant.editor.templateApplied'))
      }
    },

    resetTemplateParams () {
      const template = this.activeParamTemplate
      if (!template) return
      this.templateParamValues = buildTemplateParamValues(template)
      this.templateDirty = true
      if (this.hiddenSource) {
        this.templateDirty = false
        this.emitTemplateParams()
        return
      }
      this.applySelectedTemplateToCode({ silent: false })
    },

    refreshInferredParamsFromCode (code, { preserveValues = true } = {}) {
      if (this.selectedTemplateKey) return
      const inferred = extractScriptParamsFromCode(code)
      if (!inferred) {
        this.inferredParamTemplate = null
        this.templateParamValues = {}
        this.$emit('template-change', { key: '', params: {}, param_schema: { params: [] } })
        return
      }
      const nextValues = buildTemplateParamValues(inferred)
      if (preserveValues && this.templateParamValues) {
        Object.keys(nextValues).forEach((key) => {
          if (Object.prototype.hasOwnProperty.call(this.templateParamValues, key)) {
            nextValues[key] = this.templateParamValues[key]
          }
        })
      }
      this.inferredParamTemplate = inferred
      this.templateParamValues = nextValues
      this.$emit('template-change', {
        key: '',
        params: { ...nextValues },
        param_schema: { params: inferred.params.map(item => ({ ...item })) }
      })
      this.activeTab = 'params'
    },

    getParamLabel (param) {
      return strategyParameterLabel(param, key => this.$t(key))
    },

    getParamDescription (param) {
      return strategyParameterDescription(param, key => this.$t(key), this.$i18n && this.$i18n.locale)
    },

    getParamTypeLabel (type) {
      return this.$t(`trading-assistant.editor.paramType.${type}`)
    },

    formatPercentInput (value) {
      return ratioPercentInputFormatter(value)
    },

    parsePercentInput (value) {
      return ratioPercentInputParser(value)
    },

    getOptionLabel (param, option) {
      return strategyParameterOptionLabel(param, option, key => this.$t(key))
    },

    emitRuntimeChange (field, value) {
      this.$emit('runtime-change', { field, value })
    },

    handleRuntimeSymbolDropdown (visible) {
      if (visible) this.$emit('runtime-symbol-open')
    },

    filterRuntimeSymbolOption (input, option) {
      const props = option && option.componentOptions && option.componentOptions.propsData
      const query = String(input || '').trim().toLowerCase()
      if (!query) return true
      return [props && props.label, props && props.title, props && props.value]
        .filter(Boolean)
        .some(value => String(value).toLowerCase().includes(query))
    },

    runtimeOptionMarketLabel (market) {
      const value = String(market || '')
      const key = `dashboard.analysis.market.${value}`
      const translated = this.$t(key)
      return translated === key ? value : translated
    },

    handleRuntimeSymbolChange (value) {
      if (value === '__add__') {
        this.$emit('runtime-symbol-add')
        return
      }
      this.$emit('runtime-symbol-change', value)
    },

    safeTemplateIcon (template) {
      const byKey = {
        classic_ema_atr_trend: 'line-chart',
        donchian_breakout_pyramid: 'rise',
        bollinger_reversion_basket: 'stock',
        range_grid_basket: 'table',
        dca_accumulator: 'dollar',
        sequential_martingale: 'branches',
        layered_martingale_basket: 'branches',
        keltner_retest_breakout: 'area-chart',
        ema_trend_pullback: 'line-chart',
        donchian_breakout: 'rise',
        atr_channel_breakout: 'area-chart',
        rsi_mean_reversion: 'sync',
        macd_momentum: 'swap',
        bollinger_reversion: 'stock',
        turtle_breakout_lite: 'flag',
        volatility_stop_trend: 'safety'
      }
      const supported = new Set([
        'appstore', 'line-chart', 'rise', 'stock', 'table', 'dollar',
        'branches', 'area-chart', 'bar-chart', 'dot-chart', 'fund',
        'sync', 'swap', 'flag', 'safety'
      ])
      const keyIcon = byKey[template && template.key]
      const rawIcon = String((template && template.icon) || '').trim()
      return keyIcon || (supported.has(rawIcon) ? rawIcon : 'appstore')
    },

    getTemplateTitle (template) {
      if (!template) return ''
      if (template.titleI18nKey) {
        const named = this.$t(template.titleI18nKey)
        if (named !== template.titleI18nKey) return named
      }
      const key = `trading-assistant.template.${template.key}`
      const translated = this.$t(key)
      return translated === key ? (template.title || template.key) : translated
    },

    getTemplateDesc (template) {
      if (!template) return ''
      if (template.descriptionI18nKey) {
        const described = this.$t(template.descriptionI18nKey)
        if (described !== template.descriptionI18nKey) return described
      }
      const key = `trading-assistant.template.${template.key}Desc`
      const translated = this.$t(key)
      return translated === key ? (template.desc || '') : translated
    },

    templateTaLibLabel (template) {
      const metadata = (template && template.metadata) || {}
      const version = String(metadata.taLibVersion || metadata.ta_lib_version || '').trim()
      return version ? this.$t('strategyV2.taLibBadge', { version }) : ''
    },

    getParamPrecision (param) {
      if (param.type === 'integer') return 0
      if (param.type === 'percent') return undefined
      const step = param.step
      if (!step || Number.isInteger(step)) return 0
      const stepText = String(step)
      const parts = stepText.split('.')
      return parts[1] ? parts[1].length : 0
    },

    handleNumericParamChange (param, value) {
      const normalized = value === '' || value === null || value === undefined
        ? param.default
        : (param.type === 'integer' ? parseInt(value, 10) : Number(value))
      this.$set(this.templateParamValues, param.name, normalized)
      this.templateDirty = true
      if (this.hiddenSource) this.emitTemplateParams()
    },

    handleSelectParamChange (param, value) {
      this.$set(this.templateParamValues, param.name, value)
      this.templateDirty = true
      if (this.hiddenSource) this.emitTemplateParams()
    },

    handleBooleanParamChange (param, value) {
      this.$set(this.templateParamValues, param.name, !!value)
      this.templateDirty = true
      if (this.hiddenSource) this.emitTemplateParams()
    },

    handleTextParamChange (param, value) {
      this.$set(this.templateParamValues, param.name, value)
      this.templateDirty = true
      if (this.hiddenSource) this.emitTemplateParams()
    },

    async handleVerify () {
      if (this.readonly || this.hiddenSource || this.verifying) return
      const code = this.getCode()
      if (!String(code || '').trim()) {
        this.lastVerificationState = 'failed'
        message.warning(this.$t('strategyIde.codeRequired'))
        return
      }
      this.verifying = true
      try {
        const res = await request({
          url: '/api/strategies/verify',
          method: 'post',
          data: { code }
        })
        if (code !== this.getCode()) return
        if (res && res.code === 1 && res.data && res.data.valid) {
          this.lastVerificationState = 'passed'
          message.success(this.$t('trading-assistant.editor.verifySuccess'))
          this.$emit('verified', res.data)
        } else {
          this.lastVerificationState = 'failed'
          message.error((res && res.data && res.data.error) || (res && res.msg) || this.$t('trading-assistant.editor.verifyFailed'))
        }
      } catch (e) {
        if (code !== this.getCode()) return
        this.lastVerificationState = 'failed'
        message.error(this.$t('trading-assistant.editor.verifyFailed') + ': ' + (e.message || ''))
      } finally {
        this.verifying = false
      }
    }
  }
}
</script>

<style lang="less" scoped>
.strategy-editor {
  width: 100%;
  min-width: 0;
  overflow: visible;
}

.editor-layout {
  min-height: 450px;
  display: flex;
  align-items: stretch;
  gap: 16px;
  min-width: 0;
}

.editor-layout--split {
  grid-template-columns: minmax(280px, 18%) minmax(520px, 1fr) minmax(340px, 29%);
  grid-template-rows: minmax(0, 1fr);
  display: grid;
  gap: 0;
  height: 100%;
}

.editor-layout--split.editor-layout--split-no-params {
  grid-template-columns: minmax(520px, 1fr) minmax(340px, 29%);
}

.editor-layout--split-no-params .code-col {
  grid-column-start: 1;
  grid-column-end: 2;
}

.editor-layout--split-no-params .strategy-ai-workspace-host--primary {
  grid-column-start: 2;
  grid-column-end: 3;
}

.editor-top-toolbar {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  min-width: 0;
  margin-bottom: 0;
}

.code-col {
  display: flex;
  flex-direction: column;
  flex: 1 1 62%;
  min-height: 0;
  min-width: 0;
}

.strategy-ai-workspace-host {
  flex: 0 0 auto;
  min-height: 0;
  margin-top: 10px;
}

.strategy-ai-workspace-host--primary {
  grid-column-start: 3;
  grid-column-end: 4;
  grid-row-start: 1;
  grid-row-end: 2;
  height: 100%;
  margin-top: 0;
  min-width: 0;
}

.editor-layout--split .code-col {
  grid-column-start: 2;
  grid-column-end: 3;
  grid-row-start: 1;
  grid-row-end: 2;
  width: 100%;
  flex: none;
  height: 100%;
}

.side-col {
  display: flex;
  flex-direction: column;
  flex: 0 0 38%;
  min-width: 260px;
  max-width: 380px;
}

.editor-layout--split .side-col {
  grid-column-start: 1;
  grid-column-end: 2;
  grid-row-start: 1;
  grid-row-end: 2;
  width: 100%;
  flex: none;
  height: 100%;
  min-width: 0;
  max-width: none;
}

@media (max-width: 768px) {
  .editor-layout {
    flex-direction: column;
  }

  .editor-layout--split {
    grid-template-columns: 1fr;
    grid-template-rows: minmax(280px, auto) minmax(420px, auto) minmax(320px, auto);
    display: grid;
    height: auto;
  }

  .editor-layout--split.editor-layout--split-no-params {
    grid-template-columns: 1fr;
    grid-template-rows: minmax(420px, auto) minmax(320px, auto);
  }

  .strategy-ai-workspace-host--primary,
  .editor-layout--split .code-col,
  .editor-layout--split .side-col {
    grid-column-start: 1;
    grid-column-end: 2;
    grid-row-start: auto;
    grid-row-end: auto;
    height: auto;
  }

  .code-col,
  .side-col {
    flex: 1 1 auto;
    max-width: none;
    min-width: 0;
  }

  .side-tabs--split,
  .editor-layout--split .code-section {
    border-right: 0;
    border-bottom: 1px solid var(--qd-border);
  }
}

.code-section {
  position: relative;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius-md);
  overflow: hidden;
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.code-section--first-run {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  grid-template-columns: minmax(0, 1fr);

  .code-editor-container, .strategy-first-run { grid-area: 2 / 1; }
}

.strategy-first-run {
  position: relative;
  z-index: 4;
  display: flex;
  align-items: flex-start;
  justify-content: center;
  padding: clamp(56px, 18vh, 240px) clamp(24px, 4vw, 56px) 40px;
  overflow-y: auto;
  background: var(--qd-surface-subtle);
}

.strategy-first-run__content {
  width: 100%;
  max-width: 960px;
  text-align: center;

  &--without-market {
    max-width: 760px;
  }

  h2 {
    margin: 16px 0 10px;
    color: var(--qd-text);
    font-size: clamp(22px, 2vw, 26px);
    font-weight: 600;
    line-height: 1.4;
  }

  > p {
    max-width: 600px;
    margin: 0 auto;
    color: var(--qd-text-secondary);
    font-size: 14px;
    line-height: 1.7;
  }
}

.strategy-first-run__eyebrow {
  display: inline-flex;
  min-height: 28px;
  align-items: center;
  gap: 7px;
  padding: 0 10px;
  border: 0;
  border-radius: var(--qd-radius-md);
  color: var(--qd-accent);
  background: var(--qd-tint);
  font-size: 12px;
  font-weight: 500;
  letter-spacing: 0.02em;
}

.strategy-first-run__actions {
  display: grid;
  grid-template-columns: repeat(var(--entry-columns, 2), minmax(0, 1fr));
  gap: 16px;
  margin-top: 28px;
}

.strategy-start-card {
  display: grid;
  grid-template-columns: 38px minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  min-height: 104px;
  padding: 20px;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius);
  color: var(--qd-text-secondary);
  background: var(--qd-surface);
  cursor: pointer;
  text-align: left;
  font-family: inherit;
  transition: border-color 0.16s ease, background-color 0.16s ease;

  &:hover,
  &:focus-visible {
    border-color: var(--qd-outline);
    background: var(--qd-tint);
  }

  &:focus-visible {
    outline: 2px solid var(--qd-accent);
    outline-offset: 3px;
  }

  &--primary {
    border-color: var(--qd-outline);
    background: var(--qd-tint);
  }
}

.strategy-start-card__icon {
  display: inline-flex;
  width: 38px;
  height: 38px;
  align-items: center;
  justify-content: center;
  border-radius: var(--qd-radius);
  color: var(--qd-accent);
  background: color-mix(in srgb, var(--qd-accent) 11%, transparent);
  font-size: 17px;
}

.strategy-start-card__copy {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 6px;

  strong {
    color: var(--qd-text);
    font-size: 14px;
    font-weight: 600;
    line-height: 1.4;
  }

  small {
    color: var(--qd-text-secondary);
    font-size: 12px;
    line-height: 1.6;
  }
}

.strategy-start-card__arrow {
  color: var(--qd-text-muted);
  font-size: 12px;
}

.strategy-first-run__blank {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  margin-top: 20px;
  padding: 8px 12px;
  border: 0;
  border-radius: var(--qd-radius-md);
  color: var(--qd-text-secondary);
  background: transparent;
  font-family: inherit;
  cursor: pointer;
  text-align: left;

  &:hover,
  &:focus-visible {
    color: var(--qd-accent);
    background: color-mix(in srgb, var(--qd-accent) 6%, transparent);
  }

  &:focus-visible {
    outline: 2px solid var(--qd-accent);
    outline-offset: 2px;
  }

  > span {
    display: flex;
    align-items: baseline;
    flex-wrap: wrap;
    column-gap: 10px;
    row-gap: 2px;
  }

  strong {
    font-size: 13px;
    font-weight: 500;
  }

  small {
    color: var(--qd-text-muted);
    font-size: 12px;
  }
}

.strategy-first-run__workflow {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  margin-top: 12px;
  color: var(--qd-text-muted);
  font-size: 12px;

  .anticon {
    color: inherit;
  }
}

.editor-layout--split .code-section {
  border: 0;
  border-right: 1px solid var(--qd-border);
  border-radius: 0;
}

.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 12px;
  background: var(--qd-surface-subtle);
  border-bottom: 1px solid var(--qd-border);
}

.section-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  min-width: 0;
}

.section-title-wrap {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.section-title {
  font-weight: 600;
  font-size: 14px;

  .anticon {
    margin-right: 6px;
  }
}

.current-template-tag {
  margin-right: 0;
}

.verify-btn {
  color: var(--qd-accent-text);
  font-weight: 600;
}

.developer-guide-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 24px;
  padding: 0 4px;
  color: var(--qd-accent-text);
  font-size: 14px;
  font-weight: 600;
  line-height: 1.5;
  white-space: nowrap;

  &:hover,
  &:focus {
    color: var(--qd-accent-text);
  }
}

.verification-status {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 8px;
  border: 1px solid transparent;
  border-radius: 999px;
  font-size: 11px;
  line-height: 20px;
}

.verification-status--passed {
  border-color: color-mix(in srgb, var(--qd-gain) 35%, var(--qd-border));
  color: var(--qd-gain);
  background: var(--qd-surface-subtle);
}

.verification-status--failed {
  border-color: color-mix(in srgb, var(--qd-loss) 35%, var(--qd-border));
  color: var(--qd-loss);
  background: var(--qd-surface-subtle);
}

.code-editor-container {
  flex: 1;
  min-height: 420px;
  min-width: 0;
  width: 100%;
  display: flex;
  flex-direction: column;
  overflow: hidden;

  ::v-deep .CodeMirror {
    flex: 1;
    height: 100%;
    font-family: 'Courier New', Consolas, 'Liberation Mono', Menlo, monospace;
    font-size: 13px;
    line-height: 1.6;
    background: var(--qd-surface);
  }

  ::v-deep .CodeMirror-scroll {
    min-height: 100%;
    overflow-x: auto !important;
    overflow-y: auto !important;
  }

  ::v-deep .CodeMirror-gutters {
    flex-shrink: 0;
    border-right: 1px solid var(--qd-border);
    background: var(--qd-surface-subtle);
  }

  ::v-deep .CodeMirror-linenumber {
    min-width: 2ch;
    padding: 0 8px 0 4px;
    text-align: right;
    color: var(--qd-text-muted);
    font-size: 12px;
  }

  ::v-deep .CodeMirror-lines {
    padding-top: 12px;
    padding-bottom: 12px;
  }

  ::v-deep .CodeMirror pre.CodeMirror-line,
  ::v-deep .CodeMirror pre.CodeMirror-line-like {
    padding: 0 12px;
  }

  ::v-deep .CodeMirror-cursor {
    border-left: 2px solid var(--qd-accent);
  }

  ::v-deep .CodeMirror-linebackground.ai-code-edit-line {
    background: var(--qd-tint);
    background: color-mix(in srgb, var(--qd-accent) 18%, transparent);
    animation: strategy-ai-code-edit-highlight 8s ease-out forwards;
  }

  ::v-deep .ai-code-edit-wrap {
    box-shadow: inset 3px 0 0 var(--qd-accent);
  }
}

@keyframes strategy-ai-code-edit-highlight {
  0%, 72% { opacity: 1; }
  100% { opacity: 0; }
}

.code-hidden-mask {
  flex: 1;
  min-height: 420px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: flex-start;
  gap: 10px;
  padding: clamp(120px, 22vh, 210px) 32px 48px;
  text-align: center;
  color: var(--qd-text-muted);
  background:
    transparent;
  border-top: 1px solid var(--qd-border);

  .anticon {
    width: 48px;
    height: 48px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    border-radius: 50%;
    color: var(--qd-accent);
    background: var(--qd-gain-soft);
    border: 1px solid color-mix(in srgb, var(--qd-gain) 35%, var(--qd-border));
    font-size: 22px;
  }

  strong {
    color: var(--qd-text);
    font-size: 16px;
  }

  span {
    max-width: 360px;
    font-size: 13px;
    line-height: 1.7;
  }
}

.side-tabs {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius-md);
  overflow: hidden;

  ::v-deep .ant-tabs-bar {
    margin-bottom: 0;
    flex-shrink: 0;
    padding: 0 12px;
    background: var(--qd-surface-subtle);
    border-bottom: 1px solid var(--qd-border);
  }

  ::v-deep .ant-tabs-content {
    flex: 1 1 auto;
    min-height: 280px;
    overflow-x: hidden;
    overflow-y: auto;
    padding: 12px;
  }
}

.side-tabs--split {
  border: 0;
  border-right: 1px solid var(--qd-border);
  border-radius: 0;
  background: var(--qd-surface);

  ::v-deep .ant-tabs-content {
    min-height: 0;
    padding: 0;
  }

  ::v-deep .ant-tabs-tabpane-active {
    height: 100%;
  }

  .split-param-pane {
    flex: 1 1 auto;
    min-height: 0;
    display: flex;
    flex-direction: column;
    padding: 0;
    overflow: hidden;
    border: 0;
    border-radius: 0;
    background: var(--qd-surface);
  }

  .params-panel {
    height: 100%;
    min-height: 0;
    display: flex;
    flex-direction: column;
  }

  .params-toolbar {
    flex: 0 0 auto;
    display: flex;
    align-items: stretch;
    flex-direction: column;
    gap: 10px;
    padding: 12px;
    border-bottom: 1px solid var(--qd-border);
    background: var(--qd-surface-subtle);
  }

  .params-toolbar__summary {
    min-width: 0;
  }

  .params-toolbar .panel-intro__title {
    font-size: 13px;
  }

  .params-toolbar .panel-intro__desc {
    margin-top: 4px;
    font-size: 11px;
    line-height: 1.55;
  }

  .param-list {
    flex: 1 1 auto;
    min-height: 0;
    display: flex;
    flex-direction: column;
    align-content: start;
    overflow-y: auto;
    gap: 0;
    padding: 0 12px 12px;
  }

  .param-item {
    flex: 0 0 auto;
    min-width: 0;
    padding: 12px 0;
    border: 0;
    border-bottom: 1px solid var(--qd-border);
    border-radius: 0;
    background: transparent;
  }

  .params-empty-guide {
    flex: 1 1 auto;
    min-height: 0;
    padding: 24px 12px;
    align-items: center;
  }

  .params-actions {
    flex: 0 0 auto;
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    align-items: stretch;
    margin: 0;
    padding: 0;
    border-top: 0;
    border-left: 0;
    background: transparent;
    box-shadow: none;
  }

  .params-actions .ant-btn {
    width: 100%;
    padding-right: 8px;
    padding-left: 8px;
  }
}

.params-toolbar .params-count-tag {
  margin-left: auto;
  white-space: nowrap;
}

.params-description-trigger {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  width: 20px;
  height: 22px;
  padding: 0;
  border: 0;
  border-radius: var(--qd-radius-sm);
  color: var(--qd-text-muted);
  background: transparent;
  font-size: 13px;
  cursor: help;

  &:hover,
  &:focus-visible { color: var(--qd-accent); }
  &:focus-visible {
    outline: 2px solid var(--qd-accent);
    outline-offset: 1px;
  }
}

.params-count-tag {
  margin: 0;
  font-size: 11px;
  font-weight: 400;
}

.runtime-setup {
  flex: 0 0 auto;
  margin: 0;
  padding: 14px 12px;
  border: 0;
  border-bottom: 1px solid var(--qd-border);
  border-radius: 0;
  background: var(--qd-surface);
  box-shadow: none;
}

.runtime-setup__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 14px;

  .runtime-setup__copy {
    display: flex;
    min-width: 0;
    flex: 1;
    flex-direction: column;
    gap: 3px;
  }

  strong {
    color: var(--qd-text);
    font-size: 14px;
    font-weight: 600;
    line-height: 1.35;
  }

  .runtime-setup__copy > span {
    color: var(--qd-text-muted);
    font-size: 11px;
    line-height: 1.5;
  }
}

.runtime-market-badge {
  display: inline-flex;
  min-height: 24px;
  align-items: center;
  gap: 5px;
  flex: 0 0 auto;
  padding: 3px 8px;
  border: 1px solid color-mix(in srgb, var(--qd-warning) 35%, var(--qd-border));
  border-radius: 999px;
  color: var(--qd-accent);
  background: var(--qd-warning-soft);
  font-size: 11px;
  font-weight: 600;
  line-height: 1;
}

.runtime-setup__grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 13px 10px;
}

.runtime-field {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 5px;

  > span {
    color: var(--qd-text-secondary);
    font-size: 11px;
    font-weight: 600;
    line-height: 1.3;
  }

  .runtime-field__label {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;

    small {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      color: var(--qd-accent);
      font-size: 11px;
      font-weight: 500;
      white-space: nowrap;
    }
  }

  ::v-deep .ant-select {
    width: 100%;
  }

  ::v-deep .ant-select-selection,
  ::v-deep .ant-select-selection--single {
    height: 34px;
    border-color: var(--qd-border);
    border-radius: var(--qd-radius-md);
    background: var(--qd-surface);
  }

  ::v-deep .ant-select-selection__rendered {
    margin-right: 28px;
    margin-left: 10px;
    line-height: 32px;
  }

  ::v-deep .ant-radio-group {
    display: flex;
    width: 100%;
  }

  ::v-deep .ant-radio-button-wrapper {
    flex: 1;
    height: 34px;
    padding: 0 6px;
    text-align: center;
    line-height: 32px;
    white-space: nowrap;
  }
}

.runtime-product-switch {
  padding: 2px;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius-md);
  background: var(--qd-surface-hover);

  ::v-deep .ant-radio-button-wrapper {
    height: 28px;
    border: 0;
    border-radius: var(--qd-radius-md);
    color: var(--qd-text-secondary);
    background: transparent;
    box-shadow: none;
    line-height: 28px;

    &::before {
      display: none;
    }

    &:not(:first-child) {
      border-left: 0;
    }

    &.ant-radio-button-wrapper-checked {
      color: var(--qd-text);
      background: var(--qd-surface);
      box-shadow: none;
    }
  }
}

.runtime-product-fixed {
  display: inline-flex;
  width: 100%;
  height: 34px;
  align-items: center;
  justify-content: center;
  margin: 0;
  color: var(--qd-text-secondary);
  border-color: var(--qd-border);
  border-radius: var(--qd-radius-md);
  background: var(--qd-surface-subtle);
  font-weight: 600;
  line-height: 32px;
}

.runtime-field--wide {
  grid-column-start: 1;
  grid-column-end: -1;
}

.runtime-symbol-option {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 6px;

  strong,
  .runtime-symbol-context {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  strong {
    flex: 0 0 auto;
    font-size: 13px;
    font-weight: 600;
  }
}

.runtime-symbol-market {
  display: inline-block;
  flex: 0 0 auto;
  padding: 0 6px;
  border-radius: var(--qd-radius-sm);
  color: var(--qd-text-secondary);
  background: var(--qd-surface-subtle);
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.3px;
  line-height: 18px;
}

.runtime-symbol-context {
  min-width: 0;
  color: var(--qd-text-muted);
  font-size: 11px;
}

.runtime-symbol-add-row {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 28px;
  color: var(--qd-accent);
  font-weight: 600;
}

.runtime-setup__hint {
  display: flex;
  align-items: flex-start;
  gap: 6px;
  margin-top: 11px;
  padding: 8px 9px;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius-md);
  color: var(--qd-text-muted);
  background: var(--qd-surface-subtle);
  font-size: 11px;
  line-height: 1.5;

  .anticon {
    margin-top: 2px;
    color: var(--qd-accent);
  }
}

.params-live-tag {
  margin-left: auto;
  line-height: 28px;
}

.params-panel {
  min-height: 120px;
}

.template-card.disabled {
  cursor: not-allowed;
  opacity: 0.58;
}

.panel-intro {
  margin-bottom: 12px;
  padding: 12px;
  border-radius: var(--qd-radius-md);
  background: var(--qd-surface-subtle);
  border: 1px solid var(--qd-border);

  &--compact {
    margin-bottom: 10px;
    padding: 10px 12px;
  }
}

.panel-intro__title {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 14px;
  font-weight: 600;
  color: var(--qd-text);
}

.panel-intro__desc {
  margin-top: 4px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--qd-text-muted);
}

.blank-card {
  display: flex;
  align-items: center;
  padding: 12px;
  margin-bottom: 14px;
  border-radius: var(--qd-radius-md);
  border: 1px dashed var(--qd-border);
  background: var(--qd-surface);
  cursor: pointer;
  transition: all 0.2s;

  &:hover,
  &.active {
    border-color: var(--qd-accent);
    background: var(--qd-tint);
  }

  &.active {
    border-style: solid;
    box-shadow: var(--qd-focus-ring);
  }

  &__body {
    flex: 1;
    min-width: 0;
  }

  &__title {
    font-size: 13px;
    font-weight: 600;
    color: var(--qd-text);
  }

  &__desc {
    margin-top: 2px;
    font-size: 11px;
    line-height: 1.5;
    color: var(--qd-text-muted);
  }

  &__check {
    flex-shrink: 0;
    color: var(--qd-accent);
    font-size: 16px;
  }
}

.template-section-label {
  margin-bottom: 8px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.3px;
  text-transform: uppercase;
  color: var(--qd-text-muted);
}

.template-grid {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-bottom: 4px;
}

.template-grid--modal {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  max-height: 520px;
  overflow-x: hidden;
  overflow-y: auto;
  padding-right: 4px;
}

.template-picker-layout {
  display: block;
}

.template-empty {
  margin: 12px 0 4px;
  padding: 18px 0;
  border: 1px dashed var(--qd-border);
  border-radius: var(--qd-radius-md);
}

.template-card {
  position: relative;
  padding: 11px 12px 10px 12px;
  border-radius: var(--qd-radius-md);
  border: 1px solid var(--qd-border);
  background: var(--qd-surface);
  cursor: pointer;
  overflow: hidden;
  transition: all 0.2s;

  &::before {
    content: '';
    position: absolute;
    left: 0;
    top: 0;
    bottom: 0;
    width: 2px;
    background: var(--qd-border-strong);
    opacity: 1;
  }

  &:hover,
  &.active {
    border-color: var(--qd-gain);
    box-shadow: none;
  }

  &.active {
    background: var(--qd-gain-soft);
    box-shadow: var(--qd-focus-ring);

    &::before {
      background: var(--qd-accent-fill);
    }
  }

  &__head {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-bottom: 4px;
  }

  &__icon {
    width: 30px;
    height: 30px;
    flex: 0 0 30px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    border-radius: var(--qd-radius-md);
    color: var(--qd-accent-text);
    background: var(--qd-gain-soft);
    font-size: 15px;
  }

  &__badge {
    padding: 1px 7px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 600;
    color: var(--qd-text-secondary);
    background: var(--qd-surface-subtle);
  }

  &__name {
    flex: 1;
    font-size: 13px;
    font-weight: 600;
    color: var(--qd-text);
    line-height: 1.4;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  &__desc {
    margin-top: 4px;
    font-size: 11px;
    line-height: 1.55;
    color: var(--qd-text-muted);
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
  }

  &__meta {
    display: flex;
    align-items: center;
    gap: 6px;
    margin-top: 8px;

    span {
      padding: 2px 6px;
      border-radius: 999px;
      color: var(--qd-text-secondary);
      background: var(--qd-surface-hover);
      font-size: 11px;
      font-weight: 600;
    }
  }

  &__foot {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    gap: 8px;
    margin-top: 6px;
  }

  &__action {
    font-size: 11px;
    font-weight: 600;
    color: var(--qd-accent);

    .anticon {
      font-size: 11px;
      margin-left: 2px;
    }
  }
}

.template-grid--modal .template-card {
  min-height: 142px;
  display: flex;
  flex-direction: column;
  padding: 14px;
  border-radius: var(--qd-radius);

  &::before {
    display: none;
  }

  &:hover,
  &:focus-visible {
    border-color: var(--qd-outline);
    box-shadow: var(--qd-shadow-raised);
    outline: 0;
  }

  &.active {
    border-color: var(--qd-accent);
    background: var(--qd-tint);
    box-shadow: var(--qd-focus-ring);
  }
}

.template-grid--modal .template-card__foot {
  margin-top: auto;
  padding-top: 7px;
}

.template-card--blank .template-card__icon {
  color: var(--qd-text-secondary);
  background: var(--qd-surface-hover);
}

.template-card__check {
  flex: 0 0 auto;
  color: var(--qd-accent);
  font-size: 15px;
}

.template-modal-heading {
  display: grid;
  grid-template-columns: 38px minmax(0, 1fr) auto;
  align-items: center;
  gap: 12px;
  padding-right: 26px;
}

.template-modal-heading__icon {
  display: inline-flex;
  width: 38px;
  height: 38px;
  align-items: center;
  justify-content: center;
  border-radius: var(--qd-radius);
  color: var(--qd-accent);
  background: color-mix(in srgb, var(--qd-accent) 10%, transparent);
  font-size: 17px;
}

.template-modal-heading__copy {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 3px;

  strong {
    color: var(--qd-text);
    font-size: 16px;
    font-weight: 600;
    line-height: 1.3;
  }

  small {
    overflow: hidden;
    color: var(--qd-text-muted);
    font-size: 11px;
    font-weight: 400;
    line-height: 1.4;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
}

.template-modal-heading__count {
  display: inline-flex;
  min-width: 28px;
  height: 24px;
  align-items: center;
  justify-content: center;
  border-radius: 999px;
  color: var(--qd-accent);
  background: color-mix(in srgb, var(--qd-accent) 9%, transparent);
  font-size: 11px;
  font-weight: 600;
}

@media (max-width: 900px) {
  .template-grid--modal {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 620px) {
  .template-grid--modal {
    grid-template-columns: 1fr;
  }
}

.template-card--blue .template-card__icon {
  color: var(--qd-accent);
  background: var(--qd-tint);
}

.template-card--cyan .template-card__icon {
  color: var(--qd-accent);
  background: var(--qd-tint);
}

.template-card--teal .template-card__icon {
  color: var(--qd-text-secondary);
  background: var(--qd-tint);
}

.template-card--indigo .template-card__icon {
  color: var(--qd-accent);
  background: var(--qd-tint);
}

.template-card--gold .template-card__icon {
  color: var(--qd-warning);
  background: var(--qd-warning-soft);
}

.template-card--purple .template-card__icon {
  color: var(--qd-accent);
  background: var(--qd-tint);
}

.param-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.param-item {
  padding: 12px;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius-md);
  background: var(--qd-surface);
}

.param-item--strategy-name {
  border-color: var(--qd-outline);
  background: var(--qd-surface-subtle);
}

.param-item__label-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 4px;
}

.param-item__label {
  font-size: 13px;
  font-weight: 600;
  color: var(--qd-text);
}

.param-item__type {
  font-size: 11px;
  color: var(--qd-text-muted);
}

.param-item__desc {
  margin-bottom: 8px;
  display: -webkit-box;
  overflow: hidden;
  font-size: 12px;
  line-height: 1.5;
  color: var(--qd-text-muted);
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.param-item__switch {
  display: flex;
  align-items: center;
  gap: 8px;
}

.params-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 16px;
}

.params-empty-guide {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 200px;
}

@media (max-width: 760px) {
  .strategy-first-run {
    position: relative;
    inset: auto;
    min-height: 420px;
    padding: 28px 18px;
  }

  .strategy-first-run__actions {
    grid-template-columns: 1fr;
  }

  .template-modal-heading__copy small {
    white-space: normal;
  }
}
</style>

<style lang="less">
@import '../../../components/Watchlist/watchlist-select.less';

.script-template-picker {
  .ant-modal {
    top: 36px;
    padding-bottom: 36px;
  }

  .ant-modal-content {
    overflow: hidden;
    border: 1px solid var(--qd-border);
    border-radius: var(--qd-radius);
    box-shadow: var(--qd-shadow-raised);
  }

  .ant-modal-header {
    padding: 18px 20px;
    border-bottom-color: var(--qd-border);
  }

  .ant-modal-close-x {
    width: 56px;
    height: 56px;
    line-height: 56px;
  }

  .ant-modal-body {
    max-height: calc(100vh - 156px);
    padding: 18px 20px 20px;
    overflow-y: auto;
    background: var(--qd-surface-subtle);
  }
}
</style>
