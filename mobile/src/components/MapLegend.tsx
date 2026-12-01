import React from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import {
  ColorMode,
  DOT_MIN,
  StylePoint,
  caExtent,
  legendEntries,
  markerDiameter,
} from '../map/markerStyle';
import {
  DIRECT_SUPPLIER_COLORS,
  DIRECT_SUPPLIER_ORDER,
  DirectSupplierId,
} from '../map/directSuppliers';
import {
  SUPPLIER_PLATFORM_COLORS,
  SUPPLIER_PLATFORM_ORDER,
  SupplierId,
} from '../map/supplierPlatforms';
import { MapPoint } from '../map/types';
import { colors } from '../theme';
import { fmtEuro } from '../utils/format';
import { Icon } from './Icon';

type Props = {
  points: MapPoint[];
  colorPoints?: StylePoint[];
  palette?: Map<string, string>;
  mode: ColorMode;
  open: boolean;
  clustered?: boolean;
  onToggle: () => void;
  /** Visibilité des triangles logistiques, une entrée par fournisseur. */
  platformsShown?: Partial<Record<SupplierId, boolean>>;
  onTogglePlatform?: (id: SupplierId) => void;
  onToggleAllPlatforms?: () => void;
  directsShown?: Partial<Record<DirectSupplierId, boolean>>;
  onToggleDirect?: (id: DirectSupplierId) => void;
  onToggleAllDirects?: () => void;
};

export function MapLegend({
  points,
  colorPoints,
  palette,
  mode,
  open,
  clustered = false,
  onToggle,
  platformsShown,
  onTogglePlatform,
  onToggleAllPlatforms,
  directsShown,
  onToggleDirect,
  onToggleAllDirects,
}: Props) {
  const entries = legendEntries(colorPoints || points, mode, palette);
  const extent = caExtent(points.map((point) => point.ca));
  const samples = extent.max > extent.min
    ? [
        { label: fmtEuro(extent.min), px: markerDiameter(extent.min, extent) },
        {
          label: fmtEuro(((Math.sqrt(extent.min) + Math.sqrt(extent.max)) / 2) ** 2),
          px: markerDiameter(((Math.sqrt(extent.min) + Math.sqrt(extent.max)) / 2) ** 2, extent),
        },
        { label: fmtEuro(extent.max), px: markerDiameter(extent.max, extent) },
      ]
    : [{ label: extent.max > 0 ? fmtEuro(extent.max) : 'CA —', px: extent.max > 0 ? Math.round((DOT_MIN + 32) / 2) : DOT_MIN }];
  const platformsOn = SUPPLIER_PLATFORM_ORDER.some((id) => platformsShown?.[id] !== false);
  const directsOn = DIRECT_SUPPLIER_ORDER.some((id) => directsShown?.[id] !== false);

  return (
    <View style={styles.box}>
      <Pressable
        style={styles.head}
        onPress={onToggle}
        accessibilityRole="button"
        accessibilityLabel={open ? 'Replier la légende' : 'Afficher la légende'}
      >
        <Text style={styles.title}>Légende</Text>
        <Icon name={open ? 'chevron-up' : 'chevron-down'} size={16} color={colors.muted} />
      </Pressable>
      {open ? (
        <View style={styles.body}>
          <ScrollView style={styles.swatchScroll} contentContainerStyle={styles.swatches}>
            {entries.length === 0 ? <Text style={styles.note}>Aucun point pour cette couleur.</Text> : null}
            {entries.map((entry) => (
              <View key={entry.label} style={styles.swatchRow}>
                <View style={[styles.swatch, { backgroundColor: entry.color }]} />
                <Text style={styles.label}>{entry.label}</Text>
              </View>
            ))}
          </ScrollView>
          <Text style={styles.note}>
            {mode === 'plateforme' ? 'Couleur du fournisseur principal. ' : 'Couleur du commercial. '}
            {clustered
              ? 'Les pastilles oranges regroupent les adhérents proches.'
              : 'Un point par adhérent. Zoomez pour les séparer.'}
            {clustered ? ` Taille selon √CA${extent.max > 0 ? `, de ${fmtEuro(extent.min)} à ${fmtEuro(extent.max)}` : ''}` : ''}
          </Text>
          {clustered ? (
            <View style={styles.sizes}>
              {samples.map((sample) => (
                <View key={sample.label} style={styles.sizeItem}>
                  <View style={[styles.sizeDot, { width: sample.px, height: sample.px, borderRadius: sample.px / 2 }]} />
                  <Text style={styles.note}>{sample.label}</Text>
                </View>
              ))}
            </View>
          ) : null}
          <Pressable
            style={styles.platformHead}
            onPress={onToggleAllPlatforms}
            disabled={!onToggleAllPlatforms}
            accessibilityRole="switch"
            accessibilityState={{ checked: platformsOn }}
            accessibilityLabel={platformsOn ? 'Masquer les plateformes' : 'Afficher les plateformes'}
          >
            <Text style={styles.platformTitle}>Plateformes</Text>
          </Pressable>
          <View style={styles.swatches}>
            {SUPPLIER_PLATFORM_ORDER.map((id) => {
              const active = platformsShown?.[id] !== false;
              return (
                <Pressable
                  key={id}
                  style={[styles.swatchRow, !active && styles.swatchOff]}
                  onPress={() => onTogglePlatform?.(id)}
                  disabled={!onTogglePlatform}
                  accessibilityRole="switch"
                  accessibilityState={{ checked: active }}
                  accessibilityLabel={`${id}, plateforme ${active ? 'affichée' : 'masquée'}`}
                >
                  <Text style={[styles.triangle, { color: SUPPLIER_PLATFORM_COLORS[id] }]} accessibilityElementsHidden>
                    ▲
                  </Text>
                  <Text style={styles.label}>{id}</Text>
                </Pressable>
              );
            })}
          </View>
          <Text style={styles.note}>Triangle : site logistique. Nom et adresse au survol ou au clic.</Text>
          <Pressable
            style={styles.platformHead}
            onPress={onToggleAllDirects}
            disabled={!onToggleAllDirects}
            accessibilityRole="switch"
            accessibilityState={{ checked: directsOn }}
            accessibilityLabel={directsOn ? 'Masquer les fournisseurs directs' : 'Afficher les fournisseurs directs'}
          >
            <Text style={styles.platformTitle}>Fournisseurs directs</Text>
          </Pressable>
          <View style={styles.swatches}>
            {DIRECT_SUPPLIER_ORDER.map((id) => {
              const active = directsShown?.[id] !== false;
              return (
                <Pressable
                  key={id}
                  style={[styles.swatchRow, !active && styles.swatchOff]}
                  onPress={() => onToggleDirect?.(id)}
                  disabled={!onToggleDirect}
                  accessibilityRole="switch"
                  accessibilityState={{ checked: active }}
                  accessibilityLabel={`${id}, fournisseur direct ${active ? 'affiché' : 'masqué'}`}
                >
                  <View style={[styles.square, { backgroundColor: DIRECT_SUPPLIER_COLORS[id] }]} />
                  <Text style={styles.label}>{id}</Text>
                </Pressable>
              );
            })}
          </View>
          <Text style={styles.note}>Carré : fournisseur en direct. Nom et adresse au survol ou au clic.</Text>
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    alignSelf: 'flex-start',
    maxWidth: 280,
    borderRadius: 16,
    borderWidth: 1,
    borderColor: colors.cardBorder,
    backgroundColor: 'rgba(15, 22, 36, 0.94)',
    paddingHorizontal: 10,
    paddingVertical: 4,
  },
  head: { minHeight: 32, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  title: { color: colors.white, fontWeight: '800', fontSize: 13 },
  body: { gap: 6, paddingBottom: 4 },
  swatches: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  swatchScroll: { maxHeight: 168 },
  swatchRow: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  swatch: { width: 12, height: 12, borderRadius: 6, borderWidth: 1, borderColor: '#fff' },
  label: { color: colors.text, fontSize: 12, fontWeight: '700' },
  platformHead: { minHeight: 28, justifyContent: 'center' },
  platformTitle: { color: colors.white, fontWeight: '800', fontSize: 12 },
  triangle: { fontSize: 14, lineHeight: 16, width: 14, textAlign: 'center' },
  square: { width: 12, height: 12, borderWidth: 1, borderColor: '#fff' },
  swatchOff: { opacity: 0.35 },
  note: { color: colors.muted, fontSize: 12 },
  sizes: { flexDirection: 'row', alignItems: 'flex-end', gap: 14 },
  sizeItem: { alignItems: 'center', gap: 4 },
  sizeDot: { backgroundColor: colors.orange, borderWidth: 2, borderColor: '#fff' },
});
