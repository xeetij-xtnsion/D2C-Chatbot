# backend/tools.py
import json
from pathlib import Path

DATA_PATH = Path(__file__).parent / "data" / "mattress_store.json"
DATA = json.loads(DATA_PATH.read_text(encoding="utf-8"))

# for /public-data route
INIT_PUBLIC_DATA = {
    "brand": DATA["brand"],
    "products": [
        {
            "id": p["id"],
            "name": p["name"],
            "price_usd": p["price_usd"],
            "firmness": p["firmness"],
            "description": p["description"],
        }
        for p in DATA["products"]
    ],
}


def list_products():
    return DATA["products"]


def get_product_by_name(name: str):
    name = name.lower().strip()
    for p in DATA["products"]:
        if p["name"].lower() == name:
            return p
    # also try partial
    for p in DATA["products"]:
        if name in p["name"].lower():
            return p
    return None


def recommend_products(description: str):
    desc = description.lower()
    scored = []
    for p in DATA["products"]:
        score = 0
        if "back" in desc and "back" in " ".join(p["best_for"]).lower():
            score += 2
        if "hot" in desc and ("cool" in p["name"].lower() or "cool" in " ".join(p["best_for"]).lower()):
            score += 2
        if "side" in desc and "side" in " ".join(p["best_for"]).lower():
            score += 2
        # budget-ish
        if "budget" in desc or "cheap" in desc:
            score += 1 if p["price_usd"] <= 600 else 0
        scored.append((score, p))
    scored.sort(key=lambda x: x[0], reverse=True)
    top = [p for s, p in scored if s > 0][:3]
    if not top:
        top = DATA["products"][:2]
    return top


def get_customer_by_email(email: str):
    for c in DATA["customers"]:
        if c["email"].lower() == email.lower():
            return c
    return None


def get_order_status(email: str, order_number: str):
    cust = get_customer_by_email(email)
    if not cust:
        return {"error": "customer_not_found"}
    for o in cust["orders"]:
        if o["order_number"] == order_number:
            return {
                "order_number": o["order_number"],
                "status": o["status"],
                "eta": o.get("tracking", {}).get("eta"),
                "carrier": o.get("tracking", {}).get("carrier"),
                "tracking_id": o.get("tracking", {}).get("tracking_id"),
                "shipping_address": o.get("shipping_address"),
                "items": o.get("items", []),
            }
    return {"error": "order_not_found"}


def get_return_policy():
    return {
        "policy": DATA["brand"]["return_policy"],
        "days": DATA["brand"]["return_policy_days"],
    }