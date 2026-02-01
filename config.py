import os
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("TWELVE_DATA_API_KEY")
PAIR = "EUR/USD"
INTERVAL = "15min"

if not API_KEY:
    raise RuntimeError("Missing TWELVE_DATA_API_KEY")
