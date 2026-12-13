import React, { useState } from 'react';
import { Maximize2, X, Check } from 'lucide-react';
import royalGoldImg from '../assets/images/receipt_royal_gold_1797152051804.jpg';
import fintechWhiteImg from '../assets/images/receipt_fintech_white_1797152053078.jpg';
import cyberNeonImg from '../assets/images/receipt_cyber_neon_1797152053811.jpg';
import thermalSlipImg from '../assets/images/receipt_thermal_slip_1797152055706.jpg';
import navyCertificateImg from '../assets/images/receipt_navy_certificate_1797152056676.jpg';
import crimsonCarbonImg from '../assets/images/receipt_crimson_carbon_1797152554271.jpg';
import titaniumNoirImg from '../assets/images/receipt_titanium_noir_1797152555774.jpg';
import auroraCreatorImg from '../assets/images/receipt_aurora_creator_1797152558325.jpg';
import emeraldVoucherImg from '../assets/images/receipt_emerald_voucher_1797152558824.jpg';
import copperCharcoalImg from '../assets/images/receipt_copper_charcoal_1797152558099.jpg';
import crimsonProV2Img from '../assets/images/receipt_crimson_pro_v2_1797153102341.jpg';

export interface ReceiptDesignOption {
  id: number;
  key: string;
  name: string;
  tagline: string;
  highlights: string;
  imageUrl: string;
  isNew?: boolean;
}

const FEATURED_CUSTOM_SIX: ReceiptDesignOption = {
  id: 6,
  key: 'crimson_carbon_pro',
  name: 'Crimson Carbon Pro (Your Custom #6)',
  tagline: 'No FamGateway · Top Brand Logo · Customer Profile Photo & Multi-Language Name',
  highlights:
    'Matte carbon-fiber texture, glowing crimson rim, top circular Admin Brand Logo, overlapping VERIFIED PAID seal, real Telegram Profile Photo + exact Unicode/Hindi/Emoji Name (zero boxes), clean dark ledger & crimson-framed QR.',
  imageUrl: crimsonProV2Img,
  isNew: true,
};

export const RECEIPT_DESIGN_OPTIONS: ReceiptDesignOption[] = [
  {
    id: 6,
    key: 'crimson_carbon',
    name: 'Crimson Carbon Sport',
    tagline: 'Bold Matte Black & Racing Red Edition',
    highlights: 'Carbon matte black card, crimson header bar, diagonal racing stripes, glowing VERIFIED PAID stamp & red-framed QR.',
    imageUrl: crimsonCarbonImg,
    isNew: true,
  },
  {
    id: 7,
    key: 'titanium_noir',
    name: 'Titanium Noir (CRED Style)',
    tagline: 'Ultra-Minimalist Brushed Graphite & Silver',
    highlights: 'Brushed dark titanium card, razor-thin silver rim, glowing green dot confirmation, clean Swiss typography & silver QR.',
    imageUrl: titaniumNoirImg,
    isNew: true,
  },
  {
    id: 8,
    key: 'aurora_creator',
    name: 'Aurora Creator Gradient',
    tagline: 'Instagram Purple-Magenta Top + Crisp White Sheet',
    highlights: 'Vibrant purple-to-coral gradient header with white checkmark overlapping a pure white invoice ledger & purple VERIFIED badge.',
    imageUrl: auroraCreatorImg,
    isNew: true,
  },
  {
    id: 9,
    key: 'emerald_voucher',
    name: 'Emerald Security Voucher',
    tagline: 'Official Banknote / Bond Style Credit Certificate',
    highlights: 'Ornate deep-emerald security frame on cream parchment, OFFICIAL CREDIT VOUCHER banner, gold-emerald SETTLED seal & QR.',
    imageUrl: emeraldVoucherImg,
    isNew: true,
  },
  {
    id: 10,
    key: 'copper_charcoal',
    name: 'Brushed Copper & Charcoal',
    tagline: 'Warm Espresso Dark Card & Amber Gold Bar',
    highlights: 'Warm charcoal card with copper border, split amber-gold + green-check hero strip, refined copper typography & copper QR.',
    imageUrl: copperCharcoalImg,
    isNew: true,
  },
  {
    id: 1,
    key: 'royal_gold',
    name: 'Obsidian Royal Gold',
    tagline: 'Luxury Black & Metallic Gold VIP Card',
    highlights: 'Matte black card, double gold border, glowing VERIFIED gold seal, emerald-gold hero banner & gold-framed QR.',
    imageUrl: royalGoldImg,
  },
  {
    id: 2,
    key: 'fintech_white',
    name: 'Crisp Fintech White',
    tagline: 'Razorpay / Stripe Clean Invoice',
    highlights: 'Pure white card, emerald checkmark hero, ticket side-notches, alternating detail rows, tilted VERIFIED stamp & QR.',
    imageUrl: fintechWhiteImg,
  },
  {
    id: 3,
    key: 'cyber_neon',
    name: 'Cyber Neon Glass',
    tagline: 'Dark Gradient Cyan & Violet Modern UI',
    highlights: 'Midnight gradient, cyan-to-violet top glow bar, frosted glass metric cards, neon status pill & glowing QR.',
    imageUrl: cyberNeonImg,
  },
  {
    id: 4,
    key: 'thermal_slip',
    name: 'Classic Thermal Slip',
    tagline: 'Boutique POS Paper Ticket with Tear Edges',
    highlights: 'Warm ivory paper slip with zig-zag perforated edges, crisp monospace sections, PAID VIA UPI 0% FEE stamp & QR.',
    imageUrl: thermalSlipImg,
  },
  {
    id: 5,
    key: 'navy_certificate',
    name: 'Royal Navy & Emerald Certificate',
    tagline: 'Official MSME Bank Settlement Statement',
    highlights: 'Formal off-white certificate, royal navy header + emerald ribbon, 3 KPI summary boxes, verified seal & signatory.',
    imageUrl: navyCertificateImg,
  },
];

type FilterMode = 'all' | 'new' | 'classic';

export const ReceiptGalleryView: React.FC = () => {
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [zoomed, setZoomed] = useState<ReceiptDesignOption | null>(null);
  const [filter, setFilter] = useState<FilterMode>('all');

  const visibleOptions = RECEIPT_DESIGN_OPTIONS.filter((opt) => {
    if (filter === 'new') return Boolean(opt.isNew);
    if (filter === 'classic') return !opt.isNew;
    return true;
  });

  return (
    <div className="space-y-6">
      {/* Featured Custom #6 Upgraded Preview */}
      <section className="bg-slate-950 text-white rounded-2xl border border-red-500/40 overflow-hidden shadow-xl">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 p-5 sm:p-7 items-center">
          <div className="lg:col-span-5 flex justify-center">
            <button
              type="button"
              onClick={() => setZoomed(FEATURED_CUSTOM_SIX)}
              className="group relative rounded-xl overflow-hidden border border-red-500/40 shadow-2xl max-w-[360px] w-full cursor-pointer bg-slate-900"
            >
              <img
                src={FEATURED_CUSTOM_SIX.imageUrl}
                alt="Upgraded #6 Crimson Carbon Pro Receipt Preview"
                referrerPolicy="no-referrer"
                className="w-full h-auto object-contain transition-transform duration-200 group-hover:scale-[1.015]"
              />
              <span className="absolute bottom-3 right-3 px-2.5 py-1 rounded-md bg-slate-950/85 text-white text-[11px] font-semibold inline-flex items-center gap-1 border border-white/15">
                <Maximize2 className="w-3 h-3" aria-hidden="true" />
                Click to Zoom
              </span>
            </button>
          </div>

          <div className="lg:col-span-7 space-y-4">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-md bg-emerald-600/20 border border-emerald-500/40 text-emerald-300 text-xs font-semibold">
              ACTIVE IN YOUR BOT · CRIMSON CARBON PRO
            </div>
            <h1 className="text-2xl font-bold tracking-tight text-white">
              Crimson Carbon Pro — Live PNG &amp; PDF Receipt Engine
            </h1>
            <p className="text-sm text-slate-300 leading-relaxed">
              Now live inside <span className="font-mono text-white">python_bot/receipt_gen.py</span>! Every UPI deposit automatically delivers this PNG photo + matching PDF invoice, and you can also test it anytime via <strong>Admin Panel → Logs &amp; Backup → Receipt Brand Logo → Preview Sample Receipt</strong>.
            </p>

            <ul className="space-y-2 text-xs text-slate-200 pt-1">
              <li className="flex items-start gap-2">
                <Check className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" aria-hidden="true" />
                <span><strong>Zero FamGateway Text:</strong> Clean self-branded header with your own Bot Brand Name only.</span>
              </li>
              <li className="flex items-start gap-2">
                <Check className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" aria-hidden="true" />
                <span><strong>Top Brand Logo from Admin Panel:</strong> Uploaded circular brand image glows right at the top center.</span>
              </li>
              <li className="flex items-start gap-2">
                <Check className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" aria-hidden="true" />
                <span><strong>Customer Telegram Profile Photo &amp; Exact Name:</strong> Automatically pulls the buyer&apos;s Telegram DP and renders their exact name in any language (Hindi, Bengali, Arabic, CJK, stylish fonts &amp; emojis) with zero boxy □□□ glyphs.</span>
              </li>
              <li className="flex items-start gap-2">
                <Check className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" aria-hidden="true" />
                <span><strong>Upgraded Motorsport Carbon Finish:</strong> Woven dark-carbon texture, glowing crimson rim, emerald-crimson VERIFIED PAID seal, crisp ledger &amp; red-bordered verification QR.</span>
              </li>
            </ul>

            <div className="pt-2 flex flex-wrap gap-2.5">
              <button
                type="button"
                onClick={() => setZoomed(FEATURED_CUSTOM_SIX)}
                className="px-4 py-2.5 rounded-lg bg-red-600 hover:bg-red-500 text-white text-xs font-semibold inline-flex items-center gap-2 transition-colors cursor-pointer"
              >
                <Maximize2 className="w-3.5 h-3.5" aria-hidden="true" />
                <span>View Full-Size Preview</span>
              </button>
            </div>
          </div>
        </div>
      </section>

      <div className="bg-white border border-slate-200 rounded-xl p-5 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
        <div>
          <h2 className="text-lg font-bold text-slate-900 tracking-tight">
            All Previous Receipt Design Previews (10 Options)
          </h2>
          <p className="text-xs text-slate-600 mt-1">
            Compare with the earlier #1–#10 mockups anytime below.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          {(
            [
              { key: 'all', label: 'All 10 Designs' },
              { key: 'new', label: 'New (#6–#10)' },
              { key: 'classic', label: 'Batch 1 (#1–#5)' },
            ] as const
          ).map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setFilter(tab.key)}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors cursor-pointer ${
                filter === tab.key
                  ? 'bg-slate-900 text-white'
                  : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>

      {selectedId && (
        <div className="px-4 py-3 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs font-semibold flex items-center justify-between gap-3">
          <span>
            Selected Design <strong>#{selectedId}</strong> — Reply &ldquo;{selectedId}&rdquo; in chat and I will build it straight into your Python bot PNG + PDF receipts!
          </span>
          <button
            type="button"
            onClick={() => setSelectedId(null)}
            className="text-emerald-700 hover:underline cursor-pointer shrink-0"
          >
            Clear
          </button>
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-6">
        {visibleOptions.map((opt) => {
          const isSelected = selectedId === opt.id;
          return (
            <article
              key={opt.id}
              className={`bg-white rounded-xl border overflow-hidden flex flex-col transition-all ${
                isSelected
                  ? 'border-blue-600 ring-2 ring-blue-100 shadow-md'
                  : 'border-slate-200 hover:border-slate-300 shadow-xs'
              }`}
            >
              <div className="px-4 py-3 border-b border-slate-100 flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="inline-flex items-center justify-center px-1.5 h-6 rounded-md bg-slate-900 text-white text-xs font-bold shrink-0">
                      #{opt.id}
                    </span>
                    <h2 className="text-sm font-bold text-slate-900 truncate">{opt.name}</h2>
                    {opt.isNew && (
                      <span className="px-1.5 py-0.5 rounded bg-blue-600 text-white text-[10px] font-bold uppercase tracking-wide shrink-0">
                        New
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-500 mt-0.5 truncate">{opt.tagline}</p>
                </div>
                <button
                  type="button"
                  onClick={() => setZoomed(opt)}
                  aria-label={`Zoom design ${opt.id}`}
                  className="p-1.5 rounded-lg text-slate-500 hover:text-slate-900 hover:bg-slate-100 cursor-pointer shrink-0"
                >
                  <Maximize2 className="w-4 h-4" aria-hidden="true" />
                </button>
              </div>

              <button
                type="button"
                onClick={() => setZoomed(opt)}
                className="relative bg-slate-100 aspect-[3/4] w-full overflow-hidden group cursor-pointer"
              >
                <img
                  src={opt.imageUrl}
                  alt={`Design #${opt.id}: ${opt.name}`}
                  referrerPolicy="no-referrer"
                  className="w-full h-full object-contain transition-transform duration-200 group-hover:scale-[1.02]"
                />
              </button>

              <div className="p-4 flex-1 flex flex-col justify-between gap-3">
                <p className="text-xs text-slate-600 leading-relaxed">{opt.highlights}</p>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setSelectedId(opt.id)}
                    className={`flex-1 py-2 px-3 rounded-lg text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer ${
                      isSelected
                        ? 'bg-emerald-600 text-white'
                        : 'bg-slate-900 hover:bg-slate-800 text-white'
                    }`}
                  >
                    {isSelected && <Check className="w-3.5 h-3.5" aria-hidden="true" />}
                    <span>{isSelected ? `Selected Design #${opt.id}` : `Select #${opt.id}`}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setZoomed(opt)}
                    className="py-2 px-3 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold cursor-pointer"
                  >
                    Zoom
                  </button>
                </div>
              </div>
            </article>
          );
        })}
      </div>

      {zoomed && (
        <div
          className="fixed inset-0 z-50 bg-slate-950/80 p-4 sm:p-8 flex items-center justify-center"
          onClick={() => setZoomed(null)}
        >
          <div
            className="bg-white rounded-2xl max-w-2xl w-full max-h-[92vh] overflow-hidden flex flex-col shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between gap-3">
              <div>
                <div className="text-sm font-bold text-slate-900">
                  Design #{zoomed.id} — {zoomed.name}
                </div>
                <div className="text-xs text-slate-500">{zoomed.tagline}</div>
              </div>
              <button
                type="button"
                onClick={() => setZoomed(null)}
                aria-label="Close zoom preview"
                className="p-2 rounded-lg text-slate-500 hover:bg-slate-100 cursor-pointer"
              >
                <X className="w-5 h-5" aria-hidden="true" />
              </button>
            </div>
            <div className="p-4 bg-slate-100 overflow-auto flex items-center justify-center flex-1">
              <img
                src={zoomed.imageUrl}
                alt={`Full preview of Design #${zoomed.id}: ${zoomed.name}`}
                referrerPolicy="no-referrer"
                className="max-h-[76vh] w-auto object-contain rounded-lg shadow-sm"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
