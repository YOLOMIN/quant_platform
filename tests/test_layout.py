import tkinter as tk
from types import SimpleNamespace
import unittest

from quant_platform.gui import Application
from quant_platform.engine import demo_bars


class LayoutTests(unittest.TestCase):
    def test_small_window_scroll_and_metrics(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        app = Application(root, online=False)
        root.geometry('1000x650')
        root.update()
        self.assertEqual(app.account_values['equity'].get(), '55,286.00')
        self.assertEqual(app.account_values['available'].get(), '16,644.68')
        self.assertEqual(app.account_values['return'].get(), '+10.57%')
        self.assertEqual(app.account_values['positions'].get(), '3')
        self.assertTrue(all(v.get() == '待回测' for v in app.metric_values.values()))
        canvas = app.page.canvas
        self.assertLess(canvas.yview()[1], 1)
        self.assertLess(canvas.xview()[1], 1)
        app.page.wheel(SimpleNamespace(widget=app.page.content, delta=-120))
        root.update()
        self.assertGreater(canvas.yview()[0], 0)
        canvas.yview_moveto(1)
        root.update()
        self.assertAlmostEqual(canvas.yview()[1], 1)
        app.bars = demo_bars(100)
        app.run()
        root.update()
        self.assertTrue(all(v.get() != '待回测' for v in app.metric_values.values()))
        self.assertEqual(app.account_values['equity'].get(), '55,286.00')
