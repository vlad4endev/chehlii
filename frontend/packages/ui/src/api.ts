// API-клиент каталога. База берётся из VITE_API_BASE (по умолчанию — относительный
// путь, который в dev проксируется Vite на живой backend, в prod — тот же origin/NPM).
import type { CaseType, CatalogFilters, MiniappImages, PortfolioItem } from './types'

const BASE = (import.meta.env.VITE_API_BASE ?? '') + '/api/v1'

// Абсолютный URL фото каталога. Бэкенд отдаёт фото с корня своего домена
// (`/media/...`); в проде мини-апп на том же домене — путь не меняется.
const MEDIA_ORIGIN = import.meta.env.VITE_API_BASE ?? ''
export function mediaUrl(p: string | null | undefined): string | null {
  if (!p) return null
  if (p.startsWith('http') || p.startsWith('data:')) return p
  return `${MEDIA_ORIGIN}${p}`
}

export async function fetchCatalog(): Promise<CaseType[]> {
  const res = await fetch(`${BASE}/catalog`)
  if (!res.ok) throw new Error(`Каталог недоступен (${res.status})`)
  return res.json()
}

// Лента коллекций и список моделей для фильтров каталога.
export async function fetchCatalogFilters(): Promise<CatalogFilters> {
  const res = await fetch(`${BASE}/catalog/filters`)
  if (!res.ok) throw new Error(`Фильтры недоступны (${res.status})`)
  return res.json()
}

/** Карточка «Кастомный чехол» (скрыта в каталоге): вход только со страницы «Свой принт». */
export async function fetchCustomCase(): Promise<CaseType> {
  const res = await fetch(`${BASE}/catalog/custom`)
  if (!res.ok) throw new Error(`Карточка недоступна (${res.status})`)
  return res.json()
}

// Галерея выполненных заказов (только с разрешением клиента на публикацию).
// Картинки не критичны: при любой ошибке мини-приложение остаётся на заглушках.
export async function fetchMiniappImages(): Promise<MiniappImages> {
  const res = await fetch(`${BASE}/miniapp/images`)
  if (!res.ok) throw new Error(`Картинки недоступны (${res.status})`)
  return res.json()
}

export async function fetchPortfolio(): Promise<PortfolioItem[]> {
  const res = await fetch(`${BASE}/miniapp/portfolio`)
  if (!res.ok) throw new Error(`Галерея недоступна (${res.status})`)
  const data = await res.json()
  return Array.isArray(data) ? data : []
}

export interface ReviewItem {
  id: number
  name: string
  text: string
  date: string
  photoUrl?: string | null
}

// Опубликованные (прошедшие модерацию) отзывы.
export async function fetchReviews(): Promise<ReviewItem[]> {
  const res = await fetch(`${BASE}/reviews`)
  if (!res.ok) throw new Error(`Отзывы недоступны (${res.status})`)
  const data = await res.json()
  return (Array.isArray(data) ? data : []).map(
    (r: Record<string, unknown>, i: number): ReviewItem => ({
      id: (r.id as number) ?? i,
      name: (r.author_name as string) ?? (r.name as string) ?? 'Аноним',
      text: (r.text as string) ?? '',
      date: (r.date as string) ?? '',
      photoUrl: (r.photo_url as string) ?? (r.photoUrl as string) ?? null,
    }),
  )
}

export async function fetchFavorites(
  channel: 'tg' | 'max',
  channelUserId: string,
): Promise<number[]> {
  const q = new URLSearchParams({ channel, channel_user_id: channelUserId })
  const res = await fetch(`${BASE}/favorites?${q}`)
  if (!res.ok) throw new Error(`Избранное недоступно (${res.status})`)
  const data = (await res.json()) as { case_type_ids?: number[] }
  return Array.isArray(data.case_type_ids) ? data.case_type_ids : []
}

export async function toggleFavorite(
  channel: 'tg' | 'max',
  channelUserId: string,
  caseTypeId: number,
): Promise<number[]> {
  const res = await fetch(`${BASE}/favorites`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      channel,
      channel_user_id: channelUserId,
      case_type_id: caseTypeId,
    }),
  })
  if (!res.ok) throw new Error(`Не удалось обновить избранное (${res.status})`)
  const data = (await res.json()) as { case_type_ids?: number[] }
  return Array.isArray(data.case_type_ids) ? data.case_type_ids : []
}

// ── Заказ из мини-приложения (используется каналами без sendData, напр. MAX) ──
// Мини-приложение создаёт клиента и заказ через общий backend, затем передаёт
// боту id заказа deep-link'ом. В Telegram вместо этого работает WebApp.sendData.
export interface MiniClient {
  id: number
  phone: string | null
  total_discount: number
}

export async function upsertClient(
  channel: 'tg' | 'max',
  channelUserId: string,
  nickname?: string,
): Promise<MiniClient> {
  const res = await fetch(`${BASE}/clients/upsert`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ channel, channel_user_id: channelUserId, nickname }),
  })
  if (!res.ok) throw new Error(`Не удалось определить клиента (${res.status})`)
  return res.json()
}

export interface MiniOrder {
  id: number
  is_custom: boolean
  model_name: string | null
  client_price: number
}

export async function createOrder(
  clientId: number,
  caseTypeId: number,
  branch: 'standard' | 'custom',
  modelName: string,
): Promise<MiniOrder> {
  const res = await fetch(`${BASE}/orders`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      client_id: clientId,
      case_type_id: caseTypeId,
      branch,
      model_name: modelName,
    }),
  })
  if (!res.ok) {
    // Нет в наличии: сервер отдаёт готовый текст для клиента — показываем его, а не «ошибка 409».
    if (res.status === 409) {
      const body = (await res.json().catch(() => null)) as { detail?: { code?: string; message?: string } } | null
      if (body?.detail?.code === 'out_of_stock' && body.detail.message) {
        throw new OrderUnavailableError(body.detail.message)
      }
    }
    throw new Error(`Не удалось создать заказ (${res.status})`)
  }
  return res.json()
}

/** Модели нет на складе: заказать и оплатить нельзя, message можно показать клиенту. */
export class OrderUnavailableError extends Error {}

export function formatPrice(value: number): string {
  return new Intl.NumberFormat('ru-RU').format(value) + ' ₽'
}

/** Цена из каталога, та же, что бот пишет в подтверждении заказа. */
export function catalogPriceLabel(price: number): string {
  return formatPrice(price)
}

/** Нижняя цена витрины: минимум по карточкам каталога, а не фиксированные 1 000 ₽. */
export function catalogFromPriceLabel(prices: number[]): string | null {
  const known = prices.filter((price) => Number.isFinite(price) && price > 0)
  if (!known.length) return null
  return 'от ' + formatPrice(Math.min(...known))
}

// Русская плюрализация: plural(3, ['тип','типа','типов']) → 'типа'.
export function plural(n: number, forms: [string, string, string]): string {
  const abs = Math.abs(n) % 100
  const d = abs % 10
  if (abs > 10 && abs < 20) return forms[2]
  if (d > 1 && d < 5) return forms[1]
  if (d === 1) return forms[0]
  return forms[2]
}
