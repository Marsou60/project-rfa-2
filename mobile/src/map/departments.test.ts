import assert from 'node:assert/strict';
import { test } from 'node:test';
import { METRO_DEPARTMENTS, departmentPaint, normalizeDepartmentAssignments } from './departments.ts';

test('les 96 départements métropolitains connaissent leur région', () => {
  assert.equal(METRO_DEPARTMENTS.length, 96);
  const oise = METRO_DEPARTMENTS.find((item) => item.code === '60');
  assert.equal(oise?.nom, 'Oise');
  assert.equal(oise?.region, '32');
  assert.equal(METRO_DEPARTMENTS.find((item) => item.code === '2A')?.region, '94');
  assert.equal(METRO_DEPARTMENTS.some((item) => item.code === '971'), false);
});

test('un département sans choix reprend la région, Aucun coupe la couleur', () => {
  assert.deepEqual(departmentPaint('60', {}, { '32': 'Noah Bernard' }), {
    name: 'Noah Bernard',
    source: 'region',
  });
  assert.deepEqual(departmentPaint('60', { '60': 'Inès Morel' }, { '32': 'Noah Bernard' }), {
    name: 'Inès Morel',
    source: 'department',
  });
  assert.deepEqual(departmentPaint('60', { '60': '' }, { '32': 'Noah Bernard' }), {
    name: null,
    source: 'none',
  });
  assert.deepEqual(
    normalizeDepartmentAssignments({ '60': 'Inès Morel', '59': '', '971': 'X', '6': 'Noah' }),
    { '06': 'Noah', '59': '', '60': 'Inès Morel' },
  );
});
