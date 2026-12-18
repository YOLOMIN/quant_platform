import unittest
from datetime import datetime, timedelta
from dataclasses import replace

from quant_platform.engine import Bar, Config
from quant_platform.market import Quote
from quant_platform.positions import Position, exit_plan


class PositionTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 17, 14, 0)
        self.quote = Quote('JM2701', '焦煤', 1535, 1508, 1, self.now)
        self.position = Position('JM2701', -1, 1, 1500, 5000, 500)
        self.bars = [Bar(self.now-timedelta(minutes=5*(25-i)), 1530, 1540, 1520, 1530) for i in range(25)]

    def test_short_budget_and_pnl(self):
        result = exit_plan(self.position, self.quote, self.bars, Config(), self.now)
        self.assertEqual(result.stop, 1575)
        self.assertEqual(result.pnl, -2100)
        self.assertEqual(result.action, '持仓观察')

    def test_risk_exit_precedes_missing_minutes(self):
        result = exit_plan(self.position, replace(self.quote, price=1575), [], Config(), self.now)
        self.assertEqual(result.action, '触发风险退出 / 买入平空1手')

    def test_stale_quote_pauses(self):
        result = exit_plan(self.position, replace(self.quote, timestamp=self.now-timedelta(seconds=31)), [], Config(), self.now)
        self.assertIn('行情过期', result.action)

    def test_technical_exit(self):
        self.bars[-1] = replace(self.bars[-1], high=1545, close=1542)
        result = exit_plan(self.position, replace(self.quote, price=1542), self.bars, Config(), self.now)
        self.assertIn('技术退出', result.action)

    def test_long_stop_and_target(self):
        p = Position('CJ2705', 1, 1, 5000, 500, 100, target=5200)
        q = Quote('CJ2705', '红枣', 5200, 5000, 1, self.now)
        result = exit_plan(p, q, [], Config(), self.now)
        self.assertEqual(result.stop, 4920)
        self.assertIn('止盈退出', result.action)

    def test_explicit_deadline(self):
        p = replace(self.position, deadline=self.now.date())
        result = exit_plan(p, self.quote, [], Config(), self.now)
        self.assertIn('时间退出', result.action)

    def test_invalid_position(self):
        for args in ({'quantity': 0}, {'loss_limit': -1}, {'cost_reserve': 5000}, {'entry': float('nan')}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                exit_plan(replace(self.position, **args), self.quote, self.bars, Config(), self.now)

    def test_position_editor_and_risk_exit_panel(self):
        from datetime import datetime
        from quant_platform.market import Quote
        from quant_platform.gui import Application
        import tkinter as tk
        root = tk.Tk()
        self.addCleanup(root.destroy)
        app = Application(root, online=False)
        self.assertEqual(app.symbol.get(), 'JM2701')
        self.assertEqual(len(app.positions), 3)
        app.update_account_summary()
        self.assertIn('55,286.00', app.account_summary.get())
        self.assertIn('27.1%', app.account_summary.get())
        plan = exit_plan(app.positions['JM2705'], None, [], Config())
        self.assertEqual(plan.stop, 1332.5)
        self.assertEqual(exit_plan(app.positions['CJ2705'], None, [], Config()).stop, 6380)
        app.quotes['JM2701'] = Quote('JM2701', '焦煤', 1575, 1508, 1, datetime.now())
        app.update_guidance()
        self.assertIn('暂停新开仓', app.guidance.get())
        self.assertIn('买入平空1手', app.exit_guidance.get())
        app.position_inputs['target'].set('1480')
        app.save_position()
        self.assertEqual(app.positions['JM2701'].target, 1480)
        app.symbol.set('CJ2705')
        self.assertEqual(app.position_inputs['entry'].get(), '5480')
        app.clear_position()
        self.assertIn('无录入持仓', app.exit_guidance.get())
        app.symbol.set('JM2701')
        self.assertEqual(app.position_inputs['target'].get(), '1480.0')
        app.clear_position()
        self.assertNotIn('JM2701', app.positions)
        self.assertIn('无录入持仓', app.exit_guidance.get())

    def test_intrabar_warning_then_confirmation(self):
        q = replace(self.quote, price=1542)
        first = exit_plan(self.position, q, self.bars, Config(), self.now)
        self.assertIn('预警', first.action)
        bars = self.bars[:-1] + [replace(self.bars[-1], high=1545, close=1542)]
        confirmed = exit_plan(self.position, q, bars, Config(), self.now)
        self.assertIn('触发技术退出', confirmed.action)

    def test_live_gui_quote_changes_update_plan(self):
        import tkinter as tk
        from quant_platform.gui import Application
        root = tk.Tk()
        self.addCleanup(root.destroy)
        app = Application(root, online=False)
        now = datetime.now()
        app.minute_bars['JM2701'] = [replace(b, date=now+(b.date-self.now)) for b in self.bars]
        app.quotes['JM2701'] = replace(self.quote, timestamp=now)
        app.update_guidance()
        before = app.guidance.get()
        app.quotes['JM2701'] = replace(self.quote, price=1542, timestamp=now)
        app.update_guidance()
        self.assertNotEqual(before, app.guidance.get())
        self.assertIn('预警', app.exit_guidance.get())
        app.quotes['JM2701'] = replace(self.quote, price=1575, timestamp=now)
        app.update_guidance()
        self.assertIn('触发风险退出', app.exit_guidance.get())
        self.assertIn('→', app.logs.get('1.0', 'end'))
        self.assertIn('报价', app.signal_clock.get())

    def test_symbol_mismatch(self):
        with self.assertRaises(ValueError):
            exit_plan(self.position, replace(self.quote, symbol='JM2705'), [], Config(), self.now)
