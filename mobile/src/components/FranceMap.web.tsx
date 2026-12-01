import React, { useEffect, useRef, useState } from 'react';
import { groupMapPoints } from '../map/cluster';
import { FranceMapProps, MapPlatformPin } from '../map/chrome';
import {
  HIT_PX,
  caExtent,
  clusterPreview,
  commercialPalette,
  markerDiameter,
  pointColor,
  soloMarkerRadius,
} from '../map/markerStyle';
import { featureDepartment, departmentPaint, departmentPathStyle } from '../map/departments';
import { featureRegion, regionPathStyle } from '../map/regions';
import { directSquareMarkup } from '../map/directSuppliers';
import { platformTriangleMarkup } from '../map/supplierPlatforms';
import { MapPoint } from '../map/types';

const FRANCE_BOUNDS: [[number, number], [number, number]] = [[41.2, -5.2], [51.15, 8.4]];
const NO_PLATFORMS: MapPlatformPin[] = [];

// Carto Positron renvoie désormais une tuile « API KEY REQUIRED ».
// Esri Light/Dark Gray est le fond sobre gratuit équivalent, avec attribution.
// L'ordre Esri est {z}/{y}/{x}.
const TILES = {
  light: 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}',
  dark: 'https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}',
};

const ATTRIBUTION = '&copy; Esri, HERE, Garmin, FAO, NOAA, USGS | Régions : france-geojson';

let departmentsData: unknown = null;
let departmentsPromise: Promise<unknown> | null = null;
let regionsData: unknown = null;
let regionsPromise: Promise<unknown> | null = null;

function loadCached(url: string, read: () => { data: unknown; promise: Promise<unknown> | null }, write: (data: unknown, promise: Promise<unknown> | null) => void) {
  const current = read();
  if (current.data) return Promise.resolve(current.data);
  if (current.promise) return current.promise;
  const promise = fetch(url)
    .then((response) => {
      if (!response.ok) throw new Error(String(response.status));
      return response.json();
    })
    .then((data) => {
      write(data, promise);
      return data;
    })
    .catch((error) => {
      write(read().data, null);
      throw error;
    });
  write(current.data, promise);
  return promise;
}

function loadDepartments() {
  return loadCached(
    '/departements.geojson',
    () => ({ data: departmentsData, promise: departmentsPromise }),
    (data, promise) => {
      departmentsData = data;
      departmentsPromise = promise;
    },
  );
}

function loadRegions() {
  return loadCached(
    '/regions.geojson',
    () => ({ data: regionsData, promise: regionsPromise }),
    (data, promise) => {
      regionsData = data;
      regionsPromise = promise;
    },
  );
}

function departmentStyle(dark: boolean) {
  return {
    color: dark ? '#cbd5e1' : '#1e293b',
    weight: 1.1,
    opacity: dark ? 0.7 : 0.75,
    fillOpacity: 0,
  };
}

function esc(value: string) {
  return value.replace(/[&<>"']/g, (char) => {
    if (char === '&') return '&amp;';
    if (char === '<') return '&lt;';
    if (char === '>') return '&gt;';
    if (char === '"') return '&quot;';
    return '&#39;';
  });
}

function ensureMapStyles() {
  if (typeof document === 'undefined') return;
  if (!document.getElementById('leaflet-css')) {
    const link = document.createElement('link');
    link.id = 'leaflet-css';
    link.rel = 'stylesheet';
    link.href = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css';
    document.head.appendChild(link);
  }
  if (document.getElementById('adh-map-style')) return;
  const style = document.createElement('style');
  style.id = 'adh-map-style';
  style.textContent = `
    .leaflet-div-icon.adh-icon { background: transparent; border: none; }
    .adh-hit, .adh-bubble {
      padding: 0; margin: 0; border: none; background: transparent;
      display: flex; align-items: center; justify-content: center; cursor: pointer;
    }
    .adh-hit { width: ${HIT_PX}px; height: ${HIT_PX}px; }
    .adh-dot {
      display: block; border-radius: 50%; border: 2px solid #fff;
      box-shadow: 0 0 0 1px rgba(15, 23, 42, .55), 0 1px 3px rgba(0, 0, 0, .35);
    }
    .adh-hit.is-selected .adh-dot { box-shadow: 0 0 0 3px #F97316, 0 0 0 5px #fff; }
    .adh-bubble {
      width: 44px; height: 44px; border-radius: 22px; background: #F97316; color: #fff;
      font: 800 15px/1 system-ui, sans-serif;
      border: 3px solid #fff; box-shadow: 0 2px 8px rgba(0,0,0,.35);
    }
    .adh-me {
      display: block; width: 16px; height: 16px; border-radius: 50%;
      background: #2563EB; border: 2px solid #fff;
      box-shadow: 0 0 0 6px rgba(37, 99, 235, .28);
    }
    .leaflet-control-zoom a {
      width: 44px !important; height: 44px !important;
      line-height: 44px !important; font-size: 20px !important;
    }
    .leaflet-container.adh-map { font-family: system-ui, sans-serif; background: #e4e4e4; z-index: 1; }
    .leaflet-container.adh-map.is-dark { background: #2b2b2b; }
    .leaflet-tooltip.adh-tip {
      background: #0f1624; color: #fff; border: 1px solid #334155; border-radius: 10px;
      padding: 6px 8px; box-shadow: 0 4px 14px rgba(0,0,0,.35);
    }
    .leaflet-tooltip.adh-tip .adh-tip-name { display: block; font-weight: 800; font-size: 13px; }
    .leaflet-tooltip.adh-tip .adh-tip-who { display: block; margin-top: 2px; font-size: 12px; color: #cbd5e1; }
    .leaflet-tooltip-top.adh-tip::before { border-top-color: #0f1624; }
    .leaflet-popup.adh-pop .leaflet-popup-content-wrapper {
      background: #0f1624; color: #fff; border: 1px solid #334155; border-radius: 10px;
      box-shadow: 0 4px 14px rgba(0,0,0,.35);
    }
    .leaflet-popup.adh-pop .leaflet-popup-content { margin: 8px 22px 8px 10px; line-height: 1.35; }
    .leaflet-popup.adh-pop .adh-tip-name { display: block; font-weight: 800; font-size: 13px; }
    .leaflet-popup.adh-pop .adh-tip-who { display: block; margin-top: 2px; font-size: 12px; color: #cbd5e1; }
    .leaflet-popup.adh-pop .leaflet-popup-tip { background: #0f1624; }
    .leaflet-popup.adh-pop a.leaflet-popup-close-button { color: #e2e8f0; }
    .adh-platform { cursor: pointer; }
    .leaflet-regions-pane path { cursor: pointer; }
    .leaflet-bottom.leaflet-right { margin: 0 8px var(--adh-dock, 12px) 0 !important; }
    .leaflet-bottom.leaflet-left { margin: 0 0 var(--adh-dock, 12px) 8px !important; }
    .leaflet-control-attribution { font-size: 11px; background: rgba(255,255,255,.85); }
  `;
  document.head.appendChild(style);
}

function pointLabel(point: MapPoint) {
  return point.ville ? `${point.nom}, ${point.ville}` : point.nom;
}

export function FranceMap({
  points,
  selectedCode,
  onSelect,
  onBackgroundPress,
  onCluster,
  clusterMarkers = false,
  paletteNames,
  colorMode = 'plateforme',
  basemap = 'light',
  showDepartments = false,
  showRegions = true,
  paintTarget = 'region',
  regionAssignments = {},
  departmentAssignments = {},
  selectedRegionCode = null,
  selectedDepartmentCode = null,
  onRegionPress,
  onDepartmentPress,
  locateRequest = 0,
  fitRequest = 0,
  fitTarget = 'france',
  zoomRequest = 0,
  zoomCodes = [],
  platforms = NO_PLATFORMS,
  dockBottom = 12,
  onLocateMessage,
  onDepartmentMessage,
  onRegionMessage,
}: FranceMapProps) {
  const [host, setHost] = useState<HTMLElement | null>(null);
  const mapRef = useRef<any>(null);
  const groupRef = useRef<any>(null);
  const tilesRef = useRef<any>(null);
  const deptRef = useRef<any>(null);
  const regionsRef = useRef<any>(null);
  const userRef = useRef<any>(null);
  const platformRef = useRef<any>(null);
  const onSelectRef = useRef(onSelect);
  const onBackgroundRef = useRef(onBackgroundPress);
  const onClusterRef = useRef(onCluster);
  const onLocateMessageRef = useRef(onLocateMessage);
  const onDepartmentMessageRef = useRef(onDepartmentMessage);
  const onRegionMessageRef = useRef(onRegionMessage);
  const onRegionPressRef = useRef(onRegionPress);
  const onDepartmentPressRef = useRef(onDepartmentPress);
  const pointsRef = useRef(points);
  const basemapRef = useRef(basemap);
  const dockRef = useRef(dockBottom);
  onSelectRef.current = onSelect;
  onBackgroundRef.current = onBackgroundPress;
  onClusterRef.current = onCluster;
  onLocateMessageRef.current = onLocateMessage;
  onDepartmentMessageRef.current = onDepartmentMessage;
  onRegionMessageRef.current = onRegionMessage;
  onRegionPressRef.current = onRegionPress;
  onDepartmentPressRef.current = onDepartmentPress;
  pointsRef.current = points;
  basemapRef.current = basemap;
  dockRef.current = dockBottom;

  useEffect(() => {
    if (!host || mapRef.current) return undefined;
    let cancelled = false;
    let map: any = null;
    let observer: ResizeObserver | null = null;

    (async () => {
      ensureMapStyles();
      const leaflet = await import('leaflet');
      if (cancelled) return;
      const L = leaflet.default;
      host.classList.add('adh-map');
      map = L.map(host, {
        zoomControl: false,
        attributionControl: true,
        zoomSnap: 0.5,
      });
      L.control.zoom({ position: 'bottomright' }).addTo(map);
      if (!map.getPane('regions')) {
        const pane = map.createPane('regions');
        pane.style.zIndex = '380';
      }
      if (!map.getPane('departments')) {
        const pane = map.createPane('departments');
        pane.style.zIndex = '360';
      }
      if (!map.getPane('platforms')) {
        const pane = map.createPane('platforms');
        pane.style.zIndex = '620';
      }
      const kind = basemapRef.current === 'dark' ? 'dark' : 'light';
      host.classList.toggle('is-dark', kind === 'dark');
      tilesRef.current = L.tileLayer(TILES[kind], {
        maxZoom: 18,
        maxNativeZoom: 16,
        attribution: ATTRIBUTION,
      }).addTo(map);
      map.setView([46.6, 2.5], 5.5);
      groupRef.current = L.layerGroup().addTo(map);
      platformRef.current = L.layerGroup().addTo(map);
      map.on('click', (event: any) => {
        const target = event?.originalEvent?.target as HTMLElement | undefined;
        if (target?.closest?.('.leaflet-control, .adh-hit, .adh-bubble, .leaflet-interactive, .leaflet-marker-icon, .leaflet-popup, .adh-platform')) return;
        onBackgroundRef.current?.();
      });
      mapRef.current = map;
      let fitted = false;
      const kick = () => {
        if (!map) return;
        map.invalidateSize();
        if (fitted) return;
        fitted = true;
        map.fitBounds(FRANCE_BOUNDS, {
          paddingTopLeft: [12, 44],
          paddingBottomRight: [56, Math.max(28, dockRef.current)],
          animate: false,
        });
      };
      requestAnimationFrame(kick);
      observer = new ResizeObserver(kick);
      observer.observe(host);
      host.dispatchEvent(new Event('adh-map-ready'));
    })();

    return () => {
      cancelled = true;
      observer?.disconnect();
      map?.remove();
      mapRef.current = null;
      groupRef.current = null;
      platformRef.current = null;
      tilesRef.current = null;
      deptRef.current = null;
      regionsRef.current = null;
      userRef.current = null;
    };
  }, [host]);

  useEffect(() => {
    if (host) host.style.setProperty('--adh-dock', `${Math.max(0, dockBottom)}px`);
  }, [host, dockBottom]);

  useEffect(() => {
    let detach: (() => void) | null = null;
    let generation = 0;

    const draw = async () => {
      const map = mapRef.current;
      const group = groupRef.current;
      if (!map || !group) return;
      const gen = ++generation;
      const leaflet = await import('leaflet');
      if (gen !== generation) return;
      const L = leaflet.default;
      group.clearLayers();
      const names = paletteNames && paletteNames.length
        ? paletteNames
        : points.map((point) => point.commercial);
      const palette = commercialPalette(names);
      const extent = caExtent(points.map((point) => point.ca));
      const zoom = map.getZoom();
      const coarse = typeof window !== 'undefined' && !!window.matchMedia?.('(pointer: coarse)')?.matches;
      groupMapPoints(points, zoom, clusterMarkers).forEach((cluster) => {
        if (!clusterMarkers || cluster.items.length === 1) {
          if (!clusterMarkers) {
            const point = cluster.items[0];
            const selected = point.code_union === selectedCode;
            const color = pointColor(point, colorMode, palette);
            const marker = L.circleMarker([point.lat, point.lng], {
              radius: soloMarkerRadius(coarse, selected),
              color: selected ? '#F97316' : '#ffffff',
              weight: selected ? 3 : 2,
              fillColor: color,
              fillOpacity: 1,
              bubblingMouseEvents: false,
            });
            const who = (point.commercial || '').trim() || 'Commercial non renseigné';
            if (!coarse) {
              marker.bindTooltip(
                `<span class="adh-tip-name">${esc(point.nom)}</span><span class="adh-tip-who">${esc(who)}</span>`,
                { className: 'adh-tip', direction: 'top', offset: [0, -4], opacity: 1 },
              );
            }
            marker.on('click', (event: any) => {
              L.DomEvent.stopPropagation(event);
              onSelectRef.current(point.code_union);
            });
            group.addLayer(marker);
            return;
          }
          const point = cluster.items[0];
          const selected = point.code_union === selectedCode;
          const size = markerDiameter(point.ca, extent);
          const color = pointColor(point, colorMode, palette);
          const icon = L.divIcon({
            className: 'leaflet-div-icon adh-icon',
            iconSize: [HIT_PX, HIT_PX],
            iconAnchor: [HIT_PX / 2, HIT_PX / 2],
            html: `<button type="button" class="adh-hit${selected ? ' is-selected' : ''}" aria-label="${esc(pointLabel(point))}, ${esc((point.commercial || '').trim() || 'Commercial non renseigné')}"><span class="adh-dot" style="width:${size}px;height:${size}px;background:${color}"></span></button>`,
          });
          const marker = L.marker([point.lat, point.lng], { icon });
          const who = (point.commercial || '').trim() || 'Commercial non renseigné';
          marker.bindTooltip(
            `<span class="adh-tip-name">${esc(point.nom)}</span><span class="adh-tip-who">${esc(who)}</span>`,
            { className: 'adh-tip', direction: 'top', offset: [0, -8], opacity: 1 },
          );
          marker.on('click', (event: any) => {
            event?.originalEvent?.stopPropagation?.();
            onSelectRef.current(point.code_union);
          });
          group.addLayer(marker);
          return;
        }
        const preview = clusterPreview(cluster.items);
        const icon = L.divIcon({
          className: 'leaflet-div-icon adh-icon',
          iconSize: [44, 44],
          iconAnchor: [22, 22],
          html: `<button type="button" class="adh-bubble" aria-label="${preview.count} adhérents, voir le détail avant de zoomer">${preview.count}</button>`,
        });
        const marker = L.marker([cluster.lat, cluster.lng], { icon });
        marker.on('click', (event: any) => {
          event?.originalEvent?.stopPropagation?.();
          if (onClusterRef.current) onClusterRef.current(preview);
          else {
            const bounds = L.latLngBounds(cluster.items.map((item) => [item.lat, item.lng]));
            map.fitBounds(bounds.pad(0.6), { maxZoom: Math.min(map.getZoom() + 3, 16), animate: true });
          }
        });
        group.addLayer(marker);
      });
    };

    const bind = () => {
      const map = mapRef.current;
      if (!map) return;
      const onZoom = () => { draw(); };
      map.on('zoomend', onZoom);
      detach = () => map.off('zoomend', onZoom);
      draw();
    };

    if (mapRef.current) bind();
    else if (host) host.addEventListener('adh-map-ready', bind);

    return () => {
      generation += 1;
      detach?.();
      host?.removeEventListener('adh-map-ready', bind);
    };
  }, [host, points, selectedCode, colorMode, clusterMarkers, paletteNames]);

  useEffect(() => {
    let cancel = false;
    const apply = async () => {
      const map = mapRef.current;
      const group = platformRef.current;
      if (!map || !group) return;
      const leaflet = await import('leaflet');
      if (cancel) return;
      const L = leaflet.default;
      if (!map.getPane('platforms')) {
        const pane = map.createPane('platforms');
        pane.style.zIndex = '620';
      }
      group.clearLayers();
      const coarse = typeof window !== 'undefined' && !!window.matchMedia?.('(pointer: coarse)')?.matches;
      platforms.forEach((site) => {
        const square = site.shape === 'square';
        const icon = L.divIcon({
          className: 'leaflet-div-icon adh-icon',
          iconSize: square ? [18, 18] : [20, 18],
          iconAnchor: square ? [9, 9] : [10, 9],
          html: square
            ? directSquareMarkup(site.color, site.nom)
            : platformTriangleMarkup(site.color, site.nom),
        });
        const marker = L.marker([site.lat, site.lng], {
          icon,
          pane: 'platforms',
          bubblingMouseEvents: false,
          keyboard: true,
        });
        const note = site.note ? `<span class="adh-tip-who">${esc(site.note)}</span>` : '';
        const html = `<span class="adh-tip-name">${esc(site.nom)}</span><span class="adh-tip-who">${esc(site.adresse)}</span>${note}`;
        if (!coarse) {
          marker.bindTooltip(html, {
            className: 'adh-tip',
            direction: 'top',
            offset: [0, -8],
            opacity: 1,
          });
        }
        marker.bindPopup(html, {
          className: 'adh-pop',
          closeButton: true,
          autoPan: true,
          offset: [0, -6],
          maxWidth: 240,
        });
        marker.on('click', (event: any) => {
          L.DomEvent.stop(event);
          marker.closeTooltip();
          marker.openPopup();
        });
        group.addLayer(marker);
      });
    };
    if (mapRef.current && platformRef.current) apply();
    else if (host) host.addEventListener('adh-map-ready', apply);
    return () => {
      cancel = true;
      host?.removeEventListener('adh-map-ready', apply);
    };
  }, [host, platforms]);

  useEffect(() => {
    let cancel = false;
    const apply = async () => {
      const map = mapRef.current;
      if (!map || !host) return;
      const leaflet = await import('leaflet');
      if (cancel) return;
      const L = leaflet.default;
      const kind = basemap === 'dark' ? 'dark' : 'light';
      host.classList.toggle('is-dark', kind === 'dark');
      if (!tilesRef.current) {
        tilesRef.current = L.tileLayer(TILES[kind], {
          maxZoom: 18,
          maxNativeZoom: 16,
          attribution: ATTRIBUTION,
        }).addTo(map);
      } else {
        tilesRef.current.setUrl(TILES[kind]);
      }
      if (deptRef.current) deptRef.current.bringToBack();
    };
    if (mapRef.current) apply();
    else if (host) host.addEventListener('adh-map-ready', apply);
    return () => {
      cancel = true;
      host?.removeEventListener('adh-map-ready', apply);
    };
  }, [basemap, host]);

  useEffect(() => {
    let cancel = false;
    const apply = async () => {
      const map = mapRef.current;
      if (!map) return;
      if (!showDepartments) {
        if (deptRef.current) {
          map.removeLayer(deptRef.current);
          deptRef.current = null;
        }
        onDepartmentMessageRef.current?.(null);
        return;
      }
      onDepartmentMessageRef.current?.(departmentsData ? null : 'Chargement des départements…');
      try {
        const data = await loadDepartments();
        if (cancel || !mapRef.current) return;
        const leaflet = await import('leaflet');
        const L = leaflet.default;
        if (!map.getPane('departments')) {
          const pane = map.createPane('departments');
          pane.style.zIndex = '360';
        }
        if (deptRef.current) map.removeLayer(deptRef.current);
        const names = paletteNames && paletteNames.length
          ? paletteNames
          : pointsRef.current.map((point) => point.commercial);
        const palette = commercialPalette(names);
        const dark = basemapRef.current === 'dark';
        const editable = paintTarget === 'department';
        deptRef.current = L.geoJSON(data as any, {
          pane: 'departments',
          interactive: editable,
          bubblingMouseEvents: false,
          style: (feature: any) => {
            const department = featureDepartment(feature?.properties);
            if (!department) return { opacity: 0, fillOpacity: 0 };
            return departmentPathStyle(
              department.code,
              departmentAssignments,
              regionAssignments,
              palette,
              dark,
              department.code === selectedDepartmentCode,
            );
          },
          onEachFeature: (feature: any, layer: any) => {
            const department = featureDepartment(feature?.properties);
            if (!department) return;
            layer.options.interactive = editable;
            layer.options.bubblingMouseEvents = false;
            const painted = departmentPaint(department.code, departmentAssignments, regionAssignments);
            const who = painted.name || (painted.source === 'none' ? 'Aucun' : 'Sans commercial');
            layer.bindTooltip(
              `<span class="adh-tip-name">${esc(department.code)} · ${esc(department.nom)}</span><span class="adh-tip-who">${esc(who)}</span>`,
              { className: 'adh-tip', sticky: true, opacity: 1 },
            );
            layer.on('add', () => {
              const path = layer.getElement?.() || layer._path;
              if (!path) return;
              if (path.setAttribute) path.setAttribute('data-code', department.code);
              path.style.pointerEvents = editable ? 'auto' : 'none';
            });
            layer.on('click', (event: any) => {
              if (paintTarget !== 'department') return;
              L.DomEvent.stopPropagation(event);
              onDepartmentPressRef.current?.(department);
            });
          },
        }).addTo(map);
        onDepartmentMessageRef.current?.(null);
      } catch {
        if (!cancel) onDepartmentMessageRef.current?.('Contours des départements indisponibles.');
      }
    };
    if (mapRef.current) apply();
    else if (host) host.addEventListener('adh-map-ready', apply);
    return () => {
      cancel = true;
      host?.removeEventListener('adh-map-ready', apply);
    };
  }, [showDepartments, host, paintTarget, departmentAssignments, regionAssignments, selectedDepartmentCode, paletteNames, basemap]);

  useEffect(() => {
    let cancel = false;
    const apply = async () => {
      const map = mapRef.current;
      if (!map) return;
      if (!showRegions) {
        if (regionsRef.current) {
          map.removeLayer(regionsRef.current);
          regionsRef.current = null;
        }
        onRegionMessageRef.current?.(null);
        return;
      }
      onRegionMessageRef.current?.(regionsData ? null : 'Chargement des régions…');
      try {
        const data = await loadRegions();
        if (cancel || !mapRef.current) return;
        const leaflet = await import('leaflet');
        const L = leaflet.default;
        if (!map.getPane('regions')) {
          const pane = map.createPane('regions');
          pane.style.zIndex = '380';
        }
        if (regionsRef.current) map.removeLayer(regionsRef.current);
        const names = paletteNames && paletteNames.length
          ? paletteNames
          : pointsRef.current.map((point) => point.commercial);
        const palette = commercialPalette(names);
        const dark = basemapRef.current === 'dark';
        regionsRef.current = L.geoJSON(data as any, {
          pane: 'regions',
          bubblingMouseEvents: false,
          style: (feature: any) => {
            const region = featureRegion(feature?.properties);
            if (!region) return { opacity: 0, fillOpacity: 0 };
            const styled = regionPathStyle(
              region.code,
              regionAssignments,
              palette,
              dark,
              region.code === selectedRegionCode,
            );
            if (showDepartments) styled.fillOpacity = 0;
            return styled;
          },
          onEachFeature: (feature: any, layer: any) => {
            const region = featureRegion(feature?.properties);
            if (!region) return;
            layer.options.interactive = paintTarget === 'region';
            layer.options.bubblingMouseEvents = false;
            layer.on('add', () => {
              const path = layer.getElement?.() || layer._path;
              if (!path) return;
              if (path.setAttribute) path.setAttribute('data-code', region.code);
              path.style.pointerEvents = paintTarget === 'region' ? 'auto' : 'none';
            });
            layer.on('click', (event: any) => {
              if (paintTarget !== 'region') return;
              L.DomEvent.stopPropagation(event);
              onRegionPressRef.current?.(region);
            });
          },
        }).addTo(map);
        onRegionMessageRef.current?.(null);
      } catch {
        if (!cancel) onRegionMessageRef.current?.('Contours des régions indisponibles.');
      }
    };
    if (mapRef.current) apply();
    else if (host) host.addEventListener('adh-map-ready', apply);
    return () => {
      cancel = true;
      host?.removeEventListener('adh-map-ready', apply);
    };
  }, [showRegions, host, regionAssignments, selectedRegionCode, paletteNames, basemap, showDepartments, paintTarget]);

  useEffect(() => {
    if (!locateRequest) return undefined;
    let cancel = false;
    const run = async () => {
      const map = mapRef.current;
      if (!map || cancel) return;
      const geo = typeof navigator !== 'undefined' ? navigator.geolocation : undefined;
      if (!geo) {
        onLocateMessageRef.current?.('La géolocalisation n’est pas disponible dans ce navigateur.');
        return;
      }
      geo.getCurrentPosition(
        async (position) => {
          if (cancel || !mapRef.current) return;
          const lat = position.coords.latitude;
          const lng = position.coords.longitude;
          const leaflet = await import('leaflet');
          const L = leaflet.default;
          mapRef.current.setView([lat, lng], Math.max(mapRef.current.getZoom(), 12));
          if (userRef.current) mapRef.current.removeLayer(userRef.current);
          const icon = L.divIcon({
            className: 'leaflet-div-icon adh-icon',
            iconSize: [18, 18],
            iconAnchor: [9, 9],
            html: '<span class="adh-me" aria-label="Votre position"></span>',
          });
          userRef.current = L.marker([lat, lng], { icon, interactive: false, keyboard: false }).addTo(mapRef.current);
          onLocateMessageRef.current?.(null);
        },
        (error) => {
          if (cancel) return;
          const denied = error.code === 1 || /denied|permission|refus/i.test(error.message || '');
          if (denied) {
            onLocateMessageRef.current?.('Localisation refusée. Autorisez la position du navigateur pour afficher où vous êtes.');
            return;
          }
          onLocateMessageRef.current?.('Position indisponible pour le moment.');
        },
        { enableHighAccuracy: false, timeout: 8000, maximumAge: 60_000 },
      );
    };
    if (mapRef.current) run();
    else if (host) host.addEventListener('adh-map-ready', run);
    return () => {
      cancel = true;
      host?.removeEventListener('adh-map-ready', run);
    };
  }, [locateRequest, host]);

  useEffect(() => {
    if (!fitRequest) return undefined;
    const run = () => {
      const map = mapRef.current;
      if (!map) return;
      const target = fitTarget;
      const current = pointsRef.current;
      if (target === 'points' && current.length > 0) {
        if (current.length === 1) {
          map.setView([current[0].lat, current[0].lng], 11);
          return;
        }
        let south = 90;
        let north = -90;
        let west = 180;
        let east = -180;
        current.forEach((point) => {
          south = Math.min(south, point.lat);
          north = Math.max(north, point.lat);
          west = Math.min(west, point.lng);
          east = Math.max(east, point.lng);
        });
        map.fitBounds([[south, west], [north, east]], {
          paddingTopLeft: [20, 44],
          paddingBottomRight: [56, Math.max(36, dockRef.current)],
          maxZoom: 12,
          animate: true,
        });
        return;
      }
      map.fitBounds(FRANCE_BOUNDS, {
        paddingTopLeft: [12, 44],
        paddingBottomRight: [56, Math.max(28, dockRef.current)],
        animate: true,
      });
    };
    if (mapRef.current) run();
    else if (host) host.addEventListener('adh-map-ready', run);
    return () => host?.removeEventListener('adh-map-ready', run);
  }, [fitRequest, fitTarget, host]);

  useEffect(() => {
    if (!zoomRequest || zoomCodes.length === 0) return undefined;
    const run = () => {
      const map = mapRef.current;
      if (!map) return;
      const wanted = new Set(zoomCodes);
      const items = pointsRef.current.filter((point) => wanted.has(point.code_union));
      if (!items.length) return;
      if (items.length === 1) {
        map.setView([items[0].lat, items[0].lng], Math.min(map.getZoom() + 3, 14));
        return;
      }
      let south = 90;
      let north = -90;
      let west = 180;
      let east = -180;
      items.forEach((point) => {
        south = Math.min(south, point.lat);
        north = Math.max(north, point.lat);
        west = Math.min(west, point.lng);
        east = Math.max(east, point.lng);
      });
      map.fitBounds([[south, west], [north, east]], {
        padding: [48, 48],
        maxZoom: Math.min(map.getZoom() + 3, 16),
        animate: true,
      });
    };
    if (mapRef.current) run();
    else if (host) host.addEventListener('adh-map-ready', run);
    return () => host?.removeEventListener('adh-map-ready', run);
  }, [zoomRequest, zoomCodes, host]);

  return React.createElement('div', {
    ref: setHost,
    style: { position: 'absolute', inset: 0 },
  });
}
