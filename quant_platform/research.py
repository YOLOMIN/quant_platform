from dataclasses import dataclass

from .engine import backtest


def filtered_trend(bars, cfg):
    if len(bars) < max(cfg.slow + 5, 15):
        return 0
    close = [b.close for b in bars]
    fast = sum(close[-cfg.fast:]) / cfg.fast
    slow = sum(close[-cfg.slow:]) / cfg.slow
    previous_slow = sum(close[-cfg.slow-5:-5]) / cfg.slow
    atr = sum(max(bars[i].high-bars[i].low, abs(bars[i].high-bars[i-1].close),
                  abs(bars[i].low-bars[i-1].close)) for i in range(len(bars)-14, len(bars))) / 14
    if abs(fast-slow) < 0.25*atr:
        return 0
    if fast > slow > previous_slow and close[-1] > fast:
        return 1
    if fast < slow < previous_slow and close[-1] < fast:
        return -1
    return 0


@dataclass
class Comparison:
    baseline: object
    candidate: object
    split: int
    verdict: str


def compare_strategies(bars, cfg):
    if len(bars) < max(80, cfg.slow*2+10):
        raise ValueError('样本不足：至少需要80根，且不少于长周期的2倍加10根')
    split = int(len(bars)*0.7)
    baseline = backtest(bars, cfg, trade_start=split)
    candidate = backtest(bars, cfg, signal=filtered_trend, trade_start=split)
    b, c = baseline.metrics, candidate.metrics
    if min(b['trade_count'], c['trade_count']) < 10:
        verdict = '证据不足：任一策略样本外少于10笔成交；保持研究状态'
    elif c['net_profit'] <= 0:
        verdict = '候选样本外仍亏损，不建议启用'
    elif c['net_profit'] > b['net_profit'] and c['max_drawdown'] <= b['max_drawdown']:
        verdict = '候选在本次样本外收益和回撤较优；需跨时间段及模拟交易复核'
    else:
        verdict = '候选未同时改善样本外收益与回撤，保留基准'
    return Comparison(baseline, candidate, split, verdict)
