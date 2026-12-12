# SMMVault Prime — Enterprise Telegram SMM Reseller Bot

Production-ready Python Telegram Bot featuring:
- **App-First 3-Level Service Menu**: Social App (Telegram, Instagram, YouTube, Facebook, TikTok, WhatsApp, Twitter/X, Snapchat, More Apps) -> Sub-Service Type (Members, Post Views, Reactions, Followers, Likes, etc.) -> Synced SMMVault Packages.
- **Strictly Read-Only SMMVault Integration**: Only calls `action=services` to sync catalog & base prices. Zero automated order execution — all orders are manually fulfilled with dynamic Profit Margin %.
- **FamGateway Zero-Fee Automated UPI**: Local crisp QR PNG, HTTPS Checkout button, **Live Animated Payment Detection Progress Bar**, and automatic **Official PNG Photo Receipt + A4 PDF Invoice** delivery.
- **Full Action Log Channel + Dedicated Backup Channel + Memory Export/Revive (`.json`)**: Every join, QR, deposit, order, status update, promo, ban & admin change is logged cleanly.
- **Enterprise Categorized Admin Control Room**: Stop/Restart Services (Maintenance Mode), Add/Remove Admins with **12 Split Granular Powers**, Force-Subscribe Manager, Promo Codes + 1-Tap Broadcast, Referral & VIP Progress, Targeted Broadcast, Paginated 3D Custom Emoji Editor, Receipt Brand Logo Upload & Factory Wipe Numpad.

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

## Post-Start Admin Setup Checklist
1. Open your bot and send `/admin`.
2. Go to **Orders & Catalog -> Sync SMMVault Catalog Now** to load and auto-categorize all services into Social App folders.
3. Go to **Logs & Backup -> Set Log Channel** and forward a message from your private Log Channel (make sure bot is Admin there).
4. Optional: Set a **Backup Channel**, enable **Auto-Backup Timer**, and upload your **Receipt Brand Logo**.
5. Use `/getemoji` on any Telegram Premium animated emoji to grab its ID and paste it inside **Broadcast & UI -> Edit 3D Custom Emojis**.
