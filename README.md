# SMMVault Prime — Enterprise Telegram SMM Reseller Bot

Production-ready Python Telegram Bot featuring:
- **Dynamic Coins/Credits Economy + Fair Auto-Revaluation + Deposit Bonus Tiers**: Default `₹100 = 13,000 Coins`. Admin edits rate/packs/label, configures volume bonus tiers (`₹X+ -> +Y%`), and Fair Auto-Revalue keeps every user's exact ₹ wallet value fair when rate changes.
- **2-Mode Flash Sale / Festival Offer Mode**: Pick **Extra % Bonus on UPI Deposits** OR **Flat % Discount on Orders**, set %, optionally enter a **Custom Event Heading** (or Skip for generic Limited-Time Offer), and apply to auto-broadcast live to every member!
- **Daily Check-In Streak Rewards + User-to-User Coin Transfers + User Gift Code Buying**: Admin sets daily streak Coins, transfer fee %, and lets regular users buy shareable `GIFTXXXXXXXX` promo codes from their Coin Wallet or via Zero-Fee UPI QR.
- **Referral Free 💎 Diamonds + Exclusive Diamond Store**: Referrals reward free **Diamonds (💎)** spendable ONLY on Admin-curated Diamond Store services (Admin sets Service ID, Qty & Diamond Price).
- **Strict Platform Classifier + ⭐ Favorites + Bulk Multi-Link Orders**: Word-boundary 2-pass classifier prevents cross-app leaks (Instagram/TikTok/Facebook/YouTube), plus bookmarkable Favorites and 2–20 link Bulk Ordering.
- **Zero-Spam Log Channel Order Dispatch + Admin Pending Orders**: New orders post directly to the Log Channel with live inline action buttons (`Under Process`, `Mark Completed`, `Cancel & Refund`) synced with Admin Panel's `Pending Orders`.
- **Bot DM `/update` Self-Updater + 24/7 EC2 Auto-Restart (`systemd`)**: Send `/update` in bot DM (Super Owner) to pull from GitHub, syntax-check, and restart cleanly.

## Quick Setup / First EC2 Update

```bash
cd ~/SMMbyLAKSHMAN
git pull
source venv/bin/activate
pip install -r python_bot/requirements.txt
cd python_bot
cp -n .env.example .env
nano .env
python bot.py
```

> **From the next GitHub push onward**, you don't even need SSH — just send `/update` in your bot's DM!

## Run 24/7 Forever on EC2 (Auto-Restart on Reboot/Crash)

```bash
cd ~/SMMbyLAKSHMAN/python_bot
bash install_service.sh
```

Check live logs anytime: `sudo journalctl -u smmvault-bot -f`

## Post-Start Admin Setup Checklist
1. Open your bot and send `/admin`.
2. Go to **Economy & Promos -> Credit Rate & Deposit Packs** to customize your Coins rate (e.g. `100 13000`), quick packs, or currency label.
3. Go to **Orders & Catalog -> Sync SMMVault Catalog Now**, set **Per-App Margins**, and pin top packages in **Pin / Hide Services**.
4. Go to **Economy & Promos -> Referral & VIP Discounts** to configure Coins per referral, VIP Referral Limit, VIP Discount %, and Reseller Deposit Tier %.
5. Go to **Logs & Backup -> Set Log Channel** to enable live action logs and the **11:59 PM IST Daily Profit Report**.
