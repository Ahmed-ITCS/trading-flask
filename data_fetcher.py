import pandas as pd
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(BASE_DIR, "EURUSD_historical_data.csv")

def fetch_latest_data():
    df = pd.read_csv(
        CSV_PATH,
        engine="python",
        sep=",",
        skip_blank_lines=True
    )

    df.columns = [c.strip() for c in df.columns]
    print("CSV COLUMNS:", df.columns.tolist())

    REQUIRED = ["Date", "Open", "High", "Low", "Close"]
    for col in REQUIRED:
        if col not in df.columns:
            raise RuntimeError(f"Missing column: {col}. Found: {df.columns.tolist()}")

    df = df.rename(columns={
        "Open": "open",
        "High": "high",
        "Low": "low",
        "Close": "close"
    })

    df["Date"] = pd.to_datetime(df["Date"], errors="raise")

    for col in ["open", "high", "low", "close"]:
        df[col] = df[col].astype(str).str.replace(",", "", regex=False).astype(float)

    df = df.sort_values("Date").reset_index(drop=True)
    return df

def compute_signals(df):
    df["ma20"] = df["close"].rolling(20).mean()
    df["ma50"] = df["close"].rolling(50).mean()

    delta = df["close"].diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    rs = gain.rolling(14).mean() / loss.rolling(14).mean()
    df["rsi"] = 100 - (100 / (1 + rs))

    df["signal"] = 0
    df.loc[(df["ma20"] > df["ma50"]) & (df["rsi"] < 30), "signal"] = 1
    df.loc[(df["ma20"] < df["ma50"]) & (df["rsi"] > 70), "signal"] = -1

    return df
