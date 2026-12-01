import assert from 'node:assert/strict';
import { test } from 'node:test';
import { activeMapFilterCount } from './filterCount.ts';

test('le badge compte fournisseur, palier proche et couleur plateforme', () => {
  assert.equal(activeMapFilterCount({ supplier: null, nearOnly: false, colorMode: 'commercial' }), 0);
  assert.equal(activeMapFilterCount({ supplier: 'ACR', nearOnly: false, colorMode: 'commercial' }), 1);
  assert.equal(activeMapFilterCount({ supplier: 'ACR', nearOnly: true, colorMode: 'commercial' }), 2);
  assert.equal(activeMapFilterCount({ supplier: null, nearOnly: true, colorMode: 'plateforme' }), 2);
  assert.equal(activeMapFilterCount({ supplier: 'DCA', nearOnly: true, colorMode: 'plateforme' }), 3);
});
