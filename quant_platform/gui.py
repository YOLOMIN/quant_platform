from __future__ import annotations

import queue
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from .engine import Config, backtest, demo_bars, export_result, load_csv, target_projection
from .market import CONTRACTS, SYMBOLS, fetch_history, fetch_minutes, fetch_quotes
from .charts import MarketChart
from .signals import analyze

LABELS = {
    'capital': '初始本金（元）', 'fast': '短均线周期', 'slow': '长均线周期',
    'multiplier': '合约乘数', 'margin_rate': '保证金比例', 'commission': '单边每手手续费',
    'tick_size': '最小变动价位', 'slippage_ticks': '单边滑点（跳）', 'risk_per_trade': '单笔风险比例',
    'stop_pct': '价格止损比例', 'max_margin': '最大保证金占比', 'max_drawdown': '回撤熔断比例',
    'max_contracts': '最大持仓手数',
}
BG, CARD, FG, MUTED, ACCENT = '#0b1120', '#142137', '#e2e8f0', '#94a3b8', '#5eead4'


class Application:
    def __init__(self, root, online=True):
        self.root, self.online = root, online
        self.result, self.bars = None, []
        self.messages = queue.Queue()
        self.busy = self.history_busy = False
        self.quotes = {}
        self.minute_bars = {}
        self.minute_updated = None
        self.verified = tk.BooleanVar(value=False)
        self.refresh_id = None
        root.title('QUANT DESK | 期货量化工作台')
        root.geometry('1440x960')
        root.minsize(1120, 780)
        root.configure(bg=BG)
        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('.', background=BG, foreground=FG, font=('Microsoft YaHei UI', 10))
        style.configure('TFrame', background=BG)
        style.configure('TLabel', background=BG, foreground=MUTED)
        style.configure('TLabelframe', background=BG, bordercolor='#26344b')
        style.configure('TLabelframe.Label', background=BG, foreground=FG)
        style.configure('TButton', background='#1e2d44', foreground=FG, padding=(10, 6), borderwidth=0)
        style.map('TButton', background=[('active', '#304564')])
        style.configure('Accent.TButton', background='#14b8a6', foreground='#052e2b')
        style.map('Accent.TButton', background=[('active', '#2dd4bf')])
        style.configure('TEntry', fieldbackground='#152238', foreground=FG, insertcolor=FG, padding=4)
        style.configure('TCombobox', fieldbackground='#152238', background=CARD, foreground=FG, arrowcolor=MUTED)
        style.map('TCombobox', fieldbackground=[('readonly', '#152238')], foreground=[('readonly', FG)])
        style.configure('Treeview', background='#111d30', fieldbackground='#111d30', foreground=FG, rowheight=29, borderwidth=0)
        style.configure('Treeview.Heading', background='#1b2940', foreground=MUTED, padding=7)
        style.map('Treeview', background=[('selected', '#254668')])
        style.configure('TNotebook', background=BG, borderwidth=0)
        style.configure('TNotebook.Tab', background=CARD, foreground=MUTED, padding=(18, 8))
        style.map('TNotebook.Tab', background=[('selected', '#253852')], foreground=[('selected', ACCENT)])
        outer = ttk.Frame(root, padding=20)
        outer.pack(fill='both', expand=True)
        header = ttk.Frame(outer)
        header.pack(fill='x')
        ttk.Label(header, text='QUANT DESK', foreground=FG, font=('Segoe UI', 23, 'bold')).pack(side='left')
        ttk.Label(header, text='/  期货量化工作台', font=('Microsoft YaHei UI', 13)).pack(side='left', padx=20)
        self.connection = tk.StringVar(value='在线行情连接中…' if online else '离线测试模式')
        ttk.Label(header, textvariable=self.connection, foreground=ACCENT).pack(side='right')
        ttk.Label(outer, text='MARKET OVERVIEW  /  新浪财经网页行情 · 每 5 秒刷新 · 涨跌幅相对昨结算', font=('Microsoft YaHei UI', 9)).pack(anchor='w', pady=(16, 8))
        watch = ttk.Frame(outer)
        watch.pack(fill='x')
        self.quote_values = {}
        for symbol, name in SYMBOLS.items():
            card = self.card(watch, f'{name}  {symbol}')
            price = tk.Label(card, text='—', bg=CARD, fg=FG, font=('Segoe UI', 22, 'bold'))
            price.pack(anchor='w')
            detail = tk.Label(card, text='等待行情', bg=CARD, fg=MUTED, font=('Microsoft YaHei UI', 9))
            detail.pack(anchor='w')
            self.quote_values[symbol] = (price, detail)
            for widget in (card, *card.winfo_children()):
                widget.configure(cursor='hand2')
                widget.bind('<Button-1>', lambda _, s=symbol: self.symbol.set(s))
        toolbar = ttk.Frame(outer)
        toolbar.pack(fill='x', pady=(12, 6))
        self.symbol = tk.StringVar(value='CJ2705')
        ttk.Combobox(toolbar, textvariable=self.symbol, values=list(SYMBOLS), state='readonly', width=8).pack(side='left')
        self.symbol.trace_add('write', self.apply_contract)
        for text, command in [('加载在线历史日线', self.load_online), ('刷新报价', self.refresh_quotes), ('导入 CSV', self.import_data), ('演示数据', self.use_demo)]:
            ttk.Button(toolbar, text=text, command=command).pack(side='left', padx=(8, 0))
        self.source = tk.StringVar(value='等待在线历史日线' if online else '尚未加载数据')
        ttk.Label(outer, textvariable=self.source).pack(anchor='w')
        body = ttk.Frame(outer)
        body.pack(fill='both', expand=True, pady=12)
        settings = ttk.LabelFrame(body, text='  策略 / 合约 / 风控  ', padding=12)
        settings.pack(side='left', fill='y', padx=(0, 18))
        self.inputs = {}
        for row, (key, default) in enumerate(vars(Config()).items()):
            ttk.Label(settings, text=LABELS[key]).grid(row=row, column=0, sticky='w', pady=2)
            var = tk.StringVar(value=str(default))
            self.inputs[key] = var
            ttk.Entry(settings, textvariable=var, width=11).grid(row=row, column=1, padx=(14, 0))
        ttk.Label(settings, text='比例：0.15 = 15% · 按实际合约填写', font=('Microsoft YaHei UI', 9)).grid(row=13, columnspan=2, pady=8)
        ttk.Button(settings, text='运行策略回测', style='Accent.TButton', command=self.run).grid(row=14, columnspan=2, sticky='ew')
        ttk.Button(settings, text='导出回测结果', command=self.export).grid(row=15, columnspan=2, sticky='ew', pady=6)
        goal = ttk.LabelFrame(settings, text='  收益目标  ', padding=8)
        goal.grid(row=16, columnspan=2, sticky='ew', pady=6)
        self.target, self.years = tk.StringVar(value='1000000'), tk.StringVar(value='5')
        for row, (label, var) in enumerate((('目标净利润（元）', self.target), ('期限（年）', self.years))):
            ttk.Label(goal, text=label).grid(row=row, column=0, sticky='w')
            ttk.Entry(goal, textvariable=var, width=11).grid(row=row, column=1, pady=2)
        ttk.Button(goal, text='计算所需年化', command=self.project).grid(row=2, columnspan=2, sticky='ew', pady=4)
        self.projection = tk.StringVar()
        ttk.Label(goal, textvariable=self.projection, wraplength=270).grid(row=3, columnspan=2)
        self.inputs['capital'].set('50000')
        self.inputs['max_contracts'].set('1')
        self.inputs['max_margin'].set('0.3')
        self.apply_contract()
        ttk.Checkbutton(settings, text='已核实保证金、手续费及可用资金', variable=self.verified, command=self.update_guidance).grid(row=17, columnspan=2, pady=4)
        ttk.Label(settings, text='参考按单合约空仓计算；多合约共用资金', font=('Microsoft YaHei UI', 9)).grid(row=18, columnspan=2)
        right = ttk.Frame(body)
        right.pack(side='left', fill='both', expand=True)
        metrics = ttk.Frame(right)
        metrics.pack(fill='x', pady=(0, 12))
        self.metric_values = {}
        for key, title in [('final_equity', '账户权益 / CNY'), ('total_return', '累计收益'), ('max_drawdown', '最大回撤'), ('trade_count', '成交笔数')]:
            card = self.card(metrics, title)
            var = tk.StringVar(value='—')
            tk.Label(card, textvariable=var, bg=CARD, fg=ACCENT, font=('Segoe UI', 19, 'bold')).pack(anchor='w', pady=4)
            self.metric_values[key] = var
        self.summary = tk.StringVar(value='加载行情后运行策略，查看收益与风险表现')
        ttk.Label(right, textvariable=self.summary, wraplength=900).pack(anchor='w', pady=(0, 10))
        self.guidance = tk.StringVar(value='等待 5 分钟行情…')
        ttk.Label(right, textvariable=self.guidance, foreground=ACCENT, wraplength=900, font=('Microsoft YaHei UI', 10)).pack(anchor='w', pady=(0, 10))
        self.chart_tabs = ttk.Notebook(right)
        self.chart_tabs.pack(fill='both', expand=True)
        self.market_chart = MarketChart(self.chart_tabs)
        self.chart_tabs.add(self.market_chart, text='单合约行情 · 5分钟')
        research = ttk.Frame(self.chart_tabs)
        self.chart_tabs.add(research, text='历史日线 / 回测权益')
        self.canvas = tk.Canvas(research, bg='#101c2e', highlightthickness=0, height=190)
        self.canvas.pack(fill='both', expand=True)
        self.canvas.bind('<Configure>', lambda _: self.draw_chart())
        tabs = ttk.Notebook(right)
        tabs.pack(fill='both', expand=True, pady=(12, 0))
        trades = ttk.Frame(tabs)
        tabs.add(trades, text='逐笔成交')
        columns = ('entry', 'exit', 'direction', 'qty', 'pnl', 'reason')
        self.table = ttk.Treeview(trades, columns=columns, show='headings', height=6)
        for key, label, width in zip(columns, ('入场时间', '离场时间', '方向', '手数', '净盈亏', '离场原因'), (145, 145, 50, 50, 100, 120)):
            self.table.heading(key, text=label)
            self.table.column(key, width=width, minwidth=45)
        scroll = ttk.Scrollbar(trades, orient='vertical', command=self.table.yview)
        self.table.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y')
        self.table.pack(fill='both', expand=True)
        self.logs = tk.Text(tabs, wrap='word', font=('Microsoft YaHei UI', 10), bg='#111d30', fg=MUTED, relief='flat', padx=14, pady=10, height=6)
        tabs.add(self.logs, text='数据与风控日志')
        self.logs.insert('end', '网页行情可能延迟；报价时间超过 120 秒标记旧报价（含休市）。\n历史日线排除当日 K 线；连续合约需评估换月影响。请核对乘数、保证金与手续费。\n信号在下一根开盘执行；止损包含跳空及滑点，保证金与回撤按开盘、收盘检查。\n')
        ttk.Label(outer, text='新浪财经网页行情 / 回测与收益测算仅供研究，实际收益取决于市场及成交条件', font=('Microsoft YaHei UI', 9)).pack(anchor='w', pady=(8, 0))
        self.logs.insert('end', '交易参考：5分钟收盘突破前20根区间，ATR14×1.5止损、2R目标；该信号尚未进行独立历史绩效验证。日线回测使用双均线策略。\n报价超过30秒暂停参考，分钟数据每30秒刷新；合约保证金与手续费为待核实参数。\n')
        self.poll_id = root.after(100, self.poll_messages)
        root.bind('<Destroy>', self.on_destroy, add='+')
        if online:
            self.refresh_quotes()
            self.load_online()

    @staticmethod
    def card(parent, title):
        card = tk.Frame(parent, bg=CARD, padx=14, pady=10)
        card.pack(side='left', fill='both', expand=True, padx=(0, 8))
        tk.Label(card, text=title, bg=CARD, fg=MUTED, font=('Microsoft YaHei UI', 9)).pack(anchor='w')
        return card

    def on_destroy(self, event):
        if event.widget == self.root:
            for task in (self.poll_id, self.refresh_id):
                if task:
                    self.root.after_cancel(task)

    def refresh_quotes(self):
        if self.busy:
            return
        self.busy = True
        def worker():
            try:
                self.messages.put(('quotes', fetch_quotes()))
                if self.minute_updated is None or (datetime.now() - self.minute_updated).total_seconds() >= 30:
                    try:
                        minutes = {symbol: fetch_minutes(symbol) for symbol in SYMBOLS}
                        self.messages.put(('minutes', minutes))
                    except Exception as exc:
                        self.messages.put(('minute_error', str(exc)))
            except Exception as exc:
                self.messages.put(('quote_error', str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def load_online(self):
        if self.history_busy:
            return
        symbol = self.symbol.get()
        self.history_busy = True
        self.source.set(f'正在下载 {symbol} 历史日线…')
        def worker():
            try:
                self.messages.put(('history', (symbol, fetch_history(symbol))))
            except Exception as exc:
                self.messages.put(('history_error', str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def poll_messages(self):
        while not self.messages.empty():
            kind, payload = self.messages.get_nowait()
            if kind in ('quotes', 'quote_error'):
                self.busy = False
                if kind == 'quote_error':
                    self.connection.set('连接失败 · 保留旧报价 · 等待重试')
                    for _, detail in self.quote_values.values():
                        detail.configure(text='连接失败 · 旧报价', fg='#fbbf24')
                    self.quotes.clear()
                    self.update_guidance()
                    self.logs.insert('end', f'行情连接失败：{payload}\n')
                else:
                    self.quotes = {q.symbol: q for q in payload}
                    for quote in payload:
                        price, detail = self.quote_values[quote.symbol]
                        stale = abs((datetime.now() - quote.timestamp).total_seconds()) > 120
                        color = '#fb7185' if quote.change_pct >= 0 else '#34d399'
                        price.configure(text=f'{quote.price:,.2f}', fg=color)
                        detail.configure(text=f'{quote.change_pct:+.2%} · {quote.timestamp:%m-%d %H:%M:%S}' + (' 旧报价/休市' if stale else ''), fg='#fbbf24' if stale else color)
                    self.connection.set(f'网页行情已连接 · 本地更新 {datetime.now():%H:%M:%S}')
                    self.update_guidance()
                if self.online:
                    if self.refresh_id:
                        self.root.after_cancel(self.refresh_id)
                    self.refresh_id = self.root.after(5000, self.refresh_quotes)
            elif kind == 'minutes':
                self.minute_bars = payload
                self.minute_updated = datetime.now()
                self.update_guidance()
            elif kind == 'minute_error':
                self.minute_bars.clear()
                self.update_guidance()
                self.logs.insert('end', f'分钟行情失败：{payload}\n')
            elif kind == 'history':
                self.history_busy = False
                symbol, self.bars = payload
                self.invalidate_result()
                self.source.set(f'新浪财经 · {SYMBOLS[symbol]} · {len(self.bars)} 根已完成日线 · 截至 {self.bars[-1].date:%Y-%m-%d}')
                self.draw_chart()
            elif kind == 'history_error':
                self.history_busy = False
                self.source.set('历史行情下载失败；可重试或导入 CSV')
                self.logs.insert('end', f'历史行情下载失败：{payload}\n')
        self.update_guidance()
        self.update_market_chart()
        self.poll_id = self.root.after(100, self.poll_messages)

    def apply_contract(self, *_):
        symbol = self.symbol.get()
        if hasattr(self, 'inputs'):
            multiplier, tick = CONTRACTS[symbol]
            self.inputs['multiplier'].set(str(multiplier))
            self.inputs['tick_size'].set(str(tick))
            self.verified.set(False)
        if hasattr(self, 'guidance'):
            self.update_guidance()
        if hasattr(self, 'market_chart'):
            self.update_market_chart()
            self.chart_tabs.select(self.market_chart)

    def update_market_chart(self):
        symbol = self.symbol.get()
        bars = self.minute_bars.get(symbol, ())
        quote = self.quotes.get(symbol)
        key = (symbol, id(bars), quote)
        if key != getattr(self, '_chart_key', None):
            self._chart_key = key
            self.market_chart.set_data(symbol, bars, quote)

    def update_guidance(self):
        symbol = self.symbol.get()
        quote = self.quotes.get(symbol)
        if quote is None:
            self.guidance.set(f'{SYMBOLS[symbol]} / 等待有效报价，暂停交易参考')
            return
        try:
            result = analyze(quote, self.minute_bars.get(symbol, []), self.config(), self.verified.get())
            self.guidance.set(f'{SYMBOLS[symbol]} / {result.status}\n{result.detail}')
        except ValueError as exc:
            self.guidance.set(f'参数错误：{exc}')

    def invalidate_result(self):
        self.result = None
        self.table.delete(*self.table.get_children())
        for var in self.metric_values.values():
            var.set('—')
        self.summary.set('行情已更新，运行策略查看收益与风险表现')

    def use_demo(self):
        if self.history_busy:
            return
        self.bars = demo_bars()
        self.invalidate_result()
        self.source.set('合成演示行情 · 900 根日线')
        self.draw_chart()

    def import_data(self):
        if self.history_busy:
            return
        path = filedialog.askopenfilename(filetypes=[('行情 CSV', '*.csv')])
        if path:
            try:
                self.bars = load_csv(path)
                self.invalidate_result()
                self.source.set(f'CSV · {len(self.bars)} 根 · {path}')
                self.draw_chart()
            except (ValueError, OSError) as exc:
                messagebox.showerror('导入失败', str(exc))

    def config(self):
        return Config(**{key: int(var.get()) if key in ('fast', 'slow', 'max_contracts') else float(var.get()) for key, var in self.inputs.items()})

    def run(self):
        if self.history_busy:
            messagebox.showinfo('行情加载中', '请等待历史日线下载完成')
            return
        try:
            self.result = backtest(self.bars, self.config())
        except (ValueError, OverflowError) as exc:
            messagebox.showerror('回测失败', str(exc))
            return
        m = self.result.metrics
        self.metric_values['final_equity'].set(f"{m['final_equity']:,.2f}")
        for key in ('total_return', 'max_drawdown'):
            self.metric_values[key].set(f'{m[key]:.2%}')
        self.metric_values['trade_count'].set(str(m['trade_count']))
        annual = f"{m['annualized_return']:.2%}" if m['annualized_return'] is not None else '无法计算'
        self.summary.set(f"净利润 ¥{m['net_profit']:,.2f}  /  年化 {annual}  /  胜率 {m['win_rate']:.1%}  /  手续费 ¥{m['total_fees']:,.2f}")
        self.table.delete(*self.table.get_children())
        for t in self.result.trades:
            self.table.insert('', 'end', values=(t.entry_date[:10], t.exit_date[:10], t.direction, t.contracts, f'{t.net_pnl:,.2f}', t.reason))
        self.logs.insert('end', '\n本次风控事件：\n' + ('\n'.join(self.result.events) or '无熔断事件') + '\n')
        self.draw_chart()

    def draw_chart(self):
        c = self.canvas
        c.delete('all')
        if not self.bars:
            c.create_text(24, 28, text='等待在线行情 / 可导入 CSV 或使用演示数据', fill=MUTED, anchor='w')
            return
        values = ([self.result.config.capital] + [p['equity'] for p in self.result.equity]) if self.result else [b.close for b in self.bars]
        title = '账户权益 / CNY' if self.result else '历史收盘价 / 已完成日线'
        w, h = max(c.winfo_width(), 200), max(c.winfo_height(), 150)
        lo, hi = min(values), max(values)
        span = max(hi - lo, 1)
        c.create_text(20, 22, text=title, fill=FG, anchor='w', font=('Microsoft YaHei UI', 11, 'bold'))
        for i in range(5):
            y = 50 + i * (h - 88) / 4
            c.create_line(80, y, w - 20, y, fill='#233249', dash=(3, 5))
            c.create_text(70, y, text=f'{hi - span * i / 4:,.0f}', fill=MUTED, anchor='e')
        points = []
        for i, value in enumerate(values):
            points.extend((80 + i * (w - 100) / max(len(values) - 1, 1), h - 38 - (value - lo) / span * (h - 88)))
        if len(points) >= 4:
            c.create_line(*points, fill=ACCENT, width=2)
        c.create_text(80, h - 15, text=f'{self.bars[0].date:%Y-%m-%d}', fill=MUTED, anchor='w')
        c.create_text(w - 20, h - 15, text=f'{self.bars[-1].date:%Y-%m-%d}', fill=MUTED, anchor='e')

    def project(self):
        try:
            p = target_projection(float(self.inputs['capital'].get()), float(self.target.get()), float(self.years.get()))
            self.projection.set(f"需复合年化 {p['required_annual_return']:.2%}\n假设复投，期间不出入金。")
        except (ValueError, OverflowError) as exc:
            messagebox.showerror('参数错误', str(exc))

    def export(self):
        if self.result is None:
            messagebox.showinfo('提示', '请先运行回测')
            return
        directory = filedialog.askdirectory()
        if directory:
            try:
                export_result(self.result, directory)
                messagebox.showinfo('导出成功', '已导出 summary.json、trades.csv 和 equity.csv')
            except OSError as exc:
                messagebox.showerror('导出失败', str(exc))


def main():
    root = tk.Tk()
    Application(root)
    root.mainloop()
