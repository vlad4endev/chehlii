// Векторные иллюстрации мини-приложения. По ТЗ v5 итоговые изображения ещё не выбраны,
// поэтому рисуем их сами, пока заказчик не загрузит фото в админке (Настройки → мини-приложение).
import { useId, useState, type ReactNode } from 'react'

import { mediaUrl } from '@ui/api'

/**
 * Фото из админки, а пока его нет или оно не загрузилось — встроенная иллюстрация.
 * Картинка декоративная: смысл блока передают текст и кнопка рядом.
 */
export function PhotoOr({
  src,
  className,
  fallbackClassName = className,
  children,
}: {
  src: string | null
  className: string
  fallbackClassName?: string
  children: ReactNode
}) {
  const url = mediaUrl(src)
  const [failedUrl, setFailedUrl] = useState<string | null>(null)
  if (!url || failedUrl === url) {
    return (
      <div className={fallbackClassName} aria-hidden="true">
        {children}
      </div>
    )
  }
  return (
    <div className={`${className} photo-or`} aria-hidden="true">
      <img src={url} alt="" loading="lazy" decoding="async" onError={() => setFailedUrl(url)} />
    </div>
  )
}

/** Четырёхлучевая «искра» — фирменный мотив принтов на макетах. */
function sparkle(cx: number, cy: number, r: number): string {
  return `M${cx} ${cy - r}Q${cx} ${cy} ${cx + r} ${cy}Q${cx} ${cy} ${cx} ${cy + r}Q${cx} ${cy} ${cx - r} ${cy}Q${cx} ${cy} ${cx} ${cy - r}Z`
}

/** Задняя крышка чехла с блоком камеры; рисунок принта передаётся детьми (в координатах крышки). */
function CaseBack({
  fill,
  edge,
  children,
}: {
  fill: string
  edge: string
  children?: React.ReactNode
}) {
  return (
    <g>
      <rect x="0" y="0" width="150" height="300" rx="30" fill={edge} />
      <rect x="5" y="5" width="140" height="290" rx="26" fill={fill} />
      {children}
      <rect x="14" y="14" width="62" height="66" rx="18" fill="#1d1d20" opacity="0.92" />
      <circle cx="34" cy="34" r="11" fill="#3b3c41" />
      <circle cx="34" cy="34" r="6.5" fill="#0d0d0f" />
      <circle cx="34" cy="60" r="11" fill="#3b3c41" />
      <circle cx="34" cy="60" r="6.5" fill="#0d0d0f" />
      <circle cx="58" cy="47" r="11" fill="#3b3c41" />
      <circle cx="58" cy="47" r="6.5" fill="#0d0d0f" />
    </g>
  )
}

/** Главная, блок «Свой принт»: рисунок клиента → чехол с этим принтом. */
export function IdeaVisual() {
  return (
    <svg viewBox="0 0 320 200" width="100%" height="100%" preserveAspectRatio="xMidYMid meet">
      {/* Листок с рисунком клиента */}
      <g transform="translate(40 34) rotate(-7 60 70)">
        <rect x="0" y="0" width="120" height="140" rx="6" fill="#ffffff" stroke="#e2e1de" />
        <path
          d={sparkle(60, 64, 38)}
          fill="none"
          stroke="#2b2c30"
          strokeWidth="2.4"
          strokeLinejoin="round"
        />
        <path d={sparkle(92, 30, 11)} fill="none" stroke="#2b2c30" strokeWidth="2" />
        <path d="M22 118c14-6 30-6 44 0s30 6 34 0" fill="none" stroke="#9a9a9f" strokeWidth="1.6" strokeLinecap="round" />
      </g>
      {/* Перенос на чехол */}
      <path d="M170 100h24" stroke="#77797d" strokeWidth="1.8" strokeDasharray="3 4" strokeLinecap="round" />
      <path d="M192 94l7 6-7 6" fill="none" stroke="#77797d" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
      {/* Чехол с принтом */}
      <g transform="translate(212 22) scale(0.52)">
        <ellipse cx="78" cy="306" rx="64" ry="8" fill="#000" opacity="0.12" />
        <CaseBack fill="#232427" edge="#151518">
          <path d={sparkle(80, 178, 46)} fill="#f4f4f3" />
          <path d={sparkle(114, 124, 14)} fill="#f4f4f3" />
        </CaseBack>
      </g>
    </svg>
  )
}

export type TechVariant = 'classic' | 'mirror' | 'matte'

/** «Технологии печати»: крупный фрагмент чехла для каждой технологии. */
export function TechArt({ variant }: { variant: TechVariant }) {
  const id = useId().replace(/:/g, '')
  const mirror = `${id}-mirror`
  const gloss = `${id}-gloss`

  const fragment =
    variant === 'classic' ? (
      <CaseBack fill="#e9e6e1" edge="#d3cfc8">
        {/* Принт на всю поверхность: сетка искр без полей */}
        {[0, 1, 2, 3].map((row) =>
          [0, 1].map((col) => (
            <path
              key={`${row}-${col}`}
              d={sparkle(40 + col * 72 + (row % 2) * 34, 112 + row * 58, row % 2 ? 16 : 26)}
              fill="#1e1f22"
            />
          )),
        )}
      </CaseBack>
    ) : variant === 'mirror' ? (
      <CaseBack fill={`url(#${mirror})`} edge="#8f9196">
        <path d={sparkle(84, 186, 52)} fill="#18191c" />
        <path d={sparkle(118, 116, 16)} fill="#18191c" />
      </CaseBack>
    ) : (
      <CaseBack fill="#2a2b2f" edge="#1a1b1e">
        <path d={sparkle(84, 186, 52)} fill={`url(#${gloss})`} />
        <path d={sparkle(118, 116, 16)} fill={`url(#${gloss})`} />
      </CaseBack>
    )

  // Фрагмент по-разному повёрнут и уходит за край — как на инфографике.
  const place =
    variant === 'mirror'
      ? 'translate(18 -70) rotate(-28 75 150)'
      : variant === 'classic'
        ? 'translate(196 -40) rotate(24 75 150)'
        : 'translate(200 -20) rotate(-18 75 150)'

  return (
    <svg viewBox="0 0 340 150" width="100%" height="100%" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
      <defs>
        <linearGradient id={mirror} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#fbfbfb" />
          <stop offset="0.45" stopColor="#b9bbc0" />
          <stop offset="0.6" stopColor="#f1f2f3" />
          <stop offset="1" stopColor="#8c8f95" />
        </linearGradient>
        <linearGradient id={gloss} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#ffffff" />
          <stop offset="0.5" stopColor="#c9cacd" />
          <stop offset="1" stopColor="#6e7075" />
        </linearGradient>
      </defs>
      <g transform={place}>{fragment}</g>
    </svg>
  )
}
