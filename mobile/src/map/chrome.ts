import { ClusterPreview, ColorMode } from './markerStyle';
import { type DepartmentAssignments } from './departments';
import { type RegionAssignments, type RegionRef } from './regions';
import { MapPoint } from './types';

export type BasemapId = 'light' | 'dark';
export type FitTarget = 'france' | 'points';

export type PaintTarget = 'region' | 'department';

/** Site logistique déjà coloré, prêt à dessiner. N'entre pas dans la palette des adhérents. */
export type MapPlatformPin = {
  id: string;
  nom: string;
  adresse: string;
  note?: string | null;
  lat: number;
  lng: number;
  color: string;
  /** Triangle : plateforme logistique. Carré : fournisseur en direct. */
  shape?: 'triangle' | 'square';
};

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
  /** Ce qu'un clic peint : la région entière, ou un seul département. */
  paintTarget?: PaintTarget;
  regionAssignments?: RegionAssignments;
  departmentAssignments?: DepartmentAssignments;
  selectedRegionCode?: string | null;
  selectedDepartmentCode?: string | null;
  onRegionPress?: (region: RegionRef) => void;
  onDepartmentPress?: (department: { code: string; nom: string; region: string }) => void;
  locateRequest?: number;
  fitRequest?: number;
  fitTarget?: FitTarget;
  zoomRequest?: number;
  zoomCodes?: string[];
  /** Triangles des plateformes logistiques. Indépendant des points et des régions. */
  platforms?: MapPlatformPin[];
  dockBottom?: number;
  onLocateMessage?: (message: string | null) => void;
  onDepartmentMessage?: (message: string | null) => void;
  onRegionMessage?: (message: string | null) => void;
};
