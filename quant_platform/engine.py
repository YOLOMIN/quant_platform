from __future__ import annotations

import csv
import math
import random
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path


@dataclass(frozen=True)
class Bar:
    date: datetime
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True)
class Config:
    capital: float = 200_000
    fast: int = 10
    slow: int = 30
    multiplier: float = 10
    margin_rate: float = 0.15
    commission: float = 3
    tick_size: float = 1
    slippage_ticks: float = 1
    risk_per_trade: float = 0.01
    stop_pct: float = 0.025
    max_margin: float = 0.4
    max_drawdown: float = 0.2
    max_contracts: int = 20

    def validate(self):
        for key, value in asdict(self).items():
            if not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"参数 {key} 必须是有限数字")
        if self.capital <= 0 or self.multiplier <= 0 or self.tick_size <= 0:
            raise ValueError("本金、合约乘数和最小变动价位必须大于零")
        if not all(isinstance(v, int) for v in (self.fast, self.slow, self.max_contracts)):
            raise ValueError("均线周期和最大手数必须是整数")
        if not 1 <= self.fast < self.slow or self.max_contracts < 1:
            raise ValueError("均线要求 1 ≤ 短周期 < 长周期，最大手数 ≥ 1")
        if self.commission < 0 or self.slippage_ticks < 0:
            raise ValueError("手续费和滑点不能为负")
        for key in ("margin_rate", "risk_per_trade", "stop_pct", "max_margin", "max_drawdown"):
            if not 0 < getattr(self, key) < 1:
                raise ValueError(f"{key} 必须在 0 和 1 之间")


def load_csv(path: str | Path) -> list[Bar]:
    bars = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not {"date", "open", "high", "low", "close"} <= set(reader.fieldnames or []):
            raise ValueError("CSV 需要 date,open,high,low,close 列")
        for line, row in enumerate(reader, 2):
            try:
                bar = Bar(datetime.fromisoformat(row["date"]), *(float(row[k]) for k in ("open", "high", "low", "close")))
                validate_bar(bar)
                if bars and bar.date <= bars[-1].date:
                    raise ValueError("时间必须严格递增，且不能重复")
                bars.append(bar)
            except (ValueError, TypeError) as exc:
                raise ValueError(f"CSV 第 {line} 行：{exc}") from exc
    if not bars:
        raise ValueError("CSV 没有行情数据")
    return bars


def validate_bar(bar: Bar):
    prices = (bar.open, bar.high, bar.low, bar.close)
    if not all(math.isfinite(p) and p > 0 for p in prices):
        raise ValueError("行情价格必须为正的有限数字")
    if not bar.low <= min(bar.open, bar.close) <= max(bar.open, bar.close) <= bar.high:
        raise ValueError("OHLC 价格关系错误")
    if bar.date.tzinfo is not None:
        raise ValueError("时间请使用不含时区的本地交易时间")


def demo_bars(count=900, seed=42) -> list[Bar]:
    rng = random.Random(seed)
    result = []
    date = datetime(2022, 1, 3)
    price = 3500.0
    for i in range(count):
        while date.weekday() >= 5:
            date += timedelta(days=1)
        opening = price * math.exp(rng.gauss(0, 0.003))
        price = opening * math.exp(0.0015 * math.sin(i / 45) + rng.gauss(0, 0.012))
        high = max(opening, price) * (1 + rng.uniform(0.001, 0.012))
        low = min(opening, price) * (1 - rng.uniform(0.001, 0.012))
        result.append(Bar(date, opening, high, low, price))
        date += timedelta(days=1)
    return result


def save_bars(bars, path):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["date", "open", "high", "low", "close"])
        for b in bars:
            writer.writerow([b.date.isoformat(), b.open, b.high, b.low, b.close])


@dataclass
class Trade:
    entry_date: str
    exit_date: str
    direction: str
    contracts: int
    entry_price: float
    exit_price: float
    fees: float
    net_pnl: float
    reason: str


@dataclass
class Result:
    config: Config
    metrics: dict
    trades: list[Trade]
    equity: list[dict]
    events: list[str]


def backtest(bars: list[Bar], cfg: Config, signal=None, trade_start=0) -> Result:
    cfg.validate()
    if len(bars) < cfg.slow + 2:
        raise ValueError(f"至少需要 {cfg.slow + 2} 根行情")
    for i, bar in enumerate(bars):
        validate_bar(bar)
        if i and bar.date <= bars[i - 1].date:
            raise ValueError("时间必须严格递增")
    cash = cfg.capital
    peak = cash
    side = qty = 0
    entry = 0.0
    entry_date = ""
    entry_fee = 0.0
    target = 0
    halted = False
    trades, curve, events = [], [], []
    closes = []
    slip = cfg.tick_size * cfg.slippage_ticks
    max_dd = 0.0
    diagnostics = {'entry_attempts': 0, 'risk_rejections': 0, 'margin_rejections': 0,
                   'minimum_risk_per_contract': None, 'minimum_margin_per_contract': None}

    def equity_at(price):
        return cash + side * qty * cfg.multiplier * (price - entry)

    def close(price, date, reason):
        nonlocal cash, side, qty
        execution = price - side * slip
        exit_fee = qty * cfg.commission
        gross = side * qty * cfg.multiplier * (execution - entry)
        cash += gross - exit_fee
        trades.append(Trade(entry_date, date, "多" if side == 1 else "空", qty, entry, execution,
                            entry_fee + exit_fee, gross - entry_fee - exit_fee, reason))
        side = qty = 0

    for i, b in enumerate(bars):
        date = b.date.isoformat()
        if side:
            opening_equity = equity_at(b.open)
            margin = qty * b.open * cfg.multiplier * cfg.margin_rate
            if opening_equity <= margin:
                close(b.open, date, "保证金不足")
                halted = True
                events.append(f"{date}：开盘保证金不足，平仓并停止开仓")
            elif opening_equity <= peak * (1 - cfg.max_drawdown):
                close(b.open, date, "开盘回撤熔断")
                halted = True
                events.append(f"{date}：开盘回撤触发熔断")
        if side and target != side:
            close(b.open, date, "信号反转")
        if not side and target and not halted and trade_start <= i < len(bars) - 1:
            execution = b.open + target * slip
            risk_unit = execution * cfg.stop_pct * cfg.multiplier + 2 * slip * cfg.multiplier + 2 * cfg.commission
            margin_unit = execution * cfg.multiplier * cfg.margin_rate + cfg.commission
            diagnostics['entry_attempts'] += 1
            for key, value in [('minimum_risk_per_contract', risk_unit), ('minimum_margin_per_contract', margin_unit)]:
                previous = diagnostics[key]
                diagnostics[key] = value if previous is None else min(previous, value)
            if risk_unit > max(cash, 0)*cfg.risk_per_trade:
                diagnostics['risk_rejections'] += 1
            if margin_unit > max(cash, 0)*cfg.max_margin:
                diagnostics['margin_rejections'] += 1
            qty = max(0, min(cfg.max_contracts, int(max(cash, 0) * cfg.risk_per_trade / risk_unit),
                             int(max(cash, 0) * cfg.max_margin / margin_unit)))
            if qty:
                side, entry, entry_date = target, execution, date
                entry_fee = qty * cfg.commission
                cash -= entry_fee
        if side:
            stop = entry * (1 - side * cfg.stop_pct)
            if (side == 1 and b.low <= stop) or (side == -1 and b.high >= stop):
                close(min(b.open, stop) if side == 1 else max(b.open, stop), date, "止损")
        value = equity_at(b.close)
        peak = max(peak, value)
        dd = (peak - value) / peak
        if side and (dd >= cfg.max_drawdown or value <= qty * b.close * cfg.multiplier * cfg.margin_rate):
            reason = "收盘回撤熔断" if dd >= cfg.max_drawdown else "收盘保证金不足"
            close(b.close, date, reason)
            halted = True
            events.append(f"{date}：{reason}，停止开仓")
        if i == len(bars) - 1 and side:
            close(b.close, date, "回测结束")
        value = equity_at(b.close)
        peak = max(peak, value)
        dd = (peak - value) / peak
        if not halted and dd >= cfg.max_drawdown:
            halted = True
            events.append(f"{date}：平仓后回撤触发熔断，停止开仓")
        max_dd = max(max_dd, dd)
        curve.append({"date": date, "equity": value, "drawdown": dd,
                      "position": side * qty, "margin": qty * b.close * cfg.multiplier * cfg.margin_rate})
        closes.append(b.close)
        if len(closes) >= cfg.slow:
            fast = sum(closes[-cfg.fast:]) / cfg.fast
            slow = sum(closes[-cfg.slow:]) / cfg.slow
            target = signal(bars[:i + 1], cfg) if signal else (1 if fast > slow else -1 if fast < slow else 0)
    net = cash - cfg.capital
    years = (bars[-1].date - bars[0].date).total_seconds() / (365.25 * 86400)
    exponent = math.log(cash / cfg.capital) / years if cash > 0 and years > 0 else None
    annual = math.expm1(exponent) if exponent is not None and exponent < 700 else None
    wins = sum(t.net_pnl > 0 for t in trades)
    metrics = {"initial_capital": cfg.capital, "final_equity": cash, "net_profit": net,
               "total_return": net / cfg.capital, "annualized_return": annual,
               "max_drawdown": max_dd, "trade_count": len(trades),
               "win_rate": wins / len(trades) if trades else 0,
               "total_fees": sum(t.fees for t in trades), "halted": halted,
               'diagnostics': diagnostics,
               "start": curve[0]["date"], "end": curve[-1]["date"]}
    return Result(cfg, metrics, trades, curve, events)


def target_projection(capital: float, target_profit: float, years: float) -> dict:
    if not all(math.isfinite(v) and v > 0 for v in (capital, target_profit, years)):
        raise ValueError("本金、目标净利润和期限必须为正的有限数字")
    exponent = math.log1p(target_profit / capital) / years
    if exponent > 700:
        raise ValueError("期限过短，所需收益率超出可计算范围")
    return {"capital": capital, "target_profit": target_profit, "years": years,
            "required_annual_return": math.expm1(exponent)}


def export_result(result: Result, directory: str | Path):
    import json
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)
    with open(path / "summary.json", "w", encoding="utf-8") as f:
        json.dump({"config": asdict(result.config), "metrics": result.metrics, "events": result.events},
                  f, ensure_ascii=False, indent=2, allow_nan=False)
    for name, rows, fields in (
        ("trades.csv", [asdict(t) for t in result.trades], list(Trade.__dataclass_fields__)),
        ("equity.csv", result.equity, ["date", "equity", "drawdown", "position", "margin"]),
    ):
        with open(path / name, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
