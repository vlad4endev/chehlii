// Главная мини-приложения (ТЗ v5, стр. 1): два способа заказать чехол —
// сначала готовые дизайны Кейстоп, затем печать по идее клиента.
import type { CaseType, MiniappImages } from '@ui/types'
import { mediaUrl } from '@ui/api'
import { CaseMockup } from '@ui/CaseMockup'
import { publicItems } from '@ui/catalogFilter'

import { IdeaVisual, PhotoOr } from './art'

const COLLAGE_SIZE = 3

// Для коллажа берём по одному дизайну из разных коллекций — так видно, что серий несколько.
// Дизайны с фото идут первыми: живой принт на телефоне различим лучше мокапа.
export function collageItems(items: CaseType[]): CaseType[] {
  const hasPhoto = (i: CaseType) => !!(i.photo_url || i.models.some((m) => m.photo_url))
  const pool = [...publicItems(items)].sort((a, b) => Number(hasPhoto(b)) - Number(hasPhoto(a)))
  const picked: CaseType[] = []
  const usedCollections = new Set<number | null>()
  for (const i of pool) {
    if (picked.length === COLLAGE_SIZE) break
    const key = i.collection_id ?? null
    if (key !== null && usedCollections.has(key)) continue
    usedCollections.add(key)
    picked.push(i)
  }
  for (const i of pool) {
    if (picked.length === COLLAGE_SIZE) break
    if (!picked.includes(i)) picked.push(i)
  }
  return picked
}

export function Home({
  items,
  images,
  onOpenCatalog,
  onOpenCustomPrint,
}: {
  items: CaseType[]
  images: MiniappImages
  onOpenCatalog: () => void
  onOpenCustomPrint: () => void
}) {
  const collage = collageItems(items)

  return (
    <div className="home">
      <p className="meta home__eyebrow">Доступные варианты для печати · 2</p>

      <section className="offer" aria-labelledby="offer-ready">
        <h2 id="offer-ready" className="offer__lead serif-it">
          Выберите авторский принт от дизайнеров Кейстоп.
        </h2>
        <PhotoOr
          src={images.home_catalog}
          className="offer__media"
          fallbackClassName="offer__media offer__media--collage"
        >
          {collage.length > 0
            ? collage.map((i) => (
                <div className="offer__case" key={i.id}>
                  <CaseMockup
                    name={i.name}
                    isCustom={false}
                    photoUrl={mediaUrl(i.photo_url ?? i.models.find((m) => m.photo_url)?.photo_url)}
                  />
                </div>
              ))
            : ['Линия', 'Молоко', 'Волны'].map((name) => (
                <div className="offer__case" key={name}>
                  <CaseMockup name={name} isCustom={false} photoUrl={null} />
                </div>
              ))}
        </PhotoOr>
        <button type="button" className="btn btn--soft offer__btn" onClick={onOpenCatalog}>
          Перейти в наш каталог
        </button>
      </section>

      <section className="offer" aria-labelledby="offer-custom">
        <h2 id="offer-custom" className="offer__lead serif-it">
          Пришлите фото, рисунок или опишите идею.
        </h2>
        <PhotoOr
          src={images.home_custom}
          className="offer__media"
          fallbackClassName="offer__media offer__media--idea"
        >
          <IdeaVisual />
        </PhotoOr>
        <button type="button" className="btn btn--soft offer__btn" onClick={onOpenCustomPrint}>
          Свой принт
        </button>
      </section>
    </div>
  )
}
