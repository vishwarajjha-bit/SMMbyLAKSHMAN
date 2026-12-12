import type { BotConfig, SmmService } from '../types/bot';

export interface PriceBreakdown {
  providerRateInr: number;
  sellingRateInr: number;
  profitPer1k: number;
  effectiveMarginPercent: number;
}

export interface OrderPricing {
  providerCost: number;
  chargedAmount: number;
  profit: number;
}

export interface ValidationResult {
  valid: boolean;
  error?: string;
}

export function roundInr(value: number): number {
  return Math.round((value + Number.EPSILON) * 100) / 100;
}

export function calculateSellingRate(
  providerRate: number,
  marginPercent: number,
  currencyMultiplier: number = 1.0,
): PriceBreakdown {
  const safeRate = Math.max(0, Number.isFinite(providerRate) ? providerRate : 0);
  const safeMargin = Math.max(0, Number.isFinite(marginPercent) ? marginPercent : 0);
  const safeMultiplier = Math.max(0.01, Number.isFinite(currencyMultiplier) ? currencyMultiplier : 1);

  const providerRateInr = roundInr(safeRate * safeMultiplier);
  const sellingRateInr = roundInr(providerRateInr * (1 + safeMargin / 100));
  const profitPer1k = roundInr(sellingRateInr - providerRateInr);

  return {
    providerRateInr,
    sellingRateInr,
    profitPer1k,
    effectiveMarginPercent: safeMargin,
  };
}

export function calculateOrderTotal(
  providerRate: number,
  marginPercent: number,
  quantity: number,
  currencyMultiplier: number = 1.0,
): OrderPricing {
  const safeQty = Math.max(0, Math.floor(Number.isFinite(quantity) ? quantity : 0));
  const { providerRateInr, sellingRateInr } = calculateSellingRate(
    providerRate,
    marginPercent,
    currencyMultiplier,
  );
  const providerCost = roundInr((providerRateInr * safeQty) / 1000);
  const chargedAmount = roundInr((sellingRateInr * safeQty) / 1000);
  const profit = roundInr(chargedAmount - providerCost);

  return { providerCost, chargedAmount, profit };
}

export function validateOrderInput(
  service: SmmService,
  link: string,
  quantity: number,
  userBalance: number,
  config: BotConfig,
): ValidationResult {
  const trimmedLink = link.trim();
  if (!trimmedLink) {
    return { valid: false, error: 'Please enter a valid target profile or post URL.' };
  }

  const looksLikeUrl =
    /^https?:\/\/[^\s/$.?#].[^\s]*$/i.test(trimmedLink) ||
    /^@[a-zA-Z0-9_]{3,}$/.test(trimmedLink);
  if (!looksLikeUrl) {
    return {
      valid: false,
      error: 'Link must start with https:// or be a valid @username.',
    };
  }

  if (!Number.isInteger(quantity) || quantity <= 0) {
    return { valid: false, error: 'Quantity must be a whole positive number.' };
  }

  if (quantity < service.min) {
    return {
      valid: false,
      error: `Minimum quantity for this service is ${service.min.toLocaleString('en-IN')}.`,
    };
  }

  if (quantity > service.max) {
    return {
      valid: false,
      error: `Maximum quantity for this service is ${service.max.toLocaleString('en-IN')}.`,
    };
  }

  const { chargedAmount } = calculateOrderTotal(
    service.providerRate,
    config.marginPercent,
    quantity,
    config.currencyMultiplier,
  );

  if (chargedAmount > userBalance) {
    const shortfall = roundInr(chargedAmount - userBalance);
    return {
      valid: false,
      error: `Insufficient wallet balance. Need ₹${shortfall.toFixed(2)} more via FamGateway UPI.`,
    };
  }

  return { valid: true };
}

export function formatInr(amount: number): string {
  return `₹${roundInr(amount).toFixed(2)}`;
}
