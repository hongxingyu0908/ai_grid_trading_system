"""
通知告警系统
支持钉钉、飞书、Telegram、邮件
"""
import asyncio
import aiohttp
import logging
from typing import List, Dict
from dataclasses import dataclass
from datetime import datetime
import json

logger = logging.getLogger(__name__)


@dataclass
class AlertMessage:
    """告警消息"""
    level: str  # info, warning, error, critical
    title: str
    content: str
    timestamp: datetime = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now()


class NotificationChannel:
    """通知渠道基类"""
    
    async def send(self, message: AlertMessage):
        """发送消息"""
        raise NotImplementedError


class DingTalkNotifier(NotificationChannel):
    """钉钉通知"""
    
    def __init__(self, webhook_url: str, secret: str = None):
        self.webhook_url = webhook_url
        self.secret = secret
        
    async def send(self, message: AlertMessage):
        """发送钉钉消息"""
        color_map = {
            'info': '#1E90FF',
            'warning': '#FFA500',
            'error': '#FF4500',
            'critical': '#DC143C'
        }
        
        payload = {
            "msgtype": "markdown",
            "markdown": {
                "title": message.title,
                "text": f"""### {message.title}
**级别:** <font color=\"{color_map.get(message.level, '#000000')}\">{message.level.upper()}</font>
**时间:** {message.timestamp.strftime('%Y-%m-%d %H:%M:%S')}

---

{message.content}
"""
            }
        }
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.webhook_url,
                    json=payload,
                    headers={'Content-Type': 'application/json'}
                ) as response:
                    if response.status == 200:
                        result = await response.json()
                        if result.get('errcode') == 0:
                            logger.debug("钉钉通知发送成功")
                        else:
                            logger.error(f"钉钉通知失败: {result}")
                    else:
                        logger.error(f"钉钉通知HTTP错误: {response.status}")
        except Exception as e:
            logger.error(f"钉钉通知异常: {e}")


class FeishuNotifier(NotificationChannel):
    """飞书通知"""
    
    def __init__(self, webhook_url: str):
        self.webhook_url = webhook_url
    
    async def send(self, message: AlertMessage):
        """发送飞书消息"""
        color_map = {
            'info': 'blue',
            'warning': 'orange',
            'error': 'red',
            'critical': 'red'
        }
        
        payload = {
            "msg_type": "interactive",
            "card": {
                "config": {"wide_screen_mode": True},
                "header": {
                    "title": {
                        "tag": "plain_text",
                        "content": message.title
                    },
                    "template": color_map.get(message.level, 'blue')
                },
                "elements": [
                    {
                        "tag": "div",
                        "text": {
                            "tag": "lark_md",
                            "content": f"**级别:** {message.level.upper()}\n**时间:** {message.timestamp.strftime('%Y-%m-%d %H:%M:%S')}\n\n{message.content}"
                        }
                    }
                ]
            }
        }
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.webhook_url,
                    json=payload,
                    headers={'Content-Type': 'application/json'}
                ) as response:
                    if response.status == 200:
                        logger.debug("飞书通知发送成功")
                    else:
                        logger.error(f"飞书通知HTTP错误: {response.status}")
        except Exception as e:
            logger.error(f"飞书通知异常: {e}")


class TelegramNotifier(NotificationChannel):
    """Telegram通知"""
    
    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.api_url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    
    async def send(self, message: AlertMessage):
        """发送Telegram消息"""
        emoji_map = {
            'info': 'ℹ️',
            'warning': '⚠️',
            'error': '❌',
            'critical': '🚨'
        }
        
        text = f"""{emoji_map.get(message.level, 'ℹ️')} *{message.title}*

*级别:* {message.level.upper()}
*时间:* {message.timestamp.strftime('%Y-%m-%d %H:%M:%S')}

{message.content}
"""
        
        payload = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": "Markdown",
            "disable_notification": message.level == 'info'
        }
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(self.api_url, json=payload) as response:
                    if response.status == 200:
                        logger.debug("Telegram通知发送成功")
                    else:
                        logger.error(f"Telegram通知失败: {response.status}")
        except Exception as e:
            logger.error(f"Telegram通知异常: {e}")


class AlertManager:
    """
    告警管理器
    统一管理所有通知渠道
    """
    
    def __init__(self):
        self.channels: List[NotificationChannel] = []
        self.min_level = 'info'  # 最小通知级别
        self.level_priority = {
            'info': 0,
            'warning': 1,
            'error': 2,
            'critical': 3
        }
        
    def add_channel(self, channel: NotificationChannel):
        """添加通知渠道"""
        self.channels.append(channel)
        logger.info(f"添加通知渠道: {channel.__class__.__name__}")
    
    def set_min_level(self, level: str):
        """设置最小通知级别"""
        self.min_level = level
    
    async def send(self, level: str, title: str, content: str):
        """
        发送告警
        
        Args:
            level: 级别 (info, warning, error, critical)
            title: 标题
            content: 内容
        """
        # 检查级别
        if self.level_priority.get(level, 0) < self.level_priority.get(self.min_level, 0):
            return
        
        message = AlertMessage(level=level, title=title, content=content)
        
        # 发送到所有渠道
        tasks = [channel.send(message) for channel in self.channels]
        await asyncio.gather(*tasks, return_exceptions=True)
    
    # 便捷方法
    async def info(self, title: str, content: str):
        await self.send('info', title, content)
    
    async def warning(self, title: str, content: str):
        await self.send('warning', title, content)
    
    async def error(self, title: str, content: str):
        await self.send('error', title, content)
    
    async def critical(self, title: str, content: str):
        await self.send('critical', title, content)


# 集成到策略的告警装饰器
def alert_on_error(alert_manager: AlertManager, title: str = "策略异常"):
    """异常告警装饰器"""
    def decorator(func):
        async def wrapper(*args, **kwargs):
            try:
                return await func(*args, **kwargs)
            except Exception as e:
                await alert_manager.error(
                    title,
                    f"函数 {func.__name__} 执行失败:\n```{str(e)}```"
                )
                raise
        return wrapper
    return decorator


# 使用示例
async def main():
    """测试通知系统"""
    import os
    
    alert_manager = AlertManager()
    
    # 配置钉钉（可选）
    ding_webhook = os.getenv('DINGTALK_WEBHOOK')
    if ding_webhook:
        alert_manager.add_channel(DingTalkNotifier(ding_webhook))
    
    # 配置Telegram（可选）
    tg_token = os.getenv('TELEGRAM_BOT_TOKEN')
    tg_chat = os.getenv('TELEGRAM_CHAT_ID')
    if tg_token and tg_chat:
        alert_manager.add_channel(TelegramNotifier(tg_token, tg_chat))
    
    # 发送测试消息
    await alert_manager.info(
        "AI网格交易系统启动",
        "系统已成功启动，开始监控市场..."
    )
    
    await alert_manager.warning(
        "层级风险提醒",
        "当前层级达到3层，已自动放大网格间距"
    )
    
    await alert_manager.error(
        "订单异常",
        "买单下单失败，请检查账户余额"
    )


if __name__ == "__main__":
    asyncio.run(main())