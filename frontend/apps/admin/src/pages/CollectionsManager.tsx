// Коллекции готовых дизайнов: лента «Коллекции» в каталоге мини-приложения (ТЗ v5).
// Порядок в ленте — по полю «Порядок», скрытая коллекция в ленту не попадает.
import { useEffect, useRef, useState } from 'react'

import { ApiError } from '../api'
import {
  type CollectionAdmin,
  type CollectionInput,
  createCollection,
  deleteCollection,
  fetchCollections,
  updateCollection,
} from '../catalogApi'
import { useModalA11y } from '../useModalA11y'
import { PhotoUpload } from './PhotoUpload'

const toInput = (c: CollectionAdmin): CollectionInput => ({
  name: c.name,
  cover_url: c.cover_url,
  sort_order: c.sort_order,
  is_active: c.is_active,
})

export function CollectionsManager({ onClose, onChanged }: { onClose: () => void; onChanged: () => void }) {
  const cardRef = useRef<HTMLDivElement>(null)
  const [items, setItems] = useState<CollectionAdmin[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [newName, setNewName] = useState('')
  useModalA11y(cardRef, () => !busy && onClose())

  async function reload() {
    try {
      setItems(await fetchCollections())
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Не удалось загрузить коллекции')
    } finally {
      setLoading(false)
    }
  }
  useEffect(() => {
    reload()
  }, [])

  async function run(action: () => Promise<unknown>) {
    setBusy(true)
    setError(null)
    try {
      await action()
      await reload()
      onChanged()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Не удалось сохранить')
    } finally {
      setBusy(false)
    }
  }

  const patch = (c: CollectionAdmin, change: Partial<CollectionInput>) =>
    run(() => updateCollection(c.id, { ...toInput(c), ...change }))

  function add() {
    const name = newName.trim()
    if (!name) {
      setError('Укажите название коллекции')
      return
    }
    const next = items.reduce((m, c) => Math.max(m, c.sort_order), 0) + 1
    run(async () => {
      await createCollection({ name, cover_url: null, sort_order: next, is_active: true })
      setNewName('')
    })
  }

  function remove(c: CollectionAdmin) {
    const tail = c.designs_count ? ` ${c.designs_count} дизайн(а) останутся в каталоге без коллекции.` : ''
    if (!confirm(`Удалить коллекцию «${c.name}»?${tail}`)) return
    run(() => deleteCollection(c.id))
  }

  return (
    <div className="modal" onClick={() => !busy && onClose()}>
      <div
        ref={cardRef}
        className="modal__card modal__card--wide"
        role="dialog"
        aria-modal="true"
        aria-labelledby="collections-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal__head">
          <h2 id="collections-title" className="modal__title">
            Коллекции
          </h2>
          <button className="modal__close" onClick={onClose} aria-label="Закрыть" disabled={busy}>
            ✕
          </button>
        </div>
        <div className="modal__body">
          <div className="field__hint">
            Лента «Коллекции» в каталоге мини-приложения. Миниатюра — квадратная картинка; без неё
            показывается первая буква. Коллекция без активных дизайнов в ленте не видна.
          </div>

          {loading && <div className="empty">Загрузка…</div>}
          {!loading && items.length === 0 && <div className="empty">Коллекций пока нет. Добавьте первую.</div>}

          <div>
            {items.map((c) => (
              <div className="collrow" key={c.id}>
                <PhotoUpload url={c.cover_url} onChange={(url) => patch(c, { cover_url: url })} size="model" />
                <div>
                  <input
                    className="input"
                    defaultValue={c.name}
                    aria-label="Название коллекции"
                    maxLength={64}
                    onBlur={(e) => {
                      const name = e.target.value.trim()
                      if (name && name !== c.name) patch(c, { name })
                    }}
                  />
                  <div className="cell-sub">
                    Дизайнов: {c.designs_count}
                    {c.is_active ? '' : ' · скрыта'}
                  </div>
                </div>
                <label className="field">
                  <span className="field__label">Порядок</span>
                  <input
                    className="input"
                    type="number"
                    defaultValue={c.sort_order}
                    onBlur={(e) => {
                      const n = Number(e.target.value) || 0
                      if (n !== c.sort_order) patch(c, { sort_order: n })
                    }}
                  />
                </label>
                <div className="collrow__actions" style={{ display: 'flex', gap: 6, flexDirection: 'column' }}>
                  <button className="btn btn--ghost btn--sm" disabled={busy} onClick={() => patch(c, { is_active: !c.is_active })}>
                    {c.is_active ? 'Скрыть' : 'Показать'}
                  </button>
                  <button className="linkbtn linkbtn--danger" disabled={busy} onClick={() => remove(c)}>
                    Удалить
                  </button>
                </div>
              </div>
            ))}
          </div>

          <div className="grid2">
            <label className="field">
              <span className="field__label">Новая коллекция</span>
              <input
                className="input"
                value={newName}
                maxLength={64}
                placeholder="Например: Графика"
                onChange={(e) => setNewName(e.target.value)}
                onKeyDown={(e) => e.key === 'Enter' && add()}
              />
            </label>
            <div className="field" style={{ alignSelf: 'end' }}>
              <button className="btn btn--primary" onClick={add} disabled={busy}>
                Добавить
              </button>
            </div>
          </div>

          {error && (
            <div className="login__error" role="alert">
              {error}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
