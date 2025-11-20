# backend/main.py
import os
import logging
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

from backend.graph import compiled_app
from backend.models import ChatRequest, ChatResponse
from backend.tools import INIT_PUBLIC_DATA

load_dotenv()

log_level = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(level=log_level, format="%(asctime)s %(levelname)s %(name)s - %(message)s")
logger = logging.getLogger("cloudnest.api")
logger.setLevel(log_level)
if not logger.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s - %(message)s"))
    logger.addHandler(_h)
logger.propagate = False

app = FastAPI(title="D2C Mattress Bot")

origins = [
    os.getenv("ALLOWED_ORIGIN", "http://localhost:5173"),
    "http://localhost:3000",
    "http://127.0.0.1:5173",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/public-data")
def public_data():
    # for frontend to show products even without chat
    return INIT_PUBLIC_DATA


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    """
    Frontend sends:
    - messages: [{role: "user"/"assistant", content: "..."}]
    - optionally: email, order_number
    We run the LangGraph and return assistant message + maybe followup flags
    """
    try:
        logger.info(
            "endpoint=/chat received messages=%d has_email=%s has_order=%s",
            len(req.messages),
            bool(req.email),
            bool(req.order_number),
        )
        # LangGraph expects a state-like dict
        initial_state = {
            "messages": [m.dict() for m in req.messages],
            "customer_authed": False,
            "customer_email": req.email,
            "order_number": req.order_number,
        }

        # run one turn
        result_state = compiled_app.invoke(initial_state)

        logger.info(
            "endpoint=/chat result intent=%s authed=%s missing=%s has_tool_result=%s",
            result_state.get("intent"),
            result_state.get("customer_authed"),
            result_state.get("missing_field"),
            bool(result_state.get("tool_result")),
        )

        # last assistant msg
        assistant_msgs = [m for m in result_state["messages"] if m["role"] == "assistant"]
        last_assistant = assistant_msgs[-1]["content"] if assistant_msgs else "I’m here."

        return ChatResponse(
            reply=last_assistant,
            state={
                "customer_authed": result_state.get("customer_authed", False),
                "customer_email": result_state.get("customer_email"),
                "order_number": result_state.get("order_number"),
                "intent": result_state.get("intent"),
            },
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))