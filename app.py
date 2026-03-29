from flask import Flask, render_template, jsonify, request
from nsetools import Nse
import yfinance as yf
import math
import requests
from requests.adapters import HTTPAdapter

app = Flask(__name__)

# Session with browser headers to avoid rate limiting
session = requests.Session()
session.headers.update({
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
})

# Load all NSE stocks
nse = Nse()
NSE_STOCKS = nse.get_stock_codes()

STOCK_LIST = []
for item in NSE_STOCKS:
    if isinstance(item, dict):
        symbol = item.get('symbol', '')
        name = item.get('companyName', symbol)
    else:
        symbol = str(item)
        name = str(item)
    if symbol and symbol != 'SYMBOL':
        STOCK_LIST.append({
            'symbol': symbol,
            'name': name,
            'ticker': f'{symbol}.NS'
        })

def clean(val):
    try:
        f = float(val)
        return 0 if math.isnan(f) or math.isinf(f) else f
    except:
        return 0

def format_indian(num):
    try:
        num = float(num)
        if num >= 1e7:
            return f"₹{num/1e7:.2f} Cr"
        elif num >= 1e5:
            return f"₹{num/1e5:.2f} L"
        else:
            return f"₹{num:,.2f}"
    except:
        return "N/A"

def series_to_list(series):
    try:
        if hasattr(series, 'squeeze'):
            series = series.squeeze()
        if hasattr(series, 'tolist'):
            return series.tolist()
        return list(series)
    except:
        return []

@app.route('/')
def home():
    return render_template('index.html')

@app.route('/search')
def search():
    query = request.args.get('q', '').upper()
    if len(query) < 1:
        return jsonify([])
    results = []
    for stock in STOCK_LIST:
        if query in stock['symbol'].upper() or query in stock['name'].upper():
            results.append(stock)
        if len(results) >= 10:
            break
    return jsonify(results)

@app.route('/chart/<ticker>')
def get_chart(ticker):
    try:
        period   = request.args.get('period', '1mo')
        interval = request.args.get('interval', '1d')

        valid = {
            '1d':  ['1m', '2m', '5m', '15m', '30m', '60m'],
            '5d':  ['5m', '15m', '30m', '60m', '1d'],
            '1mo': ['30m', '60m', '1d'],
            '3mo': ['1d', '1wk'],
            '6mo': ['1d', '1wk'],
            '1y':  ['1d', '1wk', '1mo'],
            '5y':  ['1wk', '1mo'],
        }

        if period in valid and interval not in valid[period]:
            interval = valid[period][0]

        hist = yf.download(
            ticker,
            period=period,
            interval=interval,
            progress=False,
            session=session
        )

        if hist.empty:
            return jsonify({'error': 'No data available for this period/interval'})

        dates   = [str(d)[:19] for d in hist.index]
        opens   = [clean(v) for v in series_to_list(hist['Open'])]
        highs   = [clean(v) for v in series_to_list(hist['High'])]
        lows    = [clean(v) for v in series_to_list(hist['Low'])]
        closes  = [clean(v) for v in series_to_list(hist['Close'])]
        volumes = [clean(v) for v in series_to_list(hist['Volume'])]

        return jsonify({
            'dates':    dates,
            'open':     opens,
            'high':     highs,
            'low':      lows,
            'close':    closes,
            'volume':   volumes,
            'interval': interval,
            'period':   period
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/stock/<ticker>')
def get_stock(ticker):
    try:
        stock = yf.Ticker(ticker, session=session)
        info  = stock.info

        quarterly_revenue  = []
        quarterly_earnings = []
        try:
            qf = stock.quarterly_financials
            if qf is not None and not qf.empty:
                for col in qf.columns[:4]:
                    date = str(col)[:10]
                    rev  = clean(qf.loc['Total Revenue', col]) if 'Total Revenue' in qf.index else 0
                    earn = clean(qf.loc['Net Income', col])    if 'Net Income'    in qf.index else 0
                    quarterly_revenue.append({'date': date,  'value': rev,  'label': format_indian(rev)})
                    quarterly_earnings.append({'date': date, 'value': earn, 'label': format_indian(earn)})
        except:
            pass

        dividends = []
        try:
            divs = stock.dividends
            if divs is not None and len(divs) > 0:
                for date, amount in divs[-8:].items():
                    dividends.append({
                        'date':   str(date)[:10],
                        'amount': clean(amount)
                    })
        except:
            pass

        executives = []
        try:
            for officer in info.get('companyOfficers', [])[:5]:
                executives.append({
                    'name':  officer.get('name', ''),
                    'title': officer.get('title', ''),
                    'age':   officer.get('age', 'N/A')
                })
        except:
            pass

        data = {
            'name':               info.get('longName', ticker),
            'price':              clean(info.get('currentPrice', 0)),
            'change':             clean(info.get('regularMarketChangePercent', 0)),
            'market_cap':         format_indian(info.get('marketCap', 0)),
            'pe_ratio':           clean(info.get('trailingPE', 0)),
            'week_high':          clean(info.get('fiftyTwoWeekHigh', 0)),
            'week_low':           clean(info.get('fiftyTwoWeekLow', 0)),
            'volume':             format_indian(info.get('volume', 0)),
            'revenue':            format_indian(info.get('totalRevenue', 0)),
            'description':        info.get('longBusinessSummary', 'No description available.'),
            'sector':             info.get('sector', 'N/A'),
            'industry':           info.get('industry', 'N/A'),
            'website':            info.get('website', ''),
            'employees':          info.get('fullTimeEmployees', 'N/A'),
            'executives':         executives,
            'dividends':          dividends,
            'quarterly_revenue':  quarterly_revenue,
            'quarterly_earnings': quarterly_earnings,
        }
        return jsonify(data)
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/news/<ticker>')
def get_news(ticker):
    try:
        stock    = yf.Ticker(ticker, session=session)
        articles = []
        for n in stock.news[:8]:
            articles.append({
                'title':     n.get('title', ''),
                'link':      n.get('link', ''),
                'publisher': n.get('publisher', ''),
            })
        return jsonify(articles)
    except Exception as e:
        return jsonify({'error': str(e)}), 400

if __name__ == '__main__':
    app.run(debug=True)