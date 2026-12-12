# SMMVault Prime — Premium Python Telegram SMM Reseller Bot

A production-ready Telegram Reseller Bot designed for **SMMVault** (strictly read-only catalog sync, zero automated ordering) with **FamGateway Zero-Fee Automated UPI Payments**, **Telegram Bot API 9.4 Colored Buttons**, **3D Animated Premium Emojis**, and **Quoted Replies**.

## How It Works
1. **Read-Only SMMVault Sync**: Admin clicks **Sync SMMVault** in `/admin` to fetch live services and base rates via `action=services`. No order placement API (`action=add`) exists in this codebase.
2. **Dynamic Admin Profit Margin**: Set your margin % (default `+35%`) anytime from `/admin`. Every service rate updates immediately.
3. **Automated UPI Deposits (FamGateway)**: Users tap **Add Funds (UPI)**, scan the dynamic QR or open their UPI app, and get auto-credited in 3–5 seconds with zero gateway fees.
4. **Manual Fulfillment Queue (4–5 Hours Waiting Period)**: When a user orders, their wallet balance is deducted, they receive a quoted order receipt with a **4–5 Hours** waiting period, and you receive an instant Admin alert with Customer Link, SMMVault Service ID, Quantity, Paid Amount, Provider Cost, and Net Profit.
5. **1-Tap Complete or Refund**: After placing the order manually on `smmvault.in`, tap **Mark Completed** (or **Cancel & Refund**) in Telegram to notify the user automatically.

## Quick Setup (Python 3.10+)
```bash
pip install -r requirements.txt
cp .env.example .env
# Edit .env and add BOT_TOKEN, ADMIN_IDS, SMMVAULT_API_KEY (read-only), FAMGATEWAY_API_KEY
python bot.py
```

## Customizing 3D Animated Premium Emojis
Make sure your Bot Token is created using a Telegram Premium account. Then send `/getemoji` followed by any 3D animated custom emoji to your bot — it extracts the `custom_emoji_id` and lets you assign it to any button or message icon in one tap!
