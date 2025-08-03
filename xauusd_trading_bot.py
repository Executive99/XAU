import MetaTrader5 as mt5
import pandas as pd
import numpy as np
from flask import Flask, jsonify, request, render_template
import threading
import time
from datetime import datetime

app = Flask(__name__)

# Global variables
trade_log = []
bot_running = False
symbol = "XAUUSD"

# Initialize MT5 connection
def initialize_mt5():
    if not mt5.initialize():
        print("MT5 initialization failed")
        return False
    print("MT5 initialized successfully")
    return True

# Fetch market data
def get_market_data(symbol="XAUUSD", timeframe=mt5.TIMEFRAME_M1, bars=100):
    rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, bars)
    if rates is None or len(rates) == 0:
        print("Failed to fetch market data")
        return None
    df = pd.DataFrame(rates)
    df['time'] = pd.to_datetime(df['time'], unit='s')
    return df

# Identify order blocks
def find_order_blocks(df):
    order_blocks = []
    for i in range(2, len(df) - 2):
        if (df['high'][i-1] < df['high'][i-2] and df['high'][i] < df['high'][i-1] and
            df['low'][i-1] > df['low'][i-2] and df['low'][i] > df['low'][i-1]):
            order_blocks.append({'type': 'bullish', 'price': df['low'][i-1], 'time': df['time'][i-1]})
        elif (df['low'][i-1] > df['low'][i-2] and df['low'][i] > df['low'][i-1] and
              df['high'][i-1] < df['high'][i-2] and df['high'][i] < df['high'][i-1]):
            order_blocks.append({'type': 'bearish', 'price': df['high'][i-1], 'time': df['time'][i-1]})
    return order_blocks

# Detect breakout
def detect_breakout(df, order_blocks):
    latest_price = df['close'].iloc[-1]
    latest_volume = df['tick_volume'].iloc[-1]
    for ob in order_blocks[-3:]:
        if ob['type'] == 'bullish' and latest_price > ob['price'] and latest_volume > df['tick_volume'].mean():
            return 'buy', ob['price']
        elif ob['type'] == 'bearish' and latest_price < ob['price'] and latest_volume > df['tick_volume'].mean():
            return 'sell', ob['price']
    return None, None

# Execute trade
def execute_trade(symbol, trade_type, entry_price, lot_size=0.01):
    point = mt5.symbol_info(symbol).point
    if trade_type == 'buy':
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": lot_size,
            "type": mt5.ORDER_TYPE_BUY,
            "price": entry_price,
            "sl": entry_price - 10 * point,
            "tp": entry_price + 10 * point,
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
    elif trade_type == 'sell':
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": lot_size,
            "type": mt5.ORDER_TYPE_SELL,
            "price": entry_price,
            "sl": entry_price + 10 * point,
            "tp": entry_price - 10 * point,
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }
    else:
        return False
    result = mt5.order_send(request)
    if result.retcode != mt5.TRADE_RETCODE_DONE:
        print(f"Trade failed: {result.comment}")
        return False
    trade_log.append({
        'time': datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        'type': trade_type,
        'price': entry_price,
        'lot_size': lot_size,
        'result': result.comment
    })
    print(f"Trade executed: {trade_type} at {entry_price}")
    return True

# Trading loop
def trading_loop():
    global bot_running
    bot_running = True
    while bot_running:
        if not mt5.initialize():
            print("MT5 connection lost")
            break
        df = get_market_data(symbol)
        if df is None:
            time.sleep(1)
            continue
        order_blocks = find_order_blocks(df)
        trade_type, entry_price = detect_breakout(df, order_blocks)
        if trade_type:
            execute_trade(symbol, trade_type, entry_price)
        time.sleep(0.5)
    mt5.shutdown()

# Flask API endpoints
@app.route('/api/trades', methods=['GET'])
def get_trades():
    return jsonify(trade_log)

@app.route('/api/status', methods=['GET'])
def get_status():
    return jsonify({'running': bot_running})

@app.route('/api/start', methods=['POST'])
def start_bot():
    global bot_running
    if not bot_running:
        threading.Thread(target=trading_loop).start()
        return jsonify({'status': 'Bot started'})
    return jsonify({'status': 'Bot already running'})

@app.route('/api/stop', methods=['POST'])
def stop_bot():
    global bot_running
    bot_running = False
    mt5.shutdown()
    return jsonify({'status': 'Bot stopped'})

@app.route('/')
def monitor():
    return render_template('monitor.html', trades=trade_log)

# HTML template for web fallback
@app.route('/template')
def get_template():
    return '''
    <!DOCTYPE html>
    <html>
    <head>
        <title>Dollar Trading Bot</title>
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <style>
            body { font-family: Arial, sans-serif; margin: 20px; }
            table { width: 100%; border-collapse: collapse; }
            th, td { border: 1px solid #ddd; padding: 8px; text-align: left; }
            th { background-color: #f2f2f2; }
            h1 { font-size: 24px; }
        </style>
    </head>
    <body>
        <h1>Dollar Trading Bot Monitor</h1>
        <table>
            <tr>
                <th>Time</th>
                <th>Type</th>
                <th>Price</th>
                <th>Lot Size</th>
                <th>Result</th>
            </tr>
            {% for trade in trades %}
            <tr>
                <td>{{ trade.time }}</td>
                <td>{{ trade.type }}</td>
                <td>{{ trade.price }}</td>
                <td>{{ trade.lot_size }}</td>
                <td>{{ trade.result }}</td>
            </tr>
            {% endfor %}
        </table>
    </body>
    </html>
    '''

if __name__ == '__main__':
    if initialize_mt5():
        app.run(host='0.0.0.0', port=5000)
    else:
        print("Failed to start bot due to MT5 initialization error")