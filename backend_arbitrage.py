import ccxt.async_support as ccxt
import asyncio
import logging
from dotenv import load_dotenv
import os
import sys
import platform
import csv
from datetime import datetime
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import uvicorn
from pydantic import BaseModel

sys.stdout.reconfigure(encoding='utf-8')

# Configure logging with a custom handler to store logs in memory
class MemoryHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.logs = []

    def emit(self, record):
        self.logs.append(self.format(record))
        if len(self.logs) > 100:  # Limit to last 100 logs
            self.logs.pop(0)

def configure_logging():
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler('arbitrage_testnet.log', encoding='utf-8'),
            logging.StreamHandler(sys.stdout),
            memory_handler
        ]
    )

memory_handler = MemoryHandler()
app = FastAPI()

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Pydantic model for settings
class Settings(BaseModel):
    scan_interval: float
    max_spread: float
    slippage_factor: float

class BinanceTestnetArbitrage:
    def __init__(self):
        self.logger = logging.getLogger(self.__class__.__name__)
        self.logger.info(f"Current working directory: {os.getcwd()}")
        env_path = os.path.join(os.getcwd(), '.env')
        self.logger.info(f"Attempting to load .env file from: {env_path}")
        load_dotenv()
        if not os.path.exists(env_path):
            self.logger.error(f"❌ .env file not found at: {env_path}")
            sys.exit(1)

        api_key = os.getenv("API_KEY")
        api_secret = os.getenv("API_SECRET")
        self.logger.info(f"API_KEY loaded: {'Set' if api_key else 'Not set'}")
        self.logger.info(f"API_SECRET loaded: {'Set' if api_secret else 'Not set'}")

        if not api_key or not api_secret:
            self.logger.error("❌ API Key / Secret belum diatur di file .env! Keluar...")
            sys.exit(1)

        self.exchange = None
        self.triplets = [
            ('ETH/USDT', 'BTC/USDT', 'BTC/ETH'),
            ('BNB/USDT', 'BTC/USDT', 'BTC/BNB'),
            ('LTC/USDT', 'BTC/USDT', 'BTC/LTC'),
            ('ADA/USDT', 'BTC/USDT', 'BTC/ADA')
        ]
        self.config = {
            'fee': 0.001,
            'min_profit': 0.1,  # Lowered for research
            'test_amount': 100.0,
            'scan_interval': 2.0,
            'max_spread': 0.5,  # Maximum spread percentage
            'slippage_factor': 0.005  # Slippage factor
        }
        self.portfolio = {
            'USDT': 1000.0,
            'ETH': 0.0,
            'BTC': 0.0,
            'BNB': 0.0,
            'LTC': 0.0,
            'ADA': 0.0
        }
        self.csv_file = 'arbitrage_results.csv'
        with open(self.csv_file, mode='w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['Timestamp', 'Triplet', 'Direction', 'Profit_USD', 'Profit_Percent'])

    def _initialize_exchange(self):
        try:
            self.exchange = ccxt.binance({
                'apiKey': os.getenv("API_KEY"),
                'secret': os.getenv("API_SECRET"),
                'enableRateLimit': True,
                'options': {
                    'defaultType': 'spot',
                    'adjustForTimeDifference': True
                },
                'urls': {
                    'api': {
                        'public': 'https://testnet.binance.vision/api/v3',
                        'private': 'https://testnet.binance.vision/api/v3'
                    }
                }
            })
            self.logger.info("✅ Exchange initialized (Binance Testnet)")
        except Exception as e:
            self.logger.error(f"❌ Failed to initialize exchange: {str(e)}")
            raise

    async def load_markets(self):
        try:
            await self.exchange.load_markets()
            self.logger.info("✅ Markets loaded successfully")
            self.logger.info(f"Available markets: {list(self.exchange.markets.keys())[:10]}...")  # Log 10 markets
            for triplet in self.triplets:
                for symbol in triplet:
                    if symbol not in self.exchange.markets:
                        self.logger.warning(f"⚠️ Symbol {symbol} not available in markets")
            return True
        except Exception as e:
            self.logger.error(f"❌ Failed to load markets: {str(e)}")
            return False

    async def fetch_prices(self, symbols):
        try:
            tickers = {}
            for symbol in symbols:
                if symbol not in self.exchange.markets:
                    self.logger.warning(f"⚠️ Symbol {symbol} not available in markets")
                    return None
                order_book = await self.exchange.fetch_order_book(symbol, limit=5)
                if not order_book['bids'] or not order_book['asks']:
                    self.logger.warning(f"⚠️ No bids/asks for {symbol}")
                    return None
                bid_price = order_book['bids'][0][0]
                ask_price = order_book['asks'][0][0]
                bid_volume = order_book['bids'][0][1]
                ask_volume = order_book['asks'][0][1]
                min_volume = 10
                if bid_volume < min_volume or ask_volume < min_volume:
                    self.logger.warning(f"⚠️ Low liquidity for {symbol}: bid_volume={bid_volume}, ask_volume={ask_volume}")
                    return None
                effective_bid = bid_price * (1 - self.config['slippage_factor'])
                effective_ask = ask_price * (1 + self.config['slippage_factor'])
                tickers[symbol] = {
                    'bid': effective_bid,
                    'ask': effective_ask
                }
                spread_pct = (effective_ask - effective_bid) / effective_bid * 100
                self.logger.info(f"📊 {symbol}: bid={effective_bid:.6f}, ask={effective_ask:.6f}, spread={spread_pct:.2f}%")
                if spread_pct > self.config['max_spread']:
                    self.logger.warning(f"⚠️ High spread for {symbol}: {spread_pct:.2f}% may cause negative profit")
                    return None
            return tickers
        except Exception as e:
            self.logger.error(f"⚠️ Error fetching order book: {str(e)}")
            return None

    def calculate_arbitrage(self, tickers, triplet):
        a, b, c = triplet
        try:
            amount = self.config['test_amount']
            fee = self.config['fee']

            self.logger.info(f"🔍 Calculating for {triplet}")
            self.logger.info(f"📊 Prices: {a} bid={tickers[a]['bid']:.6f}, ask={tickers[a]['ask']:.6f}, "
                           f"{b} bid={tickers[b]['bid']:.6f}, ask={tickers[b]['ask']:.6f}, "
                           f"{c} bid={tickers[c]['bid']:.6f}, ask={tickers[c]['ask']:.6f}")

            # Forward direction
            self.logger.info(f"🔄 Forward path: USDT → {a.split('/')[0]} → {c.split('/')[0]} → USDT")
            asset1 = amount / tickers[a]['ask']
            asset1_after_fee = asset1 * (1 - fee)
            asset2 = asset1_after_fee * tickers[b]['bid']
            asset2_after_fee = asset2 * (1 - fee)
            usdt = asset2_after_fee / tickers[c]['ask']
            usdt_after_fee = usdt * (1 - fee)
            forward_profit = usdt_after_fee - amount
            forward_profit_pct = (forward_profit / amount) * 100

            # Reverse direction
            self.logger.info(f"🔄 Reverse path: USDT → {c.split('/')[0]} → {a.split('/')[0]} → USDT")
            asset2 = amount * tickers[c]['bid']
            asset2_after_fee = asset2 * (1 - fee)
            asset1 = asset2_after_fee / tickers[b]['ask']
            asset1_after_fee = asset1 * (1 - fee)
            usdt = asset1_after_fee * tickers[a]['bid']
            usdt_after_fee = usdt * (1 - fee)
            reverse_profit = usdt_after_fee - amount
            reverse_profit_pct = (reverse_profit / amount) * 100

            if forward_profit > reverse_profit:
                self.logger.info(f"✅ Chose forward arbitrage: {triplet}")
                return forward_profit, forward_profit_pct, 'forward'
            else:
                self.logger.info(f"✅ Chose reverse arbitrage: {triplet[::-1]}")
                return reverse_profit, reverse_profit_pct, 'reverse'

        except Exception as e:
            self.logger.error(f"⚠️ Error calculating arbitrage: {str(e)}")
            return 0, 0, 'forward'

    def mock_order_sequence(self, triplet, tickers, direction):
        a, b, c = triplet
        amount = self.config['test_amount']
        fee = self.config['fee']
        asset1_name = a.split('/')[0]
        asset2_name = c.split('/')[0]
        
        self.logger.info(f" Simulating order for {triplet} ({direction})")
        
        if direction == 'forward':
            asset1 = amount / tickers[a]['ask']
            asset1_after_fee = asset1 * (1 - fee)
            self.portfolio['USDT'] -= amount
            self.portfolio[asset1_name] += asset1_after_fee
            
            asset2 = asset1_after_fee * tickers[b]['bid']
            asset2_after_fee = asset2 * (1 - fee)
            self.portfolio[asset1_name] -= asset1_after_fee
            self.portfolio[asset2_name] += asset2_after_fee
            
            usdt = asset2_after_fee / tickers[c]['ask']
            usdt_after_fee = usdt * (1 - fee)
            self.portfolio[asset2_name] -= asset2_after_fee
            self.portfolio['USDT'] += usdt_after_fee
            
            profit = usdt_after_fee - amount
            profit_pct = (profit / amount) * 100
            
            if profit > 0:
                with open(self.csv_file, mode='a', newline='', encoding='utf-8') as f:
                    writer = csv.writer(f)
                    writer.writerow([datetime.now().isoformat(), str(triplet), direction, f"{profit:.2f}", f"{profit_pct:.2f}"])
        
        else:
            asset2 = amount * tickers[c]['bid']
            asset2_after_fee = asset2 * (1 - fee)
            self.portfolio['USDT'] -= amount
            self.portfolio[asset2_name] += asset2_after_fee
            
            asset1 = asset2_after_fee / tickers[b]['ask']
            asset1_after_fee = asset1 * (1 - fee)
            self.portfolio[asset2_name] -= asset2_after_fee
            self.portfolio[asset1_name] += asset1_after_fee
            
            usdt = asset1_after_fee * tickers[a]['bid']
            usdt_after_fee = usdt * (1 - fee)
            self.portfolio[asset1_name] -= asset1_after_fee
            self.portfolio['USDT'] += usdt_after_fee
            
            profit = usdt_after_fee - amount
            profit_pct = (profit / amount) * 100
            
            if profit > 0:
                with open(self.csv_file, mode='a', newline='', encoding='utf-8') as f:
                    writer = csv.writer(f)
                    writer.writerow([datetime.now().isoformat(), str(triplet[::-1]), direction, f"{profit:.2f}", f"{profit_pct:.2f}"])

    async def run(self):
        if not self.exchange:
            self._initialize_exchange()
        if not await self.load_markets():
            self.logger.error(" Stopping bot due to failure in loading markets")
            return

        try:
            while True:
                for triplet in self.triplets:
                    symbols = list(triplet)
                    tickers = await self.fetch_prices(symbols)
                    if not tickers:
                        continue

                    profit, profit_pct, direction = self.calculate_arbitrage(tickers, triplet)
                    self.logger.info(f"🔍 {triplet} → Estimated profit: ${profit:.2f} ({profit_pct:.2f}%)")

                    if profit_pct >= self.config['min_profit']:
                        self.logger.info("💡 Arbitrage opportunity detected!")
                        self.mock_order_sequence(triplet, tickers, direction)

                await asyncio.sleep(self.config['scan_interval'])

        except KeyboardInterrupt:
            self.logger.info(" Stopped by user")
            self.logger.info(f" Final portfolio: {self.portfolio}")
            self.logger.info(f"📊 Results saved to {self.csv_file}")
        finally:
            if self.exchange:
                await self.exchange.close()
                self.logger.info(" Exchange connection closed")

# FastAPI endpoints
bot = BinanceTestnetArbitrage()

@app.get("/portfolio")
async def get_portfolio():
    return JSONResponse(content=bot.portfolio)

@app.get("/results")
async def get_results():
    results = []
    try:
        with open(bot.csv_file, mode='r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                results.append(row)
        return JSONResponse(content=results)
    except Exception as e:
        return JSONResponse(content={"error": str(e)}, status_code=500)

@app.get("/logs")
async def get_logs():
    return JSONResponse(content={"logs": memory_handler.logs})

@app.get("/settings")
async def get_settings():
    return JSONResponse(content={
        "scan_interval": bot.config['scan_interval'],
        "max_spread": bot.config['max_spread'],
        "slippage_factor": bot.config['slippage_factor']
    })

@app.post("/settings")
async def update_settings(settings: Settings):
    try:
        bot.config['scan_interval'] = max(0.1, settings.scan_interval)  # Minimum 0.1s
        bot.config['max_spread'] = max(0.0, settings.max_spread)  # Minimum 0%
        bot.config['slippage_factor'] = max(0.0, settings.slippage_factor)  # Minimum 0
        bot.logger.info(f"⚙️ Received settings update: scan_interval={settings.scan_interval}, "
                        f"max_spread={settings.max_spread}%, slippage_factor={settings.slippage_factor}")
        bot.logger.info(f"⚙️ Updated settings: scan_interval={bot.config['scan_interval']}, "
                        f"max_spread={bot.config['max_spread']}%, slippage_factor={bot.config['slippage_factor']}")
        return JSONResponse(content={"message": "Settings updated successfully"})
    except Exception as e:
        bot.logger.error(f"❌ Failed to update settings: {str(e)}")
        return JSONResponse(content={"error": str(e)}, status_code=500)

async def main():
    configure_logging()
    asyncio.create_task(bot.run())
    config = uvicorn.Config(app, host="0.0.0.0", port=8000, log_level="info")
    server = uvicorn.Server(config)
    await server.serve()

if __name__ == "__main__":
    if platform.system() == "Windows":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(main())
