// Галерея «Что мы делаем»: сколько снимков показано и что написать на кнопке (ТЗ v5, блок 2).

export const GALLERY_PREVIEW = 4

export interface GalleryView {
  visible: number // сколько снимков показано сейчас
  toggleLabel: string | null // null — кнопка не нужна (работ четыре или меньше)
}

export function galleryView(total: number, expanded: boolean): GalleryView {
  if (total <= GALLERY_PREVIEW) return { visible: total, toggleLabel: null }
  if (expanded) return { visible: total, toggleLabel: 'Свернуть' }
  return { visible: GALLERY_PREVIEW, toggleLabel: `Показать ещё ${total - GALLERY_PREVIEW}` }
}

/** Соседний снимок в просмотре: без зацикливания, за краем — остаёмся на месте. */
export function stepIndex(index: number, delta: number, total: number): number {
  return Math.min(Math.max(index + delta, 0), Math.max(total - 1, 0))
}
