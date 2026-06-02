from src.config import AppConfig

class ProfitCalculator:
    def __init__(self, config: AppConfig):
        self.config = config
        
        # Load tax & fee parameters
        self.bp_rate = self.config.fees.get("johnpye_bp_rate", 0.25)
        self.vat_rate = self.config.fees.get("johnpye_vat_rate", 0.20)
        self.default_ebay_shipping = self.config.fees.get("ebay_default_shipping_to_buyer", 3.99)
        
        # Business eBay fee settings
        self.ebay_fvf_rate = self.config.fees.get("ebay_business_fvf_rate", 0.128)
        self.ebay_fixed_fee = self.config.fees.get("ebay_business_fixed_fee", 0.30)
        self.ebay_regulatory_fee = self.config.fees.get("ebay_business_regulatory_fee", 0.0035)

    def calculate_john_pye_invoice(self, hammer_price: float, vat_on_hammer: bool, delivery_ex_vat: float) -> dict:
        """
        Calculates the complete purchase invoice for buying a lot from John Pye.
        Total = Hammer Price + Buyer's Premium + BP VAT + Hammer VAT + Delivery Inc. VAT
        """
        buyer_premium = hammer_price * self.bp_rate
        premium_vat = buyer_premium * self.vat_rate
        
        hammer_vat = hammer_price * self.vat_rate if vat_on_hammer else 0.0
        
        delivery_inc_vat = delivery_ex_vat * (1 + self.vat_rate)
        
        total_invoice = hammer_price + buyer_premium + premium_vat + hammer_vat + delivery_inc_vat
        
        return {
            "hammer_price": round(hammer_price, 2),
            "buyer_premium": round(buyer_premium, 2),
            "premium_vat": round(premium_vat, 2),
            "hammer_vat": round(hammer_vat, 2),
            "delivery_ex_vat": round(delivery_ex_vat, 2),
            "delivery_inc_vat": round(delivery_inc_vat, 2),
            "total_invoice_cost": round(total_invoice, 2)
        }

    def calculate_ebay_fees(self, sell_price: float, seller_type: str) -> dict:
        """
        Calculates platform seller fees for selling an item on eBay UK.
        Supports Private accounts (0% fees) and Business accounts.
        """
        if seller_type.lower() == "private":
            # eBay UK Private Seller promotion is 0% final value fees
            return {
                "fvf_fee": 0.0,
                "fixed_fee": 0.0,
                "regulatory_fee": 0.0,
                "vat_on_fees": 0.0,
                "total_ebay_fees": 0.0
            }
        
        # Business Seller Fees (inclusive of 20% VAT on eBay services)
        fvf = sell_price * self.ebay_fvf_rate
        fixed = self.ebay_fixed_fee
        regulatory = sell_price * self.ebay_regulatory_fee
        
        subtotal_fees = fvf + fixed + regulatory
        vat_on_fees = subtotal_fees * self.vat_rate # VAT on services
        
        total_fees = subtotal_fees + vat_on_fees
        
        return {
            "fvf_fee": round(fvf, 2),
            "fixed_fee": round(fixed, 2),
            "regulatory_fee": round(regulatory, 2),
            "vat_on_fees": round(vat_on_fees, 2),
            "total_ebay_fees": round(total_fees, 2)
        }

    def calculate_net_profit(self, lot: dict, ebay_stats: dict, seller_type: str = "private") -> dict:
        """
        Combines John Pye costs and eBay UK sold value to calculate overall net profit and ROI.
        """
        # 1. Fetch John Pye invoice breakdown
        hammer_price = lot.get("price", 0.0)
        vat_on_hammer = lot.get("vat_on_hammer", True)
        delivery_ex_vat = lot.get("delivery_fee_ex_vat", 7.99)
        
        jp_cost = self.calculate_john_pye_invoice(hammer_price, vat_on_hammer, delivery_ex_vat)
        total_jp_cost = jp_cost["total_invoice_cost"]
        
        # 2. Fetch eBay price and fee breakdown
        est_sell_price = ebay_stats.get("median_price", 0.0)
        ebay_fees_breakdown = self.calculate_ebay_fees(est_sell_price, seller_type)
        total_ebay_fees = ebay_fees_breakdown["total_ebay_fees"]
        
        # 3. Shipping to buyer cost (our cost to send the item)
        postage_to_buyer = self.default_ebay_shipping
        
        # 4. Profit calculations
        total_outgoings = total_jp_cost + total_ebay_fees + postage_to_buyer
        net_profit = est_sell_price - total_outgoings
        
        # ROI % = (Net Profit / Total John Pye Cost) * 100
        roi = (net_profit / total_jp_cost * 100) if total_jp_cost > 0 else 0.0
        
        return {
            "lot_id": lot.get("lot_id"),
            "lot_number": lot.get("lot_number"),
            "title": lot.get("title"),
            "url": lot.get("url"),
            "location": lot.get("location"),
            "purchase_price": hammer_price,
            "john_pye_invoice": jp_cost,
            "ebay_market_price": est_sell_price,
            "ebay_sold_count": ebay_stats.get("count", 0),
            "ebay_demand": ebay_stats.get("demand", "None"),
            "ebay_fees": ebay_fees_breakdown,
            "shipping_to_buyer_cost": postage_to_buyer,
            "total_outgoings": round(total_outgoings, 2),
            "net_profit": round(net_profit, 2),
            "roi_percentage": round(roi, 2)
        }
