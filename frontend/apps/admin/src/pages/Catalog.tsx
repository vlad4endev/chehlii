import { useEffect, useState } from 'react'

import { ApiError, mediaUrl } from '../api'
import {
  type CaseTypeAdmin,
  type CaseTypeInput,
  type CollectionAdmin,
  createCaseType,
  deleteCaseType,
  fetchCaseTypes,
  fetchCollections,
  fetchIphoneModels,
  updateCaseType,
} from '../catalogApi'
import { CollectionsManager } from './CollectionsManager'
import { PhotoUpload } from './PhotoUpload'
import { ModelsManager } from './ModelsManager'

const money = (n: number) => new Intl.NumberFormat('ru-RU').format(n) + ' ₽'

export function Catalog() {
  const [items, setItems] = useState<CaseTypeAdmin[]>([])
  const [models, setModels] = useState<string[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState<CaseTypeAdmin | 'new' | null>(null)
  const [modelsOpen, setModelsOpen] = useState(false)
  const [collections, setCollections] = useState<CollectionAdmin[]>([])
  const [collectionsOpen, setCollectionsOpen] = useState(false)

  async function reload() {
    setLoading(true)
    try {
      const [list, mdl, cols] = await Promise.all([fetchCaseTypes(), fetchIphoneModels(), fetchCollections()])
      setItems(list)
      setModels(mdl)
      setCollections(cols)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Не удалось загрузить каталог')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    reload()
  }, [])

  async function onDelete(item: CaseTypeAdmin) {
    if (!confirm(`Удалить тип «${item.name}»?`)) return
    try {
      await deleteCaseType(item.id)
      await reload()
    } catch (e) {
      alert(e instanceof ApiError ? e.message : 'Не удалось удалить')
    }
  }

  return (
    <div>
      <div className="page__head">
        <h1 className="page__title">Каталог</h1>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
          <button className="btn btn--ghost" onClick={() => setModelsOpen(true)}>
            Модели iPhone
          </button>
          <button className="btn btn--ghost" onClick={() => setCollectionsOpen(true)}>
            Коллекции
          </button>
          <button className="btn btn--primary" onClick={() => setEditing('new')}>
            + Добавить тип
          </button>
        </div>
      </div>

      {loading && <div className="empty">Загрузка…</div>}
      {error && <div className="empty">{error}</div>}

      {!loading && !error && (
        <div className="tablewrap"><table className="table">
          <thead>
            <tr>
              <th className="th-thumb"></th>
              <th>Название</th>
              <th>Тип</th>
              <th className="num">Себес</th>
              <th className="num">Маржа</th>
              <th className="num">Цена</th>
              <th className="num">Модели</th>
              <th className="num">Склад</th>
              <th className="num">Заказы</th>
              <th>Статус</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {items.map((it) => (
              <tr key={it.id} onClick={() => setEditing(it)}>
                <td className="td-thumb">
                  {(() => {
                    const cover =
                      it.photo_url ?? it.models.find((m) => m.photo_url)?.photo_url ?? null
                    const withPhoto = it.models.filter((m) => m.photo_url).length
                    return cover ? (
                      <span className="cthumb">
                        <img src={mediaUrl(cover)} alt="" />
                        {withPhoto > 0 && <span className="cthumb__badge">{withPhoto}</span>}
                      </span>
                    ) : (
                      <span className="cthumb cthumb--empty">—</span>
                    )
                  })()}
                </td>
                <td>
                  <div className="strong">{it.name}</div>
                  <div className="cell-sub">
                    {it.is_custom
                      ? 'Скрыт в каталоге · «Свой принт» → «Заказать»'
                      : (collections.find((c) => c.id === it.collection_id)?.name ?? 'Без коллекции')}
                  </div>
                </td>
                <td>
                  <span className={`chip${it.is_custom ? ' chip--accent' : ''}`}>
                    {it.is_custom ? 'Кастом' : 'Стандарт'}
                  </span>
                </td>
                <td className="num mono">{money(it.cost)}</td>
                <td className="num mono">{money(it.margin)}</td>
                <td className="num mono strong">{money(it.client_price)}</td>
                <td className="num">{it.models.filter((m) => m.is_available).length}/{it.models.length}</td>
                <td className={`num mono${it.models.reduce((s, m) => s + (m.stock || 0), 0) === 0 ? ' stock--empty' : ''}`}>
                  {it.models.reduce((s, m) => s + (m.stock || 0), 0)}
                </td>
                <td className="num">{it.orders_count}</td>
                <td>
                  <span className={`dot ${it.is_active ? 'dot--on' : 'dot--off'}`} />
                  {it.is_active ? 'Активен' : 'Отключён'}
                </td>
                <td className="row-actions" onClick={(e) => e.stopPropagation()}>
                  <button className="linkbtn" onClick={() => setEditing(it)}>
                    Изменить
                  </button>
                  <button className="linkbtn linkbtn--danger" onClick={() => onDelete(it)}>
                    Удалить
                  </button>
                </td>
              </tr>
            ))}
            {items.length === 0 && (
              <tr>
                <td colSpan={11} className="table__empty">
                  Типов пока нет. Добавьте первый.
                </td>
              </tr>
            )}
          </tbody>
        </table></div>
      )}

      {editing && (
        <CaseTypeEditor
          item={editing === 'new' ? null : editing}
          models={models}
          collections={collections}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null)
            reload()
          }}
        />
      )}

      {collectionsOpen && (
        <CollectionsManager onClose={() => setCollectionsOpen(false)} onChanged={reload} />
      )}

      {modelsOpen && (
        <ModelsManager
          onClose={() => setModelsOpen(false)}
          onChanged={async (next) => {
            setModels(next)
            await reload()
          }}
        />
      )}
    </div>
  )
}

function CaseTypeEditor({
  item,
  models,
  collections,
  onClose,
  onSaved,
}: {
  item: CaseTypeAdmin | null
  models: string[]
  collections: CollectionAdmin[]
  onClose: () => void
  onSaved: () => void
}) {
  const [name, setName] = useState(item?.name ?? '')
  const [isCustom, setIsCustom] = useState(item?.is_custom ?? false)
  const [description, setDescription] = useState(item?.description ?? '')
  const [photoUrl, setPhotoUrl] = useState(item?.photo_url ?? '')
  const [cost, setCost] = useState(item?.cost ?? 0)
  const [margin, setMargin] = useState(item?.margin ?? 0)
  const [plateType, setPlateType] = useState<'silver' | 'black'>(
    item?.plate_type === 'silver' ? 'silver' : 'black',
  )
  const [isActive, setIsActive] = useState(item?.is_active ?? true)
  const [collectionId, setCollectionId] = useState<number | null>(item?.collection_id ?? null)
  const [available, setAvailable] = useState<Set<string>>(
    () =>
      new Set(
        item
          ? item.models.filter((m) => m.is_available).map((m) => m.model_name)
          : models, // новый тип — по умолчанию все модели доступны
      ),
  )
  const [modelPhotos, setModelPhotos] = useState<Record<string, string | null>>(() =>
    Object.fromEntries((item?.models ?? []).map((m) => [m.model_name, m.photo_url])),
  )
  const [modelStock, setModelStock] = useState<Record<string, number>>(() =>
    Object.fromEntries((item?.models ?? []).map((m) => [m.model_name, m.stock])),
  )
  const [modelFilter, setModelFilter] = useState('')
  const visibleModels = models.filter((m) => m.toLowerCase().includes(modelFilter.trim().toLowerCase()))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  function toggleModel(m: string) {
    setAvailable((prev) => {
      const next = new Set(prev)
      if (next.has(m)) next.delete(m)
      else next.add(m)
      return next
    })
  }

  function setModelPhoto(m: string, url: string | null) {
    setModelPhotos((prev) => ({ ...prev, [m]: url }))
  }

  function setStockFor(m: string, n: number) {
    setModelStock((prev) => ({ ...prev, [m]: Math.max(0, n | 0) }))
  }

  async function save() {
    setError(null)
    if (!name.trim()) {
      setError('Укажите название')
      return
    }
    setBusy(true)
    const body: CaseTypeInput = {
      name: name.trim(),
      is_custom: isCustom,
      description: description.trim() || null,
      photo_url: photoUrl.trim() || null,
      cost: Number(cost) || 0,
      margin: Number(margin) || 0,
      is_active: isActive,
      plate_type: plateType,
      // У кастомного чехла коллекции нет: он скрыт из каталога.
      collection_id: isCustom ? null : collectionId,
      models: models.map((m) => ({
        model_name: m,
        is_available: available.has(m),
        photo_url: modelPhotos[m] ?? null,
        stock: modelStock[m] ?? 0,
      })),
    }
    try {
      if (item) await updateCaseType(item.id, body)
      else await createCaseType(body)
      onSaved()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Не удалось сохранить')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal" onClick={onClose}>
      <div className="modal__card" onClick={(e) => e.stopPropagation()}>
        <div className="modal__head">
          <h2 className="modal__title">{item ? 'Изменить тип' : 'Новый тип'}</h2>
          <button className="modal__close" onClick={onClose} aria-label="Закрыть">
            ✕
          </button>
        </div>

        <div className="modal__body">
          <label className="field">
            <span className="field__label">Название</span>
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} />
          </label>

          <div className="grid2">
            <label className="field">
              <span className="field__label">Тип</span>
              <select
                className="input"
                value={isCustom ? 'custom' : 'standard'}
                onChange={(e) => setIsCustom(e.target.value === 'custom')}
              >
                <option value="standard">Стандарт</option>
                <option value="custom">Кастом</option>
              </select>
            </label>
            <label className="field">
              <span className="field__label">Пластина (склад)</span>
              <select
                className="input"
                value={plateType}
                onChange={(e) => setPlateType(e.target.value as 'silver' | 'black')}
              >
                <option value="black">Чёрная</option>
                <option value="silver">Серебро</option>
              </select>
            </label>
          </div>
          {isCustom ? (
            <div className="field__hint">
              Кастомный тип скрыт из каталога мини-приложения. Клиент попадает в его карточку только
              кнопкой «Заказать» на странице «Свой принт» (используется первый активный кастомный тип).
            </div>
          ) : (
            <label className="field">
              <span className="field__label">Коллекция</span>
              <select
                className="input"
                value={collectionId ?? ''}
                onChange={(e) => setCollectionId(e.target.value ? Number(e.target.value) : null)}
              >
                <option value="">Без коллекции</option>
                {collections.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                    {c.is_active ? '' : ' (скрыта)'}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="field field--check">
            <input type="checkbox" checked={isActive} onChange={(e) => setIsActive(e.target.checked)} />
            <span>Активен (показывать в каталоге)</span>
          </label>

          <label className="field">
            <span className="field__label">Описание</span>
            <textarea
              className="input textarea"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              rows={2}
            />
          </label>

          <div className="field">
            <span className="field__label">Обложка типа</span>
            <div className="field__hint">Показывается в сетке каталога и как запасное фото, если у модели нет своего.</div>
            <PhotoUpload url={photoUrl || null} onChange={(u) => setPhotoUrl(u ?? '')} size="cover" />
          </div>

          <div className="grid2">
            <label className="field">
              <span className="field__label">Себестоимость, ₽</span>
              <input
                className="input"
                type="number"
                value={cost}
                onChange={(e) => setCost(Number(e.target.value))}
              />
            </label>
            <label className="field">
              <span className="field__label">Маржа, ₽</span>
              <input
                className="input"
                type="number"
                value={margin}
                onChange={(e) => setMargin(Number(e.target.value))}
              />
            </label>
          </div>
          <div className="price-note">
            Цена для клиента: <b>{money((Number(cost) || 0) + (Number(margin) || 0))}</b>
          </div>

          <div className="field">
            <span className="field__label">Модели iPhone, склад и фото</span>
            <div className="field__hint">
              Остаток — кэш available = min(балванка, пластина). Источник истины — раздел «Склад».
            </div>
            <div className="modelstools">
              <input
                className="input"
                type="search"
                placeholder="Найти модель"
                aria-label="Найти модель"
                value={modelFilter}
                onChange={(e) => setModelFilter(e.target.value)}
              />
              <span className="field__hint">
                Включено {available.size} из {models.length}
              </span>
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                onClick={() => setAvailable((prev) => new Set([...prev, ...visibleModels]))}
              >
                Включить {modelFilter.trim() ? 'найденные' : 'все'}
              </button>
              <button
                type="button"
                className="btn btn--ghost btn--sm"
                onClick={() => setAvailable((prev) => new Set([...prev].filter((m) => !visibleModels.includes(m))))}
              >
                Снять {modelFilter.trim() ? 'найденные' : 'все'}
              </button>
            </div>
            {visibleModels.length === 0 && <div className="empty">Ничего не найдено.</div>}
            <div className="modelrows modelrows--scroll">
              {visibleModels.map((m) => {
                const on = available.has(m)
                return (
                  <div key={m} className={`modelrow${on ? '' : ' modelrow--off'}`}>
                    <label className="modelrow__check">
                      <input type="checkbox" checked={on} onChange={() => toggleModel(m)} />
                      <span className="modelrow__name">{m}</span>
                    </label>
                    <label className="modelrow__stock" title="Складской остаток балванок">
                      <input
                        type="number"
                        min={0}
                        className="input"
                        value={modelStock[m] ?? 0}
                        onChange={(e) => setStockFor(m, Number(e.target.value))}
                      />
                      <span>шт</span>
                    </label>
                    <PhotoUpload
                      url={modelPhotos[m] ?? null}
                      onChange={(u) => setModelPhoto(m, u)}
                      size="model"
                    />
                  </div>
                )
              })}
            </div>
          </div>

          {error && <div className="login__error">{error}</div>}
        </div>

        <div className="modal__actions">
          <button className="btn btn--ghost" onClick={onClose}>
            Отмена
          </button>
          <button className="btn btn--primary" onClick={save} disabled={busy}>
            {busy ? 'Сохраняем…' : 'Сохранить'}
          </button>
        </div>
      </div>
    </div>
  )
}
