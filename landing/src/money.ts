/** Пересчёт цен между рублями и Telegram Stars по среднему расчётному курсу.
 * Реальная цена 1 ⭐ зависит от площадки: 1,39–2,13 ₽; расчёт идёт по
 * среднему 1,76 ₽, предупреждение выводится рядом с ценами. */

export const DEFAULT_RUB_PER_STAR = 1.76;
export const STAR_RATE_MIN = 1.39;
export const STAR_RATE_MAX = 2.13;

export function rateWarning(): string {
  return `⚠️ Цена Telegram Stars зависит от площадки покупки: от ${formatRub(STAR_RATE_MIN)} до ${formatRub(STAR_RATE_MAX)} за 1 ⭐. Для расчёта взято среднее значение ${formatRub(DEFAULT_RUB_PER_STAR)} за 1 ⭐.`;
}

export function rubPerStar(config: { starRate?: number }): number {
  const rate = Number(config.starRate);
  return Number.isFinite(rate) && rate > 0 ? rate : DEFAULT_RUB_PER_STAR;
}

function parseValue(value: string | number): { prefix: string; number: number; text: string } | null {
  const text = String(value).trim();
  const match = text.replace(',', '.').match(/(?<!\d)(\d[\d\s]*(?:[.,]\d+)?)(?!\d)/);
  if (!match) return null;
  return {
    prefix: text.slice(0, match.index),
    number: Number(match[0].replace(/\s/g, '').replace(',', '.')),
    text,
  };
}

function formatNumber(value: number, decimals = 0): string {
  const fixed = value.toFixed(decimals);
  const [whole, frac] = fixed.split('.');
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ' ');
  return decimals ? `${grouped},${frac}` : grouped;
}

export function formatRub(value: number): string {
  const rounded = Math.round(value * 100) / 100;
  return `${formatNumber(rounded, rounded % 1 === 0 ? 0 : 2)} ₽`;
}

export function formatStars(value: number): string {
  return `${formatNumber(Math.round(value))} ⭐`;
}

/** Показывает обе стоимости рядом; пересчёт идёт по полю, которое заполнил пользователь. */
export function dualPrice(
  value: string | number,
  unit: 'rub' | 'stars',
  config: { starRate?: number },
): string {
  const parsed = parseValue(value);
  if (!parsed) return String(value);
  const text = parsed.text;
  const hasRub = text.includes('₽');
  const hasStar = text.includes('⭐') || /звезд/i.test(text);
  if (hasRub && hasStar) return String(value);
  const effectiveUnit = hasStar ? 'stars' : hasRub || text.includes('₽') ? 'rub' : unit;
  const rate = rubPerStar(config);
  if (effectiveUnit === 'rub') {
    return `${parsed.prefix}${formatRub(parsed.number)} / ${formatStars(parsed.number / rate)}`;
  }
  return `${parsed.prefix}${formatStars(parsed.number)} / ${formatRub(parsed.number * rate)}`;
}
