import time, requests, pandas as pd
from flask import Flask, render_template
from flask_socketio import SocketIO

app = Flask(__name__)
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

# ---------------- Trading State ----------------
START_BALANCE = 200.0
balance = START_BALANCE
floating_pnl = 0.0
position = 0
entry_price = 0.0
trade_id = 0
trade_log = []

RISK_PERCENT = 0.02  # 2% per trade
STOP_PERC = 0.005    # 0.5%
TAKE_PERC = 0.02     # 2.0%  (4R trade)
COMMISSION_PERC = 0.00075  # 0.075% per side (typical Binance)
BALANCE_FLOOR = 0.8 * START_BALANCE
trading_enabled = True

# ---------------- Routes ----------------
@app.route("/")
def index():
    return render_template("index.html")

# ---------------- Utils ----------------
def get_trend(symbol="BTCUSDT"):
    df = get_binance_data(symbol, interval="1h", limit=100)
    df["ma50"] = df["close"].rolling(50).mean()
    df["ma200"] = df["close"].rolling(200).mean()

    last = df.iloc[-1]
    if last["ma50"] > last["ma200"]:
        return 1   # bullish
    elif last["ma50"] < last["ma200"]:
        return -1  # bearish
    return 0

def get_binance_data(symbol="BTCUSDT", interval="15m", limit=100):
    url = f"https://api.binance.com/api/v3/klines?symbol={symbol}&interval={interval}&limit={limit}"
    data = requests.get(url).json()
    df = pd.DataFrame(data, columns=[
        "open_time","open","high","low","close","volume",
        "close_time","quote_av","trades","tb_base_av","tb_quote_av","ignore"
    ])
    df["close"] = df["close"].astype(float)
    df["open"] = df["open"].astype(float)
    return df

def compute_signals(df, trend):
    df["ma20"] = df["close"].rolling(20).mean()
    df["ma50"] = df["close"].rolling(50).mean()
    df["rsi"] = 100 - (100 / (1 + (
        df["close"].diff().clip(lower=0).rolling(14).mean() /
        -df["close"].diff().clip(upper=0).rolling(14).mean()
    )))

    signal = 0
    last = df.iloc[-1]

    # LONG: higher TF uptrend + pullback
    if trend == 1 and last["ma20"] > last["ma50"] and last["rsi"] < 45:
        signal = 1

    # SHORT: higher TF downtrend + pullback
    elif trend == -1 and last["ma20"] < last["ma50"] and last["rsi"] > 55:
        signal = -1

    return signal

def open_trade(direction, price):
    global position, entry_price, trade_id, balance
    if balance <= BALANCE_FLOOR:
        return
    # Deduct commission on opening
    commission_cost = COMMISSION_PERC * balance * RISK_PERCENT
    balance -= commission_cost

    position = direction
    entry_price = price
    trade_id += 1
    trade_log.append({
        "id": trade_id,
        "type": "LONG" if direction == 1 else "SHORT",
        "entry": round(entry_price, 2),
        "exit": None,
        "pnl": None,
        "commission": round(commission_cost, 4)
    })

def close_trade(price, reason):
    global position, entry_price, balance, floating_pnl
    trade_risk = RISK_PERCENT * balance
    pnl = (price - entry_price) * position * trade_risk / entry_price

    # Deduct commission on closing
    commission_cost = COMMISSION_PERC * balance * RISK_PERCENT
    pnl -= commission_cost
    balance += pnl
    floating_pnl = 0.0

    trade_log[-1]["exit"] = round(price, 2)
    trade_log[-1]["pnl"] = round(pnl, 2)
    trade_log[-1]["reason"] = reason
    trade_log[-1]["commission"] += round(commission_cost, 4)

    position = 0
    entry_price = 0.0

# ---------------- Main Loop ----------------
def trading_loop():
    global floating_pnl, trading_enabled

    while True:
        trend = get_trend()
        df = get_binance_data(interval="15m")
        signal = compute_signals(df, trend)
        price = df["close"].iloc[-1]

        # Open trade (rare)
        if trading_enabled and position == 0 and signal != 0:
            open_trade(signal, price)

        # Manage open trade
        if position != 0:
            trade_risk = RISK_PERCENT * balance
            floating_pnl = (price - entry_price) * position * trade_risk / entry_price

            if position == 1:
                if price <= entry_price * (1 - STOP_PERC):
                    close_trade(price, "STOP_LOSS")
                elif price >= entry_price * (1 + TAKE_PERC):
                    close_trade(price, "TAKE_PROFIT")

            elif position == -1:
                if price >= entry_price * (1 + STOP_PERC):
                    close_trade(price, "STOP_LOSS")
                elif price <= entry_price * (1 - TAKE_PERC):
                    close_trade(price, "TAKE_PROFIT")

        socketio.emit("update", {
            "price": round(price, 2),
            "balance": round(balance + floating_pnl, 2),
            "floating_pnl": round(floating_pnl, 2),
            "position": position,
            "entry": round(entry_price, 2) if entry_price else None,
            "trades": trade_log[-20:]
        })

        if balance <= BALANCE_FLOOR:
            trading_enabled = False

        time.sleep(60)  # CHECK ONCE PER CANDLE


# ---------------- Run ----------------
if __name__ == "__main__":
    socketio.start_background_task(trading_loop)
    socketio.run(app, host="0.0.0.0", port=5001)
