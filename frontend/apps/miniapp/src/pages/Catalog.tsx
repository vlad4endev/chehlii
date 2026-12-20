// Каталог · вариант Б (ТЗ v5, стр. 4): лента коллекций, модель iPhone и сортировка,
// счётчик дизайнов и сетка в две колонки. Сетка и счётчик обновляются сразу.
import type { CaseType, Collection } from '@ui/types'
import { mediaUrl } from '@ui/api'
import { CatalogView } from '@ui/CatalogView'
import {
  type CatalogFilterState,
  type CatalogSort,
  DEFAULT_FILTERS,
  SORT_LABELS,
  filterCatalog,
  isDefaultFilters,
} from '@ui/catalogFilter'

export function Catalog({
  items,
  collections,
  models,
  filters,
  onFiltersChange,
  favorites,
  onOpen,
  onToggleFavorite,
}: {
  items: CaseType[]
  collections: Collection[]
  models: string[]
  filters: CatalogFilterState
  onFiltersChange: (f: CatalogFilterState) => void
  favorites: Set<number>
  onOpen: (item: CaseType) => void
  onToggleFavorite: (item: CaseType) => void
}) {
  const shown = filterCatalog(items, filters)
  const active = collections.find((c) => c.id === filters.collectionId)
  const set = (patch: Partial<CatalogFilterState>) => onFiltersChange({ ...filters, ...patch })
  const reset = () => onFiltersChange(DEFAULT_FILTERS)

  return (
    <section className="cat" aria-label="Каталог">
      <div className="cat__head">
        <h2 className="cat__title serif-it">Коллекции</h2>
        {!isDefaultFilters(filters) && (
          <button type="button" className="linkbtn" onClick={reset}>
            Сбросить
          </button>
        )}
      </div>

      <div className="colls" role="group" aria-label="Коллекции">
        <CollectionTile
          label="Все"
          selected={filters.collectionId === null}
          onSelect={() => set({ collectionId: null })}
        >
          <AllIcon />
        </CollectionTile>
        {collections.map((c) => (
          <CollectionTile
            key={c.id}
            label={c.name}
            selected={filters.collectionId === c.id}
            onSelect={() => set({ collectionId: c.id })}
          >
            {c.cover_url ? (
              <img src={mediaUrl(c.cover_url) ?? ''} alt="" loading="lazy" />
            ) : (
              <span className="coll__letter serif-it">{c.name.slice(0, 1)}</span>
            )}
          </CollectionTile>
        ))}
      </div>

      <div className="cat__selects">
        <label className="select">
          <span className="sr-only">Модель iPhone</span>
          <select value={filters.model ?? ''} onChange={(e) => set({ model: e.target.value || null })}>
            <option value="">Все модели</option>
            {models.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </label>
        <label className="select">
          <span className="sr-only">Сортировка</span>
          <select value={filters.sort} onChange={(e) => set({ sort: e.target.value as CatalogSort })}>
            {(Object.keys(SORT_LABELS) as CatalogSort[]).map((s) => (
              <option key={s} value={s}>
                {SORT_LABELS[s]}
              </option>
            ))}
          </select>
        </label>
      </div>

      <p className="meta cat__count" aria-live="polite">
        {active?.name ?? 'Все дизайны'} · {shown.length}
      </p>

      {shown.length > 0 ? (
        <CatalogView items={shown} favorites={favorites} onOpen={onOpen} onToggleFavorite={onToggleFavorite} />
      ) : (
        <div className="state state--compact">
          <p>Под эти фильтры дизайнов пока нет.</p>
          <button type="button" className="btn btn--soft" onClick={reset}>
            Сбросить фильтры
          </button>
        </div>
      )}
    </section>
  )
}

function CollectionTile({
  label,
  selected,
  onSelect,
  children,
}: {
  label: string
  selected: boolean
  onSelect: () => void
  children: React.ReactNode
}) {
  return (
    <button type="button" className={`coll${selected ? ' coll--on' : ''}`} aria-pressed={selected} onClick={onSelect}>
      <span className="coll__thumb" aria-hidden="true">
        {children}
      </span>
      <span className="coll__label">{label}</span>
    </button>
  )
}

function AllIcon() {
  return (
    <svg width="26" height="26" viewBox="0 0 24 24" aria-hidden="true">
      {[3, 13].map((x) =>
        [3, 13].map((y) => (
          <rect key={`${x}-${y}`} x={x} y={y} width="8" height="8" rx="1.5" fill="none" stroke="currentColor" strokeWidth="1.5" />
        )),
      )}
    </svg>
  )
}
