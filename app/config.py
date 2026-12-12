import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.getenv("DATA_DIR", ROOT / "data"))
SANDBOX = ROOT / "sandbox"

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
MODEL_FAST = os.getenv("MODEL_FAST", "")
MODEL_SMART = os.getenv("MODEL_SMART", "") or MODEL_FAST
# Rupees or dollars per 1000 tokens, whichever you report in.
PRICE_PER_1K = float(os.getenv("PRICE_PER_1K", "0"))
DEMO_KEY = os.getenv("DEMO_KEY", "")

MAX_STEPS = 30            # tool rounds per user message
MAX_CASE_TOKENS = 200_000  # hard budget per case
MAX_FAILED_TESTS = 3       # failed fix attempts before escalation
