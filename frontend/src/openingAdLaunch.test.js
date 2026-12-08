import assert from 'node:assert/strict'
import { test } from 'node:test'
import { claimOpeningAdLaunch, resetOpeningAdLaunchForTests } from './openingAdLaunch.js'

test('la pub est réclamée une seule fois par chargement', () => {
  resetOpeningAdLaunchForTests()
  assert.equal(claimOpeningAdLaunch(), true)
  assert.equal(claimOpeningAdLaunch(), false)
  resetOpeningAdLaunchForTests()
  assert.equal(claimOpeningAdLaunch(), true)
})
