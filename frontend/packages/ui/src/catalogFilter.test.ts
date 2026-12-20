import { describe, expect, it } from 'vitest'

import {
  DEFAULT_FILTERS,
  collectionsFromItems,
  filterCatalog,
  isDefaultFilters,
  modelsFromItems,
} from './catalogFilter'
import type { CaseType } from './types'

const GRAPHIC = 1
const LETTERS = 2

function item(id: number, patch: Partial<CaseType> & { modelNames?: string[] } = {}): CaseType {
  const { modelNames = ['iPhone 11'], ...rest } = patch
  return {
    id,
    name: `Дизайн ${id}`,
    is_custom: false,
    description: null,
    photo_url: null,
    client_price: 1000,
    models: modelNames.map((model_name) => ({ model_name, is_available: true, photo_url: null, in_stock: true })),
    collection_id: GRAPHIC,
    collection_name: 'Графика',
    created_at: `2026-12-0${id}T10:00:00Z`,
    popularity: 0,
    ...rest,
  }
}

const CUSTOM = item(99, { is_custom: true, collection_id: GRAPHIC, modelNames: ['iPhone 11', 'iPhone 15'] })
const ITEMS: CaseType[] = [
  item(1, { modelNames: ['iPhone 11', 'iPhone 15'], popularity: 5 }),
  item(2, { collection_id: LETTERS, collection_name: 'Буквы', modelNames: ['iPhone 15'], popularity: 9 }),
  item(3, { modelNames: ['iPhone 16'] }),
  item(4, { collection_id: LETTERS, collection_name: 'Буквы', modelNames: ['iPhone 11'] }),
  CUSTOM,
]

const ids = (list: CaseType[]) => list.map((i) => i.id)

describe('filterCatalog', () => {
  it('без фильтров показывает все публичные дизайны, новые сверху', () => {
    expect(ids(filterCatalog(ITEMS, DEFAULT_FILTERS))).toEqual([4, 3, 2, 1])
  })

  it('коллекция работает отдельно', () => {
    expect(ids(filterCatalog(ITEMS, { ...DEFAULT_FILTERS, collectionId: LETTERS }))).toEqual([4, 2])
  })

  it('модель iPhone работает отдельно', () => {
    expect(ids(filterCatalog(ITEMS, { ...DEFAULT_FILTERS, model: 'iPhone 11' }))).toEqual([4, 1])
  })

  it('вместе — только дизайны и из коллекции, и для модели', () => {
    const out = filterCatalog(ITEMS, { ...DEFAULT_FILTERS, collectionId: GRAPHIC, model: 'iPhone 11' })
    expect(ids(out)).toEqual([1])
    for (const i of out) {
      expect(i.collection_id).toBe(GRAPHIC)
      expect(i.models.some((m) => m.model_name === 'iPhone 11')).toBe(true)
    }
  })

  it('недоступная для модели позиция не подходит под фильтр', () => {
    const hidden = item(5, { modelNames: [] })
    hidden.models = [{ model_name: 'iPhone 11', is_available: false, photo_url: null, in_stock: false }]
    expect(ids(filterCatalog([hidden], { ...DEFAULT_FILTERS, model: 'iPhone 11' }))).toEqual([])
  })

  it('«Популярные» меняет только порядок', () => {
    const f = { ...DEFAULT_FILTERS, model: 'iPhone 15', sort: 'popular' as const }
    expect(ids(filterCatalog(ITEMS, f))).toEqual([2, 1])
  })

  it('пустая выдача — пустой список', () => {
    expect(filterCatalog(ITEMS, { ...DEFAULT_FILTERS, collectionId: LETTERS, model: 'iPhone 16' })).toEqual([])
  })

  it('«Кастомный чехол» скрыт при любом сочетании фильтров', () => {
    const variants = [null, GRAPHIC, LETTERS].flatMap((collectionId) =>
      [null, 'iPhone 11', 'iPhone 15'].flatMap((model) =>
        (['new', 'popular'] as const).map((sort) => ({ collectionId, model, sort })),
      ),
    )
    for (const f of variants) expect(ids(filterCatalog(ITEMS, f))).not.toContain(CUSTOM.id)
  })
})

describe('isDefaultFilters', () => {
  it('сброс — это «Все», «Все модели», «Сначала новые»', () => {
    expect(isDefaultFilters(DEFAULT_FILTERS)).toBe(true)
    expect(isDefaultFilters({ ...DEFAULT_FILTERS, sort: 'popular' })).toBe(false)
    expect(isDefaultFilters({ ...DEFAULT_FILTERS, model: 'iPhone 11' })).toBe(false)
    expect(isDefaultFilters({ ...DEFAULT_FILTERS, collectionId: GRAPHIC })).toBe(false)
  })
})

describe('запасные значения фильтров', () => {
  it('коллекции и модели собираются без кастомного чехла', () => {
    expect(collectionsFromItems(ITEMS).map((c) => c.name)).toEqual(['Графика', 'Буквы'])
    expect(modelsFromItems([CUSTOM])).toEqual([])
    expect(modelsFromItems(ITEMS)).toEqual(['iPhone 11', 'iPhone 15', 'iPhone 16'])
  })
})
