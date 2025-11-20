# backend/recommender.py

from __future__ import annotations

from pathlib import Path

import json

from typing import Any, Dict, List, Optional, Tuple

PRODUCTS_PATH = Path("backend/products.json")

catalog = json.loads(PRODUCTS_PATH.read_text())

products = catalog["products"]

# ---------------------------------------------------------------------------
# 1. Mock Mattress Catalog
# You can later replace this with a DB call / Airtable / Shopify / your API.
# Keep ids as strings because the graph is already using string ids.
# ---------------------------------------------------------------------------

MATTRESS_CATALOG: List[Dict[str, Any]] = [
    {
        "id": "m1",
        "name": "CloudNest Hybrid",
        "type": "hybrid",
        "firmness": "medium-firm",
        "best_for": ["side", "back"],
        "cooling": True,
        "price": 1199,
        "description": "Hybrid mattress with zoned support and breathable cover. Good for hot sleepers and side/back sleepers.",
        "features": ["zoned-support", "cooling-cover", "edge-support"],
        "problems": ["back-pain", "shoulder-pressure"],
    },
    {
        "id": "m2",
        "name": "BreezeSleep Foam",
        "type": "memory-foam",
        "firmness": "medium",
        "best_for": ["side"],
        "cooling": True,
        "price": 899,
        "description": "Pressure-relieving memory foam with gel-infused top layer to reduce heat build-up.",
        "features": ["pressure-relief", "cooling-gel"],
        "problems": ["shoulder-pressure"],
    },
    {
        "id": "m3",
        "name": "OrthoSupport Firm",
        "type": "foam",
        "firmness": "firm",
        "best_for": ["back", "stomach"],
        "cooling": False,
        "price": 799,
        "description": "High-density supportive foam ideal for people who like a firmer, flatter surface.",
        "features": ["high-density", "orthopedic"],
        "problems": ["lower-back-pain"],
    },
    {
        "id": "m4",
        "name": "Essential Budget",
        "type": "foam",
        "firmness": "medium",
        "best_for": ["side", "back"],
        "cooling": False,
        "price": 549,
        "description": "Entry-level mattress for guest rooms or first-time buyers. Balanced feel, good value.",
        "features": ["entry-level", "lightweight"],
        "problems": [],
    },
    {
        "id": "m5",
        "name": "CoolMax Plus",
        "type": "hybrid",
        "firmness": "medium",
        "best_for": ["side", "back"],
        "cooling": True,
        "price": 1299,
        "description": "Max airflow hybrid for very hot sleepers. Moisture-wicking cover, coil core.",
        "features": ["max-cooling", "moisture-wicking"],
        "problems": ["hot-sleeping"],
    },
]


# ---------------------------------------------------------------------------
# 2. Preference extraction from user message
# We keep it rule-based for MVP so you can see what's happening. Later you
# can plug an LLM here to do smarter extraction.
# ---------------------------------------------------------------------------

def _detect_sleeper_type(text: str) -> Optional[str]:
    if "side" in text:
        return "side"
    if "back" in text:
        return "back"
    if "stomach" in text or "tummy" in text:
        return "stomach"
    if "combination" in text or "combo" in text:
        # treat as side for now
        return "side"
    return None


def _detect_firmness(text: str) -> Optional[str]:
    if "extra firm" in text or "very firm" in text:
        return "firm"
    if "firm" in text:
        return "firm"
    if "medium firm" in text or "medium-firm" in text:
        return "medium-firm"
    if "medium" in text:
        return "medium"
    if "soft" in text or "plush" in text:
        return "soft"
    return None


def _detect_budget(text: str) -> Optional[str]:
    # very rough heuristics for MVP
    if "cheap" in text or "budget" in text or "affordable" in text or "under 600" in text or "under 500" in text:
        return "low"
    if "under 900" in text or "under 1000" in text or "mid" in text:
        return "mid"
    if "premium" in text or "high end" in text or "top model" in text:
        return "high"
    return None


def _detect_hot_sleeper(text: str) -> Optional[bool]:
    if "hot sleeper" in text or "i sleep hot" in text or "get very warm" in text or "sweat" in text:
        return True
    if "cold sleeper" in text:
        return False
    return None


def _detect_problems(text: str) -> List[str]:
    problems = []
    if "back pain" in text or "lower back" in text or "lumbar" in text:
        problems.append("back-pain")
    if "shoulder" in text or "pressure" in text:
        problems.append("shoulder-pressure")
    if "hot" in text and "sleep" in text:
        problems.append("hot-sleeping")
    return problems


def extract_preferences_from_text(
    user_text: str, existing: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Merge new signals from the latest user message into the existing preference dict.
    """
    text = user_text.lower()
    prefs = existing.copy() if isinstance(existing, dict) else {}

    sleeper = _detect_sleeper_type(text)
    if sleeper:
        prefs["sleeper_type"] = sleeper

    firmness = _detect_firmness(text)
    if firmness:
        prefs["firmness"] = firmness

    budget = _detect_budget(text)
    if budget:
        prefs["budget"] = budget

    hot = _detect_hot_sleeper(text)
    if hot is not None:
        prefs["hot_sleeper"] = hot

    problems = _detect_problems(text)
    if problems:
        # merge with existing
        old = prefs.get("problems", [])
        merged = list({*old, *problems})
        prefs["problems"] = merged

    return prefs


# ---------------------------------------------------------------------------
# 3. Scoring engine
# ---------------------------------------------------------------------------

def _score_budget(pref_budget: Optional[str], price: int) -> int:
    if not pref_budget:
        return 0
    if pref_budget == "low":
        return 8 if price <= 700 else 0
    if pref_budget == "mid":
        return 8 if 650 <= price <= 1100 else 2
    if pref_budget == "high":
        return 6 if price >= 1000 else 0
    return 0


def _score_firmness(pref_firmness: Optional[str], mattress_firmness: str) -> int:
    if not pref_firmness:
        return 0
    if pref_firmness == mattress_firmness:
        return 10
    # close matches
    if pref_firmness == "medium" and mattress_firmness in ("medium-firm", "soft"):
        return 6
    if pref_firmness == "medium-firm" and mattress_firmness in ("medium", "firm"):
        return 6
    return 0


def _score_sleeper(pref_sleeper: Optional[str], best_for: List[str]) -> int:
    if not pref_sleeper:
        return 0
    return 8 if pref_sleeper in best_for else 0


def _score_cooling(pref_hot: Optional[bool], mattress_cooling: bool) -> int:
    if pref_hot is None:
        return 0
    if pref_hot and mattress_cooling:
        return 9
    if pref_hot and not mattress_cooling:
        return -3
    return 0


def _score_problems(pref_problems: List[str], mattress_problems: List[str]) -> int:
    if not pref_problems:
        return 0
    score = 0
    for p in pref_problems:
        if p in mattress_problems:
            score += 5
    return score


def score_mattress(mattress: Dict[str, Any], prefs: Dict[str, Any]) -> int:
    score = 0
    score += _score_budget(prefs.get("budget"), mattress["price"])
    score += _score_firmness(prefs.get("firmness"), mattress["firmness"])
    score += _score_sleeper(prefs.get("sleeper_type"), mattress["best_for"])
    score += _score_cooling(prefs.get("hot_sleeper"), mattress["cooling"])
    score += _score_problems(prefs.get("problems", []), mattress.get("problems", []))
    return score


# ---------------------------------------------------------------------------
# 4. Public function used by graph.py
# ---------------------------------------------------------------------------

def extract_preferences_and_recommend(
    user_text: str,
    existing_preferences: Optional[Dict[str, Any]] = None,
    limit: int = 3,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """
    Main entrypoint for your graph.

    1. Parse the latest user text into structured preferences
    2. Merge with existing preferences from state
    3. Score the catalog
    4. Return (updated_prefs, top_k_recommendations)
    """
    prefs = extract_preferences_from_text(user_text, existing_preferences)

    scored: List[Tuple[int, Dict[str, Any]]] = []
    for item in MATTRESS_CATALOG:
        s = score_mattress(item, prefs)
        scored.append((s, item))

    # sort by score desc
    scored.sort(key=lambda x: x[0], reverse=True)

    # take top-k, but only those with positive score
    top_items: List[Dict[str, Any]] = []
    for score, item in scored[:limit]:
        if score <= 0:
            continue
        # project to a response-friendly shape
        top_items.append(
            {
                "id": item["id"],
                "name": item["name"],
                "score": score,
                "firmness": item["firmness"],
                "best_for": item["best_for"],
                "price": item["price"],
                "cooling": item["cooling"],
                "description": item["description"],
            }
        )

    return prefs, top_items