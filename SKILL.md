---
name: johnpye-ebay-compare
description: >
  Scrapes active John Pye auctions, cleans lot titles semantically using the
  calling agent's LLM, cross-references completed sold prices on eBay UK,
  and calculates standard UK arbitrage margins (ROI and net profits after fees).
---

# John Pye & eBay UK Arbitrage Compare Tool

This skill coordinates browser automation and mathematical calculations to identify high-margin retail arbitrage opportunities. It is designed to be executed in a multi-step pipeline where the calling AI Agent performs semantic product resolution.

## Prerequisites

1.  **`uv`**: Ensure the modern Python package manager `uv` is available on the system PATH.
2.  **Environment Setup**: Install dynamic Playwright browser drivers before running:
    ```bash
    uv run playwright install chromium
    ```

## Core Agent Workflow

You must execute the following 3-step pipeline to find arbitrage opportunities:

### Step 1: Scan active John Pye catalog lots
Search the John Pye homepage for live auctions, or target a specific catalog ID. This fetches items matching standard filters: auction ending in < 24 hours, < 3 bids, and current bid < £100.
```bash
# Auto-scan live catalogs:
uv run src/compare.py --step scan

# Scan specific catalog (e.g. ID 5678):
uv run src/compare.py --step scan --auction-id 5678
```
This writes the matching listings to `reports/raw_lots.json` containing `title`, `price`, `hours_left`, `bids`, `location`, `vat_on_hammer`, and `delivery_fee_ex_vat`.

---

### Step 2: Semantic Title Cleaning (LLM Tool Call)
Read the generated `reports/raw_lots.json`. You must parse and translate each messy auction description into a clean product search term to query eBay. 

**LLM Prompt for Agent:**
> Parse the following list of raw John Pye lot titles. Clean each description to extract ONLY the exact brand, model, and primary specification. Remove keywords like "Salvage", "Raw Return", "Lock", "Box of X", "Lot", condition notes, and duplicate numbers.
>
> **Examples:**
> - *"Xbox Series X 1TB Console - Power On Test (Salvage)"* ➡️ `"Xbox Series X 1TB"`
> - *"Apple iPad 10.2 9th Gen 64GB Grey - Powers On - Minor Scratches"* ➡️ `"Apple iPad 9th Gen 64GB"`
> - *"Lot 45: GHD Gold Professional Hair Styler (Tested - Working)"* ➡️ `"GHD Gold Hair Styler"`
>
> Write the identical objects back to a new file `reports/cleaned_lots.json`, but add a new key `"clean_title"` containing the clean product query.

Ensure `reports/cleaned_lots.json` has the correct format before proceeding.

---

### Step 3: Compare Sold Prices on eBay UK
Query eBay UK sold history using the clean search terms, calculate median pricing, and compound UK-specific tax and platform fees.
```bash
# Standard run (assuming Private seller account - 0% fees in UK):
uv run src/compare.py --step compare --seller-type private

# Run as an eBay Business seller account:
uv run src/compare.py --step compare --seller-type business
```

Options:
*   `--min-profit <float>`: Filter results with net profits less than value (default: `20.0`)
*   `--min-roi <float>`: Filter results with ROI less than percentage (default: `20.0`)

This compiles a full JSON audit to `reports/final_report.json` and a visually rich report to `reports/final_report.md` sorting opportunities by highest estimated net profit.

---

## Data Schemas

### Clean Lots Input (`reports/cleaned_lots.json`)
```json
[
  {
    "lot_id": "12345",
    "lot_number": "15",
    "title": "Nintendo Switch OLED Model Neon Blue/Red (Tested)",
    "clean_title": "Nintendo Switch OLED Neon",
    "url": "https://www.johnpyeauctions.co.uk/buyer/lot/12345",
    "price": 45.0,
    "bids": 1,
    "hours_left": 14.5,
    "location": "John Pye Nottingham",
    "vat_on_hammer": true,
    "delivery_fee_ex_vat": 7.99
  }
]
```

### Final Profitable Report (`reports/final_report.json`)
```json
[
  {
    "lot_id": "12345",
    "lot_number": "15",
    "title": "Nintendo Switch OLED Model Neon Blue/Red (Tested)",
    "url": "https://www.johnpyeauctions.co.uk/buyer/lot/12345",
    "location": "John Pye Nottingham",
    "purchase_price": 45.0,
    "john_pye_invoice": {
      "hammer_price": 45.0,
      "buyer_premium": 11.25,
      "premium_vat": 2.25,
      "hammer_vat": 9.0,
      "delivery_ex_vat": 7.99,
      "delivery_inc_vat": 9.59,
      "total_invoice_cost": 77.09
    },
    "ebay_market_price": 185.0,
    "ebay_sold_count": 24,
    "ebay_demand": "High",
    "ebay_fees": {
      "fvf_fee": 0.0,
      "fixed_fee": 0.0,
      "regulatory_fee": 0.0,
      "vat_on_fees": 0.0,
      "total_ebay_fees": 0.0
    },
    "shipping_to_buyer_cost": 3.99,
    "total_outgoings": 81.08,
    "net_profit": 103.92,
    "roi_percentage": 134.8
  }
]
```
