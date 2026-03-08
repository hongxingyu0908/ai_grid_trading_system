"""
回测引擎
用于策略验证和参数优化
"""
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import List, Dict, Tuple
from dataclasses import dataclass, field
from enum import Enum
import json

@dataclass
class BacktestTrade:
    """回测交易记录"""
    timestamp: datetime
    side: str
    price: float
    quantity: float
    layer: int
    pnl: float = 0.0

class BacktestEngine:
    """
    回测引擎
    模拟AI网格策略在历史数据上的表现
    """
    
    def __init__(self, config: Dict):
        self.config = config
        self.initial_balance = config.get('total_investment', 1000)
        self.balance = self.initial_balance
        self.position = 0.0  # 持仓数量
        self.trades: List[BacktestTrade] = []
        
        # 策略参数
        self.base_sell_pct = config.get('base_sell_pct', 2.5)
        self.base_buy_pct = config.get('base_buy_pct', 2.9)
        self.oscillating_sell_pct = config.get('oscillating_sell_pct', 1.9)
        self.layer_threshold = config.get('layer_threshold', 3)
        self.spacing_multiplier = config.get('spacing_multiplier_1', 1.5)
        
        # 状态
        self.current_layer = 0
        self.current_sell_pct = self.base_sell_pct
        self.current_buy_pct = self.base_buy_pct
        self.reference_price = 0.0
        self.grid_levels = {}
        
        # 统计
        self.total_trades = 0
        self.win_trades = 0
        self.total_pnl = 0.0
        
    def load_data(self, filepath: str) -> pd.DataFrame:
        """加载历史K线数据"""
        # 支持CSV格式：timestamp, open, high, low, close, volume
        df = pd.read_csv(filepath)
        df['timestamp'] = pd.to_datetime(df['timestamp'])
        return df.sort_values('timestamp')
    
    def run(self, df: pd.DataFrame, verbose: bool = True) -> Dict:
        """
        运行回测
        
        Args:
            df: DataFrame包含历史价格数据
            
        Returns:
            回测结果统计
        """
        if verbose:
            print(f"\n{'='*60}")
            print(f"开始回测，数据区间: {df['timestamp'].iloc[0]} ~ {df['timestamp'].iloc[-1]}")
            print(f"数据条数: {len(df)}")
            print(f"{'='*60}\n")
        
        # 初始化
        self.reference_price = df['close'].iloc[0]
        self._initialize_grids()
        
        # 逐根K线模拟
        for idx, row in df.iterrows():
            self._process_bar(row)
            
            # 每60根K线（模拟1分钟）执行一次AI调整
            if idx % 60 == 0:
                self._ai_adjustment(row, df.iloc[max(0, idx-30):idx])
        
        # 计算最终收益
        final_price = df['close'].iloc[-1]
        final_value = self.balance + self.position * final_price
        total_return = (final_value - self.initial_balance) / self.initial_balance * 100
        
        # 生成报告
        results = {
            'initial_balance': self.initial_balance,
            'final_balance': final_value,
            'total_return_pct': total_return,
            'total_trades': self.total_trades,
            'win_rate': (self.win_trades / self.total_trades * 100) if self.total_trades > 0 else 0,
            'max_layer_reached': max([t.layer for t in self.trades]) if self.trades else 0,
            'trades': self.trades
        }
        
        if verbose:
            self._print_report(results, final_value)
        
        return results
    
    def _initialize_grids(self):
        """初始化网格"""
        max_layers = self.config.get('max_layers', 10)
        
        for i in range(1, max_layers + 1):
            buy_price = self.reference_price * (1 - self.current_buy_pct / 100 * i)
            sell_price = self.reference_price * (1 + self.current_sell_pct / 100 * i)
            
            self.grid_levels[i] = {
                'buy_price': buy_price,
                'sell_price': sell_price,
                'buy_filled': False,
                'sell_filled': False
            }
    
    def _process_bar(self, row: pd.Series):
        """处理单根K线"""
        high = row['high']
        low = row['low']
        close = row['close']
        timestamp = row['timestamp']
        
        # 检查是否触及网格
        for layer, level in self.grid_levels.items():
            # 检查买单成交（价格跌至买入价）
            if not level['buy_filled'] and low <= level['buy_price']:
                self._execute_buy(timestamp, level['buy_price'], layer)
                level['buy_filled'] = True
                
            # 检查卖单成交（价格涨至卖出价）
            if not level['sell_filled'] and high >= level['sell_price']:
                self._execute_sell(timestamp, level['sell_price'], layer)
                level['sell_filled'] = True
        
        # 更新参考价格
        self.reference_price = close
    
    def _execute_buy(self, timestamp: datetime, price: float, layer: int):
        """执行买入"""
        amount = self.config.get('single_grid_amount', 10)
        quantity = amount / price
        
        if self.balance >= amount:
            self.balance -= amount
            self.position += quantity
            self.current_layer += 1
            self.total_trades += 1
            
            trade = BacktestTrade(
                timestamp=timestamp,
                side='BUY',
                price=price,
                quantity=quantity,
                layer=layer
            )
            self.trades.append(trade)
            
            print(f"[BUY] {timestamp} 价格:{price:.2f} 数量:{quantity:.6f} 层级:{layer}")
    
    def _execute_sell(self, timestamp: datetime, price: float, layer: int):
        """执行卖出"""
        amount = self.config.get('single_grid_amount', 10)
        quantity = amount / price
        
        if self.position >= quantity:
            # 计算收益
            buy_trade = None
            for t in reversed(self.trades):
                if t.side == 'BUY' and t.layer == layer:
                    buy_trade = t
                    break
            
            if buy_trade:
                buy_value = buy_trade.price * quantity
                sell_value = price * quantity
                pnl = sell_value - buy_value
                
                self.balance += sell_value
                self.position -= quantity
                self.current_layer -= 1
                self.total_trades += 1
                self.total_pnl += pnl
                
                if pnl > 0:
                    self.win_trades += 1
                
                trade = BacktestTrade(
                    timestamp=timestamp,
                    side='SELL',
                    price=price,
                    quantity=quantity,
                    layer=layer,
                    pnl=pnl
                )
                self.trades.append(trade)
                
                print(f"[SELL] {timestamp} 价格:{price:.2f} 数量:{quantity:.6f} 收益:{pnl:.2f} 层级:{layer}")
    
    def _ai_adjustment(self, current_row: pd.Series, recent_data: pd.DataFrame):
        """
        AI调整逻辑
        模拟截图中的AI调整策略
        """
        if len(recent_data) < 10:
            return
        
        closes = recent_data['close'].values
        
        # 计算趋势
        ma5 = np.mean(closes[-5:]) if len(closes) >= 5 else closes[-1]
        ma10 = np.mean(closes[-10:]) if len(closes) >= 10 else closes[-1]
        
        # 判断方向
        if ma5 > ma10 * 1.005:
            new_direction = "看涨"
            self.current_sell_pct = self.base_sell_pct
            self.current_buy_pct = self.base_buy_pct
        elif ma5 < ma10 * 0.995:
            new_direction = "看跌"
            self.current_sell_pct = self.base_sell_pct * 0.8
            self.current_buy_pct = self.base_buy_pct * 1.2
        else:
            new_direction = "震荡"
            self.current_sell_pct = self.oscillating_sell_pct
            self.current_buy_pct = self.base_buy_pct
        
        # 根据层级调整间距
        if self.current_layer >= 3:
            multiplier = self.spacing_multiplier
            self.current_sell_pct *= multiplier
            self.current_buy_pct *= multiplier
            print(f"【AI调整】层级达到{self.current_layer}层，间距放大{multiplier}倍")
        
        print(f"【AI调整】方向:{new_direction} 卖单间距:{self.current_sell_pct:.2f}% 买单间距:{self.current_buy_pct:.2f}%")
        
        # 重新计算网格
        self._initialize_grids()
    
    def _print_report(self, results: Dict, final_value: float):
        """打印回测报告"""
        print(f"\n{'='*60}")
        print("回测报告")
        print(f"{'='*60}")
        print(f"初始资金: {results['initial_balance']:.2f} USDT")
        print(f"最终资金: {final_value:.2f} USDT")
        print(f"总收益率: {results['total_return_pct']:.2f}%")
        print(f"总交易次数: {results['total_trades']}")
        print(f"盈利次数: {results['win_trades']}")
        print(f"亏损次数: {results['total_trades'] - results['win_trades']}")
        print(f"胜率: {results['win_rate']:.2f}%")
        print(f"最大层级: {results['max_layer_reached']}")
        print(f"{'='*60}\n")


# 使用示例
if __name__ == "__main__":
    # 配置
    config = {
        'total_investment': 1000,
        'base_sell_pct': 2.5,
        'base_buy_pct': 2.9,
        'oscillating_sell_pct': 1.9,
        'single_grid_amount': 10,
        'max_layers': 10,
        'layer_threshold': 3,
        'spacing_multiplier_1': 1.5
    }
    
    # 创建回测引擎
    engine = BacktestEngine(config)
    
    # 生成模拟数据（实际使用时加载真实历史数据）
    dates = pd.date_range('2024-01-01', periods=10000, freq='1min')
    np.random.seed(42)
    
    # 生成随机游走价格
    price = 50000
    prices = []
    for _ in range(10000):
        change = np.random.normal(0, 0.001)
        price *= (1 + change)
        prices.append(price)
    
    df = pd.DataFrame({
        'timestamp': dates,
        'open': prices,
        'high': [p * (1 + abs(np.random.normal(0, 0.001))) for p in prices],
        'low': [p * (1 - abs(np.random.normal(0, 0.001))) for p in prices],
        'close': prices,
        'volume': np.random.uniform(1, 100, 10000)
    })
    
    # 运行回测
    results = engine.run(df)