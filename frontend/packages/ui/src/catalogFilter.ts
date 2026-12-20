// Фильтры каталога (ТЗ v5, «Каталог · вариант Б»). Чистые функции — без React, покрыты тестами.
//
// Коллекция и модель iPhone работают отдельно и вместе (пересечение). Сортировка меняет только
// порядок. «Кастомный чехол» в выдачу не попадает никогда — даже если сервер его вернул.
import type { CaseType, Collection } from './types'

export type CatalogSort = 'new' | 'popular'

export interface CatalogFilterState {
  collectionId: number | null // null — «Все»
  model: string | null // null — «Все модели»
  sort: CatalogSort
}

export const DEFAULT_FILTERS: CatalogFilterState = { collectionId: null, model: null, sort: 'new' }

export const SORT_LABELS: Record<CatalogSort, string> = {
  new: 'Сначала новые',
  popular: 'Популярные',
}

export function isDefaultFilters(f: CatalogFilterState): boolean {
  return f.collectionId === null && f.model === null && f.sort === DEFAULT_FILTERS.sort
}

/** Публичные дизайны каталога: без кастомного чехла. */
export function publicItems(items: CaseType[]): CaseType[] {
  return items.filter((i) => !i.is_custom)
}

function supportsModel(item: CaseType, model: string): boolean {
  return item.models.some((m) => m.model_name === model && m.is_available)
}

const time = (i: CaseType) => (i.created_at ? Date.parse(i.created_at) || 0 : 0)

function compare(sort: CatalogSort) {
  const newest = (a: CaseType, b: CaseType) => time(b) - time(a) || b.id - a.id
  if (sort === 'popular') {
    return (a: CaseType, b: CaseType) => (b.popularity ?? 0) - (a.popularity ?? 0) || newest(a, b)
  }
  return newest
}

export function filterCatalog(items: CaseType[], f: CatalogFilterState): CaseType[] {
  return publicItems(items)
    .filter((i) => f.collectionId === null || i.collection_id === f.collectionId)
    .filter((i) => f.model === null || supportsModel(i, f.model))
    .sort(compare(f.sort))
}

/** Коллекции, если сервер не отдал фильтры: собираем из самих дизайнов (без обложек). */
export function collectionsFromItems(items: CaseType[]): Collection[] {
  const seen = new Map<number, Collection>()
  for (const i of publicItems(items)) {
    if (i.collection_id != null && !seen.has(i.collection_id)) {
      seen.set(i.collection_id, { id: i.collection_id, name: i.collection_name ?? '', cover_url: null })
    }
  }
  return [...seen.values()]
}

/** Модели, если сервер не отдал фильтры: в порядке появления (у дизайнов он уже канонический). */
export function modelsFromItems(items: CaseType[]): string[] {
  const out: string[] = []
  for (const i of publicItems(items)) {
    for (const m of i.models) if (m.is_available && !out.includes(m.model_name)) out.push(m.model_name)
  }
  return out
}
