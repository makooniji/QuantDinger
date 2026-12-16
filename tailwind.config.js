/**
 * Tailwind 3.4 (v3-lts). Tailwind 4 needs Safari 16.4 / Chrome 111, ships its
 * utilities in native cascade layers (which lose to unlayered antd.css) and is
 * not meant to run next to Less, so it does not fit this project.
 *
 * Every colour, radius, shadow and font below points at a CSS variable from
 * src/styles/tokens.css. Change the token, not this file.
 */
const token = name => `var(--qd-${name})`

export default {
  content: ['./index.html', './src/**/*.{vue,js,jsx,mjs}'],
  // `tw-` keeps utilities apart from the app's own .grid / .row / .hidden classes.
  prefix: 'tw-',
  // An id-level scope lets utilities win over antd and page styles without
  // !important. `body` covers modals and drawers rendered outside #app.
  important: ':is(#app, body)',
  darkMode: ['selector', 'body.dark'],
  // antd.css already resets the document. The small reset that utilities rely
  // on is opt-in through the .qd-tw class (see src/styles/tailwind.css).
  corePlugins: { preflight: false },
  theme: {
    // Same breakpoints as Ant Design.
    screens: { sm: '576px', md: '768px', lg: '992px', xl: '1200px', '2xl': '1600px' },
    colors: {
      transparent: 'transparent',
      current: 'currentColor',
      canvas: token('canvas'),
      surface: {
        DEFAULT: token('surface'),
        subtle: token('surface-subtle'),
        raised: token('surface-raised'),
        hover: token('surface-hover')
      },
      line: { DEFAULT: token('border'), strong: token('border-strong') },
      ink: { DEFAULT: token('text'), secondary: token('text-secondary'), muted: token('text-muted') },
      accent: {
        DEFAULT: token('accent'),
        text: token('accent-text'),
        fill: token('accent-fill'),
        soft: token('tint'),
        on: token('on-primary')
      },
      gain: { DEFAULT: token('gain'), soft: token('gain-soft') },
      loss: { DEFAULT: token('loss'), soft: token('loss-soft') },
      warning: { DEFAULT: token('warning'), soft: token('warning-soft') }
    },
    fontFamily: { sans: token('font-sans') },
    fontSize: {
      '2xs': ['11px', '16px'],
      xs: ['12px', '18px'],
      sm: ['13px', '20px'],
      base: ['14px', '22px'],
      lg: ['16px', '24px'],
      xl: ['20px', '28px'],
      '2xl': ['24px', '32px'],
      '3xl': ['32px', '40px']
    },
    borderRadius: {
      none: '0',
      sm: token('radius-sm'),
      DEFAULT: token('radius-md'),
      lg: token('radius'),
      xl: token('radius-lg'),
      full: '9999px'
    },
    boxShadow: { none: 'none', card: token('shadow-card'), raised: token('shadow-raised') },
    extend: {
      borderColor: { DEFAULT: token('border') },
      outlineColor: { DEFAULT: token('accent-text') }
    }
  }
}
