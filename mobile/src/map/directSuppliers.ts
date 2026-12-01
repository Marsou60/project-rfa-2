/** Fournisseurs en direct. Liste fixe, embarquée dans l'app. */

export type DirectSupplierId = 'NPS' | 'Autopuzz';

export type DirectSupplierStatus = 'confirmé' | 'à confirmer';

export type DirectSupplier = {
  fournisseur: DirectSupplierId;
  nom: string;
  adresse: string;
  code_postal: string;
  ville: string;
  lat: number;
  lng: number;
  statut: DirectSupplierStatus;
  source_url: string;
};

/**
 * Or et magenta. Le rouge #DC2626 colle à Rayane (#E11D48),
 * le vert #0F766E est déjà la pastille EXADIS.
 */
export const DIRECT_SUPPLIER_COLORS: Record<DirectSupplierId, string> = {
  NPS: '#EAB308',
  Autopuzz: '#86198F',
};

export const DIRECT_SUPPLIER_ORDER: DirectSupplierId[] = ['NPS', 'Autopuzz'];

/**
 * Six sites. Le dépôt central NPS partage l'adresse du siège : un seul carré.
 * L'établissement Autopuzz de la rue de Kerlo, à confirmer, n'est pas affiché.
 */
export const DIRECT_SUPPLIERS: DirectSupplier[] = [
  {
    fournisseur: 'NPS',
    nom: 'NPS Fretin (siège et dépôt)',
    adresse: 'CRT 2, 170 rue de la Voyette',
    code_postal: '59273',
    ville: 'Fretin',
    lat: 50.580555,
    lng: 3.129380,
    statut: 'confirmé',
    source_url: 'https://nps.store/index.php?page=cgdv',
  },
  {
    fournisseur: 'Autopuzz',
    nom: 'Autopuzz Caudan (siège)',
    adresse: '215 rue Jean-Baptiste Say, ZA de Kergouaran',
    code_postal: '56850',
    ville: 'Caudan',
    lat: 47.781454,
    lng: -3.355033,
    statut: 'confirmé',
    source_url: 'https://autopuzz.com/mentionLegales',
  },
  {
    fournisseur: 'Autopuzz',
    nom: 'Autopuzz Quéven (plateforme historique)',
    adresse: 'Rue Jules Verne, ZA de la Bienvenue, lieudit Beg Runio, lot 6',
    code_postal: '56530',
    ville: 'Quéven',
    lat: 47.780827,
    lng: -3.413109,
    statut: 'confirmé',
    source_url: 'https://annuaire-entreprises.data.gouv.fr/etablissement/80226760900039',
  },
  {
    fournisseur: 'Autopuzz',
    nom: 'Autopuzz Évreux (plateforme)',
    adresse: '4 rue Jacques Robert',
    code_postal: '27930',
    ville: 'Guichainville',
    lat: 49.003816,
    lng: 1.179875,
    statut: 'confirmé',
    source_url: 'https://annuaire-entreprises.data.gouv.fr/etablissement/80226760900088',
  },
  {
    fournisseur: 'Autopuzz',
    nom: 'Autopuzz Cavaillon (plateforme)',
    adresse: '100 chemin du Grand Grès',
    code_postal: '84300',
    ville: 'Cavaillon',
    lat: 43.855345,
    lng: 5.021819,
    statut: 'confirmé',
    source_url: 'https://cavaillon.autopuzz.com/',
  },
  {
    fournisseur: 'Autopuzz',
    nom: 'Autopuzz Limoges (plateforme)',
    adresse: "21 rue d'Eymoutiers",
    code_postal: '87220',
    ville: 'Feytiat',
    lat: 45.818138,
    lng: 1.300939,
    statut: 'confirmé',
    source_url: 'https://annuaire-entreprises.data.gouv.fr/etablissement/80226760900146',
  },
];

export function directAddressLine(site: DirectSupplier): string {
  return `${site.adresse}, ${site.code_postal} ${site.ville}`;
}

export function directSupplierNote(site: Pick<DirectSupplier, 'statut'>): string | null {
  return site.statut === 'confirmé' ? null : 'Adresse à confirmer';
}

function escAttr(value: string): string {
  return value.replace(/[&<>"']/g, (char) => {
    if (char === '&') return '&amp;';
    if (char === '<') return '&lt;';
    if (char === '>') return '&gt;';
    if (char === '"') return '&quot;';
    return '&#39;';
  });
}

/** Marqueur SVG : carré, liseré blanc. La couleur doit être un hex #RRGGBB. */
export function directSquareMarkup(color: string, label = ''): string {
  const fill = /^#[0-9A-Fa-f]{6}$/.test(color) ? color : '#64748B';
  const name = label.trim() ? ` role="img" aria-label="${escAttr(label)}"` : '';
  return `<span class="adh-platform"${name} style="display:block;width:18px;height:18px;line-height:0;filter:drop-shadow(0 1px 1px rgba(15,23,42,.45))"><svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><rect x="1.6" y="1.6" width="14.8" height="14.8" fill="${fill}" stroke="#ffffff" stroke-width="1.6"/></svg></span>`;
}
