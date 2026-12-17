from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import datetime
from urllib.request import Request, urlopen

from .engine import Bar, validate_bar


SYMBOLS = {'CJ2705': '红枣2705 · 主交易', 'JM2701': '焦煤2701 · 主交易', 'JM2705': '焦煤2705 · 观察'}
CONTRACTS = {'CJ2705': (5, 5), 'JM2701': (60, 0.5), 'JM2705': (60, 0.5)}


@dataclass(frozen=True)
class Quote:
    symbol: str
    name: str
    price: float
    previous_settlement: float
    volume: int
    timestamp: datetime

    @property
    def change_pct(self):
        return self.price / self.previous_settlement - 1


def request_text(url):
    request = Request(url, headers={'Referer': 'https://finance.sina.com.cn/',
                                    'User-Agent': 'Mozilla/5.0'})
    with urlopen(request, timeout=12) as response:
        return response.read(2_000_000).decode('gb18030')


def parse_quotes(text, symbols):
    result = []
    for symbol in symbols:
        match = re.search(r'var hq_str_nf_' + re.escape(symbol) + r'="([^"]*)";', text)
        if not match:
            raise ValueError(f'{symbol} 行情缺失')
        values = match.group(1).split(',')
        try:
            price, settlement = float(values[8]), float(values[10])
            volume = float(values[14])
            if not all(math.isfinite(v) and v > 0 for v in (price, settlement)):
                raise ValueError('报价无效')
            if not math.isfinite(volume) or volume < 0:
                raise ValueError('成交量无效')
            stamp = datetime.strptime(values[17] + values[1].zfill(6), '%Y-%m-%d%H%M%S')
            result.append(Quote(symbol, values[0], price, settlement, int(volume), stamp))
        except (ValueError, IndexError) as exc:
            raise ValueError(f'{symbol} 行情格式错误：{exc}') from exc
    return result


def fetch_quotes():
    symbols = list(SYMBOLS)
    return parse_quotes(request_text('https://hq.sinajs.cn/list=' + ','.join('nf_' + s for s in symbols)), symbols)


def parse_history(text, today=None):
    start, end = text.find('['), text.rfind(']')
    if start < 0 or end < start:
        raise ValueError('历史行情响应缺少数据')
    rows = json.loads(text[start:end + 1])
    bars = []
    today = today or datetime.now().date()
    completed = [row for row in rows if datetime.fromisoformat(row['d']).date() < today]
    for row in completed[-900:]:
        bar = Bar(datetime.fromisoformat(row['d']), *(float(row[k]) for k in ('o', 'h', 'l', 'c')))
        validate_bar(bar)
        if bars and bar.date <= bars[-1].date:
            raise ValueError('历史行情时间未递增')
        if bar.date.date() < today:
            bars.append(bar)
    if not bars:
        raise ValueError('没有已完成的历史日线')
    return bars[-900:]


def fetch_history(symbol):
    if symbol not in SYMBOLS:
        raise ValueError('不支持的合约代码')
    url = ('https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_data=/'
           'InnerFuturesNewService.getDailyKLine?symbol=' + symbol)
    return parse_history(request_text(url))


def fetch_minutes(symbol, now=None):
    if symbol not in SYMBOLS:
        raise ValueError('不支持的合约代码')
    now = now or datetime.now()
    text = request_text('https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_data=/'
                        'InnerFuturesNewService.getFewMinLine?symbol=' + symbol + '&type=5')
    start, end = text.find('['), text.rfind(']')
    if start < 0 or end < start:
        raise ValueError('分钟行情响应缺少数据')
    rows = json.loads(text[start:end + 1])
    bars = []
    for row in rows[-150:]:
        bar = Bar(datetime.fromisoformat(row['d']), *(float(row[k]) for k in ('o', 'h', 'l', 'c')))
        validate_bar(bar)
        if bars and bar.date <= bars[-1].date:
            raise ValueError('分钟行情时间未递增')
        if bar.date < now:
            bars.append(bar)
    if not bars:
        raise ValueError('没有已完成的 5 分钟行情')
    return bars
