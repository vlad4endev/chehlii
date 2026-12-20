import { useEffect, useRef } from 'react'

import { maxBackButton } from './max'
import { backButton } from './telegram'

// Нативная кнопка «Назад» Telegram/MAX для экрана, пока он активен.
// active=false — экран перекрыт другим (карточка товара сама управляет кнопкой), и мы
// её не трогаем; когда он снова сверху, кнопка показывается заново.
export function useNativeBack(handler: () => void, active = true): void {
  const latest = useRef(handler)
  latest.current = handler

  useEffect(() => {
    if (!active) return
    const onClick = () => latest.current()
    const buttons = [backButton(), maxBackButton()].filter((b) => b !== undefined)
    for (const b of buttons) {
      b.show()
      b.onClick(onClick)
    }
    return () => {
      for (const b of buttons) {
        b.offClick?.(onClick)
        b.hide()
      }
    }
  }, [active])
}
