# backend/graph.py
import os
from typing import TypedDict, List, Optional, Dict, Any
import re
import logging

from dotenv import load_dotenv
load_dotenv()

from langgraph.graph import StateGraph, END
from openai import OpenAI

from backend.prompts import INTENT_PROMPT, ASSISTANT_STYLE_PROMPT
from backend import tools

try:
    from backend import recommender
except Exception:
    recommender = None

logger = logging.getLogger("cloudnest.graph")
_level = os.getenv("LOG_LEVEL", "INFO").upper()
logger.setLevel(_level)
if not logger.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s - %(message)s"))
    logger.addHandler(_h)
logger.propagate = False


def get_client():
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY not set. Put it in .env at project root.")
    return OpenAI(api_key=api_key)


class ChatState(TypedDict, total=False):
    messages: List[dict]
    intent: Optional[str]
    customer_authed: bool
    customer_email: Optional[str]
    order_number: Optional[str]
    tool_result: Optional[dict]
    missing_field: Optional[str]
    preferences: Optional[Dict[str, Any]]
    recommendations: Optional[List[Dict[str, Any]]]


def _call_intent_llm(user_text: str) -> str:
    prompt = INTENT_PROMPT + "\nUser: " + user_text
    client = get_client()
    resp = client.responses.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        input=prompt,
    )
    return resp.output[0].content[0].text.strip()


def intent_router(state: ChatState):
    logger.info("node=intent_router entering")
    last_user_msg = ""
    for m in reversed(state["messages"]):
        if m["role"] == "user":
            last_user_msg = m["content"]
            break
    intent = _call_intent_llm(last_user_msg)
    state["intent"] = intent
    logger.info("node=intent_router detected_intent=%s", intent)
    return state


def auth_guard(state: ChatState):
    logger.info(
        "node=auth_guard intent=%s email_present=%s order_present=%s",
        state.get("intent"),
        bool(state.get("customer_email")),
        bool(state.get("order_number")),
    )
    # If we're in an auth-requiring flow, try to extract missing fields from latest user message
    requires_auth = state["intent"] in ("order_status", "change_address") or state.get("missing_field") == "auth"

    if requires_auth:
        last_user_msg = ""
        for m in reversed(state["messages"]):
            if m["role"] == "user":
                last_user_msg = m["content"]
                break

        # Fill email if missing
        if not state.get("customer_email") and last_user_msg:
            email_match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", last_user_msg)
            if email_match:
                state["customer_email"] = email_match.group(0)
                logger.info("node=auth_guard extracted_email=1")

        # Fill order number if missing (e.g., CN-1001)
        if not state.get("order_number") and last_user_msg:
            order_match = re.search(r"\bCN-\d{3,}\b", last_user_msg, flags=re.IGNORECASE)
            if order_match:
                state["order_number"] = order_match.group(0).upper()
                logger.info("node=auth_guard extracted_order_number=1")

        if not state.get("customer_email") or not state.get("order_number"):
            state["missing_field"] = "auth"
            state["customer_authed"] = False
            logger.info("node=auth_guard auth_status=missing")
        else:
            state["missing_field"] = None
            state["customer_authed"] = True
            logger.info("node=auth_guard auth_status=ok")
    else:
        state["missing_field"] = None
    return state


def collect_preferences(state: ChatState):
    """
    For product-related intents, normalize or initialize the user's preference profile
    before we hit tools / LLM. This makes the bot contextual across turns.
    """
    intent = state.get("intent")
    if intent not in ("product_info", "product_recommendation"):
        return state

    # get last user message
    last_user_msg = ""
    for m in reversed(state["messages"]):
        if m["role"] == "user":
            last_user_msg = m["content"]
            break

    # ensure preferences dict exists
    prefs = state.get("preferences") or {
        "sleeper_type": None,
        "firmness": None,
        "problems": [],
        "budget": None,
        "hot_sleeper": None,
    }

    # If we have a recommender module, let it do smarter extraction
    if recommender is not None and hasattr(recommender, "extract_preferences_and_recommend"):
        try:
            rec_out = recommender.extract_preferences_and_recommend(last_user_msg, prefs)
            # Support both tuple-style and dict-style return values
            if isinstance(rec_out, tuple):
                # recommender returned (new_prefs, recos)
                new_prefs, recos = rec_out
            else:
                # recommender returned {"preferences": {...}, "recommendations": [...]}
                new_prefs = rec_out.get("preferences") or prefs
                recos = rec_out.get("recommendations") or []
            # Update state
            state["preferences"] = new_prefs or prefs
            
            # Only set recommendations if we have sufficient preferences
            # Require at least one key preference (sleep position, firmness, or budget) to recommend
            has_sufficient_prefs = (
                new_prefs.get("sleeper_type") is not None or
                new_prefs.get("firmness") is not None or
                new_prefs.get("budget") is not None or
                new_prefs.get("hot_sleeper") is not None or
                (isinstance(new_prefs.get("problems"), list) and len(new_prefs.get("problems", [])) > 0)
            )
            
            if recos and has_sufficient_prefs:
                # pre-fill tool_result so tool_exec/response_node can use it directly
                state["tool_result"] = {"recommendations": recos}
            else:
                # Clear any pre-existing recommendations if we don't have enough preferences
                state["tool_result"] = None
            return state
        except Exception as e:
            logger.exception("node=collect_preferences error=%s", e)

    # fallback: do a very small preference extraction here
    text_lower = last_user_msg.lower()
    if "side" in text_lower:
        prefs["sleeper_type"] = "side"
    elif "back" in text_lower:
        prefs["sleeper_type"] = "back"
    elif "stomach" in text_lower:
        prefs["sleeper_type"] = "stomach"

    if "soft" in text_lower:
        prefs["firmness"] = "soft"
    elif "medium" in text_lower:
        # detect "medium firm" first
        if "medium firm" in text_lower or "medium-firm" in text_lower:
            prefs["firmness"] = "medium-firm"
        else:
            prefs["firmness"] = "medium"
    elif "firm" in text_lower:
        prefs["firmness"] = "firm"

    if "hot" in text_lower or "warm" in text_lower:
        prefs["hot_sleeper"] = True

    # basic budget keywords
    if "cheap" in text_lower or "low budget" in text_lower or "under 800" in text_lower:
        prefs["budget"] = "low"
    elif "around 1k" in text_lower or "1000" in text_lower or "mid" in text_lower:
        prefs["budget"] = "mid"
    elif "premium" in text_lower or "high" in text_lower:
        prefs["budget"] = "high"

    state["preferences"] = prefs
    return state


def tool_exec(state: ChatState):
    logger.info("node=tool_exec intent=%s", state.get("intent"))
    # if a previous node already put recommendations into tool_result, keep it
    if state.get("tool_result") and "recommendations" in state["tool_result"]:
        logger.info("node=tool_exec detected_pre_filled_recommendations=1")
        return state

    intent = state["intent"]
    result = {}

    if state.get("missing_field") == "auth":
        state["tool_result"] = None
        logger.info("node=tool_exec blocked_missing_auth=1")
        return state

    if intent == "product_info":
        user_text = next(m["content"] for m in reversed(state["messages"]) if m["role"] == "user")
        prod = tools.get_product_by_name(user_text)
        if prod:
            result = {"product": prod}
            logger.info("node=tool_exec path=product_info hit=exact")
        else:
            result = {"products": tools.list_products()}
            logger.info("node=tool_exec path=product_info hit=list")
    elif intent == "product_recommendation":
        user_text = next(m["content"] for m in reversed(state["messages"]) if m["role"] == "user")
        recs = tools.recommend_products(user_text)
        result = {"recommendations": recs}
        logger.info("node=tool_exec path=product_recommendation count=%d", len(recs))
    elif intent == "returns_refunds":
        result = tools.get_return_policy()
        logger.info("node=tool_exec path=returns_refunds")
    elif intent == "order_status":
        r = tools.get_order_status(state["customer_email"], state["order_number"])
        result = r
        logger.info("node=tool_exec path=order_status error=%s", str(r.get("error")) if isinstance(r, dict) else "none")
    elif intent == "change_address":
        result = {"ok": False, "message": "Address change not allowed after dispatch."}
        logger.info("node=tool_exec path=change_address")
    else:
        result = {}
        logger.info("node=tool_exec path=unknown")

    state["tool_result"] = result
    return state


def response_node(state: ChatState):
    logger.info("node=response entering intent=%s missing=%s", state.get("intent"), state.get("missing_field"))
    user_text = next(m["content"] for m in reversed(state["messages"]) if m["role"] == "user")
    intent = state.get("intent")
    tool_result = state.get("tool_result")
    missing = state.get("missing_field")

    if missing == "auth":
        reply = (
            "I can look up your order. Please share the email you used and the order number (like CN-1001). "
            "After that, I’ll tell you the exact status. Can I help you with anything else?"
        )
        state["messages"].append({"role": "assistant", "content": reply})
        logger.info("node=response auth_prompted=1")
        return state

    # For order_status, compose a direct concise message including items and shipping
    if intent == "order_status" and isinstance(tool_result, dict) and not tool_result.get("error"):
        items = tool_result.get("items", [])
        items_str = ", ".join([f"{it.get('name')} ({it.get('size')})" for it in items]) if items else ""
        parts = []
        parts.append(f"Order {tool_result.get('order_number')} is {tool_result.get('status')}")
        if items_str:
            parts.append(f"Items: {items_str}")
        if tool_result.get("carrier") and tool_result.get("tracking_id"):
            parts.append(f"Shipped via {tool_result.get('carrier')} (Tracking: {tool_result.get('tracking_id')})")
        if tool_result.get("eta"):
            parts.append(f"ETA: {tool_result.get('eta')}")
        if tool_result.get("shipping_address"):
            parts.append(f"Ship-to: {tool_result.get('shipping_address')}")
        reply = ". ".join(parts) + ".\n\nCan I help you with anything else?"
        state["messages"].append({"role": "assistant", "content": reply})
        logger.info("node=response composed_order_status reply_len=%d", len(reply))
        return state

    # For recommendations: first ask quick clarifying questions before recommending
    if intent == "product_recommendation":
        # Check if we have sufficient preferences before recommending
        prefs = state.get("preferences") or {}
        has_sufficient_prefs = (
            prefs.get("sleeper_type") is not None or
            prefs.get("firmness") is not None or
            prefs.get("budget") is not None or
            prefs.get("hot_sleeper") is not None or
            (isinstance(prefs.get("problems"), list) and len(prefs.get("problems", [])) > 0)
        )
        
        # Only recommend if we have sufficient preferences AND recommendations exist
        if has_sufficient_prefs and isinstance(tool_result, dict) and tool_result.get("recommendations"):
            top = tool_result["recommendations"][0]
            name = top.get("name") or top.get("id") or "one of our mattresses"
            desc = top.get("description") or ""
            reply = (
                f"I'd suggest {name}. {desc} It matches what you told me. "
                "Want to compare another one or ask about delivery/returns? Can I help you with anything else?"
            )
            state["messages"].append({"role": "assistant", "content": reply})
            logger.info("node=response used_pre_filled_recommendations=1")
            return state
        
        # Otherwise, ask for preferences first
        reply = (
            "Got it! To find the perfect mattress for you, I'd like to know a few things: "
            "Do you prefer soft, medium, or firm? "
            "Do you mostly sleep on your side, back, or stomach? "
            "Do you sleep hot, and what's your budget range? "
            "Can I help you with anything else?"
        )
        state["messages"].append({"role": "assistant", "content": reply})
        logger.info("node=response ask_clarifying_for_reco=1")
        return state

    # If product_info but no exact match, nudge with friendly clarifiers rather than listing in rigid bullets
    if intent == "product_info" and isinstance(tool_result, dict) and tool_result.get("products") and not tool_result.get("product"):
        reply = (
            "We have a few options. To narrow it down, what firmness do you like, "
            "how do you usually sleep, and do you tend to sleep hot? "
            "I can recommend one that fits best. Can I help you with anything else?"
        )
        state["messages"].append({"role": "assistant", "content": reply})
        logger.info("node=response ask_clarifying_for_product_info=1")
        return state

    tool_context = ""
    if tool_result:
        tool_context = f"Tool result: {tool_result}"

    final_prompt = f"""{ASSISTANT_STYLE_PROMPT}

User said: {user_text}
Detected intent: {intent}
{tool_context}

Write a friendly, human, short answer. Do not use Markdown or lists. Keep it conversational.
End with: "Can I help you with anything else?"
"""
    client = get_client()
    resp = client.responses.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        input=final_prompt,
    )
    answer = resp.output[0].content[0].text
    logger.info("node=response llm_called=1 answer_len=%d", len(answer) if isinstance(answer, str) else -1)

    state["messages"].append({"role": "assistant", "content": answer})
    return state


graph = StateGraph(ChatState)
graph.set_entry_point("intent_router")
graph.add_node("intent_router", intent_router)
graph.add_node("auth_guard", auth_guard)
graph.add_node("collect_preferences", collect_preferences)
graph.add_node("tool_exec", tool_exec)
graph.add_node("response_node", response_node)

graph.add_edge("intent_router", "auth_guard")
graph.add_edge("auth_guard", "collect_preferences")
graph.add_edge("collect_preferences", "tool_exec")
graph.add_edge("tool_exec", "response_node")
graph.add_edge("response_node", END)

compiled_app = graph.compile()