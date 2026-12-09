export const AUDIENCES = [
  { value: 'union', label: 'Équipe Union uniquement' },
  { value: 'adherents', label: 'Adhérents uniquement' },
  { value: 'all', label: 'Tous' },
] as const;

export type Audience = (typeof AUDIENCES)[number]['value'];

export type OpeningAdForm = {
  title: string;
  body: string;
  benefits: string[];
  image_url: string;
  cta_label: string;
  cta_url: string;
  countdown_seconds: string;
  audience: Audience;
  is_active: boolean;
  /** Vide : la pub passe à la fin du carrousel. */
  position: string;
};

export function isAdminRole(role?: string | null): boolean {
  return (role || '').toUpperCase() === 'ADMIN';
}

export function emptyOpeningAdForm(): OpeningAdForm {
  return {
    title: '',
    body: '',
    benefits: ['', '', '', ''],
    image_url: '',
    cta_label: '',
    cta_url: '',
    countdown_seconds: '5',
    audience: 'adherents',
    is_active: false,
    position: '',
  };
}

export function formFromOpeningAd(ad: {
  title?: string;
  body?: string;
  benefits?: string[];
  image_url?: string | null;
  cta_label?: string | null;
  cta_url?: string | null;
  countdown_seconds?: number;
  audience?: string;
  is_active?: boolean;
  position?: number;
}): OpeningAdForm {
  const benefits = [...(ad.benefits || [])];
  while (benefits.length < 4) benefits.push('');
  const audience = AUDIENCES.some((item) => item.value === ad.audience)
    ? (ad.audience as Audience)
    : 'adherents';
  return {
    title: ad.title || '',
    body: ad.body || '',
    benefits: benefits.slice(0, 4),
    image_url: ad.image_url || '',
    cta_label: ad.cta_label || '',
    cta_url: ad.cta_url || '',
    countdown_seconds: String(ad.countdown_seconds || 5),
    audience,
    is_active: !!ad.is_active,
    position: typeof ad.position === 'number' ? String(ad.position) : '',
  };
}

export function openingAdPayload(form: OpeningAdForm) {
  const countdown = Number(form.countdown_seconds);
  const position = form.position.trim() === '' ? NaN : Number(form.position);
  return {
    title: form.title.trim(),
    body: form.body.trim(),
    benefits: form.benefits.map((item) => item.trim()).filter(Boolean).slice(0, 4),
    image_url: form.image_url.trim() || null,
    cta_label: form.cta_label.trim() || null,
    cta_url: form.cta_url.trim() || null,
    countdown_seconds: Number.isFinite(countdown) && countdown > 0 ? countdown : 5,
    audience: form.audience,
    is_active: !!form.is_active,
    position: Number.isInteger(position) && position >= 0 && position <= 9999 ? position : null,
  };
}

export function roleLabel(role?: string | null): string {
  const value = (role || '').toUpperCase();
  if (value === 'ADMIN' || value === 'COMMERCIAL') return 'Équipe Union';
  if (value === 'ADHERENT') return 'Adhérent';
  return role || '—';
}
