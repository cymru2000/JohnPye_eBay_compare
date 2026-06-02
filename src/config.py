import os
import json

class AppConfig:
    def __init__(self, config_path="config.json"):
        self.config_path = config_path
        self.data = self._load_defaults()
        if os.path.exists(config_path):
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    user_data = json.load(f)
                    self._merge_dicts(self.data, user_data)
            except Exception as e:
                print(f"Warning: Failed to load config.json ({e}). Using hardcoded defaults.")

    def _load_defaults(self):
        return {
            "filters": {
                "max_hours_left": 24,
                "max_bids": 3,
                "max_current_price": 100.0
            },
            "fees": {
                "johnpye_bp_rate": 0.25,
                "johnpye_vat_rate": 0.20,
                "johnpye_default_shipping_ex_vat": 7.99,
                "ebay_default_shipping_to_buyer": 3.99,
                "ebay_business_fvf_rate": 0.128,
                "ebay_business_fixed_fee": 0.30,
                "ebay_business_regulatory_fee": 0.0035
            },
            "profile": {
                "seller_type": "private"
            },
            "search": {
                "ebay_base_url": "https://www.ebay.co.uk/sch/i.html",
                "johnpye_base_url": "https://www.johnpyeauctions.co.uk"
            }
        }

    def _merge_dicts(self, default, user):
        for k, v in user.items():
            if k in default and isinstance(default[k], dict) and isinstance(v, dict):
                self._merge_dicts(default[k], v)
            else:
                default[k] = v

    @property
    def filters(self):
        return self.data["filters"]

    @property
    def fees(self):
        return self.data["fees"]

    @property
    def profile(self):
        return self.data["profile"]

    @property
    def search(self):
        return self.data["search"]
