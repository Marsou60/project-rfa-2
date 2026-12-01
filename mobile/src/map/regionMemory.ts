import { storageGet, storageSet } from '../utils/storage';
import { type AssignmentMemory, REGION_ASSIGNMENTS_KEY } from './regionStore';

/** localStorage sur la PWA. SecureStore seulement hors navigateur. */
export function browserAssignmentMemory(): AssignmentMemory {
  return {
    async read() {
      if (typeof localStorage !== 'undefined') return localStorage.getItem(REGION_ASSIGNMENTS_KEY);
      return storageGet(REGION_ASSIGNMENTS_KEY);
    },
    async write(value: string) {
      if (typeof localStorage !== 'undefined') {
        localStorage.setItem(REGION_ASSIGNMENTS_KEY, value);
        return;
      }
      await storageSet(REGION_ASSIGNMENTS_KEY, value);
    },
  };
}
