"""
Web 仪表盘
实时监控策略运行状态
"""
from aiohttp import web
import aiohttp_jinja2
import jinja2
import json
import asyncio
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


class WebDashboard:
    """Web 监控仪表盘"""
    
    def __init__(self, port: int = 8080):
        self.port = port
        self.app = web.Application()
        self.strategy_data = {
            'status': 'running',
            'symbol': '-',
            'direction': '-',
            'layer': 0,
            'sell_spacing': 0.0,
            'buy_spacing': 0.0,
            'total_profit': 0.0,
            'match_count': 0,
            'last_update': '-',
            'trades': [],
            'logs': []
        }
        self.setup_routes()
        
    def setup_routes(self):
        """设置路由"""
        self.app.router.add_get('/', self.index)
        self.app.router.add_get('/api/status', self.api_status)
        self.app.router.add_get('/api/trades', self.api_trades)
        self.app.router.add_get('/api/logs', self.api_logs)
        self.app.router.add_post('/api/control', self.api_control)
        self.app.router.add_get('/health', self.health_check)
        
    async def index(self, request):
        """主页"""
        html = """
<!DOCTYPE html>
<html>
<head>
    <title>AI网格交易系统 - 监控仪表盘</title>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: #0a0e27;
            color: #fff;
            line-height: 1.6;
        }
        .container { max-width: 1400px; margin: 0 auto; padding: 20px; }
        .header {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            padding: 30px;
            border-radius: 15px;
            margin-bottom: 30px;
        }
        .header h1 { font-size: 2.5em; margin-bottom: 10px; }
        .status-badge {
            display: inline-block;
            padding: 8px 20px;
            border-radius: 20px;
            font-weight: bold;
            background: #00d084;
            color: #000;
        }
        .grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
            gap: 20px;
            margin-bottom: 30px;
        }
        .card {
            background: rgba(255,255,255,0.05);
            border: 1px solid rgba(255,255,255,0.1);
            border-radius: 15px;
            padding: 25px;
        }
        .card h3 {
            color: #8892b0;
            font-size: 0.9em;
            text-transform: uppercase;
            margin-bottom: 15px;
        }
        .card .value { font-size: 2em; font-weight: bold; }
        .profit-positive { color: #00d084; }
        .profit-negative { color: #ff4757; }
        .logs-container {
            background: rgba(0,0,0,0.3);
            border-radius: 10px;
            padding: 20px;
            max-height: 400px;
            overflow-y: auto;
            font-family: monospace;
            font-size: 0.85em;
        }
        .btn {
            padding: 12px 30px;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            font-weight: bold;
            margin-top: 20px;
        }
        .btn-danger { background: #ff4757; color: white; }
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>AI网格交易系统</h1>
            <p>智能动态网格交易策略实时监控</p>
            <span class="status-badge">运行中</span>
        </div>
        
        <div class="grid">
            <div class="card">
                <h3>交易对</h3>
                <div class="value" id="symbol">-</div>
                <div id="direction">-</div>
            </div>
            
            <div class="card">
                <h3>当前层级</h3>
                <div class="value" id="layer">0</div>
            </div>
            
            <div class="card">
                <h3>网格间距</h3>
                <div class="value">
                    <span id="sell-spacing">0.0</span>% / <span id="buy-spacing">0.0</span>%
                </div>
            </div>
            
            <div class="card">
                <h3>已实现盈亏</h3>
                <div class="value profit-positive" id="total-profit">0.00 USDT</div>
                <div id="match-count">匹配次数: 0</div>
            </div>
        </div>
        
        <div class="card">
            <h3>策略日志</h3>
            <div class="logs-container" id="logs">
                <div>等待数据...</div>
            </div>
            <button class="btn btn-danger" onclick="alert('紧急停止功能')">紧急停止</button>
        </div>
        
        <div style="text-align: right; color: #8892b0; margin-top: 20px;">
            最后更新: <span id="last-update">-</span>
        </div>
    </div>
    
    <script>
        setInterval(async () => {
            try {
                const response = await fetch('/api/status');
                const data = await response.json();
                
                document.getElementById('symbol').textContent = data.symbol;
                document.getElementById('direction').textContent = data.direction;
                document.getElementById('layer').textContent = data.layer;
                document.getElementById('sell-spacing').textContent = data.sell_spacing.toFixed(2);
                document.getElementById('buy-spacing').textContent = data.buy_spacing.toFixed(2);
                document.getElementById('total-profit').textContent = data.total_profit.toFixed(2) + ' USDT';
                document.getElementById('match-count').textContent = '匹配次数: ' + data.match_count;
                document.getElementById('last-update').textContent = data.last_update;
            } catch (e) {
                console.error('获取数据失败:', e);
            }
        }, 1000);
    </script>
</body>
</html>
        """
        return web.Response(text=html, content_type='text/html')
    
    async def api_status(self, request):
        """API: 获取状态"""
        return web.json_response(self.strategy_data)
    
    async def api_trades(self, request):
        """API: 获取交易记录"""
        return web.json_response({'trades': self.strategy_data.get('trades', [])})
    
    async def api_logs(self, request):
        """API: 获取日志"""
        return web.json_response({'logs': self.strategy_data.get('logs', [])})
    
    async def api_control(self, request):
        """API: 控制策略"""
        data = await request.json()
        action = data.get('action')
        
        if action == 'stop':
            self.strategy_data['status'] = 'stopped'
            return web.json_response({'success': True, 'message': '策略已停止'})
        
        return web.json_response({'success': False, 'message': '未知操作'})
    
    async def health_check(self, request):
        """健康检查"""
        return web.json_response({
            'status': 'healthy',
            'timestamp': datetime.now().isoformat()
        })
    
    def update_data(self, data: dict):
        """更新策略数据"""
        self.strategy_data.update(data)
        self.strategy_data['last_update'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    
    def add_log(self, message: str):
        """添加日志"""
        if 'logs' not in self.strategy_data:
            self.strategy_data['logs'] = []
        
        self.strategy_data['logs'].insert(0, {
            'time': datetime.now().strftime('%H:%M:%S'),
            'message': message
        })
        
        self.strategy_data['logs'] = self.strategy_data['logs'][:50]
    
    async def start(self):
        """启动 Web 服务"""
        runner = web.AppRunner(self.app)
        await runner.setup()
        site = web.TCPSite(runner, '0.0.0.0', self.port)
        await site.start()
        logger.info(f"Web 仪表盘已启动: http://0.0.0.0:{self.port}")
        
    async def stop(self):
        """停止 Web 服务"""
        await self.app.shutdown()
        await self.app.cleanup()