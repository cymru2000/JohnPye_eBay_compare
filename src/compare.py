import os
import re
import sys
import json
import time
import argparse
import shutil
from datetime import datetime
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from src.config import AppConfig
from src.johnpye_scraper import JohnPyeScraper
from src.ebay_scraper import EBayScraper
from src.profit_calc import ProfitCalculator

console = Console()

def ensure_reports_dir():
    os.makedirs("reports", exist_ok=True)

def run_scan(config: AppConfig, args):
    console.print(Panel("[bold green]Step 1: Scanning John Pye Auctions[/bold green]"))
    scraper = JohnPyeScraper(config)
    
    # Apply CLI overrides to config filters if provided
    if args.hours_left is not None:
        config.filters["max_hours_left"] = args.hours_left
    if args.max_bids is not None:
        config.filters["max_bids"] = args.max_bids
    if args.max_price is not None:
        config.filters["max_current_price"] = args.max_price

    all_lots = []
    
    if args.auction_id:
        # Scan manual auction ID
        all_lots = scraper.scrape_catalog_lots(args.auction_id)
    else:
        # Auto-discover active auctions from the homepage
        active_auctions = scraper.discover_active_auctions(max_sales=5)
        if not active_auctions:
            console.print("[bold red]No active auctions found on homepage index.[/bold red]")
            return
            
        for auc in active_auctions:
            console.print(f"\n[bold blue]Auto-scanning discovered auction: {auc['title']} (ID: {auc['id']})[/bold blue]")
            lots = scraper.scrape_catalog_lots(auc["url"])
            all_lots.extend(lots)
            
    if not all_lots:
        console.print("[bold yellow]No lots scraped from catalog scans.[/bold yellow]")
        return

    # Filter lots based on criteria
    filtered_lots = scraper.filter_lots(all_lots)
    
    ensure_reports_dir()
    raw_path = os.path.join("reports", "raw_lots.json")
    with open(raw_path, "w", encoding="utf-8") as f:
        json.dump(filtered_lots, f, indent=2, ensure_ascii=False)
        
    console.print(f"\n[bold green]Scan completed successfully![/bold green] Saved [bold]{len(filtered_lots)}[/bold] filtered lots to [underline]{raw_path}[/underline]")
    
    # Display the found items in a Rich table
    table = Table(title="Filtered John Pye Lots (Ending Soon, Few Bids)")
    table.add_column("Lot #", style="cyan")
    table.add_column("Title", style="white")
    table.add_column("Current Price", style="green")
    table.add_column("Bids", style="yellow")
    table.add_column("Hours Left", style="magenta")
    table.add_column("Location", style="blue")
    
    for lot in filtered_lots[:25]: # limit display to first 25
        table.add_row(
            str(lot["lot_number"]),
            lot["title"][:50] + ("..." if len(lot["title"]) > 50 else ""),
            f"£{lot['price']:.2f}",
            str(lot["bids"]),
            f"{lot['hours_left']}h",
            lot["location"]
        )
        
    console.print(table)
    if len(filtered_lots) > 25:
        console.print(f"...and {len(filtered_lots) - 25} more lots. Check raw_lots.json for full listings.")

def run_compare(config: AppConfig, args):
    console.print(Panel("[bold green]Step 2: Cross-referencing eBay UK and Calculating Profit[/bold green]"))
    
    raw_path = os.path.join("reports", "raw_lots.json")
    cleaned_path = os.path.join("reports", "cleaned_lots.json")
    
    # Intelligent Fallback:
    # If the AI Agent has not run semantic cleaning, we copy raw_lots to cleaned_lots
    # using the original raw titles so the CLI still operates seamlessly for manual/quick runs.
    if not os.path.exists(cleaned_path) or args.step == "all":
        if not os.path.exists(raw_path):
            console.print("[bold red]Error: No scanned lots found. Please run the 'scan' step first![/bold red]")
            return
            
        console.print("[yellow]Notice: 'cleaned_lots.json' not found. Falling back to copy 'raw_lots.json' as default.[/yellow]")
        try:
            with open(raw_path, "r", encoding="utf-8") as f:
                raw_lots = json.load(f)
                
            # Fill clean_title with original title as fallback
            for lot in raw_lots:
                lot["clean_title"] = lot["title"]
                
            with open(cleaned_path, "w", encoding="utf-8") as f:
                json.dump(raw_lots, f, indent=2, ensure_ascii=False)
        except Exception as e:
            console.print(f"[bold red]Failed to create cleaned_lots.json fallback: {e}[/bold red]")
            return

    # Load cleaned lots
    try:
        with open(cleaned_path, "r", encoding="utf-8") as f:
            cleaned_lots = json.load(f)
    except Exception as e:
        console.print(f"[bold red]Error: Failed to load cleaned_lots.json ({e})[/bold red]")
        return
        
    if not cleaned_lots:
        console.print("[bold yellow]No lots to compare in cleaned_lots.json.[/bold yellow]")
        return

    # Determine seller profile type (private/business)
    seller_type = args.seller_type or config.profile.get("seller_type", "private")
    console.print(f"Applying [bold cyan]{seller_type.upper()}[/bold cyan] seller fee profile...")
    
    ebay_scraper = EBayScraper(config)
    calc = ProfitCalculator(config)
    
    analyzed_items = []
    ebay_cache = {} # Local in-memory cache to store {clean_title: ebay_stats}
    
    for index, lot in enumerate(cleaned_lots):
        clean_title = lot.get("clean_title", lot["title"])
        console.print(f"\n[bold]{index+1}/{len(cleaned_lots)}[/bold] - Cross-referencing: [bold cyan]'{clean_title}'[/bold cyan]")
        
        # Check cache to avoid duplicate network queries
        if clean_title in ebay_cache:
            console.print(f"[green]✓ Using cached eBay UK sold stats for: '{clean_title}'[/green]")
            ebay_stats = ebay_cache[clean_title]
        else:
            # Search eBay UK sold listings
            ebay_stats = ebay_scraper.search_sold_listings(clean_title)
            ebay_cache[clean_title] = ebay_stats
            # Micro-sleep to avoid triggering eBay blocks (only on actual network hits!)
            time.sleep(1.5)
        
        if not ebay_stats.get("success") or ebay_stats.get("count") == 0:
            console.print("[yellow]No matching completed sold listings found on eBay UK. Skipping to avoid risk.[/yellow]")
            continue
            
        # Calculate profits
        result = calc.calculate_net_profit(lot, ebay_stats, seller_type)
        analyzed_items.append(result)

    # Filter opportunities by target margins
    min_profit = args.min_profit
    min_roi = args.min_roi
    
    profitable_items = []
    for item in analyzed_items:
        if item["net_profit"] >= min_profit and item["roi_percentage"] >= min_roi:
            profitable_items.append(item)
            
    # Sort opportunities: highest net profit first!
    profitable_items.sort(key=lambda x: x["net_profit"], reverse=True)
    
    # Save outputs
    ensure_reports_dir()
    json_report_path = os.path.join("reports", "final_report.json")
    with open(json_report_path, "w", encoding="utf-8") as f:
        json.dump(profitable_items, f, indent=2, ensure_ascii=False)
        
    md_report_path = os.path.join("reports", "final_report.md")
    write_markdown_report(md_report_path, profitable_items, seller_type, min_profit, min_roi)
    
    console.print(Panel(
        f"[bold green]Profit comparison scan complete![/bold green]\n"
        f"Analyzed: [bold]{len(analyzed_items)}[/bold] items\n"
        f"Profitable deals found (Profit >= £{min_profit}, ROI >= {min_roi}%): [bold]{len(profitable_items)}[/bold]\n"
        f"JSON Saved to: [underline]{json_report_path}[/underline]\n"
        f"Markdown Report Saved to: [underline]{md_report_path}[/underline]"
    ))
    
    # Print top opportunities
    if profitable_items:
        table = Table(title="Top Flipping Opportunities Found (Sorted by Net Profit)")
        table.add_column("Lot #", style="cyan")
        table.add_column("Clean Title", style="white")
        table.add_column("Total Purchase Cost", style="red")
        table.add_column("eBay Sold Price", style="green")
        table.add_column("Sold Count", style="yellow")
        table.add_column("Net Profit", style="green", justify="right")
        table.add_column("ROI %", style="magenta", justify="right")
        
        for item in profitable_items[:15]: # display top 15
            table.add_row(
                str(item["lot_number"]),
                item["title"][:40] + ("..." if len(item["title"]) > 40 else ""),
                f"£{item['total_outgoings']:.2f}",
                f"£{item['ebay_market_price']:.2f}",
                str(item["ebay_sold_count"]),
                f"£{item['net_profit']:.2f}",
                f"{item['roi_percentage']:.1f}%"
            )
        console.print(table)
    else:
        console.print("[bold yellow]No items met your criteria of minimum profit/ROI. Adjust filters or try a different catalog.[/bold yellow]")

def write_markdown_report(filepath: str, items: list, seller_type: str, min_profit: float, min_roi: float):
    """
    Generates a beautifully formatted Markdown report with comparison tables
    and invoice breakdown matrices.
    """
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(f"# John Pye to eBay UK Arbitrage Scan Report\n\n")
        f.write(f"* **Scan Timestamp:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"* **Seller Fee Profile:** {seller_type.upper()}\n")
        f.write(f"* **Opportunity Thresholds:** Net Profit >= £{min_profit:.2f}, ROI >= {min_roi:.1f}%\n")
        f.write(f"* **Total profitable deals discovered:** {len(items)}\n\n")
        
        if not items:
            f.write("> [!WARNING]\n")
            f.write("> No lots met the specified profit or ROI thresholds in this scan.\n")
            return
            
        f.write("## 🏆 Top Arbitrage Opportunities\n\n")
        f.write("| Rank | Lot # | Product Description | J Pye Cost | Est. Sold Price | Sold Count | Est. Net Profit | ROI % | Links |\n")
        f.write("| :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :--- |\n")
        
        for index, item in enumerate(items):
            jp_url = item["url"]
            # Generate a clickable search query link for eBay sold
            query_enc = urllib.parse.quote(item["title"])
            ebay_url = f"https://www.ebay.co.uk/sch/i.html?_nkw={query_enc}&LH_Sold=1&LH_Complete=1"
            
            links_md = f"[John Pye]({jp_url}) / [eBay Sold]({ebay_url})"
            f.write(f"| {index+1} | {item['lot_number']} | **{item['title']}** | £{item['total_outgoings']:.2f} | £{item['ebay_market_price']:.2f} | {item['ebay_sold_count']} ({item['ebay_demand']}) | **£{item['net_profit']:.2f}** | **{item['roi_percentage']:.1f}%** | {links_md} |\n")
            
        f.write("\n---\n\n")
        f.write("## 📊 Detailed Deal Analysis Breakdown\n\n")
        
        for index, item in enumerate(items[:10]): # write deep breakdown for top 10
            f.write(f"### {index+1}. Lot {item['lot_number']} - {item['title']}\n\n")
            f.write(f"* **Saleroom Location:** {item['location']}\n")
            f.write(f"* **Direct Deal Link:** [View John Pye Listing]({item['url']})\n\n")
            
            jp_inv = item["john_pye_invoice"]
            ebay_fees = item["ebay_fees"]
            
            f.write("#### 💰 Cost & Fee Breakdown Matrix\n\n")
            f.write("| Phase | Cost Component | Amount | Notes |\n")
            f.write("| :--- | :--- | :---: | :--- |\n")
            f.write(f"| **John Pye** | Hammer Price (Winning Bid) | £{jp_inv['hammer_price']:.2f} | Current catalog bid |\n")
            f.write(f"| | Buyer's Premium (25%) | £{jp_inv['buyer_premium']:.2f} | Auction house premium |\n")
            f.write(f"| | VAT on Premium (20%) | £{jp_inv['premium_vat']:.2f} | UK VAT on services |\n")
            f.write(f"| | VAT on Hammer (20%) | £{jp_inv['hammer_vat']:.2f} | " + ("Standard VAT applied" if jp_inv['hammer_vat'] > 0 else "VAT-free lot") + " |\n")
            f.write(f"| | Shipping Postage (+VAT) | £{jp_inv['delivery_inc_vat']:.2f} | Incl. 20% VAT on delivery |\n")
            f.write(f"| **eBay UK** | Platform Selling Fees | £{ebay_fees['total_ebay_fees']:.2f} | " + (f"Business: FVF + £0.30 + VAT" if seller_type == "business" else "Private seller 0% promotion") + " |\n")
            f.write(f"| | Delivery Cost to Buyer | £{item['shipping_to_buyer_cost']:.2f} | Configured default label cost |\n")
            f.write(f"| **Summary** | **Total Investment Required** | **£{item['total_outgoings']:.2f}** | **Total capital outlay** |\n")
            f.write(f"| | **Est. Market Selling Price** | **£{item['ebay_market_price']:.2f}** | **Median historical eBay sold value** |\n")
            f.write(f"| | [bold green]Est. Net Clean Profit[/bold green] | **£{item['net_profit']:.2f}** | **Net clean cash return** |\n")
            f.write(f"| | **Estimated ROI** | **{item['roi_percentage']:.1f}%** | **Return on Capital** |\n\n")
            f.write("---\n\n")

def main():
    parser = argparse.ArgumentParser(description="John Pye Auctions to eBay UK Arbitrage Finder")
    parser.add_argument("--step", choices=["scan", "compare", "all"], default="all", help="Pipeline step to execute (scan catalog or compare/calculate)")
    parser.add_argument("--auction-id", type=str, help="Specific John Pye Auction ID to scan (skips auto-discovery)")
    parser.add_argument("--seller-type", choices=["private", "business"], help="Override default seller fee profile")
    parser.add_argument("--hours-left", type=int, help="Filter: max hours left on the auction (default 24)")
    parser.add_argument("--max-bids", type=int, help="Filter: max bids on the lot (default 3)")
    parser.add_argument("--max-price", type=float, help="Filter: max bid price of the lot (default £100)")
    parser.add_argument("--min-profit", type=float, default=20.0, help="Minimum net profit in GBP (default £20)")
    parser.add_argument("--min-roi", type=float, default=20.0, help="Minimum ROI percentage (default 20%)")
    
    args = parser.parse_args()
    
    config = AppConfig()
    
    if args.step in ["scan", "all"]:
        run_scan(config, args)
        
    if args.step in ["compare", "all"]:
        run_compare(config, args)

if __name__ == "__main__":
    main()
