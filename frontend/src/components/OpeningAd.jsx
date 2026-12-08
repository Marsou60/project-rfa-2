import { useEffect, useRef, useState } from 'react'
import { X } from 'lucide-react'
import { clickOpeningAdCta, dismissOpeningAd, getImageUrl, getOpeningAdToday } from '../api/client'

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
      className="fixed inset-0 z-[80] flex items-center justify-center bg-black"
      role="dialog"
      aria-modal="true"
      aria-label="Publicité"
    >
      <article className="relative h-full max-h-full w-full overflow-hidden bg-[#070B14] sm:h-[min(92dvh,860px)] sm:max-h-[92dvh] sm:w-auto sm:aspect-[9/16] sm:rounded-[28px] sm:shadow-[0_30px_80px_rgba(0,0,0,0.65)] sm:ring-1 sm:ring-white/15">
        {image ? (
          <img
            src={image}
            alt=""
            className="absolute inset-0 h-full w-full object-cover"
            onError={() => setImageFailed(true)}
          />
        ) : (
          <div className="absolute inset-0 bg-[radial-gradient(circle_at_50%_18%,#fb923c_0%,#c2410c_26%,#1e1b4b_62%,#070B14_100%)]" />
        )}
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-black/55 via-black/10 to-black/80" />

        <div className="absolute inset-x-0 top-0 z-20 flex items-start justify-between gap-3 px-4 pt-[max(14px,env(safe-area-inset-top))]">
          <span className="rounded-full bg-black/60 px-2.5 py-1 text-[11px] font-bold uppercase tracking-[0.16em] text-white backdrop-blur-md">
            Publicité
          </span>
          {left > 0 ? (
            <span
              className="pointer-events-none rounded-full bg-black/60 px-3 py-2 text-sm font-semibold text-white backdrop-blur-md"
              aria-live="polite"
            >
              Passer dans {left} s
            </span>
          ) : (
            <button
              ref={closeRef}
              type="button"
              onClick={dismiss}
              disabled={busy}
              aria-label="Fermer la publicité"
              className="flex h-11 w-11 items-center justify-center rounded-full bg-black/75 text-white ring-1 ring-white/40 backdrop-blur-md transition hover:bg-black focus:outline-none focus-visible:ring-2 focus-visible:ring-orange-300"
            >
              <X className="h-6 w-6" strokeWidth={2.5} />
            </button>
          )}
        </div>

        <div className="absolute inset-x-0 bottom-0 z-10 px-5 pb-[max(18px,env(safe-area-inset-bottom))]">
          {preview && (
            <p className="mb-2 text-[11px] font-bold uppercase tracking-[0.14em] text-orange-200">
              Aperçu — vue non enregistrée
            </p>
          )}
          <h1 className="text-[1.85rem] font-black leading-[1.05] text-white drop-shadow-lg sm:text-4xl">
            {ad?.title}
          </h1>
          {ad?.body ? (
            <p className="mt-3 line-clamp-4 whitespace-pre-wrap text-sm leading-relaxed text-white/90 sm:text-base">
              {richParts(ad.body)}
            </p>
          ) : null}
          {benefits.length > 0 && (
            <ul className="mt-3 space-y-1.5">
              {benefits.map((item, index) => (
                <li key={`${index}-${item}`} className="flex gap-2 text-sm font-semibold text-white sm:text-base">
                  <span className="mt-2 h-1.5 w-1.5 flex-shrink-0 rounded-full bg-orange-400" />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          )}
          {hasCta && (
            <button
              type="button"
              onClick={openCta}
              className="mt-5 flex h-14 w-full items-center justify-center rounded-full bg-gradient-to-r from-orange-500 to-amber-400 text-lg font-black text-[#1c0a00] shadow-[0_10px_30px_rgba(249,115,22,0.45)] transition hover:from-orange-400 hover:to-amber-300"
            >
              {ad.cta_label}
            </button>
          )}
          {error && <p className="mt-3 text-center text-sm font-semibold text-red-200">{error}</p>}
        </div>
      </article>
    </div>
  )
}

export function OpeningAdGate() {
  const [ad, setAd] = useState(null)

  useEffect(() => {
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
