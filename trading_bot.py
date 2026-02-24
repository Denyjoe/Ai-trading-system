import MetaTrader5 as mt
import pandas as pd
from datetime import datetime, timezone, timedelta
import time

# Initialize MT5 connection with dynamic credentials
def initialize_mt5(login, password, server):
    if not mt.initialize(login=login, password=password, server=server):
        print("Failed to initialize MetaTrader5")
        return False
    return True

# Shutdown MT5 connection
def shutdown_mt5():
    mt.shutdown()
    print("MetaTrader5 connection closed")
    return True

# Fetch account balance and portfolio details
def get_account_info():
    account_info = mt.account_info()
    if account_info:
        return {
            "balance": account_info.balance,
            "equity": account_info.equity,
            "margin": account_info.margin,
            "free_margin": account_info.margin_free,
            "open_positions": len(mt.positions_get())
        }
    return None

# Fetch OHLC data
def fetch_ohlc(ticker='BTCUSDm', timeframe=mt.TIMEFRAME_M1, start_date=None, end_date=datetime.now(timezone.utc)):
    if start_date is None:
        start_date = datetime.now(timezone.utc) - timedelta(days=30)
    rates = mt.copy_rates_range(ticker, timeframe, start_date, end_date)
    if rates is None or len(rates) == 0:
        print(f"No data returned for {ticker} from {start_date} to {end_date}")
        return pd.DataFrame()
    ohlc = pd.DataFrame(rates)
    if 'time' not in ohlc.columns:
        print(f"Warning: 'time' column missing for {ticker}")
        return pd.DataFrame()
    ohlc['time'] = pd.to_datetime(ohlc['time'], unit='s')
    return ohlc

# Calculate ATR for dynamic stop-loss
def calculate_atr(ticker, timeframe=mt.TIMEFRAME_M1, period=14):
    ohlc = fetch_ohlc(ticker, timeframe)
    if ohlc.empty:
        return None
    ohlc['high_low'] = ohlc['high'] - ohlc['low']
    ohlc['high_prev_close'] = abs(ohlc['high'] - ohlc['close'].shift(1))
    ohlc['low_prev_close'] = abs(ohlc['low'] - ohlc['close'].shift(1))
    ohlc['tr'] = ohlc[['high_low', 'high_prev_close', 'low_prev_close']].max(axis=1)
    atr = ohlc['tr'].rolling(window=period).mean().iloc[-1]
    return atr

# Create order
def create_order(ticker, qty, order_type, price, sl, tp):
    request = {
        "action": mt.TRADE_ACTION_DEAL,
        "symbol": ticker,
        "volume": qty,
        "type": order_type,
        "price": price,
        "sl": sl,
        "tp": tp,
        "comment": "Open Position",
        "type_time": mt.ORDER_TIME_GTC,
        "type_filling": mt.ORDER_FILLING_IOC,
    }
    return mt.order_send(request)

# Close order
def close_order(ticker, qty, order_type, price, position):
    request = {
        "action": mt.TRADE_ACTION_DEAL,
        "symbol": ticker,
        "volume": qty,
        "type": order_type,
        "position": position,
        "price": price,
        "comment": "Close Position",
        "type_time": mt.ORDER_TIME_GTC,
        "type_filling": mt.ORDER_FILLING_IOC,
    }
    return mt.order_send(request)

# Get available trading symbols
def get_available_symbols():
    symbols = mt.symbols_get()
    return [symbol.name for symbol in symbols if symbol.visible and 'm' in symbol.name]

# Trading strategy for multiple tickers
def run_strategy(tickers=['BTCUSDm'], qty=0.01, sl_pct=0.05, tp_pct=0.1, iterations=1, use_atr=False, atr_multiplier=2):
    buy_order_type = mt.ORDER_TYPE_BUY
    sell_order_type = mt.ORDER_TYPE_SELL
    trade_events = []
    
    for _ in range(iterations):
        for ticker in tickers:
            # Fetch OHLC data
            ohlc = fetch_ohlc(ticker)
            if ohlc.empty:
                print(f"No OHLC data for {ticker}. Skipping iteration.")
                trade_events.append({"time": datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'), "event": f"No OHLC data for {ticker}"})
                continue
            
            # Get price data
            try:
                current_close = ohlc['close'].iloc[-1]
                last_close = ohlc['close'].iloc[-2]
                last_high = ohlc['high'].iloc[-2]
                last_low = ohlc['low'].iloc[-2]
            except IndexError:
                print(f"Insufficient OHLC data for {ticker}. Need at least 2 rows.")
                trade_events.append({"time": datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'), "event": f"Insufficient OHLC data for {ticker}"})
                continue
            
            # Define conditions
            long_condition = current_close > last_high
            short_condition = current_close < last_low
            closelong_condition = current_close < last_close
            closeshort_condition = current_close > last_close
            
            # Get current prices
            symbol_info = mt.symbol_info_tick(ticker)
            if not symbol_info:
                print(f"Failed to fetch price data for {ticker}")
                trade_events.append({"time": datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'), "event": f"Failed to fetch price data for {ticker}"})
                continue
            buy_price = symbol_info.ask
            sell_price = symbol_info.bid
            buy_sl = buy_price * (1 - sl_pct)
            buy_tp = buy_price * (1 + tp_pct)
            sell_sl = sell_price * (1 + sl_pct)
            sell_tp = sell_price * (1 - tp_pct)
            
            # Adjust stop-loss with ATR if enabled
            if use_atr:
                atr = calculate_atr(ticker)
                if atr:
                    buy_sl = buy_price - (atr * atr_multiplier)
                    buy_tp = buy_price + (atr * atr_multiplier * 2)
                    sell_sl = sell_price + (atr * atr_multiplier)
                    sell_tp = sell_price - (atr * atr_multiplier * 2)
            
            # Check all open positions for stop-loss triggers
            current_time = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
            positions = mt.positions_get(symbol=ticker)
            for pos in positions:
                pos_type = pos.type
                pos_ticket = pos.ticket
                pos_sl = pos.sl
                current_price = sell_price if pos_type == mt.ORDER_TYPE_BUY else buy_price
                if pos_type == mt.ORDER_TYPE_BUY and pos_sl != 0 and current_price <= pos_sl:
                    result = close_order(ticker, qty, sell_order_type, sell_price, pos_ticket)
                    if result.retcode == mt.TRADE_RETCODE_DONE:
                        print(f"Buy Position Closed for {ticker} due to stop-loss")
                        trade_events.append({"time": current_time, "event": f"Buy Position Closed for {ticker} due to stop-loss (Ticket: {pos_ticket})"})
                elif pos_type == mt.ORDER_TYPE_SELL and pos_sl != 0 and current_price >= pos_sl:
                    result = close_order(ticker, qty, buy_order_type, buy_price, pos_ticket)
                    if result.retcode == mt.TRADE_RETCODE_DONE:
                        print(f"Sell Position Closed for {ticker} due to stop-loss")
                        trade_events.append({"time": current_time, "event": f"Sell Position Closed for {ticker} due to stop-loss (Ticket: {pos_ticket})"})
            
            # Check positions for strategy-based closing
            already_buy = False
            already_sell = False
            no_position = len(positions) == 0
            if positions:
                for pos in positions:
                    if pos.type == mt.ORDER_TYPE_BUY:
                        already_buy = True
                    elif pos.type == mt.ORDER_TYPE_SELL:
                        already_sell = True
            
            # Trading logic
            if long_condition:
                if no_position:
                    result = create_order(ticker, qty, buy_order_type, buy_price, buy_sl, buy_tp)
                    if result.retcode == mt.TRADE_RETCODE_DONE:
                        print(f"Buy Order Placed for {ticker}")
                        trade_events.append({"time": current_time, "event": f"Buy Order Placed for {ticker} (Ticket: {result.order})"})
                if already_sell:
                    for pos in positions:
                        if pos.type == mt.ORDER_TYPE_SELL:
                            close_order(ticker, qty, buy_order_type, buy_price, pos.ticket)
                            print(f"Sell Position Closed for {ticker}")
                            trade_events.append({"time": current_time, "event": f"Sell Position Closed for {ticker} (Ticket: {pos.ticket})"})
                    time.sleep(1)
                    result = create_order(ticker, qty, buy_order_type, buy_price, buy_sl, buy_tp)
                    if result.retcode == mt.TRADE_RETCODE_DONE:
                        print(f"Buy Order Placed for {ticker}")
                        trade_events.append({"time": current_time, "event": f"Buy Order Placed for {ticker} (Ticket: {result.order})"})
            
            if short_condition:
                if no_position:
                    result = create_order(ticker, qty, sell_order_type, sell_price, sell_sl, sell_tp)
                    if result.retcode == mt.TRADE_RETCODE_DONE:
                        print(f"Sell Order Placed for {ticker}")
                        trade_events.append({"time": current_time, "event": f"Sell Order Placed for {ticker} (Ticket: {result.order})"})
                if already_buy:
                    for pos in positions:
                        if pos.type == mt.ORDER_TYPE_BUY:
                            close_order(ticker, qty, sell_order_type, sell_price, pos.ticket)
                            print(f"Buy Position Closed for {ticker}")
                            trade_events.append({"time": current_time, "event": f"Buy Position Closed for {ticker} (Ticket: {pos.ticket})"})
                    time.sleep(1)
                    result = create_order(ticker, qty, sell_order_type, sell_price, sell_sl, sell_tp)
                    if result.retcode == mt.TRADE_RETCODE_DONE:
                        print(f"Sell Order Placed for {ticker}")
                        trade_events.append({"time": current_time, "event": f"Sell Order Placed for {ticker} (Ticket: {result.order})"})
            
            # Close positions based on strategy conditions
            if positions:
                for pos in positions:
                    pos_type = pos.type
                    pos_ticket = pos.ticket
                    if closelong_condition and pos_type == mt.ORDER_TYPE_BUY:
                        close_order(ticker, qty, sell_order_type, sell_price, pos_ticket)
                        print(f"Buy Position Closed for {ticker} due to strategy")
                        trade_events.append({"time": current_time, "event": f"Buy Position Closed for {ticker} due to strategy (Ticket: {pos_ticket})"})
                    if closeshort_condition and pos_type == mt.ORDER_TYPE_SELL:
                        close_order(ticker, qty, buy_order_type, buy_price, pos_ticket)
                        print(f"Sell Position Closed for {ticker} due to strategy")
                        trade_events.append({"time": current_time, "event": f"Sell Position Closed for {ticker} due to strategy (Ticket: {pos_ticket})"})
        
        time.sleep(60)
    
    return trade_events