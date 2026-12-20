import { useEffect, useMemo, useRef, useState } from 'react'

import type { CaseType } from '@ui/types'
import { OrderUnavailableError, catalogPriceLabel, createOrder, mediaUrl, upsertClient } from '@ui/api'
import { CaseMockup } from '@ui/CaseMockup'
import { HeartIcon } from '@ui/CatalogView'

import { getMaxUser, isMax, maxBackButton, openBotWithOrder } from '../max'
import {
  backButton,
  getTelegramUser,
  isTelegram,
  mainButton,
  openBotWithOrder as openTelegramBotWithOrder,
  sendOrder,
} from '../telegram'

// Модели iPhone группируем по поколению («iPhone 15 Pro Max» → «iPhone 15»),
// чтобы длинный список читался и не превращался в стену чипов.
const GENERATION_RE = /^(iPhone\s+(?:\d+|SE|XS|XR|X))\b/i
const OTHER_GENERATION = 'Другие модели'

// Модель выбирается только в списке выше; нижняя кнопка отвечает за оформление и всегда называется
// одинаково. Пока модели нет, она приглушена, а по нажатию показывает, что нужно сделать.
const CTA_ORDER = 'Выбрать для заказа'
const HINT_NEED_MODEL = 'Сначала выберите модель iPhone выше'
const HINT_BOT = 'Оформление заказа продолжится в боте'
const SEND_FAILED = 'Не удалось передать выбор боту. Откройте каталог кнопкой «Каталог чехлов» в чате с ботом и попробуйте снова.'

export function groupByGeneration<T extends { model_name: string }>(models: T[]) {
  const groups = new Map<string, T[]>()
  for (const m of models) {
    const key = GENERATION_RE.exec(m.model_name)?.[1] ?? OTHER_GENERATION
    groups.set(key, [...(groups.get(key) ?? []), m])
  }
  return [...groups.entries()].map(([label, items]) => ({ label, items }))
}

// Экран типа чехла. Модель iPhone выбирается здесь же, в мини-приложении.
// «Выбрать для заказа» доступна только после выбора модели; далее в бот уходит
// {case_id, case_type, model}. В Telegram — sendData + нативная MainButton;
// вне Telegram (лендинг) — экран-хэндофф в бот.
export function CaseDetail({
  item,
  isFavorite,
  onToggleFavorite,
  onClose,
  onOrdered,
}: {
  item: CaseType
  isFavorite: boolean
  onToggleFavorite: () => void
  onClose: () => void
  onOrdered: (model: string) => void
}) {
  const caseType = item.is_custom ? 'custom' : 'standard'
  // «Кастомный чехол» скрыт из каталога, а значит и из «Избранного» — сердечко ему не нужно.
  const canFavorite = !item.is_custom
  const available = item.models.filter((m) => m.is_available)
  const groups = useMemo(() => groupByGeneration(available), [available])
  const [model, setModel] = useState<string | null>(null)
  const [pickerOpen, setPickerOpen] = useState(false)
  const pickerRef = useRef<HTMLDivElement>(null)
  const modelsRef = useRef<HTMLDivElement>(null)
  // Короткая подсветка выбора модели, когда нажали кнопку заказа, а модель ещё не выбрана.
  const [attention, setAttention] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  // Заказ создан: если мини-приложение не закрылось само (бывает в MAX), показываем понятный итог
  // и кнопку, чтобы клиент не смотрел на тот же экран и не думал, что ничего не произошло.
  const [createdOrderId, setCreatedOrderId] = useState<number | null>(null)

  // Фото под выбранную модель → фолбэк на обложку типа. Мокап рисуется, если фото нет.
  const selected = available.find((m) => m.model_name === model)
  const photo = mediaUrl(selected?.photo_url ?? item.photo_url)

  const [orderError, setOrderError] = useState<string | null>(null)

  async function order() {
    if (!model || submitting) return
    setOrderError(null)
    const inTelegram = isTelegram()
    // Telegram и MAX: заказ создаёт backend, затем deep-link `order_<id>` возвращает клиента
    // в бота. При ошибке НЕ уходим в хэндофф — иначе клиент мессенджера попадает в t.me/браузер.
    if (inTelegram || isMax()) {
      const user = inTelegram ? getTelegramUser() : getMaxUser()
      if (!user) {
        if (inTelegram) {
          // Каталог открыт кнопкой клавиатуры: профиля нет, но работает sendData — бот создаст
          // заказ сам, Telegram закроет окно. Если окно не закрылось, значит выбор не принят.
          sendOrder(item.id, caseType, model)
          window.setTimeout(() => setOrderError(SEND_FAILED), 2000)
          return
        }
        setOrderError('Не удалось определить ваш профиль. Закройте и откройте каталог снова.')
        return
      }
      setSubmitting(true)
      try {
        const client = await upsertClient(
          inTelegram ? 'tg' : 'max',
          String(user.id),
          user.username ?? user.firstName,
        )
        const ord = await createOrder(client.id, item.id, caseType, model)
        setCreatedOrderId(ord.id)
        openChat(ord.id)
      } catch (e) {
        setOrderError(
          e instanceof OrderUnavailableError
            ? e.message
            : 'Не удалось создать заказ. Проверьте связь и нажмите ещё раз.',
        )
      } finally {
        setSubmitting(false)
      }
      return
    }
    // Лендинг/браузер: экран-хэндофф со ссылкой в бот.
    onOrdered(model)
  }

  function openChat(orderId: number) {
    if (isTelegram()) openTelegramBotWithOrder(orderId)
    else openBotWithOrder(orderId)
  }

  // Без выбранной модели кнопка не молчит: подводит к выбору и подсвечивает его. Сам выбор —
  // единственный, в списке выше, чтобы не было двух способов сделать одно и то же.
  function onActionClick() {
    if (createdOrderId !== null) {
      openChat(createdOrderId)
      return
    }
    if (model) {
      order()
      return
    }
    setAttention(true)
    scrollToModels()
  }

  function scrollToModels() {
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    modelsRef.current?.scrollIntoView({ block: 'start', behavior: reduce ? 'auto' : 'smooth' })
  }

  useEffect(() => {
    if (!attention) return
    const t = window.setTimeout(() => setAttention(false), 1400)
    return () => window.clearTimeout(t)
  }, [attention])

  // При раскрытии подводим список в зону видимости — иначе он прячется под нижней панелью.
  useEffect(() => {
    if (!pickerOpen) return
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    pickerRef.current?.scrollIntoView({ block: 'nearest', behavior: reduce ? 'auto' : 'smooth' })
  }, [pickerOpen])

  // Нативная кнопка «Назад» Telegram закрывает экран типа.
  useEffect(() => {
    const bb = backButton()
    if (!bb) return
    bb.show()
    bb.onClick(onClose)
    return () => {
      bb.offClick(onClose)
      bb.hide()
    }
  }, [onClose])

  // Нативная кнопка «Назад» MAX — тот же жест, что и в Telegram.
  useEffect(() => {
    const bb = maxBackButton()
    if (!bb) return
    bb.show()
    bb.onClick(onClose)
    return () => {
      bb.offClick?.(onClose)
      bb.hide()
    }
  }, [onClose])

  // Нативная кнопка Telegram: без модели ведёт к выбору модели, с моделью — оформляет заказ.
  useEffect(() => {
    const mb = mainButton()
    if (!mb) return
    const handler = () => onActionClick()
    mb.setText(createdOrderId !== null ? 'Открыть чат с ботом' : CTA_ORDER)
    mb.show()
    mb.onClick(handler)
    return () => {
      mb.offClick(handler)
      mb.hide()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [item.id, model, createdOrderId])

  // Пока заказ создаётся — крутилка на нативной кнопке (защита от двойного нажатия).
  useEffect(() => {
    const mb = mainButton()
    if (!mb) return
    if (submitting) mb.showProgress(true)
    else mb.hideProgress()
  }, [submitting])

  return (
    <div className="sheet" role="dialog" aria-modal="true" aria-label={item.name}>
      <div className="sheet__bar">
        <button className="iconbtn" onClick={onClose} aria-label="Назад">
          <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M15 5l-7 7 7 7" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
        <span className={`meta${item.is_custom ? ' meta--accent' : ''}`}>
          {item.is_custom ? 'Свой принт' : (item.collection_name ?? '')}
        </span>
        {canFavorite ? (
          <button
            className={`iconbtn${isFavorite ? ' iconbtn--on' : ''}`}
            onClick={onToggleFavorite}
            aria-pressed={isFavorite}
            aria-label={isFavorite ? 'Убрать из избранного' : 'В избранное'}
          >
            <HeartIcon filled={isFavorite} />
          </button>
        ) : (
          <span className="iconbtn iconbtn--spacer" aria-hidden="true" />
        )}
      </div>

      <div className="sheet__scroll">
        <div className="detail__media">
          <CaseMockup
            name={item.name}
            isCustom={item.is_custom}
            photoUrl={photo}
            model={model ?? undefined}
          />
        </div>

        <h1 className="detail__name">{item.name}</h1>
        <div className="price detail__price">{catalogPriceLabel(item.client_price)}</div>

        <div className="detail__models" ref={modelsRef}>
          <div className="meta detail__label">Модель iPhone</div>
          <button
            type="button"
            className={`picker__trigger${model ? ' picker__trigger--set' : ''}${attention ? ' picker__trigger--attn' : ''}`}
            aria-expanded={pickerOpen}
            aria-controls="model-picker"
            onClick={() => setPickerOpen((v) => !v)}
          >
            <span>{model ?? 'Выберите модель'}</span>
            <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" className={pickerOpen ? 'picker__chev picker__chev--up' : 'picker__chev'}>
              <path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </button>
          {pickerOpen && (
            <div id="model-picker" ref={pickerRef} className="picker__list" role="group" aria-label="Модели iPhone">
              {available.length === 0 && <p className="picker__empty">Сейчас нет доступных моделей</p>}
              {groups.map((g) => (
                <div key={g.label} className="picker__group">
                  <div className="meta picker__heading">{g.label}</div>
                  <div className="chips">
                    {g.items.map((m) => {
                      const out = !m.in_stock
                      return (
                        <button
                          key={m.model_name}
                          className={`chip chip--select${model === m.model_name ? ' chip--on' : ''}${out ? ' chip--out' : ''}`}
                          onClick={() => {
                            if (out) return
                            if (m.model_name !== model) setCreatedOrderId(null)
                            setModel(m.model_name)
                            setPickerOpen(false)
                          }}
                          disabled={out}
                          aria-pressed={model === m.model_name}
                          aria-disabled={out}
                        >
                          {m.model_name}
                          {out && <span className="chip__badge">нет в наличии</span>}
                        </button>
                      )
                    })}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {item.description && <p className="detail__desc">{item.description}</p>}
      </div>

      {/* В Telegram заказ оформляет нативная кнопка снизу — внутреннюю не дублируем.
          В MAX и в браузере нативной кнопки нет, поэтому оставляем свою. */}
      {!isTelegram() && (
        <>
          <div className="sheet__actions">
            {canFavorite && (
              <button
                className="btn btn--icon"
                onClick={onToggleFavorite}
                aria-pressed={isFavorite}
                aria-label={isFavorite ? 'Убрать из избранного' : 'В избранное'}
              >
                <HeartIcon filled={isFavorite} />
              </button>
            )}
            <button
              className={`btn btn--primary${model || createdOrderId !== null ? '' : ' btn--await'}`}
              onClick={onActionClick}
              disabled={submitting}
              aria-disabled={!model && createdOrderId === null}
              aria-describedby="order-hint"
            >
              {submitting ? 'Оформляем…' : createdOrderId !== null ? 'Открыть чат с ботом' : CTA_ORDER}
            </button>
          </div>
          {!orderError && (
            <p id="order-hint" className="sheet__hint">
              {createdOrderId !== null
                ? `Заказ №${createdOrderId} создан. Если чат не открылся сам, нажмите кнопку`
                : model
                  ? HINT_BOT
                  : HINT_NEED_MODEL}
            </p>
          )}
        </>
      )}
      {orderError && <p className="sheet__hint" role="alert">{orderError}</p>}
    </div>
  )
}
