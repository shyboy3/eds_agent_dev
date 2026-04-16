import tkinter as tk
from tkinter import ttk

PERIODIC_LAYOUT = [
    ('H', 0, 0), ('He', 0, 17),
    ('Li', 1, 0), ('Be', 1, 1), ('B', 1, 12), ('C', 1, 13), ('N', 1, 14), ('O', 1, 15), ('F', 1, 16), ('Ne', 1, 17),
    ('Na', 2, 0), ('Mg', 2, 1), ('Al', 2, 12), ('Si', 2, 13), ('P', 2, 14), ('S', 2, 15), ('Cl', 2, 16), ('Ar', 2, 17),
    ('K', 3, 0), ('Ca', 3, 1), ('Sc', 3, 2), ('Ti', 3, 3), ('V', 3, 4), ('Cr', 3, 5), ('Mn', 3, 6), ('Fe', 3, 7), ('Co', 3, 8), ('Ni', 3, 9), ('Cu', 3, 10), ('Zn', 3, 11), ('Ga', 3, 12), ('Ge', 3, 13), ('As', 3, 14), ('Se', 3, 15), ('Br', 3, 16), ('Kr', 3, 17),
    ('Rb', 4, 0), ('Sr', 4, 1), ('Y', 4, 2), ('Zr', 4, 3), ('Nb', 4, 4), ('Mo', 4, 5), ('Tc', 4, 6), ('Ru', 4, 7), ('Rh', 4, 8), ('Pd', 4, 9), ('Ag', 4, 10), ('Cd', 4, 11), ('In', 4, 12), ('Sn', 4, 13), ('Sb', 4, 14), ('Te', 4, 15), ('I', 4, 16), ('Xe', 4, 17),
    ('Cs', 5, 0), ('Ba', 5, 1), ('La', 5, 2), ('Hf', 5, 3), ('Ta', 5, 4), ('W', 5, 5), ('Re', 5, 6), ('Os', 5, 7), ('Ir', 5, 8), ('Pt', 5, 9), ('Au', 5, 10), ('Hg', 5, 11), ('Tl', 5, 12), ('Pb', 5, 13), ('Bi', 5, 14),
    ('Ce', 7, 3), ('Pr', 7, 4), ('Nd', 7, 5), ('Pm', 7, 6), ('Sm', 7, 7), ('Eu', 7, 8), ('Gd', 7, 9), ('Tb', 7, 10), ('Dy', 7, 11), ('Ho', 7, 12), ('Er', 7, 13), ('Tm', 7, 14), ('Yb', 7, 15), ('Lu', 7, 16),
    ('Ac', 8, 2), ('Th', 8, 3), ('Pa', 8, 4), ('U', 8, 5),
]


class PeriodicTableDialog(tk.Toplevel):
    def __init__(self, master, target_elements=None, background_elements=None, hint_elements=None):
        tk.Toplevel.__init__(self, master)
        self.title('Select Elements')
        self.transient(master)
        self.grab_set()
        self.result = None
        self.target_elements = set(target_elements or [])
        self.background_elements = set(background_elements or [])
        self.hint_elements = set(hint_elements or [])
        self._buttons = {}
        self._build_ui()

    def _state_for(self, element):
        if element in self.target_elements:
            return 'target'
        if element in self.background_elements:
            return 'background'
        return 'none'

    def _apply_state(self, button, element):
        state = self._state_for(element)
        if state == 'target':
            button.configure(background='#1d4ed8', foreground='white')
        elif state == 'background':
            button.configure(background='#6b7280', foreground='white')
        elif element in self.hint_elements:
            button.configure(background='#dbeafe', foreground='black')
        else:
            button.configure(background='SystemButtonFace', foreground='black')

    def _cycle(self, element):
        state = self._state_for(element)
        if state == 'none':
            self.target_elements.add(element)
            self.background_elements.discard(element)
        elif state == 'target':
            self.target_elements.discard(element)
            self.background_elements.add(element)
        else:
            self.background_elements.discard(element)
        self._apply_state(self._buttons[element], element)
        self._refresh_summary()

    def _refresh_summary(self):
        self.summary_var.set('Target: {0}    Background: {1}'.format(', '.join(sorted(self.target_elements)) or '-', ', '.join(sorted(self.background_elements)) or '-'))

    def _build_ui(self):
        top = ttk.Frame(self)
        top.pack(fill='x', padx=8, pady=8)
        ttk.Label(top, text='Click an element to cycle: none → target → background. Metadata hints are light blue.').pack(anchor='w')
        self.summary_var = tk.StringVar(value='')
        ttk.Label(top, textvariable=self.summary_var).pack(anchor='w', pady=(6, 0))
        grid = ttk.Frame(self)
        grid.pack(fill='both', expand=True, padx=8, pady=8)
        for symbol, row, col in PERIODIC_LAYOUT:
            btn = tk.Button(grid, text=symbol, width=4, command=lambda s=symbol: self._cycle(s))
            btn.grid(row=row, column=col, padx=1, pady=1, sticky='nsew')
            self._buttons[symbol] = btn
            self._apply_state(btn, symbol)
        for col in range(18):
            grid.grid_columnconfigure(col, weight=1)
        controls = ttk.Frame(self)
        controls.pack(fill='x', padx=8, pady=(0, 8))
        ttk.Button(controls, text='Clear', command=self._clear).pack(side='left')
        ttk.Button(controls, text='Cancel', command=self._cancel).pack(side='right')
        ttk.Button(controls, text='Apply', command=self._apply).pack(side='right', padx=(0, 6))
        self._refresh_summary()

    def _clear(self):
        self.target_elements.clear()
        self.background_elements.clear()
        for symbol, button in self._buttons.items():
            self._apply_state(button, symbol)
        self._refresh_summary()

    def _apply(self):
        self.result = {
            'target_elements': sorted(self.target_elements),
            'background_elements': sorted(self.background_elements),
        }
        self.destroy()

    def _cancel(self):
        self.result = None
        self.destroy()
