"""
数据持久化模块
支持SQLite/PostgreSQL/Redis
"""
import sqlite3
import json
import logging
from typing import List, Dict, Optional
from datetime import datetime
from dataclasses import dataclass, asdict
from contextlib import contextmanager
import asyncio
import aiosqlite

logger = logging.getLogger(__name__)


@dataclass
class TradeRecord:
    """交易记录"""
    id: Optional[int] = None
    strategy_id: str = ""
    symbol: str = ""
    side: str = ""  # BUY/SELL
    price: float = 0.0
    quantity: float = 0.0
    layer: int = 0
    pnl: float = 0.0
    fee: float = 0.0
    timestamp: datetime = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now()


@dataclass
class StrategyLog:
    """策略日志"""
    id: Optional[int] = None
    strategy_id: str = ""
    level: str = "INFO"
    message: str = ""
    timestamp: datetime = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now()


class DatabaseManager:
    """
    数据库管理器
    管理交易记录、策略日志、状态快照
    """
    
    def __init__(self, db_path: str = "data/trading.db"):
        self.db_path = db_path
        self._init_db()
    
    def _init_db(self):
        """初始化数据库表"""
        import os
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # 交易记录表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    strategy_id TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    side TEXT NOT NULL,
                    price REAL NOT NULL,
                    quantity REAL NOT NULL,
                    layer INTEGER DEFAULT 0,
                    pnl REAL DEFAULT 0,
                    fee REAL DEFAULT 0,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # 策略日志表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS strategy_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    strategy_id TEXT NOT NULL,
                    level TEXT NOT NULL,
                    message TEXT NOT NULL,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # 状态快照表
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS state_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    strategy_id TEXT NOT NULL,
                    snapshot_type TEXT NOT NULL,
                    data TEXT NOT NULL,
                    timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # 创建索引
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_trades_strategy ON trades(strategy_id)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_trades_timestamp ON trades(timestamp)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_logs_strategy ON strategy_logs(strategy_id)")
            
            conn.commit()
            logger.info("数据库初始化完成")
    
    @contextmanager
    def get_connection(self):
        """获取数据库连接"""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()
    
    # ========== 交易记录操作 ==========
    
    def save_trade(self, trade: TradeRecord) -> int:
        """保存交易记录"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO trades 
                (strategy_id, symbol, side, price, quantity, layer, pnl, fee, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                trade.strategy_id, trade.symbol, trade.side,
                trade.price, trade.quantity, trade.layer,
                trade.pnl, trade.fee, trade.timestamp
            ))
            conn.commit()
            return cursor.lastrowid
    
    def get_trades(self, strategy_id: str = None, 
                   start_time: datetime = None, 
                   end_time: datetime = None,
                   limit: int = 1000) -> List[TradeRecord]:
        """查询交易记录"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            query = "SELECT * FROM trades WHERE 1=1"
            params = []
            
            if strategy_id:
                query += " AND strategy_id = ?"
                params.append(strategy_id)
            
            if start_time:
                query += " AND timestamp >= ?"
                params.append(start_time)
            
            if end_time:
                query += " AND timestamp <= ?"
                params.append(end_time)
            
            query += " ORDER BY timestamp DESC LIMIT ?"
            params.append(limit)
            
            cursor.execute(query, params)
            rows = cursor.fetchall()
            
            return [TradeRecord(
                id=row['id'],
                strategy_id=row['strategy_id'],
                symbol=row['symbol'],
                side=row['side'],
                price=row['price'],
                quantity=row['quantity'],
                layer=row['layer'],
                pnl=row['pnl'],
                fee=row['fee'],
                timestamp=datetime.fromisoformat(row['timestamp'])
            ) for row in rows]
    
    def get_trade_stats(self, strategy_id: str = None) -> Dict:
        """获取交易统计"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            query = """
                SELECT 
                    COUNT(*) as total_trades,
                    SUM(CASE WHEN side = 'SELL' THEN 1 ELSE 0 END) as sell_count,
                    SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) as win_count,
                    SUM(CASE WHEN pnl < 0 THEN 1 ELSE 0 END) as loss_count,
                    SUM(pnl) as total_pnl,
                    AVG(pnl) as avg_pnl,
                    MAX(pnl) as max_profit,
                    MIN(pnl) as max_loss
                FROM trades
                WHERE 1=1
            """
            params = []
            
            if strategy_id:
                query += " AND strategy_id = ?"
                params.append(strategy_id)
            
            cursor.execute(query, params)
            row = cursor.fetchone()
            
            total = row['total_trades'] or 0
            win_rate = (row['win_count'] / total * 100) if total > 0 else 0
            
            return {
                'total_trades': total,
                'sell_count': row['sell_count'] or 0,
                'win_count': row['win_count'] or 0,
                'loss_count': row['loss_count'] or 0,
                'win_rate': win_rate,
                'total_pnl': row['total_pnl'] or 0,
                'avg_pnl': row['avg_pnl'] or 0,
                'max_profit': row['max_profit'] or 0,
                'max_loss': row['max_loss'] or 0
            }
    
    # ========== 日志操作 ==========
    
    def save_log(self, log: StrategyLog) -> int:
        """保存策略日志"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO strategy_logs (strategy_id, level, message, timestamp)
                VALUES (?, ?, ?, ?)
            """, (log.strategy_id, log.level, log.message, log.timestamp))
            conn.commit()
            return cursor.lastrowid
    
    def get_logs(self, strategy_id: str = None, 
                 level: str = None,
                 limit: int = 100) -> List[StrategyLog]:
        """查询日志"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            query = "SELECT * FROM strategy_logs WHERE 1=1"
            params = []
            
            if strategy_id:
                query += " AND strategy_id = ?"
                params.append(strategy_id)
            
            if level:
                query += " AND level = ?"
                params.append(level)
            
            query += " ORDER BY timestamp DESC LIMIT ?"
            params.append(limit)
            
            cursor.execute(query, params)
            rows = cursor.fetchall()
            
            return [StrategyLog(
                id=row['id'],
                strategy_id=row['strategy_id'],
                level=row['level'],
                message=row['message'],
                timestamp=datetime.fromisoformat(row['timestamp'])
            ) for row in rows]
    
    # ========== 状态快照 ==========
    
    def save_snapshot(self, strategy_id: str, snapshot_type: str, data: Dict):
        """保存状态快照"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO state_snapshots (strategy_id, snapshot_type, data)
                VALUES (?, ?, ?)
            """, (strategy_id, snapshot_type, json.dumps(data)))
            conn.commit()
    
    def get_latest_snapshot(self, strategy_id: str, snapshot_type: str) -> Optional[Dict]:
        """获取最新快照"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT data FROM state_snapshots
                WHERE strategy_id = ? AND snapshot_type = ?
                ORDER BY timestamp DESC LIMIT 1
            """, (strategy_id, snapshot_type))
            
            row = cursor.fetchone()
            if row:
                return json.loads(row['data'])
            return None
    
    # ========== 数据清理 ==========
    
    def cleanup_old_data(self, days: int = 30):
        """清理旧数据"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            
            # 清理旧日志
            cursor.execute("""
                DELETE FROM strategy_logs
                WHERE timestamp < datetime('now', '-{} days')
            """.format(days))
            
            # 清理旧快照
            cursor.execute("""
                DELETE FROM state_snapshots
                WHERE timestamp < datetime('now', '-{} days')
            """.format(days))
            
            conn.commit()
            logger.info(f"已清理 {days} 天前的旧数据")


class DataExporter:
    """数据导出器"""
    
    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager
    
    def export_to_csv(self, filepath: str, strategy_id: str = None):
        """导出交易记录到CSV"""
        import pandas as pd
        
        trades = self.db.get_trades(strategy_id=strategy_id, limit=100000)
        
        if not trades:
            logger.warning("没有数据可导出")
            return
        
        df = pd.DataFrame([asdict(t) for t in trades])
        df.to_csv(filepath, index=False, encoding='utf-8-sig')
        logger.info(f"数据已导出到: {filepath}")
    
    def export_to_json(self, filepath: str, strategy_id: str = None):
        """导出所有数据到JSON"""
        data = {
            'trades': [asdict(t) for t in self.db.get_trades(strategy_id=strategy_id, limit=100000)],
            'logs': [asdict(l) for l in self.db.get_logs(strategy_id=strategy_id, limit=10000)],
            'stats': self.db.get_trade_stats(strategy_id=strategy_id)
        }
        
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2, default=str)
        
        logger.info(f"数据已导出到: {filepath}")


# 异步版本（用于高性能场景）
class AsyncDatabaseManager:
    """异步数据库管理器"""
    
    def __init__(self, db_path: str = "data/trading.db"):
        self.db_path = db_path
    
    async def save_trade(self, trade: TradeRecord):
        """异步保存交易"""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("""
                INSERT INTO trades 
                (strategy_id, symbol, side, price, quantity, layer, pnl, fee, timestamp)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                trade.strategy_id, trade.symbol, trade.side,
                trade.price, trade.quantity, trade.layer,
                trade.pnl, trade.fee, trade.timestamp
            ))
            await db.commit()


# 使用示例
if __name__ == "__main__":
    # 初始化
    db = DatabaseManager()
    
    # 保存交易记录
    trade = TradeRecord(
        strategy_id="btc_grid_001",
        symbol="BTCUSDT",
        side="SELL",
        price=50000.0,
        quantity=0.001,
        layer=2,
        pnl=5.5,
        fee=0.05
    )
    trade_id = db.save_trade(trade)
    print(f"交易已保存，ID: {trade_id}")
    
    # 查询统计
    stats = db.get_trade_stats(strategy_id="btc_grid_001")
    print(f"交易统计: {stats}")
    
    # 导出数据
    exporter = DataExporter(db)
    exporter.export_to_csv("trades.csv")