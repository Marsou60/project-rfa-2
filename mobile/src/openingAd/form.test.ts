import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import {
  emptyOpeningAdForm,
  formFromOpeningAd,
  isAdminRole,
  openingAdPayload,
} from './form.ts';

const here = dirname(fileURLToPath(import.meta.url));

test('une pub neuve est inactive, pour les adhérents, avec 5 secondes', () => {
  const payload = openingAdPayload({
    ...emptyOpeningAdForm(),
    title: '  Union  ',
    benefits: [' Un réseau ', '', '  ', 'Une RFA'],
  });
  assert.equal(payload.is_active, false);
  assert.equal(payload.audience, 'adherents');
  assert.equal(payload.countdown_seconds, 5);
  assert.equal(payload.title, 'Union');
  assert.deepEqual(payload.benefits, ['Un réseau', 'Une RFA']);
  assert.equal(payload.image_url, null);
  assert.equal(payload.cta_label, null);
});

test('le formulaire reprend la cible et le compte à rebours enregistrés', () => {
  const form = formFromOpeningAd({
    title: 'Test',
    benefits: ['Un'],
    countdown_seconds: 12,
    audience: 'union',
    is_active: true,
    image_url: '/api/uploads/opening/a.png',
    cta_label: 'Voir',
    cta_url: 'https://example.com',
  });
  assert.equal(form.audience, 'union');
  assert.equal(form.countdown_seconds, '12');
  assert.equal(form.is_active, true);
  assert.equal(form.benefits.length, 4);
  assert.equal(openingAdPayload(form).countdown_seconds, 12);
});

test('seul un administrateur gère la pub', () => {
  assert.equal(isAdminRole('ADMIN'), true);
  assert.equal(isAdminRole('admin'), true);
  assert.equal(isAdminRole('COMMERCIAL'), false);
  assert.equal(isAdminRole('ADHERENT'), false);
  assert.equal(isAdminRole(null), false);
});

test('l’onglet Compte réserve l’entrée aux administrateurs', () => {
  const source = readFileSync(join(here, '../screens/AccountScreen.tsx'), 'utf8')
    .replace(/\/\*[\s\S]*?\*\//g, '')
    .replace(/\/\/.*$/gm, '');
  assert.match(source, /isAdminRole\(user\?\.role\)/);
  assert.match(source, /isAdmin \? \([\s\S]*Pub d'ouverture/);
  assert.doesNotMatch(source, /Alert\.alert|window\.confirm/);
});

test('l’ordre du carrousel : vide pour une pub neuve, repris et envoyé tel quel', () => {
  assert.equal(openingAdPayload(emptyOpeningAdForm()).position, null);
  const form = formFromOpeningAd({ title: 'A', position: 3 });
  assert.equal(form.position, '3');
  assert.equal(openingAdPayload(form).position, 3);
  assert.equal(openingAdPayload({ ...form, position: '0' }).position, 0);
  assert.equal(openingAdPayload({ ...form, position: 'abc' }).position, null);
  assert.equal(openingAdPayload({ ...form, position: '-2' }).position, null);
  assert.equal(openingAdPayload({ ...form, position: '2.5' }).position, null);
});
