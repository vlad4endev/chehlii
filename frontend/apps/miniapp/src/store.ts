import { useCallback, useEffect, useMemo, useState } from 'react'

import { fetchFavorites, toggleFavorite } from '@ui/api'

import { getMaxUser } from './max'
import { getTelegramUser } from './telegram'

// Избранное хранится на сервере и привязано к клиенту канала.
// localStorage остаётся запасным кэшем: без профиля мессенджера и при ошибке сети.
function identity(): { channel: 'tg' | 'max'; userId: string } | null {
  const tg = getTelegramUser()
  if (tg) return { channel: 'tg', userId: String(tg.id) }
  const max = getMaxUser()
  if (max) return { channel: 'max', userId: String(max.id) }
  return null
}

function storageKey(): string {
  const who = identity()
  return who ? `casetop:favorites:${who.channel}:${who.userId}` : 'casetop:favorites'
}

function read(key: string): number[] {
  try {
    const raw = localStorage.getItem(key)
    return raw ? (JSON.parse(raw) as number[]) : []
  } catch {
    return []
  }
}

export function useFavorites() {
  const key = useMemo(storageKey, [])
  const who = useMemo(identity, [])
  const [ids, setIds] = useState<Set<number>>(() => new Set(read(key)))

  useEffect(() => {
    localStorage.setItem(key, JSON.stringify([...ids]))
  }, [key, ids])

  useEffect(() => {
    if (!who) return
    let cancelled = false
    fetchFavorites(who.channel, who.userId)
      .then((serverIds) => {
        if (!cancelled) setIds(new Set(serverIds))
      })
      .catch(() => {
        /* сеть недоступна — остаёмся на локальном кэше */
      })
    return () => {
      cancelled = true
    }
  }, [who])

  const toggle = useCallback(
    (id: number) => {
      setIds((prev) => {
        const next = new Set(prev)
        if (next.has(id)) next.delete(id)
        else next.add(id)
        return next
      })
      if (!who) return
      toggleFavorite(who.channel, who.userId, id)
        .then((serverIds) => setIds(new Set(serverIds)))
        .catch(() => {
          /* локальное состояние уже обновлено */
        })
    },
    [who],
  )

  return { ids, toggle }
}
