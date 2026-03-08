"""
WebSocket 客户端
实时接收订单成交、价格更新
"""
import asyncio
import json
import websockets
from typing import Callable, Dict
import logging

logger = logging.getLogger(__name__)


class BinanceWebSocket:
    """币安 WebSocket 客户端"""
    
    def __init__(self, api_key: str = None, testnet: bool = True):
        self.api_key = api_key
        self.testnet = testnet
        
        if testnet:
            self.stream_url = "wss://testnet.binance.vision/ws"
            self.combined_stream_url = "wss://testnet.binance.vision/stream?streams="
        else:
            self.stream_url = "wss://stream.binance.com:9443/ws"
            self.combined_stream_url = "wss://stream.binance.com:9443/stream?streams="
        
        self.websocket = None
        self.callbacks: Dict[str, Callable] = {}
        self.running = False
        
    async def connect(self, symbol: str):
        """连接 WebSocket"""
        # 订阅多种数据流
        streams = [
            f"{symbol.lower()}@ticker",
            f"{symbol.lower()}@trade",
            f"{symbol.lower()}@kline_1m",
            f"{symbol.lower()}@depth20"
        ]
        
        url = self.combined_stream_url + '/'.join(streams)
        
        try:
            self.websocket = await websockets.connect(url)
            self.running = True
            logger.info(f"WebSocket 已连接: {symbol}")
            
            # 启动消息处理循环
            asyncio.create_task(self._message_loop())
            
        except Exception as e:
            logger.error(f"WebSocket 连接失败: {e}")
            raise
    
    async def _message_loop(self):
        """消息处理循环"""
        while self.running:
            try:
                message = await self.websocket.recv()
                data = json.loads(message)
                
                # 处理组合流数据
                if 'stream' in data:
                    stream = data['stream']
                    payload = data['data']
                    
                    if '@trade' in stream:
                        await self._handle_trade(payload)
                    elif '@kline' in stream:
                        await self._handle_kline(payload)
                    elif '@depth' in stream:
                        await self._handle_depth(payload)
                    elif '@ticker' in stream:
                        await self._handle_ticker(payload)
                        
            except websockets.exceptions.ConnectionClosed:
                logger.warning("WebSocket 连接断开，尝试重连...")
                await self._reconnect()
            except Exception as e:
                logger.error(f"消息处理异常: {e}")
                await asyncio.sleep(1)
    
    async def _handle_trade(self, data: Dict):
        """处理成交数据"""
        if 'trade_callback' in self.callbacks:
            await self.callbacks['trade_callback'](data)
    
    async def _handle_kline(self, data: Dict):
        """处理 K 线数据"""
        if 'kline_callback' in self.callbacks:
            await self.callbacks['kline_callback'](data)
    
    async def _handle_depth(self, data: Dict):
        """处理订单簿数据"""
        if 'depth_callback' in self.callbacks:
            await self.callbacks['depth_callback'](data)
    
    async def _handle_ticker(self, data: Dict):
        """处理 ticker 数据"""
        if 'ticker_callback' in self.callbacks:
            await self.callbacks['ticker_callback'](data)
    
    async def _reconnect(self):
        """重连机制"""
        retry_count = 0
        max_retries = 5
        
        while retry_count < max_retries and self.running:
            try:
                await asyncio.sleep(2 ** retry_count)
                logger.info(f"尝试重连... ({retry_count + 1}/{max_retries})")
                retry_count += 1
            except Exception as e:
                logger.error(f"重连失败: {e}")
        
        if retry_count >= max_retries:
            logger.error("重连次数用尽，停止重连")
    
    def on_trade(self, callback: Callable):
        """注册成交回调"""
        self.callbacks['trade_callback'] = callback
    
    def on_kline(self, callback: Callable):
        """注册 K 线回调"""
        self.callbacks['kline_callback'] = callback
    
    def on_ticker(self, callback: Callable):
        """注册 ticker 回调"""
        self.callbacks['ticker_callback'] = callback
    
    async def close(self):
        """关闭连接"""
        self.running = False
        if self.websocket:
            await self.websocket.close()
            logger.info("WebSocket 已关闭")


class UserDataStream:
    """用户数据流（订单更新、账户更新）"""
    
    def __init__(self, api_key: str, api_secret: str, testnet: bool = True):
        self.api_key = api_key
        self.api_secret = api_secret
        self.testnet = testnet
        self.listen_key = None
        self.websocket = None
        self.running = False
        self.on_order_update = None
        
    async def start(self):
        """启动用户数据流"""
        # 获取 listenKey
        self.listen_key = await self._get_listen_key()
        
        # 连接 WebSocket
        if self.testnet:
            url = f"wss://testnet.binance.vision/ws/{self.listen_key}"
        else:
            url = f"wss://stream.binance.com:9443/ws/{self.listen_key}"
        
        self.websocket = await websockets.connect(url)
        self.running = True
        
        # 启动保活和消息处理
        asyncio.create_task(self._keepalive())
        asyncio.create_task(self._message_loop())
        
        logger.info("用户数据流已启动")
    
    async def _get_listen_key(self) -> str:
        """获取 listenKey"""
        import aiohttp
        
        base_url = "https://testnet.binance.vision" if self.testnet else "https://api.binance.com"
        
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{base_url}/api/v3/userDataStream",
                headers={'X-MBX-APIKEY': self.api_key}
            ) as resp:
                data = await resp.json()
                return data['listenKey']
    
    async def _keepalive(self):
        """保活机制（每30分钟）"""
        import aiohttp
        
        while self.running:
            await asyncio.sleep(1800)
            
            try:
                base_url = "https://testnet.binance.vision" if self.testnet else "https://api.binance.com"
                
                async with aiohttp.ClientSession() as session:
                    async with session.put(
                        f"{base_url}/api/v3/userDataStream",
                        headers={'X-MBX-APIKEY': self.api_key},
                        params={'listenKey': self.listen_key}
                    ) as resp:
                        if resp.status == 200:
                            logger.debug("ListenKey 保活成功")
                        else:
                            logger.warning("ListenKey 保活失败")
            except Exception as e:
                logger.error(f"保活异常: {e}")
    
    async def _message_loop(self):
        """消息处理循环"""
        while self.running:
            try:
                message = await self.websocket.recv()
                data = json.loads(message)
                
                event_type = data.get('e')
                
                if event_type == 'executionReport':
                    # 订单执行报告
                    if self.on_order_update:
                        await self.on_order_update(data)
                        
                elif event_type == 'outboundAccountPosition':
                    # 账户余额更新
                    logger.debug(f"账户余额更新: {data}")
                    
            except Exception as e:
                logger.error(f"用户数据流异常: {e}")
                await asyncio.sleep(1)
    
    async def close(self):
        """关闭数据流"""
        self.running = False
        if self.websocket:
            await self.websocket.close()