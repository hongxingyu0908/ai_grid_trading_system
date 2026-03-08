"""
AI网格交易策略核心实现
复刻截图中的AI网格交易系统
"""
import asyncio
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field
from enum import Enum
import logging

logger = logging.getLogger(__name__)


class TrendDirection(Enum):
    """趋势方向"""
    BULLISH = "看涨"
    BEARISH = "看跌"
    OSCILLATING = "震荡"


@dataclass
class GridLevel:
    """网格层级"""
    level: int
    buy_price: float
    sell_price: float
    buy_order_id: Optional[str] = None
    sell_order_id: Optional[str] = None
    is_active: bool = True
    filled_buy: bool = False
    filled_sell: bool = False


@dataclass
class TradeRecord:
    """交易记录"""
    timestamp: datetime
    side: str  # BUY/SELL
    price: float
    quantity: float
    order_id: str
    layer: int


class AIGridStrategy:
    """
    AI网格交易策略
    核心功能：
    1. 每分钟根据行情走势实时切换网格方向
    2. 每分钟根据波动幅度实时调整网格间距
    3. 层级达到3层后自动放大网格间距
    4. 5分钟内同方向下单一定次数，间距调至最大
    5. 15秒内同方向下单5次，停止策略
    """
    
    def __init__(self, config: Dict, exchange_client):
        self.config = config
        self.exchange = exchange_client
        self.symbol = config['symbol']
        
        # 基础参数
        self.base_sell_pct = config.get('base_sell_pct', 2.5)
        self.base_buy_pct = config.get('base_buy_pct', 2.9)
        self.oscillating_sell_pct = config.get('oscillating_sell_pct', 1.9)
        
        # 当前状态
        self.current_direction = TrendDirection.OSCILLATING
        self.current_sell_pct = self.base_sell_pct
        self.current_buy_pct = self.base_buy_pct
        self.current_layer = 0
        self.reference_price = 0.0
        
        # 网格层级管理
        self.grid_levels: Dict[int, GridLevel] = {}
        self.max_layers = config.get('max_layers', 10)
        self.layer_threshold = config.get('layer_threshold', 3)
        
        # 风控计数器
        self.recent_trades: List[TradeRecord] = []
        self.is_emergency_stop = False
        self.last_check_time = datetime.now()
        
        # 性能统计
        self.total_profit = 0.0
        self.match_count = 0
        
        logger.info(f"AI网格策略初始化完成: {self.symbol}")
    
    async def start(self):
        """启动策略"""
        logger.info("=" * 50)
        logger.info("AI网格交易策略启动")
        logger.info("=" * 50)
        
        # 获取初始价格
        ticker = await self.exchange.get_ticker(self.symbol)
        self.reference_price = float(ticker['lastPrice'])
        
        # 初始化网格
        await self._initialize_grids()
        
        # 启动主循环
        await self._main_loop()
    
    async def _main_loop(self):
        """主循环 - 每分钟执行AI调整"""
        while True:
            try:
                if self.is_emergency_stop:
                    logger.error("策略已紧急停止，请检查风险状况")
                    await asyncio.sleep(60)
                    continue
                
                # 1. 清理过期交易记录
                self._cleanup_trade_records()
                
                # 2. 检查风控条件
                if await self._check_risk_control():
                    continue
                
                # 3. AI分析：趋势判断
                new_direction = await self._analyze_trend()
                
                # 4. AI分析：波动率计算
                volatility = await self._calculate_volatility()
                
                # 5. 动态调整参数
                await self._adjust_parameters(new_direction, volatility)
                
                # 6. 检查层级并调整间距
                await self._adjust_spacing_by_layer()
                
                # 7. 更新网格订单
                await self._update_grid_orders()
                
                # 8. 打印状态
                self._log_status()
                
                # 每分钟执行一次
                await asyncio.sleep(60)
                
            except Exception as e:
                logger.error(f"主循环异常: {e}")
                await asyncio.sleep(10)
    
    async def _analyze_trend(self) -> TrendDirection:
        """
        AI趋势分析
        综合RSI、移动平均线、动量指标判断趋势
        """
        # 获取K线数据
        klines = await self.exchange.get_klines(self.symbol, interval='1m', limit=30)
        
        if len(klines) < 20:
            return TrendDirection.OSCILLATING
        
        closes = np.array([float(k[4]) for k in klines])
        
        # 计算RSI
        rsi = self._calculate_rsi(closes)
        
        # 计算移动平均线
        ma5 = np.mean(closes[-5:])
        ma10 = np.mean(closes[-10:])
        ma20 = np.mean(closes[-20:])
        
        # 计算动量
        momentum = (closes[-1] - closes[-5]) / closes[-5] * 100
        
        # 综合判断
        trend_score = 0
        
        # RSI权重 30%
        if rsi > 60:
            trend_score += 0.3
        elif rsi < 40:
            trend_score -= 0.3
            
        # MA权重 40%
        if ma5 > ma10 > ma20:
            trend_score += 0.4
        elif ma5 < ma10 < ma20:
            trend_score -= 0.4
            
        # 动量权重 30%
        if momentum > 0.5:
            trend_score += 0.3
        elif momentum < -0.5:
            trend_score -= 0.3
        
        # 判断方向
        threshold = self.config.get('trend_threshold', 0.5)
        
        if trend_score > threshold:
            return TrendDirection.BULLISH
        elif trend_score < -threshold:
            return TrendDirection.BEARISH
        else:
            return TrendDirection.OSCILLATING
    
    def _calculate_rsi(self, prices: np.ndarray, period: int = 14) -> float:
        """计算RSI指标"""
        if len(prices) < period + 1:
            return 50.0
            
        deltas = np.diff(prices)
        gains = np.where(deltas > 0, deltas, 0)
        losses = np.where(deltas < 0, -deltas, 0)
        
        avg_gain = np.mean(gains[-period:])
        avg_loss = np.mean(losses[-period:])
        
        if avg_loss == 0:
            return 100.0
            
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
        return rsi
    
    async def _calculate_volatility(self) -> float:
        """计算波动率"""
        klines = await self.exchange.get_klines(self.symbol, interval='1m', limit=60)
        
        if len(klines) < 10:
            return 0.0
        
        highs = np.array([float(k[2]) for k in klines])
        lows = np.array([float(k[3]) for k in klines])
        
        # 使用ATR思想计算波动率
        ranges = (highs - lows) / ((highs + lows) / 2) * 100
        volatility = np.mean(ranges[-10:])
        
        return volatility
    
    async def _adjust_parameters(self, new_direction: TrendDirection, volatility: float):
        """
        动态调整策略参数
        根据截图中的日志逻辑实现
        """
        old_direction = self.current_direction
        old_sell_pct = self.current_sell_pct
        old_buy_pct = self.current_buy_pct
        
        # 1. 方向切换
        self.current_direction = new_direction
        
        # 2. 根据方向调整基础间距
        if new_direction == TrendDirection.BULLISH:
            # 看涨：卖单+2.5%，买单-2.9%
            self.current_sell_pct = self.base_sell_pct
            self.current_buy_pct = self.base_buy_pct
            
        elif new_direction == TrendDirection.BEARISH:
            # 看跌：调整方向为看跌（截图中有此逻辑）
            self.current_sell_pct = self.base_sell_pct * 0.8
            self.current_buy_pct = self.base_buy_pct * 1.2
            
        else:  # OSCILLATING
            # 震荡：卖单+1.9%，买单-2.9%
            self.current_sell_pct = self.oscillating_sell_pct
            self.current_buy_pct = self.base_buy_pct
        
        # 3. 根据波动率调整
        vol_threshold = self.config.get('volatility_threshold', 2.0)
        if volatility > vol_threshold:
            # 波动变大，放大间距（截图中的逻辑）
            multiplier = 1.0 + (volatility - vol_threshold) * 0.1
            self.current_sell_pct *= multiplier
            self.current_buy_pct *= multiplier
            logger.info(f"波动率{volatility:.2f}%超过阈值，间距放大{multiplier:.2f}倍")
        
        # 记录调整日志
        if old_direction != new_direction or old_sell_pct != self.current_sell_pct:
            logger.info(
                f"【AI调整策略】方向: {old_direction.value} -> {new_direction.value}, "
                f"卖单间距: {old_sell_pct:.2f}% -> {self.current_sell_pct:.2f}%, "
                f"买单间距: {old_buy_pct:.2f}% -> {self.current_buy_pct:.2f}%"
            )
    
    async def _adjust_spacing_by_layer(self):
        """
        根据层级调整间距
        层级达到3层后自动放大网格间距
        """
        old_sell_pct = self.current_sell_pct
        old_buy_pct = self.current_buy_pct
        
        if self.current_layer >= 8:
            # 层级达到8层
            multiplier = self.config.get('spacing_multiplier_2', 1.6)
            self.current_sell_pct = self.base_sell_pct * multiplier
            self.current_buy_pct = self.base_buy_pct * multiplier
            logger.info(f"【AI调整策略】层级达到{self.current_layer}层，间距调整为原来的{multiplier}倍")
            
        elif self.current_layer >= 6:
            # 层级达到6层
            multiplier = self.config.get('spacing_multiplier_2', 1.6)
            self.current_sell_pct = self.base_sell_pct * multiplier
            self.current_buy_pct = self.base_buy_pct * multiplier
            logger.info(f"【AI调整策略】层级达到{self.current_layer}层，间距调整为原来的{multiplier}倍")
            
        elif self.current_layer >= 3:
            # 层级达到3层
            multiplier = self.config.get('spacing_multiplier_1', 1.5)
            self.current_sell_pct = self.base_sell_pct * multiplier
            self.current_buy_pct = self.base_buy_pct * multiplier
            logger.info(f"【AI调整策略】层级达到{self.current_layer}层，间距调整为原来的{multiplier}倍")
    
    async def _check_risk_control(self) -> bool:
        """
        风险控制检查
        1. 5分钟内同方向下单一定次数，间距调至最大
        2. 15秒内同方向下单5次，停止策略
        """
        now = datetime.now()
        
        # 检查15秒内同方向订单
        recent_15sec = [t for t in self.recent_trades if now - t.timestamp <= timedelta(seconds=15)]
        buy_count_15s = len([t for t in recent_15sec if t.side == 'BUY'])
        sell_count_15s = len([t for t in recent_15sec if t.side == 'SELL'])
        
        max_15sec = self.config.get('max_orders_per_15sec', 5)
        if buy_count_15s >= max_15sec or sell_count_15s >= max_15sec:
            logger.error(f"【风控触发】15秒内{'买单' if buy_count_15s >= max_15sec else '卖单'}超过{max_15sec}次，停止策略！")
            self.is_emergency_stop = True
            await self._emergency_close_all()
            return True
        
        # 检查5分钟内同方向订单
        recent_5min = [t for t in self.recent_trades if now - t.timestamp <= timedelta(minutes=5)]
        buy_count_5m = len([t for t in recent_5min if t.side == 'BUY'])
        sell_count_5m = len([t for t in recent_5min if t.side == 'SELL'])
        
        max_5min = self.config.get('max_orders_per_5min', 10)
        if buy_count_5m >= max_5min or sell_count_5m >= max_5min:
            logger.warning(f"【风控触发】5分钟内{'买单' if buy_count_5m >= max_5min else '卖单'}超过{max_5min}次，间距调至最大！")
            emergency_spacing = self.config.get('emergency_spacing', 5.0)
            self.current_sell_pct = emergency_spacing
            self.current_buy_pct = emergency_spacing
            return True
        
        return False
    
    def _cleanup_trade_records(self):
        """清理过期交易记录"""
        now = datetime.now()
        self.recent_trades = [
            t for t in self.recent_trades 
            if now - t.timestamp <= timedelta(minutes=5)
        ]
    
    async def _initialize_grids(self):
        """初始化网格"""
        logger.info(f"初始化网格，参考价格: {self.reference_price}")
        
        # 创建对称网格
        for i in range(1, self.max_layers + 1):
            buy_price = self.reference_price * (1 - self.current_buy_pct / 100 * i)
            sell_price = self.reference_price * (1 + self.current_sell_pct / 100 * i)
            
            self.grid_levels[i] = GridLevel(
                level=i,
                buy_price=round(buy_price, 4),
                sell_price=round(sell_price, 4)
            )
        
        # 下单
        await self._place_grid_orders()
    
    async def _place_grid_orders(self):
        """下网格订单"""
        amount = self.config.get('single_grid_amount', 10)
        
        for level in self.grid_levels.values():
            if not level.is_active:
                continue
            
            # 下买单
            if not level.filled_buy and not level.buy_order_id:
                try:
                    order = await self.exchange.place_limit_buy(
                        self.symbol, 
                        quantity=self._calculate_quantity(amount, level.buy_price),
                        price=level.buy_price
                    )
                    level.buy_order_id = order['orderId']
                    logger.info(f"层级{level.level} 买单下单: {level.buy_price}")
                except Exception as e:
                    logger.error(f"买单下单失败: {e}")
            
            # 下卖单
            if not level.filled_sell and not level.sell_order_id:
                try:
                    order = await self.exchange.place_limit_sell(
                        self.symbol,
                        quantity=self._calculate_quantity(amount, level.sell_price),
                        price=level.sell_price
                    )
                    level.sell_order_id = order['orderId']
                    logger.info(f"层级{level.level} 卖单下单: {level.sell_price}")
                except Exception as e:
                    logger.error(f"卖单下单失败: {e}")
    
    async def _update_grid_orders(self):
        """更新网格订单（参数调整后）"""
        # 取消所有现有订单
        await self.exchange.cancel_all_orders(self.symbol)
        
        # 重新计算价格
        for i, level in self.grid_levels.items():
            level.buy_price = self.reference_price * (1 - self.current_buy_pct / 100 * i)
            level.sell_price = self.reference_price * (1 + self.current_sell_pct / 100 * i)
            level.buy_order_id = None
            level.sell_order_id = None
        
        # 重新下单
        await self._place_grid_orders()
    
    def _calculate_quantity(self, amount_usdt: float, price: float) -> float:
        """计算下单数量"""
        quantity = amount_usdt / price
        # 根据交易对精度调整
        return round(quantity, 4)
    
    async def on_order_filled(self, order_data: Dict):
        """订单成交回调"""
        side = order_data['side']
        price = float(order_data['price'])
        qty = float(order_data['executedQty'])
        order_id = order_data['orderId']
        
        # 找到对应的层级
        layer = 0
        for level in self.grid_levels.values():
            if level.buy_order_id == order_id:
                level.filled_buy = True
                layer = level.level
                self.current_layer += 1
                break
            elif level.sell_order_id == order_id:
                level.filled_sell = True
                layer = level.level
                self.current_layer -= 1
                break
        
        # 记录交易
        trade = TradeRecord(
            timestamp=datetime.now(),
            side=side,
            price=price,
            quantity=qty,
            order_id=str(order_id),
            layer=layer
        )
        self.recent_trades.append(trade)
        self.match_count += 1
        
        # 计算利润
        if side == 'SELL':
            # 简化计算，实际需要记录成本
            profit = qty * price * 0.001  # 假设0.1%利润
            self.total_profit += profit
        
        logger.info(f"订单成交: {side} 价格:{price} 数量:{qty} 层级:{layer} 当前层级:{self.current_layer}")
        
        # 立即检查风控
        await self._check_risk_control()
    
    async def _emergency_close_all(self):
        """紧急平仓"""
        logger.error("执行紧急平仓...")
        await self.exchange.cancel_all_orders(self.symbol)
        # 市价平掉所有持仓
        await self.exchange.close_position(self.symbol)
    
    def _log_status(self):
        """记录状态"""
        logger.info(
            f"状态: 方向={self.current_direction.value} "
            f"层级={self.current_layer} "
            f"卖单间距={self.current_sell_pct:.2f}% "
            f"买单间距={self.current_buy_pct:.2f}% "
            f"已实现盈亏={self.total_profit:.2f}USDT "
            f"匹配次数={self.match_count}"
        )
    
    async def stop(self):
        """停止策略"""
        logger.info("手动停止策略")
        await self.exchange.cancel_all_orders(self.symbol)