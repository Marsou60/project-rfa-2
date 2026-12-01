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
};

export function MapLegend({ points, colorPoints, palette, mode, open, clustered = false, onToggle }: Props) {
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
  note: { color: colors.muted, fontSize: 12 },
  sizes: { flexDirection: 'row', alignItems: 'flex-end', gap: 14 },
  sizeItem: { alignItems: 'center', gap: 4 },
  sizeDot: { backgroundColor: colors.orange, borderWidth: 2, borderColor: '#fff' },
});
