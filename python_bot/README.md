# SMMVault Prime — Enterprise Telegram SMM Reseller Bot

Production-ready Python Telegram Bot featuring:
- **App-First 3-Level Service Menu + Best Sellers**: Social App (Telegram, Instagram, YouTube, Facebook, TikTok, WhatsApp, Twitter/X, Snapchat, Threads, Spotify, Discord, LinkedIn, More Apps) -> Sub-Service Type -> Synced SMMVault Packages, plus Admin-pinned **Best Sellers** & **Hide Services**.
- **Strictly Read-Only SMMVault Integration + Per-App Margins**: Only calls `action=services` to sync catalog & base prices. Zero automated order execution — customize Global Margin % or set custom **Per-App Margins** per social platform.
- **FamGateway Zero-Fee Automated UPI**: Local crisp QR PNG, HTTPS Checkout button, **Live Animated Payment Detection Progress Bar**, and automatic **Official PNG Photo Receipt + A4 PDF Invoice** delivery.
- **Fractional Referral ₹ + VIP Auto-Discount Tiers**: Admin sets exact fractional ₹ per referral (e.g. `0.2`, `0.3`, `0.5`, `1` ₹), VIP Referral Limit + unlocked Discount %, AND Reseller Deposit Target + Discount %.
- **1-Tap Re-Order & 1-Tap Refill Request**: Customers repeat any past order in 1 tap and submit refill requests on completed refill-eligible orders directly to Admins.
- **Premium Quoted Help & Guide Menu**: Multi-tab HTML quoted interactive guide with 3D custom emojis covering UPI Deposits, Ordering, Live Referral/VIP Discounts, and Refill Policy.
- **Daily Auto Profit Report (11:59 PM IST) + Logs + Memory Revive (`.json`)**: Automated daily IST profit summary posted to your Log Channel + manual 1-tap trigger + full database export/revive.
- **24/7 EC2 Auto-Restart (`systemd`)**: Included `install_service.sh` keeps the bot online 24/7 even after closing SSH or EC2 reboot!

## Quick Setup / EC2 Update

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

## Run 24/7 Forever on EC2 (Auto-Restart on Reboot/Crash)

```bash
cd ~/SMMbyLAKSHMAN/python_bot
bash install_service.sh
```

Check live logs anytime: `sudo journalctl -u smmvault-bot -f`

## Post-Start Admin Setup Checklist
1. Open your bot and send `/admin`.
2. Go to **Orders & Catalog -> Sync SMMVault Catalog Now**, set **Per-App Margins**, and pin top packages in **Pin / Hide Services**.
3. Go to **Economy & Promos -> Referral & VIP Discounts** to configure fractional ₹/ref (e.g. `0.3`), VIP Referral Limit, VIP Discount %, and Reseller Deposit Tier %.
4. Go to **Logs & Backup -> Set Log Channel** to enable live action logs and the **11:59 PM IST Daily Profit Report**.
5. Use `/getemoji` on any Telegram Premium animated emoji to grab its ID and paste it inside **Broadcast & UI -> Edit 3D Custom Emojis**.
