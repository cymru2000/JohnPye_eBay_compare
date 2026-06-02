# John Pye to eBay UK Profit Finder & Arbitrage CLI

This is a UK-focused retail arbitrage application designed to auto-discover flipping opportunities by cross-referencing active **John Pye Auctions (johnpyeauctions.co.uk)** lots against realized historical market values on **eBay UK (ebay.co.uk)**.

It compiles a highly accurate, compound tax-and-fee model matching actual UK shipping, Buyer's Premiums, VAT invoices, and eBay private or business seller tariffs. It is structured with a specialized agent-driven pipeline so that external AI agents can autonomously install, clean, and run profit audits.

---

## 🚀 App Architecture

The finder runs in a 3-part modular sequence:
1. **`scan` step**: Browser automation scrapes active John Pye catalogs, filters items ending soon (< 24 hours), with few bids (< 3 bids), and low prices (< £100). Saves raw lots.
2. **LLM clean step**: An AI Agent reads the raw titles, semantically strips condition keywords and lot clutter into exact product models (e.g. converting *"Apple iPad 10.2 9th Gen 64GB Grey - Powers On - Minor Scratches"* into *"Apple iPad 9th Gen 64gb"*), and saves a cleaned listing.
3. **`compare` step**: Queries eBay UK sold listings for the clean models, calculates pricing statistics (Min, Max, Avg, Median), runs the UK profit matrix, and ranks deals by highest net profit.

---

## 🛠️ Installation & Setup

This project is built using modern Python standards and uses the lightning-fast package manager **`uv`** to run scripts without manual virtual environment management.

### 1. Install `uv`
If you do not have `uv` installed, run:
* **Windows (PowerShell):**
  ```powershell
  powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
  ```
* **macOS / Linux:**
  ```bash
  curl -LsSf https://astral.sh/uv/install.sh | sh
  ```

### 2. Install Playwright browser drivers
Initialize Chromium drivers required for page automation:
```bash
uv run playwright install chromium
```

---

## 💻 CLI Usage Guide

You can run the entire comparison process end-to-end in a single automated step, or break it down into modular phases for semantic AI cleaning.

### Option A: Fully Automated End-to-End Run
Runs the scan, maps clean titles automatically using fallback titles, searches eBay UK, and outputs a complete arbitrage audit:
```bash
# Analyze all active homepage auctions (Private 0% eBay fee profile):
uv run src/compare.py --step all --seller-type private

# Target a specific John Pye Auction ID (e.g. Catalog 5678) under a Business fee profile:
uv run src/compare.py --step all --auction-id 5678 --seller-type business
```

### Option B: The Agent-First Cleaned Run (Recommended for AI Agents)
Allows an LLM brain (like an agent) to resolve messy titles for high-precision search matches:
1. **Scan John Pye for deals**:
   ```bash
   uv run src/compare.py --step scan --auction-id 5678
   ```
   *Output saved to `reports/raw_lots.json`.*
2. **Perform AI Semantic Title Clean**:
   *The AI Agent reads `reports/raw_lots.json`, strips clutter to generate exact product search queries, and writes results to `reports/cleaned_lots.json` under `"clean_title"` (see `SKILL.md` for exact prompts).*
3. **Run eBay Price Search & Profit Math**:
   ```bash
   uv run src/compare.py --step compare --seller-type private
   ```
   *Output saved to detailed `reports/final_report.json` and a visually rich report `reports/final_report.md`.*

---

## 🧮 UK Tax & Fee Calculations

The tool applies standard UK commerce math for absolute precision:

### 1. John Pye Invoice Cost
* **Buyer's Premium (BP)**: 25% of winning hammer price.
* **Premium VAT**: 20% on the buyer's premium.
* **Hammer VAT**: 20% on the hammer price (if standard VAT is applicable to the lot, otherwise 0%).
* **Postage Cost**: Scrapes dynamic delivery, falling back to **£7.99 + VAT** (£9.59 total) when not visible.
* **JP Cost Equation**: `Hammer Price + BP (25%) + BP VAT (20%) + Hammer VAT (20%) + Delivery Inc. VAT`

### 2. eBay UK Seller Fees
* **Private Account Profile**: **£0.00** (final value fees are 0% for private sellers in the UK).
* **Business Account Profile**: Calculates FVF (12.8% of total sold value), fixed transaction fee (£0.30), regulatory fee (0.35%), and standard **20% UK VAT on platform fees**.

---

## 📤 Pushing to GitHub

To point external AI agents to this project for full automated setup, push it to your GitHub repository:

1. **Initialize Git**:
   ```bash
   git init
   git add .
   git commit -m "Initial commit: John Pye & eBay UK compare tool"
   ```
2. **Create a remote repository on GitHub** and link it:
   ```bash
   git remote add origin https://github.com/YOUR_USERNAME/JohnPye_eBay_compare.git
   git branch -M main
   git push -u origin main
   ```
3. **Instruct your AI Agent**:
   Give the agent your GitHub URL. Any standard agent can read your repository, read `SKILL.md` instructions, run the `uv` setup, and operate this arbitrage engine automatically!
