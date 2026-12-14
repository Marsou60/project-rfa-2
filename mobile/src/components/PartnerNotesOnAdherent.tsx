import React, { useEffect, useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';
import { PartnerNote, searchPartnerNotes } from '../api/partners';
import { colors, spacing } from '../theme';

function when(value?: string | null) {
  if (!value) return '';
  const [year, month, day] = String(value).slice(0, 10).split('-');
  if (!day) return value;
  return `${day}/${month}/${year}`;
}

/** Notes fournisseurs qui citent cet adhérent. Masqué si le compte n'y a pas accès. */
export function PartnerNotesOnAdherent({ codeUnion }: { codeUnion: string }) {
  const [notes, setNotes] = useState<PartnerNote[] | null>(null);

  useEffect(() => {
    let cancel = false;
    setNotes(null);
    searchPartnerNotes(codeUnion)
      .then((rows) => {
        if (!cancel) setNotes(rows);
      })
      .catch(() => {
        if (!cancel) setNotes([]);
      });
    return () => {
      cancel = true;
    };
  }, [codeUnion]);

  if (!notes?.length) return null;

  return (
    <View style={styles.box}>
      <Text style={styles.title}>Notes fournisseurs</Text>
      {notes.map((note) => (
        <View key={note.id} style={styles.note}>
          <Text style={styles.meta}>
            {note.party_name} · {note.note_type_label} · {when(note.noted_on)} · {note.author_name}
          </Text>
          <Text style={styles.body}>{note.body}</Text>
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { marginTop: spacing.sm, gap: 8 },
  title: { color: colors.white, fontSize: 16, fontWeight: '800' },
  note: { gap: 4 },
  meta: { color: colors.muted, fontSize: 12 },
  body: { color: colors.text, fontSize: 14, lineHeight: 20 },
});
