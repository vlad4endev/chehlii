// Доменные типы каталога — общие для мини-приложения и лендинга.

export interface CaseModel {
  model_name: string
  is_available: boolean
  photo_url: string | null
  in_stock: boolean
}

export interface CaseType {
  id: number
  name: string
  is_custom: boolean
  description: string | null
  photo_url: string | null
  client_price: number
  models: CaseModel[]
  // Витрина каталога (ТЗ v5). Необязательны: старый бэкенд их не отдаёт.
  collection_id?: number | null
  collection_name?: string | null
  created_at?: string | null // ISO — «Сначала новые»
  popularity?: number // «Популярные»
}

/** Коллекция готовых дизайнов — миниатюра в ленте «Коллекции». */
export interface Collection {
  id: number
  name: string
  cover_url: string | null
}

export interface CatalogFilters {
  collections: Collection[]
  models: string[] // модели iPhone, для которых есть дизайны, в порядке канона
}

/** Выполненный заказ в галерее «Что мы делаем». */
export interface PortfolioItem {
  image_url: string
  caption: string
}
