const STYLE_ID = 'qd-runtime-theme-color'

// The default accent has a designed dark-mode partner.
const DARK_ACCENTS = { '#2454d6': '#85a6ff' }

function normalizeColor (color) {
  return /^#[0-9a-fA-F]{6}$/.test(color) ? color : '#2454d6'
}

function hexToRgb (hex) {
  const value = normalizeColor(hex).slice(1)
  return {
    r: parseInt(value.slice(0, 2), 16),
    g: parseInt(value.slice(2, 4), 16),
    b: parseInt(value.slice(4, 6), 16)
  }
}

function mix (color, target, weight) {
  const a = hexToRgb(color)
  const b = hexToRgb(target)
  const ratio = Math.max(0, Math.min(1, weight))
  const next = [a.r, a.g, a.b].map((channel, index) => {
    const targetChannel = [b.r, b.g, b.b][index]
    return Math.round(channel * (1 - ratio) + targetChannel * ratio)
      .toString(16)
      .padStart(2, '0')
  })
  return `#${next.join('')}`
}

function rgba (color, alpha) {
  const { r, g, b } = hexToRgb(color)
  return `rgba(${r}, ${g}, ${b}, ${alpha})`
}

function luminance (hex) {
  const { r, g, b } = hexToRgb(hex)
  const [x, y, z] = [r, g, b].map(value => {
    const channel = value / 255
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * x + 0.7152 * y + 0.0722 * z
}

export function contrastRatio (a, b) {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (light + 0.05) / (dark + 0.05)
}

// Move the accent toward black or white until it is readable on the background.
export function readableShade (color, background, ratio = 4.5) {
  const base = normalizeColor(color)
  const target = luminance(background) > 0.18 ? '#000000' : '#ffffff'
  for (let weight = 0; weight < 1; weight += 0.02) {
    const shade = mix(base, target, weight)
    if (contrastRatio(shade, background) >= ratio) return shade
  }
  return target
}

function getStyleElement () {
  let style = document.getElementById(STYLE_ID)
  if (!style) {
    style = document.createElement('style')
    style.id = STYLE_ID
    document.head.appendChild(style)
  }
  return style
}

function accentVariables (color, fill, shade) {
  return `--primary-color: ${color};
  --primary-color-hover: ${mix(color, '#ffffff', 0.22)};
  --primary-color-active: ${mix(color, '#000000', 0.12)};
  --primary-color-soft: ${rgba(color, 0.1)};
  --primary-color-soft-strong: ${rgba(color, 0.18)};
  --primary-color-ring: ${rgba(color, 0.22)};
  --primary-color-fill: ${fill};
  --primary-color-fill-hover: ${mix(fill, shade, 0.08)};
  --primary-color-fill-active: ${mix(fill, shade, 0.16)};`
}

function buildThemeCss (primaryColor) {
  const color = normalizeColor(primaryColor)
  // White label on the fill, and accent text on the light surfaces including
  // their tinted variant (see src/styles/tokens.css).
  const fill = readableShade(color, '#ffffff')
  const onLight = readableShade(color, mix('#f5f6f8', color, 0.09))
  // Pages use --primary-color both as text and behind white labels, so on dark
  // surfaces it is only lifted as far as legibility needs. The accent tokens
  // use the brighter shade with a dark label.
  const darkBase = readableShade(color, '#161a21')
  const onDark = DARK_ACCENTS[color.toLowerCase()] || readableShade(color, '#1d2842', 6)

  return `
:root {
  ${accentVariables(color, fill, '#000000')}
  --primary-color-on-light: ${onLight};
  --primary-color-on-dark: ${onDark};
}

body.dark {
  ${accentVariables(darkBase, onDark, '#ffffff')}
}

.ant-btn-link,
.ant-tabs-nav .ant-tabs-tab-active,
.ant-tabs-nav .ant-tabs-tab:hover,
.ant-tabs-tab-active,
.ant-tabs-tab:hover,
.ant-menu-item-selected > a,
.ant-menu-item-selected > span,
.ant-menu-item-selected .anticon,
.ant-menu-item-selected .ant-menu-title-content,
.ant-menu-submenu-selected,
.ant-menu-submenu-selected .anticon,
.ant-menu-submenu-selected .ant-menu-title-content,
.ant-menu-horizontal > .ant-menu-item:hover,
.ant-menu-horizontal > .ant-menu-item-active,
.ant-menu-horizontal > .ant-menu-item-selected,
.ant-menu-horizontal > .ant-menu-submenu:hover,
.ant-menu-horizontal > .ant-menu-submenu-active,
.ant-menu-horizontal > .ant-menu-submenu-selected,
.ant-menu-horizontal > .ant-menu-item:hover > a,
.ant-menu-horizontal > .ant-menu-item-active > a,
.ant-menu-horizontal > .ant-menu-item-selected > a,
.ant-menu-horizontal > .ant-menu-item-selected > a > span,
.ant-menu-horizontal > .ant-menu-item-selected > span,
.ant-menu-horizontal > .ant-menu-item-selected .anticon,
.ant-menu-horizontal > .ant-menu-item-selected .ant-menu-title-content,
.ant-menu-horizontal > .ant-menu-submenu:hover > .ant-menu-submenu-title,
.ant-menu-horizontal > .ant-menu-submenu-active > .ant-menu-submenu-title,
.ant-menu-horizontal > .ant-menu-submenu-selected > .ant-menu-submenu-title,
.ant-menu-horizontal > .ant-menu-submenu-selected > .ant-menu-submenu-title > span,
.ant-menu-horizontal > .ant-menu-submenu:hover > .ant-menu-submenu-title .anticon,
.ant-menu-horizontal > .ant-menu-submenu-active > .ant-menu-submenu-title .anticon,
.ant-menu-horizontal > .ant-menu-submenu-selected > .ant-menu-submenu-title .anticon,
.ant-menu-horizontal > .ant-menu-submenu-selected .ant-menu-title-content,
body.dark .ant-layout-header .ant-menu-horizontal > .ant-menu-item-selected > a,
body.dark .ant-layout-header .ant-menu-horizontal > .ant-menu-item-selected > a > span,
body.dark .ant-layout-header .ant-menu-horizontal > .ant-menu-item-selected > span,
body.dark .ant-layout-header .ant-menu-horizontal > .ant-menu-item-selected .ant-menu-title-content,
body.dark .ant-layout-header .ant-menu-horizontal > .ant-menu-submenu-selected > .ant-menu-submenu-title,
body.dark .ant-layout-header .ant-menu-horizontal > .ant-menu-submenu-selected > .ant-menu-submenu-title > span,
body.dark .ant-layout-header .ant-menu-horizontal > .ant-menu-submenu-selected .ant-menu-title-content,
body.realdark .ant-layout-header .ant-menu-horizontal > .ant-menu-item-selected > a,
body.realdark .ant-layout-header .ant-menu-horizontal > .ant-menu-item-selected > a > span,
body.realdark .ant-layout-header .ant-menu-horizontal > .ant-menu-item-selected > span,
body.realdark .ant-layout-header .ant-menu-horizontal > .ant-menu-item-selected .ant-menu-title-content,
body.realdark .ant-layout-header .ant-menu-horizontal > .ant-menu-submenu-selected > .ant-menu-submenu-title,
body.realdark .ant-layout-header .ant-menu-horizontal > .ant-menu-submenu-selected > .ant-menu-submenu-title > span,
body.realdark .ant-layout-header .ant-menu-horizontal > .ant-menu-submenu-selected .ant-menu-title-content,
.basic-layout-wrapper.dark .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-item-selected,
.basic-layout-wrapper.dark .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-item-selected > a,
.basic-layout-wrapper.dark .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-item-selected > a > span,
.basic-layout-wrapper.dark .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-item-selected > span,
.basic-layout-wrapper.dark .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-submenu-selected,
.basic-layout-wrapper.dark .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-submenu-selected > .ant-menu-submenu-title,
.basic-layout-wrapper.dark .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-submenu-selected > .ant-menu-submenu-title > span,
.basic-layout-wrapper.realdark .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-item-selected,
.basic-layout-wrapper.realdark .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-item-selected > a,
.basic-layout-wrapper.realdark .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-item-selected > a > span,
.basic-layout-wrapper.realdark .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-item-selected > span,
.basic-layout-wrapper.realdark .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-submenu-selected,
.basic-layout-wrapper.realdark .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-submenu-selected > .ant-menu-submenu-title,
.basic-layout-wrapper.realdark .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-submenu-selected > .ant-menu-submenu-title > span,
.ant-menu-light .ant-menu-item:hover,
.ant-menu-light .ant-menu-item-active,
.ant-menu-light .ant-menu-item-selected,
.ant-menu-light .ant-menu-item:hover > a,
.ant-menu-light .ant-menu-item-active > a,
.ant-menu-light .ant-menu-item-selected > a,
.ant-menu-light .ant-menu-item:hover .anticon,
.ant-menu-light .ant-menu-item-active .anticon,
.ant-menu-light .ant-menu-item-selected .anticon,
.ant-menu-light .ant-menu-item:hover .ant-menu-title-content,
.ant-menu-light .ant-menu-item-active .ant-menu-title-content,
.ant-menu-light .ant-menu-item-selected .ant-menu-title-content,
.ant-menu-light .ant-menu-submenu-title:hover,
.ant-menu-light .ant-menu-submenu-active > .ant-menu-submenu-title,
.ant-menu-light .ant-menu-submenu-selected > .ant-menu-submenu-title,
.ant-menu-light .ant-menu-submenu-title:hover .anticon,
.ant-menu-light .ant-menu-submenu-active > .ant-menu-submenu-title .anticon,
.ant-menu-light .ant-menu-submenu-selected > .ant-menu-submenu-title .anticon,
.ant-dropdown-menu-item:hover,
.ant-dropdown-menu-item-active,
.ant-dropdown-menu-item-selected,
.ant-dropdown-menu-submenu-title:hover,
.ant-dropdown-menu-submenu-title-selected,
.ant-menu-submenu-popup .ant-menu-item:hover,
.ant-menu-submenu-popup .ant-menu-item-active,
.ant-menu-submenu-popup .ant-menu-item-selected,
.ant-menu-submenu-popup .ant-menu-item:hover > a,
.ant-menu-submenu-popup .ant-menu-item-active > a,
.ant-menu-submenu-popup .ant-menu-item-selected > a,
.ant-menu-submenu-popup .ant-menu-item:hover .anticon,
.ant-menu-submenu-popup .ant-menu-item-active .anticon,
.ant-menu-submenu-popup .ant-menu-item-selected .anticon,
.ant-menu-submenu-popup .ant-menu-item:hover .ant-menu-title-content,
.ant-menu-submenu-popup .ant-menu-item-active .ant-menu-title-content,
.ant-menu-submenu-popup .ant-menu-item-selected .ant-menu-title-content,
.ant-select-dropdown-menu-item-active:not(.ant-select-dropdown-menu-item-disabled),
.ant-select-dropdown-menu-item-selected,
.ant-pagination-item:hover a,
.ant-pagination-item-active a,
.ant-pagination-prev:hover .ant-pagination-item-link,
.ant-pagination-next:hover .ant-pagination-item-link,
.ant-breadcrumb a:hover {
  color: var(--qd-accent-text, ${color}) !important;
}

.ant-radio-button-wrapper:not(.ant-radio-button-wrapper-checked):not(.ant-radio-button-wrapper-disabled):hover {
  color: ${color} !important;
}

body.dark .ant-radio-button-wrapper:not(.ant-radio-button-wrapper-checked):not(.ant-radio-button-wrapper-disabled):hover {
  color: var(--qd-accent-text) !important;
}

.ant-switch-checked,
.ant-checkbox-checked .ant-checkbox-inner,
.ant-radio-checked .ant-radio-inner::after,
.ant-menu:not(.ant-menu-horizontal) .ant-menu-item-selected,
.ant-menu-dark:not(.ant-menu-horizontal) .ant-menu-item-selected,
.ant-menu-dark:not(.ant-menu-horizontal) .ant-menu-item-active,
.ant-tag-checkable-checked,
.ant-slider-track,
.ant-slider-handle,
.ant-tabs-ink-bar,
.ant-tabs-nav .ant-tabs-ink-bar,
.ant-menu-horizontal > .ant-menu-item-selected::after,
.ant-menu-horizontal > .ant-menu-submenu-selected::after,
.ant-menu-horizontal > .ant-menu-item-active::after,
.ant-menu-horizontal > .ant-menu-submenu-active::after,
.ant-menu-horizontal > .ant-menu-item:hover::after,
.ant-menu-horizontal > .ant-menu-submenu:hover::after,
.ant-progress-bg,
.ant-badge-status-processing::after {
  background-color: var(--primary-color) !important;
}

.ant-checkbox-checked .ant-checkbox-inner,
.ant-checkbox-wrapper:hover .ant-checkbox-inner,
.ant-checkbox:hover .ant-checkbox-inner,
.ant-radio-checked .ant-radio-inner,
.ant-input:hover,
.ant-input:focus,
.ant-input-affix-wrapper:hover,
.ant-select-focused .ant-select-selection,
.ant-select-selection:hover,
.ant-pagination-item-active,
.ant-pagination-item:hover,
.ant-pagination-prev:hover .ant-pagination-item-link,
.ant-pagination-next:hover .ant-pagination-item-link,
.ant-slider-handle,
.ant-tabs-ink-bar,
.ant-radio-button-wrapper:hover,
.ant-radio-button-wrapper-checked:not(.ant-radio-button-wrapper-disabled),
.ant-radio-button-wrapper-checked:not(.ant-radio-button-wrapper-disabled):first-child,
.ant-radio-button-wrapper-checked:not(.ant-radio-button-wrapper-disabled):hover,
.ant-menu-horizontal > .ant-menu-item-selected,
.ant-menu-horizontal > .ant-menu-submenu-selected,
.ant-menu-horizontal > .ant-menu-item-active,
.ant-menu-horizontal > .ant-menu-submenu-active,
.ant-menu-horizontal > .ant-menu-item:hover,
.ant-menu-horizontal > .ant-menu-submenu:hover {
  border-color: var(--primary-color) !important;
}

.ant-tabs-ink-bar,
.ant-tabs-nav .ant-tabs-ink-bar {
  background: var(--primary-color) !important;
  background-color: var(--primary-color) !important;
}

.ant-btn-primary:where(:not([disabled], .ant-btn-disabled)) {
  background-color: var(--primary-color-fill) !important;
  border-color: var(--primary-color-fill) !important;
  color: var(--qd-on-primary, #fff) !important;
}

.ant-btn-primary:where(:not([disabled], .ant-btn-disabled)):hover,
.ant-btn-primary:where(:not([disabled], .ant-btn-disabled)):focus {
  background-color: var(--primary-color-fill-hover) !important;
  border-color: var(--primary-color-fill-hover) !important;
}

.ant-btn-primary:where(:not([disabled], .ant-btn-disabled)):active {
  background-color: var(--primary-color-fill-active) !important;
  border-color: var(--primary-color-fill-active) !important;
}

.ant-radio-button-wrapper-checked:not(.ant-radio-button-wrapper-disabled)::before,
.ant-radio-button-wrapper-checked:not(.ant-radio-button-wrapper-disabled):hover::before,
.ant-radio-button-wrapper:hover::before,
.ant-radio-button-wrapper:focus-within::before {
  background-color: var(--primary-color) !important;
}

.ant-radio-button-wrapper-checked:not(.ant-radio-button-wrapper-disabled) {
  box-shadow: -1px 0 0 0 var(--primary-color-fill) !important;
  background-color: var(--primary-color-fill) !important;
  color: var(--qd-on-primary, #fff) !important;
}

.ant-radio-button-wrapper-checked:not(.ant-radio-button-wrapper-disabled) > span,
.ant-radio-button-wrapper-checked:not(.ant-radio-button-wrapper-disabled):hover > span,
.ant-radio-button-wrapper-checked:not(.ant-radio-button-wrapper-disabled):focus-within > span {
  color: inherit !important;
}

.ant-input:focus,
.ant-select-focused .ant-select-selection,
.ant-pagination-item-active,
.ant-radio-button-wrapper-checked:not(.ant-radio-button-wrapper-disabled):focus-within,
.ant-slider-handle {
  box-shadow: 0 0 0 2px var(--primary-color-ring) !important;
}

.ant-menu-horizontal > .ant-menu-item-selected,
.ant-menu-horizontal > .ant-menu-submenu-selected,
.ant-menu-horizontal > .ant-menu-item:hover,
.ant-menu-horizontal > .ant-menu-item-active,
.ant-menu-horizontal > .ant-menu-submenu:hover,
.ant-menu-horizontal > .ant-menu-submenu-active {
  color: var(--qd-accent-text, ${color}) !important;
  border-bottom-color: var(--primary-color) !important;
}

.ant-menu-horizontal > .ant-menu-item-selected::after,
.ant-menu-horizontal > .ant-menu-submenu-selected::after,
.ant-menu-horizontal > .ant-menu-item-active::after,
.ant-menu-horizontal > .ant-menu-submenu-active::after,
.ant-menu-horizontal > .ant-menu-item:hover::after,
.ant-menu-horizontal > .ant-menu-submenu:hover::after {
  border-bottom-color: var(--primary-color) !important;
  background: var(--primary-color) !important;
}

.ant-layout-header .ant-menu-horizontal > .ant-menu-item,
.ant-layout-header .ant-menu-horizontal > .ant-menu-submenu,
.ant-layout-header .ant-menu-horizontal > .ant-menu-item-selected,
.ant-layout-header .ant-menu-horizontal > .ant-menu-submenu-selected,
.ant-layout-header .ant-menu-horizontal > .ant-menu-item:hover,
.ant-layout-header .ant-menu-horizontal > .ant-menu-item-active,
.ant-layout-header .ant-menu-horizontal > .ant-menu-submenu:hover,
.ant-layout-header .ant-menu-horizontal > .ant-menu-submenu-active,
.ant-menu-horizontal.ant-menu-dark > .ant-menu-item,
.ant-menu-horizontal.ant-menu-dark > .ant-menu-submenu,
.ant-menu-horizontal.ant-menu-dark > .ant-menu-item-selected,
.ant-menu-horizontal.ant-menu-dark > .ant-menu-submenu-selected,
.ant-menu-horizontal.ant-menu-dark > .ant-menu-item:hover,
.ant-menu-horizontal.ant-menu-dark > .ant-menu-item-active,
.ant-menu-horizontal.ant-menu-dark > .ant-menu-submenu:hover,
.ant-menu-horizontal.ant-menu-dark > .ant-menu-submenu-active {
  background: transparent !important;
  background-color: transparent !important;
}

.basic-layout-wrapper .ant-layout-header .ant-menu-horizontal > .ant-menu-item-selected,
.basic-layout-wrapper .ant-layout-header .ant-menu-horizontal > .ant-menu-submenu-selected,
.basic-layout-wrapper .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-item-selected,
.basic-layout-wrapper .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-submenu-selected {
  background: transparent !important;
  background-color: transparent !important;
}

.basic-layout-wrapper .ant-layout-header .ant-menu-horizontal > .ant-menu-item:hover,
.basic-layout-wrapper .ant-layout-header .ant-menu-horizontal > .ant-menu-item-active,
.basic-layout-wrapper .ant-layout-header .ant-menu-horizontal > .ant-menu-submenu:hover,
.basic-layout-wrapper .ant-layout-header .ant-menu-horizontal > .ant-menu-submenu-active,
.basic-layout-wrapper .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-item:hover,
.basic-layout-wrapper .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-item-active,
.basic-layout-wrapper .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-submenu:hover,
.basic-layout-wrapper .ant-pro-top-nav-header .ant-menu-horizontal > .ant-menu-submenu-active {
  background: transparent !important;
  background-color: transparent !important;
}

.ant-menu-light .ant-menu-item-selected,
.ant-menu-light .ant-menu-submenu-selected,
.ant-menu-light .ant-menu-item:hover,
.ant-menu-light .ant-menu-item-active,
.ant-menu-light .ant-menu-item:hover > a,
.ant-menu-light .ant-menu-item-active > a,
.ant-menu-light .ant-menu-item:hover .anticon,
.ant-menu-light .ant-menu-item-active .anticon,
.ant-menu-light .ant-menu-item:hover .ant-menu-title-content,
.ant-menu-light .ant-menu-item-active .ant-menu-title-content,
.ant-menu-light .ant-menu-submenu-title:hover,
.ant-menu-light .ant-menu-submenu-active > .ant-menu-submenu-title,
.ant-menu-light .ant-menu-submenu-title:hover .anticon,
.ant-menu-light .ant-menu-submenu-active > .ant-menu-submenu-title .anticon {
  color: var(--qd-accent-text, ${color}) !important;
}

.ant-menu-light:not(.ant-menu-horizontal) .ant-menu-item-selected {
  background: var(--primary-color-soft) !important;
}

.ant-menu-light:not(.ant-menu-horizontal) .ant-menu-item:hover,
.ant-menu-light:not(.ant-menu-horizontal) .ant-menu-item-active,
.ant-dropdown-menu-item:hover,
.ant-dropdown-menu-item-active,
.ant-dropdown-menu-item-selected,
.ant-dropdown-menu-submenu-title:hover,
.ant-dropdown-menu-submenu-title-selected,
.ant-menu-submenu-popup .ant-menu-item:hover,
.ant-menu-submenu-popup .ant-menu-item-active,
.ant-menu-submenu-popup .ant-menu-item-selected {
  background: var(--primary-color-soft) !important;
  color: var(--qd-accent-text, ${color}) !important;
}

.ant-menu-dark:not(.ant-menu-horizontal) .ant-menu-item-selected,
.ant-menu-dark:not(.ant-menu-horizontal) .ant-menu-submenu-selected,
body.dark .ant-menu:not(.ant-menu-horizontal) .ant-menu-item-selected,
body.realdark .ant-menu:not(.ant-menu-horizontal) .ant-menu-item-selected {
  background: var(--primary-color-soft-strong) !important;
}

.setting-drawer-theme-color-swatch {
  color: #fff !important;
}
`
}

export default {
  getAntdSerials () {
    return []
  },
  changeColor (color) {
    const nextColor = normalizeColor(color)
    if (typeof document === 'undefined') {
      return Promise.resolve()
    }
    document.documentElement.style.setProperty('--primary-color', nextColor)
    getStyleElement().textContent = buildThemeCss(nextColor)
    return Promise.resolve()
  }
}
