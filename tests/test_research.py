import unittest
from dataclasses import replace
from quant_platform.engine import Config, backtest, demo_bars
from quant_platform.research import compare_strategies, filtered_trend


class ResearchTests(unittest.TestCase):
    def test_warmup_cannot_trade(self):
        bars = demo_bars(150)
        result = backtest(bars, Config(), signal=filtered_trend, trade_start=105)
        self.assertTrue(all(p['position'] == 0 for p in result.equity[:105]))
        self.assertTrue(all(t.entry_date >= bars[105].date.isoformat() for t in result.trades))

    def test_candidate_has_no_future_dependency(self):
        bars = demo_bars(150)
        changed = bars[:100]+[replace(b, open=b.open*2, high=b.high*2, low=b.low*2, close=b.close*2) for b in bars[100:]]
        self.assertEqual(backtest(bars, Config(), signal=filtered_trend).equity[:100],
                         backtest(changed, Config(), signal=filtered_trend).equity[:100])

    def test_holdout_and_insufficient_evidence(self):
        report = compare_strategies(demo_bars(100), Config(capital=1))
        self.assertEqual(report.split, 70)
        self.assertIn('证据不足', report.verdict)
        with self.assertRaises(ValueError):
            compare_strategies(demo_bars(50), Config())

    def test_mismatched_contract_blocked_and_gui_comparison(self):
        import tkinter as tk
        from unittest.mock import patch
        from quant_platform.gui import Application
        root = tk.Tk()
        self.addCleanup(root.destroy)
        app = Application(root, online=False)
        app.bars = demo_bars(100)
        app.data_symbol = 'CJ2705'
        with self.assertRaises(ValueError):
            app.check_research_data()
        app.symbol.set('CJ2705')
        app.strategy.set('趋势过滤候选')
        app.run()
        self.assertIn('趋势过滤候选', app.summary.get())
        with patch('quant_platform.gui.messagebox.showinfo') as info:
            app.compare()
            info.assert_called_once()
