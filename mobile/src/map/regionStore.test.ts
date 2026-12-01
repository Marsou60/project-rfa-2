import assert from 'node:assert/strict';
import { test } from 'node:test';
import { loadRegionAssignments, saveRegionAssignments, type AssignmentMemory } from './regionStore.ts';

function memory(initial: string | null = null): AssignmentMemory & { value: string | null } {
  const box = { value: initial };
  return {
    get value() { return box.value; },
    set value(next: string | null) { box.value = next; },
    read: async () => box.value,
    write: async (value: string) => { box.value = value; },
  };
}

test('un serveur vide reçoit les couleurs déjà sur l appareil', async () => {
  const local = memory(JSON.stringify({ '53': 'Camille Martin' }));
  let posted: unknown = null;
  const result = await loadRegionAssignments({
    local,
    remote: {
      read: async () => ({ assignments: {} }),
      write: async (value) => {
        posted = value;
        return { assignments: value.assignments, departments: value.departments };
      },
    },
  });
  assert.equal(result.shared, true);
  assert.deepEqual(posted, { assignments: { '53': 'Camille Martin' }, departments: {} });
  assert.deepEqual(result.assignments, { '53': 'Camille Martin' });
  assert.deepEqual(result.departments, {});
});

test('le serveur gagne sur le local dès qu il a une couleur', async () => {
  const local = memory(JSON.stringify({ '11': 'Local' }));
  const result = await loadRegionAssignments({
    local,
    remote: {
      read: async () => ({ assignments: { '32': 'Noah Bernard' } }),
      write: async () => { throw new Error('ne doit pas réécrire'); },
    },
  });
  assert.deepEqual(result.assignments, { '32': 'Noah Bernard' });
  assert.deepEqual(result.departments, {});
  assert.equal(local.value, JSON.stringify({ assignments: { '32': 'Noah Bernard' }, departments: {} }));
});

test('une réponse sans départements ne les efface pas', async () => {
  const local = memory(JSON.stringify({
    assignments: { '32': 'Noah Bernard' },
    departments: { '60': 'Inès Morel' },
  }));
  const result = await loadRegionAssignments({
    local,
    remote: {
      read: async () => ({ assignments: { '32': 'Noah Bernard' }, visual_only: true }),
      write: async () => { throw new Error('ne doit pas réécrire'); },
    },
  });
  assert.deepEqual(result.departments, { '60': 'Inès Morel' });
  assert.deepEqual(result.assignments, { '32': 'Noah Bernard' });
});

test('si le serveur ne répond pas, localStorage reste', async () => {
  const local = memory(JSON.stringify({ '84': 'Inès Morel' }));
  const result = await loadRegionAssignments({
    local,
    remote: {
      read: async () => { throw new Error('404'); },
      write: async () => { throw new Error('404'); },
    },
  });
  assert.equal(result.shared, false);
  assert.equal(result.offline, true);
  assert.deepEqual(result.assignments, { '84': 'Inès Morel' });
  assert.equal(local.value, JSON.stringify({ '84': 'Inès Morel' }));
});

test('un enregistrement hors ligne reste sur l appareil', async () => {
  const local = memory();
  const result = await saveRegionAssignments({
    local,
    remote: { write: async () => { throw new Error('503'); } },
    assignments: { '94': 'Inès Morel', '01': 'ignorée' },
    departments: { '60': 'Camille Martin', '971': 'non' },
  });
  assert.equal(result.offline, true);
  assert.deepEqual(result.assignments, { '94': 'Inès Morel' });
  assert.deepEqual(result.departments, { '60': 'Camille Martin' });
  assert.equal(local.value, JSON.stringify({
    assignments: { '94': 'Inès Morel' },
    departments: { '60': 'Camille Martin' },
  }));
});
