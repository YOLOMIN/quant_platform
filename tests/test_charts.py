from datetime import datetime
from types import SimpleNamespace
import tkinter as tk
import unittest

from quant_platform.engine import demo_bars
from quant_platform.gui import Application
from quant_platform.market import Quote


class ChartTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.app = Application(self.root, online=False)
        self.app.minute_bars = {'CJ2705': demo_bars(80), 'JM2701': demo_bars(35, seed=7)}
        self.app.quotes = {'CJ2705': Quote('CJ2705', '红枣', 3500, 3490, 1, datetime.now())}
        self.app.symbol.set('CJ2705')
        self.app.update_market_chart()
        self.root.update()

    def test_candles_and_quote_line(self):
        chart = self.app.market_chart
        self.assertEqual(chart.symbol, 'CJ2705')
        self.assertEqual(len(chart.canvas.find_withtag('candle')), 60)
        self.assertEqual(len(chart.canvas.find_withtag('latest')), 2)

    def test_switch_contract_does_not_keep_old_series(self):
        self.app.symbol.set('JM2701')
        self.root.update()
        chart = self.app.market_chart
        self.assertEqual(chart.symbol, 'JM2701')
        self.assertEqual(len(chart.canvas.find_withtag('candle')), 35)
        self.assertEqual(chart.canvas.find_withtag('latest'), ())
        self.app.symbol.set('JM2705')
        self.assertTrue(chart.canvas.find_withtag('empty'))
        self.assertFalse(chart.visible)

    def test_line_zoom_and_hover(self):
        chart = self.app.market_chart
        chart.mode.set('5分钟收盘走势')
        chart.draw()
        self.assertTrue(chart.canvas.find_withtag('price_line'))
        self.assertFalse(chart.canvas.find_withtag('candle'))
        chart.zoom(SimpleNamespace(delta=120))
        self.assertEqual(chart.count.get(), '50')
        chart.hover(SimpleNamespace(x=chart.left+chart.step/2))
        self.assertIn('振幅', chart.info.get())
        self.assertTrue(chart.canvas.find_withtag('crosshair'))

    def test_signal_markers_and_position_levels(self):
        from quant_platform.engine import Bar
        from datetime import timedelta
        chart = self.app.market_chart
        now = datetime.now()
        bars = [Bar(now-timedelta(minutes=5*(25-i)), 100, 102, 98, 100) for i in range(25)]
        bars[-1] = Bar(now-timedelta(minutes=5), 100, 105, 99, 104)
        chart.set_data('CJ2705', bars, None, [('持仓均价', 101, '#60a5fa'), ('风险退出', 200, '#f97316')])
        self.root.update()
        self.assertTrue(chart.canvas.find_withtag('signal'))
        self.assertTrue(chart.canvas.find_withtag('plan_level'))
        self.assertIn('风险退出 200.00（图外）', chart.legend.get())
        chart.set_data('CJ2705', [], None, empty_reason='分钟行情加载失败')
        item = chart.canvas.find_withtag('empty')[0]
        self.assertEqual(chart.canvas.itemcget(item, 'text'), '分钟行情加载失败')

    def test_new_data_redraw_and_backtest_separation(self):
        self.app.minute_bars['CJ2705'] = demo_bars(25)
        self.app.update_market_chart()
        self.assertEqual(len(self.app.market_chart.visible), 25)
        self.app.bars = demo_bars(100)
        self.app.run()
        self.assertEqual(self.app.chart_tabs.select(), str(self.app.market_chart))
        self.assertEqual(len(self.app.market_chart.visible), 25)


if __name__ == '__main__':
    unittest.main()
