#!/usr/bin/env python3
"""
AI网格交易系统 - CLI命令行工具
管理策略、查看状态、执行回测
"""
import argparse
import asyncio
import sys
from pathlib import Path

project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

from src.backtest.advanced_backtest import AIGridBacktester, BacktestConfig, DataLoader
from src.utils.data_persistence import DatabaseManager, DataExporter


class TradingCLI:
    """命令行接口"""
    
    def __init__(self):
        self.db = DatabaseManager()
        self.parser = self._create_parser()
    
    def _create_parser(self):
        """创建命令解析器"""
        parser = argparse.ArgumentParser(
            description='AI网格交易系统 CLI',
            formatter_class=argparse.RawDescriptionHelpFormatter,
            epilog="""
使用示例:
  # 运行回测
  python cli.py backtest --symbol BTCUSDT --days 90
  
  # 查看交易统计
  python cli.py stats --strategy btc_grid
  
  # 导出数据
  python cli.py export --format csv --output trades.csv
  
  # 启动交易
  python cli.py start --config config/config.yaml
            """
        )
        
        subparsers = parser.add_subparsers(dest='command', help='可用命令')
        
        # 回测命令
        backtest_parser = subparsers.add_parser('backtest', help='运行回测')
        backtest_parser.add_argument('--symbol', default='BTCUSDT', help='交易对')
        backtest_parser.add_argument('--days', type=int, default=90, help='回测天数')
        backtest_parser.add_argument('--sell-pct', type=float, default=2.5, help='卖单间距')
        backtest_parser.add_argument('--buy-pct', type=float, default=2.9, help='买单间距')
        backtest_parser.add_argument('--investment', type=float, default=10000, help='初始资金')
        backtest_parser.add_argument('--plot', action='store_true', help='生成图表')
        
        # 统计命令
        stats_parser = subparsers.add_parser('stats', help='查看交易统计')
        stats_parser.add_argument('--strategy', help='策略ID')
        stats_parser.add_argument('--days', type=int, default=30, help='统计天数')
        
        # 导出命令
        export_parser = subparsers.add_parser('export', help='导出数据')
        export_parser.add_argument('--format', choices=['csv', 'json'], default='csv', help='导出格式')
        export_parser.add_argument('--output', required=True, help='输出文件路径')
        export_parser.add_argument('--strategy', help='策略ID（可选）')
        
        # 启动命令
        start_parser = subparsers.add_parser('start', help='启动交易系统')
        start_parser.add_argument('--config', default='config/config.yaml', help='配置文件路径')
        
        # 日志命令
        logs_parser = subparsers.add_parser('logs', help='查看策略日志')
        logs_parser.add_argument('--strategy', help='策略ID')
        logs_parser.add_argument('--level', choices=['INFO', 'WARNING', 'ERROR'], help='日志级别')
        logs_parser.add_argument('--tail', type=int, default=50, help='显示条数')
        
        # 优化命令
        optimize_parser = subparsers.add_parser('optimize', help='参数优化')
        optimize_parser.add_argument('--symbol', default='BTCUSDT', help='交易对')
        optimize_parser.add_argument('--days', type=int, default=90, help='回测天数')
        optimize_parser.add_argument('--top', type=int, default=5, help='显示前N个结果')
        
        return parser
    
    async def run(self):
        """运行命令"""
        args = self.parser.parse_args()
        
        if not args.command:
            self.parser.print_help()
            return
        
        if args.command == 'backtest':
            await self.cmd_backtest(args)
        elif args.command == 'stats':
            self.cmd_stats(args)
        elif args.command == 'export':
            self.cmd_export(args)
        elif args.command == 'start':
            await self.cmd_start(args)
        elif args.command == 'logs':
            self.cmd_logs(args)
        elif args.command == 'optimize':
            await self.cmd_optimize(args)
    
    async def cmd_backtest(self, args):
        """回测命令"""
        print(f"\n运行回测: {args.symbol}")
        print(f"参数: 卖单{args.sell_pct}% / 买单{args.buy_pct}%")
        print("-" * 60)
        
        # 生成数据
        data = DataLoader.generate_synthetic_data(
            days=args.days,
            volatility=0.015,
            trend=0.00005
        )
        
        # 配置
        config = BacktestConfig(
            symbol=args.symbol,
            base_sell_pct=args.sell_pct,
            base_buy_pct=args.buy_pct,
            initial_balance=args.investment
        )
        
        # 运行回测
        backtester = AIGridBacktester(config)
        result = backtester.run(data)
        
        # 生成图表
        if args.plot:
            try:
                from src.backtest.advanced_backtest import plot_results
                plot_results(result, save_path=f"backtest_{args.symbol}.png")
            except Exception as e:
                print(f"图表生成失败: {e}")
    
    def cmd_stats(self, args):
        """统计命令"""
        print(f"\n{'='*60}")
        print("交易统计")
        print(f"{'='*60}")
        
        stats = self.db.get_trade_stats(strategy_id=args.strategy)
        
        if stats['total_trades'] == 0:
            print("暂无交易记录")
            return
        
        print(f"策略: {args.strategy or '全部'}")
        print(f"统计周期: 最近{args.days}天")
        print("-" * 60)
        print(f"总交易次数: {stats['total_trades']}")
        print(f"卖出次数: {stats['sell_count']}")
        print(f"盈利次数: {stats['win_count']}")
        print(f"亏损次数: {stats['loss_count']}")
        print(f"胜率: {stats['win_rate']:.2f}%")
        print(f"总盈亏: {stats['total_pnl']:+.2f} USDT")
        print(f"平均盈亏: {stats['avg_pnl']:+.2f} USDT")
        print(f"最大盈利: {stats['max_profit']:+.2f} USDT")
        print(f"最大亏损: {stats['max_loss']:+.2f} USDT")
        print(f"{'='*60}\n")
    
    def cmd_export(self, args):
        """导出命令"""
        exporter = DataExporter(self.db)
        
        if args.format == 'csv':
            exporter.export_to_csv(args.output, strategy_id=args.strategy)
        else:
            exporter.export_to_json(args.output, strategy_id=args.strategy)
        
        print(f"数据已导出到: {args.output}")
    
    async def cmd_start(self, args):
        """启动命令"""
        from src.main import TradingSystem
        
        print("启动AI网格交易系统...")
        print("按 Ctrl+C 停止")
        print("-" * 60)
        
        system = TradingSystem(args.config)
        await system.initialize()
        await system.run()
    
    def cmd_logs(self, args):
        """日志命令"""
        logs = self.db.get_logs(
            strategy_id=args.strategy,
            level=args.level,
            limit=args.tail
        )
        
        if not logs:
            print("暂无日志")
            return
        
        print(f"\n{'='*60}")
        print(f"策略日志 (最近{len(logs)}条)")
        print(f"{'='*60}\n")
        
        for log in reversed(logs):
            print(f"[{log.level}] {log.timestamp.strftime('%Y-%m-%d %H:%M:%S')} - {log.message}")
        
        print()
    
    async def cmd_optimize(self, args):
        """优化命令"""
        print(f"\n开始参数优化: {args.symbol}")
        print("-" * 60)
        
        # 生成数据
        data = DataLoader.generate_synthetic_data(days=args.days)
        
        # 参数网格
        from src.backtest.advanced_backtest import ParameterOptimizer
        optimizer = ParameterOptimizer(data)
        
        results = optimizer.optimize(top_n=args.top)
        
        print(f"\n最优参数组合已找到，建议在实际交易前进行充分测试！")


def main():
    """入口"""
    cli = TradingCLI()
    asyncio.run(cli.run())


if __name__ == "__main__":
    main()