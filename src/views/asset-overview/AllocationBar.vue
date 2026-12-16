<template>
  <div>
    <div class="tw-my-4 tw-flex tw-h-2.5 tw-gap-0.5 tw-overflow-hidden tw-rounded-sm" role="img" :aria-label="label">
      <span
        v-for="item in items"
        :key="item.name"
        class="tw-min-w-[2px] tw-transition-opacity"
        :class="{ 'tw-opacity-25': active !== null && active !== item.name }"
        :style="{ flex: item.weight + ' 1 0', background: item.color }"></span>
    </div>
    <ul class="tw-m-0 tw-max-h-[264px] tw-list-none tw-overflow-auto tw-p-0" @keydown.esc="active = null">
      <li v-for="item in items" :key="item.name">
        <button
          type="button"
          class="tw-flex tw-min-h-[32px] tw-w-full tw-items-center tw-gap-2.5 tw-rounded tw-px-2 tw-text-left hover:tw-bg-surface-hover aria-pressed:tw-bg-surface-hover"
          :aria-pressed="active === item.name"
          @click="active = active === item.name ? null : item.name">
          <i class="tw-h-2 tw-w-2 tw-shrink-0 tw-rounded-[2px]" :style="{ background: item.color }" aria-hidden="true"></i>
          <span class="tw-min-w-0 tw-flex-1 tw-break-words">{{ item.name }}</span>
          <span class="tw-text-ink-secondary">{{ pct(item.weight) }}</span>
          <b class="tw-min-w-[92px] tw-text-right tw-font-semibold">{{ money(item.value) }}</b>
        </button>
      </li>
    </ul>
  </div>
</template>

<script>
export default {
  name: 'AllocationBar',
  props: {
    items: { type: Array, required: true },
    label: { type: String, required: true },
    money: { type: Function, required: true },
    pct: { type: Function, required: true }
  },
  data () { return { active: null } }
}
</script>
