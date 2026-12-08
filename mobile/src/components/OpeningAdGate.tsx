import React, { useEffect, useState } from 'react';
import {
  Image,
  Linking,
  Modal,
  Pressable,
  StyleSheet,
  Text,
  useWindowDimensions,
  View,
} from 'react-native';
import { LinearGradient } from 'expo-linear-gradient';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import {
  clickOpeningAdCta,
  dismissOpeningAd,
  getOpeningAdToday,
  mediaUrl,
  OpeningAdPayload,
} from '../api/client';
import { colors } from '../theme';

export function OpeningAdGate() {
  const [ad, setAd] = useState<OpeningAdPayload | null>(null);

  useEffect(() => {
    let cancel = false;
    getOpeningAdToday()
      .then((data) => {
        if (!cancel && data?.show && data.announcement) setAd(data.announcement);
      })
      .catch(() => {});
    return () => {
      cancel = true;
    };
  }, []);

  if (!ad) return null;

  return (
    <OpeningAd
      ad={ad}
      onDismiss={async () => {
        try {
          await dismissOpeningAd(ad.id);
        } catch (err: any) {
          if (err?.response?.status === 403) {
            setAd(null);
            return;
          }
          throw err;
        }
        setAd(null);
      }}
      onCta={async () => {
        try {
          await clickOpeningAdCta(ad.id);
        } catch {
          /* le lien s'ouvre quand même */
        }
      }}
    />
  );
}

export function OpeningAd({
  ad,
  preview = false,
  onDismiss,
  onCta,
}: {
  ad: OpeningAdPayload;
  preview?: boolean;
  onDismiss: () => Promise<void>;
  onCta: () => Promise<void>;
}) {
  const seconds = Math.min(60, Math.max(1, Number(ad.countdown_seconds) || 5));
  const [left, setLeft] = useState(seconds);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [imageFailed, setImageFailed] = useState(false);
  const insets = useSafeAreaInsets();
  const { width, height } = useWindowDimensions();
  const wide = width >= 768;
  const posterWidth = wide ? Math.min(420, height * 0.92 * 9 / 16) : width;
  const posterHeight = wide ? Math.min(height * 0.92, posterWidth * 16 / 9) : height;
  const image = !imageFailed ? mediaUrl(ad.image_url) : null;
  const benefits = (ad.benefits || []).map((item) => String(item || '').trim()).filter(Boolean).slice(0, 4);
  const hasCta = Boolean(ad.cta_label && ad.cta_url);

  useEffect(() => {
    setLeft(seconds);
    const id = setInterval(() => {
      setLeft((current) => (current <= 1 ? 0 : current - 1));
    }, 1000);
    return () => clearInterval(id);
  }, [ad.id, seconds]);

  async function dismiss() {
    if (left > 0 || busy) return;
    setBusy(true);
    setError('');
    try {
      await onDismiss();
    } catch {
      setError('Fermeture impossible. Réessayez.');
      setBusy(false);
    }
  }

  async function openCta() {
    try {
      await onCta();
    } catch {
      setError('Le clic n’a pas été enregistré.');
    }
    if (ad.cta_url) Linking.openURL(ad.cta_url).catch(() => {});
  }

  return (
    <Modal
      visible
      animationType="fade"
      transparent
      onRequestClose={() => {
        if (preview) onDismiss().catch(() => {});
      }}
      statusBarTranslucent
    >
      <View style={styles.backdrop}>
        <View style={[styles.poster, { width: posterWidth, height: posterHeight }, wide && styles.posterWide]}>
          {image ? (
            <Image
              source={{ uri: image }}
              style={StyleSheet.absoluteFill}
              resizeMode="cover"
              onError={() => setImageFailed(true)}
              accessibilityIgnoresInvertColors
            />
          ) : (
            <LinearGradient
              colors={['#fb923c', '#c2410c', '#1e1b4b', '#070B14']}
              locations={[0, 0.26, 0.62, 1]}
              style={StyleSheet.absoluteFill}
            />
          )}
          <LinearGradient
            colors={['rgba(0,0,0,0.55)', 'rgba(0,0,0,0.08)', 'rgba(0,0,0,0.82)']}
            locations={[0, 0.42, 1]}
            style={StyleSheet.absoluteFill}
          />

          <View style={[styles.topBar, { paddingTop: Math.max(14, insets.top) }]}>
            <View style={styles.badge}>
              <Text style={styles.badgeText}>{preview ? 'Aperçu' : 'Publicité'}</Text>
            </View>
            {left > 0 ? (
              <View style={styles.skipPill}>
                <Text style={styles.skipText}>Passer dans {left} s</Text>
              </View>
            ) : (
              <Pressable
                onPress={dismiss}
                disabled={busy}
                accessibilityRole="button"
                accessibilityLabel="Fermer la publicité"
                style={styles.close}
              >
                <Text style={styles.closeMark}>✕</Text>
              </Pressable>
            )}
          </View>

          <View style={[styles.copy, { paddingBottom: Math.max(18, insets.bottom) }]}>
            <Text style={styles.title}>{ad.title}</Text>
            {!!ad.body && <Text style={styles.body} numberOfLines={4}>{ad.body}</Text>}
            {benefits.map((item) => (
              <Text key={item} style={styles.benefit}>• {item}</Text>
            ))}
            {hasCta && (
              <Pressable onPress={openCta} style={styles.cta} accessibilityRole="button">
                <Text style={styles.ctaText}>{ad.cta_label}</Text>
              </Pressable>
            )}
            {!!error && <Text style={styles.error}>{error}</Text>}
          </View>
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: '#000000',
    alignItems: 'center',
    justifyContent: 'center',
  },
  poster: {
    backgroundColor: colors.bg,
    overflow: 'hidden',
  },
  posterWide: {
    borderRadius: 28,
  },
  topBar: {
    position: 'absolute',
    top: 0,
    left: 0,
    right: 0,
    zIndex: 2,
    paddingHorizontal: 16,
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
  },
  badge: {
    backgroundColor: 'rgba(0,0,0,0.62)',
    borderRadius: 999,
    paddingHorizontal: 10,
    paddingVertical: 5,
  },
  badgeText: {
    color: colors.white,
    fontSize: 11,
    fontWeight: '800',
    letterSpacing: 1.2,
    textTransform: 'uppercase',
  },
  skipPill: {
    backgroundColor: 'rgba(0,0,0,0.62)',
    borderRadius: 999,
    paddingHorizontal: 12,
    paddingVertical: 8,
  },
  skipText: {
    color: colors.white,
    fontSize: 14,
    fontWeight: '700',
  },
  close: {
    width: 44,
    height: 44,
    borderRadius: 22,
    backgroundColor: 'rgba(0,0,0,0.78)',
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.4)',
    alignItems: 'center',
    justifyContent: 'center',
  },
  closeMark: {
    color: colors.white,
    fontSize: 20,
    fontWeight: '700',
  },
  copy: {
    position: 'absolute',
    left: 0,
    right: 0,
    bottom: 0,
    zIndex: 2,
    paddingHorizontal: 20,
  },
  title: {
    color: colors.white,
    fontSize: 32,
    lineHeight: 36,
    fontWeight: '900',
  },
  body: {
    marginTop: 10,
    color: 'rgba(255,255,255,0.92)',
    fontSize: 15,
    lineHeight: 21,
  },
  benefit: {
    marginTop: 6,
    color: colors.white,
    fontSize: 15,
    fontWeight: '700',
  },
  cta: {
    marginTop: 18,
    height: 56,
    borderRadius: 999,
    backgroundColor: colors.orange,
    alignItems: 'center',
    justifyContent: 'center',
  },
  ctaText: {
    color: '#1c0a00',
    fontSize: 18,
    fontWeight: '900',
  },
  error: {
    marginTop: 10,
    textAlign: 'center',
    color: '#fecaca',
    fontWeight: '700',
  },
});
