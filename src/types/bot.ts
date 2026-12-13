export type ButtonStyle = 'primary' | 'success' | 'danger' | 'default';

export interface EmojiPackConfig {
  crown: string;
  bolt: string;
  wallet: string;
  cart: string;
  clock: string;
  check: string;
  cross: string;
  fire: string;
  star: string;
  admin: string;
  chart: string;
  support: string;
}

export interface BotConfig {
  botName: string;
  botUsername: string;
  supportUsername: string;
  adminTelegramId: string;
  marginPercent: number;
  currencyMultiplier: number;
  coinsPerInr: number; // e.g. 130 => ₹100 = 13,000 Coins
  coinName: string; // e.g. "Coins" or "Credits"
  referralCoins: number; // Editable Coins rewarded per verified referral
  waitingPeriodText: string;
  minDepositInr: number;
  quickDepositAmounts: number[];
  emojis: EmojiPackConfig;
}

export interface SmmService {
  service: number;
  category: string;
  platform: 'Instagram' | 'YouTube' | 'Telegram' | 'Facebook' | 'TikTok' | 'WhatsApp';
  name: string;
  providerRate: number; // Base rate per 1000 from smmvault.in
  min: number;
  max: number;
  refill: boolean;
  avgTime: string;
  description: string;
}

export type OrderStatus = 'pending' | 'processing' | 'completed' | 'refunded';

export interface SimulatedOrder {
  id: string;
  userId: number;
  userName: string;
  serviceId: number;
  serviceName: string;
  category: string;
  link: string;
  quantity: number;
  providerCost: number;
  chargedAmount: number;
  chargedCoins: number;
  profit: number;
  status: OrderStatus;
  waitingPeriod: string;
  createdAt: string;
}

export interface SimulatedDeposit {
  orderId: string;
  userId: number;
  userName: string;
  amount: number;
  coinsCredited: number;
  utr: string;
  status: 'pending' | 'success' | 'expired';
  createdAt: string;
}

export interface GeneratedFile {
  path: string;
  language: 'python' | 'text' | 'markdown' | 'env';
  description: string;
  content: string;
}
