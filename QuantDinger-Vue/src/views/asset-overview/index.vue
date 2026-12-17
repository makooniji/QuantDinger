<template>
  <div class="asset-home qd-workspace-page qd-tw tw-focusable" :class="{ expanded: full }" @keydown.esc="full = false">
    <div class="tw-grid tw-grid-cols-[minmax(0,1fr)] tw-gap-4 tw-p-3.5 md:tw-p-5">
      <header class="tw-flex tw-flex-wrap tw-items-center tw-justify-between tw-gap-x-4 tw-gap-y-3">
        <div class="tw-min-w-0">
          <h1>{{ tr('title') }}</h1>
          <p class="tw-m-0 tw-mt-0.5 tw-text-xs tw-text-ink-secondary">{{ tr('description') }}</p>
        </div>
        <div class="tw-flex tw-min-w-0 tw-flex-wrap tw-items-center tw-gap-2">
          <button type="button" class="tw-btn tw-btn-icon quiet" :aria-label="tr(hidden ? 'show' : 'hide')" :title="tr(hidden ? 'show' : 'hide')" @click="hidden = !hidden">
            <a-icon :type="hidden ? 'eye-invisible' : 'eye'" />
          </button>
          <button
            type="button"
            class="tw-btn tw-btn-icon quiet"
            :aria-label="tr(full ? 'exitFullscreen' : 'fullscreen')"
            :title="tr(full ? 'exitFullscreen' : 'fullscreen')"
            :aria-pressed="full"
            @click="full = !full">
            <a-icon :type="full ? 'fullscreen-exit' : 'fullscreen'" />
          </button>
          <select v-model="ccy" class="tw-field" :aria-label="tr('currency')"><option v-for="c in currencies" :key="c">{{ c }}</option></select>
          <template v-if="state && accounts.length">
            <div v-if="mixed" class="switch scope-switch" role="group" :aria-label="tr('mode')">
              <button
                v-for="item in summaries"
                :key="String(item.paper)"
                type="button"
                :aria-pressed="paper===item.paper"
                @click="switchScope(item.paper)">
                {{ tr(item.paper ? 'signal' : 'live') }} {{ counts[Number(item.paper)] }}
              </button>
            </div>
            <span v-else class="tw-tag" :class="{ 'tw-tag-warning': paper }">{{ tr(paper ? 'signal' : 'live') }} {{ counts[Number(paper)] }}</span>
            <button type="button" class="tw-btn" :disabled="!analysisAccounts.length || state.pending" @click="reviewPortfolio">{{ tr('askReview') }}</button>
            <button type="button" class="tw-btn" @click="open('settings')">{{ tr('dailyEntry') }}</button>
            <button type="button" class="tw-btn tw-btn-primary" :disabled="loading" @click="open('save')">{{ tr('addPosition') }}</button>
          </template>
        </div>
      </header>

      <p v-if="state && issueKey && !modal" class="tw-notice tw-m-0" role="alert">
        {{ tr(issueKey) }}
        <button type="button" class="tw-link" :disabled="loading" @click="run()">{{ tr('refresh') }}</button>
      </p>
      <section v-if="!state && loading" class="tw-card tw-p-5" role="status" :aria-label="tr('loading')">
        <div class="tw-skeleton tw-h-4 tw-w-20"></div>
        <div class="tw-skeleton tw-mt-3 tw-h-10 tw-w-64 tw-max-w-full"></div>
        <div class="tw-skeleton tw-mt-6 tw-h-[150px]"></div>
      </section>
      <section v-else-if="!state" class="tw-card tw-empty" role="alert">
        {{ tr(issueKey || 'unavailable') }}
        <button type="button" class="tw-btn" @click="run()">{{ tr('retryPage') }}</button>
      </section>

      <section v-if="state && accounts.length && summary" class="tw-card hero">
        <div class="tw-min-w-0 tw-p-4 md:tw-p-5">
          <div class="tw-flex tw-flex-wrap tw-items-start tw-justify-between tw-gap-3">
            <div class="tw-min-w-0">
              <div class="tw-flex tw-items-center tw-text-ink-secondary">{{ tr('briefTotal') }}<metric-hint v-if="totals.missing && totals.missing.length" :label="tr('briefTotal')" :text="tr('stale')" caution /></div>
              <div class="total">{{ money(totals.total) }}<small>{{ ccy }}</small></div>
              <div v-if="trendReady" class="tw-flex tw-flex-wrap tw-gap-x-2">
                <span class="tw-text-ink-secondary">{{ tr('gain') }}</span>
                <span :class="tint(stats.gain)">{{ signed(stats.gain, fmt(stats.gain)) }} USD</span>
                <span v-if="stats.twr != null" :class="tint(stats.twr)">{{ signed(stats.twr, pct(stats.twr)) }}</span>
              </div>
            </div>
            <div class="switch" role="group" :aria-label="tr('period')">
              <button v-for="k in periods" :key="k" type="button" :aria-pressed="period===k" @click="period=k">{{ tr(k) }}</button>
            </div>
          </div>
          <div v-if="hidden" class="tw-empty trend-empty">
            <button type="button" class="tw-btn" @click="hidden=false">{{ tr('show') }}</button>
          </div>
          <PortfolioChart
            v-else-if="trendReady"
            class="trend"
            :series="stats.series"
            mode="total"
            :locale="locale"
            :dark="dark"
            :label="tr('briefTotal') + ' · USD'" />
          <div v-else class="tw-empty trend-empty"><b>{{ tr('emptyChart') }}</b><small>{{ tr('history') }}</small></div>
        </div>
        <div class="summary card">
          <div>
            <small>{{ tr('profit') }}<metric-hint v-if="summary.unknown" :label="tr('profit')" :text="tr('unknown')" /></small>
            <strong :class="tint(summary.pnl)">{{ signed(summary.pnl, money(summary.pnl)) }}</strong>
            <small v-if="todayChange" class="day-change" :title="time(snap.at)">{{ tr('today') }} · {{ signed(todayChange.pnl, money(todayChange.pnl)) }} {{ ccy }}</small>
          </div>
          <div>
            <small>{{ tr('cash') }}<metric-hint v-if="summary.marginMissing" :label="tr('cash')" :text="tr('marginNote')" caution /></small>
            <strong>{{ money(summary.cash) }}</strong>
          </div>
          <div>
            <small>{{ tr('exposure') }}<metric-hint :label="tr('exposure')" :text="tr('contractNote')" /></small>
            <strong>{{ money(summary.exposure) }}</strong>
          </div>
          <div>
            <small>{{ tr('positionCount') }}</small>
            <strong>{{ fmt(summary.count,0) }}</strong>
          </div>
        </div>
      </section>

      <PortfolioBrief
        v-if="state && !accounts.length && !syncing"
        sample
        :report-time="reportTime"
        :paper="paper"
        :tr="tr"
        :time="time"
        @connect="go('manage')"
        @entry="startHolding" />
      <MarketOverview :locale="locale" :tr="tr" />
      <PortfolioBrief
        v-if="state && accounts.length && currentReport"
        :busy="loading"
        :report="currentReport"
        :locale="locale"
        :report-time="reportTime"
        :paper="paper"
        :tr="tr"
        :time="time"
        @ask="askBrief"
        @locate="showAccount('', $event)" />
      <p v-if="missingMarks && !modal" class="tw-notice tw-m-0" role="status">{{ tr('unpriced') }} · {{ missingMarks }} · {{ tr('priceTip') }}</p>
      <p v-else-if="marksFailed && !modal" class="tw-notice tw-m-0" role="status">{{ tr('mark') }} · {{ tr('syncFailed') }}</p>

      <template v-if="state">
        <p v-if="ccy !== 'USD' && snap.at && (!snap.rates || !snap.rates[ccy] || snap.fxTime !== snap.at)" class="tw-notice tw-m-0">{{ tr('missingFx') }}</p>
        <small v-if="accounts.length && state.pending && !pendingFlow" class="tw-text-ink-secondary" role="status">{{ tr('previousData') }}</small>
        <section v-if="!accounts.length && syncing" class="tw-card tw-empty" role="status">
          <b>{{ tr('pending') }}</b><small>{{ tr('credential') }} · {{ state.credentials.length }}</small>
        </section>
        <section v-if="!accounts.length && !syncing" class="line tw-text-ink-secondary">
          <small>{{ tr('firstClose') }}</small>
          <button v-if="scopeAccounts.length || available.length || state.legacyCount || book.daily || book.paperNotifications?.daily" type="button" class="tw-link" @click="open('scope')">{{ tr('scope') }}</button>
        </section>

        <div v-if="accounts.length" class="tw-grid tw-grid-cols-[minmax(0,1fr)] tw-gap-4 lg:tw-grid-cols-2">
          <section class="tw-card tw-px-5 tw-py-4">
            <div class="line">
              <h2 class="tw-card-title">{{ tr('allocation') }}<metric-hint :label="tr('allocation')" :text="tr('totalHint')" /></h2>
              <select v-model="dimension" class="tw-field" :aria-label="tr('allocation')"><option v-for="k in ['category','market','currency','owner','sector','region','group']" :key="k" :value="k">{{ tr(k==='owner'?'account':k) }}</option></select>
            </div>
            <div v-if="hidden" class="tw-empty"><button type="button" class="tw-btn" @click="hidden=false">{{ tr('show') }}</button></div>
            <AllocationBar
              v-else-if="allocation.length"
              :key="dimension + ':' + paper"
              :items="allocation"
              :label="tr('allocation')"
              :money="money"
              :pct="pct" />
            <div v-else class="tw-empty">{{ tr('noData') }}</div>
          </section>

          <section class="tw-card tw-px-5 tw-py-4">
            <div class="line">
              <h2 class="tw-card-title">{{ tr('accounts') }} <span class="tw-text-xs tw-font-normal tw-text-ink-secondary">{{ ccy }}</span></h2>
              <div class="tw-flex tw-gap-4">
                <button type="button" class="tw-link" @click="go('manage')">{{ tr('manage') }}</button>
                <button type="button" class="tw-link" @click="open('scope')">{{ tr('manageAccounts') }}</button>
              </div>
            </div>
            <ul class="tw-m-0 tw-mt-3 tw-max-h-[320px] tw-list-none tw-overflow-auto tw-p-0">
              <li v-for="a in analysisAccounts" :key="a.id" class="tw-flex tw-items-center tw-border-t tw-border-line tw-py-1">
                <button
                  type="button"
                  class="tw-flex tw-min-w-0 tw-flex-1 tw-items-center tw-gap-3 tw-rounded tw-px-2 tw-py-1.5 tw-text-left hover:tw-bg-surface-hover"
                  :class="{ 'tw-bg-accent-soft': filter === a.id }"
                  :aria-pressed="filter === a.id"
                  @click="showAccount(a.id)">
                  <span class="tw-grid tw-h-[30px] tw-w-[30px] tw-shrink-0 tw-place-items-center tw-rounded tw-bg-surface-hover tw-text-xs tw-font-semibold" aria-hidden="true">
                    <provider-logo v-if="providers.get(a.id)" :provider="providers.get(a.id)" :size="18" /><template v-else>{{ accountLabel(a).slice(0, 1) }}</template>
                  </span>
                  <span class="tw-min-w-0 tw-flex-1">
                    <span class="tw-block tw-truncate">{{ accountLabel(a) }}</span>
                    <span class="tw-block tw-text-xs" :class="a.stale || a.partial ? 'tw-text-warning' : 'tw-text-ink-secondary'">{{ tr(accountStatus(a)) }}</span>
                  </span>
                  <b class="tw-shrink-0">{{ money(a.total) }}</b>
                </button>
                <button type="button" class="tw-btn tw-btn-icon quiet" :aria-label="tr('manageAccounts')+' · '+accountLabel(a)" :title="tr('manageAccounts')" @click="manageAccount(a)">
                  <a-icon type="setting" />
                </button>
              </li>
            </ul>
          </section>
        </div>

        <section v-if="accounts.length" ref="workspace" class="tw-card workspace">
          <div class="line tw-px-4 tw-py-3.5 md:tw-px-5">
            <nav class="switch"><button v-for="k in tabs" :key="k" type="button" :aria-pressed="tab===k" @click="tab=k">{{ tr(k) }}</button></nav>
            <div v-if="tab==='holdings'" class="row">
              <div class="switch">
                <button type="button" :aria-pressed="!aggregate" @click="aggregate=false">{{ tr('bySource') }}</button>
                <button type="button" :aria-pressed="aggregate" @click="aggregate=true">{{ tr('aggregate') }}</button>
              </div>
              <button type="button" class="tw-btn" :disabled="loading" @click="open('import')">{{ tr('import') }}</button>
              <button v-if="!mixed && effective.length" type="button" class="tw-btn" :disabled="loading || state.pending" @click="open('flow')">{{ tr('flow') }}</button>
            </div>
            <div v-if="tab==='journal'" class="row">
              <div v-if="fillAccounts.length" class="switch">
                <button type="button" :aria-pressed="!cashLog" @click="cashLog=false; flowSaved=false">{{ tr('fills') }}</button>
                <button type="button" :aria-pressed="cashLog" @click="cashLog=true">{{ tr('cashLog') }}</button>
              </div>
              <button v-if="effective.length" type="button" class="tw-btn" :disabled="loading || state.pending" @click="open('flow')">{{ tr('flow') }}</button>
            </div>
            <small v-if="tab==='performance' && paper && snap.paperDays && snap.paperDays.length" class="tw-text-ink-secondary">
              {{ tr('sampleAccounts') }} {{ snap.paperDays[snap.paperDays.length-1].scope.length }}/{{ counts[1] }}
            </small>
          </div>
          <template v-if="tab==='holdings'">
            <div class="line tw-px-4 tw-pb-3.5 md:tw-px-5">
              <div v-if="sections.length" class="tw-flex tw-flex-wrap tw-gap-1">
                <button type="button" class="chip" :aria-pressed="!category" @click="category = ''">{{ tr('all') }} <span>{{ rowCount }}</span></button>
                <button
                  v-for="s in sections"
                  :key="s.type"
                  type="button"
                  class="chip"
                  :aria-pressed="category===s.type"
                  @click="category=s.type">{{ typeLabel(s.type) }} <span>{{ s.rows.length }}</span></button>
              </div>
              <div class="row filters">
                <input v-model="search" type="search" class="tw-field" :placeholder="tr('search')" :aria-label="tr('search')" />
                <select v-model="filter" class="tw-field" :aria-label="tr('account')">
                  <option value="">{{ tr('allAccounts') }}</option>
                  <option v-for="a in analysisAccounts" :key="a.id" :value="a.id">{{ accountLabel(a) }} · {{ tr(a.paper?'signal':'live') }}</option>
                </select>
                <select v-if="portfolios.length" v-model="portfolio" class="tw-field" :aria-label="tr('group')">
                  <option value="">{{ tr('group') }}</option>
                  <option v-for="name in portfolios" :key="name">{{ name }}</option>
                </select>
              </div>
            </div>
            <div v-if="!visibleSections.length" class="tw-empty tw-border-t tw-border-line">
              {{ tr(syncing ? 'pending' : positions.length ? 'noMatch' : 'noData') }}
              <button v-if="positions.length" type="button" class="tw-link" @click="filter=''; category=''; search=''; portfolio=''">{{ tr('clearFilters') }}</button>
            </div>
            <PagedRows
              v-else
              :key="holdingPageKey"
              v-slot="{ items }"
              :rows="visibleSections"
              grouped
              :size="20"
              :tr="tr">
              <div class="tw-overflow-x-auto">
                <table class="lots">
                  <thead><tr>
                    <th>{{ tr('asset') }}</th><th>{{ tr('quantity') }}</th>
                    <th v-if="!aggregate">{{ tr('cost') }}</th><th v-if="!aggregate">{{ tr(category==='contracts' ? 'markPrice' : 'mark') }}</th>
                    <th>{{ tr(category==='contracts' ? 'notional' : visibleSections.some(s=>s.rows.some(r=>r.contract)) ? 'valueExposure' : 'value') }} · {{ ccy }}</th><th>{{ tr('profit') }} · {{ ccy }}</th>
                    <th v-if="!aggregate">{{ tr('actions') }}</th>
                  </tr></thead>
                  <tbody v-for="s in items" :key="s.type">
                    <tr class="group-head"><th :colspan="aggregate?4:7" scope="rowgroup">
                      <div class="line">
                        <span><i :style="{background:typeColor(s.type)}"/>{{ typeLabel(s.type) }} · {{ s.totalRows }}</span>
                        <span v-if="s.mixed">{{ tr('separate') }}</span>
                        <span v-else-if="s.value!=null">{{ s.incomplete ? tr('valued') + ' · ' : '' }}{{ money(s.value) }} {{ ccy }}</span>
                        <span v-else-if="s.notional!=null">{{ tr('notional') }}{{ s.partialNotional ? ' *' : '' }} · {{ money(s.notional) }} {{ ccy }}</span>
                        <span v-else>{{ tr('unpriced') }}</span>
                      </div>
                    </th></tr>
                    <tr v-for="(r,i) in s.rows" :key="s.type+i">
                      <td>
                        <div class="security">
                          <asset-logo :asset="r.market==='Cash' && ['USDT','USDC'].includes(r.symbol) ? {market:'Crypto',symbol:r.symbol} : r" />
                          <div>
                            <b>{{ r.symbol }}</b> <span v-if="r.paper" class="tw-tag tw-tag-warning">{{ tr('signal') }}</span> <em v-if="r.side==='short'" class="tw-tag tw-tag-loss">{{ tr('short') }}</em>
                            <small>{{ label(r.market) }} · {{ aggregate && r.count>1 ? tr('accounts')+' × '+r.count : r.owner }} {{ aggregate ? '' : r.group }}</small>
                          </div>
                        </div>
                      </td>
                      <td :data-key="tr('quantity')">{{ fmt(r.quantity,8) }}</td>
                      <td v-if="!aggregate" :data-key="tr('cost')">{{ fmt(r.cost,8) }}</td>
                      <td v-if="!aggregate" :data-key="tr(r.contract ? 'markPrice' : 'mark')">{{ r.market==='Cash' ? '—' : fmt(r.mark,8) }}<small v-if="r.market!=='Cash' && r.mark!=null">{{ r.currency }}</small>
                        <small v-if="r.market!=='Cash' && !hidden" class="quote-info">{{ quoteInfo(r) }}</small></td>
                      <td :data-key="tr(r.contract ? 'notional' : 'value')+' · '+ccy">
                        <template v-if="r.contract">
                          <b v-if="r.notional!=null">{{ money(r.notional) }}</b>
                          <small v-if="r.notional==null">{{ tr(r.mark==null ? 'noMark' : 'noMultiplier') }}</small>
                          <small v-else-if="!category">{{ tr('notional') }}</small>
                        </template>
                        <b v-else>{{ money(r.value) }}</b>
                      </td>
                      <td :data-key="tr('profit')+' · '+ccy" :class="tint(r.pnl)">{{ signed(r.pnl, money(r.pnl)) }}</td>
                      <td v-if="!aggregate" class="actions">
                        <template v-if="r.editable && !hidden && (!state.pending || book.positions.some(p=>p.id===r.id))">
                          <button class="tw-link" @click="open('save',book.positions.find(p=>p.id===r.id))">{{ tr('edit') }}</button>
                          <button class="tw-link minus" @click="open('delete',{id:r.id,name:r.symbol})">{{ tr('delete') }}</button>
                        </template>
                        <template v-if="markets.slice(0,6).includes(r.market)">
                          <button class="tw-link" @click="go('research',r)">{{ tr('research') }}</button>
                          <button class="tw-link" @click="go('chart',r)">{{ tr('chart') }}</button>
                        </template>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </PagedRows>
          </template>
          <div v-if="tab==='performance'" class="panel">
            <div v-if="hidden" class="tw-empty"><button type="button" class="tw-btn" @click="hidden=false">{{ tr('show') }}</button></div>
            <template v-else>
              <div class="performance-grid">
                <section class="tw-min-w-0">
                  <div class="line">
                    <h2 class="tw-card-title">{{ tr('trend') }}<metric-hint :label="tr('trend')" :text="tr('fxNote')" /></h2>
                    <div class="row">
                      <div class="switch"><button v-for="k in ['return','drawdown']" :key="k" type="button" :aria-pressed="mode===k" @click="mode=k">{{ tr(k) }}</button></div>
                      <select v-if="mode==='return'" v-model="benchmark" class="tw-field" :aria-label="tr('relative')"><option value="">{{ tr('none') }}</option><option>SPY</option><option>BTC</option></select>
                      <select v-model="period" class="tw-field" :aria-label="tr('period')"><option v-for="k in periods" :key="k" :value="k">{{ tr(k) }}</option></select>
                    </div>
                  </div>
                  <PortfolioChart
                    v-if="stats.series.length>1"
                    class="plot"
                    :series="stats.series"
                    :mode="mode"
                    :benchmark="benchmark"
                    :locale="locale"
                    :dark="dark"
                    :label="tr(mode)" />
                  <div v-else class="tw-empty plot"><b>{{ tr('emptyChart') }}</b><small>{{ tr('history') }}</small></div>
                  <div class="metrics">
                    <div><small>{{ tr('gain') }} · USD</small><strong :class="tint(stats.gain)">{{ signed(stats.gain, fmt(stats.gain)) }}</strong></div>
                    <div><small>TWR</small><strong :class="tint(stats.twr)">{{ signed(stats.twr, pct(stats.twr)) }}</strong></div>
                    <div><small>XIRR</small><strong>{{ pct(stats.irr) }}</strong></div>
                    <div><small>{{ tr('drawdown') }}</small><strong>{{ pct(stats.drawdown) }}</strong></div>
                  </div>
                </section>
                <section class="tw-min-w-0">
                  <h2 class="tw-card-title">{{ tr('calendar') }}<metric-hint :label="tr('calendar')" :text="tr(paper?'paperCalendar':'liveCalendar')" /></h2>
                  <ReturnCalendar
                    :history="paper ? (snap.paperDays || []) : state.history"
                    :paper-history="paper ? state.paperHistory : undefined"
                    :paper="paper"
                    :live-month="paper ? null : liveMonth"
                    :now="now"
                    :locale="locale"
                    :tr="tr" />
                </section>
              </div>
              <h2 class="tw-card-title tw-mt-6">{{ tr('contribution') }} · USD</h2>
              <PagedRows :key="'pnl-'+paper" v-slot="{ items }" :rows="comparison" :size="10" :tr="tr">
                <article v-for="r in items" :key="r.name" class="line"><b>{{ assetName(r.name) }}</b><span :class="tint(r.pnl)">{{ signed(r.pnl, fmt(r.pnl)) }}</span></article>
              </PagedRows>
            </template>
          </div>
          <div v-if="tab==='strategy'" class="panel">
            <div class="line"><p>{{ tr('strategyNote') }}</p><button type="button" class="tw-btn" @click="go('strategy')">{{ tr('run') }}</button></div>
            <label v-if="strategyList.residuals" class="check">
              <input v-model="showResiduals" type="checkbox"/>{{ tr('showResiduals', { count: strategyList.residuals }) }}
            </label>
            <PagedRows :key="'strategies-'+showResiduals" v-slot="{ items }" :rows="strategyList.items" :size="10" :tr="tr">
              <article v-for="s in items" :key="s.key + s.id + s.side" class="line strategy-row">
                <div>
                  <b>{{ s.name }}</b> <span class="tw-tag" :class="{'tw-tag-warning':s.account.paper}">{{ tr(s.account.paper?'signal':'live') }}</span>
                  <small>{{ accountLabel(s.account) }} · {{ label(s.assetType) }} · {{ s.symbol }}</small>
                </div>
                <div class="row">
                  <em v-if="s.status!=='running'" class="tw-tag tw-tag-warning">{{ tr('stillOpen') }}</em>
                  <em v-if="s.shared>1" class="tw-tag tw-tag-warning">{{ tr('overlap') }} × {{ s.shared }}</em>
                  <span>{{ label(s.side) }} · {{ fmt(s.quantity,s.quantity<0.000001?18:8) }}</span>
                  <button type="button" class="tw-btn" @click="showAccount(s.account.id, s.symbol)">{{ tr('holdings') }}</button>
                </div>
              </article>
            </PagedRows>
          </div>
          <div v-if="tab==='journal'" class="panel">
            <RecentFills
              v-if="!cashLog && fillAccounts.length"
              :key="String(paper)"
              :accounts="fillAccounts"
              :scope="paper?'paper':'live'"
              :tr="tr"
              :fmt="fmt"
              :account-label="accountLabel"
              :locale="locale" />
            <template v-else>
              <p v-if="flowSaved" role="status" class="plus">{{ tr('flowSaved') }} {{ pendingFlow ? tr('refreshingFlow') : '' }}</p>
              <p>{{ tr('flowPurpose') }}</p>
              <PagedRows
                :key="'journal-'+paper+'-'+state.version"
                v-slot="{ items }"
                :rows="journal"
                :scope="state.journalPaging ? (paper ? 'paper' : 'live') : ''"
                :tr="tr">
                <p v-if="!items.length">{{ tr('emptyJournal') }}</p>
                <article v-for="(event,i) in items" :key="i" class="line">
                  <div><b>{{ label(event.action || event.op) }}</b> {{ activityName(event) }}<small>{{ time(event.at) }}</small></div>
                  <b v-if="event.amount">{{ hidden ? '' : ['withdraw','fee'].includes(event.action) ? '−' : event.action==='transfer' ? '' : '+' }}{{ fmt(event.amount,8) }} {{ event.currency }}</b>
                  <b v-else-if="event.before || event.after">{{ fmt(event.before && event.before.quantity,8) }} → {{ fmt(event.after && event.after.quantity,8) }}</b>
                  <b v-else-if="event.count">{{ event.count }}</b>
                </article>
              </PagedRows>
            </template>
          </div>
        </section>
      </template>
      <dialog v-if="modal" ref="dialog" aria-labelledby="asset-head" @cancel.prevent="!loading && close()">
        <section v-if="modal==='scope'" class="scope-manager">
          <div class="line">
            <h2 id="asset-head">{{ tr('manageAccounts') }}<metric-hint :label="tr('scope')" :text="tr('dedup')" /></h2>
            <button type="button" class="icon" :aria-label="tr('close')" :disabled="loading" @click="close">×</button>
          </div>
          <div class="scope-body">
            <div class="row">
              <button v-if="available.length" @click="open('account',{ kind:'api', credential:available[0].id, name:available[0].name || available[0].exchange_id, paper:false })">{{ tr('restore') }}</button>
              <button class="primary" @click="go('manage')">{{ tr('manage') }}</button>
              <button @click="open('account')">{{ tr('newManual') }}</button>
            </div>
            <article v-for="a in scopeAccounts" :key="a.id" class="line">
              <div><b>{{ accountLabel(a) }}</b><template v-if="accountLabel(a) !== label(a.kind)"> · {{ label(a.kind) }}</template> {{ a.group }} <span v-if="a.enabled || a.kind==='manual'" class="tw-tag" :class="{'tw-tag-warning':paperAccount(a)}">{{ tr(paperAccount(a)?'signal':'live') }}</span>
                <small v-if="a.kind==='manual'">{{ tr(a.enabled ? 'manual' : 'excluded') }} · {{ tr('accountEntries',{count:manualCounts.get(a.id)||0}) }}</small>
                <small v-else>{{ tr(a.enabled ? accountStatus(a) : 'excluded') }} · {{ time(observed(a).observed) }}</small></div>
              <small v-if="observed(a).marginUSD!=null">{{ tr('marginEquity') }} · {{ money(observed(a).marginUSD) }} {{ ccy }}</small>
              <small v-else-if="Math.abs(observed(a).residual)>0.01">{{ tr('residual') }} · {{ money(observed(a).residual) }}</small>
              <div class="row">
                <button v-if="a.kind==='api'" class="link" @click="manageAccount(a)">{{ tr('manage') }}</button>
                <button v-if="a.enabled && a.kind==='manual'" @click="open('save',{account:a.id})">{{ tr('addPosition') }}</button>
                <button @click="open('rename',{id:a.id,name:a.name,group:a.group})">{{ tr('edit') }}</button>
                <button :disabled="loading" @click="run('toggle',{id:a.id})">{{ tr(a.enabled?'disable':'enable') }}</button>
                <button class="link minus" :disabled="loading" @click="open('removeAccount',{id:a.id,name:a.name,kind:a.kind,paper:paperAccount(a)})">{{ tr('removeAccount') }}</button>
              </div>
            </article>
            <article v-if="state.legacyCount" class="line"><b>{{ tr('legacy') }} · {{ state.legacyCount }}</b><button :disabled="loading" @click="run('legacy')">{{ tr(book.legacy?'disable':'enable') }}</button></article>
            <p v-if="issueKey" class="tw-notice" role="alert">{{ tr(issueKey) }}</p>
          </div>
        </section>
        <form v-else @submit.prevent="submit">
          <div class="line"><h2 id="asset-head">{{ tr(modal==='settings'? 'dailyEntry' : modal==='save'?(form.id?'edit':'addPosition'):modal==='account'?(form.kind==='api'?'restore':'newManual'):modal) }}</h2>
            <button type="button" class="icon" :disabled="loading" :aria-label="tr('close')" @click="close">×</button></div>
          <div class="form-scroll">
            <fieldset :disabled="loading">
              <template v-if="modal==='account' || modal==='rename'">
                <label>{{ tr('name') }}<input v-model.trim="form.name" required maxlength="64"/></label>
                <label>{{ tr('group') }}<input v-model.trim="form.group" maxlength="64" :placeholder="tr('optional')"/></label>
                <template v-if="form.kind==='api'">
                  <label>{{ tr('credential') }}<select v-model="form.credential" required @change="form.name = bindingName(form.credential)"><option value="" disabled>—</option><option v-for="a in available" :key="a.id" :value="a.id">{{ a.exchange_id }} · {{ a.name }}</option></select></label>
                  <button type="button" class="link" @click="go('manage')">{{ tr('manage') }}</button>
                  <label v-if="manual.length">{{ tr('replace') }}<select v-model="form.replace"><option value="">{{ tr('none') }}</option><option v-for="a in manual" :key="a.id" :value="a.id">{{ a.name }}</option></select></label>
                  <small>{{ tr('dedup') }}</small>
                </template>
                <label v-if="modal==='account' && form.kind==='manual'" class="check"><input v-model="form.paper" type="checkbox"/>{{ tr('paper') }}</label>
              </template>
              <div
                v-if="addingPosition"
                class="entry-tabs"
                role="tablist"
                :aria-label="tr('addPosition')"
                @keydown.left.prevent="selectEntryTab(!picture)"
                @keydown.right.prevent="selectEntryTab(!picture)">
                <button
                  v-for="(key,i) in ['manualAction','screenshotTab']"
                  :id="'entry-'+key"
                  :key="key"
                  type="button"
                  role="tab"
                  :aria-controls="'entry-panel-'+key"
                  :aria-selected="picture===!!i"
                  :tabindex="picture===!!i ? 0 : -1"
                  @click="selectEntryTab(!!i)">{{ tr(key) }}</button>
              </div>
              <template v-if="['save','import','flow'].includes(modal)">
                <div v-if="!mixed && (modal==='save' || modal==='import') && !form.id" class="switch">
                  <button
                    v-for="(k,i) in ['live','signal']"
                    :key="k"
                    type="button"
                    :aria-pressed="paper===!!i"
                    @click="switchEntry(!!i)">{{ tr(k) }}</button>
                </div>
                <div v-else class="entry-scope">
                  <b v-if="addingPosition && writable.length===1">{{ accountLabel(writable[0]) }} · {{ tr(paper ? 'signal' : 'live') }}</b>
                  <b v-else>{{ tr(paper ? 'paper' : 'actual') }}</b> · {{ tr('manualNote') }}
                </div>
                <label v-if="form.newAccount!==undefined">{{ tr('name') }}<input v-model.trim="form.newAccount" required maxlength="64"/></label>
                <label v-else-if="!addingPosition || !mixed || writable.length!==1">{{ tr('account') }}<select v-model="form.account" required @change="issueKey=''; form.action='deposit'; form.to=''"><option v-for="a in modal==='flow'?effective:writable" :key="a.id" :value="a.id">{{ accountLabel(a) }} · {{ tr(paperAccount(a)?'signal':'live') }}</option></select></label>
              </template>
              <div
                v-if="modal==='save' && !picture"
                id="entry-panel-manualAction"
                :role="addingPosition ? 'tabpanel' : null"
                :aria-labelledby="addingPosition ? 'entry-manualAction' : null"
                class="fields">
                <label>{{ tr('market') }}<select v-model="form.market" @change="form.currency=({CNStock:'CNY',HKStock:'HKD',Crypto:'USDT'})[form.market]||'USD'"><option v-for="k in markets" :key="k" :value="k">{{ tr(k) }}</option></select></label>
                <label v-if="form.market==='Cash'">{{ tr('currency') }}<select v-model="form.currency"><option v-for="k in currencies" :key="k">{{ k }}</option></select></label>
                <label v-else>{{ tr('symbol') }}<input v-model.trim="form.symbol" required maxlength="44"/></label>
                <label :class="{wide:form.market==='Cash'}">{{ tr('quantity') }}<input
                  v-model="form.quantity"
                  type="number"
                  step="any"
                  min="0"
                  inputmode="decimal"
                  required/></label>
                <label v-if="form.market!=='Cash'">{{ tr('cost') }} · {{ form.currency }}<input
                  v-model="form.cost"
                  type="number"
                  step="any"
                  min="0"
                  inputmode="decimal"
                  :placeholder="tr('optional')"/></label>
                <small v-if="form.market!=='Cash'" class="wide">{{ ['Fund','Other'].includes(form.market) ? tr('unpriced') : tr('priceTip') }}</small>
                <details class="wide entry-options" :open="form.side==='short'">
                  <summary>{{ tr('entryOptions') }}</summary>
                  <div class="fields">
                    <template v-if="form.market!=='Cash'">
                      <label v-if="!quoteCurrencies[form.market] || quoteCurrencies[form.market]!==form.currency">{{ tr('currency') }}<select v-model="form.currency"><option v-for="k in currencies" :key="k">{{ k }}</option></select></label>
                      <label>{{ tr('side') }}<select v-model="form.side"><option v-for="k in ['long','short']" :key="k" :value="k">{{ tr(k) }}</option></select></label>
                      <label>{{ tr('sector') }}<input v-model.trim="form.sector" maxlength="64" :placeholder="tr('optional')"/></label>

                    </template>
                    <label>{{ tr('group') }}<input v-model.trim="form.group" maxlength="64" :placeholder="tr('optional')"/></label>
                    <label>{{ tr('date') }}<input v-model="form.date" type="date"/></label>
                    <label class="wide">{{ tr('note') }}<input v-model.trim="form.note" maxlength="256"/></label>
                  </div>
                </details>
              </div>
              <div
                v-if="importing"
                id="entry-panel-screenshotTab"
                :role="addingPosition ? 'tabpanel' : null"
                :aria-labelledby="addingPosition ? 'entry-screenshotTab' : null">
                <ImportReview
                  :tr="tr"
                  :image="image"
                  :consent="form.consent"
                  :picture="picture"
                  :rows="rows"
                  :preview="preview"
                  :busy="loading"
                  @file="upload"
                  @approve="form.consent=$event"
                  @read="run('extract')"
                  @remove="rows.splice($event,1)"
                  @edit="editImport"
                  @reset="resetImport" />
              </div>
              <template v-if="modal==='flow'">
                <small>{{ tr('flowNote') }}</small>
                <label>{{ tr('action') }}<select v-model="form.action"><option v-for="k in flowActions" :key="k" :value="k">{{ tr(k) }}</option></select></label>
                <label v-if="form.action==='transfer'">{{ tr('to') }}<select v-model="form.to" required><option value="" disabled>—</option><option v-for="a in effective.filter(a=>a.kind==='manual' && a.id!==form.account)" :key="a.id" :value="a.id">{{ a.name }}</option></select></label>
                <label>{{ tr('currency') }}<select v-model="form.currency"><option v-for="k in currencies" :key="k">{{ k }}</option></select></label>
                <label>{{ tr('amount') }}<input
                  v-model="form.amount"
                  type="number"
                  required
                  min="0"
                  step="any"
                  inputmode="decimal"/></label>
              </template>
              <template v-if="modal==='settings'">
                <section class="notice-group daily-group" aria-labelledby="daily-title">
                  <h3 id="daily-title">{{ tr('daily') }}</h3>
                  <small>{{ tr('notifications', { time: reportTime }) }}</small>
                  <div class="daily-options">
                    <label v-for="(prefs,i) in [form,form.paperNotifications]" :key="i" class="check" :class="{selected:prefs.daily}">
                      <input v-model="prefs.daily" type="checkbox" :aria-label="tr(i?'signal':'live')+' '+tr('daily')" :disabled="!counts[i] && !preferences[i].daily"/>
                      <span>{{ tr(i?'signal':'live') }} · {{ counts[i] }}</span>
                    </label>
                  </div>
                  <small>{{ tr('dailyBilling') }}</small>
                  <label v-if="needsConsent" class="check daily-consent"><input v-model="form.consent" type="checkbox" required/>{{ tr('dailyConsent') }}</label>
                  <template v-if="!hidden">
                    <details v-for="(report,i) in reports" v-show="report.at" :key="i">
                      <summary>{{ tr(i?'signal':'live') }} · {{ tr('report') }} · {{ time(report.at) }}</summary>
                      <p class="report">{{ report.text || tr('unavailable') }}</p>
                    </details>
                  </template>
                </section>
                <section class="notice-group" aria-labelledby="channels-title">
                  <h3 id="channels-title">{{ tr('reportChannels') }}</h3>
                  <div class="daily-options channel-options">
                    <label
                      v-for="channel in channelOptions"
                      :key="channel.id"
                      class="check"
                      :class="{selected:form.reportChannels.includes(channel.id), unavailable:!channel.enabled}">
                      <input
                        v-model="form.reportChannels"
                        type="checkbox"
                        :value="channel.id"
                        :disabled="!channel.enabled && !form.reportChannels.includes(channel.id)"/>
                      <span>{{ tr('channel_' + channel.id) }}</span>
                    </label>
                  </div>
                  <small>{{ tr('channelHint') }}</small>
                </section>
              </template>
              <template v-if="modal==='removeAccount' && form.kind==='manual'">
                <b>{{ form.name }} · {{ tr(form.paper?'signal':'live') }}</b>
                <p>{{ tr('accountEntries',{count:removalRows.length}) }}</p>
                <template v-if="removalRows.length">
                  <ul class="removal-list">
                    <li v-for="r in removalRows" :key="r.id">{{ label(r.market) }} · {{ r.symbol }} · {{ fmt(r.quantity,8) }}</li>
                  </ul>
                  <label class="check"><input v-model="form.confirmPositions" type="checkbox" required/>{{ tr('removeEntries') }}</label>
                </template>
              </template>
              <p v-else-if="['removeAccount','delete'].includes(modal)">{{ form.name }} · {{ tr('confirm') }}</p>
              <label v-if="lastEntryAccount" class="check">
                <input v-model="form.removeEmptyAccount" type="checkbox"/>
                {{ tr('removeEmptyAccount',{name:lastEntryAccount.name}) }} · {{ tr(lastEntryAccount.paper?'signal':'live') }}
              </label>
              <small v-if="!['settings','flow','rename'].includes(modal) && !(modal==='save' && form.id)">{{ tr('history') }}</small>
            </fieldset>
          </div>
          <p v-if="issueKey" class="tw-notice" role="alert">{{ tr(issueKey) }}</p>
          <footer class="row"><button type="button" :disabled="loading" @click="close">{{ tr('cancel') }}</button>
            <button v-if="!importing || rows.length" class="primary" type="submit" :disabled="loading || (removalRows.length>0 && !form.confirmPositions) || (modal==='settings' && needsConsent && !form.consent) || (importing && !canImport)">{{ tr(loading?'pending':importing?'confirmImport':modal==='removeAccount'?'removeAccount':modal==='delete'?'delete':'save') }}</button></footer>
        </form>
      </dialog>
    </div>
  </div>
</template>

<script>
import dashboard from './dashboard'
export default dashboard
</script>

<style scoped src="./style.css"></style>
