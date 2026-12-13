import test from 'node:test';
import assert from 'node:assert/strict';
import {
  calculateOrderTotal,
  calculateSellingRate,
  coinsToInr,
  inrToCoins,
  revalueWalletBalance,
  validateOrderInput,
} from './botEngine';
import { buildPythonBotFiles } from './pythonTemplates';
import { buildZipArchive } from './zipBuilder';
import { DEFAULT_BOT_CONFIG, SMMVAULT_SAMPLE_SERVICES } from '../data/smmvaultServices';

test('inrToCoins and coinsToInr convert cleanly at dynamic exchange rates', () => {
  assert.equal(inrToCoins(100, 130), 13000);
  assert.equal(inrToCoins(50, 130), 6500);
  assert.equal(inrToCoins(100, 150), 15000);
  assert.equal(coinsToInr(13000, 130), 100);
  assert.equal(coinsToInr(7500, 150), 50);
});

test('revalueWalletBalance preserves exact INR purchasing power when Coin price increases or decreases', () => {
  // Coin price increased: ₹100 = 13,000 Coins -> ₹100 = 10,000 Coins (fewer coins per ₹100 -> wallet coins decrease)
  assert.equal(revalueWalletBalance(13000, 130, 100), 10000);
  assert.equal(revalueWalletBalance(32500, 130, 100), 25000);

  // Coin price decreased: ₹100 = 13,000 Coins -> ₹100 = 20,000 Coins (more coins per ₹100 -> wallet coins increase)
  assert.equal(revalueWalletBalance(13000, 130, 200), 20000);
  assert.equal(revalueWalletBalance(32500, 130, 200), 50000);

  // Round-trip & zero balance safety
  const down = revalueWalletBalance(32500, 130, 100);
  assert.equal(revalueWalletBalance(down, 100, 130), 32500);
  assert.equal(revalueWalletBalance(0, 130, 200), 0);
});

test('calculateSellingRate applies profit margin, currency multiplier, and live coins rate accurately', () => {
  const inr = calculateSellingRate(100, 35, 1.0, 130);
  assert.equal(inr.providerRateInr, 100);
  assert.equal(inr.sellingRateInr, 135);
  assert.equal(inr.sellingRateCoins, 17550);
  assert.equal(inr.profitPer1k, 35);

  const usdConverted = calculateSellingRate(1.0, 25, 84.0, 130);
  assert.equal(usdConverted.providerRateInr, 84);
  assert.equal(usdConverted.sellingRateInr, 105);
  assert.equal(usdConverted.sellingRateCoins, 13650);
  assert.equal(usdConverted.profitPer1k, 21);

  // Negative margin clamps safely to 0%
  const clamped = calculateSellingRate(50, -15, 1.0, 130);
  assert.equal(clamped.sellingRateInr, 50);
  assert.equal(clamped.sellingRateCoins, 6500);
  assert.equal(clamped.profitPer1k, 0);
});

test('calculateOrderTotal computes exact provider cost, customer INR & Coins charge, and net profit', () => {
  const order = calculateOrderTotal(62.0, 35, 1000, 1.0, 130);
  assert.equal(order.providerCost, 62.0);
  assert.equal(order.chargedAmount, 83.7);
  assert.equal(order.chargedCoins, 10881);
  assert.equal(order.profit, 21.7);

  // Dynamic rate change to 150 Coins/INR (₹100 = 15,000 Coins)
  const half = calculateOrderTotal(62.0, 50, 500, 1.0, 150);
  assert.equal(half.providerCost, 31.0);
  assert.equal(half.chargedAmount, 46.5);
  assert.equal(half.chargedCoins, 6975);
  assert.equal(half.profit, 15.5);
});

test('validateOrderInput enforces URL format, min/max quantity, and Coin wallet balance', () => {
  const svc = SMMVAULT_SAMPLE_SERVICES[0]; // min 100, max 100000, rate 62 -> 10881 coins for 1000 qty

  assert.equal(
    validateOrderInput(svc, 'not-a-link', 1000, 50000, DEFAULT_BOT_CONFIG).valid,
    false,
  );
  assert.equal(
    validateOrderInput(svc, 'https://instagram.com/user', 50, 50000, DEFAULT_BOT_CONFIG).valid,
    false,
  );
  assert.equal(
    validateOrderInput(svc, 'https://instagram.com/user', 1000, 5000, DEFAULT_BOT_CONFIG).valid,
    false,
  );
  assert.equal(
    validateOrderInput(svc, 'https://instagram.com/user', 1000, 13000, DEFAULT_BOT_CONFIG).valid,
    true,
  );
  assert.equal(
    validateOrderInput(svc, '@valid_handle', 500, 6500, DEFAULT_BOT_CONFIG).valid,
    true,
  );
});

test('buildPythonBotFiles generates 15-file enterprise bundle with Dynamic Coins Economy, Deposit Packs, DM /update auto-pull & restart, and strictly read-only SMMVault', () => {
  const customConfig = {
    ...DEFAULT_BOT_CONFIG,
    marginPercent: 45,
    coinsPerInr: 150,
    coinName: 'Credits',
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

  // Dynamic Coins / Credits Economy & One-Time Safe Migration
  assert.match(dbPy, /coins_per_inr/);
  assert.match(dbPy, /deposit_packs_json/);
  assert.match(dbPy, /coins_credited/);
  assert.match(dbPy, /charged_coins/);
  assert.match(dbPy, /_migrate_inr_to_coins_if_needed/);
  assert.match(dbPy, /update_coins_per_inr/);
  assert.match(dbPy, /fair_revalue_wallets/);
  assert.match(smmSync, /calculate_order_pricing_coins/);
  assert.match(adminPy, /adm:coin_settings/);
  assert.match(adminPy, /adm:set_coin_rate/);
  assert.match(adminPy, /adm:toggle_fair_reval/);
  assert.match(adminPy, /adm:notify_reval/);
  assert.match(adminPy, /adm:set_dep_packs/);
  assert.match(adminPy, /adm:set_coin_name/);
  assert.match(receiptPy, /coins_credited/);

  // Bot DM /update Self-Updater with anti-loop offset persistence & syntax check
  assert.match(botPy, /run_self_update/);
  assert.match(botPy, /git.*pull/);
  assert.match(botPy, /py_compile/);
  assert.match(botPy, /os\.execv/);
  assert.match(botPy, /last_update_id/);
  assert.match(botPy, /pending_update_chat_id/);
  assert.match(adminPy, /adm:git_update/);

  // Existing enterprise features intact
  assert.match(dbPy, /vip_ref_discount_pct/);
  assert.match(dbPy, /app_margins_json/);
  assert.match(dbPy, /get_daily_report_stats/);
  assert.match(botPy, /menu:bestsellers/);
  assert.match(botPy, /menu:help/);
  assert.match(botPy, /reorder:/);
  assert.match(botPy, /refill:/);
  assert.match(botPy, /daily_report_loop/);
  assert.match(systemdSh, /SERVICE_NAME="smmvault-bot"/);
  assert.match(systemdSh, /Restart=always/);
  assert.match(receiptPy, /generate_receipt_files/);
  assert.match(backupPy, /export_full_memory_json/);
  assert.match(backupPy, /restore_full_memory_json/);
  assert.match(catalogPy, /classify_service/);
  assert.match(adminPy, /adm:pow_tog:/);
  assert.match(reqs, /famgateway>=1\.0\.4/);
  assert.match(reqs, /qrcode>=/);
  assert.match(reqs, /Pillow>=/);
  assert.match(uiTheme, /icon_custom_emoji_id/);
  assert.match(uiTheme, /"primary", "success", "danger"/);
  assert.match(uiTheme, /<blockquote>/);
  assert.match(uiTheme, /<tg-emoji emoji-id=/);

  // New enterprise upgrades: strict classifier, bonus tiers, flash sales, daily check-in, Diamond Store, user gift buy, coin transfers, favorites, bulk multi-link, & Log Channel order dispatch
  assert.match(catalogPy, /_detect_app_strict/);
  assert.doesNotMatch(catalogPy, /"insta",/);
  assert.match(dbPy, /deposit_bonus_tiers_json/);
  assert.match(dbPy, /calculate_deposit_coins_breakdown/);
  assert.match(dbPy, /claim_daily_checkin/);
  assert.match(dbPy, /set_flash_offer/);
  assert.match(dbPy, /diamond_services/);
  assert.match(dbPy, /create_diamond_order/);
  assert.match(dbPy, /buy_gift_code_from_wallet/);
  assert.match(dbPy, /transfer_coins/);
  assert.match(dbPy, /toggle_favorite/);
  assert.match(dbPy, /set_order_log_msg_id/);
  assert.match(adminPy, /adm:dep_tiers/);
  assert.match(adminPy, /adm:flash_setup_deposit/);
  assert.match(adminPy, /adm:flash_setup_discount/);
  assert.match(adminPy, /adm:flash_skip_heading/);
  assert.match(adminPy, /adm:checkin_menu/);
  assert.match(adminPy, /adm:transfer_menu/);
  assert.match(adminPy, /adm:dstore_list/);
  assert.match(adminPy, /adm:ord_view:/);
  assert.match(adminPy, /_build_log_order_card/);
  assert.match(botPy, /menu:dstore/);
  assert.match(botPy, /menu:favorites/);
  assert.match(botPy, /menu:checkin/);
  assert.match(botPy, /menu:buy_gift/);
  assert.match(botPy, /menu:transfer/);
  assert.match(botPy, /bulk:confirm/);
  assert.match(botPy, /_dispatch_order_to_log_channel/);
  assert.doesNotMatch(botPy, /_alert_admins_new_order/);
  assert.match(configPy, /"diamond":\s*\("5472164874886846699"/);
  assert.match(configPy, /EMOJI_LOCATIONS/);
  assert.match(uiTheme, /upgrade_inline_emojis/);
  assert.match(uiTheme, /_infer_btn_icon/);
  assert.match(dbPy, /_upgrade_legacy_emojis_if_needed/);
  assert.match(dbPy, /def reset_emoji_slot/);
  assert.match(dbPy, /def reset_all_emojis/);
  assert.match(adminPy, /Edit All Bot Emojis/);
  assert.match(adminPy, /adm:emoji_reset_one:/);
  assert.match(adminPy, /adm:logo_preview/);
  assert.match(adminPy, /def _parse_emoji_input/);
  assert.match(adminPy, /EMOJI_LOCATIONS\.get/);

  // Crimson Carbon Pro PNG/PDF receipt: no FamGateway text, top Admin Brand Logo, Customer Telegram DP & zero-tofu multi-script Unicode engine
  assert.doesNotMatch(receiptPy, /FAMGATEWAY/i);
  assert.match(receiptPy, /_read_ttf_cmap/);
  assert.match(receiptPy, /_segment_unicode_runs/);
  assert.match(receiptPy, /user_photo_bytes/);
  assert.match(receiptPy, /_make_carbon_background/);
  assert.match(botPy, /get_user_profile_photo_id/);
  assert.match(botPy, /user_photo_bytes=buyer_photo_bytes/);
  assert.match(botPy, /https:\/\/t\.me\/\{sup_u\}/);
  assert.match(adminPy, /adm:set_support/);
  assert.match(dbPy, /def set_support_username/);
  assert.match(dbPy, /_migrate_legacy_support_placeholder/);
  assert.equal(DEFAULT_BOT_CONFIG.supportUsername, 'lakshmanX');

  // 18 Granular Split Admin Powers, default hidden Telegram services (#12624, #12928), and zero doubled Coins labels
  for (const key of ['coins_economy', 'deposit_tiers', 'flash_offers', 'checkin', 'transfers', 'diamond_store']) {
    assert.match(configPy, new RegExp(`"${key}"`));
    assert.match(adminPy, new RegExp(`self\\._can\\(user_id, "${key}"\\)`));
  }
  assert.doesNotMatch(adminPy, /All 12 Powers|\/12 Powers/);
  assert.match(configPy, /DEFAULT_HIDDEN_SERVICES:\s*list\[int\]\s*=\s*\[12624,\s*12928\]/);
  assert.match(dbPy, /def _apply_default_hidden_services/);
  assert.match(dbPy, /def is_service_hidden/);
  assert.match(dbPy, /def get_all_app_counts/);
  assert.match(dbPy, /def list_all_services_by_app_sub/);
  assert.match(dbPy, /def search_all_services/);
  assert.match(adminPy, /adm:hide_apps/);
  assert.match(adminPy, /adm:hide_search/);
  assert.match(adminPy, /adm:hide_list:0/);
  assert.match(adminPy, /adm:hide_tog:/);
  assert.match(adminPy, /action == "quick_hide"/);
  assert.match(botPy, /adm:quick_hide:/);
  assert.match(botPy, /Admin: Hide from Users/);
  assert.match(botPy, /self\.db\.is_service_hidden/);
  assert.match(dbPy, /"start_intro_duration":\s*"5\.0"/);
  assert.match(dbPy, /def get_start_intro_config/);
  assert.match(dbPy, /def set_start_intro_duration/);
  assert.match(adminPy, /adm:intro_duration/);
  assert.match(adminPy, /adm:intro_preview/);
  assert.match(adminPy, /adm:intro_reset/);
  assert.match(adminPy, /def _serialize_intro_html/);
  assert.match(botPy, /async def _preload_user_pfp/);
  assert.match(botPy, /asyncio\.create_task\(self\._preload_user_pfp\(user_id\)\)/);
  assert.match(botPy, /preloaded_dp_id=preloaded_dp_id/);
  assert.match(byPath.get('telegram_api.py') || '', /"chat_join_request"/);
  assert.match(byPath.get('telegram_api.py') || '', /"chat_member"/);
  assert.match(dbPy, /CREATE TABLE IF NOT EXISTS fsub_join_requests/);
  assert.match(dbPy, /def record_fsub_join_request/);
  assert.match(dbPy, /def has_fsub_join_request/);
  assert.match(botPy, /async def handle_chat_join_request/);
  assert.match(botPy, /elif "chat_join_request" in upd:/);
  assert.match(botPy, /self\.db\.has_fsub_join_request/);
  assert.doesNotMatch(botPy, /config\.fmt_coins\([^)]+\)\s+\{.*cn|config\.fmt_coins\([^)]+\)\s+\{self\.db\.get_coin_name\(\)\}/);

  // Reflects dynamic config values
  assert.match(configPy, /DEFAULT_MARGIN_PERCENT.*45/);
  assert.match(configPy, /DEFAULT_COINS_PER_INR.*150/);
  assert.match(configPy, /DEFAULT_COIN_NAME.*Credits/);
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
