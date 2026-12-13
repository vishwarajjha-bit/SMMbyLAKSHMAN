import React, { useEffect, useState } from 'react';
import {
  Bot,
  Code2,
  Download,
  Inbox,
  Menu,
  Receipt,
  SlidersHorizontal,
  X,
  CheckCircle2,
} from 'lucide-react';
import type {
  BotConfig,
  OrderStatus,
  SimulatedDeposit,
  SimulatedOrder,
  SmmService,
} from './types/bot';
import { DEFAULT_BOT_CONFIG, SMMVAULT_SAMPLE_SERVICES } from './data/smmvaultServices';
import {
  calculateOrderTotal,
  formatCoins,
  formatInr,
  inrToCoins,
  roundInr,
} from './utils/botEngine';
import { buildPythonBotFiles } from './utils/pythonTemplates';
import { buildZipArchive } from './utils/zipBuilder';
import { TelegramSimulator } from './components/TelegramSimulator';
import { MarginCatalogView } from './components/MarginCatalogView';
import { AdminQueueView } from './components/AdminQueueView';
import { PythonCodeView } from './components/PythonCodeView';
import { ReceiptGalleryView } from './components/ReceiptGalleryView';

type TabKey = 'receipts' | 'simulator' | 'catalog' | 'queue' | 'code';

const STORAGE_KEY = 'smmvault_bot_studio_config_v2';

const INITIAL_DEPOSITS: SimulatedDeposit[] = [
  {
    orderId: 'fg_DYCBZH5D',
    userId: 58921044,
    userName: 'Aarav Sharma',
    amount: 250,
    coinsCredited: 32500,
    utr: '428712345678',
    status: 'success',
    createdAt: 'Today, 14:18',
  },
];

const INITIAL_ORDERS: SimulatedOrder[] = [
  {
    id: 'SV10001',
    userId: 58921044,
    userName: 'Aarav Sharma',
    serviceId: 101,
    serviceName: 'Instagram Followers [30-Day Refill • Mix Real Accounts]',
    category: 'Instagram Followers | Refill',
    link: 'https://instagram.com/aarav.creates',
    quantity: 1000,
    providerCost: 62.0,
    chargedAmount: 83.7,
    chargedCoins: 10881,
    profit: 21.7,
    status: 'pending',
    waitingPeriod: '4–5 Hours',
    createdAt: 'Today, 14:22',
  },
  {
    id: 'SV10000',
    userId: 58921044,
    userName: 'Aarav Sharma',
    serviceId: 401,
    serviceName: 'Telegram Channel Members [Non-Drop • 30D Refill]',
    category: 'Telegram Members | Non-Drop',
    link: 'https://t.me/smmvault_updates',
    quantity: 1000,
    providerCost: 58.0,
    chargedAmount: 78.3,
    chargedCoins: 10179,
    profit: 20.3,
    status: 'completed',
    waitingPeriod: '4–5 Hours',
    createdAt: 'Yesterday, 19:10',
  },
];

const TAB_LABELS: Record<TabKey, string> = {
  receipts: 'Receipt Designs',
  simulator: 'Live Simulator',
  catalog: 'Margin & Catalog',
  queue: 'Admin Queue',
  code: 'Python Bot Code',
};

function loadSavedConfig(): BotConfig {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_BOT_CONFIG;
    const parsed = JSON.parse(raw) as Partial<BotConfig>;
    const sup =
      !parsed.supportUsername || parsed.supportUsername === 'smmvault_support'
        ? DEFAULT_BOT_CONFIG.supportUsername
        : parsed.supportUsername;
    return {
      ...DEFAULT_BOT_CONFIG,
      ...parsed,
      supportUsername: sup,
      emojis: {
        ...DEFAULT_BOT_CONFIG.emojis,
        ...(parsed.emojis || {}),
      },
    };
  } catch {
    return DEFAULT_BOT_CONFIG;
  }
}

export default function App() {
  const [activeTab, setActiveTab] = useState<TabKey>('receipts');
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [config, setConfig] = useState<BotConfig>(loadSavedConfig);
  const [walletValueInr, setWalletValueInr] = useState<number>(250);
  const walletBalance = inrToCoins(walletValueInr, config.coinsPerInr);
  const [orders, setOrders] = useState<SimulatedOrder[]>(INITIAL_ORDERS);
  const [deposits, setDeposits] = useState<SimulatedDeposit[]>(INITIAL_DEPOSITS);
  const [focusedServiceId, setFocusedServiceId] = useState<number | null>(null);
  const [downloadToast, setDownloadToast] = useState<string | null>(null);

  useEffect(() => {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(config));
    } catch {
      // Ignore storage quota issues
    }
  }, [config]);

  const handleChangeConfig = (patch: Partial<BotConfig>) => {
    setConfig((prev) => ({
      ...prev,
      ...patch,
      emojis: patch.emojis ? { ...prev.emojis, ...patch.emojis } : prev.emojis,
    }));
  };

  const handleDepositCompleted = (amount: number, orderId: string, utr: string) => {
    const coinsCredited = inrToCoins(amount, config.coinsPerInr);
    setWalletValueInr((prev) => roundInr(prev + amount));
    setDeposits((prev) => [
      {
        orderId,
        userId: 58921044,
        userName: 'Aarav Sharma',
        amount: roundInr(amount),
        coinsCredited,
        utr,
        status: 'success',
        createdAt: 'Just now',
      },
      ...prev,
    ]);
  };

  const handleOrderPlaced = (
    service: SmmService,
    link: string,
    quantity: number,
  ): { ok: boolean; order?: SimulatedOrder; error?: string } => {
    const pricing = calculateOrderTotal(
      service.providerRate,
      config.marginPercent,
      quantity,
      config.currencyMultiplier,
      config.coinsPerInr,
    );
    if (pricing.chargedCoins > walletBalance) {
      return {
        ok: false,
        error: `Insufficient ${config.coinName} balance. Need ${formatCoins(pricing.chargedCoins - walletBalance, config.coinName)} more.`,
      };
    }

    const nextNum = 10001 + orders.length;
    const newOrder: SimulatedOrder = {
      id: `SV${nextNum}`,
      userId: 58921044,
      userName: 'Aarav Sharma',
      serviceId: service.service,
      serviceName: service.name,
      category: service.category,
      link,
      quantity,
      providerCost: pricing.providerCost,
      chargedAmount: pricing.chargedAmount,
      chargedCoins: pricing.chargedCoins,
      profit: pricing.profit,
      status: 'pending',
      waitingPeriod: config.waitingPeriodText,
      createdAt: 'Just now',
    };

    setWalletValueInr((prev) => roundInr(Math.max(0, prev - pricing.chargedAmount)));
    setOrders((prev) => [newOrder, ...prev]);
    return { ok: true, order: newOrder };
  };

  const handleUpdateOrderStatus = (orderId: string, newStatus: OrderStatus) => {
    setOrders((prev) =>
      prev.map((order) => {
        if (order.id !== orderId) return order;
        if (order.status === 'completed' || order.status === 'refunded') return order;
        if (newStatus === 'refunded') {
          setWalletValueInr((valInr) => roundInr(valInr + order.chargedAmount));
        }
        return { ...order, status: newStatus };
      }),
    );
  };

  const handleDownloadZip = () => {
    const files = buildPythonBotFiles(config);
    const zipBytes = buildZipArchive(
      files.map((f) => ({ path: `smmvault-telegram-bot/${f.path}`, content: f.content })),
    );
    const blob = new Blob([zipBytes.buffer as ArrayBuffer], { type: 'application/zip' });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = 'smmvault-telegram-bot.zip';
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);

    setDownloadToast(`Downloaded smmvault-telegram-bot.zip (${files.length} files)`);
    setTimeout(() => setDownloadToast(null), 3200);
  };

  const pendingCount = orders.filter(
    (o) => o.status === 'pending' || o.status === 'processing',
  ).length;

  const navItems: Array<{
    key: TabKey;
    label: string;
    icon: React.ComponentType<{ className?: string }>;
    meta?: string;
  }> = [
    { key: 'receipts', label: 'Receipt Designs', icon: Receipt, meta: '10 styles' },
    { key: 'simulator', label: 'Live Simulator', icon: Bot },
    {
      key: 'catalog',
      label: 'Margin & Catalog',
      icon: SlidersHorizontal,
      meta: `+${config.marginPercent}%`,
    },
    {
      key: 'queue',
      label: 'Admin Queue',
      icon: Inbox,
      meta: pendingCount > 0 ? String(pendingCount) : undefined,
    },
    { key: 'code', label: 'Python Bot Code', icon: Code2, meta: '15 files' },
  ];

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 flex">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:flex lg:flex-col w-64 shrink-0 bg-white border-r border-slate-200 sticky top-0 h-screen">
        <div className="h-16 px-5 border-b border-slate-200 flex items-center">
          <span className="text-base font-bold tracking-tight text-slate-900 whitespace-nowrap truncate">
            SMMVault Bot Studio
          </span>
        </div>

        <nav aria-label="Workspace navigation" className="flex-1 p-3 space-y-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.key;
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => setActiveTab(item.key)}
                className={`w-full px-3 py-2.5 rounded-lg text-sm font-medium flex items-center justify-between gap-2 transition-colors cursor-pointer ${
                  active
                    ? 'bg-slate-900 text-white'
                    : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                }`}
              >
                <span className="flex items-center gap-2.5 min-w-0">
                  <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                  <span className="truncate whitespace-nowrap">{item.label}</span>
                </span>
                {item.meta && (
                  <span
                    className={`font-mono text-xs tabular-nums shrink-0 ${
                      active ? 'text-slate-300' : 'text-slate-400'
                    }`}
                  >
                    {item.meta}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="p-4 border-t border-slate-200 text-xs text-slate-500 space-y-1.5">
          <div className="font-semibold text-slate-700">Bot Architecture</div>
          <div>SMMVault · Read-Only Sync</div>
          <div>FamGateway · 0% Fee UPI</div>
          <div>Telegram · Bot API 9.4 UI</div>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileNavOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-slate-950/40"
            onClick={() => setMobileNavOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative w-64 max-w-[80vw] bg-white h-full flex flex-col border-r border-slate-200 shadow-xl">
            <div className="h-16 px-4 border-b border-slate-200 flex items-center justify-between">
              <span className="text-base font-bold text-slate-900">SMMVault Bot Studio</span>
              <button
                type="button"
                onClick={() => setMobileNavOpen(false)}
                aria-label="Close navigation menu"
                className="p-2 rounded-lg text-slate-500 hover:bg-slate-100 cursor-pointer"
              >
                <X className="w-5 h-5" aria-hidden="true" />
              </button>
            </div>
            <nav aria-label="Mobile navigation" className="p-3 space-y-1">
              {navItems.map((item) => {
                const Icon = item.icon;
                const active = activeTab === item.key;
                return (
                  <button
                    key={item.key}
                    type="button"
                    onClick={() => {
                      setActiveTab(item.key);
                      setMobileNavOpen(false);
                    }}
                    className={`w-full px-3 py-2.5 rounded-lg text-sm font-medium flex items-center justify-between gap-2 cursor-pointer ${
                      active
                        ? 'bg-slate-900 text-white'
                        : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
                    }`}
                  >
                    <span className="flex items-center gap-2.5">
                      <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
                      <span>{item.label}</span>
                    </span>
                    {item.meta && <span className="font-mono text-xs">{item.meta}</span>}
                  </button>
                );
              })}
            </nav>
          </aside>
        </div>
      )}

      {/* Main Viewport */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Top Bar Contract: Breadcrumb on left, 1 primary action on right */}
        <header className="h-16 bg-white border-b border-slate-200 px-4 sm:px-6 flex items-center justify-between gap-4 sticky top-0 z-30">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Open navigation menu"
              className="lg:hidden p-2 -ml-2 rounded-lg text-slate-600 hover:bg-slate-100 cursor-pointer"
            >
              <Menu className="w-5 h-5" aria-hidden="true" />
            </button>
            <div className="text-sm text-slate-500 truncate">
              <span className="hidden sm:inline">SMMVault Bot Studio</span>
              <span className="hidden sm:inline mx-2 text-slate-300">/</span>
              <span className="font-semibold text-slate-900">{TAB_LABELS[activeTab]}</span>
            </div>
          </div>

          <button
            type="button"
            onClick={handleDownloadZip}
            className="px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold inline-flex items-center gap-2 transition-colors cursor-pointer whitespace-nowrap shrink-0"
          >
            <Download className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Download Bot ZIP</span>
          </button>
        </header>

        {downloadToast && (
          <div
            role="status"
            className="mx-4 sm:mx-6 mt-4 px-4 py-2.5 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs font-medium flex items-center gap-2"
          >
            <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" aria-hidden="true" />
            <span>{downloadToast}</span>
          </div>
        )}

        <main className="flex-1 p-4 sm:p-6 max-w-[1280px] w-full mx-auto">
          {activeTab === 'receipts' && <ReceiptGalleryView />}

          {activeTab === 'simulator' && (
            <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
              {/* Left: Interactive Telegram Premium Bot Preview */}
              <div className="xl:col-span-5 flex justify-center">
                <TelegramSimulator
                  config={config}
                  services={SMMVAULT_SAMPLE_SERVICES}
                  walletBalance={walletBalance}
                  orders={orders}
                  deposits={deposits}
                  focusedServiceId={focusedServiceId}
                  onClearFocusedService={() => setFocusedServiceId(null)}
                  onDepositCompleted={handleDepositCompleted}
                  onOrderPlaced={handleOrderPlaced}
                  onUpdateOrderStatus={handleUpdateOrderStatus}
                  onUpdateMargin={(marginPercent) => handleChangeConfig({ marginPercent })}
                />
              </div>

              {/* Right: Live Bot Settings & Workflow Breakdown */}
              <div className="xl:col-span-7 space-y-6">
                <section className="bg-white border border-slate-200 rounded-xl p-6 space-y-5">
                  <div className="border-b border-slate-100 pb-4">
                    <h1 className="text-xl font-bold text-slate-900 tracking-tight">
                      Premium Telegram SMM Reseller Bot
                    </h1>
                    <p className="text-sm text-slate-600 mt-1">
                      Test the exact user and admin experience on the left. Every setting you edit here automatically updates the live simulator and the downloadable Python bot files.
                    </p>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label htmlFor="quick-bot-name" className="block text-xs font-medium text-slate-700 mb-1.5">
                        Bot Brand Name
                      </label>
                      <input
                        id="quick-bot-name"
                        type="text"
                        value={config.botName}
                        onChange={(e) => handleChangeConfig({ botName: e.target.value })}
                        className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
                      />
                    </div>
                    <div>
                      <label htmlFor="quick-support-user" className="block text-xs font-medium text-slate-700 mb-1.5">
                        Support Telegram Username
                      </label>
                      <input
                        id="quick-support-user"
                        type="text"
                        value={config.supportUsername}
                        onChange={(e) =>
                          handleChangeConfig({ supportUsername: e.target.value.replace(/^@/, '') })
                        }
                        className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm font-mono text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
                      />
                    </div>
                    <div>
                      <div className="flex items-center justify-between mb-1.5">
                        <label htmlFor="quick-margin-input" className="text-xs font-medium text-slate-700">
                          Admin Profit Margin (%)
                        </label>
                        <span className="font-mono text-xs font-semibold text-blue-700 tabular-nums">
                          +{config.marginPercent}%
                        </span>
                      </div>
                      <input
                        id="quick-margin-input"
                        type="number"
                        min={0}
                        max={500}
                        value={config.marginPercent}
                        onChange={(e) =>
                          handleChangeConfig({
                            marginPercent: Math.max(0, Number(e.target.value) || 0),
                          })
                        }
                        className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm font-mono tabular-nums text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
                      />
                    </div>
                    <div>
                      <label htmlFor="quick-waiting-input" className="block text-xs font-medium text-slate-700 mb-1.5">
                        Order Waiting Period
                      </label>
                      <input
                        id="quick-waiting-input"
                        type="text"
                        value={config.waitingPeriodText}
                        onChange={(e) => handleChangeConfig({ waitingPeriodText: e.target.value })}
                        className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
                      />
                    </div>
                    <div className="sm:col-span-2 pt-1 border-t border-slate-100 grid grid-cols-1 sm:grid-cols-2 gap-4">
                      <div>
                        <div className="flex items-center justify-between mb-1.5">
                          <label htmlFor="quick-coins-100" className="text-xs font-medium text-slate-700">
                            {config.coinName} per ₹100
                          </label>
                          <span className="font-mono text-xs font-semibold text-emerald-700 tabular-nums">
                            1 ₹ = {config.coinsPerInr} {config.coinName}
                          </span>
                        </div>
                        <input
                          id="quick-coins-100"
                          type="number"
                          min={100}
                          step={500}
                          value={Math.round(config.coinsPerInr * 100)}
                          onChange={(e) => {
                            const per100 = Math.max(100, Number(e.target.value) || 100);
                            handleChangeConfig({ coinsPerInr: roundInr(per100 / 100) });
                          }}
                          className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm font-mono tabular-nums text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
                        />
                        <p className="text-[11px] text-slate-500 mt-1.5 font-mono tabular-nums">
                          Fair Auto-Revalue ON · Wallet {formatInr(walletValueInr)} →{' '}
                          <span className="font-semibold text-slate-800">
                            {formatCoins(walletBalance, config.coinName)}
                          </span>
                        </p>
                      </div>
                      <div>
                        <label htmlFor="quick-coin-name" className="block text-xs font-medium text-slate-700 mb-1.5">
                          Credit Currency Label
                        </label>
                        <input
                          id="quick-coin-name"
                          type="text"
                          value={config.coinName}
                          onChange={(e) =>
                            handleChangeConfig({ coinName: e.target.value.trim() || 'Coins' })
                          }
                          placeholder="Coins"
                          className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
                        />
                      </div>
                    </div>
                  </div>
                </section>

                {/* End-to-End Business Flow Summary */}
                <section className="bg-white border border-slate-200 rounded-xl p-6 space-y-4">
                  <h2 className="text-base font-semibold text-slate-900">
                    How Your Python Bot Operates
                  </h2>

                  <ol className="divide-y divide-slate-100 text-sm">
                    <li className="py-3 first:pt-0">
                      <div className="font-semibold text-slate-900">
                        01. Dynamic {config.coinName} Economy + Fair Auto-Revaluation (₹100 = {inrToCoins(100, config.coinsPerInr).toLocaleString('en-IN')} {config.coinName})
                      </div>
                      <p className="text-slate-600 text-xs mt-1 leading-relaxed">
                        Deposit screen displays live pack buttons (₹50 → {inrToCoins(50, config.coinsPerInr).toLocaleString('en-IN')} {config.coinName}, ₹100 → {inrToCoins(100, config.coinsPerInr).toLocaleString('en-IN')} {config.coinName}, etc.). When Admin changes the {config.coinName} rate, all existing user wallets auto-adjust proportionally so every user keeps their exact ₹ purchasing power (price up → fewer {config.coinName}; price down → more {config.coinName}).
                      </p>
                    </li>
                    <li className="py-3">
                      <div className="font-semibold text-slate-900">
                        02. Deposit Bonus Tiers, 2-Mode Flash Sales &amp; Zero-Fee UPI Invoices
                      </div>
                      <p className="text-slate-600 text-xs mt-1 leading-relaxed">
                        Admin configures volume bonus tiers (₹X+ → +Y%) and 1-click Flash Sales (extra UPI bonus or flat order discount with optional custom event heading &amp; auto-broadcast). UPI settlements via <span className="font-mono text-slate-800">famgateway</span> auto-deliver dark-navy PNG + A4 PDF invoices.
                      </p>
                    </li>
                    <li className="py-3">
                      <div className="font-semibold text-slate-900">
                        03. Free Referral 💎 Diamonds Store, Daily Check-In, Transfers, Gift Buy &amp; Bulk Orders
                      </div>
                      <p className="text-slate-600 text-xs mt-1 leading-relaxed">
                        Referrals grant free <strong>💎 Diamonds</strong> spendable only on Admin-selected Diamond Store services. Includes Daily Check-In streaks, user-to-user {config.coinName} transfers (Admin fee %), user-bought Gift Codes (Wallet or UPI), ⭐ Favorites, 2–20 link Bulk Orders, and zero-spam Log Channel order cards with direct action buttons.
                      </p>
                    </li>
                    <li className="py-3 last:pb-0">
                      <div className="font-semibold text-slate-900">
                        04. Bot DM <span className="font-mono text-blue-700">/update</span> Auto Git-Pull &amp; Restart + 11:59 PM IST Profit Report
                      </div>
                      <p className="text-slate-600 text-xs mt-1 leading-relaxed">
                        After pushing code to GitHub, Super Owner simply sends <span className="font-mono text-slate-800">/update</span> in the bot DM — it runs <span className="font-mono text-slate-800">git pull</span>, syncs requirements, checks Python syntax, and restarts cleanly in place without SSH!
                      </p>
                    </li>
                  </ol>

                  <div className="pt-2 flex flex-wrap gap-2.5">
                    <button
                      type="button"
                      onClick={() => setActiveTab('catalog')}
                      className="px-4 py-2 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-800 text-xs font-semibold cursor-pointer"
                    >
                      Inspect Margin Table
                    </button>
                    <button
                      type="button"
                      onClick={() => setActiveTab('queue')}
                      className="px-4 py-2 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-800 text-xs font-semibold cursor-pointer"
                    >
                      Open Admin Queue ({pendingCount})
                    </button>
                    <button
                      type="button"
                      onClick={() => setActiveTab('code')}
                      className="px-4 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold cursor-pointer"
                    >
                      View Python Bot Code
                    </button>
                  </div>
                </section>
              </div>
            </div>
          )}

          {activeTab === 'catalog' && (
            <MarginCatalogView
              config={config}
              services={SMMVAULT_SAMPLE_SERVICES}
              onChangeConfig={handleChangeConfig}
              onPreviewServiceInBot={(serviceId) => {
                setFocusedServiceId(serviceId);
                setActiveTab('simulator');
              }}
            />
          )}

          {activeTab === 'queue' && (
            <AdminQueueView
              coinName={config.coinName}
              orders={orders}
              deposits={deposits}
              onUpdateOrderStatus={handleUpdateOrderStatus}
              onGoToSimulator={() => setActiveTab('simulator')}
            />
          )}

          {activeTab === 'code' && (
            <PythonCodeView
              config={config}
              onChangeConfig={handleChangeConfig}
            />
          )}
        </main>
      </div>
    </div>
  );
}
