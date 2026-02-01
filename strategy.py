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
