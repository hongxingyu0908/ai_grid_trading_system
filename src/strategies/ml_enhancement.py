"""
机器学习增强模块
使用ML预测趋势，优化网格参数
"""
import numpy as np
import pandas as pd
from typing import List, Dict, Tuple
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)


@dataclass
class TrendPrediction:
    """趋势预测结果"""
    direction: str  # up, down, sideways
    confidence: float  # 0-1
    predicted_return: float
    volatility_forecast: float


class FeatureEngineer:
    """特征工程"""
    
    @staticmethod
    def extract_features(df: pd.DataFrame) -> pd.DataFrame:
        """提取技术指标特征"""
        features = pd.DataFrame(index=df.index)
        
        # 价格特征
        features['returns'] = df['close'].pct_change()
        features['log_returns'] = np.log(df['close'] / df['close'].shift(1))
        
        # 波动率特征
        features['volatility_5'] = features['returns'].rolling(5).std()
        features['volatility_20'] = features['returns'].rolling(20).std()
        features['volatility_ratio'] = features['volatility_5'] / features['volatility_20']
        
        # 趋势特征
        features['sma_ratio'] = df['close'].rolling(5).mean() / df['close'].rolling(20).mean()
        features['ema_diff'] = (df['close'].ewm(span=12).mean() - 
                               df['close'].ewm(span=26).mean()) / df['close']
        
        # 动量特征
        features['momentum_10'] = df['close'].pct_change(10)
        features['momentum_30'] = df['close'].pct_change(30)
        
        # RSI
        delta = df['close'].diff()
        gain = (delta.where(delta > 0, 0)).rolling(14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
        rs = gain / loss
        features['rsi'] = 100 - (100 / (1 + rs))
        
        # MACD
        ema12 = df['close'].ewm(span=12).mean()
        ema26 = df['close'].ewm(span=26).mean()
        features['macd'] = ema12 - ema26
        features['macd_signal'] = features['macd'].ewm(span=9).mean()
        
        # 成交量特征
        features['volume_sma'] = df['volume'] / df['volume'].rolling(20).mean()
        features['volume_change'] = df['volume'].pct_change()
        
        # 价格位置
        features['price_position'] = ((df['close'] - df['low'].rolling(20).min()) /
                                     (df['high'].rolling(20).max() - df['low'].rolling(20).min()))
        
        return features.dropna()


class TrendPredictor:
    """
    趋势预测器
    使用简单但有效的规则+统计方法预测趋势
    """
    
    def __init__(self):
        self.feature_engineer = FeatureEngineer()
        self.lookback_period = 50
        
    def predict(self, df: pd.DataFrame) -> TrendPrediction:
        """
        预测未来趋势
        
        Returns:
            TrendPrediction: 预测结果
        """
        if len(df) < self.lookback_period:
            return TrendPrediction('sideways', 0.5, 0.0, 0.02)
        
        # 提取特征
        features = self.feature_engineer.extract_features(df)
        
        if len(features) < 10:
            return TrendPrediction('sideways', 0.5, 0.0, 0.02)
        
        # 使用最近的数据
        recent = features.iloc[-10:]
        
        # 计算趋势得分（-1到1）
        trend_score = self._calculate_trend_score(recent)
        
        # 计算置信度
        confidence = self._calculate_confidence(recent)
        
        # 预测收益
        predicted_return = self._predict_return(recent)
        
        # 预测波动率
        vol_forecast = self._forecast_volatility(recent)
        
        # 确定方向
        if trend_score > 0.3:
            direction = 'up'
        elif trend_score < -0.3:
            direction = 'down'
        else:
            direction = 'sideways'
        
        return TrendPrediction(
            direction=direction,
            confidence=confidence,
            predicted_return=predicted_return,
            volatility_forecast=vol_forecast
        )
    
    def _calculate_trend_score(self, features: pd.DataFrame) -> float:
        """计算趋势得分"""
        scores = []
        
        # RSI趋势
        rsi_mean = features['rsi'].mean()
        if rsi_mean > 60:
            scores.append(0.3)
        elif rsi_mean < 40:
            scores.append(-0.3)
        
        # 移动平均趋势
        sma_ratio = features['sma_ratio'].mean()
        scores.append((sma_ratio - 1) * 2)  # 归一化
        
        # MACD趋势
        macd_mean = features['macd'].mean()
        if macd_mean > 0:
            scores.append(0.2)
        else:
            scores.append(-0.2)
        
        # 动量
        momentum = features['momentum_10'].mean()
        scores.append(np.clip(momentum * 10, -0.3, 0.3))
        
        return np.mean(scores)
    
    def _calculate_confidence(self, features: pd.DataFrame) -> float:
        """计算预测置信度"""
        # 基于特征一致性计算置信度
        volatility_consistency = 1 - features['volatility_ratio'].std()
        trend_consistency = abs(features['sma_ratio'].diff().mean())
        
        confidence = (volatility_consistency + trend_consistency) / 2
        return np.clip(confidence, 0.3, 0.95)
    
    def _predict_return(self, features: pd.DataFrame) -> float:
        """预测未来收益"""
        # 基于动量和趋势预测
        momentum_pred = features['momentum_10'].mean() * 0.5
        trend_pred = (features['sma_ratio'].mean() - 1) * 0.3
        
        return momentum_pred + trend_pred
    
    def _forecast_volatility(self, features: pd.DataFrame) -> float:
        """预测未来波动率"""
        # 使用GARCH-like简单估计
        recent_vol = features['volatility_5'].mean()
        long_vol = features['volatility_20'].mean()
        
        # 加权平均
        forecast = 0.7 * recent_vol + 0.3 * long_vol
        
        return forecast if not np.isnan(forecast) else 0.02


class DynamicGridOptimizer:
    """
    动态网格优化器
    根据ML预测动态调整网格参数
    """
    
    def __init__(self, predictor: TrendPredictor):
        self.predictor = predictor
        
    def optimize_grid_params(self, df: pd.DataFrame, 
                            base_config: Dict) -> Dict:
        """
        优化网格参数
        
        Args:
            df: 历史数据
            base_config: 基础配置
            
        Returns:
            优化后的配置
        """
        prediction = self.predictor.predict(df)
        
        optimized = base_config.copy()
        
        # 根据趋势方向调整
        if prediction.direction == 'up':
            # 看涨：买单间距小，卖单间距大
            optimized['base_buy_pct'] = base_config['base_buy_pct'] * 0.8
            optimized['base_sell_pct'] = base_config['base_sell_pct'] * 1.2
            optimized['direction_bias'] = 'bullish'
            
        elif prediction.direction == 'down':
            # 看跌：买单间距大，卖单间距小
            optimized['base_buy_pct'] = base_config['base_buy_pct'] * 1.2
            optimized['base_sell_pct'] = base_config['base_sell_pct'] * 0.8
            optimized['direction_bias'] = 'bearish'
            
        else:  # sideways
            # 震荡：对称间距
            optimized['base_buy_pct'] = base_config['base_buy_pct']
            optimized['base_sell_pct'] = base_config['base_sell_pct']
            optimized['direction_bias'] = 'neutral'
        
        # 根据波动率调整间距
        vol = prediction.volatility_forecast
        if vol > 0.03:  # 高波动
            optimized['base_buy_pct'] *= 1.3
            optimized['base_sell_pct'] *= 1.3
            optimized['max_layers'] = int(base_config.get('max_layers', 10) * 0.8)
        elif vol < 0.01:  # 低波动
            optimized['base_buy_pct'] *= 0.8
            optimized['base_sell_pct'] *= 0.8
            optimized['max_layers'] = int(base_config.get('max_layers', 10) * 1.2)
        
        # 根据置信度调整仓位
        confidence = prediction.confidence
        optimized['position_size'] = base_config.get('single_grid_amount', 10) * confidence
        
        logger.info(
            f"ML优化: 方向={prediction.direction}, "
            f"置信度={prediction.confidence:.2f}, "
            f"波动率={prediction.volatility_forecast:.4f}, "
            f"买间距={optimized['base_buy_pct']:.2f}%, "
            f"卖间距={optimized['base_sell_pct']:.2f}%"
        )
        
        return optimized


class RegimeDetector:
    """
    市场状态检测器
    检测当前市场状态（趋势/震荡/高波动）
    """
    
    def __init__(self):
        self.regime_history = []
        
    def detect(self, df: pd.DataFrame) -> str:
        """
        检测市场状态
        
        Returns:
            'trending', 'mean_reverting', 'high_volatility', 'low_volatility'
        """
        returns = df['close'].pct_change().dropna()
        
        if len(returns) < 20:
            return 'unknown'
        
        # 计算指标
        volatility = returns.std()
        adf_score = self._adf_test(returns)
        hurst = self._hurst_exponent(returns)
        
        # 判断状态
        if volatility > 0.05:
            regime = 'high_volatility'
        elif hurst > 0.6:
            regime = 'trending'
        elif hurst < 0.4:
            regime = 'mean_reverting'
        elif volatility < 0.01:
            regime = 'low_volatility'
        else:
            regime = 'normal'
        
        self.regime_history.append(regime)
        if len(self.regime_history) > 100:
            self.regime_history.pop(0)
        
        return regime
    
    def _adf_test(self, series: pd.Series) -> float:
        """ADF检验（简化版）"""
        # 返回均值回归强度（越大越均值回归）
        return abs(series.mean()) / (series.std() + 1e-10)
    
    def _hurst_exponent(self, series: pd.Series, max_lag: int = 20) -> float:
        """计算Hurst指数"""
        lags = range(2, min(max_lag, len(series)//4))
        tau = [np.std(np.subtract(series[lag:], series[:-lag])) for lag in lags]
        
        if len(tau) < 2:
            return 0.5
        
        poly = np.polyfit(np.log(lags), np.log(tau), 1)
        return poly[0]


# 使用示例
if __name__ == "__main__":
    # 生成测试数据
    np.random.seed(42)
    dates = pd.date_range('2024-01-01', periods=200, freq='H')
    prices = 50000 * np.exp(np.cumsum(np.random.normal(0.0001, 0.01, 200)))
    
    df = pd.DataFrame({
        'timestamp': dates,
        'open': prices,
        'high': prices * 1.002,
        'low': prices * 0.998,
        'close': prices,
        'volume': np.random.uniform(100, 1000, 200)
    })
    
    # 趋势预测
    predictor = TrendPredictor()
    prediction = predictor.predict(df)
    
    print(f"趋势预测: {prediction.direction}")
    print(f"置信度: {prediction.confidence:.2f}")
    print(f"预测收益: {prediction.predicted_return:.4f}")
    print(f"预测波动率: {prediction.volatility_forecast:.4f}")
    
    # 网格优化
    optimizer = DynamicGridOptimizer(predictor)
    base_config = {
        'base_buy_pct': 2.9,
        'base_sell_pct': 2.5,
        'max_layers': 10,
        'single_grid_amount': 100
    }
    
    optimized = optimizer.optimize_grid_params(df, base_config)
    print(f"\n优化后的参数: {optimized}")
    
    # 市场状态检测
    detector = RegimeDetector()
    regime = detector.detect(df)
    print(f"\n市场状态: {regime}")