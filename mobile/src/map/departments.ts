/** 96 départements métropolitains. Le code région est l'INSEE de la région parente. */
export type MetroDepartment = { code: string; nom: string; region: string };

export const METRO_DEPARTMENTS: MetroDepartment[] = [
  { code: "01", nom: "Ain", region: "84" },
  { code: "02", nom: "Aisne", region: "32" },
  { code: "03", nom: "Allier", region: "84" },
  { code: "04", nom: "Alpes-de-Haute-Provence", region: "93" },
  { code: "05", nom: "Hautes-Alpes", region: "93" },
  { code: "06", nom: "Alpes-Maritimes", region: "93" },
  { code: "07", nom: "Ardèche", region: "84" },
  { code: "08", nom: "Ardennes", region: "44" },
  { code: "09", nom: "Ariège", region: "76" },
  { code: "10", nom: "Aube", region: "44" },
  { code: "11", nom: "Aude", region: "76" },
  { code: "12", nom: "Aveyron", region: "76" },
  { code: "13", nom: "Bouches-du-Rhône", region: "93" },
  { code: "14", nom: "Calvados", region: "28" },
  { code: "15", nom: "Cantal", region: "84" },
  { code: "16", nom: "Charente", region: "75" },
  { code: "17", nom: "Charente-Maritime", region: "75" },
  { code: "18", nom: "Cher", region: "24" },
  { code: "19", nom: "Corrèze", region: "75" },
  { code: "2A", nom: "Corse-du-Sud", region: "94" },
  { code: "2B", nom: "Haute-Corse", region: "94" },
  { code: "21", nom: "Côte-d'Or", region: "27" },
  { code: "22", nom: "Côtes-d'Armor", region: "53" },
  { code: "23", nom: "Creuse", region: "75" },
  { code: "24", nom: "Dordogne", region: "75" },
  { code: "25", nom: "Doubs", region: "27" },
  { code: "26", nom: "Drôme", region: "84" },
  { code: "27", nom: "Eure", region: "28" },
  { code: "28", nom: "Eure-et-Loir", region: "24" },
  { code: "29", nom: "Finistère", region: "53" },
  { code: "30", nom: "Gard", region: "76" },
  { code: "31", nom: "Haute-Garonne", region: "76" },
  { code: "32", nom: "Gers", region: "76" },
  { code: "33", nom: "Gironde", region: "75" },
  { code: "34", nom: "Hérault", region: "76" },
  { code: "35", nom: "Ille-et-Vilaine", region: "53" },
  { code: "36", nom: "Indre", region: "24" },
  { code: "37", nom: "Indre-et-Loire", region: "24" },
  { code: "38", nom: "Isère", region: "84" },
  { code: "39", nom: "Jura", region: "27" },
  { code: "40", nom: "Landes", region: "75" },
  { code: "41", nom: "Loir-et-Cher", region: "24" },
  { code: "42", nom: "Loire", region: "84" },
  { code: "43", nom: "Haute-Loire", region: "84" },
  { code: "44", nom: "Loire-Atlantique", region: "52" },
  { code: "45", nom: "Loiret", region: "24" },
  { code: "46", nom: "Lot", region: "76" },
  { code: "47", nom: "Lot-et-Garonne", region: "75" },
  { code: "48", nom: "Lozère", region: "76" },
  { code: "49", nom: "Maine-et-Loire", region: "52" },
  { code: "50", nom: "Manche", region: "28" },
  { code: "51", nom: "Marne", region: "44" },
  { code: "52", nom: "Haute-Marne", region: "44" },
  { code: "53", nom: "Mayenne", region: "52" },
  { code: "54", nom: "Meurthe-et-Moselle", region: "44" },
  { code: "55", nom: "Meuse", region: "44" },
  { code: "56", nom: "Morbihan", region: "53" },
  { code: "57", nom: "Moselle", region: "44" },
  { code: "58", nom: "Nièvre", region: "27" },
  { code: "59", nom: "Nord", region: "32" },
  { code: "60", nom: "Oise", region: "32" },
  { code: "61", nom: "Orne", region: "28" },
  { code: "62", nom: "Pas-de-Calais", region: "32" },
  { code: "63", nom: "Puy-de-Dôme", region: "84" },
  { code: "64", nom: "Pyrénées-Atlantiques", region: "75" },
  { code: "65", nom: "Hautes-Pyrénées", region: "76" },
  { code: "66", nom: "Pyrénées-Orientales", region: "76" },
  { code: "67", nom: "Bas-Rhin", region: "44" },
  { code: "68", nom: "Haut-Rhin", region: "44" },
  { code: "69", nom: "Rhône", region: "84" },
  { code: "70", nom: "Haute-Saône", region: "27" },
  { code: "71", nom: "Saône-et-Loire", region: "27" },
  { code: "72", nom: "Sarthe", region: "52" },
  { code: "73", nom: "Savoie", region: "84" },
  { code: "74", nom: "Haute-Savoie", region: "84" },
  { code: "75", nom: "Paris", region: "11" },
  { code: "76", nom: "Seine-Maritime", region: "28" },
  { code: "77", nom: "Seine-et-Marne", region: "11" },
  { code: "78", nom: "Yvelines", region: "11" },
  { code: "79", nom: "Deux-Sèvres", region: "75" },
  { code: "80", nom: "Somme", region: "32" },
  { code: "81", nom: "Tarn", region: "76" },
  { code: "82", nom: "Tarn-et-Garonne", region: "76" },
  { code: "83", nom: "Var", region: "93" },
  { code: "84", nom: "Vaucluse", region: "93" },
  { code: "85", nom: "Vendée", region: "52" },
  { code: "86", nom: "Vienne", region: "75" },
  { code: "87", nom: "Haute-Vienne", region: "75" },
  { code: "88", nom: "Vosges", region: "44" },
  { code: "89", nom: "Yonne", region: "27" },
  { code: "90", nom: "Territoire de Belfort", region: "27" },
  { code: "91", nom: "Essonne", region: "11" },
  { code: "92", nom: "Hauts-de-Seine", region: "11" },
  { code: "93", nom: "Seine-Saint-Denis", region: "11" },
  { code: "94", nom: "Val-de-Marne", region: "11" },
  { code: "95", nom: "Val-d'Oise", region: "11" },
];

const BY_CODE = new Map(METRO_DEPARTMENTS.map((item) => [item.code, item]));

export type DepartmentAssignments = Record<string, string>;

export type DepartmentRef = { code: string; nom: string; region: string };

export function canonDepartment(code: string): string | null {
  const raw = String(code || '').trim().toUpperCase();
  if (raw === '2A' || raw === '2B') return raw;
  const padded = /^\d+$/.test(raw) ? raw.padStart(2, '0') : raw;
  return BY_CODE.has(padded) ? padded : null;
}

/** Vide = Aucun (pas la couleur de la région). Clé absente = hériter de la région. */
export function normalizeDepartmentAssignments(raw: unknown): DepartmentAssignments {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return {};
  const cleaned: DepartmentAssignments = {};
  Object.entries(raw as Record<string, unknown>).forEach(([key, value]) => {
    const code = canonDepartment(key);
    if (!code || typeof value !== 'string') return;
    const name = value.trim().replace(/\s+/g, ' ');
    if (name.length > 80) return;
    cleaned[code] = name;
  });
  return cleaned;
}

export function featureDepartment(properties: Record<string, unknown> | null | undefined): DepartmentRef | null {
  if (!properties) return null;
  const code = canonDepartment(String(properties.code ?? properties.code_insee ?? ''));
  if (!code) return null;
  const known = BY_CODE.get(code)!;
  return { code, nom: known.nom, region: known.region };
}

export type DepartmentPaint = {
  /** Commercial affiché, ou null si le département reste sans couleur. */
  name: string | null;
  /** department = choix propre, region = hérité, none = Aucun explicite. */
  source: 'department' | 'region' | 'none';
};

export function departmentPaint(
  code: string,
  departments: DepartmentAssignments,
  regions: Record<string, string>,
): DepartmentPaint {
  const canon = canonDepartment(code);
  if (!canon) return { name: null, source: 'none' };
  if (Object.prototype.hasOwnProperty.call(departments, canon)) {
    const own = String(departments[canon] || '').trim();
    return own ? { name: own, source: 'department' } : { name: null, source: 'none' };
  }
  const region = BY_CODE.get(canon)!.region;
  const inherited = String(regions[region] || '').trim();
  return inherited ? { name: inherited, source: 'region' } : { name: null, source: 'none' };
}

export function departmentPathStyle(
  code: string,
  departments: DepartmentAssignments,
  regions: Record<string, string>,
  palette: Map<string, string>,
  dark: boolean,
  selected: boolean,
) {
  const paint = departmentPaint(code, departments, regions);
  const fill = paint.name ? palette.get(paint.name) || null : null;
  return {
    color: selected ? '#F97316' : (dark ? '#cbd5e1' : '#475569'),
    weight: selected ? 2.4 : 0.8,
    opacity: 0.9,
    fillColor: fill || (dark ? '#0f172a' : '#ffffff'),
    fillOpacity: fill ? (paint.source === 'department' ? 0.52 : 0.32) : 0.01,
  };
}
