import React from 'react';
import { FlatList, Modal, Pressable, StyleSheet, Text, View } from 'react-native';
import { colors, spacing } from '../theme';
import { Icon } from './Icon';

type Choice = { key: string; label: string; color: string | null };

type Props = {
  regionName: string;
  choices: Choice[];
  selectedKey: string | null;
  onPick: (commercial: string | null) => void;
  onClose: () => void;
};

export function RegionAssignSheet({ regionName, choices, selectedKey, onPick, onClose }: Props) {
  return (
    <Modal visible animationType="slide" transparent onRequestClose={onClose}>
      <Pressable style={styles.backdrop} onPress={onClose} accessibilityLabel="Fermer le choix du commercial" />
      <View style={styles.card}>
        <View style={styles.titleRow}>
          <Text style={styles.title}>{regionName}</Text>
          <Pressable onPress={onClose} accessibilityRole="button" accessibilityLabel="Fermer" hitSlop={8}>
            <Icon name="close" size={20} color={colors.muted} />
          </Pressable>
        </View>
        <Text style={styles.note}>
          Couleur de la région seulement. Le commercial de chaque adhérent ne change pas.
        </Text>
        <FlatList
          data={choices}
          keyExtractor={(item) => item.key}
          style={styles.list}
          renderItem={({ item }) => {
            const selected = item.key === (selectedKey || 'none');
            return (
              <Pressable
                style={[styles.row, selected && styles.rowOn]}
                onPress={() => onPick(item.key === 'none' ? null : item.label)}
                accessibilityRole="button"
                accessibilityState={{ selected }}
                accessibilityLabel={item.key === 'none' ? 'Aucun commercial pour cette région' : item.label}
              >
                <View style={[styles.swatch, { backgroundColor: item.color || 'transparent' }]} />
                <Text style={styles.label}>{item.label}</Text>
              </Pressable>
            );
          }}
        />
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: { flex: 1, backgroundColor: 'rgba(0,0,0,0.45)' },
  card: {
    maxHeight: '70%',
    backgroundColor: colors.bgElevated,
    padding: spacing.md,
    gap: 8,
    borderTopLeftRadius: 18,
    borderTopRightRadius: 18,
  },
  titleRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  title: { color: colors.white, fontSize: 20, fontWeight: '800', flex: 1 },
  note: { color: colors.muted, fontSize: 13, lineHeight: 18 },
  list: { flexGrow: 0 },
  row: {
    minHeight: 48,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    paddingVertical: 8,
    borderBottomWidth: 1,
    borderBottomColor: colors.cardBorder,
  },
  rowOn: { backgroundColor: 'rgba(249, 115, 22, 0.12)' },
  swatch: { width: 16, height: 16, borderRadius: 8, borderWidth: 1, borderColor: '#fff' },
  label: { color: colors.white, fontWeight: '800', fontSize: 16 },
});
