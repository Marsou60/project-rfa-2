import test from 'node:test'
import assert from 'node:assert/strict'
import { adsFromResponse, closeCountdown, secondsLeft, shouldAutoplay, stepIndex, swipeDirection } from './openingAdCarousel.js'
import { openingAdFrame } from './openingAdFrame.js'

test('la liste vient de announcements, sinon de announcement (ancien serveur)', () => {
  const a = { id: 1 }
  const b = { id: 2 }
  assert.deepEqual(adsFromResponse({ show: true, announcement: a, announcements: [a, b] }), [a, b])
  assert.deepEqual(adsFromResponse({ show: true, announcement: a }), [a])
  assert.deepEqual(adsFromResponse({ show: true, announcement: a, announcements: [] }), [a])
  assert.deepEqual(adsFromResponse({ show: false, announcement: a, announcements: [a] }), [])
  assert.deepEqual(adsFromResponse(null), [])
})

test('le carrousel tourne en boucle et reste fixe avec une seule pub', () => {
  assert.equal(stepIndex(0, 3, 'next'), 1)
  assert.equal(stepIndex(2, 3, 'next'), 0)
  assert.equal(stepIndex(0, 3, 'prev'), 2)
  assert.equal(stepIndex(0, 1, 'next'), 0)
  assert.equal(stepIndex(0, 1, 'prev'), 0)
})

test('le glissement doit être horizontal et assez long', () => {
  assert.equal(swipeDirection(-80, 5), 'next')
  assert.equal(swipeDirection(80, 5), 'prev')
  assert.equal(swipeDirection(-20, 0), null)
  assert.equal(swipeDirection(-60, 90), null)
})

test('défilement automatique : plusieurs pubs et pas d’interaction', () => {
  assert.equal(shouldAutoplay({ count: 2, paused: false }), true)
  assert.equal(shouldAutoplay({ count: 2, paused: true }), false)
  assert.equal(shouldAutoplay({ count: 1, paused: false }), false)
})

test('la croix apparaît après le compte à rebours de la pub affichée', () => {
  assert.equal(secondsLeft({ countdown_seconds: 5 }, 0), 5)
  assert.equal(secondsLeft({ countdown_seconds: 5 }, 3), 2)
  assert.equal(secondsLeft({ countdown_seconds: 5 }, 9), 0)
  assert.equal(secondsLeft({}, 0), 5)
  assert.equal(secondsLeft({ countdown_seconds: 500 }, 0), 60)
})

test('la barre de points réduit la place sans casser le cadre', () => {
  const base = openingAdFrame({ viewportWidth: 390, viewportHeight: 844, imageWidth: 1199, imageHeight: 1312, hasCta: true, hasImage: true })
  const dots = openingAdFrame({ viewportWidth: 390, viewportHeight: 844, imageWidth: 1199, imageHeight: 1312, hasCta: true, hasImage: true, bottomReserve: 28 })
  assert.equal(dots.cardHeight, base.cardHeight)
  assert.equal(base.slotHeight - dots.slotHeight, 28)
  assert.ok(dots.imageHeight <= dots.slotHeight)
  const noImage = openingAdFrame({ viewportWidth: 390, viewportHeight: 844, imageWidth: 936, imageHeight: 1024, hasCta: true, hasImage: false, bottomReserve: 28 })
  assert.equal(noImage.slotHeight, 0)
  assert.equal(noImage.textMax, 844 - noImage.topBar - noImage.cta - 28)
})

test('la croix reste disponible quand on change de pub', () => {
  const ads = [{ id: 1, countdown_seconds: 5 }, { id: 2, countdown_seconds: 5 }]
  assert.equal(closeCountdown(ads, ads[0], { 1: 2 }), 3)
  assert.equal(closeCountdown(ads, ads[1], { 1: 5 }), 0)
  assert.equal(closeCountdown(ads, ads[1], { 1: 5, 2: 0 }), 0)
  assert.equal(closeCountdown(ads, ads[1], { 1: 1 }), 5)
  assert.equal(closeCountdown([{ countdown_seconds: 5 }], { countdown_seconds: 5 }, { preview: 5 }), 0)
})
