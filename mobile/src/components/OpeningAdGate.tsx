import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Image,
  Linking,
  Modal,
  NativeScrollEvent,
  NativeSyntheticEvent,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  useWindowDimensions,
  View,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import {
  AUTOPLAY_MS,
  DOTS_BAR,
  PREVIEW_LINE,
  adsFromResponse,
  closeCountdown,
  pageFromOffset,
  shouldAutoplay,
  stepIndex,
} from '../openingAd/carousel';
import { openingAdFrame } from '../openingAd/frame';
import { claimOpeningAdLaunch } from '../openingAd/launch';
import {
  clickOpeningAdCta,
  dismissOpeningAd,
  getOpeningAdToday,
  mediaUrl,
  OpeningAdPayload,
  seenOpeningAd,
} from '../api/client';
import { colors } from '../theme';

export function OpeningAdGate() {
  const [ads, setAds] = useState<OpeningAdPayload[]>([]);

  useEffect(() => {
    if (!claimOpeningAdLaunch()) return undefined;
    let cancel = false;
    getOpeningAdToday()
      .then((data) => {
        const list = adsFromResponse(data);
        if (!cancel && list.length > 0) setAds(list);
      })
      .catch(() => {});
    return () => {
      cancel = true;
    };
  }, []);

  if (ads.length === 0) return null;

  return (
    <OpeningAd
      ads={ads}
      onSeen={async (item) => {
        try {
          await seenOpeningAd(item.id);
        } catch {
          /* la vue manquante ne bloque pas l'affichage */
        }
      }}
      onDismiss={async (item) => {
        try {
          await dismissOpeningAd(item.id);
        } catch (err: any) {
          if (err?.response?.status === 403) {
            setAds([]);
            return;
          }
          throw err;
        }
        setAds([]);
      }}
      onCta={async (item) => {
        try {
          await clickOpeningAdCta(item.id);
        } catch {
          /* le lien s'ouvre quand même */
        }
      }}
    />
  );
}

/** Une pub : image (contain, zone masquée si absente), texte, bouton coloré. */
function Slide({
  ad,
  pageWidth,
  reserve,
  active,
  onCta,
  onError,
}: {
  ad: OpeningAdPayload;
  pageWidth: number;
  reserve: number;
  active: boolean;
  onCta: (ad: OpeningAdPayload) => Promise<void>;
  onError: (message: string) => void;
}) {
  const [imageFailed, setImageFailed] = useState(false);
  const [natural, setNatural] = useState({ width: 936, height: 1024 });
  const insets = useSafeAreaInsets();
  const { width, height } = useWindowDimensions();
  const image = !imageFailed ? mediaUrl(ad.image_url) : null;
  const benefits = (ad.benefits || []).map((item) => String(item || '').trim()).filter(Boolean).slice(0, 4);
  const hasCta = Boolean(ad.cta_label && ad.cta_url);
  const frame = openingAdFrame({
    viewportWidth: width,
    viewportHeight: height,
    insetTop: insets.top,
    insetBottom: insets.bottom,
    imageWidth: natural.width,
    imageHeight: natural.height,
    hasCta,
    hasImage: Boolean(image),
    bottomReserve: reserve,
  });

  async function openCta() {
    try {
      await onCta(ad);
    } catch {
      onError('Le clic n’a pas été enregistré.');
    }
    if (ad.cta_url) Linking.openURL(ad.cta_url).catch(() => {});
  }

  return (
    <View style={{ width: pageWidth, flex: 1 }} accessibilityElementsHidden={!active}>
      {image ? (
        <View style={[styles.imageSlot, { height: frame.slotHeight }]}>
          <Image
            source={{ uri: image }}
            style={{ width: frame.imageWidth, height: frame.imageHeight }}
            resizeMode="contain"
            onLoad={(event) => {
              const source = event.nativeEvent.source;
              if (source?.width && source?.height) {
                setNatural({ width: source.width, height: source.height });
              }
            }}
            onError={() => setImageFailed(true)}
            accessibilityIgnoresInvertColors
          />
        </View>
      ) : null}

      <ScrollView
        style={{ maxHeight: frame.textMax, flexGrow: 0 }}
        contentContainerStyle={[styles.copy, !image && styles.copyCentered]}
      >
        <Text style={styles.title}>{ad.title}</Text>
        {!!ad.body && <Text style={styles.body}>{ad.body}</Text>}
        {benefits.map((item) => (
          <Text key={item} style={styles.benefit}>• {item}</Text>
        ))}
      </ScrollView>

      {hasCta ? (
        <View style={[styles.ctaBar, { height: frame.cta, paddingBottom: insets.bottom, marginTop: 'auto' }]}>
          <Pressable onPress={openCta} style={styles.cta} accessibilityRole="button">
            <Text style={styles.ctaText}>{ad.cta_label}</Text>
          </Pressable>
        </View>
      ) : null}
    </View>
  );
}

/**
 * Fenêtre « Publicité » : une seule pub, ou un carrousel quand il y en a plusieurs
 * (glisser sur mobile, flèches sur grand écran, points, défilement toutes les 5 s
 * suspendu pendant l'interaction). La croix ferme tout le carrousel ; elle
 * apparaît après le compte à rebours de la pub affichée.
 */
export function OpeningAd({
  ads,
  ad,
  preview = false,
  onDismiss,
  onCta,
  onSeen,
}: {
  ads?: OpeningAdPayload[];
  ad?: OpeningAdPayload;
  preview?: boolean;
  onDismiss: (ad: OpeningAdPayload) => Promise<void>;
  onCta: (ad: OpeningAdPayload) => Promise<void>;
  onSeen?: (ad: OpeningAdPayload) => Promise<void>;
}) {
  const list = ads && ads.length > 0 ? ads : ad ? [ad] : [];
  const count = list.length;
  const multi = count > 1;
  const [index, setIndex] = useState(0);
  const [shown, setShown] = useState<Record<string, number>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [hover, setHover] = useState(false);
  const [touching, setTouching] = useState(false);
  const pager = useRef<ScrollView>(null);
  const seenIds = useRef(new Set<number>());
  const releaseTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const insets = useSafeAreaInsets();
  const { width, height } = useWindowDimensions();
  const wide = width >= 768;
  const reserve = (multi ? DOTS_BAR : 0) + (preview ? PREVIEW_LINE : 0);
  const frame = openingAdFrame({
    viewportWidth: width,
    viewportHeight: height,
    insetTop: insets.top,
    insetBottom: insets.bottom,
    imageWidth: 1,
    imageHeight: 1,
    hasCta: false,
    bottomReserve: reserve,
  });
  const pageWidth = frame.cardWidth;
  const current = list[Math.min(index, Math.max(0, count - 1))];
  const currentKey = String(current?.id ?? 'preview');
  const left = closeCountdown(list, current, shown);
  const paused = hover || touching || busy;

  // Compte à rebours : chaque seconde passée sur une pub la rapproche de la croix.
  useEffect(() => {
    if (!current) return undefined;
    const id = setInterval(() => {
      setShown((previous) => ({ ...previous, [currentKey]: (previous[currentKey] || 0) + 1 }));
    }, 1000);
    return () => clearInterval(id);
  }, [currentKey, current]);

  // Une vue par pub réellement affichée (jamais deux fois la même).
  useEffect(() => {
    if (preview || !current || seenIds.current.has(current.id)) return;
    seenIds.current.add(current.id);
    if (onSeen) onSeen(current).catch(() => {});
  }, [current, preview, onSeen]);

  const goTo = useCallback(
    (target: number) => {
      setIndex(target);
      pager.current?.scrollTo({ x: target * pageWidth, animated: true });
    },
    [pageWidth],
  );

  const step = useCallback(
    (direction: 'next' | 'prev') => goTo(stepIndex(index, count, direction)),
    [goTo, index, count],
  );

  // Défilement automatique, remis à zéro à chaque changement de pub et suspendu pendant l'interaction.
  useEffect(() => {
    if (!shouldAutoplay({ count, paused })) return undefined;
    const id = setTimeout(() => step('next'), AUTOPLAY_MS);
    return () => clearTimeout(id);
  }, [count, paused, step]);

  // Flèches du clavier sur le web.
  useEffect(() => {
    if (Platform.OS !== 'web' || !multi || typeof window === 'undefined') return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'ArrowRight') step('next');
      else if (event.key === 'ArrowLeft') step('prev');
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [multi, step]);

  useEffect(() => () => {
    if (releaseTimer.current) clearTimeout(releaseTimer.current);
  }, []);

  const hold = () => {
    if (releaseTimer.current) clearTimeout(releaseTimer.current);
    setTouching(true);
  };
  const release = () => {
    if (releaseTimer.current) clearTimeout(releaseTimer.current);
    releaseTimer.current = setTimeout(() => setTouching(false), 600);
  };

  const onScroll = (event: NativeSyntheticEvent<NativeScrollEvent>) => {
    const page = pageFromOffset(event.nativeEvent.contentOffset.x, pageWidth, count);
    setIndex((value) => (value === page ? value : page));
  };

  async function dismiss() {
    if (left > 0 || busy || !current) return;
    setBusy(true);
    setError('');
    try {
      await onDismiss(current);
    } catch {
      setError('Fermeture impossible. Réessayez.');
      setBusy(false);
    }
  }

  const hoverProps: Record<string, unknown> = Platform.OS === 'web'
    ? { onMouseEnter: () => setHover(true), onMouseLeave: () => setHover(false) }
    : {};

  return (
    <Modal
      visible
      animationType="fade"
      transparent
      onRequestClose={() => {
        if (preview && current) onDismiss(current).catch(() => {});
      }}
      statusBarTranslucent
    >
      <View style={styles.backdrop}>
        <View style={{ width: frame.cardWidth, height: frame.cardHeight }} {...hoverProps}>
          <View style={[styles.poster, { width: frame.cardWidth, height: frame.cardHeight }, wide && styles.posterWide]}>
            <View style={[styles.topBar, { height: frame.topBar, paddingTop: insets.top }]}>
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

            {preview ? <Text style={[styles.previewLine, { height: PREVIEW_LINE }]}>Vue non enregistrée</Text> : null}

            <ScrollView
              ref={pager}
              horizontal
              pagingEnabled
              scrollEnabled={multi}
              showsHorizontalScrollIndicator={false}
              scrollEventThrottle={16}
              onScroll={onScroll}
              onTouchStart={hold}
              onTouchEnd={release}
              onTouchCancel={release}
              onScrollBeginDrag={hold}
              onScrollEndDrag={release}
              style={styles.pager}
            >
              {list.map((item, position) => (
                <Slide
                  key={item.id ?? position}
                  ad={item}
                  pageWidth={pageWidth}
                  reserve={reserve}
                  active={position === index}
                  onCta={onCta}
                  onError={setError}
                />
              ))}
            </ScrollView>

            {!!error && <Text style={styles.floatingError}>{error}</Text>}

            {multi ? (
              <View style={[styles.dots, { height: DOTS_BAR }]} accessibilityRole="tablist">
                {list.map((item, position) => (
                  <Pressable
                    key={item.id ?? position}
                    onPress={() => goTo(position)}
                    hitSlop={8}
                    accessibilityRole="tab"
                    accessibilityState={{ selected: position === index }}
                    accessibilityLabel={`Pub ${position + 1} sur ${count}`}
                    style={[styles.dot, position === index && styles.dotOn]}
                  />
                ))}
              </View>
            ) : null}
          </View>

          {multi && wide ? (
            <>
              <Pressable
                onPress={() => step('prev')}
                accessibilityRole="button"
                accessibilityLabel="Pub précédente"
                style={[styles.arrow, styles.arrowLeft]}
              >
                <Text style={styles.arrowText}>‹</Text>
              </Pressable>
              <Pressable
                onPress={() => step('next')}
                accessibilityRole="button"
                accessibilityLabel="Pub suivante"
                style={[styles.arrow, styles.arrowRight]}
              >
                <Text style={styles.arrowText}>›</Text>
              </Pressable>
            </>
          ) : null}
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  pager: { flex: 1 },
  previewLine: {
    paddingHorizontal: 16,
    color: '#fed7aa',
    fontSize: 11,
    fontWeight: '800',
    letterSpacing: 1.2,
    textTransform: 'uppercase',
  },
  dots: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
  },
  dot: {
    width: 10,
    height: 10,
    borderRadius: 5,
    backgroundColor: 'rgba(255,255,255,0.4)',
  },
  dotOn: {
    width: 24,
    backgroundColor: colors.orange,
  },
  arrow: {
    position: 'absolute',
    top: '50%',
    marginTop: -24,
    width: 48,
    height: 48,
    borderRadius: 24,
    backgroundColor: 'rgba(255,255,255,0.12)',
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.3)',
    alignItems: 'center',
    justifyContent: 'center',
  },
  arrowLeft: { left: -64 },
  arrowRight: { right: -64 },
  arrowText: { color: colors.white, fontSize: 32, lineHeight: 36, fontWeight: '700' },
  floatingError: {
    position: 'absolute',
    left: 16,
    right: 16,
    bottom: 36,
    textAlign: 'center',
    color: '#fecaca',
    fontWeight: '700',
  },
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
    paddingHorizontal: 12,
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  imageSlot: {
    width: '100%',
    alignItems: 'center',
    justifyContent: 'center',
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
    paddingHorizontal: 16,
    paddingBottom: 8,
  },
  copyCentered: {
    flexGrow: 1,
    justifyContent: 'center',
  },
  title: {
    color: colors.white,
    fontSize: 22,
    lineHeight: 26,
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
  ctaBar: {
    justifyContent: 'center',
    paddingHorizontal: 12,
  },
  cta: {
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
