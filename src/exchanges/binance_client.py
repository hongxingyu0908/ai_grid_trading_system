"""
币安交易所API客户端
支持现货和合约交易
"""
import asyncio
import aiohttp
import hmac
import hashlib
import time
from typing import Dict, List, Optional
import logging

logger = logging.getLogger(__name__)


class BinanceClient:
    """币安API客户端"""
    
    def __init__(self, api_key: str, api_secret: str, testnet: bool = True):
        self.api_key = api_key
        self.api_secret = api_secret
        
        # API地址
        if testnet:
            self.base_url = "https://testnet.binance.vision"
            self.ws_url = "wss://testnet.binance.vision/ws"
        else:
            self.base_url = "https://api.binance.com"
            self.ws_url = "wss://stream.binance.com:9443/ws"
        
        self.session: Optional[aiohttp.ClientSession] = None
        
    async def __aenter__(self):
        self.session = aiohttp.ClientSession()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()
    
    def _generate_signature(self, query_string: str) -> str:
        """生成签名"""
        return hmac.new(
            self.api_secret.encode('utf-8'),
            query_string.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
    
    async def _request(self, method: str, endpoint: str, params: Dict = None, signed: bool = False) -> Dict:
        """发送HTTP请求"""
        url = f"{self.base_url}{endpoint}"
        headers = {'X-MBX-APIKEY': self.api_key}
        
        if params is None:
            params = {}
        
        if signed:
            params['timestamp'] = int(time.time() * 1000)
            query_string = '&'.join([f"{k}={v}" for k, v in params.items()])
            params['signature'] = self._generate_signature(query_string)
        
        try:
            async with self.session.request(method, url, headers=headers, params=params) as response:
                data = await response.json()
                if response.status != 200:
                    logger.error(f"API错误: {data}")
                    raise Exception(f"API错误: {data}")
                return data
        except Exception as e:
            logger.error(f"请求失败: {e}")
            raise
    
    async def get_ticker(self, symbol: str) -> Dict:
        """获取最新价格"""
        return await self._request('GET', '/api/v3/ticker/24hr', {'symbol': symbol})
    
    async def get_klines(self, symbol: str, interval: str = '1m', limit: int = 100) -> List:
        """获取K线数据"""
        params = {
            'symbol': symbol,
            'interval': interval,
            'limit': limit
        }
        return await self._request('GET', '/api/v3/klines', params)
    
    async def get_account(self) -> Dict:
        """获取账户信息"""
        return await self._request('GET', '/api/v3/account', signed=True)
    
    async def place_limit_buy(self, symbol: str, quantity: float, price: float) -> Dict:
        """下限价买单"""
        params = {
            'symbol': symbol,
            'side': 'BUY',
            'type': 'LIMIT',
            'timeInForce': 'GTC',
            'quantity': quantity,
            'price': price
        }
        logger.info(f"下限价买单: {symbol} 数量:{quantity} 价格:{price}")
        return await self._request('POST', '/api/v3/order', params, signed=True)
    
    async def place_limit_sell(self, symbol: str, quantity: float, price: float) -> Dict:
        """下限价卖单"""
        params = {
            'symbol': symbol,
            'side': 'SELL',
            'type': 'LIMIT',
            'timeInForce': 'GTC',
            'quantity': quantity,
            'price': price
        }
        logger.info(f"下限价卖单: {symbol} 数量:{quantity} 价格:{price}")
        return await self._request('POST', '/api/v3/order', params, signed=True)
    
    async def cancel_all_orders(self, symbol: str) -> Dict:
        """取消所有订单"""
        params = {'symbol': symbol}
        return await self._request('DELETE', '/api/v3/openOrders', params, signed=True)
    
    async def close_position(self, symbol: str):
        """市价平仓"""
        try:
            base_asset = symbol[:-4] if symbol.endswith('USDT') else symbol[:-3]
            balance = await self._get_balance(base_asset)
            
            if balance > 0:
                logger.info(f"市价平仓: 卖出{balance} {base_asset}")
                return await self.place_market_sell(symbol, balance)
        except Exception as e:
            logger.error(f"平仓失败: {e}")
            raise
    
    async def _get_balance(self, asset: str) -> float:
        """获取指定资产余额"""
        account = await self.get_account()
        for balance in account['balances']:
            if balance['asset'] == asset:
                return float(balance['free'])
        return 0.0
    
    async def place_market_sell(self, symbol: str, quantity: float) -> Dict:
        """下市价卖单"""
        params = {
            'symbol': symbol,
            'side': 'SELL',
            'type': 'MARKET',
            'quantity': quantity
        }
        return await self._request('POST', '/api/v3/order', params, signed=True)


class BinanceFuturesClient(BinanceClient):
    """币安合约客户端（永续合约）"""
    
    def __init__(self, api_key: str, api_secret: str, testnet: bool = True):
        super().__init__(api_key, api_secret, testnet)
        
        if testnet:
            self.base_url = "https://testnet.binancefuture.com"
        else:
            self.base_url = "https://fapi.binance.com"
    
    async def set_leverage(self, symbol: str, leverage: int) -> Dict:
        """设置杠杆倍数"""
        params = {
            'symbol': symbol,
            'leverage': leverage
        }
        return await self._request('POST', '/fapi/v1/leverage', params, signed=True)