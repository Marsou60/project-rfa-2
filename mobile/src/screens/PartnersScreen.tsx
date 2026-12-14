import React, { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Linking,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import { useNavigation, useRoute } from '@react-navigation/native';
import * as DocumentPicker from 'expo-document-picker';
import {
  NOTE_TYPES,
  PartnerNote,
  PartnerParty,
  createPartner,
  createPartnerNote,
  deletePartnerNote,
  getPartner,
  listPartnerFollowUps,
  listPartners,
  updatePartnerNote,
  uploadPartnerNoteAttachment,
} from '../api/partners';
import { useAuth } from '../auth/AuthContext';
import { ScreenHeader } from '../components/ScreenHeader';
import { colors, spacing } from '../theme';
import { fmtEuro } from '../utils/format';

type Picked = { uri?: string; name: string; type: string; file?: Blob };

function when(value?: string | null) {
  if (!value) return '';
  const [year, month, day] = String(value).slice(0, 10).split('-');
  if (!day) return value;
  return `${day}/${month}/${year}`;
}

function today() {
  return new Date().toISOString().slice(0, 10);
}

function message(error: unknown, fallback: string) {
  const err = error as { response?: { data?: { detail?: string } }; message?: string };
  return err?.response?.data?.detail || err?.message || fallback;
}

async function pickFile(): Promise<Picked | null> {
  if (Platform.OS === 'web' && typeof document !== 'undefined') {
    return new Promise((resolve) => {
      const input = document.createElement('input');
      input.type = 'file';
      input.accept = 'image/*,.pdf,application/pdf';
      input.onchange = () => {
        const file = input.files?.[0];
        resolve(file ? { name: file.name, type: file.type || 'application/octet-stream', file } : null);
      };
      input.click();
    });
  }
  const result = await DocumentPicker.getDocumentAsync({
    type: ['image/*', 'application/pdf'],
    copyToCacheDirectory: true,
  });
  if (result.canceled || !result.assets?.[0]) return null;
  const asset = result.assets[0];
  return { uri: asset.uri, name: asset.name || 'document', type: asset.mimeType || 'application/octet-stream' };
}

export function PartnersScreen() {
  const navigation = useNavigation<any>();
  const route = useRoute<any>();
  const { user } = useAuth();
  const [parties, setParties] = useState<PartnerParty[]>([]);
  const [fiche, setFiche] = useState<(PartnerParty & { notes?: PartnerNote[] }) | null>(null);
  const [followUps, setFollowUps] = useState<PartnerNote[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [body, setBody] = useState('');
  const [noteType, setNoteType] = useState('info');
  const [notedOn, setNotedOn] = useState(today());
  const [followUp, setFollowUp] = useState('');
  const [codes, setCodes] = useState('');
  const [file, setFile] = useState<Picked | null>(null);
  const [editing, setEditing] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);
  const [newName, setNewName] = useState('');
  const [newKind, setNewKind] = useState<'supplier' | 'partner'>('supplier');
  const selected = String(route.params?.partyKey || '');

  const load = useCallback(async (key?: string) => {
    setError(null);
    const [rows, due] = await Promise.all([listPartners(), listPartnerFollowUps()]);
    setParties(rows);
    setFollowUps(due);
    const next = key || selected || rows[0]?.key || '';
    if (next) {
      setFiche(await getPartner(next));
      if (next !== selected) navigation.setParams({ partyKey: next });
    }
  }, [navigation, selected]);

  useEffect(() => {
    let cancel = false;
    setLoading(true);
    load(selected || undefined)
      .catch((err) => {
        if (!cancel) setError(message(err, 'Journal indisponible.'));
      })
      .finally(() => {
        if (!cancel) setLoading(false);
      });
    return () => {
      cancel = true;
    };
  }, [load, selected]);

  const mine = (note: PartnerNote) => Number(note.author_user_id) === Number(user?.id);

  const resetForm = () => {
    setEditing(null);
    setBody('');
    setNoteType('info');
    setNotedOn(today());
    setFollowUp('');
    setCodes('');
    setFile(null);
  };

  const save = async () => {
    if (!fiche || !body.trim()) return;
    setSaving(true);
    setError(null);
    try {
      const payload = {
        body: body.trim(),
        note_type: noteType,
        noted_on: notedOn || today(),
        follow_up_on: followUp || null,
        code_unions: codes.split(/[,;\s]+/).map((item) => item.trim()).filter(Boolean),
      };
      const note = editing
        ? await updatePartnerNote(editing, payload)
        : await createPartnerNote(fiche.key, payload);
      if (file) await uploadPartnerNoteAttachment(note.id, file);
      resetForm();
      await load(fiche.key);
    } catch (err) {
      setError(message(err, 'Enregistrement impossible.'));
    } finally {
      setSaving(false);
    }
  };

  const remove = async (note: PartnerNote) => {
    setError(null);
    try {
      await deletePartnerNote(note.id);
      if (editing === note.id) resetForm();
      await load(fiche?.key);
    } catch (err) {
      setError(message(err, 'Suppression impossible.'));
    }
  };

  const addParty = async () => {
    if (!newName.trim()) return;
    setSaving(true);
    setError(null);
    try {
      const created = await createPartner(newName.trim(), newKind);
      setNewName('');
      setAdding(false);
      navigation.setParams({ partyKey: created.key });
    } catch (err) {
      setError(message(err, 'Création impossible.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <ScrollView style={styles.root} contentContainerStyle={styles.content}>
      <ScreenHeader title="Fournisseurs" subtitle="Notes d'équipe, pas les adhérents" />
      {error ? <Text style={styles.error}>{error}</Text> : null}
      {loading ? <ActivityIndicator color={colors.orange} /> : null}

      <Pressable style={styles.addBtn} onPress={() => setAdding((open) => !open)} accessibilityRole="button">
        <Text style={styles.addText}>{adding ? 'Fermer' : 'Ajouter un fournisseur ou un partenaire'}</Text>
      </Pressable>
      {adding ? (
        <View style={styles.form}>
          <TextInput style={styles.input} value={newName} onChangeText={setNewName} placeholder="Nom" placeholderTextColor={colors.muted2} />
          <View style={styles.types}>
            {(['supplier', 'partner'] as const).map((kind) => (
              <Pressable key={kind} style={[styles.chip, newKind === kind && styles.chipOn]} onPress={() => setNewKind(kind)}>
                <Text style={styles.chipText}>{kind === 'supplier' ? 'Fournisseur' : 'Partenaire'}</Text>
              </Pressable>
            ))}
          </View>
          <Pressable style={styles.save} onPress={addParty} disabled={saving}>
            <Text style={styles.saveText}>Enregistrer</Text>
          </Pressable>
        </View>
      ) : null}

      {followUps.length ? (
        <View style={styles.due}>
          <Text style={styles.section}>Relances à faire · {followUps.length}</Text>
          {followUps.map((note) => (
            <Pressable key={note.id} onPress={() => navigation.setParams({ partyKey: note.party_key })}>
              <Text style={styles.dueLine}>{when(note.follow_up_on)} · {note.party_name} · {note.body}</Text>
            </Pressable>
          ))}
        </View>
      ) : null}

      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.partyRow}>
        {parties.map((party) => (
          <Pressable
            key={party.key}
            style={[styles.party, party.key === (fiche?.key || selected) && styles.partyOn]}
            onPress={() => navigation.setParams({ partyKey: party.key })}
          >
            <Text style={styles.partyName}>{party.name}</Text>
            <Text style={styles.partyMeta}>
              {party.figures?.ca != null ? `CA ${fmtEuro(party.figures.ca)}` : 'Pas de CA'}
              {party.figures?.rfa != null ? ` · RFA ${fmtEuro(party.figures.rfa)}` : ''}
            </Text>
          </Pressable>
        ))}
      </ScrollView>

      {fiche ? (
        <View style={styles.detail}>
          <Text style={styles.detailTitle}>{fiche.name}</Text>
          <Text style={styles.partyMeta}>
            {fiche.figures?.ca != null ? `CA ${fiche.figures.ca_year || ''} ${fmtEuro(fiche.figures.ca)}` : 'Aucun CA enregistré'}
            {fiche.figures?.rfa != null ? ` · RFA ${fmtEuro(fiche.figures.rfa)}` : ' · RFA non calculée'}
          </Text>

          <Text style={styles.section}>{editing ? 'Modifier la note' : 'Nouvelle note'}</Text>
          <TextInput style={styles.input} value={notedOn} onChangeText={setNotedOn} placeholder="Date AAAA-MM-JJ" placeholderTextColor={colors.muted2} />
          <View style={styles.types}>
            {NOTE_TYPES.map((item) => (
              <Pressable key={item.id} style={[styles.chip, noteType === item.id && styles.chipOn]} onPress={() => setNoteType(item.id)}>
                <Text style={styles.chipText}>{item.label}</Text>
              </Pressable>
            ))}
          </View>
          <TextInput
            style={[styles.input, styles.area]}
            value={body}
            onChangeText={setBody}
            multiline
            placeholder="Ce qui s'est dit, même en vrac."
            placeholderTextColor={colors.muted2}
          />
          <TextInput style={styles.input} value={followUp} onChangeText={setFollowUp} placeholder="Relance AAAA-MM-JJ" placeholderTextColor={colors.muted2} />
          <TextInput style={styles.input} value={codes} onChangeText={setCodes} placeholder="Adhérents, ex. M0024 FX01" placeholderTextColor={colors.muted2} />
          <Pressable style={styles.chip} onPress={() => pickFile().then((picked) => setFile(picked))}>
            <Text style={styles.chipText}>{file ? file.name : 'Joindre un PDF ou une image'}</Text>
          </Pressable>
          <Pressable style={[styles.save, (!body.trim() || saving) && styles.disabled]} onPress={save} disabled={!body.trim() || saving}>
            <Text style={styles.saveText}>{saving ? 'Enregistrement…' : editing ? 'Mettre à jour' : 'Enregistrer la note'}</Text>
          </Pressable>
          {editing ? (
            <Pressable onPress={resetForm}><Text style={styles.link}>Annuler</Text></Pressable>
          ) : null}

          {(fiche.notes || []).map((note) => (
            <View key={note.id} style={styles.note}>
              <Text style={styles.noteHead}>{note.author_name} · {note.note_type_label} · {when(note.noted_on)}</Text>
              <Text style={styles.noteBody}>{note.body}</Text>
              {note.code_unions?.length ? <Text style={styles.partyMeta}>Adhérents : {note.code_unions.join(', ')}</Text> : null}
              {note.attachment_url ? (
                <Pressable onPress={() => Linking.openURL(note.attachment_url || '')}>
                  <Text style={styles.link}>{note.attachment_name || 'Pièce jointe'}</Text>
                </Pressable>
              ) : null}
              {note.follow_up_on ? (
                <Text style={styles.partyMeta}>
                  Relance {when(note.follow_up_on)}{note.follow_up_done ? ' · traitée' : note.follow_up_due ? ' · à faire' : ''}
                </Text>
              ) : null}
              {mine(note) ? (
                <View style={styles.types}>
                  <Pressable onPress={() => {
                    setEditing(note.id);
                    setBody(note.body);
                    setNoteType(note.note_type);
                    setNotedOn(note.noted_on || today());
                    setFollowUp(note.follow_up_on || '');
                    setCodes((note.code_unions || []).join(', '));
                  }}>
                    <Text style={styles.link}>Modifier</Text>
                  </Pressable>
                  {!note.follow_up_done && note.follow_up_on ? (
                    <Pressable onPress={() => updatePartnerNote(note.id, { follow_up_done: true }).then(() => load(fiche.key))}>
                      <Text style={styles.link}>Marquer traitée</Text>
                    </Pressable>
                  ) : null}
                  <Pressable onPress={() => remove(note)}>
                    <Text style={styles.danger}>Supprimer</Text>
                  </Pressable>
                </View>
              ) : null}
            </View>
          ))}
          {!fiche.notes?.length ? <Text style={styles.partyMeta}>Aucune note pour l'instant.</Text> : null}
        </View>
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.bg },
  content: { paddingBottom: 48 },
  error: { color: colors.red, marginHorizontal: spacing.md, marginBottom: spacing.sm },
  addBtn: { marginHorizontal: spacing.md, marginBottom: spacing.sm },
  addText: { color: colors.orangeSoft, fontWeight: '800' },
  form: { marginHorizontal: spacing.md, gap: 8, marginBottom: spacing.md },
  due: { marginHorizontal: spacing.md, marginBottom: spacing.md, gap: 6 },
  dueLine: { color: colors.text, fontSize: 13 },
  section: { color: colors.white, fontWeight: '800', fontSize: 16 },
  partyRow: { paddingHorizontal: spacing.md, gap: 8 },
  party: {
    width: 180,
    padding: spacing.sm,
    borderRadius: 14,
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.cardBorder,
  },
  partyOn: { borderColor: colors.orange },
  partyName: { color: colors.white, fontWeight: '800' },
  partyMeta: { color: colors.muted, fontSize: 12, marginTop: 4 },
  detail: { margin: spacing.md, gap: 8 },
  detailTitle: { color: colors.white, fontSize: 22, fontWeight: '800' },
  types: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  chip: {
    borderRadius: 999,
    borderWidth: 1,
    borderColor: colors.cardBorder,
    paddingHorizontal: 10,
    paddingVertical: 6,
  },
  chipOn: { backgroundColor: colors.orange, borderColor: colors.orange },
  chipText: { color: colors.white, fontSize: 12, fontWeight: '700' },
  input: {
    borderWidth: 1,
    borderColor: colors.cardBorder,
    borderRadius: 12,
    color: colors.white,
    paddingHorizontal: 12,
    paddingVertical: 10,
    backgroundColor: colors.bgElevated,
  },
  area: { minHeight: 96, textAlignVertical: 'top' },
  save: { backgroundColor: colors.orange, borderRadius: 12, paddingVertical: 12, alignItems: 'center' },
  saveText: { color: colors.white, fontWeight: '800' },
  disabled: { opacity: 0.4 },
  note: { marginTop: spacing.sm, padding: spacing.sm, borderRadius: 12, backgroundColor: colors.card, gap: 4 },
  noteHead: { color: colors.white, fontWeight: '800' },
  noteBody: { color: colors.text, lineHeight: 20 },
  link: { color: colors.orangeSoft, fontWeight: '700' },
  danger: { color: colors.red, fontWeight: '700' },
});
