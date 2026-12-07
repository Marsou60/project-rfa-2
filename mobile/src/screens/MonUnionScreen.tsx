import React, { useCallback, useState } from 'react';
import {
  ActivityIndicator,
  Alert,
  Linking,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { RouteProp, useFocusEffect, useNavigation, useRoute } from '@react-navigation/native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import {
  getImpayesByAdherent,
  getMonUnion,
  ImpayeItem,
  MonUnion,
  MonUnionFiche,
  MonUnionReferent,
} from '../api/consultation';
import { useAuth } from '../auth/AuthContext';
import { Icon, IconName } from '../components/Icon';
import { STATUT_LABEL } from '../components/ImpayesBanner';
import { requestInAppBack } from '../navigation/webHistory';
import { colors, spacing } from '../theme';
import { fmtEuro } from '../utils/format';

type Rubrique = 'fiche' | 'impayes';
type Params = { MonUnion: { rubrique?: string } | undefined };

function telUrl(phone: string): string {
  return `tel:${phone.replace(/[^\d+]/g, '')}`;
}

async function openUrl(url: string, fallback: string) {
  try {
    await Linking.openURL(url);
  } catch {
    Alert.alert('Contact', fallback);
  }
}

function mailUrl(to: string, subject: string, body: string): string {
  return `mailto:${to}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
}

function ficheText(f: MonUnionFiche | null): string {
  if (!f) return '';
  const lines: Array<[string, string | null | undefined]> = [
    ['Raison sociale', f.raison_sociale],
    ['Magasin', f.nom_client],
    ['Code Union', f.code_union],
    ['Adresse', [f.adresse, [f.code_postal, f.ville].filter(Boolean).join(' ')].filter(Boolean).join(', ')],
    ['Téléphone', f.telephone],
    ['Mail', f.mail],
    ['SIRET', f.siret],
  ];
  return lines
    .filter(([, v]) => v)
    .map(([k, v]) => `${k} : ${v}`)
    .join('\n');
}

export function MonUnionScreen() {
  const { user } = useAuth();
  const navigation = useNavigation<any>();
  const route = useRoute<RouteProp<Params, 'MonUnion'>>();
  const insets = useSafeAreaInsets();
  const code = user?.linked_code_union || null;
  const rubrique = (route.params?.rubrique || '') as Rubrique | '';

  const [data, setData] = useState<MonUnion | null>(null);
  const [impayes, setImpayes] = useState<ImpayeItem[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    if (!code) setImpayes(null);
    const imp = code
      ? getImpayesByAdherent(code)
          .then((res) => setImpayes(res.items || []))
          .catch(() => setImpayes(null))
      : Promise.resolve();
    try {
      setData(await getMonUnion());
    } catch (e: unknown) {
      const msg =
        (e as { response?: { data?: { detail?: string } }; message?: string })?.response?.data?.detail ||
        (e as { message?: string })?.message ||
        'Mon Union indisponible';
      setError(String(msg));
    } finally {
      setLoading(false);
    }
    await imp;
  }, [code]);

  useFocusEffect(
    useCallback(() => {
      load();
    }, [load]),
  );

  const open = (next: Rubrique) => navigation.setParams({ rubrique: next });
  const back = () => {
    if (requestInAppBack()) return;
    navigation.setParams({ rubrique: '' });
  };

  const fiche = data?.fiche || null;
  const referent = data?.referent || null;
  const secretariat = data?.secretariat?.email || 'martial@groupementunion.pro';
  const magasin = fiche?.nom_client || user?.display_name || code || user?.linked_groupe || 'Mon magasin';
  const subject = [code, fiche?.nom_client].filter(Boolean).join(' — ') || 'Espace adhérent';
  const contactMail = referent?.email || secretariat;
  const contactName = referent?.email ? referent.prenom : 'le secrétariat';

  const writeTo = (body: string, subj = subject) =>
    openUrl(mailUrl(contactMail, subj, body), contactMail);

  const actifs = (impayes || []).filter((item) => item.actif);
  const impayeAmount = actifs.reduce((sum, item) => sum + (Number(item.montant) || 0), 0);

  const topPad = { paddingTop: Math.max(insets.top, 12) };

  if (rubrique === 'fiche' || rubrique === 'impayes') {
    return (
      <ScrollView style={styles.root} contentContainerStyle={styles.content}>
        <Pressable
          style={[styles.backRow, topPad]}
          onPress={back}
          accessibilityRole="button"
          accessibilityLabel="Retour à Mon Union"
        >
          <Icon name="chevron-back" size={22} color={colors.white} />
          <Text style={styles.backText}>Mon Union</Text>
        </Pressable>

        {rubrique === 'fiche' ? (
          <>
            <Text style={styles.title}>Ma fiche magasin</Text>
            <Text style={styles.lead}>Ce que le Groupement Union a enregistré pour votre magasin.</Text>
            {!fiche ? (
              <Text style={styles.muted}>
                {loading ? 'Chargement…' : 'Fiche indisponible pour ce compte.'}
              </Text>
            ) : (
              <View style={styles.card}>
                <Field label="Raison sociale" value={fiche.raison_sociale} />
                <Field label="Magasin" value={fiche.nom_client} />
                <Field label="Code Union" value={fiche.code_union} />
                <Field label="Groupe" value={fiche.groupe} />
                <Field
                  label="Adresse"
                  value={[fiche.adresse, [fiche.code_postal, fiche.ville].filter(Boolean).join(' ')]
                    .filter(Boolean)
                    .join('\n')}
                />
                <Field label="Téléphone" value={fiche.telephone} />
                <Field label="Mail" value={fiche.mail} />
                <Field label="SIRET" value={fiche.siret} />
                <Field label="Gérant" value={fiche.contact_magasin} />
                <Field
                  label="Responsable du point de vente"
                  value={[fiche.contact_responsable_pdv, fiche.telephone_responsable].filter(Boolean).join(' · ')}
                  last
                />
              </View>
            )}
            {fiche ? (
              <ActionButton
                icon="create-outline"
                label="Une info est fausse"
                tone="ghost"
                onPress={() =>
                  writeTo(
                    `Bonjour,\n\nUne information de ma fiche magasin est à corriger :\n\n${ficheText(fiche)}\n\nCorrection :\n`,
                    `${subject} — correction de fiche`,
                  )
                }
              />
            ) : null}
          </>
        ) : (
          <>
            <Text style={styles.title}>Impayés</Text>
            {impayes == null ? (
              <Text style={styles.muted}>{loading ? 'Chargement…' : 'Information indisponible.'}</Text>
            ) : actifs.length === 0 ? (
              <View style={[styles.statusCard, styles.okCard]}>
                <Icon name="checkmark-circle" size={22} color={colors.green} />
                <Text style={styles.statusText}>Aucun impayé en cours.</Text>
              </View>
            ) : (
              <>
                <Text style={styles.lead}>
                  {actifs.length} dossier{actifs.length > 1 ? 's' : ''} en cours · {fmtEuro(impayeAmount)}
                </Text>
                <View style={styles.card}>
                  {actifs.map((item, index) => (
                    <View key={item.id} style={[styles.impRow, index === actifs.length - 1 && styles.rowLast]}>
                      <View style={{ flex: 1 }}>
                        <Text style={styles.impTitle}>{item.plateforme || item.motif || 'Dossier'}</Text>
                        <Text style={styles.impSub}>
                          {STATUT_LABEL[item.statut || ''] || item.statut || '—'}
                          {item.date_facture_label ? ` · ${item.date_facture_label}` : ''}
                        </Text>
                      </View>
                      <Text style={styles.impAmount}>{fmtEuro(item.montant || 0)}</Text>
                    </View>
                  ))}
                </View>
                {referent?.telephone ? (
                  <ActionButton
                    icon="call"
                    label={`En parler avec ${referent.prenom}`}
                    onPress={() => openUrl(telUrl(referent.telephone!), referent.telephone!)}
                  />
                ) : (
                  <ActionButton
                    icon="mail"
                    label={`Écrire à ${contactName}`}
                    onPress={() => writeTo('Bonjour,\n\nJe souhaite faire le point sur mes impayés.\n', `${subject} — impayés`)}
                  />
                )}
              </>
            )}
          </>
        )}
      </ScrollView>
    );
  }

  return (
    <ScrollView
      style={styles.root}
      contentContainerStyle={styles.content}
      refreshControl={<RefreshControl refreshing={loading} onRefresh={load} tintColor={colors.orange} />}
    >
      <View style={[styles.header, topPad]}>
        <Text style={styles.title}>Mon Union</Text>
        <Text style={styles.lead} numberOfLines={2}>
          {magasin}
          {code ? ` · ${code}` : ''}
        </Text>
      </View>

      {error ? <Text style={styles.error}>{error}</Text> : null}
      {loading && !data ? <ActivityIndicator color={colors.orange} style={{ marginVertical: 20 }} /> : null}

      {data ? (
        referent ? (
          <ReferentCard
            referent={referent}
            onCall={() => openUrl(telUrl(referent.telephone!), referent.telephone!)}
            onMail={() => writeTo('Bonjour,\n\nJe vous contacte depuis mon espace adhérent.\n')}
          />
        ) : (
          <View style={styles.refCard}>
            <Text style={styles.kicker}>Groupement Union</Text>
            <Text style={styles.refName}>Secrétariat</Text>
            <ActionButton
              icon="mail"
              label="Écrire"
              onPress={() => writeTo('Bonjour,\n\nJe vous contacte depuis mon espace adhérent.\n')}
            />
            <Text style={styles.refDetail} selectable>
              {secretariat}
            </Text>
          </View>
        )
      ) : null}

      <View style={styles.menu}>
        {code ? (
          <MenuRow icon="storefront-outline" label="Ma fiche magasin" onPress={() => open('fiche')} />
        ) : null}
        <MenuRow
          icon="document-text-outline"
          label="Mon contrat"
          hint="Niveau, cotisation et PDF"
          onPress={() => navigation.navigate('RFA', { initialTab: 'contrat' })}
        />
        {code ? (
          <MenuRow
            icon="alert-circle-outline"
            label="Impayés"
            hint={
              impayes == null
                ? undefined
                : actifs.length
                  ? `${actifs.length} en cours · ${fmtEuro(impayeAmount)}`
                  : 'Aucun en cours'
            }
            hintTone={actifs.length ? 'red' : 'green'}
            onPress={() => open('impayes')}
            last
          />
        ) : null}
      </View>

      {data && !code && data.magasins.length ? (
        <View style={styles.card}>
          <Text style={[styles.kicker, { paddingTop: 14 }]}>Vos magasins</Text>
          {data.magasins.map((m, index) => (
            <Field
              key={m.code_union || index}
              label={m.code_union || ''}
              value={[m.nom_client, m.ville].filter(Boolean).join(' · ')}
              last={index === data.magasins.length - 1}
            />
          ))}
        </View>
      ) : null}
    </ScrollView>
  );
}

function ReferentCard({
  referent,
  onCall,
  onMail,
}: {
  referent: MonUnionReferent;
  onCall: () => void;
  onMail: () => void;
}) {
  return (
    <View style={styles.refCard}>
      <View style={styles.refHead}>
        <View style={styles.avatar}>
          <Text style={styles.avatarText}>{referent.prenom.slice(0, 1)}</Text>
        </View>
        <View style={{ flex: 1 }}>
          <Text style={styles.kicker}>Votre référent Union</Text>
          <Text style={styles.refName}>{referent.nom_complet}</Text>
          {referent.poste ? <Text style={styles.refPoste}>{referent.poste}</Text> : null}
        </View>
      </View>
      <View style={styles.actions}>
        {referent.telephone ? <ActionButton icon="call" label="Appeler" onPress={onCall} flex /> : null}
        {referent.email ? (
          <ActionButton
            icon="mail"
            label="Écrire"
            onPress={onMail}
            tone={referent.telephone ? 'ghost' : 'primary'}
            flex
          />
        ) : null}
      </View>
      <View style={{ gap: 2 }}>
        {referent.telephone ? (
          <Text style={styles.refDetail} selectable>
            {referent.telephone}
          </Text>
        ) : null}
        {referent.email ? (
          <Text style={styles.refDetail} selectable>
            {referent.email}
          </Text>
        ) : null}
      </View>
    </View>
  );
}

function ActionButton({
  icon,
  label,
  onPress,
  tone = 'primary',
  flex,
}: {
  icon: IconName;
  label: string;
  onPress: () => void;
  tone?: 'primary' | 'ghost';
  flex?: boolean;
}) {
  const ghost = tone === 'ghost';
  return (
    <Pressable
      style={({ pressed }) => [
        styles.btn,
        ghost ? styles.btnGhost : styles.btnPrimary,
        flex && { flex: 1 },
        pressed && { opacity: 0.8 },
      ]}
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={label}
    >
      <Icon name={icon} size={18} color={ghost ? colors.orangeSoft : colors.white} />
      <Text style={[styles.btnText, ghost && { color: colors.orangeSoft }]}>{label}</Text>
    </Pressable>
  );
}

function MenuRow({
  icon,
  label,
  hint,
  hintTone,
  onPress,
  last,
}: {
  icon: IconName;
  label: string;
  hint?: string;
  hintTone?: 'red' | 'green';
  onPress: () => void;
  last?: boolean;
}) {
  return (
    <Pressable
      style={({ pressed }) => [styles.menuRow, last && styles.rowLast, pressed && { opacity: 0.75 }]}
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={hint ? `${label}, ${hint}` : label}
    >
      <Icon name={icon} size={22} color={colors.orangeSoft} />
      <View style={{ flex: 1 }}>
        <Text style={styles.menuLabel}>{label}</Text>
        {hint ? (
          <Text
            style={[
              styles.menuHint,
              hintTone === 'red' && { color: colors.red },
              hintTone === 'green' && { color: colors.green },
            ]}
          >
            {hint}
          </Text>
        ) : null}
      </View>
      <Icon name="chevron-forward" size={20} color={colors.muted2} />
    </Pressable>
  );
}

function Field({ label, value, last }: { label: string; value?: string | null; last?: boolean }) {
  if (!value) return null;
  return (
    <View style={[styles.field, last && styles.rowLast]}>
      <Text style={styles.fieldLabel}>{label}</Text>
      <Text style={styles.fieldValue} selectable>
        {value}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.bg },
  content: { paddingHorizontal: spacing.lg, paddingBottom: 40, gap: 14 },
  header: { gap: 4 },
  title: { color: colors.white, fontSize: 32, fontWeight: '800', letterSpacing: -0.5, lineHeight: 38 },
  lead: { color: colors.muted, fontSize: 15, lineHeight: 22 },
  muted: { color: colors.muted, fontSize: 15, lineHeight: 22 },
  error: { color: colors.red, fontSize: 15, lineHeight: 22 },
  kicker: { color: colors.orangeSoft, fontSize: 12, fontWeight: '800', textTransform: 'uppercase' },

  refCard: {
    backgroundColor: colors.card,
    borderRadius: 20,
    borderWidth: 1,
    borderColor: colors.orange,
    padding: spacing.md,
    gap: 14,
  },
  refHead: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  avatar: {
    width: 52,
    height: 52,
    borderRadius: 26,
    backgroundColor: colors.orange,
    alignItems: 'center',
    justifyContent: 'center',
  },
  avatarText: { color: colors.white, fontSize: 22, fontWeight: '800' },
  refName: { color: colors.white, fontSize: 20, fontWeight: '800', marginTop: 2 },
  refPoste: { color: colors.muted, fontSize: 13, marginTop: 2 },
  refDetail: { color: colors.text, fontSize: 14, fontWeight: '600' },
  actions: { flexDirection: 'row', gap: 10 },

  btn: {
    minHeight: 50,
    borderRadius: 14,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
    paddingHorizontal: 16,
  },
  btnPrimary: { backgroundColor: colors.orange },
  btnGhost: { borderWidth: 1, borderColor: colors.orange, backgroundColor: 'transparent' },
  btnText: { color: colors.white, fontWeight: '800', fontSize: 16 },

  menu: {
    backgroundColor: colors.card,
    borderRadius: 16,
    borderWidth: 1,
    borderColor: colors.cardBorder,
    paddingHorizontal: spacing.md,
  },
  menuRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 14,
    minHeight: 64,
    paddingVertical: 12,
    borderBottomWidth: 1,
    borderBottomColor: colors.cardBorder,
  },
  menuLabel: { color: colors.white, fontSize: 16, fontWeight: '700' },
  menuHint: { color: colors.muted, fontSize: 13, marginTop: 2 },
  rowLast: { borderBottomWidth: 0 },

  backRow: { flexDirection: 'row', alignItems: 'center', gap: 4, minHeight: 48 },
  backText: { color: colors.white, fontWeight: '800', fontSize: 16 },

  card: {
    backgroundColor: colors.card,
    borderRadius: 16,
    borderWidth: 1,
    borderColor: colors.cardBorder,
    paddingHorizontal: spacing.md,
  },
  field: { paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: colors.cardBorder, gap: 3 },
  fieldLabel: { color: colors.muted, fontSize: 12, fontWeight: '700' },
  fieldValue: { color: colors.white, fontSize: 15, fontWeight: '600', lineHeight: 21 },

  statusCard: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    borderRadius: 14,
    borderWidth: 1,
    padding: spacing.md,
  },
  okCard: { backgroundColor: 'rgba(52, 211, 153, 0.12)', borderColor: 'rgba(52, 211, 153, 0.45)' },
  statusText: { color: colors.white, fontSize: 15, fontWeight: '700' },
  impRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    paddingVertical: 12,
    borderBottomWidth: 1,
    borderBottomColor: colors.cardBorder,
  },
  impTitle: { color: colors.white, fontSize: 15, fontWeight: '700' },
  impSub: { color: colors.muted, fontSize: 13, marginTop: 2 },
  impAmount: { color: colors.red, fontSize: 16, fontWeight: '800' },
});
