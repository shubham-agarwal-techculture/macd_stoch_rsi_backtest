import argparse
import pandas as pd
import numpy as np
import psycopg2
from ta.trend import MACD
from ta.momentum import StochRSIIndicator


# =====================================================
# CONFIG
# =====================================================

QUESTDB_HOST = "192.168.1.26"
QUESTDB_PORT = 8812
QUESTDB_DB = "qdb"
QUESTDB_USER = "admin"
QUESTDB_PASSWORD = "quest"

START_DATE = "2026-01-01"
END_DATE = "2026-05-31"

LOT_SIZE = 65
BROKERAGE_PER_LEG = 0
SLIPPAGE = 0.0

TIMEFRAME_MINUTES = 1
TRADE_LOG_FILE = "trade_log.csv"
INDICATOR_LOG_FILE = "indicator_log.csv"


# =====================================================
# QUESTDB
# =====================================================


def get_connection():
    return psycopg2.connect(
        host=QUESTDB_HOST,
        port=QUESTDB_PORT,
        dbname=QUESTDB_DB,
        user=QUESTDB_USER,
        password=QUESTDB_PASSWORD,
    )


# =====================================================
# DATA LOADING
# =====================================================


def load_futures_data(conn, start_date, end_date):

    query = f"""
    SELECT
        date,
        open,
        high,
        low,
        close,
        volume,
        oi
    FROM nfo_nifty_futures
    WHERE expiry_rank = 1
      AND date >= '{start_date}'
      AND date <= '{end_date}'
    ORDER BY date
    """

    df = pd.read_sql(query, conn)

    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date").reset_index(drop=True)

    return df


def load_option_price(conn, timestamp, strike, expiry, option_type):
    query = f"""
    SELECT close
    FROM nfo_nifty_options
    WHERE date = '{timestamp}'
      AND strike = {strike}
      AND expiry = '{expiry}'
      AND instrument_type = '{option_type}'
    LIMIT 1
    """

    df = pd.read_sql(query, conn)

    if len(df) == 0:
        return None

    return float(df.iloc[0]["close"])


def get_nearest_expiry(conn, timestamp):

    query = f"""
    SELECT MIN(expiry) AS expiry
    FROM nfo_nifty_options
    WHERE expiry >= '{timestamp}'
    """

    df = pd.read_sql(query, conn)

    if len(df) == 0:
        return None

    return pd.to_datetime(df.iloc[0]["expiry"])


def resample_to_timeframe(df: pd.DataFrame, timeframe_minutes: int) -> pd.DataFrame:
    if timeframe_minutes == 1:
        return df.copy()

    if timeframe_minutes <= 0:
        raise ValueError("timeframe_minutes must be a positive integer")

    df = df.copy()
    df = df.set_index("date")

    frequency = f"{timeframe_minutes}min"
    resampled = df.resample(frequency, label="right", closed="right").agg(
        {
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum",
            "oi": "last",
        }
    )

    resampled = resampled.dropna(subset=["open", "close"]).reset_index()
    return resampled


# =====================================================
# INDICATORS
# =====================================================


def compute_indicators(df):

    macd_obj = MACD(close=df["close"], window_fast=12, window_slow=26, window_sign=9)
    stochrsi_obj = StochRSIIndicator(close=df["close"], window=14, smooth1=3, smooth2=3)

    df["macd"] = macd_obj.macd()
    df["signal"] = macd_obj.macd_signal()
    # we want values of k and d to be in 0-100 range for easier interpretation
    df["k"] = stochrsi_obj.stochrsi_k() * 100
    df["d"] = stochrsi_obj.stochrsi_d() * 100

    return df


# =====================================================
# SIGNALS
# =====================================================


def bullish_macd_cross(df, idx):

    return (
        df["macd"].iloc[idx - 1] <= df["signal"].iloc[idx - 1]
        and df["macd"].iloc[idx] > df["signal"].iloc[idx]
    )


def bearish_macd_cross(df, idx):

    return (
        df["macd"].iloc[idx - 1] >= df["signal"].iloc[idx - 1]
        and df["macd"].iloc[idx] < df["signal"].iloc[idx]
    )


def stoch_bear_cross(df, idx):

    return (
        df["k"].iloc[idx - 1] >= df["d"].iloc[idx - 1]
        and df["k"].iloc[idx] < df["d"].iloc[idx]
    )


def stoch_bull_cross(df, idx):

    return (
        df["k"].iloc[idx - 1] <= df["d"].iloc[idx - 1]
        and df["k"].iloc[idx] > df["d"].iloc[idx]
    )


# =====================================================
# BACKTEST
# =====================================================


def backtest(df, conn):

    trades = []

    position = None

    for i in range(50, len(df)):
        row = df.iloc[i]

        timestamp = row["date"]

        # =========================================
        # ENTRY
        # =========================================

        if position is None:
            if bullish_macd_cross(df, i) and row["k"] > 80:
                strike = round(row["close"] / 50) * 50

                expiry = get_nearest_expiry(conn, timestamp)

                ce_price = load_option_price(conn, timestamp, strike, expiry, "CE")

                pe_price = load_option_price(conn, timestamp, strike, expiry, "PE")

                if ce_price is None or pe_price is None:
                    continue

                position = {
                    "direction": "LONG",
                    "entry_time": timestamp,
                    "expiry": expiry,
                    "strike": strike,
                    "future_entry": row["close"],
                    "ce_entry": ce_price,
                    "pe_entry": pe_price,
                }

            elif bearish_macd_cross(df, i) and row["k"] < 20:
                strike = round(row["close"] / 50) * 50

                expiry = get_nearest_expiry(conn, timestamp)

                ce_price = load_option_price(conn, timestamp, strike, expiry, "CE")

                pe_price = load_option_price(conn, timestamp, strike, expiry, "PE")

                if ce_price is None or pe_price is None:
                    continue

                position = {
                    "direction": "SHORT",
                    "entry_time": timestamp,
                    "expiry": expiry,
                    "strike": strike,
                    "future_entry": row["close"],
                    "ce_entry": ce_price,
                    "pe_entry": pe_price,
                }

        # =========================================
        # EXIT
        # =========================================

        else:
            exit_trade = False
            exit_reason = None

            if position["direction"] == "LONG":
                if bearish_macd_cross(df, i):
                    exit_trade = True
                    exit_reason = "MACD_REVERSAL"

                elif stoch_bear_cross(df, i):
                    exit_trade = True
                    exit_reason = "STOCH_CROSS"

            else:
                if bullish_macd_cross(df, i):
                    exit_trade = True
                    exit_reason = "MACD_REVERSAL"

                elif stoch_bull_cross(df, i):
                    exit_trade = True
                    exit_reason = "STOCH_CROSS"

            if not exit_trade:
                continue

            ce_exit = load_option_price(
                conn, timestamp, position["strike"], position["expiry"], "CE"
            )

            pe_exit = load_option_price(
                conn, timestamp, position["strike"], position["expiry"], "PE"
            )

            if ce_exit is None or pe_exit is None:
                continue

            if position["direction"] == "LONG":
                ce_pnl = ce_exit - position["ce_entry"]
                pe_pnl = position["pe_entry"] - pe_exit

            else:
                ce_pnl = position["ce_entry"] - ce_exit
                pe_pnl = pe_exit - position["pe_entry"]

            total_pnl = (ce_pnl + pe_pnl) * LOT_SIZE

            trades.append(
                {
                    "direction": position["direction"],
                    "entry_time": position["entry_time"],
                    "exit_time": timestamp,
                    "expiry": position["expiry"],
                    "strike": position["strike"],
                    "future_entry": position["future_entry"],
                    "future_exit": row["close"],
                    "ce_entry": position["ce_entry"],
                    "ce_exit": ce_exit,
                    "pe_entry": position["pe_entry"],
                    "pe_exit": pe_exit,
                    "ce_pnl": ce_pnl,
                    "pe_pnl": pe_pnl,
                    "total_pnl": total_pnl,
                    "exit_reason": exit_reason,
                }
            )

            position = None

    return pd.DataFrame(trades)


# =====================================================
# MAIN
# =====================================================


def main():

    parser = argparse.ArgumentParser(
        description="Run MACD/StochRSI backtest on resampled future data."
    )
    parser.add_argument(
        "--timeframe",
        type=int,
        default=TIMEFRAME_MINUTES,
        help="Timeframe in minutes to aggregate raw 1-minute data (e.g. 1, 5, 10, 15)",
    )
    args = parser.parse_args()

    conn = get_connection()

    futures = load_futures_data(conn, START_DATE, END_DATE)
    futures = resample_to_timeframe(futures, args.timeframe)

    if args.timeframe != 1:
        print(f"Resampled raw 1-minute data to {args.timeframe}-minute bars.")

    futures = compute_indicators(futures)

    indicator_file = (
        INDICATOR_LOG_FILE
        if args.timeframe == 1
        else f"indicator_log_{args.timeframe}m.csv"
    )
    trade_file = (
        TRADE_LOG_FILE if args.timeframe == 1 else f"trade_log_{args.timeframe}m.csv"
    )

    # Save indicator calculations to CSV for analysis
    indicator_cols = [
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "oi",
        "macd",
        "signal",
        "k",
        "d",
    ]

    try:
        futures.loc[:, indicator_cols].to_csv(indicator_file, index=False)
        print(f"Wrote indicator log to {indicator_file}")
    except Exception as e:
        print("Failed to write indicator log:", e)

    trades = backtest(futures, conn)

    trades.to_csv(trade_file, index=False)

    print(trades.head())

    print()
    print("Total Trades:", len(trades))
    print("Net PnL:", trades["total_pnl"].sum())

    conn.close()


if __name__ == "__main__":
    main()
