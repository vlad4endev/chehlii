import { useCallback, useEffect, useRef, useState } from 'react'

import { fetchReviews, mediaUrl, type ReviewItem } from '@ui/api'

// «Отзывы» — сетка карточек: текст, фото чехла (опц.), имя, дата.
// Показываем только опубликованные (прошедшие модерацию) отзывы из API.
// Никаких образцов: если отзывов нет или они не загрузились — честно говорим об этом.

type LoadState = 'loading' | 'error' | 'ready'

const SKELETON_COUNT = 4

export function Reviews() {
  const [items, setItems] = useState<ReviewItem[]>([])
  const [state, setState] = useState<LoadState>('loading')
  // Ответ от размонтированной страницы или от устаревшего запроса не должен перетирать состояние.
  const requestId = useRef(0)

  const load = useCallback(() => {
    const id = ++requestId.current
    setState('loading')
    fetchReviews()
      .then((data) => {
        if (id !== requestId.current) return
        setItems(data)
        setState('ready')
      })
      .catch(() => {
        if (id !== requestId.current) return
        setState('error')
      })
  }, [])

  useEffect(() => {
    load()
    return () => {
      requestId.current++
    }
  }, [load])

  return (
    <>
      <div className="pagehead">
        <span className="meta">{state === 'ready' && items.length > 0 ? `Отзывы · ${items.length}` : 'Отзывы'}</span>
        <h2 className="pagehead__title">
          Что говорят <span className="serif-it">о нас</span>
        </h2>
      </div>

      <ReviewsBody state={state} items={items} onRetry={load} />
    </>
  )
}

function ReviewsBody({ state, items, onRetry }: { state: LoadState; items: ReviewItem[]; onRetry: () => void }) {
  if (state === 'loading') {
    return (
      <div className="grid" aria-busy="true" aria-label="Загружаем отзывы">
        {Array.from({ length: SKELETON_COUNT }, (_, i) => (
          <div className="review review--skeleton" key={i} aria-hidden="true">
            <span className="review__bar" />
            <span className="review__bar" />
            <span className="review__bar review__bar--short" />
          </div>
        ))}
      </div>
    )
  }

  if (state === 'error') {
    return (
      <div className="state state--compact" role="alert">
        <p>Не удалось загрузить отзывы. Проверьте соединение и попробуйте снова.</p>
        <button type="button" className="btn btn--soft" onClick={onRetry}>
          Повторить
        </button>
      </div>
    )
  }

  if (items.length === 0) {
    return (
      <div className="state state--compact">
        <p>Отзывов пока нет — будем рады вашему после заказа.</p>
      </div>
    )
  }

  return (
    <div className="grid">
      {items.map((r) => (
        <figure className="review" key={r.id}>
          {r.photoUrl && (
            <div className="review__photo">
              <img src={mediaUrl(r.photoUrl) ?? ''} alt="Фото чехла из отзыва" loading="lazy" />
            </div>
          )}

          <blockquote className="review__text">«{r.text}»</blockquote>
          <figcaption className="review__foot">
            <span className="review__avatar" aria-hidden="true">
              {(r.name[0] ?? '?').toUpperCase()}
            </span>
            <span className="review__who">
              <span className="review__name">{r.name}</span>
              {r.date && <span className="meta review__date">{r.date}</span>}
            </span>
          </figcaption>
        </figure>
      ))}
    </div>
  )
}
