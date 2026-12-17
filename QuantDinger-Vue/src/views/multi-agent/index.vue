<template>
  <div class="multi-agent-page qd-workspace-page qd-page-frame">
    <h1><a-icon class="qd-page-heading__icon" type="team" aria-hidden="true" />{{ text('title') }}</h1>
    <p>{{ text('subtitle') }}</p>

    <a-spin :spinning="!loaded">
      <a-alert v-if="failed" type="error" show-icon :message="text('loadFailed')" />
      <a-empty v-else-if="loaded && !desk" :description="text('empty')" />
      <template v-if="desk">
        <a-alert v-if="offline" type="error" show-icon :message="text('offline')" />
        <a-alert v-else-if="!desk.claude_ready" type="warning" show-icon :message="text('noToken')" />
        <a-alert v-if="desk.halted" type="error" show-icon :message="text('halted')" />

        <a-card :bordered="false">
          <div class="figures">
            <a-statistic :title="text('equity')" :value="desk.equity" :precision="2" suffix="USDT" />
            <a-statistic :title="text('return')" :value="percent(desk.equity / desk.start_cash - 1)" />
            <a-statistic :title="text('hold')" :value="percent(desk.hold_return)" />
            <a-statistic :title="text('weight')" :value="percent(desk.weight, false)" />
            <a-statistic :title="text('price')" :value="desk.price || '—'" :precision="1" />
          </div>
        </a-card>

        <a-card :bordered="false" :title="text('round')">
          <a-select
            v-if="round"
            slot="extra"
            :value="round.id"
            class="round-select"
            :aria-label="text('round')"
            @change="id => { roundId = id }">
            <a-select-option v-for="item in desk.rounds" :key="item.id" :value="item.id">{{ roundLabel(item) }}</a-select-option>
          </a-select>
          <a-empty v-if="!round" :description="text('noRounds')" />
          <template v-else>
            <a-alert v-if="round.error" type="error" show-icon :message="text('failed')" :description="round.error" />
            <p v-if="round.rating" class="decision">
              <a-tag :color="ratingColor(round.rating)">{{ text('rating.' + round.rating) }}</a-tag>
              {{ round.side ? text(round.side) : text('noTrade') }} · {{ text('weight') }} {{ percent(round.weight, false) }}
            </p>
            <a-collapse :bordered="false">
              <a-collapse-panel v-for="role in roles" :key="role" :disabled="!round.said[role]">
                <template slot="header">
                  <strong>{{ text('role.' + role) }}</strong>
                  <span class="headline">{{ round.said[role] ? round.said[role].headline : agentState(role) }}</span>
                  <a-icon v-if="round.active.includes(role)" type="loading" />
                </template>
                <p v-if="round.said[role]" class="report">{{ round.said[role].report }}</p>
              </a-collapse-panel>
            </a-collapse>
          </template>
        </a-card>

        <a-card v-if="desk.trades.length" :bordered="false" :title="text('trades')">
          <a-table
            :columns="tradeColumns"
            :data-source="desk.trades"
            :pagination="false"
            :row-key="(row, index) => index"
            size="small"
            :scroll="{ x: 640 }" />
        </a-card>

        <a-card :bordered="false" :title="text('lab')">
          <p>{{ text('labHint') }}</p>
          <div class="figures">
            <a-statistic v-for="step in ['ideas', 'tested', 'screened', 'passed', 'paper']" :key="step" :title="text(step)" :value="lab.funnel[step]" />
          </div>
          <a-alert v-if="lastBatch && lastBatch.status === 'proposing'" type="info" show-icon :message="text('proposing')" />
          <a-alert v-if="lastBatch && lastBatch.status === 'error'" type="error" show-icon :message="text('failed')" :description="lastBatch.error" />
          <a-table
            :columns="ideaColumns"
            :data-source="lab.ideas"
            :pagination="{ pageSize: 12, hideOnSinglePage: true }"
            row-key="id"
            size="small"
            :scroll="{ x: 720 }">
            <template slot="name" slot-scope="value, row">#{{ row.id }} {{ row.idea.name }}</template>
            <template slot="stage" slot-scope="stage, row">
              <a-tag :color="stageColor(stage)">{{ text('stage.' + stage) }}</a-tag>{{ row.reason }}
            </template>
            <template slot="actions" slot-scope="value, row">
              <template v-if="['waiting', 'launch_failed'].includes(row.stage)">
                <a-popconfirm :title="text('approveConfirm')" @confirm="decide(row.id, true)">
                  <a-button type="primary" size="small" :loading="deciding === row.id">{{ text('approve') }}</a-button>
                </a-popconfirm>
                <a-popconfirm :title="text('rejectConfirm')" @confirm="decide(row.id, false)">
                  <a-button size="small" :disabled="deciding === row.id">{{ text('reject') }}</a-button>
                </a-popconfirm>
              </template>
            </template>
            <div slot="expandedRowRender" slot-scope="row">
              <p>{{ row.idea.hypothesis }}</p>
              <a-table
                v-if="row.eras"
                :columns="testColumns"
                :data-source="tests(row)"
                :pagination="false"
                row-key="period"
                size="small" />
              <pre>{{ row.idea.code }}</pre>
            </div>
          </a-table>
        </a-card>
      </template>
    </a-spin>
  </div>
</template>

<script>
import { getMultiAgent, decideIdea } from '@/api/multi-agent'
import { formatUserDateTime } from '@/utils/userTime'

// Both follow backend_api_python/app/services/multi_agent.
const ROLES = ['technical', 'news', 'bull', 'bear', 'bull_rebuttal', 'bear_rebuttal', 'risk', 'manager']
const ERAS = ['2021–2022', '2023–2024']

export default {
  name: 'MultiAgent',
  data () {
    return { desk: null, lab: null, loaded: false, failed: false, roundId: null, deciding: null, roles: ROLES }
  },
  computed: {
    offline () {
      return Date.now() / 1000 - this.desk.worker_seen_at > 900
    },
    round () {
      return this.desk.rounds.find(item => item.id === this.roundId) || this.desk.rounds[0]
    },
    lastBatch () {
      return this.lab.batches[0]
    },
    tradeColumns () {
      return [
        { title: this.text('time'), dataIndex: 'ts', customRender: this.time },
        { title: this.text('side'), dataIndex: 'side', customRender: side => this.text(side) },
        { title: this.text('price'), dataIndex: 'price', customRender: value => value.toFixed(1) },
        { title: this.text('amount'), dataIndex: 'btc', customRender: value => value.toFixed(6) },
        { title: this.text('fee'), dataIndex: 'fee', customRender: value => value.toFixed(2) },
        { title: this.text('reason'), dataIndex: 'reason', customRender: value => this.$te(`multiAgent.rating.${value}`) ? this.text(`rating.${value}`) : value }
      ]
    },
    ideaColumns () {
      return [
        { title: this.text('idea'), dataIndex: 'idea', scopedSlots: { customRender: 'name' } },
        { title: this.text('result'), dataIndex: 'stage', scopedSlots: { customRender: 'stage' } },
        { title: '', key: 'actions', scopedSlots: { customRender: 'actions' } }
      ]
    },
    testColumns () {
      return [
        { title: this.text('period'), dataIndex: 'period' },
        { title: this.text('return'), dataIndex: 'return', customRender: value => `${value}%` },
        { title: this.text('hold'), dataIndex: 'hold_return', customRender: value => `${value}%` },
        { title: this.text('sharpe'), dataIndex: 'sharpe' },
        { title: this.text('drawdown'), dataIndex: 'drawdown', customRender: value => `${value}%` },
        { title: this.text('trades'), dataIndex: 'trades' }
      ]
    }
  },
  created () {
    this.load()
    this.timer = setInterval(this.load, 15000)
  },
  beforeDestroy () {
    clearInterval(this.timer)
  },
  methods: {
    text (key) {
      return this.$t(`multiAgent.${key}`)
    },
    time (value) {
      return formatUserDateTime(value)
    },
    percent (value, signed = true) {
      return value == null ? '—' : `${signed && value > 0 ? '+' : ''}${(value * 100).toFixed(2)}%`
    },
    roundLabel (item) {
      const result = item.rating ? this.text('rating.' + item.rating) : this.text(item.status === 'running' ? 'thinking' : 'failed')
      return `${this.time(item.started_at)} · ${result}`
    },
    agentState (role) {
      if (this.round.active.includes(role)) return this.text('thinking')
      return this.round.status === 'running' ? this.text('waiting') : '—'
    },
    ratingColor (rating) {
      return { Buy: 'green', Overweight: 'green', Underweight: 'orange', Sell: 'red' }[rating]
    },
    stageColor (stage) {
      return { new: 'blue', screened: 'blue', waiting: 'orange', paper: 'green', broken: 'red', launch_failed: 'red' }[stage]
    },
    tests (row) {
      const eras = row.eras.map((result, index) => ({ ...result, period: ERAS[index] }))
      return row.final ? eras.concat({ ...row.final, period: this.text('finalTest') }) : eras
    },
    async load () {
      try {
        const res = await getMultiAgent()
        if (res.code !== 1) throw new Error(res.msg)
        this.desk = res.data.desk
        this.lab = res.data.lab
        this.failed = false
      } catch (error) {
        this.failed = true
      } finally {
        this.loaded = true
      }
    },
    async decide (id, approve) {
      this.deciding = id
      try {
        const res = await decideIdea(id, approve)
        if (res.code !== 1 || res.data.stage === 'launch_failed') throw new Error(res.msg)
        this.$message.success(this.text(approve ? 'started' : 'rejected'))
      } catch (error) {
        this.$message.error(this.text('decisionFailed'))
      } finally {
        this.deciding = null
        this.load()
      }
    }
  }
}
</script>

<style lang="less" scoped>
.ant-alert,
.ant-card {
  margin-bottom: 16px;
}

.figures {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 16px;
  margin-bottom: 16px;
}

.round-select {
  width: 280px;
  max-width: 100%;
}

.headline {
  margin: 0 8px;
}

.report {
  white-space: pre-wrap;
}

pre {
  margin-top: 12px;
  overflow-x: auto;
}
</style>
