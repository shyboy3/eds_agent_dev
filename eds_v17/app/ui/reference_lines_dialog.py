import tkinter as tk
from tkinter import ttk

from app.services.analysis.line_candidate_service import REFERENCE_LINES


class ReferenceLinesDialog(tk.Toplevel):
    def __init__(self, master, elements, energy_range=None, current_overrides=None):
        tk.Toplevel.__init__(self, master)
        self.title('Reference line selection')
        self.geometry('520x420')
        self.transient(master)
        self.grab_set()
        self.result = None
        self._vars = {}
        current_overrides = current_overrides or {}
        axis_min, axis_max = energy_range if energy_range else (None, None)

        wrapper = ttk.Frame(self)
        wrapper.pack(fill='both', expand=True, padx=10, pady=10)
        ttk.Label(
            wrapper,
            text='Choose one reference line for each selected element.\n'
                 'The pipeline will keep that line as the anchor and use lines at equal or lower energy for assignment.',
            wraplength=480,
            justify='left'
        ).pack(anchor='w', pady=(0, 10))

        canvas = tk.Canvas(wrapper, highlightthickness=0)
        scroll = ttk.Scrollbar(wrapper, orient='vertical', command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.create_window((0, 0), window=inner, anchor='nw')
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')

        for row, element in enumerate(elements):
            lines = []
            for el, ln, energy in REFERENCE_LINES:
                if el != element:
                    continue
                if axis_min is not None and not (axis_min <= energy <= axis_max):
                    continue
                lines.append((ln, energy))
            lines = sorted(lines, key=lambda t: t[1], reverse=True)
            if not lines:
                continue
            ttk.Label(inner, text=element, width=8).grid(row=row, column=0, sticky='w', padx=(0, 8), pady=4)
            display = [f'{ln} ({energy:.3f} keV)' for ln, energy in lines]
            line_lookup = {f'{ln} ({energy:.3f} keV)': ln for ln, energy in lines}
            chosen = current_overrides.get(element, lines[0][0])
            chosen_display = next((k for k, v in line_lookup.items() if v == chosen), display[0])
            var = tk.StringVar(value=chosen_display)
            combo = ttk.Combobox(inner, textvariable=var, state='readonly', values=display, width=28)
            combo.grid(row=row, column=1, sticky='ew', pady=4)
            self._vars[element] = (var, line_lookup)

        buttons = ttk.Frame(self)
        buttons.pack(fill='x', padx=10, pady=10)
        ttk.Button(buttons, text='Apply', command=self._apply).pack(side='right', padx=4)
        ttk.Button(buttons, text='Cancel', command=self.destroy).pack(side='right', padx=4)

    def _apply(self):
        overrides = {}
        for element, (var, lookup) in self._vars.items():
            overrides[element] = lookup.get(var.get(), '')
        self.result = overrides
        self.destroy()
