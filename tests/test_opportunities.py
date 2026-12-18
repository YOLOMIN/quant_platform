from dataclasses import replace
from datetime import datetime, timedelta
import unittest

from quant_platform.engine import Bar, Config
from quant_platform.market import Quote
from quant_platform.opportunities import discover


class OpportunityTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 17, 14, 0)
        self.bars = [Bar(self.now-timedelta(minutes=5*(25-i)), 100, 102, 98, 100) for i in range(25)]
        self.bars[-1] = replace(self.bars[-1], high=104, close=103)
        self.quote = Quote('JM2701', '焦煤', 103, 100, 1, self.now)

    def test_scan_confirmed_first_and_position_restriction(self):
        rows = discover({'JM2701': self.quote}, {'JM2701': self.bars}, {'JM2701': object()}, Config(), True, self.now)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0].symbol, 'JM2701')
        self.assertIn('条件成立', rows[0].state)
        self.assertIn('已持仓', rows[0].restriction)

    def test_stale_and_missing_do_not_signal(self):
        rows = discover({'JM2701': replace(self.quote, timestamp=self.now-timedelta(seconds=31))}, {'JM2701': self.bars}, {}, Config(), True, self.now)
        row = next(r for r in rows if r.symbol == 'JM2701')
        self.assertEqual(row.state, '暂停参考')
        self.assertTrue(all(r.priority >= 4 for r in rows))

    def test_gui_selection_links_chart(self):
        import tkinter as tk
        from quant_platform.gui import Application
        root = tk.Tk()
        self.addCleanup(root.destroy)
        app = Application(root, online=False)
        now = datetime.now()
        app.quotes['JM2705'] = replace(self.quote, symbol='JM2705', timestamp=now)
        app.minute_bars['JM2705'] = [replace(b, date=now+(b.date-self.now)) for b in self.bars]
        app.update_opportunities()
        self.assertEqual(len(app.opportunity_table.get_children()), 3)
        app.opportunity_table.selection_set('JM2705')
        app.select_opportunity()
        self.assertEqual(app.symbol.get(), 'JM2705')
        self.assertEqual(app.market_chart.symbol, 'JM2705')
        self.assertIn('观察模式', app.opportunity_detail.get())
        app.quotes.clear()
        app.update_opportunities()
        self.assertIn('等待报价', app.opportunity_detail.get())
