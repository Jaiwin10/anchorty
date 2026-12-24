import { readFileSync } from 'node:fs'
import { expect, test } from 'vitest'
import { contrast } from './contrast'

const css = readFileSync('src/look/tokens.css', 'utf8')
const token = (name: string) => css.match(new RegExp(`--${name}:\\s*(#[0-9a-f]{6})`))?.[1] ?? ''

test.each([
  ['cream', '#f7e9c6'], ['navy', '#101f5c'], ['deep', '#0a1440'], ['blue', '#2c4fc4'], ['sky', '#a9c6fb'], ['lime', '#d6ff3f'], ['rose', '#ff7d9c'],
])('%s is the approved colour', (name, value) => {
  expect(token(name)).toBe(value)
})

test.each([['navy', 'cream'], ['cream', 'blue'], ['navy', 'lime'], ['cream', 'deep'], ['navy', 'sky'], ['wine', 'rose'], ['danger', 'cream'], ['soft', 'cream'], ['mist', 'blue']])('%s text reads on %s', (text, ground) => {
  expect(contrast(token(text), token(ground))).toBeGreaterThanOrEqual(4.5)
})
