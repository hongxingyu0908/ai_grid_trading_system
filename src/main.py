"""
AI网格交易系统 - 主程序入口
部署即可运行
"""
import asyncio
import yaml
import os
import sys
import signal
import logging
from pathlib import Path

# 添加项目路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.strategies.ai_grid_strategy import AIGridStrategy
from src.exchanges.binance_client import BinanceClient, BinanceFuturesClient
from src.exchanges.websocket_client import BinanceWebSocket, UserDataStream
from src.dashboard.web_dashboard import WebDashboard

# 配置日志
def setup_logging(config: dict):
    """配置日志系统"""
    log_config = config.get('logging', {})
    level = getattr(logging, log_config.get('level', 'INFO'))
    
    # 创建日志目录
    log_file = project_root / log_config.get('file', 'logs/trading.log')
    log_file.parent.mkdir(exist_ok=True)
    
    # 配置格式
    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    # 文件处理器
    from logging.handlers import RotatingFileHandler
    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=100*1024*1024,  # 100MB
        backupCount=log_config.get('backup_count', 10),
        encoding='utf-8'
    )
    file_handler.setFormatter(formatter)
    
    # 控制台处理器
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    
    # 根日志配置
    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)
    
    return root_logger


class TradingSystem:
    """交易系统主控"""
    
    def __init__(self, config_path: str = "config/config.yaml"):
        self.config = self._load_config(config_path)
        self.logger = setup_logging(self.config)
        self.strategy = None
        self.exchange = None
        self.ws_client = None
        self.user_stream = None
        self.dashboard = None
        self.running = False
        
    def _load_config(self, path: str) -> dict:
        """加载配置文件"""
        config_file = project_root / path
        
        if not config_file.exists():
            raise FileNotFoundError(f"配置文件不存在: {config_file}")
        
        with open(config_file, 'r', encoding='utf-8') as f:
            return yaml.safe_load(f)
    
    async def initialize(self):
        """初始化系统"""
        self.logger.info("=" * 60)
        self.logger.info("AI网格交易系统启动中...")
        self.logger.info("=" * 60)
        
        # 获取API密钥（优先环境变量）
        exchange_config = self.config['exchange']
        api_key = os.getenv('BINANCE_API_KEY', exchange_config.get('api_key', ''))
        api_secret = os.getenv('BINANCE_API_SECRET', exchange_config.get('api_secret', ''))
        testnet = exchange_config.get('testnet', True)
        
        if not api_key or not api_secret:
            self.logger.error("错误: 未设置API密钥！请设置环境变量 BINANCE_API_KEY 和 BINANCE_API_SECRET")
            sys.exit(1)
        
        # 初始化交易所客户端
        if exchange_config['name'] == 'binance':
            self.exchange = BinanceClient(api_key, api_secret, testnet)
        elif exchange_config['name'] == 'binance_futures':
            self.exchange = BinanceFuturesClient(api_key, api_secret, testnet)
        else:
            raise ValueError(f"不支持的交易所: {exchange_config['name']}")
        
        await self.exchange.__aenter__()
        
        # 测试连接
        try:
            account = await self.exchange.get_account()
            self.logger.info(f"交易所连接成功，账户状态正常")
        except Exception as e:
            self.logger.error(f"交易所连接失败: {e}")
            raise
        
        # 初始化策略（使用第一个交易对）
        symbol_config = self.config['symbols'][0]
        strategy_config = {
            **self.config['ai_grid'],
            **self.config['ai_analysis'],
            'symbol': symbol_config['symbol']
        }
        
        self.strategy = AIGridStrategy(strategy_config, self.exchange)
        
        # 初始化WebSocket
        symbol = symbol_config['symbol']
        self.ws_client = BinanceWebSocket(testnet=testnet)
        await self.ws_client.connect(symbol)
        
        # 注册回调
        self.ws_client.on_trade(self._on_trade_update)
        
        # 初始化用户数据流
        self.user_stream = UserDataStream(api_key, api_secret, testnet)
        self.user_stream.on_order_update = self._on_order_update
        await self.user_stream.start()
        
        # 初始化Web仪表盘
        if self.config.get('monitoring', {}).get('enable_web_dashboard', True):
            port = self.config.get('monitoring', {}).get('dashboard_port', 8080)
            self.dashboard = WebDashboard(port)
            await self.dashboard.start()
        
        self.logger.info("系统初始化完成")
    
    async def _on_trade_update(self, data: dict):
        """处理成交数据更新"""
        pass
    
    async def _on_order_update(self, data: dict):
        """处理订单更新"""
        order_status = data.get('X')
        
        if order_status == 'FILLED':
            await self.strategy.on_order_filled({
                'orderId': data.get('i'),
                'side': data.get('S'),
                'price': data.get('L'),
                'executedQty': data.get('l'),
                'symbol': data.get('s')
            })
    
    async def run(self):
        """运行系统"""
        self.running = True
        
        # 设置信号处理
        for sig in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_event_loop().add_signal_handler(sig, self._signal_handler)
        
        try:
            # 启动策略
            await self.strategy.start()
        except Exception as e:
            self.logger.error(f"系统运行异常: {e}")
            raise
        finally:
            await self.shutdown()
    
    def _signal_handler(self):
        """信号处理"""
        self.logger.info("收到停止信号，正在关闭系统...")
        self.running = False
        asyncio.create_task(self.shutdown())
    
    async def shutdown(self):
        """关闭系统"""
        self.logger.info("正在关闭系统...")
        
        if self.strategy:
            await self.strategy.stop()
        
        if self.ws_client:
            await self.ws_client.close()
        
        if self.user_stream:
            await self.user_stream.close()
        
        if self.dashboard:
            await self.dashboard.stop()
        
        if self.exchange:
            await self.exchange.__aexit__(None, None, None)
        
        self.logger.info("系统已安全关闭")


async def main():
    """主函数"""
    config_path = sys.argv[1] if len(sys.argv) > 1 else "config/config.yaml"
    
    system = TradingSystem(config_path)
    
    try:
        await system.initialize()
        await system.run()
    except Exception as e:
        logging.error(f"系统异常退出: {e}")
        sys.exit(1)


if __name__ == "__main__":
    if sys.platform == 'win32':
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    
    asyncio.run(main())