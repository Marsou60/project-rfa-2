import assert from 'node:assert/strict';
import { test } from 'node:test';
import { MAP_LAYER_LABEL, MAP_LAYER_MODES, layerShows } from './mapLayers.ts';

test('le filtre de la carte a trois modes, Les deux par défaut dans l ordre affiché', () => {
  assert.deepEqual(MAP_LAYER_MODES, ['adherents', 'plateformes', 'les-deux']);
  assert.deepEqual(MAP_LAYER_MODES.map((mode) => MAP_LAYER_LABEL[mode]), ['Adhérents', 'Plateformes', 'Les deux']);
});

test('Adhérents ne montre que les points, Plateformes les sites, Les deux les deux', () => {
  assert.deepEqual(layerShows('adherents'), { adherents: true, supplierSites: false });
  assert.deepEqual(layerShows('plateformes'), { adherents: false, supplierSites: true });
  assert.deepEqual(layerShows('les-deux'), { adherents: true, supplierSites: true });
});
