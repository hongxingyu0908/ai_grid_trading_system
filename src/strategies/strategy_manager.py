"""
策略管理器
支持多交易对、多策略同时运行
"""
import asyncio
import logging
from typing import Dict, List
from dataclasses import dataclass
from datetime import datetime

logger = logging.getLogger(__name__)


@dataclass
class StrategyInstance:
    """策略实例"""
    id: str
    symbol: str
    strategy_type: str
    config: Dict
    status: str = "stopped"  # running, stopped, error
    created_at: datetime = None
    
    def __post_init__(self):
        if self.created_at is None:
            self.created_at = datetime.now()


class StrategyManager:
    """
    策略管理器
    管理多个策略实例的生命周期
    """
    
    def __init__(self, exchange_client):
        self.exchange = exchange_client
        self.strategies: Dict[str, StrategyInstance] = {}
        self.running_tasks: Dict[str, asyncio.Task] = {}
        self.logger = logging.getLogger(self.__class__.__name__)
        
    async def create_strategy(self, strategy_id: str, symbol: str, 
                             strategy_type: str = "ai_grid", 
                             config: Dict = None) -> StrategyInstance:
        """
        创建新策略实例
        
        Args:
            strategy_id: 策略唯一标识
            symbol: 交易对，如 BTCUSDT
            strategy_type: 策略类型，默认 ai_grid
            config: 策略配置
        """
        if strategy_id in self.strategies:
            raise ValueError(f"策略 {strategy_id} 已存在")
        
        instance = StrategyInstance(
            id=strategy_id,
            symbol=symbol,
            strategy_type=strategy_type,
            config=config or {}
        )
        
        self.strategies[strategy_id] = instance
        self.logger.info(f"创建策略实例: {strategy_id} ({symbol})")
        
        return instance
    
    async def start_strategy(self, strategy_id: str):
        """启动策略"""
        if strategy_id not in self.strategies:
            raise ValueError(f"策略 {strategy_id} 不存在")
        
        instance = self.strategies[strategy_id]
        
        if instance.status == "running":
            self.logger.warning(f"策略 {strategy_id} 已在运行中")
            return
        
        # 根据类型创建策略对象
        if instance.strategy_type == "ai_grid":
            from src.strategies.ai_grid_strategy import AIGridStrategy
            strategy = AIGridStrategy(instance.config, self.exchange)
        else:
            raise ValueError(f"不支持的策略类型: {instance.strategy_type}")
        
        # 启动策略任务
        task = asyncio.create_task(
            self._run_strategy_wrapper(strategy_id, strategy),
            name=f"strategy_{strategy_id}"
        )
        
        self.running_tasks[strategy_id] = task
        instance.status = "running"
        
        self.logger.info(f"策略 {strategy_id} 已启动")
    
    async def _run_strategy_wrapper(self, strategy_id: str, strategy):
        """包装策略运行，处理异常"""
        try:
            await strategy.start()
        except asyncio.CancelledError:
            self.logger.info(f"策略 {strategy_id} 已取消")
        except Exception as e:
            self.logger.error(f"策略 {strategy_id} 异常: {e}")
            self.strategies[strategy_id].status = "error"
        finally:
            await strategy.stop()
    
    async def stop_strategy(self, strategy_id: str):
        """停止策略"""
        if strategy_id not in self.strategies:
            raise ValueError(f"策略 {strategy_id} 不存在")
        
        instance = self.strategies[strategy_id]
        
        if instance.status != "running":
            self.logger.warning(f"策略 {strategy_id} 未在运行")
            return
        
        # 取消任务
        if strategy_id in self.running_tasks:
            task = self.running_tasks[strategy_id]
            task.cancel()
            
            try:
                await task
            except asyncio.CancelledError:
                pass
            
            del self.running_tasks[strategy_id]
        
        instance.status = "stopped"
        self.logger.info(f"策略 {strategy_id} 已停止")
    
    async def stop_all(self):
        """停止所有策略"""
        self.logger.info("停止所有策略...")
        
        tasks = []
        for strategy_id in list(self.running_tasks.keys()):
            tasks.append(self.stop_strategy(strategy_id))
        
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        
        self.logger.info("所有策略已停止")
    
    def get_strategy_status(self, strategy_id: str = None) -> Dict:
        """获取策略状态"""
        if strategy_id:
            if strategy_id not in self.strategies:
                return {}
            instance = self.strategies[strategy_id]
            return {
                'id': instance.id,
                'symbol': instance.symbol,
                'type': instance.strategy_type,
                'status': instance.status,
                'created_at': instance.created_at.isoformat()
            }
        else:
            return {
                sid: {
                    'id': s.id,
                    'symbol': s.symbol,
                    'type': s.strategy_type,
                    'status': s.status,
                    'created_at': s.created_at.isoformat()
                }
                for sid, s in self.strategies.items()
            }
    
    async def update_strategy_config(self, strategy_id: str, new_config: Dict):
        """动态更新策略配置"""
        if strategy_id not in self.strategies:
            raise ValueError(f"策略 {strategy_id} 不存在")
        
        instance = self.strategies[strategy_id]
        was_running = instance.status == "running"
        
        # 如果正在运行，先停止
        if was_running:
            await self.stop_strategy(strategy_id)
        
        # 更新配置
        instance.config.update(new_config)
        self.logger.info(f"策略 {strategy_id} 配置已更新")
        
        # 如果之前在运行，重新启动
        if was_running:
            await self.start_strategy(strategy_id)


# 使用示例
async def main():
    """示例：同时运行多个交易对的AI网格策略"""
    from src.exchanges.binance_client import BinanceClient
    import os
    
    # 初始化交易所
    api_key = os.getenv('BINANCE_API_KEY')
    api_secret = os.getenv('BINANCE_API_SECRET')
    
    async with BinanceClient(api_key, api_secret, testnet=True) as exchange:
        # 创建策略管理器
        manager = StrategyManager(exchange)
        
        # 配置多个交易对
        symbols_config = [
            {
                'id': 'btc_grid',
                'symbol': 'BTCUSDT',
                'config': {
                    'symbol': 'BTCUSDT',
                    'base_sell_pct': 2.5,
                    'base_buy_pct': 2.9,
                    'single_grid_amount': 100
                }
            },
            {
                'id': 'eth_grid',
                'symbol': 'ETHUSDT',
                'config': {
                    'symbol': 'ETHUSDT',
                    'base_sell_pct': 2.0,
                    'base_buy_pct': 2.5,
                    'single_grid_amount': 50
                }
            }
        ]
        
        # 创建并启动策略
        for cfg in symbols_config:
            await manager.create_strategy(
                cfg['id'],
                cfg['symbol'],
                config=cfg['config']
            )
            await manager.start_strategy(cfg['id'])
        
        # 运行一段时间
        await asyncio.sleep(60)
        
        # 查看状态
        status = manager.get_strategy_status()
        print(f"策略状态: {status}")
        
        # 停止所有策略
        await manager.stop_all()


if __name__ == "__main__":
    asyncio.run(main())