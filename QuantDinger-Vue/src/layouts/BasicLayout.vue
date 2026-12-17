<template>
  <div
    :class="['basic-layout-wrapper', settings.theme, { 'basic-layout-wrapper--multi-tab': multiTab }]"
    :style="{ '--qd-sider-width': proLayoutSettings.siderWidth + 'px' }"
  >
    <pro-layout
      :menus="menus"
      :collapsed="collapsed"
      :mediaQuery="query"
      :isMobile="isMobile"
      :handleMediaQuery="handleMediaQuery"
      :handleCollapse="handleCollapse"
      :menuRender="renderSponsoredMenu"
      :i18nRender="i18nRender"
      v-bind="proLayoutSettings"
    >

      <template #menuHeaderRender>
        <div class="sidebar-logo-wrapper" :class="{ 'sidebar-logo-wrapper--collapsed': collapsed && !isMobile }">
          <brand-identity
            :name="brandName"
            :theme="settings.theme"
            :compact="collapsed && !isMobile"
            :wide-logo="currentRemoteLogo"
            :compact-logo="collapsedRemoteLogo"
          />
        </div>
      </template>
      <template #headerContentRender>
        <div class="layout-page-context">
          <span class="layout-page-context__title">{{ currentPageTitle }}</span>
          <a-tooltip :title="$t('menu.header.refreshPage')">
            <button
              type="button"
              class="layout-page-context__refresh"
              :aria-label="$t('menu.header.refreshPage')"
              @click="handleRefresh"
            >
              <a-icon type="reload" />
            </button>
          </a-tooltip>
        </div>
      </template>

      <a-modal :visible="showLegalModal" :footer="null" :title="$t('menu.footer.userAgreement')" @cancel="showLegalModal = false" :width="800">
        <div style="max-height: 60vh; overflow: auto; white-space: pre-wrap; line-height: 1.8; padding: 16px;">
          {{ menuFooterConfig.legal.user_agreement_text || $t('user.login.legal.content') }}
        </div>
        <div style="margin-top: 12px; text-align: right;">
          <a-button type="primary" @click="showLegalModal = false">{{ $t('common.ok') }}</a-button>
        </div>
      </a-modal>

      <a-modal :visible="showPrivacyModal" :footer="null" :title="$t('menu.footer.privacyPolicy')" @cancel="showPrivacyModal = false" :width="800">
        <div style="max-height: 60vh; overflow: auto; white-space: pre-wrap; line-height: 1.8; padding: 16px;">
          {{ menuFooterConfig.legal.privacy_policy_text || $t('user.login.privacy.content') }}
        </div>
        <div style="margin-top: 12px; text-align: right;">
          <a-button type="primary" @click="showPrivacyModal = false">{{ $t('common.ok') }}</a-button>
        </div>
      </a-modal>

      <setting-drawer ref="settingDrawer" :settings="settings" @change="handleSettingChange">
        <div class="setting-drawer-support">
          <div class="support-grid">
            <div class="support-block">
              <div class="support-title">{{ $t('menu.footer.contactUs') }}</div>
              <div class="support-links">
                <a :href="menuFooterConfig.contact.support_url" target="_blank" rel="noopener noreferrer">{{ $t('menu.footer.support') }}</a>
                <span class="separator">|</span>
                <a :href="menuFooterConfig.contact.feature_request_url" target="_blank" rel="noopener noreferrer">{{ $t('menu.footer.featureRequest') }}</a>
              </div>
            </div>
            <div class="support-block">
              <div class="support-title">{{ $t('menu.footer.getSupport') }}</div>
              <div class="support-links">
                <a :href="'mailto:' + menuFooterConfig.contact.email">{{ $t('menu.footer.email') }}</a>
                <span class="separator">|</span>
                <a :href="menuFooterConfig.contact.live_chat_url" target="_blank" rel="noopener noreferrer">{{ $t('menu.footer.liveChat') }}</a>
              </div>
            </div>
          </div>
          <div class="support-block support-block--social" v-if="menuFooterConfig.social_accounts && menuFooterConfig.social_accounts.length > 0">
            <div class="support-title">{{ $t('menu.footer.socialAccounts') }}</div>
            <div class="support-socials">
              <a
                v-for="(account, index) in menuFooterConfig.social_accounts"
                :key="index"
                :href="account.url"
                target="_blank"
                rel="noopener noreferrer"
                :title="account.name"
                :aria-label="account.name"
                class="support-social"
              >
                <Icon :icon="`simple-icons:${account.icon}`" />
              </a>
            </div>
          </div>
          <div class="support-legal">
            <a
              v-if="menuFooterConfig.legal.user_agreement_url"
              :href="menuFooterConfig.legal.user_agreement_url"
              target="_blank"
              rel="noopener noreferrer"
            >{{ $t('menu.footer.userAgreement') }}</a>
            <a v-else @click="showLegalModal = true">{{ $t('menu.footer.userAgreement') }}</a>
            <span class="separator">&</span>
            <a
              v-if="menuFooterConfig.legal.privacy_policy_url"
              :href="menuFooterConfig.legal.privacy_policy_url"
              target="_blank"
              rel="noopener noreferrer"
            >{{ $t('menu.footer.privacyPolicy') }}</a>
            <a v-else @click="showPrivacyModal = true">{{ $t('menu.footer.privacyPolicy') }}</a>
          </div>
          <div class="support-meta">
            <div class="support-copy">{{ menuFooterConfig.copyright }}</div>
            <div class="support-version">V{{ appVersion }}</div>
          </div>
        </div>
      </setting-drawer>
      <template #rightContentRender>
        <div class="layout-top-actions">
          <a-dropdown
            v-if="showTopAdminShortcut"
            placement="bottomRight"
            overlayClassName="top-admin-shortcut-dropdown"
          >
            <button
              class="top-admin-shortcut"
              :class="{ 'top-admin-shortcut--active': topAdminShortcutActive }"
              type="button"
              :aria-label="topAdminTitle"
            >
              <a-icon type="setting" />
              <span>{{ topAdminTitle }}</span>
              <a-icon type="down" class="top-admin-shortcut__arrow" />
            </button>
            <a-menu slot="overlay" :selected-keys="[$route.path]" @click="handleTopAdminMenuClick">
              <a-menu-item v-for="route in topAdminRoutes" :key="route.path">
                <a-icon :type="(route.meta && route.meta.icon) || 'setting'" />
                <span>{{ route.meta && route.meta.title ? $t(route.meta.title) : route.name }}</span>
              </a-menu-item>
            </a-menu>
          </a-dropdown>
          <right-content :top-menu="settings.layout === 'topmenu'" :is-mobile="isMobile" :theme="settings.theme" />
        </div>
      </template>
      <!-- custom footer removed -->
      <template #footerRender>
        <div style="display: none;"></div>
      </template>
      <multi-tab v-if="multiTab" />
      <div class="basic-route-view-shell">
        <route-view :key="refreshKey" :keep-alive="multiTab" />
      </div>
    </pro-layout>

    <button
      v-if="isMobile && !collapsed"
      type="button"
      class="mobile-menu-close"
      :aria-label="$t('common.close')"
      @click="closeMobileMenu"
    >
      <a-icon type="close" />
    </button>
  </div>
</template>

<script>
import { updateTheme } from '@/components/SettingDrawer/settingConfig'
import { i18nRender } from '@/locales'
import { mapState } from 'vuex'
import {
  CONTENT_WIDTH_TYPE,
  SIDEBAR_TYPE,
  TOGGLE_MOBILE_TYPE,
  TOGGLE_NAV_THEME,
  TOGGLE_LAYOUT,
  TOGGLE_FIXED_HEADER,
  TOGGLE_FIXED_SIDEBAR,
  TOGGLE_CONTENT_WIDTH,
  TOGGLE_HIDE_HEADER,
  TOGGLE_COLOR,
  TOGGLE_WEAK,
  TOGGLE_MULTI_TAB
} from '@/store/mutation-types'

import defaultSettings from '@/config/defaultSettings'
import RightContent from '@/components/GlobalHeader/RightContent'
import SettingDrawer from '@/components/SettingDrawer/SettingDrawer'
import MultiTab from '@/components/MultiTab'
import BrandIdentity from '@/components/BrandIdentity'
import BaseMenu from '@ant-design-vue/pro-layout/es/components/RouteMenu'
import AdvertisementSlot from '@/components/AdvertisementSlot.vue'
import { showSidebarAdvertisement } from '@/utils/advertisements.mjs'
import RouteView from './RouteView'
import { Icon } from '@iconify/vue2'

export default {
  name: 'BasicLayout',
  components: {
    SettingDrawer,
    RightContent,
    MultiTab,
    BrandIdentity,
    RouteView,
    Icon
    // GlobalFooter,
    // Ads
  },
  data () {
    return {
      // preview.pro.antdv.com only use.
      isProPreviewSite: process.env.VUE_APP_PREVIEW === 'true' && process.env.NODE_ENV !== 'development',
      // end
      isDev: process.env.NODE_ENV === 'development' || process.env.VUE_APP_PREVIEW === 'true',

      // base - menus moved to computed property
      collapsed: this.$store.state.app.sideCollapsed,
      title: defaultSettings.title,
      settings: {
        layout: defaultSettings.layout, // 'sidemenu', 'topmenu'
        // CONTENT_WIDTH_TYPE
        contentWidth: defaultSettings.layout === 'sidemenu' ? CONTENT_WIDTH_TYPE.Fluid : defaultSettings.contentWidth,
        theme: defaultSettings.navTheme,
        primaryColor: defaultSettings.primaryColor,
        fixedHeader: defaultSettings.fixedHeader,
        fixSiderbar: defaultSettings.fixSiderbar,
        colorWeak: defaultSettings.colorWeak,

        hideHintAlert: false,
        hideCopyButton: false
      },
      query: {},

      isMobile: false,
      showLegalModal: false,
      showPrivacyModal: false,
      refreshKey: 0,
      isInitialThemeColorLoad: true
    }
  },
  computed: {
    ...mapState({
      mainMenu: state => state.permission.addRouters,
      brandConfig: state => state.brand.config,
      multiTab: state => state.app.multiTab
    }),
    menus () {
      const routes = this.mainMenu.find(item => item.path === '/')
      const children = (routes && routes.children) || []
      if (this.settings.layout !== 'topmenu') {
        return this.buildSideMenu(children)
      }
      return this.buildTopMenuGroups(children)
    },
    proLayoutSettings () {
      const theme = this.settings.theme === 'realdark'
        ? 'dark'
        : (this.settings.theme === 'dark' ? 'dark' : 'light')
      return {
        ...this.settings,
        theme,
        siderWidth: 216,
        collapsedWidth: 70
      }
    },
    currentPageTitle () {
      const title = this.$route && this.$route.meta && this.$route.meta.title
      if (!title) return this.title
      return this.$te && this.$te(title) ? this.$t(title) : title
    },
    menuFooterConfig () {
      return this.brandConfig
    },
    appVersion () {
      return defaultSettings.appVersion
    },
    brandName () {
      return (this.brandConfig && this.brandConfig.app_name) || defaultSettings.title
    },
    currentRemoteLogo () {
      const theme = this.settings.theme
      const isDark = theme === 'dark' || theme === 'realdark'
      return isDark
        ? (this.brandConfig.logos && this.brandConfig.logos.dark)
        : (this.brandConfig.logos && this.brandConfig.logos.light)
    },
    collapsedRemoteLogo () {
      return (this.brandConfig.logos && this.brandConfig.logos.collapsed) || ''
    },
    topAdminPaths () {
      return ['/user-manage', '/agent-tokens', '/ai-skills', '/settings']
    },
    topAdminRoutes () {
      const routes = this.mainMenu.find(item => item.path === '/')
      const children = (routes && routes.children) || []
      const routeMap = children.reduce((map, route) => {
        map[route.path] = route
        return map
      }, {})
      return this.topAdminPaths
        .map(path => routeMap[path])
        .filter(route => route && !route.hidden)
    },
    showTopAdminShortcut () {
      return this.settings.layout === 'topmenu' && !this.isMobile && this.topAdminRoutes.length > 0
    },
    topAdminTitle () {
      return this.$t('menu.group.admin') || this.$t('menu.settings') || 'Admin'
    },
    topAdminShortcutActive () {
      return this.topAdminRoutes.some(route => this.$route.path === route.path)
    },
    activeTopMenuKey () {
      const match = this.menus.find(route => {
        if (route.path === this.$route.path) return true
        const children = route.children || []
        return children.some(child => child.path === this.$route.path)
      })
      return match ? match.path : this.$route.path
    }
  },
  created () {
    // menus is now a computed property - no need to set here
    this.settings.theme = this.$store.state.app.theme
    this.settings.primaryColor = this.$store.state.app.color || defaultSettings.primaryColor
    this.$watch('collapsed', () => {
      this.$store.commit(SIDEBAR_TYPE, this.collapsed)
    })
    this.$watch('isMobile', () => {
      this.$store.commit(TOGGLE_MOBILE_TYPE, this.isMobile)
    })
    this.$watch('$store.state.app.theme', (val) => {
      this.settings.theme = val
      if (val === 'dark' || val === 'realdark') {
        document.body.classList.add('dark')
        document.body.classList.toggle('realdark', val === 'realdark')
        document.body.classList.remove('light')
      } else {
        document.body.classList.remove('dark')
        document.body.classList.remove('realdark')
        document.body.classList.add('light')
      }
    }, { immediate: true })
    this.$watch('$store.state.app.color', (val) => {
      if (val) {
        this.settings.primaryColor = val
        document.documentElement.style.setProperty('--primary-color', val)
        updateTheme(val, this.isInitialThemeColorLoad)
        if (this.isInitialThemeColorLoad) {
          this.isInitialThemeColorLoad = false
        }
      }
    }, { immediate: true })
    this.$watch('settings.theme', (val) => {
      if (val === 'dark' || val === 'realdark') {
        document.body.classList.add('dark')
        document.body.classList.toggle('realdark', val === 'realdark')
        document.body.classList.remove('light')
      } else {
        document.body.classList.remove('dark')
        document.body.classList.remove('realdark')
        document.body.classList.add('light')
      }
    }, { immediate: true })
  },
  watch: {
    '$route.path' () {
      if (this.isMobile) this.closeMobileMenu()
    }
  },
  mounted () {
    const userAgent = navigator.userAgent
    if (userAgent.indexOf('Edge') > -1) {
      this.$nextTick(() => {
        this.collapsed = !this.collapsed
        setTimeout(() => {
          this.collapsed = !this.collapsed
        }, 16)
      })
    }

    // first update color
    // TIPS: THEME COLOR HANDLER!! PLEASE CHECK THAT!!

    this.$root.$on('show-setting-drawer', () => {
      if (this.$refs.settingDrawer) {
        this.$refs.settingDrawer.showDrawer()
      }
    })
  },
  beforeDestroy () {
    this.$root.$off('show-setting-drawer')
  },
  methods: {
    renderSponsoredMenu (h, props) {
      const show = !this.collapsed && !this.isMobile && showSidebarAdvertisement(this.brandConfig.advertisements)
      const listeners = Object.fromEntries(Object.entries({
        openChange: props.openChange, select: props.select, click: props.menuClick
      }).filter(([, handler]) => typeof handler === 'function'))
      return h('div', { class: 'workspace-menu' }, [
        h('div', { class: 'workspace-menu__navigation' }, this.groupSideMenu(props.menus).map(group => h('div', {
          key: group.key,
          class: 'workspace-menu__group'
        }, [
          group.title ? h('p', { class: 'workspace-menu__group-title', attrs: { title: group.title } }, [group.title]) : null,
          h(BaseMenu, { props: { ...props, menus: group.menus }, on: listeners })
        ]))),
        show ? h('div', { class: 'workspace-menu__banner' }, [h(AdvertisementSlot, { props: { position: 'sidebar' } })]) : null
      ])
    },
    i18nRender (key) {
      const label = i18nRender(key)
      return this.$createElement('span', {
        class: 'sidebar-menu-label',
        attrs: {
          title: label
        }
      }, [label])
    },
    buildSideMenu (routes) {
      const order = [
        '/portfolio',
        '/ai-asset-analysis',
        '/indicator-community',
        '/indicator-ide',
        '/strategy-ide',
        '/backtest-center',
        '/strategy-center',
        '/multi-agent',
        '/broker-accounts',
        '/billing',
        '/profile',
        '/user-manage',
        '/agent-tokens',
        '/ai-skills',
        '/settings'
      ]
      const priorities = order.reduce((result, path, index) => {
        result[path] = index
        return result
      }, {})
      return routes.slice().sort((left, right) => {
        const leftPriority = priorities[left.path] ?? Number.MAX_SAFE_INTEGER
        const rightPriority = priorities[right.path] ?? Number.MAX_SAFE_INTEGER
        return leftPriority - rightPriority
      })
    },
    // Labels only: entries, order and permissions stay as buildSideMenu() returns them.
    groupSideMenu (routes) {
      const groups = [
        { key: 'overview', paths: ['/portfolio', '/ai-asset-analysis'] },
        { key: 'strategyLab', title: 'menu.group.strategyLab', paths: ['/indicator-community', '/indicator-ide', '/strategy-ide', '/backtest-center'] },
        { key: 'autoTrading', title: 'menu.group.autoTrading', paths: ['/strategy-center', '/multi-agent', '/broker-accounts'] },
        { key: 'account', title: 'menu.group.account', paths: ['/billing', '/profile'] },
        { key: 'admin', title: 'menu.group.admin', paths: ['/user-manage', '/agent-tokens', '/ai-skills', '/settings'] }
      ].map(group => ({ ...group, title: group.title && this.$t(group.title), menus: [] }))
      const more = { key: 'more', menus: [] }
      ;(routes || []).filter(route => route && !route.hidden).forEach(route => {
        (groups.find(group => group.paths.includes(route.path)) || more).menus.push(route)
      })
      return groups.concat(more).filter(group => group.menus.length)
    },
    buildTopMenuGroups (routes) {
      const accountMenuPaths = ['/billing', '/profile']
      const topAdminMenuPaths = ['/user-manage', '/agent-tokens', '/ai-skills', '/settings']
      const visibleRoutes = routes.filter(route => {
        return !route.hidden &&
          !accountMenuPaths.includes(route.path)
      })
      const groups = [
        {
          name: 'MenuGroupAssets',
          path: '/menu-group/assets',
          title: this.$t('menu.dashboard.portfolio'),
          icon: 'pie-chart',
          paths: ['/portfolio'],
          singleAsItem: true
        },
        {
          name: 'MenuGroupAI',
          path: '/menu-group/ai-workspace',
          title: this.$t('menu.group.aiWorkspace') || 'AI Workspace',
          icon: 'thunderbolt',
          paths: ['/ai-asset-analysis'],
          singleAsItem: true
        },
        {
          name: 'MenuGroupCommunity',
          path: '/menu-group/indicator-community',
          title: this.$t('menu.dashboard.community') || 'Marketplace',
          icon: 'shop',
          paths: ['/indicator-community'],
          singleAsItem: true
        },
        {
          name: 'MenuGroupIndicator',
          path: '/menu-group/indicator-chart',
          title: this.$t('menu.dashboard.indicatorIde') || 'Indicators',
          icon: 'line-chart',
          paths: ['/indicator-ide'],
          singleAsItem: true
        },
        {
          name: 'MenuGroupStrategy',
          path: '/menu-group/strategy-lab',
          title: this.$t('menu.group.strategyLab') || 'Strategy Lab',
          icon: 'experiment',
          paths: ['/strategy-ide'],
          singleAsItem: true
        },
        {
          name: 'MenuGroupBacktest',
          path: '/menu-group/backtest-center',
          title: this.$t('menu.dashboard.backtestCenter') || 'Backtest Center',
          icon: 'bar-chart',
          paths: ['/backtest-center'],
          singleAsItem: true
        },
        {
          name: 'MenuGroupLiveMonitor',
          path: '/menu-group/live-monitor',
          title: this.$t('menu.dashboard.strategyCenter') || 'Live Monitor',
          icon: 'fund',
          paths: ['/strategy-center'],
          singleAsItem: true
        },
        {
          name: 'MenuGroupTrading',
          path: '/menu-group/auto-trading',
          title: this.$t('menu.dashboard.brokerAccounts'),
          icon: 'bank',
          paths: ['/broker-accounts'],
          singleAsItem: true
        }
      ]
      const routeMap = visibleRoutes.reduce((map, route) => {
        map[route.path] = route
        return map
      }, {})
      const used = new Set()
      const groupedRoutes = groups
        .map(group => {
          const children = group.paths
            .map(path => routeMap[path])
            .filter(Boolean)
            .map(route => {
              used.add(route.path)
              return { ...route }
            })
          if (!children.length) return null
          if (group.singleAsItem && children.length === 1) {
            return children[0]
          }
          return {
            path: group.path,
            name: group.name,
            redirect: children[0].path,
            meta: {
              title: group.title,
              icon: group.icon,
              permission: children.reduce((list, route) => {
                const perms = (route.meta && route.meta.permission) || []
                perms.forEach(permission => {
                  if (!list.includes(permission)) list.push(permission)
                })
                return list
              }, [])
            },
            children
          }
        })
        .filter(Boolean)
      topAdminMenuPaths.forEach(path => used.add(path))
      const leftovers = visibleRoutes.filter(route => !used.has(route.path))
      return groupedRoutes.concat(leftovers)
    },
    handleTopAdminMenuClick ({ key }) {
      if (!key || key === this.$route.path) return
      this.$router.push({ path: key }).catch(() => {})
    },
    resolveMenuTitle (route) {
      const title = (route && route.meta && route.meta.title) || (route && route.title) || (route && route.name) || ''
      if (!title) return ''
      return this.$te && this.$te(title) ? this.$t(title) : title
    },
    handleRefresh () {
      this.refreshKey += 1
    },
    handleMediaQuery (val) {
      this.query = val
      if (this.isMobile && !val['screen-xs']) {
        this.isMobile = false
        this.collapsed = !!this._desktopCollapsed
        return
      }
      if (!this.isMobile && val['screen-xs']) {
        this.isMobile = true
        // On phones `collapsed` drives the drawer: start closed, restore on exit.
        this._desktopCollapsed = this.collapsed
        this.collapsed = true
        this.settings.contentWidth = CONTENT_WIDTH_TYPE.Fluid
        // this.settings.fixSiderbar = false
      }
    },
    handleCollapse (val) {
      this.collapsed = val
    },
    closeMobileMenu () {
      this.handleCollapse(true)
    },
    handleSettingChange ({ type, value }) {
      type && (this.settings[type] = value)
      switch (type) {
        case 'theme':
          this.$store.commit(TOGGLE_NAV_THEME, value)
          break
        case 'primaryColor':
          this.$store.commit(TOGGLE_COLOR, value)
          break
        case 'layout':
          this.$store.commit(TOGGLE_LAYOUT, value)
          if (value === 'sidemenu') {
            this.settings.contentWidth = CONTENT_WIDTH_TYPE.Fluid
          } else {
            this.settings.fixSiderbar = false
            this.settings.contentWidth = CONTENT_WIDTH_TYPE.Fluid
          }
          this.$store.commit(TOGGLE_CONTENT_WIDTH, this.settings.contentWidth)
          break
        case 'contentWidth':
          this.settings[type] = value
          this.$store.commit(TOGGLE_CONTENT_WIDTH, value)
          break
        case 'fixedHeader':
          this.$store.commit(TOGGLE_FIXED_HEADER, value)
          break
        case 'autoHideHeader':
          this.$store.commit(TOGGLE_HIDE_HEADER, value)
          break
        case 'fixSiderbar':
          this.$store.commit(TOGGLE_FIXED_SIDEBAR, value)
          break
        case 'colorWeak':
          this.$store.commit(TOGGLE_WEAK, value)
          break
        case 'multiTab':
          this.$store.commit(TOGGLE_MULTI_TAB, value)
          break
      }
    }
  }
}
</script>

<style lang="less">
@import "./BasicLayout.less";

.sidebar-logo-wrapper {
  display: flex;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  width: 100%;
  height: 100%;
  padding: 0;
}

.basic-layout-wrapper {
  position: relative;

  .ant-layout-footer {
    display: none !important;
    height: 0 !important;
    margin: 0 !important;
    padding: 0 !important;
    border: none !important;
  }

  .ant-pro-sider {
    display: flex;
    flex-direction: column;
    height: 100vh;
  }
}

@media (max-width: 768px) {
  .ant-drawer.ant-drawer-open {
    .ant-drawer-content-wrapper {
      overflow: visible;
    }

    .ant-drawer-content {
      display: flex;
      flex-direction: column;
      height: 100%;
      overflow: visible;
    }

    .ant-drawer-wrapper-body {
      display: flex;
      flex-direction: column;
      height: 100%;
      overflow: visible;
    }

    .ant-drawer-body {
      overflow-y: auto !important;
      overflow-x: hidden !important;
      -webkit-overflow-scrolling: touch;
      scrollbar-width: thin;
      scrollbar-color: var(--qd-scrollbar-thumb) transparent;
      &::-webkit-scrollbar {
        width: 4px;
      }
      &::-webkit-scrollbar-track {
        background: transparent;
      }
      &::-webkit-scrollbar-thumb {
        background: var(--qd-scrollbar-thumb);
        border-radius: 2px;
        &:hover {
          background: var(--qd-scrollbar-thumb-hover);
        }
      }
      min-height: 0;
      flex: 1;
    }
  }
}

.setting-drawer-support {
  display: flex;
  flex-direction: column;
  gap: 24px;
  padding: 24px 0 0;
  color: var(--setting-drawer-muted);

  .support-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 20px;
  }

  .support-block { min-width: 0; }

  .support-title {
    margin-bottom: 8px;
    color: var(--setting-drawer-text);
    font-size: 13px;
    font-weight: 600;
    line-height: 20px;
  }

  .support-links,
  .support-legal {
    display: flex;
    align-items: flex-start;
    flex-wrap: wrap;
    gap: 4px 16px;
    font-size: 13px;
    line-height: 24px;

    a {
      color: var(--setting-drawer-muted);
      &:hover { color: var(--primary-color); text-decoration: underline; }
    }
    .separator { display: none; }
  }

  .support-links { flex-direction: column; }

  .support-socials { display: flex; flex-wrap: wrap; gap: 12px; }
  .support-social {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    color: var(--setting-drawer-muted);
    font-size: 18px;
    border-radius: 4px;
    &:hover { color: var(--primary-color); background: var(--setting-drawer-panel); }
  }

  .support-legal {
    padding-top: 20px;
    border-top: 1px solid var(--setting-drawer-border);
  }

  .support-meta {
    display: flex;
    align-items: flex-end;
    justify-content: space-between;
    gap: 16px;
    margin-top: -12px;
    font-size: 11px;
    line-height: 18px;
  }
  .support-copy { min-width: 0; }
  .support-version { flex: 0 0 auto; white-space: nowrap; }

  @media (max-width: 340px) {
    .support-grid { grid-template-columns: 1fr; }
  }
}

/* Keep the brand banner in the sidebar flow, never over the navigation. */
.basic-layout-wrapper .ant-pro-sider-menu-sider .ant-layout-sider-children {
  display: flex;
  flex-direction: column;
  height: 100vh;
  height: 100dvh;
  overflow: hidden;
}
.basic-layout-wrapper .ant-pro-sider-menu-logo { flex-shrink: 0; }
.workspace-menu { display: flex; flex: 1; flex-direction: column; min-height: 0; overflow: hidden; }
.workspace-menu__navigation { flex: 1; min-height: 0; overflow: auto; }
.basic-layout-wrapper .ant-pro-sider-menu-sider .workspace-menu__navigation .ant-menu-root { height: auto !important; padding-bottom: 12px !important; }
.workspace-menu__banner { flex-shrink: 0; margin-top: auto; padding: 12px 12px max(16px, env(safe-area-inset-bottom)); }
</style>
