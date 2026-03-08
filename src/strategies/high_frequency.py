"""
高频交易优化模块
针对低延迟、高并发场景优化
"""
import asyncio
import time
from typing import Dict, List, Optional, Callable
from dataclasses import dataclass
from collections import deque
import logging

logger = logging.getLogger(__name__)


@dataclass
class LatencyMetrics:
    """延迟指标"""
    order_place_ms: float = 0.0
    order_cancel_ms: float = 0.0
    ws_update_ms: float = 0.0
    api_roundtrip_ms: float = 0.0


class HFTGridStrategy:
    """
    高频网格策略
    针对截图中的AI网格进行高频优化
    """
    
    def __init__(self, config: Dict, exchange_client):
        self.config = config
        self.exchange = exchange_client
        self.symbol = config['symbol']
        
        # 高频优化参数
        self.order_batch_size = config.get('order_batch_size', 5)
        self.max_pending_orders = config.get('max_pending_orders', 20)
        self.latency_threshold_ms = config.get('latency_threshold_ms', 100)
        
        # 状态管理
        self.pending_orders: Dict[str, dict] = {}
        self.order_queue = asyncio.Queue()
        self.price_updates = deque(maxlen=100)
        
        # 性能监控
        self.metrics = LatencyMetrics()
        self.last_order_time = 0
        self.order_count_1min = 0
        
        # 控制标志
        self.running = False
        self.emergency_stop = False
        
    async def start(self):
        """启动高频策略"""
        self.running = True
        
        # 启动多个协程
        tasks = [
            asyncio.create_task(self._price_monitor()),
            asyncio.create_task(self._order_processor()),
            asyncio.create_task(self._risk_monitor()),
            asyncio.create_task(self._performance_monitor())
        ]
        
        await asyncio.gather(*tasks)
    
    async def _price_monitor(self):
        """价格监控 - 微秒级响应"""
        while self.running:
            try:
                # 获取最新价格
                start_time = time.time()
                ticker = await self.exchange.get_ticker(self.symbol)
                current_price = float(ticker['lastPrice'])
                
                # 记录价格更新延迟
                self.metrics.ws_update_ms = (time.time() - start_time) * 1000
                
                # 保存价格历史
                self.price_updates.append({
                    'price': current_price,
                    'timestamp': time.time()
                })
                
                # 检查是否需要下单
                await self._check_grid_trigger(current_price)
                
                # 高频模式：10ms检查一次
                await asyncio.sleep(0.01)
                
            except Exception as e:
                logger.error(f"价格监控异常: {e}")
                await asyncio.sleep(0.1)
    
    async def _check_grid_trigger(self, current_price: float):
        """检查网格触发条件"""
        # 检查待处理订单数量
        if len(self.pending_orders) >= self.max_pending_orders:
            return
        
        # 检查1分钟订单频率
        if self.order_count_1min >= self.config.get('max_orders_per_min', 60):
            return
        
        # 简单的网格逻辑（示例）
        grid_levels = self._calculate_grid_levels(current_price)
        
        for level in grid_levels:
            if level['buy_price'] >= current_price:
                await self._queue_order('BUY', level['buy_price'])
            elif level['sell_price'] <= current_price:
                await self._queue_order('SELL', level['sell_price'])
    
    def _calculate_grid_levels(self, current_price: float) -> List[Dict]:
        """计算网格层级"""
        levels = []
        spacing = self.config.get('grid_spacing', 0.001)  # 0.1%
        
        for i in range(1, 6):  # 5层网格
            levels.append({
                'level': i,
                'buy_price': current_price * (1 - spacing * i),
                'sell_price': current_price * (1 + spacing * i)
            })
        
        return levels
    
    async def _queue_order(self, side: str, price: float):
        """将订单加入队列"""
        order_data = {
            'side': side,
            'price': price,
            'quantity': self.config.get('order_size', 0.001),
            'timestamp': time.time()
        }
        
        await self.order_queue.put(order_data)
    
    async def _order_processor(self):
        """订单处理器 - 批量处理"""
        while self.running:
            try:
                batch = []
                
                # 收集批量订单
                try:
                    while len(batch) < self.order_batch_size:
                        order = await asyncio.wait_for(
                            self.order_queue.get(), 
                            timeout=0.01
                        )
                        batch.append(order)
                except asyncio.TimeoutError:
                    pass
                
                # 批量下单
                if batch:
                    await self._place_batch_orders(batch)
                
                await asyncio.sleep(0.001)  # 1ms间隔
                
            except Exception as e:
                logger.error(f"订单处理异常: {e}")
    
    async def _place_batch_orders(self, orders: List[Dict]):
        """批量下单"""
        tasks = []
        
        for order in orders:
            if order['side'] == 'BUY':
                task = self.exchange.place_limit_buy(
                    self.symbol,
                    order['quantity'],
                    order['price']
                )
            else:
                task = self.exchange.place_limit_sell(
                    self.symbol,
                    order['quantity'],
                    order['price']
                )
            
            tasks.append(task)
        
        # 并发执行
        start_time = time.time()
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # 记录延迟
        self.metrics.order_place_ms = (time.time() - start_time) * 1000 / len(orders)
        
        # 处理结果
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.error(f"下单失败: {result}")
            else:
                self.pending_orders[result['orderId']] = {
                    **orders[i],
                    'order_id': result['orderId']
                }
                self.order_count_1min += 1
    
    async def _risk_monitor(self):
        """风险监控"""
        while self.running:
            try:
                # 检查延迟
                if self.metrics.order_place_ms > self.latency_threshold_ms:
                    logger.warning(f"订单延迟过高: {self.metrics.order_place_ms:.2f}ms")
                    await self._reduce_frequency()
                
                # 检查待处理订单
                if len(self.pending_orders) > self.max_pending_orders * 0.8:
                    logger.warning("待处理订单过多，暂停新订单")
                    await asyncio.sleep(1)
                
                # 重置1分钟计数器
                await asyncio.sleep(60)
                self.order_count_1min = 0
                
            except Exception as e:
                logger.error(f"风险监控异常: {e}")
    
    async def _reduce_frequency(self):
        """降低交易频率"""
        self.config['grid_spacing'] *= 1.5  # 扩大间距
        logger.info("已自动降低交易频率")
    
    async def _performance_monitor(self):
        """性能监控"""
        while self.running:
            try:
                logger.info(
                    f"性能指标 - "
                    f"下单延迟: {self.metrics.order_place_ms:.2f}ms, "
                    f"WS延迟: {self.metrics.ws_update_ms:.2f}ms, "
                    f"待处理订单: {len(self.pending_orders)}"
                )
                
                await asyncio.sleep(30)
                
            except Exception as e:
                logger.error(f"性能监控异常: {e}")
    
    async def stop(self):
        """停止策略"""
        self.running = False
        
        # 取消所有待处理订单
        for order_id in list(self.pending_orders.keys()):
            try:
                await self.exchange.cancel_order(self.symbol, order_id)
            except:
                pass
        
        logger.info("高频策略已停止")


class OrderBookAnalyzer:
    """
    订单簿分析器
    分析买卖盘深度，优化下单位置
    """
    
    def __init__(self, depth: int = 20):
        self.depth = depth
        self.order_book = {'bids': [], 'asks': []}
        self.last_update = 0
    
    def update(self, bids: List[List], asks: List[List]):
        """更新订单簿"""
        self.order_book['bids'] = [[float(p), float(q)] for p, q in bids[:self.depth]]
        self.order_book['asks'] = [[float(p), float(q)] for p, q in asks[:self.depth]]
        self.last_update = time.time()
    
    def get_optimal_buy_price(self) -> float:
        """获取最优买入价（买一价+滑点）"""
        if not self.order_book['bids']:
            return 0.0
        
        best_bid = self.order_book['bids'][0][0]
        # 稍微提高价格确保成交
        return best_bid * 1.0001
    
    def get_optimal_sell_price(self) -> float:
        """获取最优卖出价（卖一价-滑点）"""
        if not self.order_book['asks']:
            return 0.0
        
        best_ask = self.order_book['asks'][0][0]
        # 稍微降低价格确保成交
        return best_ask * 0.9999
    
    def calculate_spread(self) -> float:
        """计算买卖价差"""
        if not self.order_book['bids'] or not self.order_book['asks']:
            return 0.0
        
        best_bid = self.order_book['bids'][0][0]
        best_ask = self.order_book['asks'][0][0]
        
        return (best_ask - best_bid) / best_bid * 100
    
    def get_imbalance(self) -> float:
        """计算买卖盘不平衡度"""
        bid_volume = sum([q for _, q in self.order_book['bids']])
        ask_volume = sum([q for _, q in self.order_book['asks']])
        
        if bid_volume + ask_volume == 0:
            return 0.0
        
        return (bid_volume - ask_volume) / (bid_volume + ask_volume)


# 内存优化：对象池
class OrderPool:
    """订单对象池，减少GC压力"""
    
    def __init__(self, size: int = 1000):
        self.size = size
        self.pool = deque(maxlen=size)
        self._init_pool()
    
    def _init_pool(self):
        """初始化对象池"""
        for _ in range(self.size):
            self.pool.append({
                'side': '',
                'price': 0.0,
                'quantity': 0.0,
                'timestamp': 0
            })
    
    def acquire(self) -> Dict:
        """获取对象"""
        try:
            return self.pool.popleft()
        except IndexError:
            return {}
    
    def release(self, obj: Dict):
        """释放对象"""
        obj.clear()
        try:
            self.pool.append(obj)
        except:
            pass