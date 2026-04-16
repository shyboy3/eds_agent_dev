import tkinter as tk
from tkinter import ttk


class LineManagerDialog(tk.Toplevel):
    def __init__(self, master, element, lines, show_mode='major', fit_mode='major', custom_show=None, custom_fit=None):
        super().__init__(master)
        self.title(f'Line manager - {element}')
        self.resizable(True, True)
        self.result = None
        self.element = element
        self.lines = list(lines or [])
        self.show_mode_var = tk.StringVar(value=show_mode or 'major')
        self.fit_mode_var = tk.StringVar(value=fit_mode or 'major')
        self._show_vars = {}
        self._fit_vars = {}
        custom_show = set(custom_show or [])
        custom_fit = set(custom_fit or [])

        frm = ttk.Frame(self)
        frm.pack(fill='both', expand=True, padx=10, pady=10)

        mode_box = ttk.Labelframe(frm, text='Modes')
        mode_box.pack(fill='x')
        ttk.Label(mode_box, text='Show').grid(row=0, column=0, sticky='w', padx=6, pady=4)
        ttk.Combobox(mode_box, textvariable=self.show_mode_var, values=['major', 'all', 'custom'], state='readonly', width=10).grid(row=0, column=1, sticky='w', padx=6, pady=4)
        ttk.Label(mode_box, text='Fit').grid(row=0, column=2, sticky='w', padx=6, pady=4)
        ttk.Combobox(mode_box, textvariable=self.fit_mode_var, values=['major', 'all', 'custom'], state='readonly', width=10).grid(row=0, column=3, sticky='w', padx=6, pady=4)

        quick = ttk.Frame(frm)
        quick.pack(fill='x', pady=(8, 4))
        ttk.Button(quick, text='Custom = major', command=self._set_custom_major).pack(side='left')
        ttk.Button(quick, text='Custom = all', command=self._set_custom_all).pack(side='left', padx=4)
        ttk.Button(quick, text='Clear custom', command=self._clear_custom).pack(side='left')

        table_box = ttk.Labelframe(frm, text='Custom line selection')
        table_box.pack(fill='both', expand=True)
        canvas = tk.Canvas(table_box, highlightthickness=0)
        scroll = ttk.Scrollbar(table_box, orient='vertical', command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.create_window((0, 0), window=inner, anchor='nw')
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')

        ttk.Label(inner, text='Line').grid(row=0, column=0, sticky='w', padx=6, pady=4)
        ttk.Label(inner, text='Energy (keV)').grid(row=0, column=1, sticky='w', padx=6, pady=4)
        ttk.Label(inner, text='Show').grid(row=0, column=2, sticky='w', padx=6, pady=4)
        ttk.Label(inner, text='Fit').grid(row=0, column=3, sticky='w', padx=6, pady=4)
        for ridx, item in enumerate(self.lines, start=1):
            line = str(item.get('line', ''))
            energy = float(item.get('energy_keV', 0.0))
            ttk.Label(inner, text=line).grid(row=ridx, column=0, sticky='w', padx=6, pady=2)
            ttk.Label(inner, text=f'{energy:.4f}').grid(row=ridx, column=1, sticky='w', padx=6, pady=2)
            sv = tk.BooleanVar(value=(line in custom_show))
            fv = tk.BooleanVar(value=(line in custom_fit))
            self._show_vars[line] = sv
            self._fit_vars[line] = fv
            ttk.Checkbutton(inner, variable=sv).grid(row=ridx, column=2, sticky='w', padx=6, pady=2)
            ttk.Checkbutton(inner, variable=fv).grid(row=ridx, column=3, sticky='w', padx=6, pady=2)

        btns = ttk.Frame(frm)
        btns.pack(fill='x', pady=(8, 0))
        ttk.Button(btns, text='Apply', command=self._apply).pack(side='right')
        ttk.Button(btns, text='Cancel', command=self.destroy).pack(side='right', padx=6)

        self.transient(master)
        self.grab_set()

    def _major_names(self):
        out = set()
        for item in self.lines:
            line = str(item.get('line', '')).strip()
            low = line.lower()
            if low in ('ka', 'kb', 'la', 'lb', 'ma', 'mb', 'll', 'ln'):
                out.add(line)
        return out

    def _set_custom_major(self):
        major = self._major_names()
        for line, var in self._show_vars.items():
            var.set(line in major)
        for line, var in self._fit_vars.items():
            var.set(line in major)

    def _set_custom_all(self):
        for var in self._show_vars.values():
            var.set(True)
        for var in self._fit_vars.values():
            var.set(True)

    def _clear_custom(self):
        for var in self._show_vars.values():
            var.set(False)
        for var in self._fit_vars.values():
            var.set(False)

    def _apply(self):
        self.result = {
            'show_mode': self.show_mode_var.get().strip() or 'major',
            'fit_mode': self.fit_mode_var.get().strip() or 'major',
            'custom_show': [line for line, var in self._show_vars.items() if var.get()],
            'custom_fit': [line for line, var in self._fit_vars.items() if var.get()],
        }
        self.destroy()
