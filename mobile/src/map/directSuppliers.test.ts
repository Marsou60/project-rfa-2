import assert from 'node:assert/strict';
import { test } from 'node:test';
import { NAMED_COMMERCIAL_COLORS, PLATFORM_COLORS } from './markerStyle.ts';
import { SUPPLIER_PLATFORM_COLORS } from './supplierPlatforms.ts';
import {
  DIRECT_SUPPLIERS,
  DIRECT_SUPPLIER_COLORS,
  DIRECT_SUPPLIER_ORDER,
  directAddressLine,
  directSquareMarkup,
  directSupplierNote,
} from './directSuppliers.ts';

const FRANCE_LAT = { min: 41, max: 51.5 };
const FRANCE_LNG = { min: -5.5, max: 10 };

test('six fournisseurs directs sont en France, sans le doublon NPS ni Kerlo', () => {
  assert.equal(DIRECT_SUPPLIERS.length, 6);
  const names = new Set<string>();
  const counts: Record<string, number> = { NPS: 0, Autopuzz: 0 };
  DIRECT_SUPPLIERS.forEach((site) => {
    assert.ok(DIRECT_SUPPLIER_ORDER.includes(site.fournisseur), site.nom);
    assert.equal(Number.isFinite(site.lat), true, site.nom);
    assert.equal(Number.isFinite(site.lng), true, site.nom);
    assert.ok(site.lat >= FRANCE_LAT.min && site.lat <= FRANCE_LAT.max, `${site.nom} ${site.lat}`);
    assert.ok(site.lng >= FRANCE_LNG.min && site.lng <= FRANCE_LNG.max, `${site.nom} ${site.lng}`);
    assert.equal(names.has(site.nom), false, site.nom);
    names.add(site.nom);
    assert.equal(site.adresse.toLowerCase().includes('kerlo'), false, site.nom);
    counts[site.fournisseur] += 1;
    assert.equal(directSupplierNote(site), null);
  });
  assert.deepEqual(counts, { NPS: 1, Autopuzz: 5 });

  const nps = DIRECT_SUPPLIERS.find((site) => site.fournisseur === 'NPS');
  assert.equal(nps?.nom, 'NPS Fretin (siège et dépôt)');
  assert.equal(nps?.lat, 50.580555);
  assert.equal(nps?.lng, 3.129380);
  assert.equal(directAddressLine(nps!), 'CRT 2, 170 rue de la Voyette, 59273 Fretin');
  assert.equal(directSupplierNote({ statut: 'à confirmer' }), 'Adresse à confirmer');

  const villes = DIRECT_SUPPLIERS.filter((site) => site.fournisseur === 'Autopuzz').map((site) => site.ville);
  assert.deepEqual(villes, ['Caudan', 'Quéven', 'Guichainville', 'Cavaillon', 'Feytiat']);
});

test('les carrés ont une couleur distincte des triangles et des commerciaux', () => {
  const colors = DIRECT_SUPPLIER_ORDER.map((id) => DIRECT_SUPPLIER_COLORS[id]);
  assert.equal(new Set(colors).size, 2);
  const reserved = new Set([
    ...Object.values(NAMED_COMMERCIAL_COLORS),
    ...Object.values(PLATFORM_COLORS),
    ...Object.values(SUPPLIER_PLATFORM_COLORS),
  ]);
  colors.forEach((color) => {
    assert.match(color, /^#[0-9A-F]{6}$/);
    assert.equal(reserved.has(color), false, color);
  });
  assert.deepEqual(DIRECT_SUPPLIER_COLORS, { NPS: '#EAB308', Autopuzz: '#86198F' });
});

test('le marqueur fournisseur direct est un carré', () => {
  const html = directSquareMarkup(DIRECT_SUPPLIER_COLORS.NPS, 'NPS "Fretin"');
  assert.match(html, /<rect /);
  assert.equal(html.includes('<polygon'), false);
  assert.equal(html.includes('<circle'), false);
  assert.match(html, /#EAB308/);
  assert.match(html, /aria-label="NPS &quot;Fretin&quot;"/);
  assert.equal(directSquareMarkup('red').includes('#64748B'), true);
});
