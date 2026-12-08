import { useEffect, useRef, useState } from 'react'
import { X } from 'lucide-react'
import { clickOpeningAdCta, dismissOpeningAd, getImageUrl, getOpeningAdToday } from '../api/client'
import { openingAdFrame } from '../openingAdFrame'
import { claimOpeningAdLaunch } from '../openingAdLaunch'

function richParts(text) {
  return String(text || '').split(/(\*\*[^*]+\*\*)/g).map((part, index) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={index} className="font-black text-white">{part.slice(2, -2)}</strong>
    }
    return <span key={index}>{part}</span>
  })
}

export default function OpeningAd({ ad, preview = false, onDismiss, onCta }) {
  const seconds = Math.min(60, Math.max(1, Number(ad?.countdown_seconds) || 5))
  const [left, setLeft] = useState(seconds)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [imageFailed, setImageFailed] = useState(false)
  const closeRef = useRef(null)
  const benefits = (ad?.benefits || []).map((item) => String(item || '').trim()).filter(Boolean).slice(0, 4)
  const image = !imageFailed && ad?.image_url ? getImageUrl(ad.image_url) : null
  const hasCta = Boolean(ad?.cta_label && ad?.cta_url)
  const [viewport, setViewport] = useState(() => ({
    width: typeof window === 'undefined' ? 390 : window.innerWidth,
    height: typeof window === 'undefined' ? 844 : window.innerHeight,
  }))
  const [natural, setNatural] = useState({ width: 936, height: 1024 })

  useEffect(() => {
    const onResize = () => setViewport({ width: window.innerWidth, height: window.innerHeight })
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])

  const frame = openingAdFrame({
    viewportWidth: viewport.width,
    viewportHeight: viewport.height,
    imageWidth: natural.width,
    imageHeight: natural.height,
    hasCta,
  })

  useEffect(() => {
    setLeft(seconds)
    setImageFailed(false)
    const id = window.setInterval(() => {
      setLeft((current) => (current <= 1 ? 0 : current - 1))
    }, 1000)
    return () => window.clearInterval(id)
  }, [ad?.id, seconds])

  useEffect(() => {
    if (left === 0) closeRef.current?.focus()
  }, [left])

  useEffect(() => {
    const previous = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const blockEscape = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        event.stopPropagation()
      }
    }
    window.addEventListener('keydown', blockEscape, true)
    return () => {
      document.body.style.overflow = previous
      window.removeEventListener('keydown', blockEscape, true)
    }
  }, [])

  async function dismiss() {
    if (left > 0 || busy) return
    setBusy(true)
    setError('')
    try {
      await onDismiss()
    } catch {
      setError('Fermeture impossible. Réessayez.')
      setBusy(false)
    }
  }

  async function openCta() {
    try {
      await onCta()
    } catch {
      setError('Le clic n’a pas été enregistré.')
    }
    if (ad?.cta_url) {
      window.open(ad.cta_url, '_blank', 'noopener,noreferrer')
    }
  }

  return (
    <div
      className="fixed inset-0 z-[80] flex items-center justify-center overflow-hidden bg-black"
      role="dialog"
      aria-modal="true"
      aria-label="Publicité"
    >
      <article
        className="flex w-full max-w-full flex-col overflow-hidden bg-[#070B14] sm:rounded-[28px] sm:ring-1 sm:ring-white/15"
        style={{ width: frame.cardWidth, height: frame.cardHeight, maxHeight: '100dvh' }}
      >
        <header
          className="flex shrink-0 items-center justify-between gap-3 px-3"
          style={{ height: frame.topBar }}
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

        <div
          className="flex w-full shrink-0 items-center justify-center"
          style={{ height: frame.slotHeight }}
        >
          {image ? (
            <img
              src={image}
              alt=""
              width={frame.imageWidth}
              height={frame.imageHeight}
              className="object-contain"
              style={{ width: frame.imageWidth, height: frame.imageHeight, maxWidth: '100%' }}
              onLoad={(event) => {
                const img = event.currentTarget
                if (img.naturalWidth && img.naturalHeight) {
                  setNatural({ width: img.naturalWidth, height: img.naturalHeight })
                }
              }}
              onError={() => setImageFailed(true)}
            />
          ) : (
            <div
              className="w-full bg-[radial-gradient(circle_at_50%_30%,#fb923c_0%,#7c2d12_42%,#070B14_100%)]"
              style={{ height: Math.min(frame.slotHeight, 220) }}
            />
          )}
        </div>

        <div className="shrink-0 overflow-y-auto px-4" style={{ maxHeight: frame.textMax }}>
          {preview ? (
            <p className="mb-1 text-[11px] font-bold uppercase tracking-[0.14em] text-orange-200">
              Vue non enregistrée
            </p>
          ) : null}
          <h1 className="text-xl font-black leading-tight text-white">{ad?.title}</h1>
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
          {error && <p className="mt-2 text-center text-sm font-semibold text-red-200">{error}</p>}
        </div>

        {hasCta ? (
          <div className="mt-auto flex shrink-0 items-center px-3" style={{ height: frame.cta }}>
            <button
              type="button"
              onClick={openCta}
              className="flex h-14 w-full items-center justify-center rounded-full bg-gradient-to-r from-orange-500 to-amber-400 text-lg font-black text-[#1c0a00]"
            >
              {ad.cta_label}
            </button>
          </div>
        ) : null}
      </article>
    </div>
  )
}

export function OpeningAdGate() {
  const [ad, setAd] = useState(null)

  useEffect(() => {
    if (!claimOpeningAdLaunch()) return undefined
    let cancel = false
    getOpeningAdToday()
      .then((data) => {
        if (!cancel && data?.show && data.announcement) setAd(data.announcement)
      })
      .catch(() => {})
    return () => {
      cancel = true
    }
  }, [])

  if (!ad) return null

  return (
    <OpeningAd
      ad={ad}
      onDismiss={async () => {
        try {
          await dismissOpeningAd(ad.id, 'web')
        } catch (err) {
          if (err?.response?.status === 403) {
            setAd(null)
            return
          }
          throw err
        }
        setAd(null)
      }}
      onCta={async () => {
        try {
          await clickOpeningAdCta(ad.id, 'web')
        } catch {
          /* le lien s'ouvre quand même */
        }
      }}
    />
  )
}
