import { useCallback, useEffect, useMemo, useRef, useState } from 'react'

import { NO_MINIAPP_IMAGES, type CaseType, type Collection, type MiniappImages } from '@ui/types'
import { fetchCatalog, fetchCatalogFilters, fetchCustomCase, fetchMiniappImages } from '@ui/api'
import { BrandLogo } from '@ui/brand'
import { CatalogView } from '@ui/CatalogView'
import {
  type CatalogFilterState,
  DEFAULT_FILTERS,
  collectionsFromItems,
  modelsFromItems,
  publicItems,
} from '@ui/catalogFilter'

import { isMax } from './max'
import { isTelegram } from './telegram'
import { useFavorites } from './store'
import { CaseDetail } from './pages/CaseDetail'
import { Catalog } from './pages/Catalog'
import { CustomPrint } from './pages/CustomPrint'
import { Home } from './pages/Home'
import { Landing } from './pages/Landing'
import { OrderHandoff } from './pages/OrderHandoff'
import { Reviews } from './pages/Reviews'
import './landing.css'

// В обычном браузере показываем полноценный лендинг.
// В Telegram/MAX WebApp — табовый интерфейс мини-приложения.
const IN_BROWSER = !isTelegram() && !isMax()

type Tab = 'home' | 'catalog' | 'reviews' | 'favorites'
type Page = 'tabs' | 'custom-print'
type Status = 'loading' | 'error' | 'ready'

// ТЗ v5: вкладки с макета — Главная, Каталог, Отзывы, Избранное.
const TABS: { id: Tab; label: string }[] = [
  { id: 'home', label: 'Главная' },
  { id: 'catalog', label: 'Каталог' },
  { id: 'reviews', label: 'Отзывы' },
  { id: 'favorites', label: 'Избранное' },
]

const CUSTOM_CASE_ERROR = 'Не удалось открыть карточку — проверьте соединение и нажмите «Заказать» ещё раз.'

export function App() {
  const [tab, setTab] = useState<Tab>('home')
  const [page, setPage] = useState<Page>('tabs')
  const [items, setItems] = useState<CaseType[]>([])
  const [status, setStatus] = useState<Status>('loading')
  const [collections, setCollections] = useState<Collection[] | null>(null)
  const [models, setModels] = useState<string[] | null>(null)
  const [filters, setFilters] = useState<CatalogFilterState>(DEFAULT_FILTERS)
  const [selected, setSelected] = useState<CaseType | null>(null)
  const [ordered, setOrdered] = useState<{ item: CaseType; model: string } | null>(null)
  const [customCase, setCustomCase] = useState<CaseType | null>(null)
  const [customLoading, setCustomLoading] = useState(false)
  const [customError, setCustomError] = useState<string | null>(null)
  const tabsScroll = useRef(0)
  const [images, setImages] = useState<MiniappImages>(NO_MINIAPP_IMAGES)
  const favorites = useFavorites()

  useEffect(() => {
    fetchCatalog()
      .then((data) => {
        // Каталог показывает только публичные дизайны, даже если сервер вернул лишнее.
        setItems(publicItems(data))
        setStatus('ready')
      })
      .catch(() => setStatus('error'))
    // Без фильтров с сервера каталог работает на значениях из самих дизайнов (без обложек).
    fetchCatalogFilters()
      .then((f) => {
        setCollections(f.collections)
        setModels(f.models)
      })
      .catch(() => {})
    // Фото блоков задаёт заказчик в админке; без них остаются встроенные заглушки.
    fetchMiniappImages()
      .then(setImages)
      .catch(() => {})
  }, [])

  const favItems = useMemo(() => items.filter((i) => favorites.ids.has(i.id)), [items, favorites.ids])

  const openTab = useCallback((next: Tab) => {
    setTab(next)
    window.scrollTo({ top: 0 })
  }, [])

  const openCustomPrint = useCallback(() => {
    tabsScroll.current = window.scrollY
    setPage('custom-print')
    window.scrollTo({ top: 0 })
  }, [])

  const closeCustomPrint = useCallback(() => {
    setPage('tabs')
    setCustomError(null)
    // Возвращаем клиента туда, откуда он ушёл на «Свой принт».
    requestAnimationFrame(() => window.scrollTo({ top: tabsScroll.current }))
  }, [])

  // «Заказать» на странице «Свой принт» → карточка «Кастомный чехол» прямо в мини-приложении.
  const openCustomCase = useCallback(async () => {
    if (customLoading) return
    setCustomError(null)
    if (customCase) {
      setSelected(customCase)
      return
    }
    setCustomLoading(true)
    try {
      const item = await fetchCustomCase()
      setCustomCase(item)
      setSelected(item)
    } catch {
      setCustomError(CUSTOM_CASE_ERROR)
    } finally {
      setCustomLoading(false)
    }
  }, [customCase, customLoading])

  // Обычный браузер → премиум-лендинг вместо мини-аппа.
  if (IN_BROWSER) return <Landing items={items} />

  const catalogState = (
    <>
      {status === 'loading' && <div className="state">Загружаем каталог…</div>}
      {status === 'error' && (
        <div className="state">Не удалось загрузить каталог. Проверьте соединение и обновите страницу.</div>
      )}
    </>
  )

  return (
    <div className="app">
      {page === 'custom-print' ? (
        <header className="header header--sub">
          <button type="button" className="backlink" onClick={closeCustomPrint}>
            <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true">
              <path d="M19 12H5m6-6-6 6 6 6" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
            Свой принт
          </button>
          <div className="wordmark">
            <BrandLogo height={30} withMark={false} />
          </div>
        </header>
      ) : (
        <>
          <header className="header">
            <div className="wordmark">
              <BrandLogo height={30} withMark={false} />
            </div>
            <p className="tagline">
              Чехлы для iPhone с <span className="serif-it">дизайнерским или индивидуальным</span> принтом от
              Кейстоп
            </p>
          </header>

          <nav className="nav" aria-label="Разделы">
            {TABS.map((t) => (
              <button
                key={t.id}
                type="button"
                className={`nav__tab${tab === t.id ? ' nav__tab--active' : ''}`}
                aria-current={tab === t.id ? 'page' : undefined}
                onClick={() => openTab(t.id)}
              >
                {t.label}
                {t.id === 'favorites' && favorites.ids.size > 0 && (
                  <span className="nav__count">{favorites.ids.size}</span>
                )}
              </button>
            ))}
          </nav>
        </>
      )}

      <main className="main">
        {page === 'custom-print' && (
          <CustomPrint
            onBack={closeCustomPrint}
            onOrder={openCustomCase}
            ordering={customLoading}
            orderError={customError}
            covered={selected !== null || ordered !== null}
            images={images}
          />
        )}

        {page === 'tabs' && tab === 'home' && (
          <Home items={items} images={images} onOpenCatalog={() => openTab('catalog')} onOpenCustomPrint={openCustomPrint} />
        )}

        {page === 'tabs' && tab === 'catalog' && (
          <>
            {catalogState}
            {status === 'ready' && (
              <Catalog
                items={items}
                collections={collections ?? collectionsFromItems(items)}
                models={models ?? modelsFromItems(items)}
                filters={filters}
                onFiltersChange={setFilters}
                favorites={favorites.ids}
                onOpen={setSelected}
                onToggleFavorite={(i) => favorites.toggle(i.id)}
              />
            )}
          </>
        )}

        {page === 'tabs' && tab === 'favorites' && (
          <>
            {catalogState}
            {status === 'ready' && (
              <>
                <div className="pagehead">
                  <span className="meta">Избранное · {favItems.length}</span>
                  <h2 className="pagehead__title">Сохранённое</h2>
                </div>
                {favItems.length ? (
                  <CatalogView
                    items={favItems}
                    favorites={favorites.ids}
                    onOpen={setSelected}
                    onToggleFavorite={(i) => favorites.toggle(i.id)}
                  />
                ) : (
                  <div className="state">
                    Пока пусто. Нажмите на сердечко у чехла в каталоге — он появится здесь.
                  </div>
                )}
              </>
            )}
          </>
        )}

        {page === 'tabs' && tab === 'reviews' && <Reviews />}
      </main>

      {selected && (
        <CaseDetail
          item={selected}
          isFavorite={favorites.ids.has(selected.id)}
          onToggleFavorite={() => favorites.toggle(selected.id)}
          onClose={() => setSelected(null)}
          onOrdered={(model) => {
            setOrdered({ item: selected, model })
            setSelected(null)
          }}
        />
      )}

      {ordered && (
        <OrderHandoff item={ordered.item} model={ordered.model} onBack={() => setOrdered(null)} />
      )}
    </div>
  )
}
