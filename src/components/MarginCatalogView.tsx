import React, { useMemo, useState } from 'react';
import { ArrowUpRight, Search } from 'lucide-react';
import type { BotConfig, SmmService } from '../types/bot';
import { calculateSellingRate, formatCoins, formatInr, roundInr } from '../utils/botEngine';

interface MarginCatalogViewProps {
  config: BotConfig;
  services: SmmService[];
  onChangeConfig: (patch: Partial<BotConfig>) => void;
  onPreviewServiceInBot: (serviceId: number) => void;
}

const PLATFORMS: Array<'All' | SmmService['platform']> = [
  'All',
  'Instagram',
  'YouTube',
  'Telegram',
  'Facebook',
  'WhatsApp',
  'TikTok',
];

export function MarginCatalogView({
  config,
  services,
  onChangeConfig,
  onPreviewServiceInBot,
}: MarginCatalogViewProps) {
  const [search, setSearch] = useState('');
  const [platform, setPlatform] = useState<'All' | SmmService['platform']>('All');

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return services.filter((svc) => {
      if (platform !== 'All' && svc.platform !== platform) return false;
      if (!q) return true;
      return (
        svc.name.toLowerCase().includes(q) ||
        svc.category.toLowerCase().includes(q) ||
        String(svc.service).includes(q)
      );
    });
  }, [services, search, platform]);

  return (
    <div className="space-y-6">
      {/* Admin Pricing & Bot Defaults Bar */}
      <section className="bg-white border border-slate-200 rounded-xl p-5">
        <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4 pb-5 border-b border-slate-100">
          <div>
            <h2 className="text-lg font-semibold text-slate-900">
              Admin Margin &amp; Read-Only Catalog Pricing
            </h2>
            <p className="text-sm text-slate-500 mt-0.5">
              Services are synced read-only from smmvault.in (<span className="font-mono text-slate-700">action=services</span>). Changing margin updates every selling price immediately.
            </p>
          </div>
          <div className="text-xs text-slate-500 font-mono tabular-nums whitespace-nowrap">
            Formula: Base × {config.currencyMultiplier}x × (1 + {config.marginPercent}%) × {config.coinsPerInr} {config.coinName}/₹
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-5 pt-5">
          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label htmlFor="cfg-margin-number" className="text-xs font-medium text-slate-700">
                Profit Margin (%)
              </label>
              <span className="text-xs font-mono font-semibold text-blue-700 tabular-nums">
                +{config.marginPercent}%
              </span>
            </div>
            <div className="flex items-center gap-3">
              <input
                aria-label="Profit Margin Slider"
                type="range"
                min={0}
                max={150}
                step={1}
                value={Math.min(150, config.marginPercent)}
                onChange={(e) => onChangeConfig({ marginPercent: Number(e.target.value) })}
                className="flex-1 accent-blue-600 cursor-pointer"
              />
              <input
                id="cfg-margin-number"
                type="number"
                min={0}
                max={500}
                value={config.marginPercent}
                onChange={(e) =>
                  onChangeConfig({ marginPercent: Math.max(0, Number(e.target.value) || 0) })
                }
                className="w-20 px-2.5 py-1.5 rounded-lg border border-slate-300 text-sm font-mono tabular-nums text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
              />
            </div>
          </div>

          <div>
            <label htmlFor="cfg-currency-mult" className="block text-xs font-medium text-slate-700 mb-1.5">
              Currency Multiplier
            </label>
            <select
              id="cfg-currency-mult"
              value={config.currencyMultiplier}
              onChange={(e) => onChangeConfig({ currencyMultiplier: Number(e.target.value) })}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm text-slate-900 bg-white focus:outline-none focus:ring-2 focus:ring-blue-500"
            >
              <option value={1}>1.0x (SMMVault Account in INR ₹)</option>
              <option value={84}>84.0x (Convert USD $ → INR ₹)</option>
              <option value={86}>86.0x (Convert USD $ → INR ₹)</option>
            </select>
          </div>

          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label htmlFor="cfg-coins-100" className="text-xs font-medium text-slate-700">
                {config.coinName} per ₹100
              </label>
              <span className="text-xs font-mono font-semibold text-emerald-700 tabular-nums">
                {config.coinsPerInr}/₹
              </span>
            </div>
            <input
              id="cfg-coins-100"
              type="number"
              min={100}
              step={500}
              value={Math.round(config.coinsPerInr * 100)}
              onChange={(e) => {
                const per100 = Math.max(100, Number(e.target.value) || 100);
                onChangeConfig({ coinsPerInr: roundInr(per100 / 100) });
              }}
              className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm font-mono tabular-nums text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>

          <div>
            <label htmlFor="cfg-waiting-period" className="block text-xs font-medium text-slate-700 mb-1.5">
              Order Waiting Period Text
            </label>
            <input
              id="cfg-waiting-period"
              type="text"
              value={config.waitingPeriodText}
              onChange={(e) => onChangeConfig({ waitingPeriodText: e.target.value })}
              placeholder="4–5 Hours"
              className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
        </div>
      </section>

      {/* Search & Platform Filter Bar */}
      <section className="bg-white border border-slate-200 rounded-xl overflow-hidden">
        <div className="p-4 border-b border-slate-200 flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="flex items-center gap-1 p-1 bg-slate-100 rounded-lg overflow-x-auto">
            {PLATFORMS.map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => setPlatform(p)}
                className={`px-3 py-1.5 text-xs font-medium rounded-md transition-colors cursor-pointer whitespace-nowrap shrink-0 ${
                  platform === p
                    ? 'bg-white text-slate-900 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {p}
              </button>
            ))}
          </div>

          <div className="relative w-full md:w-72">
            <Search
              className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
              aria-hidden="true"
            />
            <label htmlFor="catalog-search" className="sr-only">
              Search SMMVault services
            </label>
            <input
              id="catalog-search"
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search service, ID, or category..."
              className="w-full pl-9 pr-3 py-2 rounded-lg border border-slate-300 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
        </div>

        {/* High-Density Tabular Pricing Table */}
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50 text-xs font-semibold text-slate-600">
                <th className="py-3 px-4">ID</th>
                <th className="py-3 px-4">Service &amp; Category</th>
                <th className="py-3 px-4 text-right">SMMVault / 1K</th>
                <th className="py-3 px-4 text-right">Bot Price ({config.coinName} / 1K)</th>
                <th className="py-3 px-4 text-right">Profit / 1K</th>
                <th className="py-3 px-4 text-right">Min – Max</th>
                <th className="py-3 px-4 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 text-sm">
              {filtered.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-10 text-center text-slate-500">
                    No services matched your search filter.
                  </td>
                </tr>
              ) : (
                filtered.map((svc) => {
                  const breakdown = calculateSellingRate(
                    svc.providerRate,
                    config.marginPercent,
                    config.currencyMultiplier,
                    config.coinsPerInr,
                  );
                  return (
                    <tr key={svc.service} className="hover:bg-slate-50/80 transition-colors">
                      <td className="py-3 px-4 font-mono text-xs text-slate-500 tabular-nums">
                        #{svc.service}
                      </td>
                      <td className="py-3 px-4">
                        <div className="font-medium text-slate-900">{svc.name}</div>
                        <div className="text-xs text-slate-500 mt-0.5">
                          {svc.category} · {svc.refill ? 'Refill enabled' : 'No refill'} · Avg {svc.avgTime}
                        </div>
                      </td>
                      <td className="py-3 px-4 text-right font-mono text-xs text-slate-600 tabular-nums whitespace-nowrap">
                        {formatInr(breakdown.providerRateInr)}
                      </td>
                      <td className="py-3 px-4 text-right font-mono tabular-nums whitespace-nowrap">
                        <div className="text-sm font-semibold text-slate-900">
                          {formatCoins(breakdown.sellingRateCoins, config.coinName)}
                        </div>
                        <div className="text-[11px] text-slate-500">
                          ≈ {formatInr(breakdown.sellingRateInr)}
                        </div>
                      </td>
                      <td className="py-3 px-4 text-right font-mono text-xs font-semibold text-emerald-700 tabular-nums whitespace-nowrap">
                        +{formatInr(breakdown.profitPer1k)}
                      </td>
                      <td className="py-3 px-4 text-right font-mono text-xs text-slate-500 tabular-nums whitespace-nowrap">
                        {svc.min.toLocaleString('en-IN')} – {svc.max.toLocaleString('en-IN')}
                      </td>
                      <td className="py-3 px-4 text-right whitespace-nowrap">
                        <button
                          type="button"
                          onClick={() => onPreviewServiceInBot(svc.service)}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-medium text-blue-700 bg-blue-50 hover:bg-blue-100 transition-colors cursor-pointer"
                        >
                          <span>Test in Bot</span>
                          <ArrowUpRight className="w-3.5 h-3.5" aria-hidden="true" />
                        </button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
