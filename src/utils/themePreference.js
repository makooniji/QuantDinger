import storage from 'store'
import { DEFAULT_PRIMARY_COLOR } from '@/config/defaultSettings'
import { TOGGLE_COLOR } from '@/store/mutation-types'

export const THEME_COLOR_STORAGE_KEY = 'qd-ui-primary-color'

// The previous default was saved for everyone on first load, so it is not a choice.
const PREVIOUS_DEFAULT = '#2454D6'

const isThemeColor = value => /^#[0-9a-f]{6}$/i.test(String(value || '').trim())

export function normalizeThemeColor (value, fallback) {
  if (isThemeColor(value)) return String(value).trim().toUpperCase()
  if (isThemeColor(fallback)) return String(fallback).trim().toUpperCase()
  return DEFAULT_PRIMARY_COLOR
}

export function getStoredThemeColor (fallback) {
  const savedColor = storage.get(THEME_COLOR_STORAGE_KEY)
  const color = normalizeThemeColor(isThemeColor(savedColor) ? savedColor : storage.get(TOGGLE_COLOR), fallback)
  return color === PREVIOUS_DEFAULT ? normalizeThemeColor(fallback) : color
}

export function persistThemeColor (color, fallback) {
  const nextColor = normalizeThemeColor(color, fallback)
  storage.set(THEME_COLOR_STORAGE_KEY, nextColor)
  storage.set(TOGGLE_COLOR, nextColor)
  return nextColor
}
