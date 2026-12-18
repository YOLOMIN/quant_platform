import csv
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta

from quant_platform.engine import (
    Bar, Config, backtest, demo_bars, export_result, load_csv, save_bars,
    target_projection,
)


def bars_from(rows):
    return [Bar(datetime(2024, 1, 1) + timedelta(days=i), *row)
            for i, row in enumerate(rows)]


def config(**values):
    return replace(Config(), **({"capital": 10000, "fast": 1, "slow": 2,
                                "multiplier": 10, "max_contracts": 1,
                                "risk_per_trade": 0.1, "stop_pct": 0.1,
                                "max_drawdown": 0.5} | values))


class EngineTests(unittest.TestCase):
    def test_long_next_open_and_exact_costs(self):
        bars = bars_from([(100, 100, 100, 100), (110, 110, 110, 110),
                          (120, 125, 120, 125), (130, 135, 130, 135)])
        result = backtest(bars, config())
        self.assertEqual(len(result.trades), 1)
        trade = result.trades[0]
        self.assertEqual(trade.entry_date, bars[2].date.isoformat())
        self.assertEqual((trade.entry_price, trade.exit_price), (121, 134))
        self.assertEqual(trade.fees, 6)
        self.assertEqual(trade.net_pnl, 124)
        self.assertEqual(result.metrics['final_equity'], 10124)
        self.assertEqual(result.equity[-1]['position'], 0)

    def test_short_exact_costs(self):
        bars = bars_from([(140, 140, 140, 140), (130, 130, 130, 130),
                          (120, 120, 115, 115), (110, 110, 105, 105)])
        trade = backtest(bars, config()).trades[0]
        self.assertEqual(trade.direction, '空')
        self.assertEqual((trade.entry_price, trade.exit_price), (119, 106))
        self.assertEqual(trade.net_pnl, 124)

    def test_intrabar_stop(self):
        bars = bars_from([(100, 100, 100, 100), (110, 110, 110, 110),
                          (120, 125, 100, 125), (130, 130, 130, 130)])
        trade = backtest(bars, config()).trades[0]
        self.assertEqual(trade.reason, '止损')
        self.assertAlmostEqual(trade.exit_price, 107.9)
        self.assertEqual(trade.entry_date, trade.exit_date)

    def test_gap_stop_uses_open(self):
        bars = bars_from([(100, 100, 100, 100), (110, 110, 110, 110),
                          (120, 125, 120, 125), (90, 95, 85, 92)])
        trade = backtest(bars, config()).trades[0]
        self.assertEqual(trade.reason, '止损')
        self.assertEqual(trade.exit_price, 89)

    def test_signal_reversal(self):
        bars = bars_from([(100, 100, 100, 100), (110, 110, 110, 110),
                          (120, 120, 109, 109), (114, 114, 110, 110),
                          (109, 109, 105, 105)])
        result = backtest(bars, config())
        self.assertEqual([t.direction for t in result.trades], ['多', '空'])
        self.assertEqual(result.trades[0].reason, '信号反转')
        self.assertEqual(result.trades[0].exit_date, result.trades[1].entry_date)

    def test_future_prices_do_not_change_past_equity(self):
        bars = demo_bars(100)
        changed = bars[:70] + [replace(b, open=b.open * 2, high=b.high * 2,
                                       low=b.low * 2, close=b.close * 2) for b in bars[70:]]
        self.assertEqual(backtest(bars, Config()).equity[:70],
                         backtest(changed, Config()).equity[:70])

    def test_accounting_and_position_limits(self):
        result = backtest(demo_bars(), Config())
        self.assertAlmostEqual(sum(t.net_pnl for t in result.trades), result.metrics['net_profit'])
        self.assertAlmostEqual(sum(t.fees for t in result.trades), result.metrics['total_fees'])
        self.assertTrue(all(abs(p['position']) <= 20 for p in result.equity))
        self.assertEqual(result.metrics['max_drawdown'], max(p['drawdown'] for p in result.equity))

    def test_tiny_capital_does_not_trade(self):
        result = backtest(demo_bars(), config(capital=1))
        self.assertEqual(result.trades, [])
        self.assertEqual(result.metrics['final_equity'], 1)

    def test_risk_and_margin_budget_limit_quantity(self):
        bars = bars_from([(100, 100, 100, 100), (110, 110, 110, 110),
                          (120, 120, 120, 120), (120, 120, 120, 120)])
        for overrides in ({'risk_per_trade': 0.02}, {'max_margin': 0.02}):
            with self.subTest(overrides=overrides):
                cfg = config(max_contracts=100, **overrides)
                result = backtest(bars, cfg)
                quantity = result.trades[0].contracts
                risk_unit = 121 * cfg.stop_pct * 10 + 20 + 6
                self.assertLessEqual(quantity * risk_unit, cfg.capital * cfg.risk_per_trade)
                self.assertLessEqual(quantity * (121 * 10 * cfg.margin_rate + 3), cfg.capital * cfg.max_margin)

    def test_drawdown_halts_after_stop_closes_position(self):
        bars = bars_from([(100, 100, 100, 100), (110, 110, 110, 110),
                          (120, 125, 100, 125), (130, 135, 130, 135),
                          (140, 145, 140, 145)])
        result = backtest(bars, config(max_drawdown=0.01))
        self.assertTrue(result.metrics['halted'])
        self.assertEqual(len(result.trades), 1)
        self.assertTrue(result.events)
        self.assertTrue(all(p['position'] == 0 for p in result.equity[2:]))

    def test_open_margin_call_halts(self):
        bars = bars_from([(100, 100, 100, 100), (110, 110, 110, 110),
                          (120, 125, 120, 125), (1, 2, 1, 2)])
        result = backtest(bars, config(capital=1000, risk_per_trade=0.9,
                                      stop_pct=0.5, max_drawdown=0.99))
        self.assertEqual(result.trades[0].reason, '保证金不足')
        self.assertTrue(result.metrics['halted'])
        self.assertLess(result.metrics['final_equity'], 0)
        self.assertIsNone(result.metrics['annualized_return'])

    def test_invalid_configurations(self):
        for values in ({'capital': 0}, {'capital': math.nan}, {'commission': -1},
                       {'slippage_ticks': -1}, {'fast': 2, 'slow': 2},
                       {'fast': 1.5}, {'margin_rate': 1}, {'max_contracts': 0}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                config(**values).validate()

    def test_insufficient_or_unsorted_bars(self):
        for bars in (demo_bars(2), list(reversed(demo_bars(40)))):
            with self.assertRaises(ValueError):
                backtest(bars, Config())

    def test_projection(self):
        result = target_projection(200000, 1000000, 5)
        rate = result['required_annual_return']
        self.assertAlmostEqual(200000 * (1 + rate) ** 5, 1200000)
        for values in ((0, 1, 1), (1, -1, 1), (1, 1, math.inf), (1, 1, 0)):
            with self.assertRaises(ValueError):
                target_projection(*values)


class DataAndCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)

    def test_csv_round_trip(self):
        bars = demo_bars(50)
        save_bars(bars, self.path / 'bars.csv')
        self.assertEqual(load_csv(self.path / 'bars.csv'), bars)

    def test_invalid_csv(self):
        samples = ['date,close\n', 'date,open,high,low,close\n',
                   'date,open,high,low,close\n2024-01-01,1,2,0,1\n',
                   'date,open,high,low,close\n2024-01-01,nan,2,1,1\n',
                   'date,open,high,low,close\n2024-01-01,3,2,1,1\n',
                   'date,open,high,low,close\n2024-01-01,1,2,1,1\n2024-01-01,1,2,1,1\n',
                   'date,open,high,low,close\n2024-01-01T00:00:00+08:00,1,2,1,1\n']
        for sample in samples:
            with self.subTest(sample=sample):
                path = self.path / 'invalid.csv'
                path.write_text(sample, encoding='utf-8')
                with self.assertRaises(ValueError):
                    load_csv(path)

    def test_export_empty_trades_keeps_headers(self):
        export_result(backtest(demo_bars(), config(capital=1)), self.path)
        with (self.path / 'trades.csv').open(encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            self.assertIn('net_pnl', reader.fieldnames)
            self.assertEqual(list(reader), [])

    def cli(self, *args):
        return subprocess.run([sys.executable, '-m', 'quant_platform', *args],
                              cwd=Path(__file__).resolve().parents[1],
                              capture_output=True, text=True, encoding='utf-8',
                              env=dict(os.environ, PYTHONIOENCODING='utf-8'), timeout=30)

    def test_cli_generate_backtest_export(self):
        path = self.path / '行情.csv'
        generated = self.cli('demo', '--output', str(path))
        self.assertEqual(generated.returncode, 0, generated.stderr)
        output = self.path / '结果'
        run = self.cli('backtest', '--csv', str(path), '--output', str(output))
        self.assertEqual(run.returncode, 0, run.stderr)
        summary = json.loads((output / 'summary.json').read_text(encoding='utf-8'))
        self.assertEqual(summary['metrics'], backtest(load_csv(path), Config()).metrics)
        for name, count in [('trades.csv', summary['metrics']['trade_count']), ('equity.csv', 900)]:
            with (output / name).open(encoding='utf-8-sig', newline='') as f:
                self.assertEqual(len(list(csv.DictReader(f))), count)

    def test_cli_target(self):
        run = self.cli('target', '--capital', '200000', '--profit', '1000000', '--years', '5')
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertAlmostEqual(json.loads(run.stdout)['required_annual_return'], 0.4309690811)

    def test_cli_invalid_input_returns_error(self):
        for args in [('backtest', '--capital', '-1'), ('target', '--years', '0'),
                     ('backtest', '--csv', str(self.path / 'missing.csv'))]:
            with self.subTest(args=args):
                run = self.cli(*args)
                self.assertEqual(run.returncode, 1)
                self.assertIn('错误', run.stderr)
                self.assertNotIn('Traceback', run.stderr)


class GuiTests(unittest.TestCase):
    def test_render_backtest_projection_import_and_export(self):
        import tkinter as tk
        from unittest.mock import patch
        from quant_platform.gui import Application

        root = tk.Tk()
        self.addCleanup(root.destroy)
        app = Application(root, online=False)
        root.update()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            save_bars(demo_bars(100), path / 'input.csv')
            with patch('quant_platform.gui.filedialog.askopenfilename', return_value=str(path / 'input.csv')):
                app.import_data()
            self.assertEqual(len(app.bars), 100)
            app.run()
            app.project()
            root.update()
            self.assertIsNotNone(app.result)
            self.assertEqual(len(app.table.get_children()), len(app.result.trades))
            self.assertTrue(app.canvas.find_all())
            self.assertIn('83.84%', app.projection.get())
            self.assertEqual(app.inputs['capital'].get(), '50000')
            self.assertEqual(app.inputs['multiplier'].get(), '60')
            app.symbol.set('CJ2705')
            self.assertEqual(app.inputs['multiplier'].get(), '5')
            app.symbol.set('JM2701')
            self.assertEqual(app.inputs['multiplier'].get(), '60')
            self.assertEqual(app.inputs['tick_size'].get(), '0.5')
            self.assertFalse(app.verified.get())
            with patch('quant_platform.gui.filedialog.askdirectory', return_value=tmp), \
                    patch('quant_platform.gui.messagebox.showinfo') as info:
                app.export()
                info.assert_called_once()
            self.assertTrue((path / 'summary.json').is_file())
            self.assertTrue((path / 'trades.csv').is_file())
            self.assertTrue((path / 'equity.csv').is_file())


if __name__ == '__main__':
    unittest.main()
