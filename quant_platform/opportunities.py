from dataclasses import dataclass, replace

from .market import SYMBOLS, CONTRACTS
from .signals import analyze


@dataclass(frozen=True)
class Opportunity:
    symbol: str
    state: str
    restriction: str
    timestamp: str
    detail: str
    priority: int


def discover(quotes, minutes, positions, cfg, verified=False, now=None):
    rows = []
    for symbol in SYMBOLS:
        quote = quotes.get(symbol)
        if quote is None:
            rows.append(Opportunity(symbol, '等待报价', '暂停评估', '—', '尚未收到该合约报价', 9))
            continue
        multiplier, tick = CONTRACTS[symbol]
        guidance = analyze(quote, minutes.get(symbol, []), replace(cfg, multiplier=multiplier, tick_size=tick), verified, now)
        status = guidance.status
        priority = 0 if '条件成立' in status else 1 if '盘中' in status else 2 if '观察 /' in status else 4
        restrictions = []
        if symbol in positions:
            restrictions.append('已持仓，先管理出场')
        if not verified:
            restrictions.append('费用/保证金待核实')
        if symbol == 'JM2705':
            restrictions.append('策略观察模式')
        if not guidance.contracts:
            restrictions.append('无可执行手数')
        rows.append(Opportunity(symbol, status, '；'.join(restrictions) or '人工确认账户资金与盘口',
                                quote.timestamp.strftime('%H:%M:%S'), guidance.detail, priority))
    return sorted(rows, key=lambda row: (row.priority, row.symbol))
