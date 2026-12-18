import tkinter as tk
from tkinter import ttk
from .annotations import breakout_markers


class MarketChart(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        toolbar = ttk.Frame(self)
        toolbar.pack(fill='x', pady=(0, 6))
        self.mode = tk.StringVar(value='5分钟K线')
        self.count = tk.StringVar(value='60')
        for label in ('5分钟K线', '5分钟收盘走势'):
            ttk.Radiobutton(toolbar, text=label, variable=self.mode, value=label, command=self.draw).pack(side='left', padx=(0, 12))
        ttk.Label(toolbar, text='显示根数').pack(side='left')
        box = ttk.Combobox(toolbar, textvariable=self.count, values=['30', '60', '120'], width=5, state='readonly')
        box.pack(side='left', padx=8)
        box.bind('<<ComboboxSelected>>', lambda _: self.draw())
        self.overlays = []
        self.empty_reason = '等待该合约的分钟行情…'
        self.legend = tk.StringVar(value='▲ 多条件/空退出  ▼ 空条件/多退出 · 历史收盘突破条件，成交需确认')
        ttk.Label(self, textvariable=self.legend, wraplength=1000).pack(anchor='w')
        self.canvas = tk.Canvas(self, bg='#101c2e', highlightthickness=0, height=260)
        self.canvas.pack(fill='both', expand=True)
        self.info = tk.StringVar(value='移动鼠标查看时间及开高低收；滚轮调整显示范围')
        ttk.Label(self, textvariable=self.info).pack(anchor='w', pady=4)
        self.symbol, self.bars, self.quote = '', [], None
        self.visible = []
        self.canvas.bind('<Configure>', lambda _: self.draw())
        self.canvas.bind('<Motion>', self.hover)
        self.canvas.bind('<Leave>', lambda _: self.canvas.delete('crosshair'))
        self.canvas.bind('<MouseWheel>', self.zoom)

    def set_data(self, symbol, bars, quote, overlays=None, empty_reason=None):
        self.symbol, self.bars, self.quote = symbol, bars, quote
        self.overlays = overlays or []
        self.empty_reason = empty_reason or '等待该合约的分钟行情…'
        self.info.set(f'{symbol} · 已完成5分钟行情 · ' + (f'最新报价时间 {quote.timestamp:%m-%d %H:%M:%S}' if quote else '报价连接中断，显示历史K线'))
        self.draw()

    def zoom(self, event):
        self.count.set(str(max(20, min(150, int(self.count.get()) + (-10 if event.delta > 0 else 10)))))
        self.draw()

    def draw(self):
        c = self.canvas
        c.delete('all')
        self.visible = self.bars[-int(self.count.get()):]
        w, h = max(c.winfo_width(), 240), max(c.winfo_height(), 170)
        c.create_text(16, 20, text=f'{self.symbol} / {self.mode.get()} / 已完成K线', fill='#e2e8f0', anchor='w', tags='title')
        if not self.visible:
            c.create_text(20, 65, text=self.empty_reason, fill='#94a3b8', anchor='w', tags='empty')
            return
        lo, hi = min(b.low for b in self.visible), max(b.high for b in self.visible)
        if self.quote:
            lo, hi = min(lo, self.quote.price), max(hi, self.quote.price)
        pad = max((hi-lo)*0.16, 0.5)
        lo, hi = lo-pad, hi+pad
        self.left, self.right, self.top, self.bottom = 80, w-85, 45, h-35
        self.step = (self.right-self.left)/len(self.visible)
        def y(value):
            return self.bottom-(value-lo)/(hi-lo)*(self.bottom-self.top)
        for i in range(5):
            value = lo+(hi-lo)*i/4
            yy = y(value)
            c.create_line(self.left, yy, self.right, yy, fill='#233249', dash=(3, 5))
            c.create_text(self.left-8, yy, text=f'{value:,.2f}', fill='#94a3b8', anchor='e')
        points = []
        for i, bar in enumerate(self.visible):
            x = self.left+(i+0.5)*self.step
            color = '#fb7185' if bar.close >= bar.open else '#34d399'
            if self.mode.get() == '5分钟K线':
                c.create_line(x, y(bar.high), x, y(bar.low), fill=color, tags='wick')
                half = max(1, self.step*0.3)
                a, b = sorted((y(bar.open), y(bar.close)))
                c.create_rectangle(x-half, a, x+half, max(b, a+1), fill=color, outline=color, tags='candle')
            points.extend((x, y(bar.close)))
        offset = len(self.bars)-len(self.visible)
        for marker in breakout_markers(self.bars):
            index = marker.index-offset
            if not 0 <= index < len(self.visible):
                continue
            bar = self.visible[index]
            x = self.left+(index+0.5)*self.step
            yy = y(bar.low) if marker.side == 1 else y(bar.high)
            yy += 10 if marker.side == 1 else -10
            color = '#fb7185' if marker.side == 1 else '#34d399'
            c.create_polygon(x, yy-5*marker.side, x-4, yy+4*marker.side, x+4, yy+4*marker.side,
                             fill=color, tags=('signal', f'signal_{index}'))
            c.tag_bind(f'signal_{index}', '<Enter>', lambda _, m=marker, b=bar: self.info.set(f'{self.symbol} {b.date:%m-%d %H:%M} {m.label}：收盘突破前20根区间；历史条件标记'))
        levels = list(self.overlays)
        if len(self.bars) >= 21:
            prior = self.bars[-21:-1]
            levels += [('突破多/空退出', max(b.high for b in prior), '#fb7185'),
                       ('突破空/多退出', min(b.low for b in prior), '#34d399')]
        outside = []
        label_ys = []
        for label, price, color in levels:
            if not lo <= price <= hi:
                outside.append(f'{label} {price:,.2f}（图外）')
                continue
            yy = y(price)
            c.create_line(self.left, yy, self.right, yy, fill=color, dash=(6, 5), tags='plan_level')
            text_y = yy-9
            while any(abs(text_y-prev)<14 for prev in label_ys):
                text_y += 15
            text_y = max(self.top+6, min(self.bottom-6, text_y))
            label_ys.append(text_y)
            c.create_text(self.left+6, text_y, text=f'{label} {price:,.2f}', fill=color, anchor='w', tags='plan_label')
        self.legend.set('▲ 多条件/空退出  ▼ 空条件/多退出 · 历史条件，需确认' + (' | '+' / '.join(outside) if outside else ''))
        if self.mode.get() != '5分钟K线' and len(points) >= 4:
            c.create_line(*points, fill='#5eead4', width=2, tags='price_line')
        for i in sorted({0, len(self.visible)//2, len(self.visible)-1}):
            c.create_text(self.left+(i+0.5)*self.step, h-15, text=self.visible[i].date.strftime('%m-%d %H:%M'), fill='#94a3b8')
        if self.quote:
            yy = y(self.quote.price)
            c.create_line(self.left, yy, self.right, yy, fill='#fbbf24', dash=(4, 4), tags='latest')
            c.create_text(self.right+6, yy, text=f'{self.quote.price:,.2f}', fill='#fbbf24', anchor='w', tags='latest')

    def hover(self, event):
        if not self.visible or not self.left <= event.x <= self.right:
            return
        i = min(len(self.visible)-1, max(0, int((event.x-self.left)/self.step)))
        bar = self.visible[i]
        self.info.set(f'{self.symbol}  {bar.date:%Y-%m-%d %H:%M}  开 {bar.open:,.2f}  高 {bar.high:,.2f}  低 {bar.low:,.2f}  收 {bar.close:,.2f}  振幅 {(bar.high-bar.low)/bar.open:.2%}')
        self.canvas.delete('crosshair')
        x = self.left+(i+0.5)*self.step
        self.canvas.create_line(x, self.top, x, self.bottom, fill='#64748b', dash=(3, 3), tags='crosshair')
