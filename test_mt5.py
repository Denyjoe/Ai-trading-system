import MetaTrader5 as mt
from datetime import datetime, timezone
import pandas as pd

# === Initialize MT5 ===
connected = mt.initialize(login=210405497, password="Godlovers2#", server="Exness-MT5Trial9")

if not connected:
    print("❌ MT5 connection failed.")
    print("Error code:", mt.last_error())
    quit()
else:
    print("✅ MT5 connected successfully.")

# === Fetch Data ===
symbol = 'BTCUSDm'

rates = mt.copy_rates_range(
    symbol,
    mt.TIMEFRAME_M1,
    datetime(2025, 5, 1, tzinfo=timezone.utc),
    datetime.now(timezone.utc)
)

df = pd.DataFrame(rates)

if df.empty:
    print("⚠️ No data fetched. Check if symbol is in Market Watch.")
else:
    print("✅ Data fetched successfully:")
    print(df.head())

# === Shut Down ===
mt.shutdown()
