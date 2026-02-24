import streamlit as st
import pandas as pd
import plotly.express as px
import trading_bot as bot
import MetaTrader5 as mt
import time
from datetime import datetime, timezone

# Streamlit app
st.set_page_config(page_title="XBOT Trading Dashboard", layout="wide")
st.title("XBOT Trading Dashboard")

# Initialize session state
if 'logged_in' not in st.session_state:
    st.session_state.logged_in = False
if 'trade_log' not in st.session_state:
    st.session_state.trade_log = []
if 'strategy_running' not in st.session_state:
    st.session_state.strategy_running = False
if 'selected_tickers' not in st.session_state:
    st.session_state.selected_tickers = ['BTCUSDm']

# Login form
st.sidebar.header("MT5 Login")
if not st.session_state.logged_in:
    login = st.sidebar.text_input("MT5 Login ID", value="")
    password = st.sidebar.text_input("MT5 Password", type="password", value="")
    server = st.sidebar.text_input("MT5 Server", value="Exness-MT5Real30")
    if st.sidebar.button("Login"):
        if login and password and server:
            try:
                login_id = int(login)  # Ensure login is an integer
                if bot.initialize_mt5(login_id, password, server):
                    st.session_state.logged_in = True
                    st.session_state.mt5_credentials = {"login": login_id, "password": password, "server": server}
                    st.success("Connected to MetaTrader5")
                else:
                    st.error("Connection to MetaTrader5 failed. Check credentials.")
            except ValueError:
                st.error("Login ID must be a number.")
        else:
            st.error("Please fill in all fields.")
else:
    st.sidebar.success(f"Logged in as {st.session_state.mt5_credentials['login']}")
    if st.sidebar.button("Logout"):
        bot.shutdown_mt5()
        st.session_state.logged_in = False
        st.session_state.mt5_credentials = None
        st.session_state.strategy_running = False
        st.session_state.trade_log = []
        st.session_state.selected_tickers = ['BTCUSDm']
        st.success("Logged out successfully")

# Show trading controls only if logged in
if st.session_state.logged_in:
    # Trading pair selection
    st.sidebar.header("Trading Controls")
    available_symbols = bot.get_available_symbols()
    if not available_symbols:
        st.sidebar.error("No trading pairs available. Check MT5 connection or symbol visibility.")
    else:
        tickers = st.sidebar.multiselect("Select Trading Pairs", available_symbols, default=['BTCUSDm'] if 'BTCUSDm' in available_symbols else available_symbols[:1])
        qty = st.sidebar.number_input("Lot Size", min_value=0.01, value=0.01, step=0.01)
        sl_pct = st.sidebar.slider("Stop Loss (%)", min_value=0.01, max_value=0.1, value=0.05, step=0.01)
        tp_pct = st.sidebar.slider("Take Profit (%)", min_value=0.05, max_value=0.2, value=0.1, step=0.01)
        use_atr = st.sidebar.checkbox("Use ATR-based Stop-Loss", value=False)
        atr_multiplier = st.sidebar.number_input("ATR Multiplier", min_value=1.0, value=2.0, step=0.5)

        # Manual trading buttons for each ticker
        for ticker in tickers:
            st.sidebar.subheader(f"Trading: {ticker}")
            symbol_info = mt.symbol_info_tick(ticker)
            if symbol_info:
                buy_price = symbol_info.ask
                sell_price = symbol_info.bid
                buy_sl = buy_price * (1 - sl_pct)
                buy_tp = buy_price * (1 + tp_pct)
                sell_sl = sell_price * (1 + sl_pct)
                sell_tp = sell_price * (1 - tp_pct)
                if use_atr:
                    atr = bot.calculate_atr(ticker)
                    if atr:
                        buy_sl = buy_price - (atr * atr_multiplier)
                        buy_tp = buy_price + (atr * atr_multiplier * 2)
                        sell_sl = sell_price + (atr * atr_multiplier)
                        sell_tp = sell_price - (atr * atr_multiplier * 2)
                st.sidebar.write(f"Current Ask Price: {buy_price:.2f}")
                st.sidebar.write(f"Current Bid Price: {sell_price:.2f}")
            else:
                st.sidebar.error(f"Failed to fetch price data for {ticker}")
                continue

            col1, col2 = st.sidebar.columns(2)
            with col1:
                if st.button(f"Buy {ticker}", key=f"buy_{ticker}"):
                    result = bot.create_order(ticker, qty, mt.ORDER_TYPE_BUY, buy_price, buy_sl, buy_tp)
                    if result.retcode == mt.TRADE_RETCODE_DONE:
                        st.success(f"Buy Order Placed Successfully for {ticker}")
                        st.session_state.trade_log.append({"time": datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'), "event": f"Manual Buy Order Placed for {ticker} (Ticket: {result.order})"})
                    else:
                        st.error(f"Buy Order Failed for {ticker}: {result.comment}")
            with col2:
                if st.button(f"Sell {ticker}", key=f"sell_{ticker}"):
                    result = bot.create_order(ticker, qty, mt.ORDER_TYPE_SELL, sell_price, sell_sl, sell_tp)
                    if result.retcode == mt.TRADE_RETCODE_DONE:
                        st.success(f"Sell Order Placed Successfully for {ticker}")
                        st.session_state.trade_log.append({"time": datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'), "event": f"Manual Sell Order Placed for {ticker} (Ticket: {result.order})"})
                    else:
                        st.error(f"Sell Order Failed for {ticker}: {result.comment}")

            # Close position
            positions = mt.positions_get(symbol=ticker)
            if positions:
                for position in positions:
                    position_id = position.ticket
                    position_type = "Buy" if position.type == mt.ORDER_TYPE_BUY else "Sell"
                    position_open_time = datetime.fromtimestamp(position.time, tz=timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
                    st.sidebar.write(f"Open Position: {position_type} (Ticket: {position_id}, Opened: {position_open_time})")
                    if st.sidebar.button(f"Close {position_type} (Ticket: {position_id})", key=f"close_{ticker}_{position_id}"):
                        close_type = mt.ORDER_TYPE_SELL if position.type == mt.ORDER_TYPE_BUY else mt.ORDER_TYPE_BUY
                        close_price = sell_price if position.type == mt.ORDER_TYPE_BUY else buy_price
                        result = bot.close_order(ticker, qty, close_type, close_price, position_id)
                        if result.retcode == mt.TRADE_RETCODE_DONE:
                            st.success(f"{position_type} Position Closed Successfully for {ticker}")
                            st.session_state.trade_log.append({"time": datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S'), "event": f"Manual {position_type} Position Closed for {ticker} (Ticket: {position_id})"})
                        else:
                            st.error(f"Close {position_type} Failed for {ticker}: {result.comment}")
            else:
                st.sidebar.write(f"No open positions for {ticker}")

        # Run automated strategy
        st.sidebar.header("Automated Trading")
        if st.sidebar.button("Start Strategy"):
            st.session_state.strategy_running = True
            st.session_state.selected_tickers = tickers
            st.session_state.trade_log = []
            st.sidebar.success(f"Strategy Started for {', '.join(tickers)}")
        if st.sidebar.button("stop AI"):
            st.session_state.strategy_running = False
            st.sidebar.success("AI Stopped")

        # Run strategy in background if enabled
        if st.session_state.strategy_running:
            try:
                trade_events = bot.run_strategy(st.session_state.selected_tickers, qty, sl_pct, tp_pct, iterations=1, use_atr=use_atr, atr_multiplier=atr_multiplier)
                st.session_state.trade_log.extend(trade_events)
                st.sidebar.info(f"Trading bot running for {', '.join(st.session_state.selected_tickers)}...")
            except Exception as e:
                st.sidebar.error(f"Strategy error: {str(e)}")

        # Trade log display
        st.header("Trade Log")
        if st.session_state.trade_log:
            trade_df = pd.DataFrame(st.session_state.trade_log)
            trade_df = trade_df[['time', 'event']].sort_values(by='time', ascending=False)
            st.dataframe(trade_df, use_container_width=True)
        else:
            st.write("No trade events yet.")

        # Portfolio balance display
        st.header("Account Portfolio")
        account_info = bot.get_account_info()
        if account_info:
            col1, col2, col3, col4 = st.columns(4)
            col1.metric("Balance", f"${account_info['balance']:.2f}")
            col2.metric("Equity", f"${account_info['equity']:.2f}")
            col3.metric("Margin", f"${account_info['margin']:.2f}")
            col4.metric("Free Margin", f"${account_info['free_margin']:.2f}")
            st.write(f"Open Positions: {account_info['open_positions']}")
        else:
            st.error("Failed to fetch account information")

        # OHLC data and chart for selected pair
        st.header("OHLC Data and Price Chart")
        chart_ticker = st.selectbox("Select Pair for Chart", tickers, index=0 if tickers else 0)
        if chart_ticker:
            ohlc = bot.fetch_ohlc(chart_ticker)
            if ohlc.empty:
                st.warning(f"No OHLC data available for {chart_ticker}. Check ticker or date range.")
            else:
                st.dataframe(ohlc.tail(10), use_container_width=True)
                fig = px.line(ohlc, x='time', y='close', title=f"{chart_ticker} Closing Prices")
                fig.update_layout(xaxis_title="Time", yaxis_title="Close Price")
                st.plotly_chart(fig, use_container_width=True)

# Auto-refresh for real-time updates (only if logged in)
if st.session_state.logged_in and st.checkbox("Enable Auto-Refresh (every 60 seconds)"):
    time.sleep(60)
    st.rerun()
elif not st.session_state.logged_in:
    st.info("Please log in to access trading features.")