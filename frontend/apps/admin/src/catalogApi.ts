import { apiGet, apiSend, apiUpload } from './api'

export interface ModelAvailability {
  model_name: string
  is_available: boolean
  photo_url: string | null
  stock: number
}

export interface CaseTypeAdmin {
  id: number
  name: string
  is_custom: boolean
  description: string | null
  photo_url: string | null
  cost: number
  margin: number
  client_price: number
  is_active: boolean
  plate_type: 'silver' | 'black' | null
  collection_id: number | null
  orders_count: number
  models: ModelAvailability[]
}

export interface CaseTypeInput {
  name: string
  is_custom: boolean
  description: string | null
  photo_url: string | null
  cost: number
  margin: number
  is_active: boolean
  plate_type: 'silver' | 'black'
  collection_id: number | null
  models: ModelAvailability[]
}

// Загружает изображение и возвращает относительный URL (`/media/catalog/…`).
export const uploadCatalogPhoto = (file: File) =>
  apiUpload<{ url: string }>('/admin/media', file).then((r) => r.url)

export const fetchCaseTypes = () => apiGet<CaseTypeAdmin[]>('/admin/case-types')
export const fetchIphoneModels = () => apiGet<string[]>('/admin/case-types/iphone-models')
export const createIphoneModel = (body: { name: string; enable_on_all?: boolean }) =>
  apiSend<string[]>('POST', '/admin/case-types/iphone-models', body)

/** Модель со сводкой: сколько заказов и остатка, можно ли удалить (и если нет — почему). */
export interface IphoneModelDetail {
  name: string
  orders: number
  stock_qty: number
  group_name: string | null
  can_delete: boolean
  delete_blocker: string | null
}

export const fetchIphoneModelDetails = () =>
  apiGet<IphoneModelDetail[]>('/admin/case-types/iphone-models/details')

// Имя может содержать «|» и «/» (модель с двойным названием) — кодируем целиком.
const modelPath = (name: string) => `/admin/case-types/iphone-models/${encodeURIComponent(name)}`

export const renameIphoneModel = (name: string, newName: string) =>
  apiSend<string[]>('PATCH', modelPath(name), { name: newName })

export const deleteIphoneModel = (name: string) => apiSend<string[]>('DELETE', modelPath(name))
export const createCaseType = (body: CaseTypeInput) =>
  apiSend<CaseTypeAdmin>('POST', '/admin/case-types', body)
export const updateCaseType = (id: number, body: CaseTypeInput) =>
  apiSend<CaseTypeAdmin>('PATCH', `/admin/case-types/${id}`, body)
export const deleteCaseType = (id: number) => apiSend<void>('DELETE', `/admin/case-types/${id}`)

// ── Коллекции готовых дизайнов (лента «Коллекции» в каталоге мини-приложения) ──
export interface CollectionAdmin {
  id: number
  name: string
  cover_url: string | null
  sort_order: number
  is_active: boolean
  designs_count: number
}

export interface CollectionInput {
  name: string
  cover_url: string | null
  sort_order: number
  is_active: boolean
}

export const fetchCollections = () => apiGet<CollectionAdmin[]>('/admin/collections')
export const createCollection = (body: CollectionInput) =>
  apiSend<CollectionAdmin>('POST', '/admin/collections', body)
export const updateCollection = (id: number, body: CollectionInput) =>
  apiSend<CollectionAdmin>('PATCH', `/admin/collections/${id}`, body)
export const deleteCollection = (id: number) => apiSend<void>('DELETE', `/admin/collections/${id}`)

// ── Галерея «Что мы делаем» на странице «Свой принт» ──
// Картинки блоков ТЗ v5 (главная и «Технологии печати»); null — заглушка мини-приложения.
export interface MiniappImages {
  home_catalog: string | null
  home_custom: string | null
  tech_classic: string | null
  tech_mirror: string | null
  tech_matte: string | null
}

export const fetchMiniappImages = () => apiGet<MiniappImages>('/admin/miniapp/images')
export const saveMiniappImages = (images: MiniappImages) =>
  apiSend<MiniappImages>('PUT', '/admin/miniapp/images', images)

export interface PortfolioItem {
  image_url: string
  caption: string
  client_consent: boolean // клиент разрешил публикацию — без этого фото в мини-приложение не уйдёт
}

export const fetchPortfolio = () => apiGet<PortfolioItem[]>('/admin/miniapp/portfolio')
export const savePortfolio = (items: PortfolioItem[]) =>
  apiSend<PortfolioItem[]>('PUT', '/admin/miniapp/portfolio', { items })
