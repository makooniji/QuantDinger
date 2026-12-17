<template>
  <div :class="wrpCls">
    <avatar-dropdown :menu="true" :current-user="currentUser" :class="prefixCls" />
    <notice-icon class="header-notice-action" />
    <select-lang :class="prefixCls" />
    <a-tooltip :title="$t('app.setting.tooltip')">
      <button
        type="button"
        :class="[prefixCls, `${prefixCls}--icon-button`]"
        :aria-label="$t('app.setting.tooltip')"
        @click="handleSettingClick"
      >
        <a-icon type="setting" style="font-size: 16px;" />
      </button>
    </a-tooltip>
  </div>
</template>

<script>
import AvatarDropdown from './AvatarDropdown'
import SelectLang from '@/components/SelectLang'
import NoticeIcon from '@/components/NoticeIcon'
import { mapGetters } from 'vuex'

export default {
  name: 'RightContent',
  components: {
    AvatarDropdown,
    SelectLang,
    NoticeIcon
  },
  props: {
    prefixCls: {
      type: String,
      default: 'ant-pro-global-header-index-action'
    },
    isMobile: {
      type: Boolean,
      default: () => false
    },
    topMenu: {
      type: Boolean,
      required: true
    },
    theme: {
      type: String,
      required: true
    }
  },
  data () {
    return {
      apiBase: 'https://api.quantdinger.com/'
    }
  },
  methods: {
    handleSettingClick () {
      this.$root.$emit('show-setting-drawer')
    }
  },
  computed: {
    ...mapGetters(['nickname', 'avatar', 'userInfo']),
    currentUser () {
      return {
        name: this.nickname,
        avatar: this.avatar,
        credits: this.userInfo && this.userInfo.credits
      }
    },
    wrpCls () {
      return {
        'ant-pro-global-header-index-right': true,
        [`ant-pro-global-header-index-${(this.isMobile || !this.topMenu) ? 'light' : this.theme}`]: true
      }
    }
  }
}
</script>

<style lang="less">
@import '@/styles/antd-vars.less';

  .ant-pro-global-header-index-right {
  display: flex;
  align-items: center;
  flex-shrink: 0;
  gap: 6px;

  .ant-pro-global-header-index-action {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 38px;
    height: 38px;
    margin: 0;
    padding: 0;
    border-radius: var(--qd-radius-md);
    color: var(--qd-text-secondary);
    transition: color 0.16s ease, background 0.16s ease;
    cursor: pointer;
    vertical-align: top;

    &:hover {
      color: var(--qd-text);
      background: var(--qd-surface-hover);
    }

    &--icon-button {
      border: 0;
      background: transparent;
      font: inherit;
      appearance: none;
    }
  }
}

@media (max-width: 768px) {
  .ant-pro-global-header-index-right {
    .ant-pro-global-header-index-action {
      padding: 0 8px;
    }

    .ant-pro-drop-down,
    .ant-pro-account-avatar {
      padding: 0 8px;
    }
  }
}
</style>
