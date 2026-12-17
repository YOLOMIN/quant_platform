from dataclasses import replace
from datetime import datetime, timedelta
import unittest

from quant_platform.engine import Bar, Config
from quant_platform.market import Quote
from quant_platform.signals import analyze


class SignalTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 17, 10, 44)
        self.bars = [Bar(self.now - timedelta(minutes=5 * (23 - i)), 100, 102, 98, 100) for i in range(23)]
        self.bars[-1] = Bar(self.now - timedelta(minutes=4), 100, 104, 99, 103)
        self.quote = Quote('JM2701', '焦煤2701', 103, 100, 100, self.now)
        self.cfg = Config(capital=50000, max_contracts=1)

    def test_confirmed_breakout(self):
        r = analyze(self.quote, self.bars, self.cfg, True, self.now)
        self.assertEqual(r.status, '做多条件成立')
        self.assertEqual(r.contracts, 1)
        self.assertIn('止损', r.detail)

    def test_short(self):
        self.bars[-1] = replace(self.bars[-1], low=96, close=97)
        r = analyze(replace(self.quote, price=97), self.bars, self.cfg, True, self.now)
        self.assertEqual(r.status, '做空条件成立')

    def test_unverified_and_watch_only(self):
        self.assertEqual(analyze(self.quote, self.bars, self.cfg, False, self.now).contracts, 0)
        r = analyze(replace(self.quote, symbol='JM2705'), self.bars, self.cfg, True, self.now)
        self.assertEqual(r.contracts, 0)
        self.assertIn('观察合约', r.status)

    def test_stale_data(self):
        r = analyze(replace(self.quote, timestamp=self.now-timedelta(seconds=31)), self.bars, self.cfg, True, self.now)
        self.assertEqual(r.status, '暂停参考')
        r = analyze(self.quote, [replace(b, date=b.date-timedelta(hours=1)) for b in self.bars], self.cfg, True, self.now)
        self.assertEqual(r.status, '暂停参考')

    def test_zero_budget_quantity(self):
        r = analyze(self.quote, self.bars, replace(self.cfg, capital=100), True, self.now)
        self.assertEqual(r.contracts, 0)
        self.assertIn('风险预算不足', r.status)

    def test_no_chasing_and_false_breakout(self):
        r = analyze(replace(self.quote, price=110), self.bars, self.cfg, True, self.now)
        self.assertIn('偏离过大', r.status)
        r = analyze(replace(self.quote, price=101), self.bars, self.cfg, True, self.now)
        self.assertEqual(r.status, '突破已回落')

    def test_incomplete_bar_excluded(self):
        future = Bar(self.now+timedelta(minutes=1), 103, 200, 103, 200)
        self.assertEqual(analyze(self.quote, self.bars, self.cfg, True, self.now),
                         analyze(self.quote, self.bars+[future], self.cfg, True, self.now))


if __name__ == '__main__':
    unittest.main()
