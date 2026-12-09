import assert from 'node:assert/strict';
import { test } from 'node:test';
import { openingAdFrame } from './frame.ts';

const POSTER = { imageWidth: 936, imageHeight: 1024 };
const VIEWPORTS = [
  [360, 740],
  [390, 844],
  [412, 915],
  [1440, 900],
];

test('une affiche 936x1024 tient dans les viewports téléphone et desktop', () => {
  for (const [viewportWidth, viewportHeight] of VIEWPORTS) {
    const frame = openingAdFrame({ viewportWidth, viewportHeight, ...POSTER, hasCta: true });
    assert.ok(frame.cardWidth <= viewportWidth, `largeur carte ${viewportWidth}`);
    assert.ok(frame.cardHeight <= viewportHeight, `hauteur carte ${viewportHeight}`);
    assert.ok(frame.imageWidth <= frame.slotWidth, `image trop large ${viewportWidth}`);
    assert.ok(frame.imageHeight <= frame.slotHeight, `image trop haute ${viewportWidth}`);
    assert.ok(frame.imageWidth <= viewportWidth, `dépasse l'écran ${viewportWidth}`);
    const used = frame.topBar + frame.slotHeight + frame.textMax + frame.cta;
    assert.ok(used <= frame.cardHeight + 1, `déborde ${viewportWidth}: ${used} > ${frame.cardHeight}`);
    const ratio = frame.imageWidth / frame.imageHeight;
    assert.ok(Math.abs(ratio - 936 / 1024) < 0.02, `ratio rogné ${viewportWidth}: ${ratio}`);
  }
});

test('les safe areas réduisent l’image sans faire sortir la croix ni le bouton', () => {
  const frame = openingAdFrame({
    viewportWidth: 390,
    viewportHeight: 844,
    insetTop: 47,
    insetBottom: 34,
    ...POSTER,
    hasCta: true,
  });
  assert.equal(frame.topBar, 56 + 47);
  assert.ok(frame.cta >= 64 + 34);
  const used = frame.topBar + frame.slotHeight + frame.textMax + frame.cta;
  assert.ok(used <= frame.cardHeight + 1);
  assert.ok(frame.imageWidth <= 390);
});

test('sans image, aucun emplacement vide : le texte prend la place', () => {
  for (const [viewportWidth, viewportHeight] of VIEWPORTS) {
    const frame = openingAdFrame({ viewportWidth, viewportHeight, ...POSTER, hasCta: true, hasImage: false });
    assert.equal(frame.slotHeight, 0);
    assert.equal(frame.imageWidth, 0);
    assert.equal(frame.imageHeight, 0);
    assert.ok(frame.topBar + frame.textMax + frame.cta <= frame.cardHeight + 1);
    assert.ok(frame.textMax > 104);
  }
});
