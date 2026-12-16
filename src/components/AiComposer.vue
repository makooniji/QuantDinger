<template>
  <div class="ai-composer-box" :class="{ 'is-busy': loading }" :aria-busy="loading">
    <a-textarea
      ref="input"
      :value="value"
      :placeholder="placeholder"
      :aria-label="placeholder"
      :disabled="disabled || loading"
      :auto-size="{ minRows: 2, maxRows: 6 }"
      :max-length="maxLength"
      @input="$emit('input', $event.target.value)"
      @pressEnter="onEnter" />
    <div class="ai-composer-box__toolbar">
      <div class="ai-composer-box__model"><slot name="model" /></div>
      <div class="ai-composer-box__actions">
        <slot name="status" />
        <a-tooltip :title="$t('aiToken.composerShortcut')">
          <span class="ai-composer-box__shortcut" tabindex="0" :aria-label="$t('aiToken.composerShortcut')"><a-icon type="enter" /></span>
        </a-tooltip>
        <a-tooltip :title="loading ? $t('aiToken.composerWorking') : sendLabel || $t('aiToken.composerSend')">
          <span class="ai-composer-box__send-wrap">
            <button type="button" class="ai-composer-box__send" :disabled="disabled || loading || sendDisabled || !value.trim()" :aria-label="loading ? $t('aiToken.composerWorking') : sendLabel || $t('aiToken.composerSend')" @click="$emit('submit')">
              <a-icon :type="loading ? 'loading' : 'arrow-up'" :spin="loading" />
            </button>
          </span>
        </a-tooltip>
      </div>
    </div>
  </div>
</template>

<script>
export default {
  name: 'AiComposer',
  props: {
    value: { type: String, default: '' },
    placeholder: { type: String, default: '' },
    sendLabel: { type: String, default: '' },
    maxLength: { type: Number, default: undefined },
    loading: Boolean,
    disabled: Boolean,
    sendDisabled: Boolean
  },
  methods: {
    focus () { this.$refs.input.focus() },
    onEnter (event) {
      if (event.isComposing || event.keyCode === 229) return
      if (event.ctrlKey || event.metaKey) {
        if (event.target && !this.disabled && !this.loading) {
          event.preventDefault()
          const input = event.target
          const start = input.selectionStart
          const end = input.selectionEnd
          const next = this.value.slice(0, start) + '\n' + this.value.slice(end)
          if (this.maxLength && next.length > this.maxLength) return
          this.$emit('input', next)
          this.$nextTick(() => input.setSelectionRange(start + 1, start + 1))
        }
        return
      }
      if (event.shiftKey || event.altKey) return
      event.preventDefault()
      if (!this.disabled && !this.loading && !this.sendDisabled && this.value.trim()) this.$emit('submit')
    }
  }
}
</script>

<style scoped lang="less">
.ai-composer-box {
  --ac-text: var(--qd-text); --ac-border: var(--qd-border-strong); --ac-surface: var(--qd-surface);
  flex: 0 0 auto; min-width: 0; padding: 12px; border: 1px solid var(--ac-border); border-radius: var(--qd-radius-lg);
  background: var(--ac-surface); color: var(--ac-text);
  transition: border-color .15s;
  &:focus-within { border-color: color-mix(in srgb, var(--primary-color, #52c41a) 55%, var(--ac-border)); }
  ::v-deep textarea.ant-input { min-height: 64px; padding: 4px 4px 12px; resize: none; background: transparent !important; color: var(--ac-text); border: 0 !important; box-shadow: none !important; font-size: 14px; line-height: 1.65; }
  ::v-deep textarea.ant-input::placeholder { color: var(--qd-text-muted); }
  &__toolbar { display: flex; align-items: flex-end; justify-content: space-between; gap: 8px; }
  &__model { flex: 1; min-width: 0; }
  &__actions { display: flex; align-items: center; flex-shrink: 0; gap: 8px; }
  &__send-wrap { display: inline-flex; }
  &__shortcut { display: inline-flex; align-items: center; justify-content: center; width: 24px; height: 32px; color: var(--qd-text-muted); font-size: 12px; }
  &__send { width: 34px; height: 34px; padding: 0; border: 0; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center; background: var(--qd-accent-fill); color: var(--qd-on-primary); font-size: 18px; cursor: pointer; transition: opacity .15s, background .15s; }
  &__send:hover:not(:disabled) { opacity: .82; }
  &__send:disabled { background: var(--qd-surface-hover); color: var(--qd-text-muted); cursor: default; }
  &__send:focus-visible, &__shortcut:focus-visible { outline: 2px solid var(--primary-color, #52c41a); outline-offset: 3px; }
}
@media (max-width: 480px) { .ai-composer-box { padding: 10px; &__shortcut { display: none; } } }
</style>
