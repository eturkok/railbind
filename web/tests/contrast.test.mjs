import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const css = readFileSync('src/styles/tokens.css', 'utf8').replace(/\s+/g, '').replace(/["']/g, '')
const palette = (selector) =>
  Object.fromEntries(
    [
      ...css
        .split(selector + '{')[1]
        .split('}')[0]
        .matchAll(/--([\w-]+):#([\da-f]{6})/gi),
    ].map(([, key, value]) => [key, value.match(/../g).map((v) => parseInt(v, 16))]),
  )
const mix = (fg, bg, weight) => fg.map((c, i) => c * weight + bg[i] * (1 - weight))
function luminance(rgb) {
  const [r, g, b] = rgb
    .map((v) => v / 255)
    .map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
function ratio(a, b) {
  const [x, y] = [luminance(a), luminance(b)].sort((x, y) => x - y)
  return (y + 0.05) / (x + 0.05)
}
for (const theme of ['light', 'dark']) {
  const p = palette(theme === 'light' ? ':root' : ':root[data-theme=dark]')
  test(theme + ' · body, sidebar, labels, buttons, chips and plots have sufficient contrast', (t) => {
    const pairs = []
    function check(desc, fg, bg, min = 4.5) {
      const score = ratio(fg, bg)
      assert.ok(score >= min, desc + ' ' + score.toFixed(2))
      pairs.push([desc, score])
    }
    for (const surface of ['bg', 'panel', 'surface', 'tint']) {
      for (const fg of ['ink', 'muted', 'soft', 'accent']) check(fg + '/' + surface, p[fg], p[surface])
    }
    for (const color of ['blue', 'green', 'red', 'teal', 'purple', 'muted']) {
      check(color + ' badge', mix(p[color], p.ink, 0.84), mix(p[color], p.panel, 0.1))
      check(color + ' label', mix(p[color], p.ink, 0.85), p.panel)
    }
    for (const fg of ['on-nav', 'nav-label']) check(fg, p[fg], p.nav)
    check('selected navigation', [255, 255, 255], p['nav-active'])
    for (const bg of ['action', 'action-hover']) check('button', p['on-action'], p[bg])
    for (const fg of ['ink1', 'ink2', 'ink3', 'ink4', 'ink5', 'primary', 'red', 'input'])
      check(fg, p[fg], p.panel, 3)
    t.diagnostic(
      pairs.length +
        ' pairs. Minimum text ratio ' +
        Math.min(...pairs.slice(0, -8).map((x) => x[1])).toFixed(2),
    )
  })
}
