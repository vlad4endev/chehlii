import { describe, expect, it } from 'vitest'

import { galleryView, stepIndex } from './gallery'

describe('galleryView', () => {
  it('четыре работы и меньше — кнопка не нужна', () => {
    expect(galleryView(0, false)).toEqual({ visible: 0, toggleLabel: null })
    expect(galleryView(4, false)).toEqual({ visible: 4, toggleLabel: null })
  })

  it('число на кнопке зависит от количества работ', () => {
    expect(galleryView(10, false)).toEqual({ visible: 4, toggleLabel: 'Показать ещё 6' })
    expect(galleryView(5, false)).toEqual({ visible: 4, toggleLabel: 'Показать ещё 1' })
  })

  it('раскрытая галерея показывает всё и предлагает свернуть', () => {
    expect(galleryView(10, true)).toEqual({ visible: 10, toggleLabel: 'Свернуть' })
  })
})

describe('stepIndex', () => {
  it('листает в пределах галереи', () => {
    expect(stepIndex(0, 1, 3)).toBe(1)
    expect(stepIndex(2, 1, 3)).toBe(2)
    expect(stepIndex(0, -1, 3)).toBe(0)
  })
})
