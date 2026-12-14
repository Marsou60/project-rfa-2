import React, { useCallback, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { useFocusEffect, useNavigation } from '@react-navigation/native';
import { listPartnerFollowUps, PartnerNote } from '../api/partners';
import { colors, spacing } from '../theme';

function when(value?: string | null) {
  if (!value) return '';
  const [year, month, day] = String(value).slice(0, 10).split('-');
  if (!day) return value;
  return `${day}/${month}/${year}`;
}

/** Relances échues, en tête des alertes Union. Rien si le compte n'est pas autorisé. */
export function PartnerFollowUpsBanner() {
  const navigation = useNavigation<any>();
  const [notes, setNotes] = useState<PartnerNote[]>([]);

  useFocusEffect(
    useCallback(() => {
      let cancel = false;
      listPartnerFollowUps()
        .then((rows) => {
          if (!cancel) setNotes(rows);
        })
        .catch(() => {
          if (!cancel) setNotes([]);
        });
      return () => {
        cancel = true;
      };
    }, []),
  );

  if (!notes.length) return null;

  return (
    <Pressable
      style={styles.card}
      onPress={() => navigation.navigate('Partenaires')}
      accessibilityRole="button"
      accessibilityLabel={`${notes.length} relances fournisseurs`}
    >
      <Text style={styles.title}>Relances fournisseurs · {notes.length}</Text>
      {notes.slice(0, 3).map((note) => (
        <View key={note.id}>
          <Text style={styles.line} numberOfLines={2}>
            {when(note.follow_up_on)} · {note.party_name} · {note.body}
          </Text>
        </View>
      ))}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  card: {
    marginHorizontal: spacing.md,
    marginBottom: spacing.sm,
    padding: spacing.md,
    borderRadius: 16,
    backgroundColor: colors.orangeMuted,
    borderWidth: 1,
    borderColor: colors.orange,
    gap: 6,
  },
  title: { color: colors.white, fontWeight: '800', fontSize: 15 },
  line: { color: colors.text, fontSize: 13 },
});
