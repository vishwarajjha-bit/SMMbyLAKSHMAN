import test from 'node:test';
import assert from 'node:assert/strict';
import {
  calculateOrderTotal,
  calculateSellingRate,
  validateOrderInput,
} from './botEngine';
import { buildPythonBotFiles } from './pythonTemplates';
import { buildZipArchive } from './zipBuilder';
import { DEFAULT_BOT_CONFIG, SMMVAULT_SAMPLE_SERVICES } from '../data/smmvaultServices';

test('calculateSellingRate applies profit margin and currency multiplier accurately', () => {
  const inr = calculateSellingRate(100, 35, 1.0);
  assert.equal(inr.providerRateInr, 100);
  assert.equal(inr.sellingRateInr, 135);
  assert.equal(inr.profitPer1k, 35);

  const usdConverted = calculateSellingRate(1.0, 25, 84.0);
  assert.equal(usdConverted.providerRateInr, 84);
  assert.equal(usdConverted.sellingRateInr, 105);
  assert.equal(usdConverted.profitPer1k, 21);

  // Negative margin clamps safely to 0%
  const clamped = calculateSellingRate(50, -15, 1.0);
  assert.equal(clamped.sellingRateInr, 50);
  assert.equal(clamped.profitPer1k, 0);
});

test('calculateOrderTotal computes exact provider cost, customer charge, and net profit', () => {
  const order = calculateOrderTotal(62.0, 35, 1000, 1.0);
  assert.equal(order.providerCost, 62.0);
  assert.equal(order.chargedAmount, 83.7);
  assert.equal(order.profit, 21.7);

  const half = calculateOrderTotal(62.0, 50, 500, 1.0);
  assert.equal(half.providerCost, 31.0);
  assert.equal(half.chargedAmount, 46.5);
  assert.equal(half.profit, 15.5);
});

test('validateOrderInput enforces URL format, min/max quantity, and wallet balance', () => {
  const svc = SMMVAULT_SAMPLE_SERVICES[0]; // min 100, max 100000, rate 62

  assert.equal(
    validateOrderInput(svc, 'not-a-link', 1000, 500, DEFAULT_BOT_CONFIG).valid,
    false,
  );
  assert.equal(
    validateOrderInput(svc, 'https://instagram.com/user', 50, 500, DEFAULT_BOT_CONFIG).valid,
    false,
  );
  assert.equal(
    validateOrderInput(svc, 'https://instagram.com/user', 1000, 10, DEFAULT_BOT_CONFIG).valid,
    false,
  );
  assert.equal(
    validateOrderInput(svc, 'https://instagram.com/user', 1000, 100, DEFAULT_BOT_CONFIG).valid,
    true,
  );
  assert.equal(
    validateOrderInput(svc, '@valid_handle', 500, 100, DEFAULT_BOT_CONFIG).valid,
    true,
  );
});

test('buildPythonBotFiles generates 15-file enterprise bundle with Best Sellers, fractional referral/VIP tiers, per-app margins, Help Guide, refill/re-order, daily report & 24/7 systemd script', () => {
  const customConfig = {
    ...DEFAULT_BOT_CONFIG,
    marginPercent: 45,
    waitingPeriodText: '4–5 Hours',
  };
  const files = buildPythonBotFiles(customConfig);
  assert.equal(files.length, 15);

  const byPath = new Map(files.map((f) => [f.path, f.content]));
  const smmSync = byPath.get('smm_sync.py') || '';
  const payment = byPath.get('payment.py') || '';
  const uiTheme = byPath.get('ui_theme.py') || '';
  const botPy = byPath.get('bot.py') || '';
  const adminPy = byPath.get('admin_handlers.py') || '';
  const catalogPy = byPath.get('catalog_tree.py') || '';
  const receiptPy = byPath.get('receipt_gen.py') || '';
  const backupPy = byPath.get('memory_backup.py') || '';
  const dbPy = byPath.get('database.py') || '';
  const configPy = byPath.get('config.py') || '';
  const reqs = byPath.get('requirements.txt') || '';
  const systemdSh = byPath.get('install_service.sh') || '';

  // Strictly read-only: has action=services, MUST NOT execute orders with action=add
  assert.match(smmSync, /"action":\s*"services"/);
  assert.doesNotMatch(smmSync, /"action":\s*"add"/);
  assert.doesNotMatch(botPy, /"action":\s*"add"/);
  assert.doesNotMatch(adminPy, /"action":\s*"add"/);

  // Official FamGateway PyPI SDK + live progress bar + HTTPS checkout (never upi:// button URL)
  assert.match(payment, /from famgateway import FamGateway/);
  assert.match(payment, /poll_with_progress/);
  assert.match(payment, /render_upi_qr_png/);
  assert.doesNotMatch(botPy, /url=order\["upi_intent"\]/);
  assert.match(botPy, /url=order\["checkout_url"\]/);

  // New v3 business upgrades: Best Sellers, Fractional Ref + VIP Discounts, Per-App Margins, Re-Order, Refill, Help & Guide, Daily Report, 24/7 systemd
  assert.match(dbPy, /vip_ref_discount_pct/);
  assert.match(dbPy, /app_margins_json/);
  assert.match(dbPy, /get_daily_report_stats/);
  assert.match(botPy, /menu:bestsellers/);
  assert.match(botPy, /menu:help/);
  assert.match(botPy, /reorder:/);
  assert.match(botPy, /refill:/);
  assert.match(botPy, /daily_report_loop/);
  assert.match(adminPy, /adm:app_margins/);
  assert.match(adminPy, /adm:pin_hide/);
  assert.match(adminPy, /adm:ref_disc/);
  assert.match(adminPy, /adm:send_daily_report/);
  assert.match(systemdSh, /SERVICE_NAME="smmvault-bot"/);
  assert.match(systemdSh, /Restart=always/);

  // Receipt PNG + PDF & Full JSON Memory Export/Revive & App-First Catalog & Split Powers
  assert.match(receiptPy, /generate_receipt_files/);
  assert.match(backupPy, /export_full_memory_json/);
  assert.match(backupPy, /restore_full_memory_json/);
  assert.match(catalogPy, /classify_service/);
  assert.match(adminPy, /adm:pow_tog:/);
  assert.match(reqs, /famgateway>=1\.0\.4/);
  assert.match(reqs, /qrcode>=/);
  assert.match(reqs, /Pillow>=/);

  // Telegram Bot API 9.4 colored buttons, 3D custom emoji icons, and HTML blockquotes
  assert.match(uiTheme, /icon_custom_emoji_id/);
  assert.match(uiTheme, /"primary", "success", "danger"/);
  assert.match(uiTheme, /<blockquote>/);
  assert.match(uiTheme, /<tg-emoji emoji-id=/);

  // Reflects dynamic config values
  assert.match(configPy, /DEFAULT_MARGIN_PERCENT.*45/);
  assert.match(configPy, /4–5 Hours/);
});

test('buildZipArchive produces a valid PKZIP buffer containing all Python bot files', () => {
  const files = buildPythonBotFiles(DEFAULT_BOT_CONFIG);
  const zip = buildZipArchive(files.map((f) => ({ path: f.path, content: f.content })));

  // PKZIP Local File Header magic: 0x50 0x4B 0x03 0x04 ("PK\x03\x04")
  assert.equal(zip[0], 0x50);
  assert.equal(zip[1], 0x4b);
  assert.equal(zip[2], 0x03);
  assert.equal(zip[3], 0x04);
  assert.ok(zip.length > 5000);
});
