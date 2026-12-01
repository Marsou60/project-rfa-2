import { payloadAssignments, type RegionAssignments } from './regions';

/** localStorage sur la PWA (AsyncStorage web). SecureStore sur l'app native. */
export const REGION_ASSIGNMENTS_KEY = 'rfa.map.regionAssignments';

export type AssignmentMemory = {
  read: () => Promise<string | null>;
  write: (value: string) => Promise<void>;
};

export type RegionRemote = {
  read: () => Promise<unknown>;
  write: (value: RegionAssignments) => Promise<unknown>;
};

export type RegionSync = {
  assignments: RegionAssignments;
  /** Le serveur a répondu : c'est la source partagée. */
  shared: boolean;
  /** Le serveur était prévu mais n'a pas répondu. On garde l'appareil. */
  offline: boolean;
};

function parseStored(raw: string | null): RegionAssignments {
  if (!raw) return {};
  try {
    return payloadAssignments(JSON.parse(raw));
  } catch {
    return {};
  }
}

/**
 * Le serveur gagne dès qu'il a des couleurs. S'il est vide et que cet
 * appareil en a déjà, on les publie. S'il ne répond pas, localStorage reste.
 */
export async function loadRegionAssignments(opts: {
  local: AssignmentMemory;
  remote?: RegionRemote | null;
}): Promise<RegionSync> {
  const local = parseStored(await opts.local.read().catch(() => null));
  if (!opts.remote) return { assignments: local, shared: false, offline: false };
  try {
    const remote = payloadAssignments(await opts.remote.read());
    if (Object.keys(remote).length === 0 && Object.keys(local).length > 0) {
      const saved = payloadAssignments(await opts.remote.write(local));
      await opts.local.write(JSON.stringify(saved));
      return { assignments: saved, shared: true, offline: false };
    }
    await opts.local.write(JSON.stringify(remote));
    return { assignments: remote, shared: true, offline: false };
  } catch {
    return { assignments: local, shared: false, offline: true };
  }
}

export async function saveRegionAssignments(opts: {
  local: AssignmentMemory;
  remote?: { write: (value: RegionAssignments) => Promise<unknown> } | null;
  assignments: RegionAssignments;
}): Promise<RegionSync> {
  const next = payloadAssignments(opts.assignments);
  await opts.local.write(JSON.stringify(next));
  if (!opts.remote) return { assignments: next, shared: false, offline: false };
  try {
    const saved = payloadAssignments(await opts.remote.write(next));
    await opts.local.write(JSON.stringify(saved));
    return { assignments: saved, shared: true, offline: false };
  } catch {
    return { assignments: next, shared: false, offline: true };
  }
}
