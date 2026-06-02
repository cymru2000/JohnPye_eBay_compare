import re
import os
import base64
import urllib.parse
import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from src.config import AppConfig

class EBayScraper:
    def __init__(self, config: AppConfig):
        self.config = config
        self.base_url = config.search.get("ebay_base_url", "https://www.ebay.co.uk/sch/i.html")
        
        # Load API Client Credentials from environment (.env) or config.json
        self.client_id = os.getenv("EBAY_CLIENT_ID") or config.data.get("ebay_client_id")
        self.client_secret = os.getenv("EBAY_CLIENT_SECRET") or config.data.get("ebay_client_secret")
        self.access_token = None

    def _get_headers(self) -> dict:
        return {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
            "Accept-Language": "en-GB,en;q=0.9,en-US;q=0.8",
            "Referer": "https://www.google.com/",
            "Cache-Control": "max-age=0",
            "Connection": "keep-alive"
        }

    def _get_oauth_token(self) -> str:
        """
        Requests a temporary Client Credentials OAuth2 application token from eBay.
        Caches the token in memory to reuse it across all query steps.
        """
        if self.access_token:
            return self.access_token
            
        if not self.client_id or not self.client_secret:
            return None
            
        print("Authenticating with eBay Developer API...")
        try:
            credentials = f"{self.client_id.strip()}:{self.client_secret.strip()}"
            encoded_creds = base64.b64encode(credentials.encode()).decode()
            
            token_url = "https://api.ebay.com/identity/v1/oauth2/token"
            headers = {
                "Content-Type": "application/x-www-form-urlencoded",
                "Authorization": f"Basic {encoded_creds}"
            }
            payload = {
                "grant_type": "client_credentials",
                "scope": "https://api.ebay.com/oauth/api_scope"
            }
            
            response = requests.post(token_url, headers=headers, data=payload, timeout=10)
            if response.status_code == 200:
                data = response.json()
                self.access_token = data.get("access_token")
                print("✓ Successfully authenticated with eBay API.")
                return self.access_token
            else:
                print(f"Warning: OAuth token fetch failed with status {response.status_code}: {response.text}")
        except Exception as e:
            print(f"Warning: Failed to fetch eBay OAuth token ({e})")
            
        return None

    def _search_browse_api(self, clean_query: str) -> dict:
        """
        Queries the eBay Browse API (item_summary/search) for active FIXED_PRICE (Buy It Now) items.
        Calculates min, max, average, and median pricing of active UK listings.
        """
        token = self._get_oauth_token()
        if not token:
            return None
            
        print(f"Querying eBay Browse API for FIXED_PRICE (Buy It Now) listings of: '{clean_query}'")
        search_url = "https://api.ebay.com/buy/browse/v1/item_summary/search"
        
        # FIXED_PRICE returns "Buy It Now" items. Limit to 50 items.
        params = {
            "q": clean_query,
            "limit": 50,
            "filter": "buyingOptions:{FIXED_PRICE}"
        }
        
        headers = {
            "Authorization": f"Bearer {token}",
            "X-EBAY-C-MARKETPLACE-ID": "EBAY_GB" # Focus strictly on eBay UK (returns prices in GBP £)
        }
        
        try:
            response = requests.get(search_url, headers=headers, params=params, timeout=15)
            if response.status_code == 200:
                data = response.json()
                items = data.get("itemSummaries", [])
                
                prices = []
                postages = []
                
                for item in items:
                    price_val = item.get("price", {}).get("value")
                    if price_val:
                        try:
                            prices.append(float(price_val))
                        except ValueError:
                            continue
                            
                    shipping_val = 0.0
                    shipping_options = item.get("shippingOptions", [])
                    if shipping_options:
                        ship_cost = shipping_options[0].get("shippingCost", {}).get("value")
                        if ship_cost:
                            try:
                                shipping_val = float(ship_cost)
                            except ValueError:
                                pass
                    postages.append(shipping_val)
                    
                count = len(prices)
                if count == 0:
                    return {
                        "success": True,
                        "count": 0,
                        "median_price": 0.0,
                        "avg_price": 0.0,
                        "min_price": 0.0,
                        "max_price": 0.0,
                        "avg_postage": 0.0,
                        "demand": "None"
                    }
                    
                prices.sort()
                min_price = prices[0]
                max_price = prices[-1]
                avg_price = sum(prices) / count
                avg_postage = sum(postages) / len(postages) if postages else 0.0
                
                if count % 2 == 1:
                    median_price = prices[count // 2]
                else:
                    median_price = (prices[count // 2 - 1] + prices[count // 2]) / 2.0
                    
                demand = "High" if count >= 15 else "Medium" if count >= 5 else "Low"
                
                print(f"✓ eBay Browse API successfully returned {count} Buy It Now items (Min: £{min_price:.2f}, Max: £{max_price:.2f}).")
                return {
                    "success": True,
                    "count": count,
                    "median_price": round(median_price, 2),
                    "avg_price": round(avg_price, 2),
                    "min_price": round(min_price, 2),
                    "max_price": round(max_price, 2),
                    "avg_postage": round(avg_postage, 2),
                    "demand": demand
                }
            else:
                print(f"Warning: Browse API returned status code {response.status_code}: {response.text}")
        except Exception as e:
            print(f"Warning: Browse API request failed ({e})")
            
        return None

    def search_sold_listings(self, clean_query: str) -> dict:
        """
        Main query entrypoint. Attempts the official eBay Browse API first if credentials are set,
        falling back to our high-precision headful Stealth Scraper on eBay UK.
        """
        # Try Official Browse API first if keys are configured
        if self.client_id and self.client_secret:
            api_results = self._search_browse_api(clean_query)
            if api_results and api_results.get("success"):
                return api_results

        # Fallback to Stealth Scraper (using headful browser to bypass canvas checks)
        print(f"Searching eBay UK sold listings via Stealth Scraper: '{clean_query}'")
        
        params = {
            "_nkw": clean_query,
            "LH_Sold": "1",
            "LH_Complete": "1",
            "LH_PrefLoc": "1"
        }
        
        html = ""
        success = False
        
        # Try standard requests first (fast but usually blocked with 403)
        try:
            url_params = urllib.parse.urlencode(params)
            full_url = f"{self.base_url}?{url_params}"
            
            response = requests.get(full_url, headers=self._get_headers(), timeout=12)
            if response.status_code == 200:
                html = response.text
                if "pardon our interruption" not in html.lower() and "captcha-char-link" not in html.lower():
                    success = True
                    print("Successfully retrieved data via requests.")
            else:
                print(f"HTTP requests returned status code: {response.status_code}")
        except Exception as e:
            print(f"Warning: Failed to fetch via requests ({e}). Trying browser automation fallback...")

        # Playwright fallback in HEADFUL stealth mode
        if not success:
            try:
                with sync_playwright() as p:
                    # Launch Chromium in headful mode (headless=False) so graphics context loads correctly
                    browser = p.chromium.launch(
                        headless=False,
                        args=[
                            "--disable-blink-features=AutomationControlled",
                            "--no-sandbox",
                            "--disable-dev-shm-usage"
                        ]
                    )
                    context = browser.new_context(
                        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                        locale="en-GB",
                        timezone_id="Europe/London"
                    )
                    # Mask automation indicators
                    context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
                    
                    page = context.new_page()
                    url_params = urllib.parse.urlencode(params)
                    full_url = f"{self.base_url}?{url_params}"
                    
                    page.goto(full_url, timeout=30000, wait_until="domcontentloaded")
                    page.wait_for_timeout(4000) # Give elements 4 seconds to render
                    
                    page_title = page.title()
                    html = page.content()
                    browser.close()
                    
                    # Verify we didn't land on a standard Pardon Our Interruption blocker page
                    if "pardon our interruption" in html.lower() or "captcha" in html.lower():
                        print(f"Error: Blocked by eBay verification wall (Title: '{page_title}').")
                    else:
                        success = True
                        print(f"Successfully retrieved data via Stealth browser (Title: '{page_title}').")
            except Exception as eb:
                print(f"Error: Playwright browser fallback failed ({eb})")
                return {"success": False, "count": 0, "demand": "None", "error": str(eb)}

        if not success or not html:
            return {"success": False, "count": 0, "demand": "None", "error": "Blocked or empty content"}

        # Parse HTML using BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")
        
        # s-item is the list item container for eBay search result cards
        listings = soup.find_all("li", class_=lambda c: c and "s-item" in c)
        
        prices = []
        postages = []
        
        for item in listings:
            # Filter placeholder "Shop on eBay" and "results matching fewer words" cards
            item_text = item.get_text()
            if "shop on ebay" in item_text.lower() or "results matching fewer words" in item_text.lower():
                continue
                
            title_elem = item.find(class_=lambda c: c and "s-item__title" in c)
            if not title_elem:
                continue
                
            price_elem = item.find(class_=lambda c: c and "s-item__price" in c)
            if not price_elem:
                continue
            price_text = price_elem.get_text(strip=True)
            
            # Match prices including range (e.g. £10 to £15)
            price_vals = re.findall(r'£\s*([\d,]+(?:\.\d{2})?)', price_text)
            if not price_vals:
                continue
                
            floats = [float(p.replace(",", "")) for p in price_vals]
            item_price = sum(floats) / len(floats)
            
            # Parse shipping cost
            postage_elem = item.find(class_=lambda c: c and ("s-item__shipping" in c or "s-item__logisticsCost" in c))
            item_postage = 0.0
            
            if postage_elem:
                postage_text = postage_elem.get_text(strip=True)
                if "free" in postage_text.lower():
                    item_postage = 0.0
                else:
                    postage_match = re.search(r'£\s*([\d,]+(?:\.\d{2})?)', postage_text)
                    if postage_match:
                        try:
                            item_postage = float(postage_match.group(1).replace(",", ""))
                        except ValueError:
                            pass
            
            prices.append(item_price)
            postages.append(item_postage)

        count = len(prices)
        if count == 0:
            return {
                "success": True,
                "count": 0,
                "median_price": 0.0,
                "avg_price": 0.0,
                "min_price": 0.0,
                "max_price": 0.0,
                "avg_postage": 0.0,
                "demand": "None"
            }

        prices.sort()
        min_price = prices[0]
        max_price = prices[-1]
        avg_price = sum(prices) / count
        avg_postage = sum(postages) / count
        
        if count % 2 == 1:
            median_price = prices[count // 2]
        else:
            median_price = (prices[count // 2 - 1] + prices[count // 2]) / 2.0
            
        demand = "High" if count >= 15 else "Medium" if count >= 5 else "Low"

        print(f"✓ Stealth Scraper parsed {count} items (Min: £{min_price:.2f}, Max: £{max_price:.2f}).")
        return {
            "success": True,
            "count": count,
            "median_price": round(median_price, 2),
            "avg_price": round(avg_price, 2),
            "min_price": round(min_price, 2),
            "max_price": round(max_price, 2),
            "avg_postage": round(avg_postage, 2),
            "demand": demand
        }
