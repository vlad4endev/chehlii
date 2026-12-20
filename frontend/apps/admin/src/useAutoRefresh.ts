import { useEffect, useRef } from 'react'

/** Тот же шаг, что у бейджей меню и чата консультаций. */
export const AUTO_REFRESH_MS = 5000

/**
 * Периодически тихо перезапрашивает данные страницы, чтобы новые заказы и смена статусов
 * появлялись без F5.
 *
 * - Во фоновой вкладке не опрашивает (нагрузка на API зря), а при возврате на вкладку
 *   обновляет сразу.
 * - Следующий запрос не стартует, пока не закончился предыдущий (медленная сеть).
 * - `refresh` может меняться между рендерами — берётся последняя версия.
 */
export function useAutoRefresh(
  refresh: () => unknown,
  enabled = true,
  intervalMs = AUTO_REFRESH_MS,
): void {
  const latest = useRef(refresh)
  latest.current = refresh

  useEffect(() => {
    if (!enabled) return
    let inFlight = false

    const tick = async () => {
      if (inFlight || document.hidden) return
      inFlight = true
      try {
        await latest.current()
      } catch {
        // Тихое обновление: ошибку покажет следующая явная загрузка, данные остаются прежними.
      } finally {
        inFlight = false
      }
    }

    const onVisible = () => {
      if (!document.hidden) void tick()
    }

    const timer = window.setInterval(() => void tick(), intervalMs)
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [enabled, intervalMs])
}
