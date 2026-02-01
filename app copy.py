import time, requests, pandas as pd
from flask import Flask, render_template
from flask_socketio import SocketIO
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

app = Flask(__name__)
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")
# ---------------- Email Settings ----------------
EMAIL_ENABLED = True
EMAIL_FROM = "ahmedkhawarbs@gmail.com"       # your Gmail
EMAIL_PASSWORD = "wxiduvnqrvquhtaj"      # use App Password, not regular Gmail password
EMAIL_TO = "ahmedkhawarbs@gmail.com"         # can be same or multiple recipients
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587
def send_email(subject, body):
    if not EMAIL_ENABLED:
        return
    try:
        msg = MIMEMultipart()
        msg["From"] = EMAIL_FROM
        msg["To"] = EMAIL_TO
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))

        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(EMAIL_FROM, EMAIL_PASSWORD)
        server.send_message(msg)
        server.quit()
        print(f"[EMAIL SENT] {subject}")
    except Exception as e:
        print(f"[EMAIL ERROR] {e}")

# ---------------- Trading State ----------------
START_BALANCE = 200.0
balance = START_BALANCE
floating_pnl = 0.0
position = 0
entry_price = 0.0
trade_id = 0
trade_log = []

RISK_PERCENT = 0.02  # 2% per trade
STOP_PERC = 0.001    # 0.1%
TAKE_PERC = 0.0015   # 0.15%
COMMISSION_PERC = 0.00075  # 0.075% per side (typical Binance)
BALANCE_FLOOR = 0.8 * START_BALANCE
trading_enabled = True

# ---------------- Routes ----------------
@app.route("/")
def index():
    return render_template("index.html")

# ---------------- Utils ----------------
def get_binance_data(symbol="BTCUSDT", interval="1m", limit=100):
    """
    Fetches the last 100 1-minute candles.
    """
    url = f"https://api.binance.com/api/v3/klines?symbol={symbol}&interval={interval}&limit={limit}"
    data = requests.get(url).json()
    df = pd.DataFrame(data, columns=[
        "open_time","open","high","low","close","volume",
        "close_time","quote_av","trades","tb_base_av","tb_quote_av","ignore"
    ])
    df["close"] = df["close"].astype(float)
    df["open"] = df["open"].astype(float)
    return df

def compute_signals(df):
    """
    Compute signals based on SMA crossover + RSI filter.
    Uses SMA5 (fast) and SMA25 (slow).
    """
    df["sma5"] = df["close"].rolling(5).mean()   # fast SMA
    df["sma25"] = df["close"].rolling(25).mean() # slow SMA

    delta = df["close"].diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    df["rsi"] = 100 - (100 / (1 + (gain.rolling(7).mean() / loss.rolling(7).mean())))

    df["signal"] = 0

    # avoid signal if SMA or RSI is not ready
    last = df.iloc[-1]
    #if pd.isna(last["sma5"]) or pd.isna(last["sma25"]) or pd.isna(last["rsi"]):
    #    return df

    # SMA crossover logic
    prev = df.iloc[-2]  # previous candle
    # bullish crossover
    if prev["sma5"] <= prev["sma25"] and last["sma5"] > last["sma25"] and last["rsi"] < 50:
        df.at[df.index[-1], "signal"] = 1
    # bearish crossover
    elif prev["sma5"] >= prev["sma25"] and last["sma5"] < last["sma25"] and last["rsi"] > 50:
        df.at[df.index[-1], "signal"] = -1

    return df

def open_trade(direction, price):
    global position, entry_price, trade_id, balance
    if balance <= BALANCE_FLOOR:
        return
    # Deduct commission on opening
    trade_size = RISK_PERCENT * balance
    commission_cost = trade_size * COMMISSION_PERC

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

    # Send email
    body = f"Trade Opened:\nID: {trade_id}\nType: {'LONG' if direction==1 else 'SHORT'}\nEntry: {entry_price}\nCommission: {round(commission_cost,4)}"
    send_email("Trade Opened", body)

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

    # Send email
    body = f"Trade Closed:\nID: {trade_log[-1]['id']}\nType: {trade_log[-1]['type']}\nEntry: {trade_log[-1]['entry']}\nExit: {price}\nPnL: {round(pnl,2)}\nReason: {reason}\nTotal Commission: {trade_log[-1]['commission']}"
    send_email("Trade Closed", body)

    position = 0
    entry_price = 0.0

# ---------------- Main Loop ----------------
def trading_loop():
    global floating_pnl, trading_enabled
    while True:
        df = get_binance_data()
        df = compute_signals(df)
        price = df["close"].iloc[-1]
        signal = df["signal"].iloc[-1]

        # open trade
        if trading_enabled and position == 0 and signal != 0:
            open_trade(signal, price)

        # update floating pnl
        if position != 0:
            trade_risk = RISK_PERCENT * balance
            floating_pnl = (price - entry_price) * position * trade_risk / entry_price
            # stop loss / take profit
            if position == 1 and price <= entry_price * (1 - STOP_PERC):
                close_trade(price, "STOP_LOSS")
            elif position == 1 and price >= entry_price * (1 + TAKE_PERC):
                close_trade(price, "TAKE_PROFIT")
            elif position == -1 and price >= entry_price * (1 + STOP_PERC):
                close_trade(price, "STOP_LOSS")
            elif position == -1 and price <= entry_price * (1 - TAKE_PERC):
                close_trade(price, "TAKE_PROFIT")

        socketio.emit("update", {
            "price": float(round(price, 2)),
            "balance": float(round(balance + floating_pnl, 2)),
            "floating_pnl": float(round(floating_pnl, 2)),
            "position": int(position),
            "entry": float(round(entry_price, 2)) if entry_price else None,
            "trades": trade_log[-20:]
        })

        # stop if balance hits floor
        if balance <= BALANCE_FLOOR:
            trading_enabled = False

        time.sleep(5)

# ---------------- Run ----------------
if __name__ == "__main__":
    socketio.start_background_task(trading_loop)
    socketio.run(app, host="0.0.0.0", port=5001)
