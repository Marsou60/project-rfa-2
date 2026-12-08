import assert from 'node:assert/strict';
import { test } from 'node:test';
import { claimOpeningAdLaunch, resetOpeningAdLaunchForTests } from './launch.ts';

test('la pub mobile est réclamée une seule fois par lancement', () => {
  resetOpeningAdLaunchForTests();
  assert.equal(claimOpeningAdLaunch(), true);
  assert.equal(claimOpeningAdLaunch(), false);
  resetOpeningAdLaunchForTests();
  assert.equal(claimOpeningAdLaunch(), true);
});
