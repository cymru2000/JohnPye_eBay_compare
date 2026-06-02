import re
import os
import time
import json
from datetime import datetime, timedelta
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from src.config import AppConfig

def clean_all_caps_title(title_text: str) -> str:
    """
    Strips out lot, location, and collection metadata by extracting the longest
    continuous sequence of uppercase words (the actual product name).
    Splits camelCase transitions (e.g. 'OnlyKITCHENAID' -> 'Only KITCHENAID') first.
    """
    # 1. Split lowercase-to-uppercase camelCase joins (e.g. 'OnlyKITCHENAID' -> 'Only KITCHENAID')
    cleaned = re.sub(r'([a-z])([A-Z])', r'\1 \2', title_text)
    
    # 2. Insert space between letters and numbers in mashed metadata (e.g. 'Lot 4Nottingham' -> 'Lot 4 Nottingham')
    cleaned = re.sub(r'(\d+)([a-zA-Z])', r'\1 \2', cleaned)
    cleaned = re.sub(r'([a-zA-Z])(\d+)', r'\1 \2', cleaned)
    
    # 3. Extract continuous sequences of uppercase words (each word >= 2 characters)
    # Allows digits and standard connectors like & / + - inside the uppercase block
    uppercase_blocks = re.findall(r'\b[A-Z0-9&/+-]{2,}(?:\s+[A-Z0-9&/+-]{2,})*\b', cleaned)
    
    if uppercase_blocks:
        # Take the longest continuous uppercase sequence
        longest_block = max(uppercase_blocks, key=len)
        if len(longest_block) >= 5:
            return longest_block.strip("'\" ")
            
    return title_text


class JohnPyeScraper:
    def __init__(self, config: AppConfig):
        self.config = config
        self.base_url = config.search.get("johnpye_base_url", "https://www.johnpyeauctions.co.uk")

    def _setup_browser(self, playwright):
        # Configure a realistic browser profile to bypass standard bot detection
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 800},
            locale="en-GB",
            timezone_id="Europe/London"
        )
        return browser, context

    def discover_active_auctions(self, max_sales=10) -> list:
        """
        Scrapes the main sales index to find live, active auctions (catalogs).
        Self-heals by scanning multiple fallback URLs and using robust regex filters.
        Returns a list of dicts: [{'title': ..., 'url': ..., 'id': ...}]
        """
        # Sequential list of fallback URLs to scan
        scan_urls = [
            f"{self.base_url}/buyer/sales/",
            "https://www.johnpye.co.uk/auctions/",
            "https://www.johnpye.co.uk/"
        ]
        
        sales_links = []
        
        with sync_playwright() as p:
            browser, context = self._setup_browser(p)
            
            for index, target_url in enumerate(scan_urls):
                print(f"Attempt {index + 1}: Scanning catalog index at: {target_url}")
                page = context.new_page()
                
                try:
                    page.goto(target_url, timeout=30000, wait_until="domcontentloaded")
                    page.wait_for_timeout(3000)
                    
                    # Scroll down to load lazy elements
                    page.mouse.wheel(0, 1000)
                    page.wait_for_timeout(1000)
                    
                    html = page.content()
                    soup = BeautifulSoup(html, "html.parser")
                    
                    found_on_page = 0
                    
                    for a in soup.find_all("a", href=True):
                        href = a["href"].strip()
                        
                        # Match bidding catalog URL patterns (including new /Browse/C... format)
                        is_match = False
                        auction_id = None
                        
                        patterns = [
                            r'/Browse/(C\d+)',
                            r'/view-auction/(\d+)',
                            r'/view-sale/(\d+)',
                            r'/sale-details/(\d+)',
                            r'/buyer/sales/.*?/(\d+)',
                            r'/buyer/sales/(\d+)'
                        ]
                        
                        for pat in patterns:
                            match = re.search(pat, href, re.IGNORECASE)
                            if match:
                                auction_id = match.group(1)
                                is_match = True
                                break
                                
                        # Secondary fallback: check split paths if standard patterns match bidding terms
                        if not is_match:
                            if any(k in href.lower() for k in ["/buyer/sales/", "/view-auction/", "/view-sale/", "/browse/"]):
                                parts = [p_str for p_str in href.split("/") if p_str]
                                for p_part in parts:
                                    if p_part.upper().startswith('C') and p_part[1:].isdigit():
                                        auction_id = p_part.upper()
                                        is_match = True
                                        break
                                    elif p_part.isdigit():
                                        auction_id = p_part
                                        is_match = True
                                        break
                                        
                        if is_match and auction_id:
                            # Reconstruct full URL ensuring it targets our bidding platform base
                            if not href.startswith("http"):
                                full_url = f"{self.base_url}{href}" if href.startswith("/") else f"{self.base_url}/{href}"
                            else:
                                # If the link is to the corporate domain, translate it to our bidding platform domain
                                if "johnpye.co.uk" in href and "johnpyeauctions.co.uk" not in href:
                                    translated_path = href.replace("https://www.johnpye.co.uk", "").replace("http://www.johnpye.co.uk", "")
                                    full_url = f"{self.base_url}{translated_path}" if translated_path.startswith("/") else f"{self.base_url}/{translated_path}"
                                else:
                                    full_url = href
                            
                            # Clean up the title
                            title = a.get_text(strip=True)
                            title = " ".join(title.split())
                            if not title or len(title) < 3:
                                title = f"Auction Catalog {auction_id}"
                                
                            if full_url not in [x["url"] for x in sales_links] and auction_id.isdigit():
                                sales_links.append({
                                    "title": title,
                                    "url": full_url,
                                    "id": auction_id
                                })
                                found_on_page += 1
                                
                    print(f"Scanned {target_url} and identified {found_on_page} bidding catalogs.")
                    
                    # If we found active bidding catalogs, we can stop and use them!
                    if len(sales_links) > 0:
                        break
                        
                except Exception as e:
                    print(f"Warning: Failed scanning {target_url} ({e})")
                finally:
                    page.close()
            
            browser.close()
            
        if not sales_links:
            print("\n[bold yellow]--- Troubleshooting Auto-Discovery ---[/bold yellow]")
            print("No active auction catalogs were auto-discovered from page indices.")
            print("This can happen if bot protection blocks homepage indexes, or if no auctions are active today.")
            print("\n[bold green]Tip:[/bold green] You can bypass auto-discovery and scan a live catalog directly!")
            print("1. Open https://www.johnpyeauctions.co.uk in your browser.")
            print("2. Navigate to your target auction catalog (e.g. general, tech, household).")
            print("3. Copy the numeric ID from the URL (e.g., in /buyer/sales/view-auction/5812, the ID is 5812).")
            print("4. Run the scraper manually with: uv run src/compare.py --step scan --auction-id 5812\n")

        return sales_links[:max_sales]


    def scrape_catalog_lots(self, auction_url_or_id: str) -> list:
        """
        Scrapes all lots inside a specific auction catalog.
        Accepts either a full URL, or an alphanumeric Catalog ID (e.g. C183360492).
        """
        auction_url_or_id = str(auction_url_or_id).strip()
        if re.match(r'^[Cc]?\d+$', auction_url_or_id) or (auction_url_or_id.upper().startswith('C') and auction_url_or_id[1:].isdigit()):
            code = auction_url_or_id.upper() if auction_url_or_id.upper().startswith('C') else f"C{auction_url_or_id}"
            catalog_url = f"{self.base_url}/Browse/{code}"
        else:
            catalog_url = auction_url_or_id

        print(f"Scanning auction catalog: {catalog_url}")
        lots = []

        with sync_playwright() as p:
            browser, context = self._setup_browser(p)
            page = context.new_page()
            
            try:
                page.goto(catalog_url, timeout=30000, wait_until="domcontentloaded")
                # Give dynamic lot cards exactly 4 seconds to asynchronously fetch and render
                page.wait_for_timeout(4000)
                
                # Scroll down to trigger lazy loading of elements if present
                for _ in range(3):
                    page.mouse.wheel(0, 1500)
                    page.wait_for_timeout(1000)
                
                html = page.content()
                soup = BeautifulSoup(html, "html.parser")
                
                # Find all links to individual lots to locate lot containers
                # URLs can be /Event/LotDetails/[LOT_ID]/... or /buyer/lot/[LOT_ID] or /lot/[LOT_ID]
                lot_anchors = soup.find_all("a", href=lambda href: href and ("/Event/LotDetails/" in href or "/lot/" in href or "/buyer/lot/" in href))
                
                seen_urls = set()
                
                for anchor in lot_anchors:
                    href = anchor["href"].strip()
                    if not href.startswith("http"):
                        full_lot_url = f"{self.base_url}{href}" if href.startswith("/") else f"{self.base_url}/{href}"
                    else:
                        full_lot_url = href
                        
                    if full_lot_url in seen_urls:
                        continue
                    seen_urls.add(full_lot_url)
                    
                    # Find all anchors linking to this lot on the page, and select the one with the longest text
                    # This bypasses empty image wrapper links and targets the text header link directly!
                    matching_anchors = soup.find_all("a", href=anchor["href"])
                    longest_anchor = max(matching_anchors, key=lambda a: len(a.get_text(strip=True)))
                    
                    # Traverse up the DOM to locate the precise individual grid cell card
                    # We limit lookup to 4 levels and stop at any Bootstrap grid column (starts with "col-")
                    container = longest_anchor
                    for _ in range(4):
                        parent = container.parent
                        if parent is None:
                            break
                        parent_classes = parent.get("class", [])
                        classes_str = [str(c) for c in parent_classes]
                        if any(c.startswith("col-") or c in ["card", "lot-item", "lot-card", "item-row", "list-item"] for c in classes_str) or parent.name in ["tr", "li"]:
                            container = parent
                            break
                        container = parent
                    
                    container_text = container.get_text(separator=" ", strip=True)
                    
                    # Extract lot title and lot ID
                    raw_title = anchor.get_text(separator=" ", strip=True)
                    lot_id_match = re.search(r'/LotDetails/(\d+)', href, re.IGNORECASE) or re.search(r'/lot/(\d+)', href, re.IGNORECASE)
                    lot_id = lot_id_match.group(1) if lot_id_match else href.split("/")[-1]
                    
                    # Clean up spaces
                    raw_title = " ".join(raw_title.split())
                    container_text = " ".join(container_text.split())
                    
                    # Prioritized robust lot title resolver for wrapper/image links
                    title_candidate = ""
                    if len(raw_title) < 5:
                        # Candidate A: Find any heading inside the lot container card
                        heading = container.find(["h1", "h2", "h3", "h4", "h5", "h6"])
                        if heading:
                            title_candidate = heading.get_text(strip=True)
                        
                        # Candidate B: Find any element with "title", "name", or "desc" in class
                        if not title_candidate:
                            title_elem = container.find(class_=lambda c: c and any(k in c.lower() for k in ["title", "name", "desc"]))
                            if title_elem:
                                title_candidate = title_elem.get_text(strip=True)
                                
                        # Candidate C: Parse the slug from the lot URL (100% reliable absolute fallback)
                        if not title_candidate:
                            url_parts = [p_str for p_str in href.split("/") if p_str]
                            if len(url_parts) >= 4:
                                slug = url_parts[-1]
                                # Replace dashes with spaces and clean up
                                slug_clean = slug.replace("-", " ").strip()
                                if slug_clean and not slug_clean.isdigit():
                                    title_candidate = slug_clean
                                    
                        title_candidate = " ".join(title_candidate.split())
                        
                    raw_title = title_candidate if title_candidate else raw_title
                    
                    # 1. Parse Lot Title and Lot Number
                    # Titles are often structured as: "Lot 15 - Nintendo Switch" or similar
                    lot_num_match = re.match(r'^(?:Lot\s*)?(\d+)\b', raw_title, re.IGNORECASE)
                    lot_number = lot_num_match.group(1) if lot_num_match else lot_id
                    
                    # Remove the lot number prefix if it duplicates the title
                    title = re.sub(r'^(?:Lot\s*)?\d+\s*[-:]\s*', '', raw_title, flags=re.IGNORECASE).strip()
                    if not title:
                        title = raw_title
                        
                    # Extract the ALL CAPS product name and strip out metadata
                    cleaned_title = clean_all_caps_title(title)
                    
                    # 2. Parse Current Price / Bid
                    # Look for currency matches (e.g. £45.00, £10) in the container
                    price = 0.0
                    price_matches = re.findall(r'£\s*([\d,]+(?:\.\d{2})?)', container_text)
                    if price_matches:
                        # Clean and convert the first matched price
                        raw_price = price_matches[0].replace(",", "")
                        try:
                            price = float(raw_price)
                        except ValueError:
                            pass
                            
                    # 3. Parse Number of Bids
                    # E.g. "5 bids", "0 bids", "1 bid"
                    bids = 0
                    bids_match = re.search(r'(\d+)\s*bids?', container_text, re.IGNORECASE)
                    if bids_match:
                        bids = int(bids_match.group(1))
                        
                    # 4. Parse Time Remaining / End Time
                    # Scan for day/hour/minute counts: e.g. "2d 4h", "5h 12m", "Ends in 23m"
                    hours_left = 999.0 # default high number if unparsed
                    time_left_match = re.search(r'(?:Ends\s+in\s+)?(?:(\d+)\s*d)?\s*(?:(\d+)\s*h)?\s*(?:(\d+)\s*m)?', container_text, re.IGNORECASE)
                    
                    days = 0
                    hours = 0
                    mins = 0
                    
                    if time_left_match and any(time_left_match.groups()):
                        d_val = time_left_match.group(1)
                        h_val = time_left_match.group(2)
                        m_val = time_left_match.group(3)
                        
                        days = int(d_val) if d_val else 0
                        hours = int(h_val) if h_val else 0
                        mins = int(m_val) if m_val else 0
                        
                        hours_left = (days * 24.0) + hours + (mins / 60.0)
                    else:
                        # Fallback: check for explicit datetime formats
                        # e.g., 02/06/2026 12:00
                        date_match = re.search(r'(\d{2})/(\d{2})/(\d{4})\s+(\d{2}):(\d{2})', container_text)
                        if date_match:
                            try:
                                end_dt = datetime.strptime(date_match.group(0), "%d/%m/%Y %H:%M")
                                diff = end_dt - datetime.now()
                                hours_left = max(0.0, diff.total_seconds() / 3600.0)
                            except ValueError:
                                pass
                                
                    # 5. Parse Location
                    location = "Unknown UK Saleroom"
                    # Scan container text for common John Pye showroom names
                    known_locations = [
                        "Chesterfield", "Nottingham", "Marchington", "Birmingham",
                        "Chepstow", "Port Talbot", "Derby", "Middlesbrough", 
                        "Leeds", "Plymouth", "Bristol", "London"
                    ]
                    for loc in known_locations:
                        if loc.lower() in container_text.lower():
                            location = f"John Pye {loc}"
                            break
                            
                    # 6. Parse VAT status on hammer price
                    # Look for standard VAT statements. Standard retail lots have VAT on hammer,
                    # but some are explicit "No VAT on Hammer" or "VAT: Zero".
                    vat_on_hammer = True
                    if re.search(r'(?:No\s+VAT|VAT\s*:\s*(?:Zero|0%|Free))', container_text, re.IGNORECASE):
                        vat_on_hammer = False

                    # 7. Parse Delivery Shipping Cost
                    # Seek standard shipping mentions in the container, falling back to config standard
                    delivery_fee = self.config.fees.get("johnpye_default_shipping_ex_vat", 7.99)
                    
                    # Search container text for "delivery £X.XX" or similar patterns
                    delivery_match = re.search(r'(?:delivery|postage|shipping)\s*(?:ex\.?\s*VAT\s*)?£\s*([\d,]+(?:\.\d{2})?)', container_text, re.IGNORECASE)
                    if delivery_match:
                        try:
                            delivery_fee = float(delivery_match.group(1).replace(",", ""))
                        except ValueError:
                            pass
                    
                    lots.append({
                        "lot_id": lot_id,
                        "lot_number": lot_number,
                        "title": cleaned_title,
                        "raw_title": title,
                        "url": full_lot_url,
                        "price": price,
                        "bids": bids,
                        "hours_left": round(hours_left, 2),
                        "location": location,
                        "vat_on_hammer": vat_on_hammer,
                        "delivery_fee_ex_vat": delivery_fee
                    })

                print(f"Scraped {len(lots)} lots from the auction catalog.")
                
            except Exception as e:
                print(f"Error scraping catalog {catalog_url}: {e}")
            finally:
                browser.close()
                
        return lots

    def filter_lots(self, lots: list) -> list:
        """
        Applies target thresholds specified in config to filter the raw list.
        Defaults: ending in < 24 hours, fewer than 3 bids, price under £100.
        """
        max_hours = self.config.filters.get("max_hours_left", 24)
        max_bids = self.config.filters.get("max_bids", 3)
        max_price = self.config.filters.get("max_current_price", 100.0)
        
        filtered = []
        for lot in lots:
            # Filters items according to requested defaults:
            # - Bids MUST be fewer than max_bids (e.g. fewer than 3 means 0, 1, 2)
            # - Hours left MUST be <= max_hours (e.g. <= 24.0)
            # - Price MUST be <= max_price (e.g. <= 100.0)
            if lot["hours_left"] <= max_hours and lot["bids"] < max_bids and lot["price"] <= max_price:
                filtered.append(lot)
                
        print(f"Filter applied: {len(filtered)} out of {len(lots)} lots match criteria (< {max_hours}h, < {max_bids} bids, < £{max_price}).")
        return filtered
