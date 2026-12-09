import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  adsFromResponse,
  closeCountdown,
  pageFromOffset,
  secondsLeft,
  shouldAutoplay,
  stepIndex,
} from './carousel.ts';
import { openingAdFrame } from './frame.ts';

test('la liste vient de announcements, sinon de announcement (ancien serveur)', () => {
  const a = { id: 1 };
  const b = { id: 2 };
  assert.deepEqual(adsFromResponse({ show: true, announcement: a, announcements: [a, b] }), [a, b]);
  assert.deepEqual(adsFromResponse({ show: true, announcement: a }), [a]);
  assert.deepEqual(adsFromResponse({ show: true, announcement: a, announcements: [] }), [a]);
  assert.deepEqual(adsFromResponse({ show: false, announcement: a, announcements: [a] }), []);
  assert.deepEqual(adsFromResponse(null), []);
});

test('le carrousel tourne en boucle et reste fixe avec une seule pub', () => {
  assert.equal(stepIndex(0, 3, 'next'), 1);
  assert.equal(stepIndex(2, 3, 'next'), 0);
  assert.equal(stepIndex(0, 3, 'prev'), 2);
  assert.equal(stepIndex(0, 1, 'next'), 0);
});

test('la page se déduit du défilement', () => {
  assert.equal(pageFromOffset(0, 390, 2), 0);
  assert.equal(pageFromOffset(200, 390, 2), 1);
  assert.equal(pageFromOffset(190, 390, 2), 0);
  assert.equal(pageFromOffset(9999, 390, 2), 1);
  assert.equal(pageFromOffset(-30, 390, 2), 0);
  assert.equal(pageFromOffset(100, 0, 2), 0);
});

test('défilement automatique : plusieurs pubs et pas d’interaction', () => {
  assert.equal(shouldAutoplay({ count: 2, paused: false }), true);
  assert.equal(shouldAutoplay({ count: 2, paused: true }), false);
  assert.equal(shouldAutoplay({ count: 1, paused: false }), false);
});

test('la croix apparaît après le compte à rebours de la pub affichée', () => {
  assert.equal(secondsLeft({ countdown_seconds: 5 }, 0), 5);
  assert.equal(secondsLeft({ countdown_seconds: 5 }, 3), 2);
  assert.equal(secondsLeft({ countdown_seconds: 5 }, 9), 0);
  assert.equal(secondsLeft({}, 0), 5);
});

test('la barre de points réduit la place sans casser le cadre', () => {
  const input = { viewportWidth: 390, viewportHeight: 844, imageWidth: 1199, imageHeight: 1312, hasCta: true, hasImage: true };
  const base = openingAdFrame(input);
  const dots = openingAdFrame({ ...input, bottomReserve: 28 });
  assert.equal(dots.cardHeight, base.cardHeight);
  assert.equal(base.slotHeight - dots.slotHeight, 28);
  assert.ok(dots.imageHeight <= dots.slotHeight);
  const noImage = openingAdFrame({ ...input, hasImage: false, bottomReserve: 28 });
  assert.equal(noImage.slotHeight, 0);
  assert.equal(noImage.textMax, 844 - noImage.topBar - noImage.cta - 28);
});

test('la croix reste disponible quand on change de pub', () => {
  const ads = [{ id: 1, countdown_seconds: 5 }, { id: 2, countdown_seconds: 5 }];
  assert.equal(closeCountdown(ads, ads[0], { 1: 2 }), 3);
  assert.equal(closeCountdown(ads, ads[1], { 1: 5 }), 0);
  assert.equal(closeCountdown(ads, ads[1], { 1: 1 }), 5);
  assert.equal(closeCountdown([{ countdown_seconds: 5 }], { countdown_seconds: 5 }, { preview: 5 }), 0);
});
