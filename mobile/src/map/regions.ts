/** 13 régions métropolitaines. Codes INSEE. Pas l'outre-mer. */
export const METRO_REGIONS: { code: string; nom: string }[] = [
  { code: '11', nom: 'Île-de-France' },
  { code: '24', nom: 'Centre-Val de Loire' },
  { code: '27', nom: 'Bourgogne-Franche-Comté' },
  { code: '28', nom: 'Normandie' },
  { code: '32', nom: 'Hauts-de-France' },
  { code: '44', nom: 'Grand Est' },
  { code: '52', nom: 'Pays de la Loire' },
  { code: '53', nom: 'Bretagne' },
  { code: '75', nom: 'Nouvelle-Aquitaine' },
  { code: '76', nom: 'Occitanie' },
  { code: '84', nom: 'Auvergne-Rhône-Alpes' },
  { code: '93', nom: "Provence-Alpes-Côte d'Azur" },
  { code: '94', nom: 'Corse' },
];

const METRO_BY_CODE = new Map(METRO_REGIONS.map((region) => [region.code, region.nom]));

export type RegionAssignments = Record<string, string>;

export type RegionRef = { code: string; nom: string };

const MAX_NAME = 80;

/** Contours : mobile/public/regions.geojson (france-geojson, précision ~100 m). */
export function normalizeRegionAssignments(raw: unknown): RegionAssignments {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return {};
  const cleaned: RegionAssignments = {};
  Object.entries(raw as Record<string, unknown>).forEach(([key, value]) => {
    const code = String(key).trim();
    if (!METRO_BY_CODE.has(code)) return;
    if (typeof value !== 'string') return;
    const name = value.trim().replace(/\s+/g, ' ');
    if (!name || name.length > MAX_NAME) return;
    cleaned[code] = name;
  });
  return cleaned;
}

export function payloadAssignments(raw: unknown): RegionAssignments {
  if (raw && typeof raw === 'object' && !Array.isArray(raw) && 'assignments' in raw) {
    return normalizeRegionAssignments((raw as { assignments: unknown }).assignments);
  }
  return normalizeRegionAssignments(raw);
}

function cleanCommercialName(value: unknown): string {
  const label = String(value || '').trim().replace(/\s+/g, ' ');
  return label.length <= 80 ? label : '';
}

/** Commerciaux de l'équipe, renvoyés par GET /map/region-assignments. */
export function payloadCommercials(raw: unknown): string[] {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return [];
  const list = (raw as { commercials?: unknown }).commercials;
  if (!Array.isArray(list)) return [];
  const found = new Set<string>();
  list.forEach((name) => {
    const label = cleanCommercialName(name);
    if (label) found.add(label);
  });
  return Array.from(found).sort((a, b) => a.localeCompare(b, 'fr'));
}

/** Commerciaux proposés : équipe, points, plus ceux déjà peints sur une région. */
export function assignmentChoices(
  names: Array<string | null | undefined>,
  assignments: RegionAssignments,
): string[] {
  const found = new Set<string>();
  names.forEach((name) => {
    const label = cleanCommercialName(name);
    if (label) found.add(label);
  });
  Object.values(assignments).forEach((name) => {
    if (name) found.add(name);
  });
  return Array.from(found).sort((a, b) => a.localeCompare(b, 'fr'));
}

export function featureRegion(properties: Record<string, unknown> | null | undefined): RegionRef | null {
  if (!properties) return null;
  const rawCode = properties.code ?? properties.code_insee ?? properties.INSEE_REG;
  const code = String(rawCode ?? '').trim();
  const nom = METRO_BY_CODE.get(code);
  if (!nom) return null;
  return { code, nom };
}

export type RegionPathStyle = {
  color: string;
  weight: number;
  opacity: number;
  fillColor: string;
  fillOpacity: number;
};

/** Remplissage semi-transparent. Sans commercial, seul le contour se voit. */
export function regionPathStyle(
  code: string,
  assignments: RegionAssignments,
  palette: Map<string, string>,
  dark: boolean,
  selected: boolean,
): RegionPathStyle {
  const name = assignments[code];
  const fill = name ? palette.get(name) || null : null;
  return {
    color: selected ? '#F97316' : (dark ? '#e2e8f0' : '#1e293b'),
    weight: selected ? 2.6 : 1.15,
    opacity: 0.9,
    fillColor: fill || (dark ? '#0f172a' : '#ffffff'),
    fillOpacity: fill ? 0.38 : (dark ? 0.05 : 0.03),
  };
}
