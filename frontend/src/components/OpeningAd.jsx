import { useCallback, useEffect, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight, X } from 'lucide-react'
import {
  clickOpeningAdCta,
  dismissOpeningAd,
  getImageUrl,
  getOpeningAdToday,
  seenOpeningAd,
} from '../api/client'
import { openingAdFrame } from '../openingAdFrame'
import { claimOpeningAdLaunch } from '../openingAdLaunch'
import {
  adsFromResponse,
  AUTOPLAY_MS,
  closeCountdown,
  DOTS_BAR,
  PREVIEW_LINE,
  shouldAutoplay,
  stepIndex,
  swipeDirection,
} from '../openingAdCarousel'

function richParts(text) {
  return String(text || '').split(/(\*\*[^*]+\*\*)/g).map((part, index) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={index} className="font-black text-white">{part.slice(2, -2)}</strong>
    }
    return <span key={index}>{part}</span>
  })
}

/** Une pub : image (contain, zone masquée si absente), texte, bouton coloré. */
function Slide({ ad, frame: base, viewport, active, onCta, onError }) {
  const [imageFailed, setImageFailed] = useState(false)
  const [natural, setNatural] = useState({ width: 936, height: 1024 })
  const benefits = (ad?.benefits || []).map((item) => String(item || '').trim()).filter(Boolean).slice(0, 4)
  const image = !imageFailed && ad?.image_url ? getImageUrl(ad.image_url) : null
  const hasCta = Boolean(ad?.cta_label && ad?.cta_url)
  const frame = openingAdFrame({
    viewportWidth: viewport.width,
    viewportHeight: viewport.height,
    imageWidth: natural.width,
    imageHeight: natural.height,
    hasCta,
    hasImage: Boolean(image),
    bottomReserve: base.reserve,
  })

  async function openCta() {
    try {
      await onCta(ad)
    } catch {
      onError('Le clic n’a pas été enregistré.')
    }
    if (ad?.cta_url) {
      window.open(ad.cta_url, '_blank', 'noopener,noreferrer')
    }
  }

  return (
    <section
      className="flex h-full shrink-0 flex-col"
      style={{ width: base.cardWidth }}
      aria-hidden={!active}
      aria-roledescription="diapositive"
    >
      {image ? (
        <div className="flex w-full shrink-0 items-center justify-center" style={{ height: frame.slotHeight }}>
          <img
            src={image}
            alt=""
            width={frame.imageWidth}
            height={frame.imageHeight}
            className="object-contain"
            draggable={false}
            style={{ width: frame.imageWidth, height: frame.imageHeight, maxWidth: '100%' }}
            onLoad={(event) => {
              const img = event.currentTarget
              if (img.naturalWidth && img.naturalHeight) {
                setNatural({ width: img.naturalWidth, height: img.naturalHeight })
              }
            }}
            onError={() => setImageFailed(true)}
          />
        </div>
      ) : null}

      <div
        className={`shrink-0 overflow-y-auto px-4 ${image ? '' : 'my-auto'}`}
        style={{ maxHeight: frame.textMax }}
      >
        <h1 className={`${image ? 'text-xl' : 'text-2xl'} font-black leading-tight text-white`}>{ad?.title}</h1>
        {ad?.body ? (
          <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-white/90">{richParts(ad.body)}</p>
        ) : null}
        {benefits.length > 0 && (
          <ul className="mt-2 space-y-1">
            {benefits.map((item, index) => (
              <li key={`${index}-${item}`} className="text-sm font-semibold text-white">{item}</li>
            ))}
          </ul>
        )}
      </div>

      {hasCta ? (
        <div className="mt-auto flex shrink-0 items-center px-3" style={{ height: frame.cta }}>
          <button
            type="button"
            tabIndex={active ? 0 : -1}
            onClick={openCta}
            className="flex h-14 w-full items-center justify-center rounded-full bg-gradient-to-r from-orange-500 to-amber-400 text-lg font-black text-[#1c0a00]"
          >
            {ad.cta_label}
          </button>
        </div>
      ) : null}
    </section>
  )
}

/**
 * Fenêtre « Publicité » : une seule pub, ou un carrousel quand il y en a plusieurs.
 * `ads` (liste) ou `ad` (une seule, utilisé par l'aperçu de l'admin).
 * La croix ferme tout le carrousel ; elle apparaît après le compte à rebours
 * de la pub affichée.
 */
export default function OpeningAd({ ads, ad, preview = false, onDismiss, onCta, onSeen }) {
  const list = ads && ads.length > 0 ? ads : ad ? [ad] : []
  const count = list.length
  const multi = count > 1
  const [index, setIndex] = useState(0)
  const [shown, setShown] = useState({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [hover, setHover] = useState(false)
  const [touching, setTouching] = useState(false)
  const [dragX, setDragX] = useState(0)
  const closeRef = useRef(null)
  const touch = useRef(null)
  const seenIds = useRef(new Set())
  const current = list[Math.min(index, count - 1)]
  const [viewport, setViewport] = useState(() => ({
    width: typeof window === 'undefined' ? 390 : window.innerWidth,
    height: typeof window === 'undefined' ? 844 : window.innerHeight,
  }))
  const wide = viewport.width >= 768
  const reserve = (multi ? DOTS_BAR : 0) + (preview ? PREVIEW_LINE : 0)
  const base = {
    ...openingAdFrame({
      viewportWidth: viewport.width,
      viewportHeight: viewport.height,
      imageWidth: 1,
      imageHeight: 1,
      hasCta: false,
      bottomReserve: reserve,
    }),
    reserve,
  }
  const left = closeCountdown(list, current, shown)
  const paused = hover || touching || busy

  useEffect(() => {
    const onResize = () => setViewport({ width: window.innerWidth, height: window.innerHeight })
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])

  // Compte à rebours : chaque seconde passée sur une pub la rapproche de la croix.
  useEffect(() => {
    if (!current) return undefined
    const id = window.setInterval(() => {
      setShown((previous) => ({ ...previous, [current.id ?? 'preview']: (previous[current.id ?? 'preview'] || 0) + 1 }))
    }, 1000)
    return () => window.clearInterval(id)
  }, [current?.id])

  useEffect(() => {
    if (left === 0) closeRef.current?.focus()
  }, [left === 0])

  // Une vue par pub réellement affichée (jamais deux fois la même).
  useEffect(() => {
    if (preview || !current || seenIds.current.has(current.id)) return
    seenIds.current.add(current.id)
    if (onSeen) Promise.resolve(onSeen(current)).catch(() => {})
  }, [current?.id, preview])

  const go = useCallback(
    (direction) => setIndex((value) => stepIndex(value, count, direction)),
    [count],
  )

  // Défilement automatique, remis à zéro à chaque changement de pub et suspendu pendant l'interaction.
  useEffect(() => {
    if (!shouldAutoplay({ count, paused })) return undefined
    const id = window.setTimeout(() => go('next'), AUTOPLAY_MS)
    return () => window.clearTimeout(id)
  }, [count, paused, index, go])

  useEffect(() => {
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const onKey = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        event.stopPropagation()
      } else if (multi && event.key === 'ArrowRight') {
        go('next')
      } else if (multi && event.key === 'ArrowLeft') {
        go('prev')
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => {
      document.body.style.overflow = previous
      window.removeEventListener('keydown', onKey, true)
    }
  }, [multi, go])

  async function dismiss() {
    if (left > 0 || busy) return
    setBusy(true)
    setError('')
    try {
      await onDismiss(current)
    } catch {
      setError('Fermeture impossible. Réessayez.')
      setBusy(false)
    }
  }

  function onTouchStart(event) {
    const point = event.touches[0]
    touch.current = { x: point.clientX, y: point.clientY }
    setTouching(true)
  }

  function onTouchMove(event) {
    if (!touch.current) return
    const point = event.touches[0]
    const dx = point.clientX - touch.current.x
    const dy = point.clientY - touch.current.y
    if (swipeDirection(dx, dy, 8)) setDragX(dx)
  }

  function onTouchEnd(event) {
    const start = touch.current
    touch.current = null
    setTouching(false)
    setDragX(0)
    if (!start || !multi) return
    const point = event.changedTouches[0]
    const direction = swipeDirection(point.clientX - start.x, point.clientY - start.y)
    if (direction) go(direction)
  }

  return (
    <div
      className="fixed inset-0 z-[80] flex items-center justify-center overflow-hidden bg-black"
      role="dialog"
      aria-modal="true"
      aria-label="Publicité"
    >
      <div className="relative" style={{ width: base.cardWidth, height: base.cardHeight, maxHeight: '100dvh' }}>
        <article
          className="relative flex h-full w-full flex-col overflow-hidden bg-[#070B14] sm:rounded-[28px] sm:ring-1 sm:ring-white/15"
          aria-roledescription={multi ? 'carrousel' : undefined}
          onMouseEnter={() => setHover(true)}
          onMouseLeave={() => setHover(false)}
        >
          <header
            className="flex shrink-0 items-center justify-between gap-3 px-3"
            style={{ height: base.topBar }}
          >
            <span className="rounded-full bg-white/10 px-2.5 py-1 text-[11px] font-bold uppercase tracking-[0.16em] text-white">
              {preview ? 'Aperçu' : 'Publicité'}
            </span>
            {left > 0 ? (
              <span className="pointer-events-none rounded-full bg-white/10 px-3 py-2 text-sm font-semibold text-white" aria-live="polite">
                Passer dans {left} s
              </span>
            ) : (
              <button
                ref={closeRef}
                type="button"
                onClick={dismiss}
                disabled={busy}
                aria-label="Fermer la publicité"
                className="flex h-11 w-11 items-center justify-center rounded-full bg-white/10 text-white ring-1 ring-white/40 focus:outline-none focus-visible:ring-2 focus-visible:ring-orange-300"
              >
                <X className="h-6 w-6" strokeWidth={2.5} />
              </button>
            )}
          </header>

          {preview ? (
            <p
              className="shrink-0 px-4 text-[11px] font-bold uppercase tracking-[0.14em] text-orange-200"
              style={{ height: PREVIEW_LINE }}
            >
              Vue non enregistrée
            </p>
          ) : null}

          <div
            className="min-h-0 flex-1 overflow-hidden"
            style={{ touchAction: 'pan-y' }}
            onTouchStart={onTouchStart}
            onTouchMove={onTouchMove}
            onTouchEnd={onTouchEnd}
            onTouchCancel={onTouchEnd}
          >
            <div
              className="flex h-full"
              style={{
                width: base.cardWidth * count,
                transform: `translateX(${-index * base.cardWidth + dragX}px)`,
                transition: dragX ? 'none' : 'transform 320ms ease',
              }}
            >
              {list.map((item, position) => (
                <Slide
                  key={item.id ?? position}
                  ad={item}
                  frame={base}
                  viewport={viewport}
                  active={position === index}
                  onCta={onCta || (async () => {})}
                  onError={setError}
                />
              ))}
            </div>
          </div>

          {error && (
            <p className="pointer-events-none absolute inset-x-0 bottom-9 z-10 px-4 text-center text-sm font-semibold text-red-200">
              {error}
            </p>
          )}

          {multi ? (
            <div
              className="flex shrink-0 items-center justify-center gap-2"
              style={{ height: DOTS_BAR }}
              role="tablist"
              aria-label="Pubs"
            >
              {list.map((item, position) => (
                <button
                  key={item.id ?? position}
                  type="button"
                  role="tab"
                  aria-selected={position === index}
                  aria-label={`Pub ${position + 1} sur ${count}`}
                  onClick={() => setIndex(position)}
                  className={`h-2.5 rounded-full transition-all ${
                    position === index ? 'w-6 bg-orange-400' : 'w-2.5 bg-white/40'
                  }`}
                />
              ))}
            </div>
          ) : null}
        </article>

        {multi && wide ? (
          <>
            <button
              type="button"
              onClick={() => go('prev')}
              aria-label="Pub précédente"
              className="absolute -left-16 top-1/2 flex h-12 w-12 -translate-y-1/2 items-center justify-center rounded-full bg-white/10 text-white ring-1 ring-white/30 hover:bg-white/20"
              onMouseEnter={() => setHover(true)}
              onMouseLeave={() => setHover(false)}
            >
              <ChevronLeft className="h-7 w-7" />
            </button>
            <button
              type="button"
              onClick={() => go('next')}
              aria-label="Pub suivante"
              className="absolute -right-16 top-1/2 flex h-12 w-12 -translate-y-1/2 items-center justify-center rounded-full bg-white/10 text-white ring-1 ring-white/30 hover:bg-white/20"
              onMouseEnter={() => setHover(true)}
              onMouseLeave={() => setHover(false)}
            >
              <ChevronRight className="h-7 w-7" />
            </button>
          </>
        ) : null}
      </div>
    </div>
  )
}

export function OpeningAdGate() {
  const [ads, setAds] = useState([])

  useEffect(() => {
    if (!claimOpeningAdLaunch()) return undefined
    let cancel = false
    getOpeningAdToday()
      .then((data) => {
        const list = adsFromResponse(data)
        if (!cancel && list.length > 0) setAds(list)
      })
      .catch(() => {})
    return () => {
      cancel = true
    }
  }, [])

  if (ads.length === 0) return null

  return (
    <OpeningAd
      ads={ads}
      onSeen={async (item) => {
        try {
          await seenOpeningAd(item.id, 'web')
        } catch {
          /* la vue manquante ne bloque pas l'affichage */
        }
      }}
      onDismiss={async (item) => {
        try {
          await dismissOpeningAd(item.id, 'web')
        } catch (err) {
          if (err?.response?.status === 403) {
            setAds([])
            return
          }
          throw err
        }
        setAds([])
      }}
      onCta={async (item) => {
        try {
          await clickOpeningAdCta(item.id, 'web')
        } catch {
          /* le lien s'ouvre quand même */
        }
      }}
    />
  )
}
