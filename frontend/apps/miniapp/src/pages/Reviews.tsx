import { useCallback, useEffect, useRef, useState } from 'react'

import { fetchReviews, type ReviewItem } from '@ui/api'

// «Отзывы» — только опубликованные после модерации. Образцов нет:
// пустой список и ошибка загрузки показываются отдельно.

type LoadState = 'loading' | 'error' | 'ready'

export function Reviews() {
  const [items, setItems] = useState<ReviewItem[]>([])
  const [state, setState] = useState<LoadState>('loading')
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
      requestId.current += 1
    }
  }, [load])

  return (
    <>
      <div className="pagehead">
        <span className="meta">Отзывы{state === 'ready' ? ` · ${items.length}` : ''}</span>
        <h2 className="pagehead__title">
          Что говорят <span className="serif-it">о нас</span>
        </h2>
      </div>

      {state === 'loading' && (
        <div className="state state--compact">
          <p>Загружаем отзывы…</p>
        </div>
      )}

      {state === 'error' && (
        <div className="state state--compact">
          <p>Не удалось загрузить отзывы.</p>
          <button className="linkbtn" type="button" onClick={load}>
            Повторить
          </button>
        </div>
      )}

      {state === 'ready' && items.length === 0 && (
        <div className="state state--compact">
          <p>Опубликованных отзывов пока нет.</p>
        </div>
      )}

      {state === 'ready' && items.length > 0 && (
        <div className="grid">
          {items.map((r) => (
            <figure className="review" key={r.id}>
              {r.photoUrl ? (
                <div className="review__photo">
                  <img
                    src={r.photoUrl}
                    alt="Фото чехла"
                    onError={(e) => {
                      e.currentTarget.style.display = 'none'
                    }}
                  />
                </div>
              ) : null}

              <blockquote className="review__text">«{r.text}»</blockquote>
              <figcaption className="review__foot">
                <span className="review__avatar">{(r.name[0] ?? '?').toUpperCase()}</span>
                <span className="review__who">
                  <span className="review__name">{r.name}</span>
                  <span className="meta review__date">{r.date}</span>
                </span>
              </figcaption>
            </figure>
          ))}
        </div>
      )}
    </>
  )
}
