import assert from 'node:assert/strict';
import { test } from 'node:test';
import { groupMapPoints } from './cluster.ts';

const paris = [
  { lat: 48.856, lng: 2.352, code: 'A' },
  { lat: 48.857, lng: 2.353, code: 'B' },
  { lat: 48.849, lng: 2.358, code: 'C' },
];

test('sans regroupement chaque adhérent garde son point, même au zoom France', () => {
  const groups = groupMapPoints(paris, 6, false);
  assert.equal(groups.length, 3);
  assert.deepEqual(groups.map((group) => group.items.length), [1, 1, 1]);
});

test('le regroupement colle les points proches dans une bulle', () => {
  const groups = groupMapPoints(paris, 6, true);
  assert.equal(groups.length, 1);
  assert.equal(groups[0].items.length, 3);
});
