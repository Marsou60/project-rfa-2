/** Ce que la carte montre. Les deux par défaut. */

export type MapLayerMode = 'adherents' | 'plateformes' | 'les-deux';

export const MAP_LAYER_MODES: MapLayerMode[] = ['adherents', 'plateformes', 'les-deux'];

export const MAP_LAYER_LABEL: Record<MapLayerMode, string> = {
  adherents: 'Adhérents',
  plateformes: 'Plateformes',
  'les-deux': 'Les deux',
};

export function layerShows(mode: MapLayerMode): { adherents: boolean; supplierSites: boolean } {
  if (mode === 'adherents') return { adherents: true, supplierSites: false };
  if (mode === 'plateformes') return { adherents: false, supplierSites: true };
  return { adherents: true, supplierSites: true };
}
