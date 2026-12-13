import type { BotConfig, SmmService } from '../types/bot';

export interface PriceBreakdown {
  providerRateInr: number;
  sellingRateInr: number;
  sellingRateCoins: number;
  profitPer1k: number;
  effectiveMarginPercent: number;
}

export interface OrderPricing {
  providerCost: number;
  chargedAmount: number;
  chargedCoins: number;
  profit: number;
}

export interface ValidationResult {
  valid: boolean;
  error?: string;
}

export function roundInr(value: number): number {
  return Math.round((value + Number.EPSILON) * 100) / 100;
}

export function inrToCoins(inr: number, coinsPerInr: number = 130): number {
  const safeInr = Math.max(0, Number.isFinite(inr) ? inr : 0);
  const safeRate = Math.max(0.01, Number.isFinite(coinsPerInr) ? coinsPerInr : 130);
  return roundInr(safeInr * safeRate);
}

export function coinsToInr(coins: number, coinsPerInr: number = 130): number {
  const safeCoins = Math.max(0, Number.isFinite(coins) ? coins : 0);
  const safeRate = Math.max(0.01, Number.isFinite(coinsPerInr) ? coinsPerInr : 130);
  return roundInr(safeCoins / safeRate);
}

/**
 * Revalues an existing Coin balance when the exchange rate (coinsPerInr) changes
 * so the user's underlying INR purchasing power stays 100% fair and constant.
 * - Coin price increases (fewer coins per ₹100) -> wallet coins decrease proportionally.
 * - Coin price decreases (more coins per ₹100) -> wallet coins increase proportionally.
 */
export function revalueWalletBalance(
  balanceCoins: number,
  oldCoinsPerInr: number,
  newCoinsPerInr: number,
): number {
  const safeBal = Math.max(0, Number.isFinite(balanceCoins) ? balanceCoins : 0);
  const safeOld = Math.max(0.01, Number.isFinite(oldCoinsPerInr) ? oldCoinsPerInr : 130);
  const safeNew = Math.max(0.01, Number.isFinite(newCoinsPerInr) ? newCoinsPerInr : 130);
  if (safeBal === 0 || Math.abs(safeOld - safeNew) < 1e-9) {
    return roundInr(safeBal);
  }
  return roundInr((safeBal * safeNew) / safeOld);
}

export function formatCoins(coins: number, coinName: string = 'Coins'): string {
  const rounded = roundInr(coins);
  const formatted = Number.isInteger(rounded)
    ? rounded.toLocaleString('en-IN')
    : rounded.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return `${formatted} ${coinName}`;
}

export function calculateSellingRate(
  providerRate: number,
  marginPercent: number,
  currencyMultiplier: number = 1.0,
  coinsPerInr: number = 130,
): PriceBreakdown {
  const safeRate = Math.max(0, Number.isFinite(providerRate) ? providerRate : 0);
  const safeMargin = Math.max(0, Number.isFinite(marginPercent) ? marginPercent : 0);
  const safeMultiplier = Math.max(0.01, Number.isFinite(currencyMultiplier) ? currencyMultiplier : 1);
  const safeCoinsPerInr = Math.max(0.01, Number.isFinite(coinsPerInr) ? coinsPerInr : 130);

  const providerRateInr = roundInr(safeRate * safeMultiplier);
  const sellingRateInr = roundInr(providerRateInr * (1 + safeMargin / 100));
  const sellingRateCoins = roundInr(sellingRateInr * safeCoinsPerInr);
  const profitPer1k = roundInr(sellingRateInr - providerRateInr);

  return {
    providerRateInr,
    sellingRateInr,
    sellingRateCoins,
    profitPer1k,
    effectiveMarginPercent: safeMargin,
  };
}

export function calculateOrderTotal(
  providerRate: number,
  marginPercent: number,
  quantity: number,
  currencyMultiplier: number = 1.0,
  coinsPerInr: number = 130,
): OrderPricing {
  const safeQty = Math.max(0, Math.floor(Number.isFinite(quantity) ? quantity : 0));
  const { providerRateInr, sellingRateInr, sellingRateCoins } = calculateSellingRate(
    providerRate,
    marginPercent,
    currencyMultiplier,
    coinsPerInr,
  );
  const providerCost = roundInr((providerRateInr * safeQty) / 1000);
  const chargedAmount = roundInr((sellingRateInr * safeQty) / 1000);
  const chargedCoins = roundInr((sellingRateCoins * safeQty) / 1000);
  const profit = roundInr(chargedAmount - providerCost);

  return { providerCost, chargedAmount, chargedCoins, profit };
}

export function validateOrderInput(
  service: SmmService,
  link: string,
  quantity: number,
  userBalanceCoins: number,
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

  const { chargedCoins } = calculateOrderTotal(
    service.providerRate,
    config.marginPercent,
    quantity,
    config.currencyMultiplier,
    config.coinsPerInr,
  );

  if (chargedCoins > userBalanceCoins) {
    const shortfall = roundInr(chargedCoins - userBalanceCoins);
    const neededInr = Math.max(config.minDepositInr, Math.ceil(coinsToInr(shortfall, config.coinsPerInr)));
    return {
      valid: false,
      error: `Insufficient ${config.coinName.toLowerCase()}. Need ${formatCoins(shortfall, config.coinName)} more (~₹${neededInr} UPI deposit).`,
    };
  }

  return { valid: true };
}

export function formatInr(amount: number): string {
  return `₹${roundInr(amount).toFixed(2)}`;
}
