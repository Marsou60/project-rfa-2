import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  METRO_REGIONS,
  featureRegion,
  normalizeRegionAssignments,
  assignmentChoices,
  payloadAssignments,
  payloadCommercials,
  regionPathStyle,
} from './regions.ts';

test('les 13 régions métropolitaines ont un code INSEE', () => {
  assert.equal(METRO_REGIONS.length, 13);
  assert.equal(METRO_REGIONS[0].nom, 'Île-de-France');
  assert.equal(featureRegion({ code: '53', nom: 'Autre' })?.nom, 'Bretagne');
  assert.equal(featureRegion({ code: '01' }), null);
  assert.equal(featureRegion(null), null);
});

test('une affectation ne garde que les régions et un nom court', () => {
  const cleaned = normalizeRegionAssignments({
    '11': '  Noah   Bernard ',
    '75': '',
    '53': null,
    '99': 'Personne',
    '01': 'Guadeloupe',
  });
  assert.deepEqual(cleaned, { '11': 'Noah Bernard' });
  assert.deepEqual(normalizeRegionAssignments(['11']), {});
  assert.deepEqual(normalizeRegionAssignments({ '11': 'A'.repeat(81) }), {});
});

test('la réponse API et le JSON local passent par le même filtre', () => {
  assert.deepEqual(payloadAssignments({ assignments: { '94': 'Inès Morel', '06': 'X' }, visual_only: true }), {
    '94': 'Inès Morel',
  });
});

test('une région affectée est remplie, une région libre reste un contour', () => {
  const palette = new Map([['Camille Martin', '#2563EB']]);
  const filled = regionPathStyle('53', { '53': 'Camille Martin' }, palette, false, false);
  assert.equal(filled.fillColor, '#2563EB');
  assert.ok(filled.fillOpacity > 0.2 && filled.fillOpacity < 0.6);
  const empty = regionPathStyle('11', {}, palette, false, true);
  assert.ok(empty.fillOpacity < 0.1);
  assert.equal(empty.color, '#F97316');
});

test('la liste de choix inclut les commerciaux de l\'équipe même sans point ni couleur', () => {
  assert.deepEqual(payloadCommercials({ commercials: ['  Mehdi   Charrouti ', '', 'Rayane'], visual_only: true }), [
    'Mehdi Charrouti',
    'Rayane',
  ]);
  assert.deepEqual(payloadCommercials({ assignments: { '32': 'Rayane' } }), []);
  assert.deepEqual(
    assignmentChoices(['Mehdi Charrouti', 'Rayane'], { '11': 'El Mehdi' }),
    ['El Mehdi', 'Mehdi Charrouti', 'Rayane'],
  );
});
