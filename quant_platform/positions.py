from dataclasses import dataclass
from datetime import date, datetime, timedelta
import math

from .engine import Config
from .market import CONTRACTS


@dataclass(frozen=True)
class Position:
    symbol: str
    side: int
    quantity: int
    entry: float
    loss_limit: float
    cost_reserve: float
    target: float | None = None
    deadline: date | None = None

    def validate(self):
        if self.symbol not in CONTRACTS or self.side not in (-1, 1):
            raise ValueError('合约或持仓方向无效')
        if not isinstance(self.quantity, int) or self.quantity < 1:
            raise ValueError('持仓手数必须为正整数')
        if not all(math.isfinite(v) for v in (self.entry, self.loss_limit, self.cost_reserve)):
            raise ValueError('持仓参数必须是有限数字')
        if self.entry <= 0 or not 0 <= self.cost_reserve < self.loss_limit:
            raise ValueError('开仓价须为正，费用滑点预留须小于最大亏损')
        if self.target is not None and (not math.isfinite(self.target) or self.target <= 0 or self.side*(self.target-self.entry) <= 0):
            raise ValueError('止盈价须位于持仓盈利方向')


@dataclass(frozen=True)
class ExitPlan:
    action: str
    detail: str
    stop: float
    pnl: float | None


def exit_plan(position, quote, bars, cfg: Config, now=None):
    position.validate()
    cfg.validate()
    now = now or datetime.now()
    multiplier, tick = CONTRACTS[position.symbol]
    distance = (position.loss_limit-position.cost_reserve)/(position.quantity*multiplier)
    raw_stop = position.entry-position.side*distance
    stop = (math.ceil(raw_stop/tick) if position.side == 1 else math.floor(raw_stop/tick))*tick
    if stop <= 0:
        raise ValueError('风险预算对应的止损价须大于零')
    closing = ('卖出平多' if position.side == 1 else '买入平空') + f'{position.quantity}手'
    prefix = (f"{'多' if position.side == 1 else '空'}{position.quantity}手 @ {position.entry:,.2f} / 风险退出线 {stop:,.2f}\n"
              f'最大亏损 ¥{position.loss_limit:,.0f}，其中费用及滑点预留 ¥{position.cost_reserve:,.0f}。')
    if quote is None:
        return ExitPlan('等待报价 / 暂停判断', prefix+'\n请在交易终端核对价格及保护单。', stop, None)
    if quote.symbol != position.symbol:
        raise ValueError('报价与持仓合约不一致')
    if not -5 <= (now-quote.timestamp).total_seconds() <= 30:
        return ExitPlan('行情过期 / 暂停判断', prefix+'\n请在国泰终端核对当前价格。', stop, None)
    pnl = position.side*(quote.price-position.entry)*position.quantity*multiplier
    detail = prefix+f'\n当前毛浮盈亏 ¥{pnl:,.0f} / 报价 {quote.timestamp:%H:%M:%S}'
    if position.side*(quote.price-stop) <= 0:
        return ExitPlan('触发风险退出 / '+closing, detail+'\n风险线已触及，请核对盘口并人工执行退出。', stop, pnl)
    if position.deadline and now.date() >= position.deadline:
        return ExitPlan('触发时间退出 / '+closing, detail+'\n已到自行设置的退出日期。', stop, pnl)
    if position.target and position.side*(quote.price-position.target) >= 0:
        return ExitPlan('触发止盈退出 / '+closing, detail+f'\n已达到设置的止盈价 {position.target:,.2f}。', stop, pnl)
    completed = [b for b in bars if b.date < now and b.date <= quote.timestamp]
    if len(completed) < 21 or not timedelta(0) <= now-completed[-1].date <= timedelta(minutes=15):
        return ExitPlan('技术数据不足 / 风险线监控中', detail, stop, pnl)
    last, prior = completed[-1], completed[-21:-1]
    level = min(b.low for b in prior) if position.side == 1 else max(b.high for b in prior)
    crossed = position.side*(last.close-level) < 0 and position.side*(quote.price-level) < 0
    if crossed:
        return ExitPlan('触发技术退出 / '+closing, detail+f'\n已完成5分钟收盘及现价反向突破前20根区间边界 {level:,.2f}。', stop, pnl)
    condition = '跌破' if position.side == 1 else '升破'
    gap = position.side*(quote.price-level)
    risk_gap = position.side*(quote.price-stop)
    monitor = f'\n距技术线 {gap:+.2f} 元/吨 / 距风险线 {risk_gap:.2f} 元/吨 / K线 {last.date:%H:%M}'
    if gap < 0:
        return ExitPlan('盘中技术退出预警 / 等待收盘确认', detail+monitor+f'\n现价已{condition} {level:,.2f}，最新已完成K线尚未确认；请检查盘口及保护单。', stop, pnl)
    return ExitPlan('持仓观察', detail+monitor+f'\n技术退出条件：5分钟收盘及现价{condition} {level:,.2f}。\n止盈：'+(str(position.target) if position.target else '未设置')+' / 时间退出：'+(str(position.deadline) if position.deadline else '待向期货公司确认并填写'), stop, pnl)
