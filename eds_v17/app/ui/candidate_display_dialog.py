
import tkinter as tk
from tkinter import ttk

class CandidateDisplayDialog(tk.Toplevel):
    def __init__(self, master, target_elements, background_elements, mode_by_element=None):
        super().__init__(master)
        self.title("Candidate display modes")
        self.resizable(True, True)
        self.result = None
        self.mode_by_element = dict(mode_by_element or {})
        self._vars = {}

        frm = ttk.Frame(self)
        frm.pack(fill='both', expand=True, padx=10, pady=10)

        ttk.Label(frm, text="Set how candidate X-ray lines are shown on the raw spectrum for each element.").pack(anchor='w', pady=(0, 8))

        sections = [
            ("Target elements", list(target_elements or [])),
            ("Background elements", list(background_elements or [])),
        ]

        for title, elements in sections:
            box = ttk.Labelframe(frm, text=title)
            box.pack(fill='x', pady=(0, 8))
            if not elements:
                ttk.Label(box, text="(none)").grid(row=0, column=0, sticky='w', padx=6, pady=4)
                continue
            for r, element in enumerate(elements):
                ttk.Label(box, text=element, width=8).grid(row=r, column=0, sticky='w', padx=6, pady=3)
                var = tk.StringVar(value=self.mode_by_element.get(element, 'major'))
                self._vars[element] = var
                ttk.Radiobutton(box, text='major', variable=var, value='major').grid(row=r, column=1, sticky='w', padx=2, pady=2)
                ttk.Radiobutton(box, text='all (family)', variable=var, value='all').grid(row=r, column=2, sticky='w', padx=2, pady=2)

        quick = ttk.Frame(frm)
        quick.pack(fill='x', pady=(2, 8))
        ttk.Button(quick, text='All major', command=lambda: self._set_all('major')).pack(side='left')
        ttk.Button(quick, text='All all(family)', command=lambda: self._set_all('all')).pack(side='left', padx=6)

        btns = ttk.Frame(frm)
        btns.pack(fill='x')
        ttk.Button(btns, text='Apply', command=self._on_apply).pack(side='right')
        ttk.Button(btns, text='Cancel', command=self.destroy).pack(side='right', padx=6)

        self.transient(master)
        self.grab_set()

    def _set_all(self, value):
        for var in self._vars.values():
            var.set(value)

    def _on_apply(self):
        self.result = {element: var.get() for element, var in self._vars.items()}
        self.destroy()
