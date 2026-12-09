import React, { useCallback, useEffect, useState } from 'react';
import {
  ActivityIndicator,
  Image,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from 'react-native';
import * as DocumentPicker from 'expo-document-picker';
import {
  OpeningAdAdmin,
  OpeningAdStatRow,
  createOpeningAd,
  deleteOpeningAd,
  getOpeningAdStats,
  listOpeningAds,
  mediaUrl,
  moveOpeningAd,
  updateOpeningAd,
  uploadOpeningImage,
} from '../api/client';
import { BackHeader } from '../components/BackHeader';
import { OpeningAd } from '../components/OpeningAdGate';
import {
  AUDIENCES,
  Audience,
  OpeningAdForm,
  emptyOpeningAdForm,
  formFromOpeningAd,
  openingAdPayload,
  roleLabel,
} from '../openingAd/form';
import { colors, spacing } from '../theme';

type Picked = { uri?: string; name: string; type: string; file?: Blob };

function detail(err: unknown, fallback: string) {
  const response = (err as { response?: { data?: { detail?: string } } })?.response;
  return response?.data?.detail || fallback;
}

async function pickImage(): Promise<Picked | null> {
  if (Platform.OS === 'web' && typeof document !== 'undefined') {
    return new Promise((resolve) => {
      const input = document.createElement('input');
      input.type = 'file';
      input.accept = 'image/*';
      input.onchange = () => {
        const file = input.files?.[0];
        resolve(file ? { name: file.name, type: file.type || 'image/jpeg', file } : null);
      };
      input.click();
    });
  }
  const result = await DocumentPicker.getDocumentAsync({
    type: 'image/*',
    copyToCacheDirectory: true,
  });
  if (result.canceled || !result.assets?.[0]) return null;
  const asset = result.assets[0];
  return {
    uri: asset.uri,
    name: asset.name || 'affiche.jpg',
    type: asset.mimeType || 'image/jpeg',
  };
}

export function OpeningAdAdminScreen() {
  const [form, setForm] = useState<OpeningAdForm>(emptyOpeningAdForm());
  const [items, setItems] = useState<OpeningAdAdmin[]>([]);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [stats, setStats] = useState<{ views: number; cta_clicks: number; rows: OpeningAdStatRow[] } | null>(null);
  const [schemaReady, setSchemaReady] = useState(true);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState('');
  const [preview, setPreview] = useState(false);
  const [askDelete, setAskDelete] = useState(false);

  const fill = useCallback(async (item: OpeningAdAdmin) => {
    setEditingId(item.id);
    setForm(formFromOpeningAd(item));
    try {
      setStats(await getOpeningAdStats(item.id));
    } catch {
      setStats(null);
    }
  }, []);

  const load = useCallback(async (selectId?: number | null) => {
    const data = await listOpeningAds();
    setSchemaReady(data.schema_ready);
    setItems(data.items);
    const chosen = data.items.find((item) => item.id === selectId) || data.items[0];
    if (chosen) await fill(chosen);
    else {
      setEditingId(null);
      setForm(emptyOpeningAdForm());
      setStats(null);
    }
  }, [fill]);

  useEffect(() => {
    load(null).catch((err) => setError(detail(err, 'Impossible de charger les pubs.'))).finally(() => setLoading(false));
  }, [load]);

  const setBenefit = (index: number, value: string) => {
    const benefits = [...form.benefits];
    benefits[index] = value;
    setForm({ ...form, benefits });
  };

  const onUpload = async () => {
    const picked = await pickImage();
    if (!picked) return;
    setUploading(true);
    setError('');
    try {
      const result = await uploadOpeningImage(picked);
      setForm((current) => ({ ...current, image_url: result.url }));
    } catch (err) {
      setError(detail(err, 'Envoi de l’image impossible.'));
    } finally {
      setUploading(false);
    }
  };

  const onSave = async () => {
    setSaving(true);
    setError('');
    try {
      const payload = openingAdPayload(form);
      const saved = editingId
        ? await updateOpeningAd(editingId, payload)
        : await createOpeningAd(payload);
      await load(saved.id);
    } catch (err) {
      setError(detail(err, 'Enregistrement impossible.'));
    } finally {
      setSaving(false);
    }
  };

  const onMove = async (item: OpeningAdAdmin, direction: 'up' | 'down') => {
    setError('');
    try {
      const data = await moveOpeningAd(item.id, direction);
      setItems(data.items);
      const moved = data.items.find((entry) => entry.id === editingId);
      if (moved) setForm((current) => ({ ...current, position: String(moved.position ?? '') }));
    } catch (err) {
      setError(detail(err, 'Changement d’ordre impossible.'));
    }
  };

  const onDelete = async () => {
    if (!editingId) return;
    setError('');
    try {
      await deleteOpeningAd(editingId);
      setAskDelete(false);
      setEditingId(null);
      await load(null);
    } catch (err) {
      setAskDelete(false);
      setError(detail(err, 'Suppression impossible.'));
    }
  };

  const previewAd = openingAdPayload(form);
  const image = mediaUrl(form.image_url);

  return (
    <View style={styles.root}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <BackHeader title="Pub d'ouverture" subtitle="Mêmes réglages que l’admin web. L’aperçu n’est pas compté." />

        {schemaReady === false ? (
          <Text style={styles.warn}>Les tables ne sont pas prêtes. Aucune pub ne s’affiche.</Text>
        ) : null}
        {error ? <Text style={styles.error}>{error}</Text> : null}

        {loading ? <ActivityIndicator color={colors.orange} /> : (
          <>
            <Pressable
              style={styles.secondary}
              onPress={() => {
                setEditingId(null);
                setForm(emptyOpeningAdForm());
                setStats(null);
              }}
              accessibilityRole="button"
              accessibilityLabel="Nouvelle pub"
            >
              <Text style={styles.secondaryText}>Nouvelle pub</Text>
            </Pressable>

            {items.length > 1 ? (
              <Text style={styles.hint}>
                Pubs actives = carrousel à l’ouverture, dans l’ordre ci-dessous. Utilisez ↑ ↓ pour réordonner.
              </Text>
            ) : null}
            {items.map((item, index) => (
              <View key={item.id} style={[styles.chip, styles.chipRow, editingId === item.id && styles.chipOn]}>
                <Text style={styles.rank}>{index + 1}</Text>
                <Pressable style={styles.chipMain} onPress={() => fill(item)} accessibilityRole="button">
                  <Text style={styles.chipText} numberOfLines={1}>
                    {item.is_active ? 'Active · ' : 'Inactive · '}{item.title}
                  </Text>
                </Pressable>
                <Pressable
                  style={[styles.move, index === 0 && styles.moveOff]}
                  onPress={() => onMove(item, 'up')}
                  disabled={index === 0}
                  accessibilityRole="button"
                  accessibilityLabel={`Monter ${item.title}`}
                >
                  <Text style={styles.moveText}>↑</Text>
                </Pressable>
                <Pressable
                  style={[styles.move, index === items.length - 1 && styles.moveOff]}
                  onPress={() => onMove(item, 'down')}
                  disabled={index === items.length - 1}
                  accessibilityRole="button"
                  accessibilityLabel={`Descendre ${item.title}`}
                >
                  <Text style={styles.moveText}>↓</Text>
                </Pressable>
              </View>
            ))}

            <Field label="Titre">
              <TextInput
                style={styles.input}
                value={form.title}
                onChangeText={(title) => setForm({ ...form, title })}
                placeholder="À quoi sert Union pour un partenaire"
                placeholderTextColor={colors.muted2}
                maxLength={160}
              />
            </Field>
            <Field label="Texte">
              <TextInput
                style={[styles.input, styles.area]}
                value={form.body}
                onChangeText={(body) => setForm({ ...form, body })}
                placeholder="Texte sous le visuel"
                placeholderTextColor={colors.muted2}
                multiline
                maxLength={4000}
              />
            </Field>
            <Text style={styles.label}>Bénéfices</Text>
            {form.benefits.map((item, index) => (
              <TextInput
                key={index}
                style={styles.input}
                value={item}
                onChangeText={(value) => setBenefit(index, value)}
                placeholder={`Bénéfice ${index + 1}`}
                placeholderTextColor={colors.muted2}
                maxLength={180}
              />
            ))}

            <Text style={styles.label}>Cible</Text>
            <View style={styles.audience}>
              {AUDIENCES.map((option) => (
                <Pressable
                  key={option.value}
                  style={[styles.audienceBtn, form.audience === option.value && styles.audienceOn]}
                  onPress={() => setForm({ ...form, audience: option.value as Audience })}
                  accessibilityRole="button"
                  accessibilityState={{ selected: form.audience === option.value }}
                >
                  <Text style={styles.audienceText}>{option.label}</Text>
                </Pressable>
              ))}
            </View>

            <Field label="Compte à rebours (secondes)">
              <TextInput
                style={styles.input}
                value={form.countdown_seconds}
                onChangeText={(countdown_seconds) => setForm({ ...form, countdown_seconds })}
                keyboardType="number-pad"
                maxLength={2}
              />
            </Field>
            <Text style={styles.hint}>« Passer dans {form.countdown_seconds || '5'} s » devient ensuite la croix.</Text>

            <Field label="Image (URL)">
              <TextInput
                style={styles.input}
                value={form.image_url}
                onChangeText={(image_url) => setForm({ ...form, image_url })}
                placeholder="https://… ou envoi depuis le téléphone"
                placeholderTextColor={colors.muted2}
                autoCapitalize="none"
              />
            </Field>
            <View style={styles.imageRow}>
              <Pressable style={styles.secondary} onPress={onUpload} disabled={uploading} accessibilityRole="button">
                <Text style={styles.secondaryText}>{uploading ? 'Envoi…' : 'Envoyer une affiche'}</Text>
              </Pressable>
              {image ? <Image source={{ uri: image }} style={styles.thumb} /> : null}
            </View>

            <Field label="Bouton">
              <TextInput
                style={styles.input}
                value={form.cta_label}
                onChangeText={(cta_label) => setForm({ ...form, cta_label })}
                placeholder="Découvrir Union"
                placeholderTextColor={colors.muted2}
                maxLength={80}
              />
            </Field>
            <Field label="Lien du bouton">
              <TextInput
                style={styles.input}
                value={form.cta_url}
                onChangeText={(cta_url) => setForm({ ...form, cta_url })}
                placeholder="https://"
                placeholderTextColor={colors.muted2}
                autoCapitalize="none"
                keyboardType="url"
              />
            </Field>

            <Field label="Ordre dans le carrousel">
              <TextInput
                style={styles.input}
                value={form.position}
                onChangeText={(position) => setForm({ ...form, position: position.replace(/[^0-9]/g, '') })}
                keyboardType="number-pad"
                placeholder="Vide : à la fin"
                placeholderTextColor={colors.muted2}
                maxLength={4}
              />
            </Field>
            <Text style={styles.hint}>Le plus petit nombre passe en premier. À égalité, la plus ancienne d’abord.</Text>

            <Pressable
              style={styles.active}
              onPress={() => setForm({ ...form, is_active: !form.is_active })}
              accessibilityRole="switch"
              accessibilityState={{ checked: form.is_active }}
            >
              <Text style={styles.activeTitle}>{form.is_active ? 'Active' : 'Inactive'}</Text>
              <Text style={styles.hint}>
                {form.is_active
                  ? 'Elle s’affiche à chaque ouverture de l’application pour les personnes de la cible, avec les autres pubs actives (carrousel).'
                  : 'Personne ne la voit.'}
              </Text>
            </Pressable>

            <Pressable style={styles.primary} onPress={onSave} disabled={saving || schemaReady === false} accessibilityRole="button">
              <Text style={styles.primaryText}>{saving ? 'Enregistrement…' : 'Enregistrer'}</Text>
            </Pressable>
            <Pressable style={styles.secondary} onPress={() => setPreview(true)} accessibilityRole="button" accessibilityLabel="Aperçu">
              <Text style={styles.secondaryText}>Aperçu</Text>
            </Pressable>
            {editingId ? (
              <Pressable style={styles.danger} onPress={() => setAskDelete(true)} accessibilityRole="button">
                <Text style={styles.dangerText}>Supprimer</Text>
              </Pressable>
            ) : null}

            <Text style={styles.statsTitle}>Vues</Text>
            <Text style={styles.hint}>Qui a vu la pub (affichée à l’écran), qui l’a fermée, et qui a cliqué le bouton.</Text>
            {editingId && stats ? (
              <>
                <View style={styles.counts}>
                  <Count value={stats.views} label="vues" />
                  <Count value={stats.cta_clicks} label="clics bouton" />
                </View>
                {stats.rows.length === 0 ? <Text style={styles.hint}>Aucune vue pour le moment.</Text> : stats.rows.map((row) => (
                  <View key={row.id} style={styles.statRow}>
                    <Text style={styles.statName}>{row.display_name || row.username}</Text>
                    <Text style={styles.hint}>
                      {roleLabel(row.role)} · {row.viewed_on} · {row.channel}
                      {'\n'}Fermée : {row.dismissed ? 'oui' : 'non'} · Clic : {row.cta_clicked ? 'oui' : 'non'}
                    </Text>
                  </View>
                ))}
              </>
            ) : (
              <Text style={styles.hint}>Enregistrez la pub pour suivre les vues.</Text>
            )}
          </>
        )}
      </ScrollView>

      {preview ? (
        <OpeningAd
          ad={{ ...previewAd, position: previewAd.position ?? undefined, id: editingId || 0 }}
          preview
          onDismiss={async () => setPreview(false)}
          onCta={async () => {}}
        />
      ) : null}

      <Modal visible={askDelete} transparent animationType="fade" onRequestClose={() => setAskDelete(false)}>
        <Pressable style={styles.backdrop} onPress={() => setAskDelete(false)}>
          <Pressable style={styles.dialog} onPress={() => undefined}>
            <Text style={styles.dialogTitle}>Supprimer cette pub ?</Text>
            <Text style={styles.hint}>Les statistiques de cette pub partent avec elle.</Text>
            <Pressable style={styles.secondary} onPress={() => setAskDelete(false)} accessibilityRole="button">
              <Text style={styles.secondaryText}>Annuler</Text>
            </Pressable>
            <Pressable style={styles.danger} onPress={onDelete} accessibilityRole="button">
              <Text style={styles.dangerText}>Supprimer</Text>
            </Pressable>
          </Pressable>
        </Pressable>
      </Modal>
    </View>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <View style={styles.field}>
      <Text style={styles.label}>{label}</Text>
      {children}
    </View>
  );
}

function Count({ value, label }: { value: number; label: string }) {
  return (
    <View>
      <Text style={styles.count}>{value}</Text>
      <Text style={styles.hint}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.bg },
  content: { padding: spacing.lg, paddingBottom: 48, gap: 10 },
  label: { color: colors.muted, fontSize: 13, fontWeight: '700', marginTop: 6 },
  hint: { color: colors.muted, fontSize: 13, lineHeight: 18 },
  input: {
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.cardBorder,
    borderRadius: 12,
    color: colors.white,
    paddingHorizontal: 12,
    paddingVertical: 12,
    fontSize: 16,
  },
  area: { minHeight: 96, textAlignVertical: 'top' },
  field: { gap: 6 },
  chip: {
    borderRadius: 999,
    paddingHorizontal: 12,
    paddingVertical: 8,
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.cardBorder,
  },
  chipOn: { backgroundColor: colors.orange, borderColor: colors.orange },
  chipText: { color: colors.white, fontWeight: '700' },
  chipRow: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingVertical: 6 },
  chipMain: { flex: 1, minHeight: 36, justifyContent: 'center' },
  rank: { color: colors.white, fontWeight: '900', width: 18, textAlign: 'center' },
  move: {
    width: 36,
    height: 36,
    borderRadius: 18,
    backgroundColor: 'rgba(255,255,255,0.14)',
    alignItems: 'center',
    justifyContent: 'center',
  },
  moveOff: { opacity: 0.3 },
  moveText: { color: colors.white, fontSize: 18, fontWeight: '800' },
  audience: { gap: 8 },
  audienceBtn: {
    borderRadius: 12,
    borderWidth: 1,
    borderColor: colors.cardBorder,
    padding: 12,
    backgroundColor: colors.card,
  },
  audienceOn: { borderColor: colors.orange, backgroundColor: colors.orangeMuted },
  audienceText: { color: colors.white, fontWeight: '700' },
  imageRow: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  thumb: { width: 42, height: 72, borderRadius: 8, backgroundColor: colors.card },
  active: {
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.cardBorder,
    padding: 14,
    backgroundColor: colors.card,
    gap: 4,
  },
  activeTitle: { color: colors.white, fontSize: 16, fontWeight: '800' },
  primary: {
    minHeight: 48,
    borderRadius: 14,
    backgroundColor: colors.orange,
    alignItems: 'center',
    justifyContent: 'center',
  },
  primaryText: { color: '#1c0a00', fontWeight: '800', fontSize: 16 },
  secondary: {
    minHeight: 48,
    borderRadius: 14,
    borderWidth: 1,
    borderColor: colors.cardBorder,
    alignItems: 'center',
    justifyContent: 'center',
    paddingHorizontal: 14,
  },
  secondaryText: { color: colors.white, fontWeight: '700', fontSize: 16 },
  danger: {
    minHeight: 48,
    borderRadius: 14,
    alignItems: 'center',
    justifyContent: 'center',
  },
  dangerText: { color: colors.red, fontWeight: '800', fontSize: 16 },
  warn: { color: '#fde68a', backgroundColor: 'rgba(251, 191, 36, 0.12)', padding: 12, borderRadius: 12 },
  error: { color: '#fecaca' },
  statsTitle: { color: colors.white, fontSize: 22, fontWeight: '800', marginTop: 12 },
  counts: { flexDirection: 'row', gap: 24 },
  count: { color: colors.white, fontSize: 28, fontWeight: '900' },
  statRow: {
    paddingVertical: 10,
    borderTopWidth: 1,
    borderTopColor: colors.cardBorder,
    gap: 4,
  },
  statName: { color: colors.white, fontWeight: '700' },
  backdrop: {
    flex: 1,
    backgroundColor: 'rgba(2, 6, 23, 0.72)',
    justifyContent: 'center',
    padding: spacing.lg,
  },
  dialog: {
    backgroundColor: colors.card,
    borderRadius: 18,
    padding: spacing.lg,
    gap: 10,
  },
  dialogTitle: { color: colors.white, fontSize: 20, fontWeight: '800' },
});
