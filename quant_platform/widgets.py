import tkinter as tk
from tkinter import ttk


class ScrollPage(ttk.Frame):
    def __init__(self, parent, background):
        super().__init__(parent)
        self.pack(fill='both', expand=True)
        self.canvas = tk.Canvas(self, bg=background, highlightthickness=0)
        vertical = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        horizontal = ttk.Scrollbar(self, orient='horizontal', command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        vertical.pack(side='right', fill='y')
        horizontal.pack(side='bottom', fill='x')
        self.canvas.pack(side='left', fill='both', expand=True)
        self.content = ttk.Frame(self.canvas, padding=20)
        self.window = self.canvas.create_window(0, 0, window=self.content, anchor='nw')
        self.content.bind('<Configure>', self.update_region)
        self.canvas.bind('<Configure>', self.resize)
        parent.bind('<MouseWheel>', self.wheel, add='+')

    def update_region(self, _=None):
        self.canvas.configure(scrollregion=self.canvas.bbox('all'))

    def resize(self, event):
        self.canvas.itemconfigure(self.window, width=max(event.width, 1280))
        self.update_region()

    def wheel(self, event):
        if isinstance(event.widget, (tk.Canvas, tk.Text, ttk.Treeview, ttk.Combobox)) and event.widget is not self.canvas:
            return
        self.canvas.yview_scroll(-1 if event.delta > 0 else 1, 'units')
        return 'break'
