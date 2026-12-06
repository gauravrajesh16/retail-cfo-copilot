"""Environment-backed runtime configuration."""
import os
from dotenv import load_dotenv

load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
GEMINI_BASE_URL = os.getenv("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/").strip()
DATABASE_PATH = os.getenv("DATABASE_PATH", "data/retail_cfo.db").strip()
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
# Optional Finance-owned threshold. Intentionally unset by default.
_raw_target = os.getenv("FINANCE_GROSS_MARGIN_TARGET_PCT", "").strip()
try:
    GROSS_MARGIN_TARGET_PCT = float(_raw_target) if _raw_target else None
except ValueError as exc:
    raise RuntimeError("FINANCE_GROSS_MARGIN_TARGET_PCT must be numeric when supplied.") from exc
if GROSS_MARGIN_TARGET_PCT is not None and not 0 < GROSS_MARGIN_TARGET_PCT <= 100:
    raise RuntimeError("FINANCE_GROSS_MARGIN_TARGET_PCT must be greater than 0 and at most 100.")

_raw_anomaly = os.getenv("COST_ANOMALY_THRESHOLD_PCT", "12.5").strip()
try:
    COST_ANOMALY_THRESHOLD_PCT = float(_raw_anomaly)
except ValueError as exc:
    raise RuntimeError("COST_ANOMALY_THRESHOLD_PCT must be numeric.") from exc
if not 0 < COST_ANOMALY_THRESHOLD_PCT <= 100:
    raise RuntimeError("COST_ANOMALY_THRESHOLD_PCT must be greater than 0 and at most 100.")
