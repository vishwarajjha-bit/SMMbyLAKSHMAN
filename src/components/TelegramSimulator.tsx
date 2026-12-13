import React, { useState } from 'react';
import { RotateCcw, Send, ShieldCheck, ExternalLink } from 'lucide-react';
import type {
  BotConfig,
  ButtonStyle,
  SimulatedDeposit,
  SimulatedOrder,
  SmmService,
} from '../types/bot';
import { EMOJI_FALLBACKS } from '../data/smmvaultServices';
import {
  calculateOrderTotal,
  calculateSellingRate,
  formatCoins,
  formatInr,
  inrToCoins,
  validateOrderInput,
} from '../utils/botEngine';

interface TelegramSimulatorProps {
  config: BotConfig;
  services: SmmService[];
  walletBalance: number;
  orders: SimulatedOrder[];
  deposits: SimulatedDeposit[];
  focusedServiceId: number | null;
  onClearFocusedService: () => void;
  onDepositCompleted: (amount: number, orderId: string, utr: string) => void;
  onOrderPlaced: (
    service: SmmService,
    link: string,
    quantity: number,
  ) => { ok: boolean; order?: SimulatedOrder; error?: string };
  onUpdateOrderStatus: (orderId: string, status: SimulatedOrder['status']) => void;
  onUpdateMargin: (margin: number) => void;
}

type SimScreen =
  | { type: 'menu' }
  | { type: 'apps' }
  | { type: 'bestsellers' }
  | { type: 'help'; section: 'main' | 'upi' | 'order' | 'vip' | 'refill' }
  | { type: 'subservices'; platform: SmmService['platform'] }
  | { type: 'services'; platform: SmmService['platform']; category: string }
  | { type: 'service_detail'; service: SmmService }
  | { type: 'order_form'; service: SmmService }
  | { type: 'order_confirmed'; order: SimulatedOrder }
  | { type: 'deposit_menu' }
  | { type: 'deposit_qr'; orderId: string; amount: number; settled?: { utr: string } }
  | { type: 'my_orders' }
  | { type: 'admin_home' }
  | { type: 'admin_queue' };

const PLATFORM_ORDER: Array<{ key: SmmService['platform']; iconSlot: keyof BotConfig['emojis'] }> = [
  { key: 'Telegram', iconSlot: 'bolt' },
  { key: 'Instagram', iconSlot: 'fire' },
  { key: 'YouTube', iconSlot: 'star' },
  { key: 'Facebook', iconSlot: 'cart' },
  { key: 'WhatsApp', iconSlot: 'support' },
  { key: 'TikTok', iconSlot: 'fire' },
];

const PAYMENT_STAGES = [
  'Scanning UPI Gateway...',
  'Checking Bank Settlement...',
  'Verifying Transaction UTR...',
  'Listening for Instant Confirmation...',
];

const BUTTON_STYLES: Record<ButtonStyle, string> = {
  primary: 'bg-[#2563EB] hover:bg-[#1D4ED8] text-white border border-blue-400/30',
  success: 'bg-[#16A34A] hover:bg-[#15803D] text-white border border-emerald-400/30',
  danger: 'bg-[#DC2626] hover:bg-[#B91C1C] text-white border border-rose-400/30',
  default: 'bg-[#22303F] hover:bg-[#2B3C4E] text-slate-100 border border-slate-600/40',
};

function Tg3DEmoji({ slot }: { slot: keyof BotConfig['emojis'] }) {
  return (
    <span className="tg-emoji-3d text-base leading-none select-none" aria-hidden="true">
      {EMOJI_FALLBACKS[slot].fallback}
    </span>
  );
}

function ColoredTgButton({
  label,
  style = 'default',
  iconSlot,
  onClick,
  disabled,
}: {
  label: string;
  style?: ButtonStyle;
  iconSlot?: keyof BotConfig['emojis'];
  onClick: () => void;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className={`flex-1 min-h-[40px] px-3 py-2 rounded-lg text-[13px] font-semibold flex items-center justify-center gap-2 transition-transform active:scale-[0.98] cursor-pointer disabled:opacity-50 whitespace-nowrap truncate ${BUTTON_STYLES[style]}`}
    >
      {iconSlot && <Tg3DEmoji slot={iconSlot} />}
      <span className="truncate">{label}</span>
    </button>
  );
}

function InlineQrSvg({ seed }: { seed: string }) {
  // Deterministic crisp 15x15 QR-style vector graphic for FamGateway UPI preview
  const hash = Array.from(seed).reduce((acc, ch) => acc + ch.charCodeAt(0) * 31, 7);
  const cells: React.ReactElement[] = [];
  const size = 15;

  const isFinder = (r: number, c: number) =>
    (r < 5 && c < 5) || (r < 5 && c >= size - 5) || (r >= size - 5 && c < 5);

  for (let r = 0; r < size; r++) {
    for (let c = 0; c < size; c++) {
      let filled = false;
      if (isFinder(r, c)) {
        const lr = r < 5 ? r : r - (size - 5);
        const lc = c < 5 ? c : c - (size - 5);
        filled =
          lr === 0 || lr === 4 || lc === 0 || lc === 4 || (lr === 2 && lc === 2);
      } else {
        filled = ((r * 17 + c * 29 + hash) % 3) === 0 || ((r * c + hash) % 5 === 0);
      }
      if (filled) {
        cells.push(
          <rect
            key={`${r}-${c}`}
            x={c * 10 + 10}
            y={r * 10 + 10}
            width={10}
            height={10}
            rx={1.5}
            fill="#0F172A"
          />,
        );
      }
    }
  }

  return (
    <svg
      viewBox="0 0 170 170"
      className="w-36 h-36 bg-white rounded-lg p-1.5 mx-auto shadow-sm"
      role="img"
      aria-label={`FamGateway dynamic UPI QR for ${seed}`}
    >
      <rect width="170" height="170" fill="#FFFFFF" rx="6" />
      {cells}
    </svg>
  );
}

export function TelegramSimulator({
  config,
  services,
  walletBalance,
  orders,
  deposits,
  focusedServiceId,
  onClearFocusedService,
  onDepositCompleted,
  onOrderPlaced,
  onUpdateOrderStatus,
  onUpdateMargin,
}: TelegramSimulatorProps) {
  const [screen, setScreen] = useState<SimScreen>({ type: 'menu' });
  const [orderLink, setOrderLink] = useState('https://instagram.com/p/demo_reel');
  const [orderQty, setOrderQty] = useState('1000');
  const [formError, setFormError] = useState<string | null>(null);
  const [customDeposit, setCustomDeposit] = useState('150');
  const [simNotice, setSimNotice] = useState<string | null>(null);
  const [scanTick, setScanTick] = useState(1);
  const [refillRequestedIds, setRefillRequestedIds] = useState<Record<string, boolean>>({});

  React.useEffect(() => {
    if (screen.type !== 'deposit_qr' || screen.settled) return;
    setScanTick(1);
    const id = window.setInterval(() => {
      setScanTick((prev) => (prev % 10) + 1);
    }, 1800);
    return () => window.clearInterval(id);
  }, [screen]);

  React.useEffect(() => {
    if (focusedServiceId !== null) {
      const found = services.find((s) => s.service === focusedServiceId);
      if (found) {
        setOrderQty(String(Math.max(found.min, 1000)));
        setFormError(null);
        setScreen({ type: 'service_detail', service: found });
      }
      onClearFocusedService();
    }
  }, [focusedServiceId, services, onClearFocusedService]);

  const pendingOrders = orders.filter((o) => o.status === 'pending' || o.status === 'processing');

  const handleStartDeposit = (amount: number) => {
    if (!Number.isFinite(amount) || amount < config.minDepositInr) {
      setSimNotice(`Minimum UPI deposit is ₹${config.minDepositInr}`);
      return;
    }
    setSimNotice(null);
    const suffix = Math.random().toString(36).slice(2, 10).toUpperCase();
    const orderId = `fg_${suffix}`;
    setScreen({ type: 'deposit_qr', orderId, amount });
  };

  const handleSimulateUpiPaid = (orderId: string, amount: number) => {
    const utr = `4287${Math.floor(10000000 + Math.random() * 89999999)}`;
    onDepositCompleted(amount, orderId, utr);
    setScreen({ type: 'deposit_qr', orderId, amount, settled: { utr } });
  };

  const handlePlaceOrderSubmit = (e: React.FormEvent, service: SmmService) => {
    e.preventDefault();
    const qty = Number(orderQty);
    const check = validateOrderInput(service, orderLink, qty, walletBalance, config);
    if (!check.valid) {
      setFormError(check.error || 'Please check your link and quantity.');
      return;
    }
    setFormError(null);
    const result = onOrderPlaced(service, orderLink.trim(), qty);
    if (!result.ok || !result.order) {
      setFormError(result.error || 'Could not place order.');
      return;
    }
    setScreen({ type: 'order_confirmed', order: result.order });
  };

  const renderQuotedBubble = (
    iconSlot: keyof BotConfig['emojis'],
    title: string,
    children: React.ReactNode,
    footer?: string,
  ) => (
    <div className="bg-[#182533] text-slate-100 rounded-2xl rounded-tl-md p-3.5 shadow-sm border border-slate-700/60 space-y-2.5">
      <div className="flex items-center gap-2 text-sm font-semibold text-white">
        <Tg3DEmoji slot={iconSlot} />
        <span>{title}</span>
      </div>

      {/* Authentic Telegram Premium Blockquote Container */}
      <div className="relative bg-[#1E3144]/90 rounded-lg px-3 py-2.5 border border-sky-400/25 text-[13px] leading-relaxed text-slate-100 space-y-1.5">
        <span
          className="absolute top-1.5 right-2.5 text-sky-400/50 text-xs font-serif select-none"
          aria-hidden="true"
        >
          ❞
        </span>
        {children}
      </div>

      {footer && (
        <div className="bg-[#152230] rounded-lg px-3 py-2 border border-slate-700/50 text-[11px] text-slate-300">
          {footer}
        </div>
      )}

      <div className="flex justify-end text-[10px] text-slate-400 font-mono tabular-nums">
        HTML · &lt;blockquote&gt; · Bot API 9.4
      </div>
    </div>
  );

  return (
    <div className="bg-[#0E1621] rounded-2xl border border-slate-800 overflow-hidden shadow-lg flex flex-col max-w-[430px] w-full mx-auto">
      {/* Telegram Chat Header */}
      <div className="bg-[#17212B] px-4 py-3 border-b border-slate-800 flex items-center justify-between gap-3">
        <div className="flex items-center gap-3 min-w-0">
          <div className="w-10 h-10 rounded-full bg-gradient-to-br from-blue-600 to-sky-500 flex items-center justify-center text-white font-bold text-base shrink-0">
            <Tg3DEmoji slot="crown" />
          </div>
          <div className="min-w-0">
            <div className="text-sm font-semibold text-white truncate flex items-center gap-1.5">
              <span className="truncate">{config.botName}</span>
              <ShieldCheck className="w-3.5 h-3.5 text-sky-400 shrink-0" aria-hidden="true" />
            </div>
            <div className="text-xs text-slate-400 truncate">
              @{config.botUsername} · bot
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={() => {
            setFormError(null);
            setSimNotice(null);
            setScreen({ type: 'menu' });
          }}
          aria-label="Reset Telegram Simulator to Main Menu"
          className="px-2.5 py-1.5 rounded-lg bg-[#22303F] hover:bg-[#2B3C4E] text-slate-200 text-xs font-medium flex items-center gap-1.5 transition-colors cursor-pointer shrink-0 whitespace-nowrap"
        >
          <RotateCcw className="w-3.5 h-3.5" aria-hidden="true" />
          <span>/start</span>
        </button>
      </div>

      {/* Interactive Chat Viewport */}
      <div className="p-4 space-y-3 min-h-[540px] max-h-[640px] overflow-y-auto bg-[radial-gradient(circle_at_top_right,rgba(37,99,235,0.12),transparent_48%)]">
        {simNotice && (
          <div
            role="alert"
            className="bg-rose-950/80 border border-rose-500/40 text-rose-200 text-xs px-3 py-2 rounded-lg"
          >
            {simNotice}
          </div>
        )}

        {/* SCREEN: MAIN MENU */}
        {screen.type === 'menu' && (
          <>
            {renderQuotedBubble(
              'crown',
              `${config.botName} · Premium SMM Hub`,
              <>
                <p>
                  Welcome, <strong className="text-white">Aarav Sharma</strong>!
                </p>
                <div className="flex items-center justify-between pt-1">
                  <span className="text-slate-300 flex items-center gap-1.5">
                    <Tg3DEmoji slot="wallet" /> Wallet Balance
                  </span>
                  <span
                    data-testid="sim-wallet-balance"
                    className="font-mono tabular-nums font-semibold text-emerald-300"
                  >
                    {formatCoins(walletBalance, config.coinName)}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-300 flex items-center gap-1.5">
                    <Tg3DEmoji slot="star" /> Live Rate
                  </span>
                  <span className="font-mono tabular-nums text-amber-300 font-semibold">
                    ₹100 = {formatCoins(inrToCoins(100, config.coinsPerInr), config.coinName)}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-300 flex items-center gap-1.5">
                    <Tg3DEmoji slot="fire" /> Live Services
                  </span>
                  <span className="font-mono tabular-nums text-white">
                    {services.length} synced
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-300 flex items-center gap-1.5">
                    <Tg3DEmoji slot="clock" /> Delivery Window
                  </span>
                  <span className="font-mono text-sky-300">{config.waitingPeriodText}</span>
                </div>
                <p className="pt-1 text-slate-300 text-xs">
                  Zero-fee instant UPI {config.coinName} deposits powered by FamGateway.
                </p>
              </>,
              `Active Margin: +${config.marginPercent}% · DM /update Ready · @${config.supportUsername}`,
            )}

            <div className="space-y-2">
              <div className="flex gap-2">
                <ColoredTgButton
                  label="Order Services"
                  style="primary"
                  iconSlot="cart"
                  onClick={() => setScreen({ type: 'apps' })}
                />
                <ColoredTgButton
                  label="Best Sellers"
                  style="success"
                  iconSlot="fire"
                  onClick={() => setScreen({ type: 'bestsellers' })}
                />
              </div>
              <div className="flex gap-2">
                <ColoredTgButton
                  label={`Add ${config.coinName} (UPI)`}
                  style="success"
                  iconSlot="wallet"
                  onClick={() => setScreen({ type: 'deposit_menu' })}
                />
                <ColoredTgButton
                  label={`My Orders (${orders.length})`}
                  style="primary"
                  iconSlot="clock"
                  onClick={() => setScreen({ type: 'my_orders' })}
                />
              </div>
              <div className="flex gap-2">
                <ColoredTgButton
                  label="Help & Guide"
                  style="primary"
                  iconSlot="star"
                  onClick={() => setScreen({ type: 'help', section: 'main' })}
                />
                <ColoredTgButton
                  label="Admin Panel"
                  style="danger"
                  iconSlot="admin"
                  onClick={() => setScreen({ type: 'admin_home' })}
                />
              </div>
            </div>
          </>
        )}

        {/* SCREEN: BEST SELLERS */}
        {screen.type === 'bestsellers' && (() => {
          const topPackages = services.slice(0, 5);
          return (
            <>
              {renderQuotedBubble(
                'fire',
                'Top Best-Selling Packages',
                <div className="space-y-2">
                  {topPackages.map((svc) => {
                    const price = calculateSellingRate(
                      svc.providerRate,
                      config.marginPercent,
                      config.currencyMultiplier,
                      config.coinsPerInr,
                    );
                    return (
                      <div key={svc.service} className="border-b border-slate-700/50 pb-1.5 last:border-0 last:pb-0">
                        <div className="font-semibold text-white text-xs">
                          #{svc.service} · {svc.name}
                        </div>
                        <div className="text-xs text-emerald-300 font-mono tabular-nums">
                          {formatCoins(price.sellingRateCoins, config.coinName)} / 1,000 {svc.refill ? '· Refill' : ''}
                        </div>
                      </div>
                    );
                  })}
                </div>,
                'Admin can pin or unpin any Service ID in Orders & Catalog -> Pin / Hide Services.',
              )}
              <div className="space-y-1.5">
                {topPackages.map((svc) => {
                  const price = calculateSellingRate(
                    svc.providerRate,
                    config.marginPercent,
                    config.currencyMultiplier,
                    config.coinsPerInr,
                  );
                  return (
                    <div key={svc.service} className="flex">
                      <ColoredTgButton
                        label={`#${svc.service} · ${formatCoins(price.sellingRateCoins, config.coinName)}/1K · ${svc.platform}`}
                        style="success"
                        iconSlot="fire"
                        onClick={() => {
                          setOrderQty(String(Math.max(svc.min, 1000)));
                          setFormError(null);
                          setScreen({ type: 'service_detail', service: svc });
                        }}
                      />
                    </div>
                  );
                })}
                <div className="flex gap-2 pt-1">
                  <ColoredTgButton
                    label="All Social Apps"
                    style="primary"
                    iconSlot="cart"
                    onClick={() => setScreen({ type: 'apps' })}
                  />
                  <ColoredTgButton
                    label="Main Menu"
                    style="danger"
                    iconSlot="cross"
                    onClick={() => setScreen({ type: 'menu' })}
                  />
                </div>
              </div>
            </>
          );
        })()}

        {/* SCREEN: PREMIUM QUOTED HELP & GUIDE */}
        {screen.type === 'help' && (
          <>
            {screen.section === 'main' &&
              renderQuotedBubble(
                'star',
                `${config.botName} · Help & Quick Guide`,
                <div className="space-y-1.5 text-xs">
                  <p>
                    <Tg3DEmoji slot="crown" /> Welcome to the official{' '}
                    <strong className="text-white">{config.botName}</strong> knowledge center!
                  </p>
                  <p>
                    <Tg3DEmoji slot="wallet" /> <strong className="text-white">Live Rate:</strong> ₹100 = {formatCoins(inrToCoins(100, config.coinsPerInr), config.coinName)} (0% UPI fee).
                  </p>
                  <p>
                    <Tg3DEmoji slot="star" /> <strong className="text-white">Refer &amp; VIP:</strong> Earn +{config.referralCoins} {config.coinName}/ref + unlock automatic VIP discounts forever.
                  </p>
                  <p>
                    <Tg3DEmoji slot="support" /> <strong className="text-white">Official Desk:</strong> @{config.supportUsername}
                  </p>
                </div>,
                'Tap any guide topic below for step-by-step instructions:',
              )}

            {screen.section === 'upi' &&
              renderQuotedBubble(
                'wallet',
                `Guide: Buy ${config.coinName} via Zero-Fee UPI`,
                <div className="space-y-1.5 text-xs">
                  <p><Tg3DEmoji slot="star" /> <strong className="text-white">Live Rate:</strong> ₹100 = {formatCoins(inrToCoins(100, config.coinsPerInr), config.coinName)}.</p>
                  <p><Tg3DEmoji slot="bolt" /> <strong className="text-white">Step 1:</strong> Tap Add {config.coinName} (UPI) &amp; pick any pack or custom ₹ amount (Min ₹{config.minDepositInr}).</p>
                  <p><Tg3DEmoji slot="fire" /> <strong className="text-white">Step 2:</strong> Scan the QR in GPay, PhonePe, Paytm or tap the green Checkout button.</p>
                  <p><Tg3DEmoji slot="check" /> <strong className="text-white">Step 3:</strong> Receive instant {config.coinName} + official PNG Receipt &amp; A4 PDF Invoice.</p>
                </div>,
              )}

            {screen.section === 'order' &&
              renderQuotedBubble(
                'cart',
                'Guide: How to Place & Re-Order',
                <div className="space-y-1.5 text-xs">
                  <p><Tg3DEmoji slot="star" /> <strong className="text-white">Step 1:</strong> Open Order Services or Best Sellers and choose your platform package.</p>
                  <p><Tg3DEmoji slot="bolt" /> <strong className="text-white">Step 2:</strong> Send the public post/channel link or @username and desired quantity.</p>
                  <p><Tg3DEmoji slot="clock" /> <strong className="text-white">Fulfillment:</strong> Delivered manually within <strong className="text-sky-300">{config.waitingPeriodText}</strong> with instant alerts.</p>
                  <p><Tg3DEmoji slot="fire" /> <strong className="text-white">1-Tap Re-Order:</strong> Inside My Orders, tap Re-Order to repeat any past order in 2 seconds!</p>
                </div>,
              )}

            {screen.section === 'vip' &&
              renderQuotedBubble(
                'crown',
                'Guide: Refer & Earn + VIP Auto-Discounts',
                <div className="space-y-1.5 text-xs">
                  <p><Tg3DEmoji slot="star" /> <strong className="text-white">Per-Referral Reward:</strong> Earn Admin-editable <strong className="text-emerald-300">+{config.referralCoins} {config.coinName}</strong> per verified friend.</p>
                  <p><Tg3DEmoji slot="crown" /> <strong className="text-white">VIP Referral Limit:</strong> Cross the Admin-set referral limit (e.g. 10 refs) to unlock automatic <strong className="text-emerald-300">-5% OFF</strong> every order!</p>
                  <p><Tg3DEmoji slot="wallet" /> <strong className="text-white">Reseller Deposit Tier:</strong> Reach ₹1,000 total UPI deposits to unlock <strong className="text-emerald-300">-8% OFF</strong> forever!</p>
                </div>,
                'All thresholds, referral coins, and discount percentages are live-editable in Admin -> Economy & Promos.',
              )}

            {screen.section === 'refill' &&
              renderQuotedBubble(
                'check',
                'Guide: Refill & Refund Policy',
                <div className="space-y-1.5 text-xs">
                  <p><Tg3DEmoji slot="bolt" /> <strong className="text-white">1-Tap Refill:</strong> On any completed refill-eligible order inside My Orders, tap Refill to alert our team immediately.</p>
                  <p><Tg3DEmoji slot="wallet" /> <strong className="text-white">Instant {config.coinName} Refund:</strong> Unfulfillable orders refund 100% of deducted {config.coinName} right back to your wallet.</p>
                  <p><Tg3DEmoji slot="support" /> <strong className="text-white">Escalation:</strong> Reach @{config.supportUsername} anytime.</p>
                </div>,
              )}

            <div className="space-y-2">
              <div className="flex gap-2">
                <ColoredTgButton
                  label="How to Add Funds"
                  style={screen.section === 'upi' ? 'success' : 'primary'}
                  iconSlot="wallet"
                  onClick={() => setScreen({ type: 'help', section: 'upi' })}
                />
                <ColoredTgButton
                  label="How to Order"
                  style={screen.section === 'order' ? 'success' : 'primary'}
                  iconSlot="cart"
                  onClick={() => setScreen({ type: 'help', section: 'order' })}
                />
              </div>
              <div className="flex gap-2">
                <ColoredTgButton
                  label="Refer & VIP"
                  style={screen.section === 'vip' ? 'success' : 'primary'}
                  iconSlot="crown"
                  onClick={() => setScreen({ type: 'help', section: 'vip' })}
                />
                <ColoredTgButton
                  label="Refill Policy"
                  style={screen.section === 'refill' ? 'success' : 'primary'}
                  iconSlot="check"
                  onClick={() => setScreen({ type: 'help', section: 'refill' })}
                />
              </div>
              <div className="flex">
                <ColoredTgButton
                  label="Main Menu"
                  style="danger"
                  iconSlot="cross"
                  onClick={() => setScreen({ type: 'menu' })}
                />
              </div>
            </div>
          </>
        )}

        {/* SCREEN: APP-FIRST SOCIAL PLATFORM SELECTOR */}
        {screen.type === 'apps' && (
          <>
            {renderQuotedBubble(
              'cart',
              'Choose Social App',
              <>
                <p className="text-slate-200">
                  Pick a platform below to browse its sub-services (Members, Post Views, Reactions, Followers, Likes).
                </p>
                <p className="text-xs text-slate-400">
                  Live <span className="font-mono text-sky-300">+{config.marginPercent}%</span> admin margin · Manual fulfillment ({config.waitingPeriodText})
                </p>
              </>,
            )}
            <div className="grid grid-cols-2 gap-2">
              {PLATFORM_ORDER.map(({ key, iconSlot }) => {
                const count = services.filter((s) => s.platform === key).length;
                if (count === 0) return null;
                return (
                  <ColoredTgButton
                    key={key}
                    label={`${key} (${count})`}
                    style="primary"
                    iconSlot={iconSlot}
                    onClick={() => setScreen({ type: 'subservices', platform: key })}
                  />
                );
              })}
            </div>
            <div className="flex pt-1">
              <ColoredTgButton
                label="Main Menu"
                style="danger"
                iconSlot="cross"
                onClick={() => setScreen({ type: 'menu' })}
              />
            </div>
          </>
        )}

        {/* SCREEN: SUB-SERVICES INSIDE CHOSEN APP */}
        {screen.type === 'subservices' && (() => {
          const appCategories = Array.from(
            new Set(services.filter((s) => s.platform === screen.platform).map((s) => s.category)),
          );
          return (
            <>
              {renderQuotedBubble(
                'bolt',
                `${screen.platform} Services`,
                <p className="text-slate-200">
                  Select which <strong className="text-white">{screen.platform}</strong> service type you want to order:
                </p>,
              )}
              <div className="space-y-1.5">
                {appCategories.map((cat) => {
                  const cnt = services.filter(
                    (s) => s.platform === screen.platform && s.category === cat,
                  ).length;
                  return (
                    <div key={cat} className="flex">
                      <ColoredTgButton
                        label={`${cat} (${cnt})`}
                        style="primary"
                        iconSlot="star"
                        onClick={() =>
                          setScreen({ type: 'services', platform: screen.platform, category: cat })
                        }
                      />
                    </div>
                  );
                })}
                <div className="flex gap-2 pt-1">
                  <ColoredTgButton
                    label="All Apps"
                    style="primary"
                    iconSlot="cart"
                    onClick={() => setScreen({ type: 'apps' })}
                  />
                  <ColoredTgButton
                    label="Main Menu"
                    style="danger"
                    iconSlot="cross"
                    onClick={() => setScreen({ type: 'menu' })}
                  />
                </div>
              </div>
            </>
          );
        })()}

        {/* SCREEN: PACKAGES IN SUB-SERVICE */}
        {screen.type === 'services' && (
          <>
            {renderQuotedBubble(
              'fire',
              `${screen.platform} → ${screen.category}`,
              <div className="space-y-2">
                {services
                  .filter((s) => s.platform === screen.platform && s.category === screen.category)
                  .map((svc) => {
                    const price = calculateSellingRate(
                      svc.providerRate,
                      config.marginPercent,
                      config.currencyMultiplier,
                      config.coinsPerInr,
                    );
                    return (
                      <div key={svc.service} className="border-b border-slate-700/50 pb-2 last:border-0 last:pb-0">
                        <div className="font-semibold text-white text-xs">
                          #{svc.service} · {svc.name}
                        </div>
                        <div className="text-xs text-emerald-300 font-mono tabular-nums mt-0.5">
                          {formatCoins(price.sellingRateCoins, config.coinName)} / 1,000 · Min {svc.min.toLocaleString('en-IN')}
                        </div>
                      </div>
                    );
                  })}
              </div>,
            )}
            <div className="space-y-1.5">
              {services
                .filter((s) => s.platform === screen.platform && s.category === screen.category)
                .map((svc) => {
                  const price = calculateSellingRate(
                    svc.providerRate,
                    config.marginPercent,
                    config.currencyMultiplier,
                    config.coinsPerInr,
                  );
                  return (
                    <div key={svc.service} className="flex">
                      <ColoredTgButton
                        label={`#${svc.service} · ${formatCoins(price.sellingRateCoins, config.coinName)}/1K`}
                        style="success"
                        iconSlot="bolt"
                        onClick={() => {
                          setOrderQty(String(Math.max(svc.min, 1000)));
                          setFormError(null);
                          setScreen({ type: 'service_detail', service: svc });
                        }}
                      />
                    </div>
                  );
                })}
              <div className="flex gap-2 pt-1">
                <ColoredTgButton
                  label={`${screen.platform} Menu`}
                  style="primary"
                  iconSlot="bolt"
                  onClick={() => setScreen({ type: 'subservices', platform: screen.platform })}
                />
                <ColoredTgButton
                  label="Main Menu"
                  style="danger"
                  iconSlot="cross"
                  onClick={() => setScreen({ type: 'menu' })}
                />
              </div>
            </div>
          </>
        )}

        {/* SCREEN: SERVICE DETAIL */}
        {screen.type === 'service_detail' && (() => {
          const svc = screen.service;
          const price = calculateSellingRate(
            svc.providerRate,
            config.marginPercent,
            config.currencyMultiplier,
            config.coinsPerInr,
          );
          return (
            <>
              {renderQuotedBubble(
                'star',
                `Service #${svc.service}`,
                <>
                  <p className="font-semibold text-white">{svc.name}</p>
                  <div className="grid grid-cols-2 gap-1.5 pt-1 text-xs font-mono tabular-nums">
                    <div>
                      <span className="text-slate-400">Rate / 1K: </span>
                      <span className="text-emerald-300">
                        {formatCoins(price.sellingRateCoins, config.coinName)}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate-400">Refill: </span>
                      <span className="text-white">{svc.refill ? 'Yes' : 'No'}</span>
                    </div>
                    <div>
                      <span className="text-slate-400">Min: </span>
                      <span className="text-white">{svc.min.toLocaleString('en-IN')}</span>
                    </div>
                    <div>
                      <span className="text-slate-400">Max: </span>
                      <span className="text-white">{svc.max.toLocaleString('en-IN')}</span>
                    </div>
                  </div>
                  <p className="text-xs text-sky-300 pt-1">
                    Waiting Period: {config.waitingPeriodText}
                  </p>
                  <p className="text-xs text-slate-300">{svc.description}</p>
                </>,
              )}
              <div className="space-y-2">
                <div className="flex">
                  <ColoredTgButton
                    label="Place Order"
                    style="success"
                    iconSlot="check"
                    onClick={() => {
                      setFormError(null);
                      setScreen({ type: 'order_form', service: svc });
                    }}
                  />
                </div>
                <div className="flex gap-2">
                  <ColoredTgButton
                    label="Back"
                    style="primary"
                    iconSlot="cart"
                    onClick={() =>
                      setScreen({ type: 'services', platform: svc.platform, category: svc.category })
                    }
                  />
                  <ColoredTgButton
                    label="Menu"
                    style="danger"
                    iconSlot="cross"
                    onClick={() => setScreen({ type: 'menu' })}
                  />
                </div>
              </div>
            </>
          );
        })()}

        {/* SCREEN: ORDER FORM */}
        {screen.type === 'order_form' && (() => {
          const svc = screen.service;
          const qtyNum = Number(orderQty) || 0;
          const total = calculateOrderTotal(
            svc.providerRate,
            config.marginPercent,
            qtyNum,
            config.currencyMultiplier,
            config.coinsPerInr,
          );
          return (
            <>
              {renderQuotedBubble(
                'cart',
                `Order #${svc.service}`,
                <>
                  <p className="text-xs text-slate-200">{svc.name}</p>
                  <div className="flex justify-between text-xs font-mono tabular-nums pt-1">
                    <span className="text-slate-400">Payable Total</span>
                    <span className="text-emerald-300 font-semibold">
                      {formatCoins(total.chargedCoins, config.coinName)}
                    </span>
                  </div>
                  <div className="flex justify-between text-xs font-mono tabular-nums">
                    <span className="text-slate-400">Your Wallet</span>
                    <span className="text-white">{formatCoins(walletBalance, config.coinName)}</span>
                  </div>
                </>,
              )}

              <form
                onSubmit={(e) => handlePlaceOrderSubmit(e, svc)}
                className="bg-[#17212B] border border-slate-700/70 rounded-xl p-3 space-y-2.5"
              >
                <div>
                  <label
                    htmlFor="sim-order-link"
                    className="block text-[11px] font-medium text-slate-300 mb-1"
                  >
                    Target Link or @username
                  </label>
                  <input
                    id="sim-order-link"
                    type="text"
                    value={orderLink}
                    onChange={(e) => setOrderLink(e.target.value)}
                    placeholder="https://instagram.com/p/..."
                    className="w-full px-3 py-2 rounded-lg bg-[#0E1621] border border-slate-700 text-xs text-white focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div>
                  <label
                    htmlFor="sim-order-qty"
                    className="block text-[11px] font-medium text-slate-300 mb-1"
                  >
                    Quantity ({svc.min.toLocaleString('en-IN')} – {svc.max.toLocaleString('en-IN')})
                  </label>
                  <input
                    id="sim-order-qty"
                    type="number"
                    value={orderQty}
                    onChange={(e) => setOrderQty(e.target.value)}
                    className="w-full px-3 py-2 rounded-lg bg-[#0E1621] border border-slate-700 text-xs text-white font-mono tabular-nums focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                {formError && (
                  <div
                    role="alert"
                    className="text-xs text-rose-300 bg-rose-950/60 border border-rose-500/40 rounded-lg px-2.5 py-2"
                  >
                    {formError}
                  </div>
                )}

                <div className="flex gap-2 pt-1">
                  <button
                    type="submit"
                    className="flex-1 min-h-[40px] px-3 py-2 rounded-lg bg-[#16A34A] hover:bg-[#15803D] text-white text-xs font-semibold flex items-center justify-center gap-1.5 cursor-pointer"
                  >
                    <Send className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>Confirm &amp; Pay {formatCoins(total.chargedCoins, config.coinName)}</span>
                  </button>
                  <ColoredTgButton
                    label="Cancel"
                    style="danger"
                    iconSlot="cross"
                    onClick={() => setScreen({ type: 'service_detail', service: svc })}
                  />
                </div>
              </form>
            </>
          );
        })()}

        {/* SCREEN: ORDER CONFIRMED (4-5 HOUR WAITING PERIOD) */}
        {screen.type === 'order_confirmed' && (
          <>
            {renderQuotedBubble(
              'clock',
              `Order Confirmed · ${screen.order.id}`,
              <>
                <p className="font-semibold text-white">{screen.order.serviceName}</p>
                <div className="text-xs font-mono tabular-nums space-y-1 pt-1">
                  <div>
                    <span className="text-slate-400">Quantity: </span>
                    <span className="text-white">{screen.order.quantity.toLocaleString('en-IN')}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Deducted: </span>
                    <span className="text-emerald-300">{formatCoins(screen.order.chargedCoins, config.coinName)}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Remaining Balance: </span>
                    <span className="text-white">{formatCoins(walletBalance, config.coinName)}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Waiting Period: </span>
                    <span className="text-amber-300 font-semibold">{screen.order.waitingPeriod}</span>
                  </div>
                </div>
                <p className="text-xs text-slate-300 pt-1">
                  Your order has been sent to the Admin fulfillment queue (no auto-API execution).
                  You will be notified once completed.
                </p>
              </>,
            )}
            <div className="flex gap-2">
              <ColoredTgButton
                label="My Orders"
                style="primary"
                iconSlot="clock"
                onClick={() => setScreen({ type: 'my_orders' })}
              />
              <ColoredTgButton
                label="Main Menu"
                style="success"
                iconSlot="crown"
                onClick={() => setScreen({ type: 'menu' })}
              />
            </div>
          </>
        )}

        {/* SCREEN: FAMGATEWAY DEPOSIT PACK LIST */}
        {screen.type === 'deposit_menu' && (
          <>
            {renderQuotedBubble(
              'wallet',
              `Buy ${config.coinName} — Zero-Fee UPI`,
              <>
                <div className="flex justify-between text-xs font-mono tabular-nums">
                  <span className="text-slate-300">Current Balance</span>
                  <span className="text-emerald-300 font-semibold">
                    {formatCoins(walletBalance, config.coinName)}
                  </span>
                </div>
                <div className="flex justify-between text-xs font-mono tabular-nums">
                  <span className="text-slate-300">Live Rate</span>
                  <span className="text-amber-300 font-semibold">
                    ₹100 = {formatCoins(inrToCoins(100, config.coinsPerInr), config.coinName)}
                  </span>
                </div>
                <p className="text-xs text-slate-200 pt-1">
                  0% UPI Fee · Instant {config.coinName} credit + Official PNG &amp; PDF Invoice.
                </p>
              </>,
            )}
            <div className="space-y-1.5" data-testid="sim-deposit-packs">
              {config.quickDepositAmounts.map((amt) => (
                <div key={amt} className="flex">
                  <ColoredTgButton
                    label={`₹${amt}  →  ${formatCoins(inrToCoins(amt, config.coinsPerInr), config.coinName)}`}
                    style="success"
                    iconSlot="wallet"
                    onClick={() => handleStartDeposit(amt)}
                  />
                </div>
              ))}
            </div>
            <div className="bg-[#17212B] p-2.5 rounded-xl border border-slate-700/60 space-y-1.5">
              <div className="flex gap-2">
                <label htmlFor="sim-custom-deposit" className="sr-only">
                  Custom Deposit Amount in INR
                </label>
                <input
                  id="sim-custom-deposit"
                  type="number"
                  min={config.minDepositInr}
                  value={customDeposit}
                  onChange={(e) => setCustomDeposit(e.target.value)}
                  className="flex-1 px-3 py-1.5 rounded-lg bg-[#0E1621] border border-slate-700 text-xs text-white font-mono tabular-nums"
                  placeholder="Custom ₹"
                />
                <button
                  type="button"
                  onClick={() => handleStartDeposit(Number(customDeposit))}
                  className="px-3 py-1.5 rounded-lg bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-xs font-semibold cursor-pointer whitespace-nowrap"
                >
                  Generate QR
                </button>
              </div>
              <div className="text-[11px] font-mono text-emerald-300 tabular-nums px-1">
                Custom Preview: ₹{Number(customDeposit) || 0} → +{formatCoins(inrToCoins(Number(customDeposit) || 0, config.coinsPerInr), config.coinName)}
              </div>
            </div>
            <div className="flex">
              <ColoredTgButton
                label="Main Menu"
                style="danger"
                iconSlot="cross"
                onClick={() => setScreen({ type: 'menu' })}
              />
            </div>
          </>
        )}

        {/* SCREEN: FAMGATEWAY DYNAMIC QR + LIVE PROGRESS BAR + VERIFIED PNG/PDF RECEIPT */}
        {screen.type === 'deposit_qr' && (() => {
          const animBar = '▰'.repeat(scanTick) + '▱'.repeat(10 - scanTick);
          const stageTxt = PAYMENT_STAGES[(scanTick - 1) % PAYMENT_STAGES.length];
          const expectedCoins = inrToCoins(screen.amount, config.coinsPerInr);
          return (
            <>
              {!screen.settled ? (
                <>
                  <div className="bg-[#182533] text-slate-100 rounded-2xl rounded-tl-md p-3.5 border border-slate-700/60 space-y-3">
                    <InlineQrSvg seed={screen.orderId} />
                    <div className="flex items-center gap-2 text-sm font-semibold text-white">
                      <Tg3DEmoji slot="wallet" />
                      <span>Scan &amp; Pay {formatInr(screen.amount)} (0% Fee)</span>
                    </div>
                    <div className="bg-[#1E3144]/90 rounded-lg px-3 py-2.5 border border-sky-400/25 text-xs space-y-1 font-mono tabular-nums">
                      <div>
                        <span className="text-slate-400">You Receive: </span>
                        <span className="text-emerald-300 font-semibold">
                          +{formatCoins(expectedCoins, config.coinName)}
                        </span>
                      </div>
                      <div>
                        <span className="text-slate-400">Order ID: </span>
                        <span className="text-white">{screen.orderId}</span>
                      </div>
                      <div className="text-slate-300 font-sans pt-0.5">
                        Scan QR in GPay, PhonePe, Paytm or tap Pay Now below.
                      </div>
                    </div>
                  </div>

                  {/* Live Payment Detection Progress Bar Message */}
                  <div
                    data-testid="sim-upi-progress"
                    className="bg-[#182533] text-slate-100 rounded-2xl rounded-tl-md p-3 border border-sky-500/35 space-y-1.5"
                  >
                    <div className="flex items-center gap-2 text-xs font-semibold text-sky-300">
                      <Tg3DEmoji slot="clock" />
                      <span>Live Payment Detection Active</span>
                    </div>
                    <div className="bg-[#1E3144]/90 rounded-lg px-3 py-2 border border-sky-400/25 text-xs space-y-1">
                      <div className="font-mono text-emerald-300 tracking-wider">
                        {animBar} <span className="text-white font-sans font-semibold">{stageTxt}</span>
                      </div>
                      <div className="text-[11px] text-slate-400 font-mono tabular-nums">
                        Order {screen.orderId} · Time Left: 9m {String(60 - scanTick * 3).padStart(2, '0')}s
                      </div>
                    </div>
                  </div>

                  <div className="space-y-2">
                    <div className="flex">
                      <ColoredTgButton
                        label="Simulate UPI Payment Paid"
                        style="success"
                        iconSlot="check"
                        onClick={() => handleSimulateUpiPaid(screen.orderId, screen.amount)}
                      />
                    </div>
                    <div className="flex gap-2">
                      <a
                        href={`https://famgateway.in/pay.php?order_id=${screen.orderId}`}
                        target="_blank"
                        rel="noreferrer"
                        className="flex-1 min-h-[40px] px-3 py-2 rounded-lg bg-[#2563EB] hover:bg-[#1D4ED8] text-white text-xs font-semibold flex items-center justify-center gap-1.5 whitespace-nowrap"
                      >
                        <ExternalLink className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>Pay {formatInr(screen.amount)} Now</span>
                      </a>
                      <ColoredTgButton
                        label="Cancel"
                        style="danger"
                        iconSlot="cross"
                        onClick={() => setScreen({ type: 'deposit_menu' })}
                      />
                    </div>
                  </div>
                </>
              ) : (
                <>
                  {/* Official Dark-Navy Verified PNG Receipt + PDF Invoice Card */}
                  <div
                    data-testid="sim-upi-receipt"
                    className="bg-[#0B0F19] rounded-2xl border-2 border-blue-600/80 overflow-hidden shadow-md"
                  >
                    <div className="bg-[#1E3A8A] px-3.5 py-2.5">
                      <div className="text-xs font-bold text-white tracking-wide uppercase">
                        FAMGATEWAY × {config.botName}
                      </div>
                      <div className="text-[10px] text-blue-200 font-mono">
                        OFFICIAL VERIFIED UPI PAYMENT RECEIPT (PNG / PDF)
                      </div>
                    </div>
                    <div className="p-3.5 space-y-2.5">
                      <div className="bg-[#064E3B] border border-emerald-500/70 rounded-lg px-3 py-2 flex items-center justify-between gap-2">
                        <div>
                          <div className="text-[10px] font-semibold text-emerald-300">
                            VERIFIED &amp; CREDITED (PAID {formatInr(screen.amount)})
                          </div>
                          <div className="text-base font-bold text-white font-mono tabular-nums">
                            +{formatCoins(expectedCoins, config.coinName)}
                          </div>
                        </div>
                        <div className="text-right font-mono text-xs tabular-nums">
                          <div className="text-[10px] text-emerald-200">Updated Wallet</div>
                          <div className="text-emerald-300 font-semibold">
                            {formatCoins(walletBalance, config.coinName)}
                          </div>
                        </div>
                      </div>
                      <div className="text-[11px] font-mono tabular-nums space-y-1 text-slate-300">
                        <div className="flex justify-between border-b border-slate-800 pb-1">
                          <span className="text-slate-400">Receipt ID</span>
                          <span className="text-white">{screen.orderId}</span>
                        </div>
                        <div className="flex justify-between border-b border-slate-800 pb-1">
                          <span className="text-slate-400">Bank UTR</span>
                          <span className="text-white">{screen.settled.utr}</span>
                        </div>
                        <div className="flex justify-between">
                          <span className="text-slate-400">PDF Invoice</span>
                          <span className="text-sky-300">Invoice_{screen.orderId}.pdf</span>
                        </div>
                      </div>
                    </div>
                  </div>
                  <div className="flex gap-2">
                    <ColoredTgButton
                      label="Order Services"
                      style="primary"
                      iconSlot="cart"
                      onClick={() => setScreen({ type: 'apps' })}
                    />
                    <ColoredTgButton
                      label="Main Menu"
                      style="success"
                      iconSlot="crown"
                      onClick={() => setScreen({ type: 'menu' })}
                    />
                  </div>
                </>
              )}
            </>
          );
        })()}

        {/* SCREEN: MY ORDERS (WITH 1-TAP RE-ORDER & REFILL) */}
        {screen.type === 'my_orders' && (
          <>
            {renderQuotedBubble(
              'clock',
              `Your Orders (${orders.length})`,
              orders.length === 0 ? (
                <p className="text-xs text-slate-300">No orders placed yet.</p>
              ) : (
                <div className="space-y-2.5">
                  {orders.slice(0, 6).map((o) => {
                    const matchedSvc = services.find((s) => s.service === o.serviceId) || services[0];
                    const refillQueued = Boolean(refillRequestedIds[o.id]);
                    return (
                      <div key={o.id} className="border-b border-slate-700/50 pb-2.5 last:border-0 last:pb-0 text-xs space-y-1.5">
                        <div className="flex items-center justify-between font-mono">
                          <span className="font-semibold text-white">{o.id}</span>
                          <span
                            className={
                              o.status === 'completed'
                                ? 'text-emerald-300'
                                : o.status === 'refunded'
                                  ? 'text-rose-300'
                                  : 'text-amber-300'
                            }
                          >
                            {o.status === 'pending'
                              ? `Waiting (${o.waitingPeriod})`
                              : refillQueued
                                ? 'COMPLETED · REFILL QUEUED'
                                : o.status.toUpperCase()}
                          </span>
                        </div>
                        <div className="text-slate-300 truncate">{o.serviceName}</div>
                        <div className="text-slate-400 font-mono tabular-nums">
                          Qty {o.quantity.toLocaleString('en-IN')} · {formatCoins(o.chargedCoins, config.coinName)}
                        </div>
                        <div className="flex gap-1.5 pt-0.5">
                          {matchedSvc && (
                            <button
                              type="button"
                              onClick={() => {
                                setOrderLink(o.link);
                                setOrderQty(String(o.quantity));
                                setFormError(null);
                                setScreen({ type: 'order_form', service: matchedSvc });
                              }}
                              className="px-2.5 py-1 rounded bg-emerald-600/90 hover:bg-emerald-500 text-white text-[11px] font-semibold cursor-pointer"
                            >
                              Re-Order #{o.id}
                            </button>
                          )}
                          {o.status === 'completed' && !refillQueued && (
                            <button
                              type="button"
                              onClick={() => {
                                setRefillRequestedIds((prev) => ({ ...prev, [o.id]: true }));
                                setSimNotice(`Refill request sent to Admin team for #${o.id}!`);
                              }}
                              className="px-2.5 py-1 rounded bg-blue-600/90 hover:bg-blue-500 text-white text-[11px] font-semibold cursor-pointer"
                            >
                              Request Refill
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              ),
              'Tap Re-Order to repeat any past order with link pre-filled, or Request Refill on completed orders.',
            )}
            <div className="flex gap-2">
              <ColoredTgButton
                label="New Order"
                style="primary"
                iconSlot="cart"
                onClick={() => setScreen({ type: 'apps' })}
              />
              <ColoredTgButton
                label="Main Menu"
                style="danger"
                iconSlot="cross"
                onClick={() => setScreen({ type: 'menu' })}
              />
            </div>
          </>
        )}

        {/* SCREEN: ADMIN HOME */}
        {screen.type === 'admin_home' && (
          <>
            {renderQuotedBubble(
              'admin',
              'Admin Control Center',
              <>
                <div className="text-xs font-mono tabular-nums space-y-1">
                  <div>
                    <span className="text-slate-400">Credit Rate: </span>
                    <span className="text-amber-300 font-semibold">
                      ₹100 = {formatCoins(inrToCoins(100, config.coinsPerInr), config.coinName)}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate-400">Profit Margin: </span>
                    <span className="text-emerald-300 font-semibold">+{config.marginPercent}%</span>
                  </div>
                  <div>
                    <span className="text-slate-400">Pending Queue: </span>
                    <span className="text-amber-300 font-semibold">{pendingOrders.length}</span>
                  </div>
                  <div>
                    <span className="text-slate-400">UPI Deposits: </span>
                    <span className="text-white">
                      {formatInr(
                        deposits
                          .filter((d) => d.status === 'success')
                          .reduce((s, d) => s + d.amount, 0),
                      )}
                    </span>
                  </div>
                </div>
                <p className="text-xs text-slate-300 pt-1">
                  Quick-test live margin changes below — all {config.coinName} rates update immediately.
                </p>
              </>,
            )}
            <div className="space-y-2">
              <div className="flex gap-2">
                {[20, 35, 50].map((m) => (
                  <ColoredTgButton
                    key={m}
                    label={`Margin +${m}%`}
                    style={config.marginPercent === m ? 'success' : 'primary'}
                    iconSlot="chart"
                    onClick={() => onUpdateMargin(m)}
                  />
                ))}
              </div>
              <div className="flex gap-2">
                <ColoredTgButton
                  label={`Pending Orders (${pendingOrders.length})`}
                  style="primary"
                  iconSlot="clock"
                  onClick={() => setScreen({ type: 'admin_queue' })}
                />
                <ColoredTgButton
                  label="User Menu"
                  style="danger"
                  iconSlot="crown"
                  onClick={() => setScreen({ type: 'menu' })}
                />
              </div>
            </div>
          </>
        )}

        {/* SCREEN: ADMIN QUEUE */}
        {screen.type === 'admin_queue' && (
          <>
            {renderQuotedBubble(
              'clock',
              `Manual Queue (${pendingOrders.length})`,
              pendingOrders.length === 0 ? (
                <p className="text-xs text-emerald-300">Zero pending orders right now.</p>
              ) : (
                <div className="space-y-2.5 text-xs">
                  {pendingOrders.map((o) => (
                    <div key={o.id} className="border-b border-slate-700/60 pb-2 last:border-0 last:pb-0 space-y-1">
                      <div className="font-mono font-semibold text-white">
                        {o.id} · SMMVault #{o.serviceId}
                      </div>
                      <div className="text-slate-300 truncate">{o.link}</div>
                      <div className="font-mono tabular-nums text-emerald-300">
                        Paid {formatCoins(o.chargedCoins, config.coinName)} · Cost {formatInr(o.providerCost)} · Profit{' '}
                        {formatInr(o.profit)}
                      </div>
                      <div className="flex gap-2 pt-1">
                        <ColoredTgButton
                          label="Complete"
                          style="success"
                          iconSlot="check"
                          onClick={() => onUpdateOrderStatus(o.id, 'completed')}
                        />
                        <ColoredTgButton
                          label="Refund"
                          style="danger"
                          iconSlot="cross"
                          onClick={() => onUpdateOrderStatus(o.id, 'refunded')}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              ),
            )}
            <div className="flex">
              <ColoredTgButton
                label="Back to Admin"
                style="primary"
                iconSlot="admin"
                onClick={() => setScreen({ type: 'admin_home' })}
              />
            </div>
          </>
        )}
      </div>
    </div>
  );
}
