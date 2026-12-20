// Страница «Свой принт» (ТЗ v5, стр. 2–3): что можно напечатать, как будет выглядеть чехол
// и с чего начать заказ. Кнопка «Заказать» — единственный вход в карточку «Кастомный чехол».
import { useEffect, useRef, useState } from 'react'

import type { MiniappImages, PortfolioItem } from '@ui/types'
import { fetchPortfolio, mediaUrl } from '@ui/api'
import { galleryView, stepIndex } from '@ui/gallery'

import { useNativeBack } from '../nativeBack'
import { PhotoOr, TechArt, type TechVariant } from './art'

const TECHNOLOGIES: { variant: TechVariant; image: keyof MiniappImages; caption: string }[] = [
  { variant: 'classic', image: 'tech_classic', caption: 'Печать с классическим полноформатным заполнением' },
  { variant: 'mirror', image: 'tech_mirror', caption: 'Печать на светлой или тёмной зеркальной основе' },
  {
    variant: 'matte',
    image: 'tech_matte',
    caption: 'Возможность печати с матовым напылением любого типа с отблеском',
  },
]

const IDEAS: { title: string; text: string }[] = [
  {
    title: 'Имена и фото',
    text: 'Напечатаем инициалы, имя или фамилию. Добавим подпись к портрету или семейному снимку.',
  },
  {
    title: 'Для двоих',
    text: 'Повторим принт на двух чехлах или разделим одну картинку на две половины. На зеркало можно перенести настоящий отпечаток губ.',
  },
  {
    title: 'Авто и спорт',
    text: 'Изобразим ваш автомобиль с госномером, добавим эмблему клуба или номер любимого игрока.',
  },
  {
    title: 'Музыка и стикеры',
    text: 'Оформим обложку любимого трека в виде плеера или соберём коллаж из ваших стикеров.',
  },
  {
    title: 'Логотипы и символика',
    text: 'Нанесём личный знак, логотип компании или государственную символику. Можно заказать серию для всей команды.',
  },
]

const SECTIONS = 3

export function CustomPrint({
  onBack,
  onOrder,
  ordering,
  orderError,
  covered,
  images,
}: {
  onBack: () => void
  onOrder: () => void
  ordering: boolean
  orderError: string | null
  covered: boolean // поверх открыта карточка товара
  images: MiniappImages
}) {
  const [viewer, setViewer] = useState<number | null>(null)
  useNativeBack(() => (viewer !== null ? setViewer(null) : onBack()), !covered)

  return (
    <div className="cp">
      <SectionHead n={1} title="Технологии печати" />
      <div className="tech">
        {TECHNOLOGIES.map((t, i) => (
          <figure className={`tech__item tech__item--${i % 2 ? 'right' : 'left'}`} key={t.variant}>
            <PhotoOr src={images[t.image]} className="tech__photo">
              <TechArt variant={t.variant} />
            </PhotoOr>
            <figcaption className="tech__caption">{t.caption}</figcaption>
          </figure>
        ))}
      </div>
      <p className="cp__note">Можно добавить цветное напыление или выделить детали лаком.</p>

      <SectionHead n={2} title="Что мы делаем" />
      <Gallery viewer={viewer} onViewerChange={setViewer} />

      <SectionHead n={3} title="Идеи для вашего принта" />
      <Ideas />
      <p className="cp__note">
        Пришлите фото, рисунок или опишите идею. Подберём цвета, шрифт и расположение деталей под ваш
        iPhone.
      </p>

      <div className="cp__order">
        <button type="button" className="btn btn--soft cp__orderbtn" onClick={onOrder} disabled={ordering}>
          {ordering ? 'Открываем…' : 'Заказать'}
        </button>
        {orderError && (
          <p className="cp__error" role="alert">
            {orderError}
          </p>
        )}
      </div>
    </div>
  )
}

function SectionHead({ n, title }: { n: number; title: string }) {
  const pad = (x: number) => String(x).padStart(2, '0')
  return (
    <div className="cp__head">
      <h2 className="cp__title serif-it">{title}</h2>
      <span className="meta" aria-hidden="true">
        {pad(n)} / {pad(SECTIONS)}
      </span>
    </div>
  )
}

type LoadState = 'loading' | 'error' | 'ready'

function Gallery({
  viewer,
  onViewerChange,
}: {
  viewer: number | null
  onViewerChange: (i: number | null) => void
}) {
  const [items, setItems] = useState<PortfolioItem[]>([])
  const [state, setState] = useState<LoadState>('loading')
  const [expanded, setExpanded] = useState(false)
  const toggleRef = useRef<HTMLButtonElement>(null)
  const thumbs = useRef<(HTMLButtonElement | null)[]>([])

  function load() {
    setState('loading')
    fetchPortfolio()
      .then((data) => {
        setItems(data)
        setState('ready')
      })
      .catch(() => setState('error'))
  }
  useEffect(load, [])

  const view = galleryView(items.length, expanded)

  function toggle() {
    setExpanded((v) => !v)
    // После «Свернуть» кнопка уезжает вверх — держим её в кадре, чтобы не потерять место.
    if (expanded) requestAnimationFrame(() => toggleRef.current?.scrollIntoView({ block: 'nearest' }))
  }

  function close() {
    const last = viewer
    onViewerChange(null)
    // Фокус возвращаем на миниатюру, с которой открыли (или куда долистали).
    if (last === null) return
    requestAnimationFrame(() => {
      const target = thumbs.current[last] ?? toggleRef.current
      target?.focus({ preventScroll: true })
    })
  }

  if (state === 'loading') {
    return (
      <div className="works" aria-busy="true" aria-label="Загружаем работы">
        {Array.from({ length: 4 }, (_, i) => (
          <div className="work work--skeleton" key={i} />
        ))}
      </div>
    )
  }
  if (state === 'error') {
    return (
      <div className="state state--compact">
        <p>Не удалось загрузить примеры работ. Проверьте соединение.</p>
        <button type="button" className="btn btn--soft" onClick={load}>
          Повторить
        </button>
      </div>
    )
  }
  if (items.length === 0) {
    return <p className="cp__note">Скоро здесь появятся фото готовых чехлов.</p>
  }

  return (
    <>
      <div className="works">
        {items.slice(0, view.visible).map((w, i) => (
          <figure className="work" key={`${w.image_url}-${i}`}>
            <button
              type="button"
              className="work__media"
              ref={(el) => {
                thumbs.current[i] = el
              }}
              onClick={() => onViewerChange(i)}
              aria-label={`Открыть фото${w.caption ? `: ${w.caption}` : ''}`}
            >
              <img src={mediaUrl(w.image_url) ?? ''} alt="" loading="lazy" />
            </button>
            {w.caption && <figcaption className="work__caption">{w.caption}</figcaption>}
          </figure>
        ))}
      </div>
      {view.toggleLabel && (
        <button
          type="button"
          ref={toggleRef}
          className="btn btn--soft cp__wide"
          aria-expanded={expanded}
          onClick={toggle}
        >
          {view.toggleLabel}
        </button>
      )}
      {viewer !== null && (
        <Lightbox items={items} index={viewer} onIndexChange={onViewerChange} onClose={close} />
      )}
    </>
  )
}

const SWIPE_PX = 40

function Lightbox({
  items,
  index,
  onIndexChange,
  onClose,
}: {
  items: PortfolioItem[]
  index: number
  onIndexChange: (i: number) => void
  onClose: () => void
}) {
  const closeRef = useRef<HTMLButtonElement>(null)
  const touchX = useRef<number | null>(null)
  const item = items[index]
  const go = (delta: number) => onIndexChange(stepIndex(index, delta, items.length))

  // Фон не прокручивается, позиция страницы под просмотром не меняется.
  useEffect(() => {
    const prev = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    closeRef.current?.focus()
    return () => {
      document.body.style.overflow = prev
    }
  }, [])

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') onClose()
      else if (e.key === 'ArrowLeft') go(-1)
      else if (e.key === 'ArrowRight') go(1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  if (!item) return null
  return (
    <div
      className="lightbox"
      role="dialog"
      aria-modal="true"
      aria-label={item.caption || 'Фото работы'}
      onTouchStart={(e) => {
        touchX.current = e.touches[0]?.clientX ?? null
      }}
      onTouchEnd={(e) => {
        const start = touchX.current
        touchX.current = null
        const end = e.changedTouches[0]?.clientX
        if (start === null || end === undefined) return
        if (end - start > SWIPE_PX) go(-1)
        else if (start - end > SWIPE_PX) go(1)
      }}
    >
      <div className="lightbox__bar">
        <span className="meta lightbox__count">
          {index + 1} / {items.length}
        </span>
        <button type="button" ref={closeRef} className="lightbox__btn" onClick={onClose} aria-label="Закрыть просмотр">
          <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M6 6l12 12M18 6L6 18" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
          </svg>
        </button>
      </div>
      <div className="lightbox__stage">
        <img src={mediaUrl(item.image_url) ?? ''} alt={item.caption || 'Фото работы'} />
      </div>
      <div className="lightbox__foot">
        <button
          type="button"
          className="lightbox__btn"
          onClick={() => go(-1)}
          disabled={index === 0}
          aria-label="Предыдущее фото"
        >
          <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M15 5l-7 7 7 7" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
        <p className="lightbox__caption">{item.caption}</p>
        <button
          type="button"
          className="lightbox__btn"
          onClick={() => go(1)}
          disabled={index === items.length - 1}
          aria-label="Следующее фото"
        >
          <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M9 5l7 7-7 7" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      </div>
    </div>
  )
}

function Ideas() {
  const [open, setOpen] = useState<Set<number>>(new Set())
  const toggle = (i: number) =>
    setOpen((prev) => {
      const next = new Set(prev)
      if (next.has(i)) next.delete(i)
      else next.add(i)
      return next
    })

  return (
    <ul className="ideas">
      {IDEAS.map((idea, i) => {
        const isOpen = open.has(i)
        return (
          <li className="idea" key={idea.title}>
            <button
              type="button"
              className="idea__row"
              aria-expanded={isOpen}
              aria-controls={`idea-${i}`}
              onClick={() => toggle(i)}
            >
              <span>{idea.title}</span>
              <span className={`idea__plus${isOpen ? ' idea__plus--open' : ''}`} aria-hidden="true" />
            </button>
            <div id={`idea-${i}`} className="idea__text" hidden={!isOpen}>
              {idea.text}
            </div>
          </li>
        )
      })}
    </ul>
  )
}
