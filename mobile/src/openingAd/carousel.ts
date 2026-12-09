/** Logique pure du carrousel de pubs d'ouverture (sans React, testable). */
export const AUTOPLAY_MS = 5000;
export const SWIPE_MIN = 40;
export const DOTS_BAR = 28;
export const PREVIEW_LINE = 20;

export type Direction = 'next' | 'prev';

/** Liste des pubs de la réponse du serveur. Un ancien serveur ne renvoie que `announcement`. */
export function adsFromResponse<T extends { id?: number | null }>(
  data: { show?: boolean; announcement?: T | null; announcements?: T[] | null } | null | undefined,
): T[] {
  if (!data?.show) return [];
  if (Array.isArray(data.announcements) && data.announcements.length > 0) {
    return data.announcements.filter((item) => item && item.id != null);
  }
  return data.announcement ? [data.announcement] : [];
}

/** Index suivant ou précédent, en boucle. */
export function stepIndex(index: number, count: number, direction: Direction): number {
  if (count <= 1) return 0;
  const delta = direction === 'prev' ? -1 : 1;
  return (index + delta + count) % count;
}

/** Page affichée d'après le défilement horizontal. */
export function pageFromOffset(offsetX: number, pageWidth: number, count: number): number {
  if (pageWidth <= 0 || count <= 0) return 0;
  return Math.min(count - 1, Math.max(0, Math.round(offsetX / pageWidth)));
}

/** Défilement automatique : seulement s'il y a plusieurs pubs et aucune interaction. */
export function shouldAutoplay(input: { count: number; paused: boolean }): boolean {
  return input.count > 1 && !input.paused;
}

/** Secondes restantes avant que la croix apparaisse pour la pub affichée. */
export function secondsLeft(ad: { countdown_seconds?: number } | null | undefined, displayedSeconds?: number): number {
  const total = Math.min(60, Math.max(1, Number(ad?.countdown_seconds) || 5));
  return Math.max(0, total - (displayedSeconds || 0));
}

/**
 * Secondes restantes avant la croix. Dès que le compte à rebours d'une pub
 * affichée est écoulé, la croix reste disponible sur toutes les pubs
 * (sinon elle disparaîtrait à chaque changement de pub).
 * `displayed` : secondes d'affichage par id de pub.
 */
export function closeCountdown(
  ads: Array<{ id?: number | null; countdown_seconds?: number }>,
  current: { id?: number | null; countdown_seconds?: number } | null | undefined,
  displayed: Record<string, number> | undefined,
): number {
  const done = (ads || []).some((item) => secondsLeft(item, displayed?.[String(item?.id ?? 'preview')]) === 0);
  if (done) return 0;
  return secondsLeft(current, displayed?.[String(current?.id ?? 'preview')]);
}
