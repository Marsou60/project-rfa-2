/** Logique pure du carrousel de pubs d'ouverture (sans React, testable). */
export const AUTOPLAY_MS = 5000
export const SWIPE_MIN = 40
export const DOTS_BAR = 28
export const PREVIEW_LINE = 20

/** Liste des pubs de la réponse du serveur. Un ancien serveur ne renvoie que `announcement`. */
export function adsFromResponse(data) {
  if (!data?.show) return []
  if (Array.isArray(data.announcements) && data.announcements.length > 0) {
    return data.announcements.filter((item) => item && item.id != null)
  }
  return data.announcement ? [data.announcement] : []
}

/** Index suivant ou précédent, en boucle. */
export function stepIndex(index, count, direction) {
  if (count <= 1) return 0
  const delta = direction === 'prev' ? -1 : 1
  return (index + delta + count) % count
}

/** Geste de glissement : seulement si plus horizontal que vertical et assez long. */
export function swipeDirection(dx, dy, min = SWIPE_MIN) {
  if (Math.abs(dx) < min || Math.abs(dx) < Math.abs(dy) * 1.2) return null
  return dx < 0 ? 'next' : 'prev'
}

/** Défilement automatique : seulement s'il y a plusieurs pubs et aucune interaction. */
export function shouldAutoplay({ count, paused }) {
  return count > 1 && !paused
}

/** Secondes restantes avant que la croix apparaisse pour la pub affichée. */
export function secondsLeft(ad, displayedSeconds) {
  const total = Math.min(60, Math.max(1, Number(ad?.countdown_seconds) || 5))
  return Math.max(0, total - (displayedSeconds || 0))
}

/**
 * Secondes restantes avant la croix. Dès que le compte à rebours d'une pub
 * affichée est écoulé, la croix reste disponible sur toutes les pubs
 * (sinon elle disparaîtrait à chaque changement de pub).
 * `displayed` : secondes d'affichage par id de pub.
 */
export function closeCountdown(ads, current, displayed) {
  const done = (ads || []).some((item) => secondsLeft(item, displayed?.[item?.id ?? 'preview']) === 0)
  if (done) return 0
  return secondsLeft(current, displayed?.[current?.id ?? 'preview'])
}
