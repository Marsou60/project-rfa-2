import assert from 'node:assert/strict';
import { test } from 'node:test';
import { NAMED_COMMERCIAL_COLORS, PLATFORM_COLORS } from './markerStyle.ts';
import {
  SUPPLIER_PLATFORMS,
  SUPPLIER_PLATFORM_COLORS,
  SUPPLIER_PLATFORM_ORDER,
  platformAddressLine,
  platformTriangleMarkup,
} from './supplierPlatforms.ts';

const FRANCE_LAT = { min: 41, max: 51.5 };
const FRANCE_LNG = { min: -5.5, max: 10 };

test('la liste compte 34 plateformes, toutes en France métropolitaine', () => {
  assert.equal(SUPPLIER_PLATFORMS.length, 34);
  const names = new Set<string>();
  const counts: Record<string, number> = { ACR: 0, Alliance: 0, DASIR: 0, Exadis: 0, DCA: 0 };
  SUPPLIER_PLATFORMS.forEach((site) => {
    assert.ok(SUPPLIER_PLATFORM_ORDER.includes(site.fournisseur), site.nom);
    assert.equal(Number.isFinite(site.lat), true, site.nom);
    assert.equal(Number.isFinite(site.lng), true, site.nom);
    assert.ok(site.lat >= FRANCE_LAT.min && site.lat <= FRANCE_LAT.max, `${site.nom} latitude ${site.lat}`);
    assert.ok(site.lng >= FRANCE_LNG.min && site.lng <= FRANCE_LNG.max, `${site.nom} longitude ${site.lng}`);
    assert.ok(site.nom.trim().length > 0);
    assert.ok(site.adresse.trim().length > 0);
    assert.match(site.code_postal, /^\d{5}$/);
    assert.ok(site.ville.trim().length > 0);
    assert.equal(names.has(site.nom), false, site.nom);
    names.add(site.nom);
    counts[site.fournisseur] += 1;
  });
  assert.deepEqual(counts, { ACR: 8, Alliance: 9, DASIR: 2, Exadis: 8, DCA: 7 });

  const bordeaux = SUPPLIER_PLATFORMS.find((site) => site.nom === 'ACR Bordeaux');
  assert.ok(bordeaux);
  assert.equal(bordeaux.lat, 44.797876);
  assert.equal(bordeaux.lng, -0.540369);
  assert.equal(
    platformAddressLine(bordeaux),
    '11 rue du Pont de la Grave, Zone Artisanale, 33130 Bègles',
  );

  const nantes = SUPPLIER_PLATFORMS.find((site) => site.nom === 'Exadis Nantes');
  assert.equal(nantes?.statut, 'à confirmer');
  const confirmed = SUPPLIER_PLATFORMS.filter((site) => site.nom !== 'Exadis Nantes');
  assert.ok(confirmed.every((site) => site.statut === 'confirmé'));
});

test('chaque fournisseur a un triangle d une couleur distincte des commerciaux et des pastilles', () => {
  const colors = SUPPLIER_PLATFORM_ORDER.map((id) => SUPPLIER_PLATFORM_COLORS[id]);
  assert.equal(new Set(colors).size, SUPPLIER_PLATFORM_ORDER.length);
  const reserved = new Set([
    ...Object.values(NAMED_COMMERCIAL_COLORS),
    ...Object.values(PLATFORM_COLORS),
  ]);
  colors.forEach((color) => {
    assert.match(color, /^#[0-9A-F]{6}$/);
    assert.equal(reserved.has(color), false, color);
  });
  assert.deepEqual(SUPPLIER_PLATFORM_COLORS, {
    ACR: '#92400E',
    Alliance: '#D946EF',
    DASIR: '#06B6D4',
    Exadis: '#312E81',
    DCA: '#84CC16',
  });
});

test('le marqueur logistique est un triangle, pas un cercle', () => {
  const html = platformTriangleMarkup(SUPPLIER_PLATFORM_COLORS.ACR);
  assert.match(html, /<polygon /);
  assert.equal(html.includes('<circle'), false);
  assert.match(html, /#92400E/);
  assert.equal(platformTriangleMarkup('red').includes('#64748B'), true);
  assert.match(platformTriangleMarkup('#92400E', 'ACR "Bordeaux"'), /aria-label="ACR &quot;Bordeaux&quot;"/);
});
