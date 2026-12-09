export type OpeningAdFrameInput = {
  viewportWidth: number;
  viewportHeight: number;
  insetTop?: number;
  insetBottom?: number;
  imageWidth: number;
  imageHeight: number;
  hasCta?: boolean;
  /** Faux quand l'image manque ou ne charge pas : pas d'emplacement vide. */
  hasImage?: boolean;
  /** Place prise sous la pub par la barre de points du carrousel. */
  bottomReserve?: number;
};

export type OpeningAdFrame = {
  cardWidth: number;
  cardHeight: number;
  imageWidth: number;
  imageHeight: number;
  slotWidth: number;
  slotHeight: number;
  textMax: number;
  topBar: number;
  cta: number;
};

const TOP_CONTENT = 56;
const CTA_BUTTON = 64;
const CTA_GAP = 12;

/** Hauteur max de l'image (contain) pour que badge, croix et bouton tiennent à l'écran. */
export function openingAdFrame(input: OpeningAdFrameInput): OpeningAdFrame {
  const insetTop = Math.max(0, input.insetTop ?? 0);
  const insetBottom = Math.max(0, input.insetBottom ?? 0);
  const wide = input.viewportWidth >= 768;
  const cardWidth = Math.min(input.viewportWidth, wide ? 480 : input.viewportWidth);
  const cardHeight = Math.min(input.viewportHeight, wide ? Math.min(input.viewportHeight, 900) : input.viewportHeight);
  const topBar = TOP_CONTENT + insetTop;
  const cta = input.hasCta === false ? insetBottom : CTA_BUTTON + CTA_GAP + insetBottom;
  const reserve = Math.max(0, input.bottomReserve ?? 0);
  const hasImage = input.hasImage !== false;
  const textMax = hasImage
    ? Math.max(104, Math.min(160, Math.round(cardHeight * 0.18)))
    : Math.max(104, cardHeight - topBar - cta - reserve);
  const slotWidth = cardWidth;
  const slotHeight = hasImage ? Math.max(96, cardHeight - topBar - cta - reserve - textMax) : 0;
  const safeImageWidth = Math.max(1, input.imageWidth);
  const safeImageHeight = Math.max(1, input.imageHeight);
  const scale = Math.min(slotWidth / safeImageWidth, slotHeight / safeImageHeight);
  return {
    cardWidth,
    cardHeight,
    slotWidth,
    slotHeight,
    imageWidth: hasImage ? Math.floor(safeImageWidth * scale) : 0,
    imageHeight: hasImage ? Math.floor(safeImageHeight * scale) : 0,
    textMax,
    topBar,
    cta,
  };
}
