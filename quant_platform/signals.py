from dataclasses import dataclass
from datetime import datetime, timedelta
import math

from .engine import Bar, Config
from .market import CONTRACTS, Quote


@dataclass(frozen=True)
class Guidance:
    status: str
    detail: str
    contracts: int = 0


def analyze(quote: Quote, bars: list[Bar], cfg: Config, verified=False, now=None) -> Guidance:
    cfg.validate()
    now = now or datetime.now()
    age = (now - quote.timestamp).total_seconds()
    if not -5 <= age <= 30:
        return Guidance('暂停参考', '报价超过 30 秒或时间异常，请等待新行情')
    completed = [b for b in bars if b.date < now and b.date <= quote.timestamp]
    if len(completed) < 22:
        return Guidance('等待数据', '至少需要 22 根已完成的 5 分钟 K 线')
    last = completed[-1]
    if not timedelta(0) <= now - last.date <= timedelta(minutes=15):
        return Guidance('暂停参考', '最近已完成的 5 分钟 K 线超过 15 分钟，等待更新')
    prior = completed[-21:-1]
    upper, lower = max(b.high for b in prior), min(b.low for b in prior)
    trs = [max(completed[i].high - completed[i].low,
               abs(completed[i].high - completed[i - 1].close),
               abs(completed[i].low - completed[i - 1].close)) for i in range(len(completed) - 14, len(completed))]
    atr = sum(trs) / 14
    levels = (f'上轨 {upper:,.2f} / 下轨 {lower:,.2f} / ATR14 {atr:.2f}\n'
              f'现价 {quote.price:,.2f} / 距上轨 {upper-quote.price:+.2f} / 距下轨 {quote.price-lower:+.2f} 元/吨\n'
              f'报价 {quote.timestamp:%H:%M:%S} / 已完成K线 {last.date:%H:%M}')
    side = 1 if last.close > upper else -1 if last.close < lower else 0
    if not side or atr <= 0:
        state = ('盘中向上突破 / 等待收盘' if quote.price > upper else
                 '盘中向下突破 / 等待收盘' if quote.price < lower else '观察 / 等待突破')
        return Guidance(state, f'{levels}\n进场条件：5分钟收盘高于 {upper:,.2f} 观察做多，低于 {lower:,.2f} 观察做空；等待确认')
    if side * (quote.price - (upper if side == 1 else lower)) <= 0:
        return Guidance('突破已回落', f'{levels}\n当前价格已回到区间，等待下一次确认')
    if abs(quote.price - last.close) > atr * 0.5:
        return Guidance('偏离过大 / 等待', f'{levels}\n现价偏离信号收盘超过 0.5 ATR，暂停追价参考')
    multiplier, tick = CONTRACTS[quote.symbol]
    entry = (math.ceil(quote.price / tick) if side == 1 else math.floor(quote.price / tick)) * tick
    distance = max(tick, math.ceil(1.5 * atr / tick) * tick)
    stop, take = entry - side * distance, entry + side * 2 * distance
    if min(stop, take) <= 0:
        return Guidance('暂停参考', '价格范围异常')
    risk_unit = distance * multiplier + 2 * cfg.slippage_ticks * tick * multiplier + 2 * cfg.commission
    margin_unit = entry * multiplier * cfg.margin_rate + cfg.commission
    quantity = max(0, min(cfg.max_contracts, int(cfg.capital * cfg.risk_per_trade / risk_unit),
                          int(cfg.capital * cfg.max_margin / margin_unit)))
    direction = '做多' if side == 1 else '做空'
    detail = (f'{levels}\n{direction}参考 {entry:,.2f} / 止损 {stop:,.2f} / 2R目标 {take:,.2f}\n'
              f'每手预算风险 ¥{risk_unit:,.0f} / 保证金估算 ¥{margin_unit:,.0f}\n'
              f'单笔预算 ¥{cfg.capital * cfg.risk_per_trade:,.0f}，独立空仓上限 {quantity} 手')
    if quote.symbol == 'JM2705':
        return Guidance('观察合约 / ' + direction + '条件成立', detail + '\n观察模式：执行手数 0')
    if not verified:
        return Guidance('参数待核实 / ' + direction + '条件成立', detail + '\n请核实保证金、手续费与账户可用资金后启用参考')
    if not quantity:
        return Guidance('风险预算不足 / 暂停开仓', detail)
    return Guidance(direction + '条件成立', detail + '\n需人工确认盘口、成交及全账户资金占用', quantity)
