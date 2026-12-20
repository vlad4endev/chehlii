// Загрузка фото каталога: превью-кнопка, замена и удаление. Общая для типов чехлов и коллекций.
import { useRef, useState } from 'react'

import { ApiError, mediaUrl } from '../api'
import { uploadCatalogPhoto } from '../catalogApi'

// Загрузка изображения: клик по плитке открывает выбор файла, превью — сразу
// после загрузки. size='cover' — крупнее (обложка), 'model' — компактно в строке.
export function PhotoUpload({
  url,
  onChange,
  size = 'model',
}: {
  url: string | null
  onChange: (url: string | null) => void
  size?: 'cover' | 'model'
}) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)

  async function pick(file?: File) {
    if (!file) return
    setErr(null)
    setBusy(true)
    try {
      onChange(await uploadCatalogPhoto(file))
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : 'Не удалось загрузить')
    } finally {
      setBusy(false)
      if (inputRef.current) inputRef.current.value = ''
    }
  }

  return (
    <div className={`photoup photoup--${size}`}>
      <button
        type="button"
        className="photoup__thumb"
        onClick={() => inputRef.current?.click()}
        disabled={busy}
        title={url ? 'Заменить фото' : 'Загрузить фото'}
      >
        {url ? (
          <img src={mediaUrl(url)} alt="" />
        ) : (
          <span className="photoup__ph">{busy ? '…' : '+'}</span>
        )}
      </button>
      {url && !busy && (
        <button
          type="button"
          className="photoup__rm"
          onClick={() => onChange(null)}
          aria-label="Удалить фото"
        >
          ✕
        </button>
      )}
      <input
        ref={inputRef}
        type="file"
        accept="image/png,image/jpeg,image/webp,image/gif"
        hidden
        onChange={(e) => pick(e.target.files?.[0])}
      />
      {err && <span className="photoup__err">{err}</span>}
    </div>
  )
}
