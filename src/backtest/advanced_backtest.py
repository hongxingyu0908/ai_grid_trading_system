"""
高级回测系统
支持真实历史数据、多策略对比、参数优化
"""
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass, field
from enum import Enum
import json
import matplotlib.pyplot as plt
from concurrent.futures import ProcessPoolExecutor
import itertools

@dataclass
class BacktestConfig:
    """回测配置"""
    symbol: str = "BTCUSDT"
    start_date: str = "2024-01-01"
    end_date: str = "2024-12-31"
    initial_balance: float = 10000.0
    
    # AI网格参数
    base_sell_pct: float = 2.5
    base_buy_pct: float = 2.9
    oscillating_sell_pct: float = 1.9
    max_layers: int = 10
    layer_threshold: int = 3
    spacing_multiplier_1: float = 1.5
    spacing_multiplier_2: float = 1.6
    single_grid_amount: float = 100.0
    
    # 手续费
    maker_fee: float = 0.001
    taker_fee: float = 0.001

@dataclass
class Trade:
    """交易记录"""
    timestamp: datetime
    side: str
    price: float
    quantity: float
    layer: int
    fee: float
    pnl: float = 0.0

@dataclass
class BacktestResult:
    """回测结果"""
    config: BacktestConfig
    trades: List[Trade] = field(default_factory=list)
    
    # 收益指标
    total_return: float = 0.0
    total_trades: int = 0
    win_trades: int = 0
    loss_trades: int = 0
    win_rate: float = 0.0
    
    # 风险指标
    max_drawdown: float = 0.0
    max_drawdown_pct: float = 0.0
    sharpe_ratio: float = 0.0
    
    # 资金曲线
    equity_curve: List[Tuple[datetime, float]] = field(default_factory=list)
    
    def calculate_metrics(self):
        """计算绩效指标"""
        if not self.trades:
            return
            
        self.total_trades = len(self.trades)
        self.win_trades = len([t for t in self.trades if t.pnl > 0])
        self.loss_trades = len([t for t in self.trades if t.pnl < 0])
        self.win_rate = self.win_trades / self.total_trades * 100 if self.total_trades > 0 else 0
        
        # 计算最大回撤
        if self.equity_curve:
            equity_values = [e[1] for e in self.equity_curve]
            peak = equity_values[0]
            max_dd = 0
            for value in equity_values:
                if value > peak:
                    peak = value
                dd = peak - value
                if dd > max_dd:
                    max_dd = dd
            self.max_drawdown = max_dd
            self.max_drawdown_pct = (max_dd / peak) * 100 if peak > 0 else 0

class DataLoader:
    """历史数据加载器"""
    
    @staticmethod
    def from_csv(filepath: str) -> pd.DataFrame:
        """从CSV加载数据"""
        df = pd.read_csv(filepath)
        df['timestamp'] = pd.to_datetime(df['timestamp'])
        df = df.sort_values('timestamp')
        return df
    
    @staticmethod
    def generate_synthetic_data(days: int = 365, volatility: float = 0.02, trend: float = 0.0001) -> pd.DataFrame:
        """生成模拟数据（用于测试）"""
        np.random.seed(42)
        
        # 生成时间序列
        timestamps = pd.date_range(end=datetime.now(), periods=days*24, freq='H')
        
        # 生成价格（随机游走+趋势）
        returns = np.random.normal(trend, volatility, len(timestamps))
        price = 50000 * np.exp(np.cumsum(returns))
        
        # 生成OHLC
        df = pd.DataFrame({
            'timestamp': timestamps,
            'open': price * (1 + np.random.normal(0, 0.001, len(timestamps))),
            'high': price * (1 + abs(np.random.normal(0, 0.002, len(timestamps)))),
            'low': price * (1 - abs(np.random.normal(0, 0.002, len(timestamps)))),
            'close': price,
            'volume': np.random.uniform(100, 1000, len(timestamps))
        })
        
        return df

class AIGridBacktester:
    """AI网格回测器"""
    
    def __init__(self, config: BacktestConfig):
        self.config = config
        self.reset()
    
    def reset(self):
        """重置状态"""
        self.balance = self.config.initial_balance
        self.position = 0.0
        self.trades: List[Trade] = []
        self.equity_curve: List[Tuple[datetime, float]] = []
        
        # 策略状态
        self.current_layer = 0
        self.reference_price = 0.0
        self.current_sell_pct = self.config.base_sell_pct
        self.current_buy_pct = self.config.base_buy_pct
        self.grid_levels = {}
        
        # 趋势状态
        self.trend_direction = "震荡"
        self.price_history = []
        
    def run(self, df: pd.DataFrame, verbose: bool = True) -> BacktestResult:
        """运行回测"""
        self.reset()
        
        if verbose:
            print(f"\n{'='*60}")
            print(f"开始回测: {self.config.symbol}")
            print(f"数据区间: {df['timestamp'].iloc[0]} ~ {df['timestamp'].iloc[-1]}")
            print(f"数据条数: {len(df)}")
            print(f"初始资金: {self.config.initial_balance:.2f} USDT")
            print(f"{'='*60}\n")
        
        # 初始化
        self.reference_price = df['close'].iloc[0]
        self._initialize_grids()
        
        # 记录初始权益
        self._record_equity(df['timestamp'].iloc[0])
        
        # 逐根K线模拟
        for idx, row in df.iterrows():
            self._process_bar(row)
            
            # 每小时执行一次AI调整
            if idx % 1 == 0:
                self._ai_adjustment(row, df.iloc[max(0, idx-20):idx+1])
            
            # 记录权益曲线
            if idx % 24 == 0:
                self._record_equity(row['timestamp'])
        
        # 计算最终收益
        final_price = df['close'].iloc[-1]
        final_value = self.balance + self.position * final_price
        total_return = (final_value - self.config.initial_balance) / self.config.initial_balance * 100
        
        # 构建结果
        result = BacktestResult(
            config=self.config,
            trades=self.trades,
            total_return=total_return,
            equity_curve=self.equity_curve
        )
        result.calculate_metrics()
        
        if verbose:
            self._print_report(result, final_value)
        
        return result
    
    def _initialize_grids(self):
        """初始化网格"""
        for i in range(1, self.config.max_layers + 1):
            buy_price = self.reference_price * (1 - self.config.base_buy_pct / 100 * i)
            sell_price = self.reference_price * (1 + self.config.base_sell_pct / 100 * i)
            
            self.grid_levels[i] = {
                'buy_price': buy_price,
                'sell_price': sell_price,
                'active': True,
                'buy_filled': False,
                'sell_filled': False
            }
    
    def _process_bar(self, row: pd.Series):
        """处理单根K线"""
        high = row['high']
        low = row['low']
        close = row['close']
        timestamp = row['timestamp']
        
        # 检查网格成交
        for layer, level in self.grid_levels.items():
            if not level['active']:
                continue
            
            # 买单成交
            if not level['buy_filled'] and low <= level['buy_price']:
                self._execute_buy(timestamp, level['buy_price'], layer)
                level['buy_filled'] = True
            
            # 卖单成交
            if not level['sell_filled'] and high >= level['sell_price']:
                self._execute_sell(timestamp, level['sell_price'], layer)
                level['sell_filled'] = True
        
        self.reference_price = close
        self.price_history.append(close)
    
    def _execute_buy(self, timestamp, price, layer):
        """执行买入"""
        amount = self.config.single_grid_amount
        quantity = amount / price
        fee = amount * self.config.maker_fee
        
        if self.balance >= amount + fee:
            self.balance -= (amount + fee)
            self.position += quantity
            self.current_layer += 1
            
            trade = Trade(
                timestamp=timestamp,
                side='BUY',
                price=price,
                quantity=quantity,
                layer=layer,
                fee=fee
            )
            self.trades.append(trade)
    
    def _execute_sell(self, timestamp, price, layer):
        """执行卖出"""
        amount = self.config.single_grid_amount
        quantity = amount / price
        
        if self.position >= quantity:
            # 查找对应买入的成本
            buy_trade = None
            for t in reversed(self.trades):
                if t.side == 'BUY' and t.layer == layer:
                    buy_trade = t
                    break
            
            if buy_trade:
                # 计算收益
                buy_value = buy_trade.price * quantity
                sell_value = price * quantity
                fee = sell_value * self.config.maker_fee
                pnl = sell_value - buy_value - fee - buy_trade.fee
                
                self.balance += (sell_value - fee)
                self.position -= quantity
                self.current_layer -= 1
                
                trade = Trade(
                    timestamp=timestamp,
                    side='SELL',
                    price=price,
                    quantity=quantity,
                    layer=layer,
                    fee=fee,
                    pnl=pnl
                )
                self.trades.append(trade)
    
    def _ai_adjustment(self, current_row: pd.Series, recent_data: pd.DataFrame):
        """AI动态调整"""
        if len(recent_data) < 10:
            return
        
        closes = recent_data['close'].values
        
        # 计算趋势
        ma5 = np.mean(closes[-5:]) if len(closes) >= 5 else closes[-1]
        ma10 = np.mean(closes[-10:]) if len(closes) >= 10 else closes[-1]
        
        # 判断方向
        if ma5 > ma10 * 1.002:
            new_direction = "看涨"
            self.current_sell_pct = self.config.base_sell_pct
            self.current_buy_pct = self.config.base_buy_pct
        elif ma5 < ma10 * 0.998:
            new_direction = "看跌"
            self.current_sell_pct = self.config.base_sell_pct * 0.8
            self.current_buy_pct = self.config.base_buy_pct * 1.2
        else:
            new_direction = "震荡"
            self.current_sell_pct = self.config.oscillating_sell_pct
            self.current_buy_pct = self.config.base_buy_pct
        
        # 层级风控
        if self.current_layer >= 8:
            multiplier = self.config.spacing_multiplier_2
            self.current_sell_pct *= multiplier
            self.current_buy_pct *= multiplier
        elif self.current_layer >= 3:
            multiplier = self.config.spacing_multiplier_1
            self.current_sell_pct *= multiplier
            self.current_buy_pct *= multiplier
        
        self.trend_direction = new_direction
    
    def _record_equity(self, timestamp):
        """记录权益"""
        equity = self.balance + self.position * self.reference_price
        self.equity_curve.append((timestamp, equity))
    
    def _print_report(self, result: BacktestResult, final_value: float):
        """打印报告"""
        print(f"\n{'='*60}")
        print("回测报告")
        print(f"{'='*60}")
        print(f"初始资金: {self.config.initial_balance:,.2f} USDT")
        print(f"最终资金: {final_value:,.2f} USDT")
        print(f"总收益率: {result.total_return:+.2f}%")
        print(f"总交易次数: {result.total_trades}")
        print(f"盈利次数: {result.win_trades}")
        print(f"亏损次数: {result.loss_trades}")
        print(f"胜率: {result.win_rate:.2f}%")
        print(f"最大回撤: {result.max_drawdown:,.2f} USDT ({result.max_drawdown_pct:.2f}%)")
        print(f"{'='*60}\n")

class ParameterOptimizer:
    """参数优化器"""
    
    def __init__(self, data: pd.DataFrame):
        self.data = data
    
    def grid_search(self, param_grid: Dict[str, List]) -> List[BacktestResult]:
        """网格搜索最优参数"""
        keys = list(param_grid.keys())
        values = list(param_grid.values())
        
        results = []
        
        # 生成所有参数组合
        for combination in itertools.product(*values):
            params = dict(zip(keys, combination))
            config = BacktestConfig(**params)
            
            backtester = AIGridBacktester(config)
            result = backtester.run(self.data, verbose=False)
            results.append(result)
        
        # 按收益率排序
        results.sort(key=lambda x: x.total_return, reverse=True)
        return results
    
    def optimize(self, top_n: int = 5) -> List[BacktestResult]:
        """执行优化"""
        param_grid = {
            'base_sell_pct': [2.0, 2.5, 3.0],
            'base_buy_pct': [2.5, 2.9, 3.5],
            'max_layers': [8, 10, 12],
            'single_grid_amount': [50, 100, 200]
        }
        
        print(f"开始参数优化，共 {np.prod([len(v) for v in param_grid.values()])} 组参数...")
        results = self.grid_search(param_grid)
        
        print(f"\nTop {top_n} 参数组合:")
        for i, result in enumerate(results[:top_n], 1):
            cfg = result.config
            print(f"{i}. 卖{cfg.base_sell_pct}%/买{cfg.base_buy_pct}%, "
                  f"层级{cfg.max_layers}, 单格{cfg.single_grid_amount}U -> "
                  f"收益{result.total_return:+.2f}%")
        
        return results

def plot_results(result: BacktestResult, save_path: str = None):
    """绘制回测结果图表"""
    fig, axes = plt.subplots(3, 1, figsize=(12, 10))
    
    # 1. 资金曲线
    timestamps = [e[0] for e in result.equity_curve]
    equity = [e[1] for e in result.equity_curve]
    axes[0].plot(timestamps, equity, label='Equity', color='blue')
    axes[0].axhline(y=result.config.initial_balance, color='red', linestyle='--', label='Initial')
    axes[0].set_title('Equity Curve')
    axes[0].set_ylabel('USDT')
    axes[0].legend()
    axes[0].grid(True)
    
    # 2. 交易分布
    if result.trades:
        buy_times = [t.timestamp for t in result.trades if t.side == 'BUY']
        sell_times = [t.timestamp for t in result.trades if t.side == 'SELL']
        axes[1].scatter(buy_times, [1]*len(buy_times), color='green', label='Buy', alpha=0.6)
        axes[1].scatter(sell_times, [2]*len(sell_times), color='red', label='Sell', alpha=0.6)
        axes[1].set_title('Trade Distribution')
        axes[1].set_yticks([1, 2])
        axes[1].set_yticklabels(['Buy', 'Sell'])
        axes[1].legend()
    
    # 3. 收益分布
    if result.trades:
        pnls = [t.pnl for t in result.trades if t.pnl != 0]
        if pnls:
            axes[2].hist(pnls, bins=30, color='purple', alpha=0.7)
            axes[2].axvline(x=0, color='red', linestyle='--')
            axes[2].set_title('P&L Distribution')
            axes[2].set_xlabel('Profit/Loss (USDT)')
    
    plt.tight_layout()
    
    if save_path:
        plt.savefig(save_path, dpi=300, bbox_inches='tight')
        print(f"图表已保存: {save_path}")
    else:
        plt.show()

# 使用示例
if __name__ == "__main__":
    # 1. 生成模拟数据
    print("生成测试数据...")
    data = DataLoader.generate_synthetic_data(days=90, volatility=0.015, trend=0.00005)
    
    # 2. 运行回测
    config = BacktestConfig(
        symbol="BTCUSDT",
        base_sell_pct=2.5,
        base_buy_pct=2.9,
        max_layers=10,
        single_grid_amount=100,
        initial_balance=10000
    )
    
    backtester = AIGridBacktester(config)
    result = backtester.run(data)
    
    # 3. 绘制图表
    try:
        plot_results(result, save_path="backtest_result.png")
    except Exception as e:
        print(f"绘图失败: {e}")