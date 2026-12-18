import unittest
from quant_platform.engine import Config, backtest, demo_bars


class DiagnosticTests(unittest.TestCase):
    def test_zero_trades_explains_risk_rejections(self):
        r = backtest(demo_bars(100), Config(capital=1))
        d = r.metrics['diagnostics']
        self.assertEqual(r.metrics['trade_count'], 0)
        self.assertGreater(d['entry_attempts'], 0)
        self.assertEqual(d['risk_rejections'], d['entry_attempts'])
        self.assertGreater(d['minimum_risk_per_contract'], .01)

    def test_no_signal_is_distinct_from_budget_rejection(self):
        r = backtest(demo_bars(100), Config(), signal=lambda bars, cfg: 0)
        self.assertEqual(r.metrics['diagnostics']['entry_attempts'], 0)
        self.assertIsNone(r.metrics['diagnostics']['minimum_risk_per_contract'])
