import { normalizeDepartmentAssignments, type DepartmentAssignments } from './departments';
import { normalizeRegionAssignments, type RegionAssignments } from './regions';

/** localStorage sur la PWA (AsyncStorage web). SecureStore sur l'app native. */
export const REGION_ASSIGNMENTS_KEY = 'rfa.map.regionAssignments';

export type AssignmentMemory = {
  read: () => Promise<string | null>;
  write: (value: string) => Promise<void>;
};

export type MapPaint = {
  assignments: RegionAssignments;
  departments: DepartmentAssignments;
};

export type RegionRemote = {
  read: () => Promise<unknown>;
  write: (value: MapPaint) => Promise<unknown>;
};

export type RegionSync = MapPaint & {
  /** Le serveur a répondu : c'est la source partagée. */
  shared: boolean;
  /** Le serveur était prévu mais n'a pas répondu. On garde l'appareil. */
  offline: boolean;
};

const EMPTY: MapPaint = { assignments: {}, departments: {} };

/**
 * Un JSON ancien est un simple objet région → commercial.
 * Le nouveau enveloppe `assignments` et `departments`.
 * `hasDepartments` est faux quand le serveur d'avant ne connaît pas encore la clé.
 */
export function parseMapColors(raw: unknown): { paint: MapPaint; hasDepartments: boolean } {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) {
    return { paint: { ...EMPTY }, hasDepartments: false };
  }
  const obj = raw as Record<string, unknown>;
  if ('assignments' in obj || 'departments' in obj) {
    return {
      paint: {
        assignments: normalizeRegionAssignments('assignments' in obj ? obj.assignments : {}),
        departments: 'departments' in obj ? normalizeDepartmentAssignments(obj.departments) : {},
      },
      hasDepartments: 'departments' in obj,
    };
  }
  return {
    paint: { assignments: normalizeRegionAssignments(obj), departments: {} },
    hasDepartments: false,
  };
}

function parseStored(raw: string | null): MapPaint {
  if (!raw) return { assignments: {}, departments: {} };
  try {
    return parseMapColors(JSON.parse(raw)).paint;
  } catch {
    return { assignments: {}, departments: {} };
  }
}

function hasPaint(paint: MapPaint): boolean {
  return Object.keys(paint.assignments).length > 0 || Object.keys(paint.departments).length > 0;
}

function decide(remoteRaw: unknown, local: MapPaint): { paint: MapPaint; publishLocal: boolean } {
  const parsed = parseMapColors(remoteRaw);
  const departments = parsed.hasDepartments ? parsed.paint.departments : local.departments;
  const remoteEmpty = Object.keys(parsed.paint.assignments).length === 0
    && (!parsed.hasDepartments || Object.keys(parsed.paint.departments).length === 0);
  if (remoteEmpty && hasPaint(local)) return { paint: local, publishLocal: true };
  return {
    paint: { assignments: parsed.paint.assignments, departments },
    publishLocal: false,
  };
}

function echoed(raw: unknown, fallback: MapPaint): MapPaint {
  const parsed = parseMapColors(raw);
  return {
    assignments: parsed.paint.assignments,
    departments: parsed.hasDepartments ? parsed.paint.departments : fallback.departments,
  };
}

/**
 * Le serveur gagne dès qu'il a des couleurs. S'il est vide et que cet
 * appareil en a déjà, on les publie. S'il ne répond pas, localStorage reste.
 * Une réponse sans `departments` ne efface pas les départements de l'appareil.
 */
export async function loadRegionAssignments(opts: {
  local: AssignmentMemory;
  remote?: RegionRemote | null;
}): Promise<RegionSync> {
  const local = parseStored(await opts.local.read().catch(() => null));
  if (!opts.remote) return { ...local, shared: false, offline: false };
  try {
    const decided = decide(await opts.remote.read(), local);
    if (decided.publishLocal) {
      const paint = echoed(await opts.remote.write(decided.paint), decided.paint);
      await opts.local.write(JSON.stringify(paint));
      return { ...paint, shared: true, offline: false };
    }
    await opts.local.write(JSON.stringify(decided.paint));
    return { ...decided.paint, shared: true, offline: false };
  } catch {
    return { ...local, shared: false, offline: true };
  }
}

export async function saveRegionAssignments(opts: {
  local: AssignmentMemory;
  remote?: { write: (value: MapPaint) => Promise<unknown> } | null;
  assignments: RegionAssignments;
  departments?: DepartmentAssignments;
}): Promise<RegionSync> {
  const next: MapPaint = {
    assignments: normalizeRegionAssignments(opts.assignments),
    departments: normalizeDepartmentAssignments(opts.departments || {}),
  };
  await opts.local.write(JSON.stringify(next));
  if (!opts.remote) return { ...next, shared: false, offline: false };
  try {
    const paint = echoed(await opts.remote.write(next), next);
    await opts.local.write(JSON.stringify(paint));
    return { ...paint, shared: true, offline: false };
  } catch {
    return { ...next, shared: false, offline: true };
  }
}
