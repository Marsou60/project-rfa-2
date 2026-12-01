import { ClusterPreview, ColorMode } from './markerStyle';
import { type RegionAssignments, type RegionRef } from './regions';
import { MapPoint } from './types';

export type BasemapId = 'light' | 'dark';
export type FitTarget = 'france' | 'points';

export type FranceMapProps = {
  points: MapPoint[];
  selectedCode?: string | null;
  onSelect: (code: string) => void;
  onBackgroundPress?: () => void;
  onCluster?: (preview: ClusterPreview) => void;
  /** Faux par défaut : un point par adhérent. Vrai : bulles de comptage. */
  clusterMarkers?: boolean;
  /** Noms qui fixent la palette, y compris hors filtre. */
  paletteNames?: Array<string | null | undefined>;
  colorMode?: ColorMode;
  basemap?: BasemapId;
  showDepartments?: boolean;
  showRegions?: boolean;
  regionAssignments?: RegionAssignments;
  selectedRegionCode?: string | null;
  onRegionPress?: (region: RegionRef) => void;
  locateRequest?: number;
  fitRequest?: number;
  fitTarget?: FitTarget;
  zoomRequest?: number;
  zoomCodes?: string[];
  dockBottom?: number;
  onLocateMessage?: (message: string | null) => void;
  onDepartmentMessage?: (message: string | null) => void;
  onRegionMessage?: (message: string | null) => void;
};
