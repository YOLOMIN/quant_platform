import json
import unittest
from datetime import date, datetime
from unittest.mock import patch

from quant_platform.market import fetch_history, fetch_quotes, parse_history, parse_quotes


QUOTE = 'var hq_str_nf_CJ2705="螺纹钢连续,103434,2960,2974,2956,0,2971,2972,2972,0,2963,315,1763,1807848,371969,沪,螺纹钢,2026-12-17,1";'


class MarketTests(unittest.TestCase):
    def test_quote_fields(self):
        quote = parse_quotes(QUOTE, ['CJ2705'])[0]
        self.assertEqual(quote.price, 2972)
        self.assertEqual(quote.volume, 371969)
        self.assertEqual(quote.timestamp, datetime(2026, 12, 17, 10, 34, 34))
        self.assertAlmostEqual(quote.change_pct, 2972 / 2963 - 1)

    def test_missing_or_invalid_quote(self):
        for text in ('', 'var hq_str_nf_CJ2705="";', QUOTE.replace('2972,0,2963', 'nan,0,2963'), QUOTE.replace('0,2963', '0,0')):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_quotes(text, ['CJ2705'])

    def test_history_excludes_today(self):
        rows = [{'d': d, 'o': '10', 'h': '12', 'l': '9', 'c': '11'} for d in ['2026-12-16', '2026-12-17']]
        bars = parse_history('/* script */ var data=(' + json.dumps(rows) + ');', today=date(2026, 12, 17))
        self.assertEqual(len(bars), 1)
        self.assertEqual(bars[0].close, 11)
        self.assertEqual(bars[0].date.date(), date(2026, 12, 16))

    def test_history_validates_only_requested_window(self):
        from datetime import timedelta
        rows = [{'d': (date(2020, 1, 1) + timedelta(days=i)).isoformat(),
                 'o': 10, 'h': 12, 'l': 9, 'c': 11} for i in range(901)]
        rows[0]['h'] = 1
        self.assertEqual(len(parse_history(json.dumps(rows), today=date(2026, 1, 1))), 900)
        rows[-1]['h'] = 1
        with self.assertRaises(ValueError):
            parse_history(json.dumps(rows), today=date(2026, 1, 1))

    def test_invalid_history(self):
        for text in ('error', '[]', '[{"d":"2026-01-01","o":1,"h":2,"l":0,"c":1}]'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_history(text)

    def test_fetch_uses_provider_and_rejects_unknown_symbol(self):
        with patch('quant_platform.market.request_text', return_value=QUOTE) as request:
            with self.assertRaises(ValueError):
                fetch_quotes()
            self.assertIn('nf_CJ2705', request.call_args.args[0])
        with self.assertRaises(ValueError):
            fetch_history('invalid?symbol')

    def test_gui_connection_failure_and_history_state(self):
        import tkinter as tk
        from quant_platform.gui import Application
        from quant_platform.engine import demo_bars
        root = tk.Tk()
        self.addCleanup(root.destroy)
        app = Application(root, online=False)
        app.messages.put(('quotes', parse_quotes(QUOTE, ['CJ2705'])))
        app.messages.put(('history', ('CJ2705', demo_bars(100))))
        app.messages.put(('quote_error', 'timeout'))
        root.update()
        app.root.after_cancel(app.poll_id)
        app.poll_messages()
        self.assertEqual(len(app.bars), 100)
        self.assertIn('连接失败', app.connection.get())
        self.assertIn('旧报价', app.quote_values['CJ2705'][1].cget('text'))
        app.run()
        app.use_demo()
        self.assertIsNone(app.result)
        self.assertEqual(app.metric_values['final_equity'].get(), '待回测')


if __name__ == '__main__':
    unittest.main()
