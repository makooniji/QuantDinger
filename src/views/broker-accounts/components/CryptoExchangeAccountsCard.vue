<template>
  <div class="crypto-card" :class="{ 'theme-dark': isDarkTheme }">
    <div class="crypto-card-header">
      <div class="crypto-card-title-block">
        <div class="crypto-card-title">
          <a-icon type="api" class="crypto-card-title-icon" />
          {{ $t('brokerAccounts.cryptoSection.title') }}
        </div>
        <div class="crypto-card-subtitle">
          {{ $t('brokerAccounts.cryptoSection.subtitle') }}
        </div>
      </div>
      <div class="crypto-card-actions">
        <a-button :loading="loading" @click="loadCredentials">
          <a-icon type="reload" /> {{ $t('brokerAccounts.refresh') }}
        </a-button>
      </div>
    </div>

    <a-spin :spinning="loading">
      <div v-if="!loading && filteredItems.length === 0" class="crypto-empty">
        <a-icon type="inbox" />
        <div class="crypto-empty-text">{{ $t('brokerAccounts.cryptoSection.empty') }}</div>
        <div class="crypto-empty-hint">{{ $t('brokerAccounts.cryptoSection.emptyHint') }}</div>
      </div>

      <div v-else class="crypto-grid">
        <div
          v-for="item in filteredItems"
          :key="item.id"
          class="crypto-item"
          :class="{ 'is-requested': Number(item.id) === preferredCredentialId }"
        >
          <div class="crypto-item-top">
            <div class="crypto-item-icon">
              <ProviderLogo :provider="item.exchange_id || ''" :size="22" />
            </div>
            <div class="crypto-item-meta">
              <div class="crypto-item-name">
                {{ exchangeDisplayName(item.exchange_id) }}
                <span class="crypto-item-sep">·</span>
                <span class="crypto-item-alias">{{ credentialAlias(item) }}</span>
              </div>
              <div class="crypto-item-line">
                <span v-if="item.api_key_hint" class="crypto-item-hint">{{ item.api_key_hint }}</span>
                <span v-if="item.created_at" class="crypto-item-time">{{ formatTime(item.created_at) }}</span>
              </div>
              <div class="crypto-item-attributes">
                <div class="crypto-item-attribute">
                  <span class="crypto-item-attribute-label">{{ $t('brokerAccounts.cryptoSection.environmentLabel') }}</span>
                  <a-tag :class="['credential-tag', 'credential-tag--' + credentialEnvironment(item)]">
                    {{ $t(credentialEnvironmentKey(item)) }}
                  </a-tag>
                </div>
                <div class="crypto-item-attribute">
                  <span class="crypto-item-attribute-label">{{ $t('brokerAccounts.cryptoSection.scopeLabel') }}</span>
                  <a-tag class="credential-tag credential-tag--scope">
                    {{ $t(credentialScopeKey(item)) }}
                  </a-tag>
                </div>
              </div>
            </div>
          </div>
          <div class="crypto-item-footer">
            <a-button size="small" class="crypto-view-account-btn" @click="openSnapshotModal(item)">
              <a-icon type="fund" /> {{ $t('trading-assistant.positions.viewAccountPositions') }}
            </a-button>
            <a-button size="small" @click="openRenameModal(item)">
              <a-icon type="edit" /> {{ $t('brokerAccounts.cryptoSection.editName') }}
            </a-button>
            <a-popconfirm
              overlay-class-name="qd-ui"
              :title="$t('brokerAccounts.cryptoSection.confirmDelete', { name: item.name || exchangeDisplayName(item.exchange_id) })"
              :ok-text="$t('brokerAccounts.confirm')"
              :cancel-text="$t('brokerAccounts.cancel')"
              ok-type="danger"
              @confirm="deleteItem(item)"
            >
              <a-button size="small" type="danger" ghost>
                <a-icon type="delete" /> {{ $t('brokerAccounts.cryptoSection.delete') }}
              </a-button>
            </a-popconfirm>
          </div>
        </div>
      </div>
    </a-spin>

    <exchange-account-modal
      :visible.sync="addModalVisible"
      @success="onCredentialSaved"
    />
    <rename-credential-modal
      :visible.sync="renameModalVisible"
      :credential="renameTarget"
      @success="onCredentialRenamed"
    />
    <a-modal
      :visible="snapshotModalVisible"
      :title="snapshotModalTitle"
      :footer="null"
      width="820px"
      :wrap-class-name="snapshotModalWrapClass"
      :body-style="{ paddingTop: '8px' }"
      @cancel="closeSnapshotModal"
    >
      <div v-if="snapshotLoading" class="snapshot-loading" role="status">
        <a-spin /> {{ $t('common.loading') }}
      </div>
      <div v-else>
        <a-alert
          v-if="snapshotErrors.length"
          :type="snapshotPartial ? 'warning' : 'error'"
          show-icon
          class="snapshot-error-alert"
          :message="snapshotPartial ? $t('trading-assistant.positions.snapshotPartial') : $t('trading-assistant.positions.snapshotFetchErrors')"
        >
          <template slot="description">
            <ul class="snapshot-error-list">
              <li v-for="(err, idx) in snapshotErrors" :key="idx">{{ err }}</li>
            </ul>
          </template>
        </a-alert>
        <a-alert
          v-else-if="snapshotPartial"
          type="warning"
          show-icon
          class="snapshot-error-alert"
          :message="$t('trading-assistant.positions.snapshotPartial')"
        />
        <a-alert
          v-if="!snapshotErrors.length"
          type="info"
          show-icon
          class="snapshot-modal-hint"
          :message="$t('trading-assistant.positions.sharedCredentialHint')"
        />
        <div v-if="snapshotFetchedAt" class="snapshot-fetched-at">
          {{ $t('trading-assistant.positions.liveFetchedAt') }}: {{ formatTime(snapshotFetchedAt) }}
        </div>
        <a-tabs v-model="snapshotActiveTab" class="snapshot-tabs">
          <a-tab-pane key="swap" :tab="swapTabLabel">
            <a-table
              v-if="swapRows.length"
              :columns="positionColumns"
              :data-source="swapRows"
              :pagination="false"
              size="small"
              row-key="rowKey"
              :scroll="{ x: 560 }"
            />
            <a-empty
              v-else
              :description="snapshotScopeFailed('swapPositions') ? $t('trading-assistant.positions.fetchFailedShort') : $t('trading-assistant.positions.noSwapPositions')"
            />
          </a-tab-pane>
          <a-tab-pane key="spot" :tab="spotTabLabel">
            <a-table
              v-if="spotRows.length"
              :columns="positionColumns"
              :data-source="spotRows"
              :pagination="false"
              size="small"
              row-key="rowKey"
              :scroll="{ x: 560 }"
            />
            <a-empty
              v-else
              :description="snapshotScopeFailed('spotPositions') ? $t('trading-assistant.positions.fetchFailedShort') : $t('trading-assistant.positions.noSpotPositions')"
            />
          </a-tab-pane>
          <a-tab-pane key="orders" :tab="ordersTabLabel">
            <a-tabs v-model="snapshotOrderActiveTab" class="snapshot-order-tabs" type="card" size="small">
              <a-tab-pane key="spot" :tab="spotOrdersTabLabel">
                <a-table
                  v-if="spotOrderRows.length"
                  :columns="orderColumns"
                  :data-source="spotOrderRows"
                  :pagination="spotOrderPagination"
                  size="small"
                  row-key="rowKey"
                  :scroll="{ x: 720, y: 420 }"
                />
                <a-empty
                  v-else
                  :description="snapshotScopeFailed('spotOrders') ? $t('trading-assistant.positions.fetchFailedShort') : $t('trading-assistant.positions.noOpenOrders')"
                />
              </a-tab-pane>
              <a-tab-pane key="swap" :tab="swapOrdersTabLabel">
                <a-table
                  v-if="swapOrderRows.length"
                  :columns="orderColumns"
                  :data-source="swapOrderRows"
                  :pagination="swapOrderPagination"
                  size="small"
                  row-key="rowKey"
                  :scroll="{ x: 720, y: 420 }"
                />
                <a-empty
                  v-else
                  :description="snapshotScopeFailed('swapOrders') ? $t('trading-assistant.positions.fetchFailedShort') : $t('trading-assistant.positions.noOpenOrders')"
                />
              </a-tab-pane>
            </a-tabs>
          </a-tab-pane>
        </a-tabs>
      </div>
    </a-modal>
  </div>
</template>

<script>
import { listExchangeCredentials, deleteExchangeCredential } from '@/api/credentials'
import { getAccountSnapshot } from '@/api/strategy'
import ExchangeAccountModal from '@/components/ExchangeAccountModal/ExchangeAccountModal.vue'
import ProviderLogo from '@/components/ProviderLogo/ProviderLogo.vue'
import RenameCredentialModal from '@/components/RenameCredentialModal/RenameCredentialModal.vue'
import { filterCryptoExchangeCredentials, getExchangeDisplayName } from '@/utils/exchangeCredential'
import {
  credentialEnvironmentKey as getCredentialEnvironmentKey,
  credentialScopeKey as getCredentialScopeKey,
  normalizeCredentialEnvironment
} from '@/utils/exchangeCredentialPresentation'
import moment from 'moment'

const snapshotNumber = new Intl.NumberFormat('en-US', {
  useGrouping: false, minimumFractionDigits: 4, maximumFractionDigits: 18
})

function formatSnapshotValue (value, price = false) {
  if (value == null || String(value).trim() === '') return '--'
  const n = Number(value)
  if (!Number.isFinite(n) || (price && n <= 0)) return '--'
  const label = n !== 0 && Math.abs(n) < 1e-18 ? String(n) : snapshotNumber.format(n)
  return price ? '$' + label : label
}

const DISPLAY_NAMES = {
  binance: 'Binance',
  okx: 'OKX',
  bitget: 'Bitget',
  bybit: 'Bybit',
  gate: 'Gate.io',
  htx: 'HTX'
}

export default {
  name: 'CryptoExchangeAccountsCard',
  components: { ExchangeAccountModal, ProviderLogo, RenameCredentialModal },
  props: {
    preferredCredentialId: { type: Number, default: 0 },
    isDarkTheme: { type: Boolean, default: false },
    exchangeId: { type: String, default: '' }
  },
  data () {
    return {
      items: [],
      loading: false,
      addModalVisible: false,
      renameModalVisible: false,
      renameTarget: null,
      snapshotModalVisible: false,
      snapshotRequest: 0,
      snapshotLoading: false,
      snapshotTarget: null,
      snapshotActiveTab: 'swap',
      snapshotOrderActiveTab: 'spot',
      swapRows: [],
      spotRows: [],
      orderRows: [],
      snapshotFetchedAt: null,
      snapshotErrors: [],
      snapshotWarningCodes: [],
      snapshotPartial: false
    }
  },
  computed: {
    filteredItems () {
      const items = filterCryptoExchangeCredentials(this.items, this.exchangeId)
      const requested = items.find(item => Number(item.id) === this.preferredCredentialId)
      return requested ? [requested, ...items.filter(item => item !== requested)] : items
    },
    snapshotModalTitle () {
      const item = this.snapshotTarget
      if (!item) return this.$t('trading-assistant.positions.accountPositionsTitle')
      const name = this.credentialAlias(item)
      const ex = this.exchangeDisplayName(item.exchange_id)
      return `${this.$t('trading-assistant.positions.accountPositionsTitle')} · ${ex} (${name})`
    },
    swapTabLabel () {
      const n = this.swapRows.length
      return n > 0
        ? `${this.$t('trading-assistant.positions.tabSwap')} (${n})`
        : this.$t('trading-assistant.positions.tabSwap')
    },
    spotTabLabel () {
      const n = this.spotRows.length
      return n > 0
        ? `${this.$t('trading-assistant.positions.tabSpot')} (${n})`
        : this.$t('trading-assistant.positions.tabSpot')
    },
    ordersTabLabel () {
      const n = this.orderRows.length
      return n > 0
        ? `${this.$t('trading-assistant.positions.tabOpenOrders')} (${n})`
        : this.$t('trading-assistant.positions.tabOpenOrders')
    },
    spotOrderRows () {
      return this.orderRows.filter(row => row.marketType === 'spot')
    },
    swapOrderRows () {
      return this.orderRows.filter(row => row.marketType !== 'spot')
    },
    spotOrdersTabLabel () {
      return this.orderTypeTabLabel('executorStrategies.spot', this.spotOrderRows.length)
    },
    swapOrdersTabLabel () {
      return this.orderTypeTabLabel('executorStrategies.swap', this.swapOrderRows.length)
    },
    spotOrderPagination () {
      return this.orderPagination(this.spotOrderRows.length)
    },
    swapOrderPagination () {
      return this.orderPagination(this.swapOrderRows.length)
    },
    snapshotModalWrapClass () {
      const base = 'exchange-account-snapshot-modal'
      return this.isDarkTheme ? `${base} ${base}--dark qd-ui` : `${base} qd-ui`
    },
    positionColumns () {
      return [
        { title: this.$t('trading-assistant.table.symbol'), dataIndex: 'symbol', width: 120 },
        { title: this.$t('trading-assistant.table.side'), dataIndex: 'sideLabel', width: 80 },
        { title: this.$t('trading-assistant.table.size'), dataIndex: 'sizeLabel', width: 120 },
        { title: this.$t('trading-assistant.table.entryPrice'), dataIndex: 'entryLabel', width: 120 }
      ]
    },
    orderColumns () {
      return [
        { title: this.$t('trading-assistant.table.symbol'), dataIndex: 'symbol', width: 110 },
        { title: this.$t('trading-assistant.table.side'), dataIndex: 'sideLabel', width: 72 },
        { title: this.$t('trading-assistant.positions.orderType'), dataIndex: 'orderTypeLabel', width: 90 },
        { title: this.$t('trading-assistant.table.price'), dataIndex: 'priceLabel', width: 100 },
        { title: this.$t('trading-assistant.table.amount'), dataIndex: 'amountLabel', width: 100 },
        { title: this.$t('trading-assistant.positions.filled'), dataIndex: 'filledLabel', width: 90 },
        { title: this.$t('trading-assistant.positions.orderStatus'), dataIndex: 'statusLabel', width: 90 }
      ]
    }
  },
  mounted () {
    this.loadCredentials()
  },
  watch: {
    exchangeId: 'closeSnapshotModal'
  },
  deactivated () {
    this.closeSnapshotModal()
  },
  beforeDestroy () {
    this.closeSnapshotModal()
  },
  methods: {
    snapshotScopeFailed (scope) {
      const spotCode = 'brokerAccounts.snapshotSpotOrdersFailed'
      const swapCode = 'brokerAccounts.snapshotSwapOrdersFailed'
      const specificCodes = new Set([spotCode, swapCode])
      const codes = this.snapshotWarningCodes || []
      if (codes.some(code => !specificCodes.has(code))) return codes.length > 0
      if (scope === 'spotOrders') return codes.includes(spotCode)
      if (scope === 'swapOrders') return codes.includes(swapCode)
      return false
    },
    emitSummary () {
      this.$emit('summary-change', {
        items: this.items.map(item => ({
          id: item.id,
          exchange_id: item.exchange_id,
          name: item.name || ''
        }))
      })
    },
    exchangeDisplayName (id) {
      return getExchangeDisplayName(id) || DISPLAY_NAMES[id] || (id ? id.toUpperCase() : '--')
    },
    credentialAlias (item) {
      const alias = (item && item.name && String(item.name).trim()) || ''
      if (alias) return alias
      const hint = item && item.api_key_hint
      if (hint) return hint
      return this.$t('brokerAccounts.cryptoSection.unnamed')
    },
    credentialEnvironment (item) {
      return normalizeCredentialEnvironment(item)
    },
    credentialEnvironmentKey (item) {
      return getCredentialEnvironmentKey(item)
    },
    credentialScopeKey (item) {
      return getCredentialScopeKey(item)
    },
    formatTime (raw) {
      if (raw === null || raw === undefined || raw === '') return ''
      const ts = Number(raw)
      if (Number.isFinite(ts) && ts > 0) {
        // Backend fetched_at is Unix seconds; moment(number) treats numbers as ms → 1970 bug.
        const m = ts < 1e12 ? moment.unix(Math.floor(ts)) : moment(Math.floor(ts))
        return m.isValid() ? m.format('YYYY-MM-DD HH:mm:ss') : ''
      }
      const m = moment(raw)
      return m.isValid() ? m.format('YYYY-MM-DD HH:mm:ss') : ''
    },
    mapPositionRows (rows) {
      return (rows || []).map((r, idx) => {
        const side = String(r.side || '').toLowerCase()
        return {
          rowKey: `${r.inst_id || r.symbol}:${side}:${idx}`,
          symbol: r.symbol || '',
          sideLabel: side === 'long'
            ? this.$t('trading-assistant.table.long')
            : side === 'short'
              ? this.$t('trading-assistant.table.short')
              : side,
          sizeLabel: formatSnapshotValue(r.size),
          entryLabel: formatSnapshotValue(r.entry_price, true)
        }
      })
    },
    mapOrderRows (rows) {
      return (rows || []).map((r, idx) => {
        const side = String(r.side || '').toLowerCase()
        const rawMarketType = String(r.market_type || r.marketType || '').trim().toLowerCase()
        const marketType = rawMarketType === 'spot' || rawMarketType === 'cash' ? 'spot' : 'swap'
        return {
          rowKey: `${marketType}:${r.inst_id || r.symbol}:${r.exchange_order_id || ''}:${idx}`,
          marketType,
          symbol: r.symbol || '',
          sideLabel: side === 'buy' || side === 'long'
            ? this.$t('trading-assistant.table.buy')
            : side === 'sell' || side === 'short'
              ? this.$t('trading-assistant.table.sell')
              : side,
          orderTypeLabel: String(r.order_type || '--'),
          priceLabel: formatSnapshotValue(r.price, true),
          amountLabel: formatSnapshotValue(r.amount),
          filledLabel: formatSnapshotValue(r.filled),
          statusLabel: String(r.status || '--')
        }
      })
    },
    orderTypeTabLabel (translationKey, count) {
      const label = this.$t(translationKey)
      return count > 0 ? `${label} (${count})` : label
    },
    orderPagination (total) {
      return {
        pageSize: 20,
        total,
        showSizeChanger: true,
        pageSizeOptions: ['10', '20', '50', '100'],
        hideOnSinglePage: total <= 20
      }
    },
    async loadCredentials () {
      this.loading = true
      try {
        const res = await listExchangeCredentials()
        if (res && res.code === 1 && res.data && Array.isArray(res.data.items)) {
          this.items = res.data.items
        } else {
          this.items = []
        }
      } catch (_) {
        this.items = []
      } finally {
        this.loading = false
        this.emitSummary()
      }
    },
    openAddModal () {
      this.addModalVisible = true
    },
    onCredentialSaved () {
      this.loadCredentials()
    },
    openRenameModal (item) {
      this.renameTarget = item ? { ...item } : null
      this.renameModalVisible = true
    },
    onCredentialRenamed () {
      this.loadCredentials()
    },
    closeSnapshotModal () {
      this.snapshotRequest++
      this.snapshotModalVisible = false
      this.snapshotLoading = false
    },
    async openSnapshotModal (item) {
      const request = ++this.snapshotRequest
      this.snapshotTarget = item
      this.snapshotModalVisible = true
      this.snapshotActiveTab = 'swap'
      this.snapshotOrderActiveTab = 'spot'
      this.snapshotLoading = true
      this.swapRows = []
      this.spotRows = []
      this.orderRows = []
      this.snapshotFetchedAt = null
      this.snapshotErrors = []
      this.snapshotWarningCodes = []
      this.snapshotPartial = false
      try {
        const res = await getAccountSnapshot({ credential_id: item.id })
        if (request !== this.snapshotRequest) return
        const data = res && res.data
        if (!data || res.code !== 1 || ![data.swap_positions, data.spot_positions, data.open_orders].every(Array.isArray)) {
          throw new Error('Invalid account snapshot')
        }
        const swaps = this.mapPositionRows(data.swap_positions)
        const spots = this.mapPositionRows(data.spot_positions)
        this.orderRows = this.mapOrderRows(data.open_orders)
        this.swapRows = swaps
        this.spotRows = spots
        this.snapshotOrderActiveTab = this.spotOrderRows.length ? 'spot' : 'swap'
        this.snapshotFetchedAt = data.fetched_at || null
        const warnings = Array.isArray(data.warnings) ? data.warnings.filter(Boolean) : []
        this.snapshotWarningCodes = data.error
          ? [data.error, ...warnings.filter(w => w !== data.error)]
          : warnings
        this.snapshotPartial = !!data.partial || this.snapshotWarningCodes.some(code => [
          'brokerAccounts.snapshotSpotOrdersFailed',
          'brokerAccounts.snapshotSwapOrdersFailed'
        ].includes(code))
        this.snapshotErrors = [...this.snapshotWarningCodes]
        this.snapshotErrors = this.snapshotErrors.map(message => this.$te(message) ? this.$t(message) : message)
        if (this.snapshotErrors.length) {
          if (this.snapshotPartial) {
            this.$message.warning(this.snapshotErrors[0])
          } else {
            this.$message.error(this.snapshotErrors[0])
          }
        }
      } catch (e) {
        if (request !== this.snapshotRequest) return
        this.snapshotWarningCodes = ['trading-assistant.positions.snapshotFailed']
        this.snapshotErrors = [this.$t('trading-assistant.positions.snapshotFailed')]
        this.$message.error(this.$t('trading-assistant.positions.snapshotFailed'))
      } finally {
        if (request === this.snapshotRequest) this.snapshotLoading = false
      }
    },
    async deleteItem (item) {
      try {
        const res = await deleteExchangeCredential(item.id)
        if (res && res.code === 1) {
          this.$message.success(this.$t('brokerAccounts.cryptoSection.deleteSuccess'))
          this.loadCredentials()
        } else {
          this.$message.error((res && res.msg) || this.$t('brokerAccounts.cryptoSection.deleteFailed'))
        }
      } catch (e) {
        this.$message.error((e && e.message) || this.$t('brokerAccounts.cryptoSection.deleteFailed'))
      }
    }
  }
}
</script>

<style lang="less" scoped>
.crypto-card {
  background: var(--qd-surface);
  border-radius: var(--qd-radius);
  padding: 18px 20px;
  box-shadow: none;
  margin-bottom: 16px;
}
.crypto-card.theme-dark {
  box-shadow: none;

  ::v-deep .ant-btn:not(.ant-btn-primary):not(.ant-btn-danger):not(.ant-btn-link) {
    background: var(--qd-surface-subtle);
    border-color: var(--qd-border);
    color: var(--qd-text);
  }

  ::v-deep .ant-btn:not(.ant-btn-primary):not(.ant-btn-danger):not(.ant-btn-link):hover,
  ::v-deep .ant-btn:not(.ant-btn-primary):not(.ant-btn-danger):not(.ant-btn-link):focus {
    border-color: var(--qd-accent);
    color: var(--qd-accent);
    background: var(--qd-tint);
  }
}
.crypto-card-header {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  margin-bottom: 16px;
}
.crypto-card-title {
  font-size: 16px;
  font-weight: 600;
  color: var(--qd-text);
  display: flex;
  align-items: center;
  gap: 8px;
}
.crypto-card-title-icon { color: var(--qd-accent); font-size: 18px; }
.crypto-card-subtitle {
  margin-top: 4px;
  font-size: 12px;
  color: var(--qd-text-muted);
  max-width: 600px;
  line-height: 1.55;
}
.crypto-card-actions {
  display: flex;
  gap: 8px;
  flex-shrink: 0;
  flex-wrap: wrap;
  justify-content: flex-end;
}
.crypto-empty {
  text-align: center;
  padding: 32px 16px;
  color: var(--qd-text-muted);
  i { font-size: 28px; color: var(--qd-text-muted); display: block; margin-bottom: 10px; }
}
.crypto-empty-text { font-size: 13px; margin-bottom: 6px; }
.crypto-empty-hint { font-size: 12px; color: var(--qd-text-muted); }
.crypto-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 12px;
}
.crypto-item.is-requested { box-shadow: inset 3px 0 var(--qd-accent); }
.crypto-item {
  display: flex;
  flex-direction: column;
  gap: 0;
  padding: 14px 16px;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius);
  background: var(--qd-surface);
  transition: border-color 0.2s, box-shadow 0.2s;
  min-width: 0;
}
.crypto-item:hover {
  border-color: var(--qd-outline);
  box-shadow: none;
}
.crypto-item-top {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  min-width: 0;
}
.crypto-item-icon {
  flex: 0 0 38px;
  width: 38px;
  height: 38px;
  border: 1px solid var(--qd-border);
  border-radius: var(--qd-radius-md);
  background: var(--qd-surface-subtle);
  display: flex;
  align-items: center;
  justify-content: center;
}
.crypto-item-meta {
  flex: 1;
  min-width: 0;
}
.crypto-item-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--qd-text);
  line-height: 1.45;
  word-break: break-word;
}
.crypto-item-sep { color: var(--qd-text-muted); margin: 0 2px; }
.crypto-item-alias { color: var(--qd-text-secondary); font-weight: 500; }
.crypto-item-line {
  margin-top: 6px;
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: 11px;
  color: var(--qd-text-muted);
}
.crypto-item-hint {
  font-variant-numeric: tabular-nums;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  word-break: break-all;
}
.crypto-item-time { color: var(--qd-text-muted); font-size: 11px; }
.crypto-item-attributes {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 12px;
  margin-top: 10px;
}
.crypto-item-attribute {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
}
.crypto-item-attribute-label {
  color: var(--qd-text-muted);
  font-size: 11px;
  white-space: nowrap;
}
.credential-tag {
  margin: 0;
  padding: 0 7px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  line-height: 20px;
}
.credential-tag--live {
  border-color: color-mix(in srgb, var(--qd-gain) 35%, var(--qd-border));
  background: var(--qd-surface-subtle);
  color: var(--qd-gain);
}
.credential-tag--demo {
  border-color: color-mix(in srgb, var(--qd-warning) 35%, var(--qd-border));
  background: var(--qd-surface-hover);
  color: var(--qd-warning);
}
.credential-tag--testnet {
  border-color: var(--qd-accent);
  background: var(--qd-surface-hover);
  color: var(--qd-accent);
}
.credential-tag--scope {
  border-color: var(--qd-border);
  background: var(--qd-surface-subtle);
  color: var(--qd-text-secondary);
}
.crypto-item-footer {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px solid var(--qd-border);
}
.crypto-card.theme-dark .crypto-item-footer {
  border-top-color: var(--qd-border);
}
.crypto-view-account-btn {
  border-color: var(--qd-accent);
  background: var(--qd-tint);
  color: var(--primary-color-active);
  font-weight: 600;
}
.crypto-view-account-btn:hover,
.crypto-view-account-btn:focus {
  border-color: var(--primary-color-active);
  background: var(--qd-accent-fill);
  color: var(--qd-on-primary);
}
.snapshot-loading { display: flex; align-items: center; justify-content: center; gap: 10px; min-height: 150px; }
.snapshot-modal-hint { margin-bottom: 10px; }
.snapshot-error-alert { margin-bottom: 10px; }
.snapshot-error-list {
  margin: 0;
  padding-left: 18px;
  font-size: 13px;
}
.snapshot-fetched-at {
  font-size: 12px;
  color: var(--qd-text-muted);
  margin-bottom: 8px;
}
.snapshot-tabs {
  margin-top: 4px;
}
.snapshot-order-tabs {
  margin-top: 2px;

  ::v-deep .ant-tabs-content {
    min-height: 250px;
  }

  ::v-deep .ant-pagination {
    margin-bottom: 0;
  }
}
</style>

<style lang="less">
.exchange-account-snapshot-modal {
  .ant-modal {
    top: 24px;
    padding-bottom: 24px;
  }

  .ant-modal-body {
    max-height: calc(100vh - 112px);
    overflow-y: auto;
    overscroll-behavior: contain;
  }
}

.exchange-account-snapshot-modal--dark {
  .ant-modal-content,
  .ant-modal-header,
  .ant-modal-body {
    background: var(--qd-surface-hover);
    color: var(--qd-text);
  }

  .ant-modal-header {
    border-bottom-color: var(--qd-border);
  }

  .ant-modal-title {
    color: var(--qd-text);
  }

  .ant-modal-close {
    color: var(--qd-text-secondary);

    &:hover {
      color: var(--qd-text);
    }
  }

  .snapshot-fetched-at {
    color: var(--qd-text-secondary);
  }

  .ant-alert-info {
    background: var(--qd-tint);
    border-color: var(--qd-accent);
  }

  .ant-alert-warning {
    background: var(--qd-warning-soft);
    border-color: color-mix(in srgb, var(--qd-warning) 35%, var(--qd-border));
  }

  .ant-alert-error {
    background: var(--qd-loss-soft);
    border-color: color-mix(in srgb, var(--qd-loss) 35%, var(--qd-border));
  }

  .ant-alert-message,
  .ant-alert-description {
    color: var(--qd-text);
  }

  .ant-tabs-bar {
    border-bottom-color: var(--qd-border);
  }

  .ant-tabs-nav .ant-tabs-tab {
    color: var(--qd-text-secondary);

    &:hover {
      color: var(--qd-accent);
    }
  }

  .ant-tabs-nav .ant-tabs-tab-active {
    color: var(--qd-accent);
  }

  .ant-tabs-ink-bar {
    background: var(--qd-accent);
  }

  .ant-table,
  .ant-table-content,
  .ant-table-body,
  .ant-table-placeholder {
    background: var(--qd-surface-hover);
    color: var(--qd-text);
  }

  .ant-table-thead > tr > th {
    background: var(--qd-surface-subtle);
    color: var(--qd-text);
    border-bottom-color: var(--qd-border);
  }

  .ant-table-tbody > tr > td {
    background: var(--qd-surface-hover);
    color: var(--qd-text);
    border-bottom-color: var(--qd-border);
  }

  .ant-table-tbody > tr:hover:not(.ant-table-expanded-row) > td,
  .ant-table-tbody > tr.ant-table-row-hover > td,
  .ant-table-tbody > tr.ant-table-row-selected > td {
    background: var(--qd-surface-hover) !important;
    color: var(--qd-text);
  }

  .ant-table-placeholder {
    border-top-color: var(--qd-border);
    border-bottom-color: var(--qd-border);
  }

  .ant-empty-description {
    color: var(--qd-text-secondary);
  }

  .ant-pagination,
  .ant-pagination-item a,
  .ant-pagination-jump-prev,
  .ant-pagination-jump-next {
    color: var(--qd-text-secondary);
  }

  .ant-pagination-item,
  .ant-pagination-prev .ant-pagination-item-link,
  .ant-pagination-next .ant-pagination-item-link,
  .ant-pagination-options .ant-select-selection {
    border-color: var(--qd-border);
    background: var(--qd-surface-hover);
    color: var(--qd-text);
  }

  .ant-pagination-item-active {
    border-color: var(--qd-accent);
  }
}
</style>
