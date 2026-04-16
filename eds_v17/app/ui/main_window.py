import copy
import json
import os
import shutil
import tempfile
import zipfile
import html
from datetime import datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from openpyxl import Workbook

import numpy as np
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure
from matplotlib import cm, colors as mcolors
from matplotlib.lines import Line2D

from app.services.io.dataset_catalog_service import DatasetCatalogService
from app.services.visualization.spectrum_view_service import SpectrumViewService
from app.services.visualization.image_view_service import ImageViewService
from app.services.analysis.peak_detection_service import PeakDetectionService
from app.services.analysis.line_candidate_service import LineCandidateService, REFERENCE_LINES, _is_generic_major_line, _major_lines_only, _family_lines_only
from app.services.analysis.baseline_service import BaselineService
from app.services.analysis.mapping_service import MappingService
from app.services.analysis.line_profile_service import LineProfileService
from app.services.analysis.pipeline_service import PipelineService
from app.services.analysis.manual_deconv_service import ManualDeconvService
from app.services.analysis.filter_service import FilterService
from app.services.analysis.pca_denoise_service import PCADenoiseService
from app.ui.periodic_table_dialog import PeriodicTableDialog
from app.ui.line_manager_dialog import LineManagerDialog
from app.ui.candidate_display_dialog import CandidateDisplayDialog


class PlotPanel(ttk.Frame):
    def __init__(self, master, title, figsize=(10, 6), scrollable=False):
        ttk.Frame.__init__(self, master)
        self.fig = Figure(figsize=figsize, dpi=100)
        self.ax = self.fig.add_subplot(111)
        self.scrollable = bool(scrollable)
        self._canvas_widget = None
        if self.scrollable:
            self._scroll_canvas = tk.Canvas(self, highlightthickness=0)
            self._scrollbar = ttk.Scrollbar(self, orient='vertical', command=self._scroll_canvas.yview)
            self._scroll_canvas.configure(yscrollcommand=self._scrollbar.set)
            self._scroll_canvas.pack(side='top', fill='both', expand=True)
            self._scrollbar.pack(side='right', fill='y')
            self._inner = ttk.Frame(self._scroll_canvas)
            self._scroll_window = self._scroll_canvas.create_window((0, 0), window=self._inner, anchor='nw')
            self._inner.bind('<Configure>', lambda e: self._scroll_canvas.configure(scrollregion=self._scroll_canvas.bbox('all')))
            self._scroll_canvas.bind('<Configure>', lambda e: self._scroll_canvas.itemconfigure(self._scroll_window, width=e.width))
            self._scroll_canvas.bind_all('<MouseWheel>', self._on_mousewheel, add='+')
            self._scroll_canvas.bind_all('<Button-4>', self._on_mousewheel, add='+')
            self._scroll_canvas.bind_all('<Button-5>', self._on_mousewheel, add='+')
            canvas_master = self._inner
        else:
            canvas_master = self
        self.canvas = FigureCanvasTkAgg(self.fig, master=canvas_master)
        self.toolbar = NavigationToolbar2Tk(self.canvas, self, pack_toolbar=False)
        self.toolbar.update()
        self.toolbar.pack(side='bottom', fill='x')
        self._canvas_widget = self.canvas.get_tk_widget()
        self._canvas_widget.pack(side='top', fill='both', expand=True)
        self.title = title

    def clear(self):
        self.ax.clear()

    def _on_mousewheel(self, event):
        if not self.scrollable:
            return
        try:
            if getattr(event, 'num', None) == 5:
                delta = 1
            elif getattr(event, 'num', None) == 4:
                delta = -1
            else:
                delta = -1 * int(getattr(event, 'delta', 0) / 120) if getattr(event, 'delta', 0) else 0
            if delta:
                self._scroll_canvas.yview_scroll(delta, 'units')
        except Exception:
            pass

    def set_figure_height(self, inches):
        if self.scrollable:
            w, _ = self.fig.get_size_inches()
            height_in = max(float(inches), 3.0)
            self.fig.set_size_inches(w, height_in, forward=True)
            try:
                self._canvas_widget.configure(height=int(height_in * self.fig.dpi))
            except Exception:
                pass
            self.canvas.draw_idle()
            self.update_idletasks()
            try:
                self._scroll_canvas.configure(scrollregion=self._scroll_canvas.bbox('all'))
            except Exception:
                pass


class MainWindow(tk.Tk):
    def __init__(self, initial_path=None):
        tk.Tk.__init__(self)
        self.title('EDS App v18.2')
        self.geometry('1900x1120')
        self.minsize(1500, 900)

        self.catalog = DatasetCatalogService()
        self.current_path = initial_path
        self.summaries = []
        self.loaded = None
        self.current_preview = None
        self.current_baseline = None
        self.current_peaks = []
        self.current_candidates = []
        self.current_map = None
        self.current_map_meta = None
        self.current_combined_map = None
        self.generated_maps = []
        self.current_line_profile = None
        self.current_pipeline_result = None
        self.current_manual_solution = None
        self.current_display_image = None
        self.current_display_label = ''
        self.target_elements = []
        self.background_elements = []
        self.reference_overrides = {}
        self.applied_reference_overrides = {}
        self.global_reconcile_mode = tk.StringVar(value='auto')
        self.background_mode = tk.StringVar(value='auto')
        self.background_manual_ranges = ''
        self.background_apply_on_assign = tk.BooleanVar(value=True)
        self.use_raw_minus_bg_display = tk.BooleanVar(value=False)
        self.target_fit_source_var = tk.StringVar(value='Raw - Background')
        self.show_raw_spectrum_var = tk.BooleanVar(value=True)
        self.show_raw_bg_spectrum_var = tk.BooleanVar(value=False)
        self.full_manual_solution = None
        self.target_manual_solution = None
        self.quant_method_var = tk.StringVar(value='CL')
        self.quant_factor_text = ''
        self.quant_maps = []
        self.current_quant_map = None
        self.current_quant_meta = None
        self.current_quant_rgb = None
        self.current_quant_roi_table = []
        self.quant_display_mode = 'gallery'
        self.current_pca_signal = None
        self.current_pca_summary = None
        self.map_filter_enabled_var = tk.BooleanVar(value=False)
        self.map_filter_method_var = tk.StringVar(value='gaussian')
        self.map_filter_param1_var = tk.StringVar(value='1.0')
        self.map_filter_param2_var = tk.StringVar(value='')
        self.quant_filter_enabled_var = tk.BooleanVar(value=False)
        self.quant_filter_method_var = tk.StringVar(value='gaussian')
        self.quant_filter_param1_var = tk.StringVar(value='1.0')
        self.quant_filter_param2_var = tk.StringVar(value='')
        self.profile_filter_enabled_var = tk.BooleanVar(value=False)
        self.profile_filter_method_var = tk.StringVar(value='savgol')
        self.profile_filter_param1_var = tk.StringVar(value='9')
        self.profile_filter_param2_var = tk.StringVar(value='2')
        self.quant_combined_vmin_var = tk.StringVar(value='')
        self.quant_combined_vmax_var = tk.StringVar(value='')
        self.filter2d_target_var = tk.StringVar(value='element map')
        self.filter2d_enabled_var = tk.BooleanVar(value=False)
        self.filter2d_method_var = tk.StringVar(value='gaussian')
        self.filter2d_param1_var = tk.StringVar(value='1.0')
        self.filter2d_param2_var = tk.StringVar(value='')
        self.pca_enabled_var = tk.BooleanVar(value=False)
        self.pca_components_var = tk.StringVar(value='3')
        self.current_pca_signal = None
        self.current_pca_summary = None
        self.analysis_range_mode = tk.StringVar(value='full')
        self.analysis_xmin_var = tk.StringVar(value='')
        self.analysis_xmax_var = tk.StringVar(value='')
        self.use_analysis_range_assign = tk.BooleanVar(value=True)
        self.use_analysis_range_map = tk.BooleanVar(value=True)
        self.use_analysis_range_quant = tk.BooleanVar(value=True)
        self.map_exclude_lines_by_element = {}
        self.line_show_mode_by_element = {}
        self.line_fit_mode_by_element = {}
        self.custom_show_lines_by_element = {}
        self.custom_fit_lines_by_element = {}
        self.target_candidate_mode_var = tk.StringVar(value='major')
        self.background_candidate_mode_var = tk.StringVar(value='major')
        self.candidate_show_mode_by_element = {}
        self._pending_render = None
        self._pending_solve = None
        self.profile_pick_mode = False
        self._profile_points = []
        self._profile_width_source = None
        self._zoom_windows = {}
        self.current_dataset_id = None
        self._dataset_state_cache = {}
        self.profile_history = []
        self.profile_pair_history = []
        self.profile_export_choice_var = tk.StringVar(value='Latest')
        self.profile_export_choices = ['Latest']
        self._profile_plot_axes_by_choice = {}

        self._build_ui()
        if initial_path:
            self.open_file(initial_path)

    def _build_ui(self):
        self._build_toolbar()

        body = ttk.Panedwindow(self, orient='horizontal')
        body.pack(fill='both', expand=True)

        left = ttk.Panedwindow(body, orient='vertical')
        center = ttk.Frame(body)
        right = ttk.Frame(body)
        body.add(left, weight=1)
        body.add(center, weight=6)
        body.add(right, weight=2)

        # Left: datasets + generated results
        datasets_frame = ttk.Labelframe(left, text='Datasets')
        results_frame = ttk.Labelframe(left, text='Generated maps / results')
        left.add(datasets_frame, weight=4)
        left.add(results_frame, weight=2)

        self.dataset_tree = ttk.Treeview(datasets_frame, columns=('type', 'title'), show='tree headings', selectmode='browse')
        self.dataset_tree.heading('#0', text='Dataset ID')
        self.dataset_tree.heading('type', text='Type')
        self.dataset_tree.heading('title', text='Title')
        self.dataset_tree.column('#0', width=130, stretch=False)
        self.dataset_tree.column('type', width=110, stretch=False)
        self.dataset_tree.column('title', width=240, stretch=True)
        self.dataset_tree.pack(fill='both', expand=True, padx=6, pady=6)
        self.dataset_tree.bind('<<TreeviewSelect>>', self._on_select_dataset)

        self.result_tree = ttk.Treeview(results_frame, columns=('kind', 'desc'), show='tree headings', selectmode='browse')
        self.result_tree.heading('#0', text='Result ID')
        self.result_tree.heading('kind', text='Kind')
        self.result_tree.heading('desc', text='Description')
        self.result_tree.column('#0', width=110, stretch=False)
        self.result_tree.column('kind', width=90, stretch=False)
        self.result_tree.column('desc', width=220, stretch=True)
        self.result_tree.pack(fill='both', expand=True, padx=6, pady=6)
        self.result_tree.bind('<<TreeviewSelect>>', self._on_select_result)

        # Center: large plot tabs
        self.viewer_tabs = ttk.Notebook(center)
        self.viewer_tabs.pack(fill='both', expand=True)

        self.spectrum_panel = PlotPanel(self.viewer_tabs, 'Spectrum', figsize=(11, 7.2))
        self.image_panel = PlotPanel(self.viewer_tabs, 'Image', figsize=(11, 7.2))
        self.map_panel = PlotPanel(self.viewer_tabs, 'Map', figsize=(11, 7.2))
        self.quant_panel = PlotPanel(self.viewer_tabs, 'Quantification Map', figsize=(13, 8.4))
        self.profile_panel = PlotPanel(self.viewer_tabs, 'Profile', figsize=(11, 5.2), scrollable=True)

        self.viewer_tabs.add(self.spectrum_panel, text='Spectrum')
        self.viewer_tabs.add(self.image_panel, text='Image')
        self.viewer_tabs.add(self.map_panel, text='Map')
        self.viewer_tabs.add(self.quant_panel, text='Quantification Map')
        self.viewer_tabs.add(self.profile_panel, text='Profile')
        profile_ctrl = ttk.Frame(self.profile_panel)
        profile_ctrl.pack(fill='x', padx=8, pady=(6, 2))
        ttk.Label(profile_ctrl, text='Selected profile').pack(side='left')
        self.profile_export_combo = ttk.Combobox(profile_ctrl, textvariable=self.profile_export_choice_var, width=22, state='readonly', values=self.profile_export_choices)
        self.profile_export_combo.pack(side='left', padx=(6, 8))
        ttk.Button(profile_ctrl, text='Export selected profile image', command=self._export_profile_image).pack(side='left', padx=(0, 6))
        ttk.Button(profile_ctrl, text='Export selected profile data to Excel', command=self._export_profile_data_excel).pack(side='left')

        profile_filter_ctrl = ttk.Labelframe(self.profile_panel, text='Profile 1D filter (display/export)')
        profile_filter_ctrl.pack(fill='x', padx=8, pady=(2, 6))
        ttk.Checkbutton(profile_filter_ctrl, text='Enable', variable=self.profile_filter_enabled_var).grid(row=0, column=0, sticky='w', padx=4, pady=(4,2))
        self.profile_filter_method_combo_top = ttk.Combobox(profile_filter_ctrl, textvariable=self.profile_filter_method_var, width=12, state='readonly', values=['savgol','gaussian','median','mean'])
        self.profile_filter_method_combo_top.grid(row=0, column=1, sticky='w', padx=4, pady=(4,2))
        ttk.Label(profile_filter_ctrl, text='Param1').grid(row=1, column=0, sticky='w', padx=4, pady=2)
        ttk.Entry(profile_filter_ctrl, textvariable=self.profile_filter_param1_var, width=10).grid(row=1, column=1, sticky='w', padx=4, pady=2)
        ttk.Label(profile_filter_ctrl, text='Param2').grid(row=2, column=0, sticky='w', padx=4, pady=2)
        ttk.Entry(profile_filter_ctrl, textvariable=self.profile_filter_param2_var, width=10).grid(row=2, column=1, sticky='w', padx=4, pady=2)
        self.profile_filter_desc_label_top = ttk.Label(profile_filter_ctrl, text='', foreground='gray')
        self.profile_filter_desc_label_top.grid(row=3, column=0, columnspan=3, sticky='w', padx=4)
        ttk.Button(profile_filter_ctrl, text='Apply profile filter', command=self._apply_profile_filter_settings).grid(row=4, column=0, columnspan=2, sticky='ew', padx=4, pady=(4,6))

        self.image_panel.canvas.mpl_connect('button_press_event', self._on_image_canvas_click)
        self.map_panel.canvas.mpl_connect('button_press_event', self._on_map_canvas_click)
        self.quant_panel.canvas.mpl_connect('button_press_event', self._on_quant_canvas_click)
        self.spectrum_panel.canvas.mpl_connect('button_press_event', lambda e: self._on_panel_double_click(e, 'spectrum'))
        self.image_panel.canvas.mpl_connect('button_press_event', lambda e: self._on_panel_double_click(e, 'image'))
        self.map_panel.canvas.mpl_connect('button_press_event', lambda e: self._on_panel_double_click(e, 'map'))
        self.quant_panel.canvas.mpl_connect('button_press_event', lambda e: self._on_panel_double_click(e, 'quant'))
        self.profile_panel.canvas.mpl_connect('button_press_event', lambda e: self._on_panel_double_click(e, 'profile'))

        # Right: controls and details
        right_tabs = ttk.Notebook(right)
        right_tabs.pack(fill='both', expand=True)

        info_frame = ttk.Frame(right_tabs)
        elements_frame = ttk.Frame(right_tabs)
        spectrum_frame = ttk.Frame(right_tabs)
        mapping_frame = ttk.Frame(right_tabs)
        logs_frame = ttk.Frame(right_tabs)
        right_tabs.add(info_frame, text='Dataset Info')
        right_tabs.add(elements_frame, text='Elements')
        right_tabs.add(spectrum_frame, text='Spectrum')
        right_tabs.add(mapping_frame, text='Mapping / Profile')
        right_tabs.add(logs_frame, text='Logs / Peaks')

        self.info_text = tk.Text(info_frame, wrap='word')
        self.info_text.pack(fill='both', expand=True)

        self.log_text = tk.Text(logs_frame, wrap='word')
        self.log_text.pack(fill='both', expand=True)

        self.target_var = tk.StringVar(value='Target: -')
        self.background_var = tk.StringVar(value='Background: -')
        self.hints_var = tk.StringVar(value='Hints: -')
        ttk.Label(elements_frame, textvariable=self.target_var, wraplength=340).pack(anchor='w', padx=8, pady=(8, 4))
        ttk.Label(elements_frame, textvariable=self.background_var, wraplength=340).pack(anchor='w', padx=8, pady=4)
        ttk.Label(elements_frame, textvariable=self.hints_var, wraplength=340).pack(anchor='w', padx=8, pady=4)
        ttk.Button(elements_frame, text='Open periodic table', command=self._open_periodic_table).pack(anchor='w', padx=8, pady=8)
        ttk.Button(elements_frame, text='Use metadata hints as target', command=self._apply_metadata_hints_as_targets).pack(anchor='w', padx=8, pady=4)
        ttk.Button(elements_frame, text='Show candidate lines on spectrum', command=self._show_candidate_lines).pack(anchor='w', padx=8, pady=4)
        cand_group = ttk.Labelframe(elements_frame, text='Candidate line display on spectrum')
        cand_group.pack(fill='x', padx=8, pady=(2,6))
        ttk.Label(cand_group, text='Target').grid(row=0, column=0, sticky='w', padx=4, pady=2)
        ttk.Radiobutton(cand_group, text='major', variable=self.target_candidate_mode_var, value='major', command=self._show_candidate_lines).grid(row=0, column=1, sticky='w', padx=2, pady=2)
        ttk.Radiobutton(cand_group, text='all (family)', variable=self.target_candidate_mode_var, value='all', command=self._show_candidate_lines).grid(row=0, column=2, sticky='w', padx=2, pady=2)
        ttk.Label(cand_group, text='Background').grid(row=1, column=0, sticky='w', padx=4, pady=2)
        ttk.Radiobutton(cand_group, text='major', variable=self.background_candidate_mode_var, value='major', command=self._show_candidate_lines).grid(row=1, column=1, sticky='w', padx=2, pady=2)
        ttk.Radiobutton(cand_group, text='all (family)', variable=self.background_candidate_mode_var, value='all', command=self._show_candidate_lines).grid(row=1, column=2, sticky='w', padx=2, pady=2)
        ttk.Button(cand_group, text='Per-element display modes...', command=self._open_candidate_display_dialog).grid(row=2, column=0, columnspan=3, sticky='ew', padx=4, pady=(4,2))

        bg_group = ttk.Labelframe(elements_frame, text='Background correction')
        bg_group.pack(fill='x', padx=8, pady=(8,4))
        ttk.Label(bg_group, text='Mode').grid(row=0, column=0, sticky='w', padx=4, pady=(4,2))
        ttk.Combobox(bg_group, textvariable=self.background_mode, width=16, state='readonly', values=['none', 'auto', 'manual range']).grid(row=0, column=1, sticky='w', padx=4, pady=(4,2))
        ttk.Label(bg_group, text='Manual ranges (keV)').grid(row=1, column=0, sticky='w', padx=4, pady=2)
        self.background_ranges_var = tk.StringVar(value='')
        ttk.Entry(bg_group, textvariable=self.background_ranges_var, width=24).grid(row=1, column=1, sticky='w', padx=4, pady=2)
        ttk.Label(bg_group, text='Format: 0.2-0.5, 8.8-9.2', foreground='gray').grid(row=2, column=0, columnspan=2, sticky='w', padx=4)
        ttk.Checkbutton(bg_group, text='Apply correction before assign/solve', variable=self.background_apply_on_assign).grid(row=3, column=0, columnspan=2, sticky='w', padx=4, pady=(2,2))
        ttk.Button(bg_group, text='Apply background', command=self._apply_background_settings).grid(row=23, column=0, columnspan=2, sticky='ew', padx=4, pady=(4,6))

        pca_group = ttk.Labelframe(elements_frame, text='Noise reduction (PCA)')
        pca_group.pack(fill='x', padx=8, pady=(2,8))
        ttk.Checkbutton(pca_group, text='Enable PCA denoising for subsequent map generation', variable=self.pca_enabled_var).grid(row=0, column=0, columnspan=2, sticky='w', padx=4, pady=(4,2))
        ttk.Label(pca_group, text='Components').grid(row=1, column=0, sticky='w', padx=4, pady=2)
        ttk.Entry(pca_group, textvariable=self.pca_components_var, width=10).grid(row=1, column=1, sticky='w', padx=4, pady=2)
        ttk.Label(pca_group, text='Uses HyperSpy decomposition model reconstruction.', foreground='gray').grid(row=2, column=0, columnspan=2, sticky='w', padx=4)
        ttk.Button(pca_group, text='Apply PCA noise reduction', command=self._apply_pca_settings).grid(row=3, column=0, sticky='ew', padx=4, pady=(4,6))
        ttk.Button(pca_group, text='Show PCA Components', command=self._show_pca_components).grid(row=3, column=1, sticky='ew', padx=4, pady=(4,6))

        element_assign = ttk.Labelframe(elements_frame, text='Manual element-wise solve')
        element_assign.pack(fill='x', padx=8, pady=8)
        ttk.Label(element_assign, text='Element').grid(row=0, column=0, sticky='w', padx=4, pady=(4,2))
        self.current_element_var = tk.StringVar(value='')
        self.current_element_combo = ttk.Combobox(element_assign, textvariable=self.current_element_var, width=12, state='readonly')
        self.current_element_combo.grid(row=0, column=1, sticky='w', padx=4, pady=(4,2))
        self.current_element_combo.bind('<<ComboboxSelected>>', self._on_current_element_changed)
        ttk.Label(element_assign, text='Reference line').grid(row=1, column=0, sticky='w', padx=4, pady=2)
        self.current_reference_var = tk.StringVar(value='')
        self.current_reference_combo = ttk.Combobox(element_assign, textvariable=self.current_reference_var, width=14, state='readonly')
        self.current_reference_combo.grid(row=1, column=1, sticky='w', padx=4, pady=2)
        ttk.Label(element_assign, text='Show lines').grid(row=2, column=0, sticky='w', padx=4, pady=2)
        self.current_show_mode_var = tk.StringVar(value='major')
        ttk.Combobox(element_assign, textvariable=self.current_show_mode_var, width=14, state='readonly', values=['major','all','custom']).grid(row=2, column=1, sticky='w', padx=4, pady=2)
        ttk.Label(element_assign, text='Line set').grid(row=3, column=0, sticky='w', padx=4, pady=2)
        self.current_fit_mode_var = tk.StringVar(value='major')
        ttk.Combobox(element_assign, textvariable=self.current_fit_mode_var, width=14, state='readonly', values=['major','all','custom']).grid(row=3, column=1, sticky='w', padx=4, pady=2)
        ttk.Button(element_assign, text='Open line manager', command=self._open_line_manager).grid(row=4, column=0, columnspan=2, sticky='ew', padx=4, pady=(2,4))
        ttk.Label(element_assign, text='Fit lines').grid(row=5, column=0, sticky='w', padx=4, pady=2)
        ttk.Combobox(element_assign, textvariable=self.current_fit_mode_var, width=14, state='readonly', values=['major','all','custom']).grid(row=5, column=1, sticky='w', padx=4, pady=2)
        ttk.Button(element_assign, text='Clear selected element solution', command=self._clear_selected_element_solution).grid(row=6, column=0, columnspan=2, sticky='ew', padx=4, pady=2)
        ttk.Label(element_assign, text='Global reconciliation').grid(row=7, column=0, sticky='w', padx=4, pady=(6,2))
        mode_row = ttk.Frame(element_assign)
        mode_row.grid(row=7, column=1, sticky='w', padx=4, pady=(6,2))
        ttk.Radiobutton(mode_row, text='Auto', value='auto', variable=self.global_reconcile_mode).pack(side='left')
        ttk.Radiobutton(mode_row, text='Manual', value='manual', variable=self.global_reconcile_mode).pack(side='left', padx=(6,0))
        ttk.Button(element_assign, text='Set reference + assign selected element', command=self._apply_selected_element).grid(row=8, column=0, columnspan=2, sticky='ew', padx=4, pady=(6,2))
        ttk.Button(element_assign, text='Full global fitting', command=self._run_pipeline_clicked).grid(row=9, column=0, columnspan=2, sticky='ew', padx=4, pady=(2,2))
        ttk.Label(element_assign, text='Target fit source').grid(row=10, column=0, sticky='w', padx=4, pady=2)
        ttk.Combobox(element_assign, textvariable=self.target_fit_source_var, width=18, state='readonly', values=['Raw','Raw - Background']).grid(row=10, column=1, sticky='w', padx=4, pady=2)
        ttk.Button(element_assign, text='Target global fitting', command=self._run_target_global_fit).grid(row=11, column=0, columnspan=2, sticky='ew', padx=4, pady=(2,6))

        spectrum_controls = ttk.Frame(spectrum_frame)
        spectrum_controls.pack(fill='x', padx=8, pady=8)
        ttk.Label(spectrum_controls, text='Baseline window').grid(row=0, column=0, sticky='w')
        self.baseline_window_var = tk.StringVar(value='101')
        ttk.Entry(spectrum_controls, textvariable=self.baseline_window_var, width=10).grid(row=0, column=1, sticky='w', padx=4)
        ttk.Label(spectrum_controls, text='Smooth sigma').grid(row=1, column=0, sticky='w')
        self.baseline_sigma_var = tk.StringVar(value='3')
        ttk.Entry(spectrum_controls, textvariable=self.baseline_sigma_var, width=10).grid(row=1, column=1, sticky='w', padx=4)
        ttk.Label(spectrum_controls, text='Energy resolution (keV)').grid(row=2, column=0, sticky='w')
        self.energy_resolution_var = tk.StringVar(value='0.1300')
        ttk.Entry(spectrum_controls, textvariable=self.energy_resolution_var, width=10).grid(row=2, column=1, sticky='w', padx=4)
        ttk.Label(spectrum_controls, text='Resolution model').grid(row=3, column=0, sticky='w')
        self.resolution_model_var = tk.StringVar(value='constant')
        ttk.Combobox(spectrum_controls, textvariable=self.resolution_model_var, width=16, state='readonly', values=['constant','energy dependent']).grid(row=3, column=1, sticky='w', padx=4)
        ttk.Label(spectrum_controls, text='FWHM divisor').grid(row=4, column=0, sticky='w')
        self.fwhm_divisor_var = tk.StringVar(value='2.355')
        ttk.Entry(spectrum_controls, textvariable=self.fwhm_divisor_var, width=10).grid(row=4, column=1, sticky='w', padx=4)
        ttk.Label(spectrum_controls, text='Res. a (keV)').grid(row=5, column=0, sticky='w')
        self.resolution_a_var = tk.StringVar(value='0.0550')
        ttk.Entry(spectrum_controls, textvariable=self.resolution_a_var, width=10).grid(row=5, column=1, sticky='w', padx=4)
        ttk.Label(spectrum_controls, text='Res. b (keV²/keV)').grid(row=6, column=0, sticky='w')
        self.resolution_b_var = tk.StringVar(value='0.0023525')
        ttk.Entry(spectrum_controls, textvariable=self.resolution_b_var, width=10).grid(row=6, column=1, sticky='w', padx=4)
        ttk.Label(spectrum_controls, text='FWHM(E)=sqrt(a²+bE)').grid(row=7, column=0, columnspan=2, sticky='w', padx=4)
        self.energy_resolution_var.trace_add('write', self._on_peak_width_param_changed)
        self.fwhm_divisor_var.trace_add('write', self._on_peak_width_param_changed)
        self.resolution_model_var.trace_add('write', self._on_peak_width_param_changed)
        self.resolution_a_var.trace_add('write', self._on_peak_width_param_changed)
        self.resolution_b_var.trace_add('write', self._on_peak_width_param_changed)
        ttk.Label(spectrum_controls, text='Search half-window (keV)').grid(row=8, column=0, sticky='w')
        self.search_half_window_var = tk.StringVar(value='0.12')
        ttk.Entry(spectrum_controls, textvariable=self.search_half_window_var, width=10).grid(row=8, column=1, sticky='w', padx=4)
        ttk.Label(spectrum_controls, text='Deconv half-window (keV)').grid(row=9, column=0, sticky='w')
        self.deconv_half_window_var = tk.StringVar(value='0.16')
        ttk.Entry(spectrum_controls, textvariable=self.deconv_half_window_var, width=10).grid(row=9, column=1, sticky='w', padx=4)
        ttk.Label(spectrum_controls, text='Display units').grid(row=10, column=0, sticky='w')
        self.display_units_var = tk.StringVar(value='counts/channel')
        self.display_units_combo = ttk.Combobox(spectrum_controls, textvariable=self.display_units_var, width=16, state='readonly', values=['counts/channel','counts/keV','counts/eV','cps/eV','pulses/eV'])
        self.display_units_combo.grid(row=10, column=1, sticky='w', padx=4)
        self.display_units_combo.bind('<<ComboboxSelected>>', lambda e: self._schedule_render_loaded())

        ttk.Label(spectrum_controls, text='Analysis range').grid(row=11, column=0, sticky='w')
        ttk.Combobox(spectrum_controls, textvariable=self.analysis_range_mode, width=16, state='readonly', values=['full','current x-range','manual']).grid(row=11, column=1, sticky='w', padx=4)
        ttk.Label(spectrum_controls, text='Analysis E min').grid(row=12, column=0, sticky='w')
        ttk.Entry(spectrum_controls, textvariable=self.analysis_xmin_var, width=10).grid(row=12, column=1, sticky='w', padx=4)
        ttk.Label(spectrum_controls, text='Analysis E max').grid(row=13, column=0, sticky='w')
        ttk.Entry(spectrum_controls, textvariable=self.analysis_xmax_var, width=10).grid(row=13, column=1, sticky='w', padx=4)
        ttk.Button(spectrum_controls, text='Use full range', command=self._set_analysis_full_range).grid(row=14, column=0, columnspan=2, sticky='ew', pady=(2,0))
        ttk.Button(spectrum_controls, text='Use current x-range', command=self._set_analysis_current_xrange).grid(row=15, column=0, columnspan=2, sticky='ew', pady=(2,0))
        ttk.Button(spectrum_controls, text='Apply analysis range', command=self._apply_analysis_range).grid(row=16, column=0, columnspan=2, sticky='ew', pady=(2,6))
        ttk.Checkbutton(spectrum_controls, text='Use analysis range in assign', variable=self.use_analysis_range_assign).grid(row=17, column=0, columnspan=2, sticky='w')
        ttk.Checkbutton(spectrum_controls, text='Use analysis range in mapping', variable=self.use_analysis_range_map).grid(row=18, column=0, columnspan=2, sticky='w')
        ttk.Checkbutton(spectrum_controls, text='Use analysis range in quant', variable=self.use_analysis_range_quant).grid(row=19, column=0, columnspan=2, sticky='w')

        ttk.Label(spectrum_controls, text='X min').grid(row=20, column=0, sticky='w')
        self.xmin_var = tk.StringVar(value='')
        ttk.Entry(spectrum_controls, textvariable=self.xmin_var, width=10).grid(row=20, column=1, sticky='w', padx=4)
        ttk.Label(spectrum_controls, text='X max').grid(row=21, column=0, sticky='w')
        self.xmax_var = tk.StringVar(value='')
        ttk.Entry(spectrum_controls, textvariable=self.xmax_var, width=10).grid(row=21, column=1, sticky='w', padx=4)
        ttk.Label(spectrum_controls, text='Y min').grid(row=22, column=0, sticky='w')
        self.ymin_var = tk.StringVar(value='')
        ttk.Entry(spectrum_controls, textvariable=self.ymin_var, width=10).grid(row=22, column=1, sticky='w', padx=4)
        ttk.Label(spectrum_controls, text='Y max').grid(row=23, column=0, sticky='w')
        self.ymax_var = tk.StringVar(value='')
        ttk.Entry(spectrum_controls, textvariable=self.ymax_var, width=10).grid(row=23, column=1, sticky='w', padx=4)

        self.show_baseline_var = tk.BooleanVar(value=True)
        self.show_corrected_var = tk.BooleanVar(value=False)
        self.show_bg_subtracted_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(spectrum_controls, text='Show raw spectrum', variable=self.show_raw_spectrum_var, command=self._schedule_render_loaded).grid(row=24, column=0, columnspan=2, sticky='w')
        ttk.Checkbutton(spectrum_controls, text='Show corrected spectrum', variable=self.show_corrected_var, command=self._schedule_render_loaded).grid(row=25, column=0, columnspan=2, sticky='w')
        ttk.Checkbutton(spectrum_controls, text='Show raw-BG spectrum', variable=self.show_raw_bg_spectrum_var, command=self._schedule_render_loaded).grid(row=26, column=0, columnspan=2, sticky='w')
        ttk.Checkbutton(spectrum_controls, text='Show background-element line-subtracted', variable=self.show_bg_subtracted_var, command=self._schedule_render_loaded).grid(row=27, column=0, columnspan=2, sticky='w')
        ttk.Checkbutton(spectrum_controls, text='Show baseline', variable=self.show_baseline_var, command=self._schedule_render_loaded).grid(row=28, column=0, columnspan=2, sticky='w')
        ttk.Button(spectrum_controls, text='Refresh display only', command=self._schedule_render_loaded).grid(row=29, column=0, columnspan=2, sticky='ew', pady=(8, 0))

        map_controls = ttk.Frame(mapping_frame)
        map_controls.pack(fill='x', padx=8, pady=8)
        ttk.Label(map_controls, text='Element').grid(row=0, column=0, sticky='w')
        self.map_element_var = tk.StringVar(value='')
        self.map_element_combo = ttk.Combobox(map_controls, textvariable=self.map_element_var, width=10, state='readonly')
        self.map_element_combo.grid(row=0, column=1, sticky='w', padx=4)
        self.map_element_combo.bind('<<ComboboxSelected>>', self._on_map_element_changed)

        ttk.Label(map_controls, text='Line').grid(row=1, column=0, sticky='w')
        self.map_line_var = tk.StringVar(value='Kα')
        self.map_line_combo = ttk.Combobox(map_controls, textvariable=self.map_line_var, width=10, state='readonly', values=['Kα', 'Lα', 'Mα'])
        self.map_line_combo.grid(row=1, column=1, sticky='w', padx=4)

        ttk.Label(map_controls, text='Exclude line(s)').grid(row=2, column=0, sticky='w')
        self.map_exclude_var = tk.StringVar(value='')
        ttk.Entry(map_controls, textvariable=self.map_exclude_var, width=16).grid(row=2, column=1, sticky='w', padx=4)

        ttk.Label(map_controls, text='Half window (keV)').grid(row=3, column=0, sticky='w')
        self.map_window_var = tk.StringVar(value='0.06')
        ttk.Entry(map_controls, textvariable=self.map_window_var, width=10).grid(row=3, column=1, sticky='w', padx=4)

        ttk.Label(map_controls, text='Sideband gap (keV)').grid(row=4, column=0, sticky='w')
        self.map_gap_var = tk.StringVar(value='0.03')
        ttk.Entry(map_controls, textvariable=self.map_gap_var, width=10).grid(row=4, column=1, sticky='w', padx=4)

        ttk.Button(map_controls, text='Generate selected map', command=self._generate_map).grid(row=5, column=0, columnspan=2, sticky='ew', pady=(8, 0))
        ttk.Button(map_controls, text='Generate maps for all targets', command=self._generate_maps_for_all_targets).grid(row=6, column=0, columnspan=2, sticky='ew', pady=(6, 0))

        ttk.Label(map_controls, text='Scale min').grid(row=8, column=0, sticky='w')
        self.map_vmin_var = tk.StringVar(value='')
        ttk.Entry(map_controls, textvariable=self.map_vmin_var, width=10).grid(row=8, column=1, sticky='w', padx=4)
        ttk.Label(map_controls, text='Scale max').grid(row=9, column=0, sticky='w')
        self.map_vmax_var = tk.StringVar(value='')
        ttk.Entry(map_controls, textvariable=self.map_vmax_var, width=10).grid(row=9, column=1, sticky='w', padx=4)

        ttk.Button(map_controls, text='Refresh map gallery', command=self._render_map_gallery).grid(row=10, column=0, columnspan=2, sticky='ew', pady=(6, 0))
        ttk.Button(map_controls, text='Clear generated maps', command=self._clear_generated_maps).grid(row=11, column=0, columnspan=2, sticky='ew', pady=(4, 0))

        ttk.Separator(map_controls, orient='horizontal').grid(row=12, column=0, columnspan=2, sticky='ew', pady=10)

        ttk.Label(map_controls, text='Profile width (px)').grid(row=13, column=0, sticky='w')
        self.profile_width_var = tk.StringVar(value='5')
        ttk.Entry(map_controls, textvariable=self.profile_width_var, width=10).grid(row=13, column=1, sticky='w', padx=4)
        ttk.Button(map_controls, text='Pick line on image tab', command=lambda: self._start_profile_pick('image')).grid(row=14, column=0, columnspan=2, sticky='ew', pady=(8, 0))
        ttk.Button(map_controls, text='Pick line on map tab', command=lambda: self._start_profile_pick('map')).grid(row=15, column=0, columnspan=2, sticky='ew', pady=(6, 0))
        ttk.Button(map_controls, text='Horizontal center profile', command=self._profile_horizontal_center).grid(row=16, column=0, columnspan=2, sticky='ew', pady=(6, 0))
        ttk.Button(map_controls, text='Return to full map gallery', command=self._return_to_map_gallery).grid(row=17, column=0, columnspan=2, sticky='ew', pady=(6, 0))

        ttk.Separator(map_controls, orient='horizontal').grid(row=18, column=0, columnspan=2, sticky='ew', pady=10)
        quant_group = ttk.Labelframe(map_controls, text='Quantification')
        quant_group.grid(row=19, column=0, columnspan=2, sticky='ew', pady=(4,0))
        ttk.Label(quant_group, text='Method').grid(row=0, column=0, sticky='w', padx=4, pady=(4,2))
        ttk.Combobox(quant_group, textvariable=self.quant_method_var, width=14, state='readonly', values=['CL','zeta','cross_section']).grid(row=0, column=1, sticky='w', padx=4, pady=(4,2))
        ttk.Label(quant_group, text='Factors').grid(row=1, column=0, sticky='w', padx=4, pady=2)
        self.quant_factors_var = tk.StringVar(value='')
        ttk.Entry(quant_group, textvariable=self.quant_factors_var, width=20).grid(row=1, column=1, sticky='w', padx=4, pady=2)
        ttk.Label(quant_group, text='Fe=1.0,O=0.8', foreground='gray').grid(row=2, column=0, columnspan=2, sticky='w', padx=4)
        ttk.Label(quant_group, text='Combined scale min').grid(row=3, column=0, sticky='w', padx=4, pady=2)
        ttk.Entry(quant_group, textvariable=self.quant_combined_vmin_var, width=12).grid(row=3, column=1, sticky='w', padx=4, pady=2)
        ttk.Label(quant_group, text='Combined scale max').grid(row=4, column=0, sticky='w', padx=4, pady=2)
        ttk.Entry(quant_group, textvariable=self.quant_combined_vmax_var, width=12).grid(row=4, column=1, sticky='w', padx=4, pady=2)
        ttk.Button(quant_group, text='Run quantification for all elements', command=self._run_quantification).grid(row=5, column=0, columnspan=2, sticky='ew', padx=4, pady=(4,2))
        ttk.Button(quant_group, text='Pick area on quantification map', command=lambda: self._start_quant_pick('area')).grid(row=6, column=0, columnspan=2, sticky='ew', padx=4, pady=2)
        ttk.Button(quant_group, text='Pick line on quantification map', command=lambda: self._start_quant_pick('line')).grid(row=7, column=0, columnspan=2, sticky='ew', padx=4, pady=2)
        ttk.Button(quant_group, text='Return to full quant gallery', command=self._return_to_quant_gallery).grid(row=8, column=0, columnspan=2, sticky='ew', padx=4, pady=2)
        ttk.Button(quant_group, text='Clear quant maps', command=self._clear_quant_maps).grid(row=9, column=0, columnspan=2, sticky='ew', padx=4, pady=2)

        ttk.Separator(map_controls, orient='horizontal').grid(row=20, column=0, columnspan=2, sticky='ew', pady=10)
        filter2d_group = ttk.Labelframe(map_controls, text='2D filter (display only)')
        filter2d_group.grid(row=21, column=0, columnspan=2, sticky='ew', pady=(2,0))
        ttk.Label(filter2d_group, text='Apply target').grid(row=0, column=0, sticky='w', padx=4, pady=(4,2))
        self.filter2d_target_combo = ttk.Combobox(filter2d_group, textvariable=self.filter2d_target_var, width=12, state='readonly', values=['element map','quant map'])
        self.filter2d_target_combo.grid(row=0, column=1, sticky='w', padx=4, pady=(4,2))
        ttk.Checkbutton(filter2d_group, text='Enable', variable=self.filter2d_enabled_var).grid(row=1, column=0, sticky='w', padx=4, pady=2)
        ttk.Combobox(filter2d_group, textvariable=self.filter2d_method_var, width=12, state='readonly', values=['gaussian','median','mean','tv','nlm']).grid(row=1, column=1, sticky='w', padx=4, pady=2)
        ttk.Label(filter2d_group, text='Param1').grid(row=2, column=0, sticky='w', padx=4, pady=2)
        ttk.Entry(filter2d_group, textvariable=self.filter2d_param1_var, width=10).grid(row=2, column=1, sticky='w', padx=4, pady=2)
        ttk.Label(filter2d_group, text='Param2').grid(row=3, column=0, sticky='w', padx=4, pady=2)
        ttk.Entry(filter2d_group, textvariable=self.filter2d_param2_var, width=10).grid(row=3, column=1, sticky='w', padx=4, pady=2)
        self.filter2d_desc_label = ttk.Label(filter2d_group, text='', foreground='gray')
        self.filter2d_desc_label.grid(row=4, column=0, columnspan=2, sticky='w', padx=4)
        ttk.Button(filter2d_group, text='Apply 2D filter to target', command=self._apply_filter2d_settings).grid(row=5, column=0, columnspan=2, sticky='ew', padx=4, pady=(4,2))
        ttk.Button(filter2d_group, text='Export target displayed maps (PNG)', command=self._export_current_filter2d_target).grid(row=6, column=0, columnspan=2, sticky='ew', padx=4, pady=(2,6))
        ttk.Button(filter2d_group, text='Export analysis bundle (ZIP)', command=self._export_analysis_bundle).grid(row=7, column=0, columnspan=2, sticky='ew', padx=4, pady=(0,6))
        self.map_filter_method_var.trace_add('write', lambda *args: self._update_filter_help_labels())
        self.quant_filter_method_var.trace_add('write', lambda *args: self._update_filter_help_labels())
        self.profile_filter_method_var.trace_add('write', lambda *args: self._update_filter_help_labels())
        self.filter2d_method_var.trace_add('write', lambda *args: self._update_filter_help_labels())
        self.filter2d_target_var.trace_add('write', self._sync_filter2d_controls_from_target)
        self._sync_filter2d_controls_from_target()
        self._update_filter_help_labels()

        self.map_status_var = tk.StringVar(value='No map generated')
        ttk.Label(mapping_frame, textvariable=self.map_status_var, wraplength=340).pack(anchor='w', padx=8, pady=(0, 8))

        self.logs_text = tk.Text(logs_frame, wrap='word', height=10)
        self.logs_text.pack(fill='both', expand=True, padx=8, pady=(8, 4))
        self.peaks_text = tk.Text(logs_frame, wrap='word', height=12)
        self.peaks_text.pack(fill='both', expand=True, padx=8, pady=(4, 8))

    def _build_toolbar(self):
        top = ttk.Frame(self)
        top.pack(fill='x')
        ttk.Button(top, text='Open File', command=self._on_open).pack(side='left', padx=6, pady=6)
        ttk.Button(top, text='Save Inputs', command=self._save_inputs_json).pack(side='left', padx=6, pady=6)
        ttk.Button(top, text='Load Inputs', command=self._load_inputs_json).pack(side='left', padx=6, pady=6)
        ttk.Button(top, text='Elements', command=self._open_periodic_table).pack(side='left', padx=6, pady=6)
        ttk.Button(top, text='Refresh', command=self._schedule_render_loaded).pack(side='left', padx=6, pady=6)
        ttk.Button(top, text='Export manifest', command=self._export_manifest).pack(side='left', padx=6, pady=6)
        ttk.Button(top, text='Bundle ZIP', command=self._export_analysis_bundle).pack(side='left', padx=6, pady=6)
        self.path_var = tk.StringVar(value='')
        ttk.Entry(top, textvariable=self.path_var).pack(side='left', fill='x', expand=True, padx=6, pady=6)
        self.status_var = tk.StringVar(value='Ready')
        ttk.Label(top, textvariable=self.status_var, width=28).pack(side='right', padx=6, pady=6)

    def _on_open(self):
        path = filedialog.askopenfilename(
            filetypes=[('Supported files', '*.bcf *.h5oina *.emd *.dm3 *.dm4 *.msa *.oipx'), ('All files', '*.*')]
        )
        if path:
            self.open_file(path)


    def _collect_input_settings(self):
        def _bool(v):
            try:
                return bool(v.get())
            except Exception:
                return bool(v)
        def _str(v):
            try:
                return str(v.get())
            except Exception:
                return str(v)
        settings = {
            'version': 'v16.6-inputs',
            'current_path': self.current_path,
            'current_dataset_id': self.current_dataset_id,
            'target_elements': list(self.target_elements),
            'background_elements': list(self.background_elements),
            'reference_overrides': dict(self.reference_overrides),
            'applied_reference_overrides': dict(self.applied_reference_overrides),
            'global_reconcile_mode': _str(self.global_reconcile_mode),
            'background_mode': _str(self.background_mode),
            'background_manual_ranges': _str(self.background_ranges_var),
            'background_apply_on_assign': _bool(self.background_apply_on_assign),
            'quant_method': _str(self.quant_method_var),
            'quant_factors': _str(self.quant_factors_var),
            'quant_combined_vmin': _str(self.quant_combined_vmin_var),
            'quant_combined_vmax': _str(self.quant_combined_vmax_var),
            'analysis_range_mode': _str(self.analysis_range_mode),
            'analysis_xmin': _str(self.analysis_xmin_var),
            'analysis_xmax': _str(self.analysis_xmax_var),
            'use_analysis_range_assign': _bool(self.use_analysis_range_assign),
            'use_analysis_range_map': _bool(self.use_analysis_range_map),
            'use_analysis_range_quant': _bool(self.use_analysis_range_quant),
            'map_exclude_lines_by_element': dict(self.map_exclude_lines_by_element),
            'line_show_mode_by_element': dict(self.line_show_mode_by_element),
            'line_fit_mode_by_element': dict(self.line_fit_mode_by_element),
            'custom_show_lines_by_element': {k: list(v) for k, v in self.custom_show_lines_by_element.items()},
            'custom_fit_lines_by_element': {k: list(v) for k, v in self.custom_fit_lines_by_element.items()},
            'candidate_show_mode_by_element': dict(self.candidate_show_mode_by_element),
            'baseline_window': _str(self.baseline_window_var),
            'baseline_sigma': _str(self.baseline_sigma_var),
            'energy_resolution': _str(self.energy_resolution_var),
            'fwhm_divisor': _str(self.fwhm_divisor_var),
            'resolution_model': _str(self.resolution_model_var),
            'resolution_a': _str(self.resolution_a_var),
            'resolution_b': _str(self.resolution_b_var),
            'search_half_window': _str(self.search_half_window_var),
            'deconv_half_window': _str(self.deconv_half_window_var),
            'display_units': _str(self.display_units_var),
            'xmin': _str(self.xmin_var),
            'xmax': _str(self.xmax_var),
            'ymin': _str(self.ymin_var),
            'ymax': _str(self.ymax_var),
            'show_corrected': _bool(self.show_corrected_var),
            'show_bg_subtracted': _bool(self.show_bg_subtracted_var),
            'show_raw_spectrum': _bool(self.show_raw_spectrum_var),
            'show_raw_bg_spectrum': _bool(self.show_raw_bg_spectrum_var),
            'target_fit_source': _str(self.target_fit_source_var),
            'show_baseline': _bool(self.show_baseline_var),
            'map_element': _str(self.map_element_var),
            'map_line': _str(self.map_line_var),
            'map_exclude': _str(self.map_exclude_var),
            'map_window': _str(self.map_window_var),
            'map_gap': _str(self.map_gap_var),
            'map_vmin': _str(self.map_vmin_var),
            'map_vmax': _str(self.map_vmax_var),
            'profile_width': _str(self.profile_width_var),
            'current_element': _str(self.current_element_var),
            'current_reference': _str(self.current_reference_var),
            'current_show_mode': _str(self.current_show_mode_var),
            'current_fit_mode': _str(self.current_fit_mode_var),
            'target_candidate_mode': _str(self.target_candidate_mode_var),
            'background_candidate_mode': _str(self.background_candidate_mode_var),
        }
        return settings

    def _apply_input_settings(self, settings):
        def _set(var, key, default=None):
            if key in settings and settings.get(key) is not None:
                try:
                    var.set(settings.get(key))
                except Exception:
                    pass
            elif default is not None:
                try:
                    var.set(default)
                except Exception:
                    pass
        self.target_elements = list(settings.get('target_elements', []))
        self.background_elements = list(settings.get('background_elements', []))
        self.reference_overrides = dict(settings.get('reference_overrides', {}))
        self.applied_reference_overrides = dict(settings.get('applied_reference_overrides', {}))
        self.map_exclude_lines_by_element = dict(settings.get('map_exclude_lines_by_element', {}))
        self.line_show_mode_by_element = dict(settings.get('line_show_mode_by_element', {}))
        self.line_fit_mode_by_element = dict(settings.get('line_fit_mode_by_element', {}))
        self.custom_show_lines_by_element = {k: list(v) for k, v in dict(settings.get('custom_show_lines_by_element', {})).items()}
        self.custom_fit_lines_by_element = {k: list(v) for k, v in dict(settings.get('custom_fit_lines_by_element', {})).items()}
        self.candidate_show_mode_by_element = dict(settings.get('candidate_show_mode_by_element', {}))
        _set(self.global_reconcile_mode, 'global_reconcile_mode', 'auto')
        _set(self.background_mode, 'background_mode', 'auto')
        _set(self.background_ranges_var, 'background_manual_ranges', '')
        self.background_apply_on_assign.set(bool(settings.get('background_apply_on_assign', True)))
        _set(self.quant_method_var, 'quant_method', 'CL')
        _set(self.quant_factors_var, 'quant_factors', '')
        _set(self.quant_combined_vmin_var, 'quant_combined_vmin', '')
        _set(self.quant_combined_vmax_var, 'quant_combined_vmax', '')
        self.map_filter_enabled_var.set(bool(settings.get('map_filter_enabled', False)))
        _set(self.map_filter_method_var, 'map_filter_method', 'gaussian')
        _set(self.map_filter_param1_var, 'map_filter_param1', '1.0')
        _set(self.map_filter_param2_var, 'map_filter_param2', '')
        self.quant_filter_enabled_var.set(bool(settings.get('quant_filter_enabled', False)))
        _set(self.quant_filter_method_var, 'quant_filter_method', 'gaussian')
        _set(self.quant_filter_param1_var, 'quant_filter_param1', '1.0')
        _set(self.quant_filter_param2_var, 'quant_filter_param2', '')
        self.profile_filter_enabled_var.set(bool(settings.get('profile_filter_enabled', False)))
        _set(self.profile_filter_method_var, 'profile_filter_method', 'savgol')
        _set(self.profile_filter_param1_var, 'profile_filter_param1', '9')
        _set(self.profile_filter_param2_var, 'profile_filter_param2', '2')
        self.pca_enabled_var.set(bool(settings.get('pca_enabled', False)))
        _set(self.pca_components_var, 'pca_components', '3')
        _set(self.analysis_range_mode, 'analysis_range_mode', 'full')
        _set(self.analysis_xmin_var, 'analysis_xmin', '')
        _set(self.analysis_xmax_var, 'analysis_xmax', '')
        self.use_analysis_range_assign.set(bool(settings.get('use_analysis_range_assign', True)))
        self.use_analysis_range_map.set(bool(settings.get('use_analysis_range_map', True)))
        self.use_analysis_range_quant.set(bool(settings.get('use_analysis_range_quant', True)))
        _set(self.baseline_window_var, 'baseline_window', '101')
        _set(self.baseline_sigma_var, 'baseline_sigma', '3')
        _set(self.energy_resolution_var, 'energy_resolution', '')
        _set(self.fwhm_divisor_var, 'fwhm_divisor', '2.355')
        _set(self.resolution_model_var, 'resolution_model', 'constant')
        _set(self.resolution_a_var, 'resolution_a', '0.0550')
        _set(self.resolution_b_var, 'resolution_b', '0.0023525')
        _set(self.search_half_window_var, 'search_half_window', '0.12')
        _set(self.deconv_half_window_var, 'deconv_half_window', '0.16')
        _set(self.display_units_var, 'display_units', 'counts/channel')
        _set(self.xmin_var, 'xmin', '')
        _set(self.xmax_var, 'xmax', '')
        _set(self.ymin_var, 'ymin', '')
        _set(self.ymax_var, 'ymax', '')
        self.show_corrected_var.set(bool(settings.get('show_corrected', False)))
        self.show_bg_subtracted_var.set(bool(settings.get('show_bg_subtracted', True)))
        self.show_raw_spectrum_var.set(bool(settings.get('show_raw_spectrum', True)))
        self.show_raw_bg_spectrum_var.set(bool(settings.get('show_raw_bg_spectrum', False)))
        self.target_fit_source_var.set(settings.get('target_fit_source', 'Raw - Background'))
        self.show_baseline_var.set(bool(settings.get('show_baseline', True)))
        _set(self.map_element_var, 'map_element', '')
        _set(self.map_line_var, 'map_line', 'Kα')
        _set(self.map_exclude_var, 'map_exclude', '')
        _set(self.map_window_var, 'map_window', '0.06')
        _set(self.map_gap_var, 'map_gap', '0.03')
        _set(self.map_vmin_var, 'map_vmin', '')
        _set(self.map_vmax_var, 'map_vmax', '')
        _set(self.profile_width_var, 'profile_width', '5')
        _set(self.current_element_var, 'current_element', '')
        _set(self.current_reference_var, 'current_reference', '')
        _set(self.current_show_mode_var, 'current_show_mode', 'major')
        _set(self.current_fit_mode_var, 'current_fit_mode', 'major')
        _set(self.target_candidate_mode_var, 'target_candidate_mode', 'major')
        _set(self.background_candidate_mode_var, 'background_candidate_mode', 'major')
        self._sync_element_choices()
        dataset_id = settings.get('current_dataset_id')
        if dataset_id and self.summaries:
            try:
                if dataset_id in [s.dataset_id for s in self.summaries]:
                    self.dataset_tree.selection_set(dataset_id)
                    self._load_selected_dataset(dataset_id)
            except Exception:
                pass
        self._schedule_render_loaded()

    def _save_inputs_json(self):
        path = filedialog.asksaveasfilename(defaultextension='.json', filetypes=[('JSON files', '*.json'), ('All files', '*.*')], title='Save input settings as JSON')
        if not path:
            return
        try:
            settings = self._collect_input_settings()
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(settings, f, ensure_ascii=False, indent=2)
            self._append_logs('Saved input settings: {0}'.format(path))
            self.status_var.set('Input settings saved')
        except Exception as exc:
            messagebox.showerror('Save input settings failed', str(exc))

    def _load_inputs_json(self):
        path = filedialog.askopenfilename(filetypes=[('JSON files', '*.json'), ('All files', '*.*')], title='Load input settings from JSON')
        if not path:
            return
        try:
            with open(path, 'r', encoding='utf-8') as f:
                settings = json.load(f)
            saved_path = settings.get('current_path')
            if saved_path and os.path.exists(saved_path) and saved_path != self.current_path:
                self.open_file(saved_path)
            self._apply_input_settings(settings)
            self._append_logs('Loaded input settings: {0}'.format(path))
            self.status_var.set('Input settings loaded')
        except Exception as exc:
            messagebox.showerror('Load input settings failed', str(exc))

    def open_file(self, path):
        try:
            self.current_path = path
            self.path_var.set(path)
            self.summaries = self.catalog.scan_file(path)
            for item in self.dataset_tree.get_children():
                self.dataset_tree.delete(item)
            for item in self.result_tree.get_children():
                self.result_tree.delete(item)
            self.current_dataset_id = None
            self._dataset_state_cache = {}
            self.generated_maps = []
            self.current_map = None
            self.current_map_meta = None
            self.current_line_profile = None
            self.current_pipeline_result = None
            self.current_manual_solution = None
            self.applied_reference_overrides = {}
            self.map_status_var.set('No map generated')
            for item in self.summaries:
                self.dataset_tree.insert('', 'end', iid=item.dataset_id, text=item.dataset_id, values=(item.dataset_type, item.title))
            if self.summaries:
                first_id = self._preferred_initial_dataset_id()
                self.dataset_tree.selection_set(first_id)
                self._load_selected_dataset(first_id)
            self._append_logs('Opened file: {0}'.format(path))
        except Exception as exc:
            messagebox.showerror('Open failed', str(exc))

    def _preferred_initial_dataset_id(self):
        for item in self.summaries:
            if item.dataset_type == 'EDS_SI':
                return item.dataset_id
        return self.summaries[0].dataset_id

    def _on_select_dataset(self, event=None):
        selected = self.dataset_tree.selection()
        if selected:
            self._load_selected_dataset(selected[0])

    def _capture_dataset_state(self):
        return copy.deepcopy({
            "generated_maps": list(getattr(self, "generated_maps", [])),
            "current_map": getattr(self, "current_map", None),
            "current_map_meta": getattr(self, "current_map_meta", None),
            "current_combined_map": getattr(self, "current_combined_map", None),
            "current_line_profile": getattr(self, "current_line_profile", None),
            "current_pipeline_result": getattr(self, "current_pipeline_result", None),
            "current_manual_solution": getattr(self, "current_manual_solution", None),
            "full_manual_solution": getattr(self, "full_manual_solution", None),
            "target_manual_solution": getattr(self, "target_manual_solution", None),
            "use_raw_minus_bg_display": bool(getattr(self.use_raw_minus_bg_display, 'get', lambda: False)()),
            "target_fit_source": str(getattr(self.target_fit_source_var, 'get', lambda: 'raw_bg')()),
            "applied_reference_overrides": dict(getattr(self, "applied_reference_overrides", {})),
            "profile_history": list(getattr(self, "profile_history", [])),
            "profile_pair_history": list(getattr(self, "profile_pair_history", [])),
            "quant_maps": list(getattr(self, "quant_maps", [])),
            "current_quant_map": getattr(self, "current_quant_map", None),
            "current_quant_rgb": getattr(self, "current_quant_rgb", None),
            "current_quant_meta": getattr(self, "current_quant_meta", None),
            "current_quant_roi_table": list(getattr(self, "current_quant_roi_table", [])),
            "quant_display_mode": getattr(self, "quant_display_mode", 'gallery'),
            "map_filter_enabled": bool(self.map_filter_enabled_var.get()),
            "map_filter_method": self.map_filter_method_var.get(),
            "map_filter_param1": self.map_filter_param1_var.get(),
            "map_filter_param2": self.map_filter_param2_var.get(),
            "quant_filter_enabled": bool(self.quant_filter_enabled_var.get()),
            "quant_filter_method": self.quant_filter_method_var.get(),
            "quant_filter_param1": self.quant_filter_param1_var.get(),
            "quant_filter_param2": self.quant_filter_param2_var.get(),
            "profile_filter_enabled": bool(self.profile_filter_enabled_var.get()),
            "profile_filter_method": self.profile_filter_method_var.get(),
            "profile_filter_param1": self.profile_filter_param1_var.get(),
            "profile_filter_param2": self.profile_filter_param2_var.get(),
            "analysis_range_mode": self.analysis_range_mode.get(),
            "analysis_xmin": self.analysis_xmin_var.get(),
            "analysis_xmax": self.analysis_xmax_var.get(),
            "xmin": self.xmin_var.get(),
            "xmax": self.xmax_var.get(),
            "ymin": self.ymin_var.get(),
            "ymax": self.ymax_var.get(),
            "pca_enabled": bool(self.pca_enabled_var.get()),
            "pca_components": self.pca_components_var.get(),
            "current_pca_summary": copy.deepcopy(getattr(self, "current_pca_summary", None)),
            "current_pca_signal": getattr(self, "current_pca_signal", None),
        })

    def _restore_dataset_state(self, state):
        state = copy.deepcopy(state)
        self.generated_maps = list(state.get('generated_maps', []))
        self.current_map = state.get('current_map')
        self.current_map_meta = state.get('current_map_meta')
        self.current_combined_map = state.get('current_combined_map')
        self.current_line_profile = state.get('current_line_profile')
        self.current_pipeline_result = state.get('current_pipeline_result')
        self.current_manual_solution = state.get('current_manual_solution')
        self.full_manual_solution = state.get('full_manual_solution')
        self.target_manual_solution = state.get('target_manual_solution')
        self.use_raw_minus_bg_display.set(bool(state.get('use_raw_minus_bg_display', False)))
        self.target_fit_source_var.set(state.get('target_fit_source', 'raw_bg'))
        self.applied_reference_overrides = dict(state.get('applied_reference_overrides', {}))
        self.profile_history = list(state.get('profile_history', []))
        self.profile_pair_history = list(state.get('profile_pair_history', []))
        self._refresh_profile_export_choices()
        self.quant_maps = list(state.get('quant_maps', []))
        self.current_quant_map = state.get('current_quant_map')
        self.current_quant_rgb = state.get('current_quant_rgb')
        self.current_quant_meta = state.get('current_quant_meta')
        self.current_quant_roi_table = list(state.get('current_quant_roi_table', []))
        self.quant_display_mode = state.get('quant_display_mode', 'gallery')
        self.map_filter_enabled_var.set(bool(state.get('map_filter_enabled', False)))
        self.map_filter_method_var.set(state.get('map_filter_method', 'gaussian'))
        self.map_filter_param1_var.set(state.get('map_filter_param1', '1.0'))
        self.map_filter_param2_var.set(state.get('map_filter_param2', ''))
        self.quant_filter_enabled_var.set(bool(state.get('quant_filter_enabled', False)))
        self.quant_filter_method_var.set(state.get('quant_filter_method', 'gaussian'))
        self.quant_filter_param1_var.set(state.get('quant_filter_param1', '1.0'))
        self.quant_filter_param2_var.set(state.get('quant_filter_param2', ''))
        self.profile_filter_enabled_var.set(bool(state.get('profile_filter_enabled', False)))
        self.profile_filter_method_var.set(state.get('profile_filter_method', 'savgol'))
        self.profile_filter_param1_var.set(state.get('profile_filter_param1', '9'))
        self.profile_filter_param2_var.set(state.get('profile_filter_param2', '2'))
        self.analysis_range_mode.set(state.get('analysis_range_mode', self.analysis_range_mode.get()))
        self.analysis_xmin_var.set(state.get('analysis_xmin', self.analysis_xmin_var.get()))
        self.analysis_xmax_var.set(state.get('analysis_xmax', self.analysis_xmax_var.get()))
        self.xmin_var.set(state.get('xmin', self.xmin_var.get()))
        self.xmax_var.set(state.get('xmax', self.xmax_var.get()))
        self.ymin_var.set(state.get('ymin', self.ymin_var.get()))
        self.ymax_var.set(state.get('ymax', self.ymax_var.get()))
        self.pca_enabled_var.set(bool(state.get('pca_enabled', self.pca_enabled_var.get())))
        self.pca_components_var.set(state.get('pca_components', self.pca_components_var.get()))
        self.current_pca_summary = copy.deepcopy(state.get('current_pca_summary', self.current_pca_summary))
        self.current_pca_signal = state.get('current_pca_signal', self.current_pca_signal)
        try:
            for item in self.result_tree.get_children():
                self.result_tree.delete(item)
            for item in self.generated_maps:
                self.result_tree.insert('', 'end', iid=item['id'], text=item['id'], values=(item.get('kind','map'), item.get('desc', item.get('label',''))))
        except Exception:
            pass

    def _load_selected_dataset(self, dataset_id):
        if self.current_dataset_id and self.loaded is not None:
            try:
                self._dataset_state_cache[self.current_dataset_id] = self._capture_dataset_state()
            except Exception:
                pass
        self.loaded = self.catalog.load_dataset(self.current_path, dataset_id)
        self.current_preview = None
        self.current_baseline = None
        self.current_peaks = []
        self.current_candidates = []
        self.current_display_image = None
        self.current_display_label = ''
        self.profile_pick_mode = False
        self._profile_points = []
        self._profile_width_source = None
        self._zoom_windows = {}
        self.current_dataset_id = dataset_id
        self.generated_maps = []
        self.current_map = None
        self.current_map_meta = None
        self.current_combined_map = None
        self.profile_history = []
        self.current_manual_solution = None
        self.full_manual_solution = None
        self.target_manual_solution = None
        self.current_pipeline_result = None
        self.applied_reference_overrides = {}
        self.quant_maps = []
        self.current_quant_map = None
        self.current_quant_meta = None
        self.current_quant_rgb = None
        self.current_quant_roi_table = []
        self.quant_display_mode = 'gallery'
        self.current_pca_signal = None
        self.current_pca_summary = None
        restored = False
        if dataset_id in self._dataset_state_cache:
            self._restore_dataset_state(self._dataset_state_cache[dataset_id])
            restored = True
        self._sync_element_choices()
        if not restored:
            self._set_default_axis_ranges()
        self._schedule_render_loaded()

    def _sync_element_choices(self):
        hints = list(self.loaded.metadata_bundle.element_hints) if self.loaded else []
        merged = []
        for el in list(self.target_elements) + hints:
            if el and el not in merged:
                merged.append(el)
        self.map_element_combo['values'] = merged
        self.current_element_combo['values'] = list(dict.fromkeys(list(self.target_elements) + list(self.background_elements)))
        if merged and self.map_element_var.get() not in merged:
            self.map_element_var.set(merged[0])
            self._on_map_element_changed()
        current_choices = list(dict.fromkeys(list(self.target_elements) + list(self.background_elements)))
        if current_choices and self.current_element_var.get() not in current_choices:
            self.current_element_var.set(current_choices[0])
        self._on_current_element_changed()
        self.target_var.set('Target: {0}'.format(', '.join(self.target_elements) or '-'))
        self.background_var.set('Background: {0}'.format(', '.join(self.background_elements) or '-'))
        self.hints_var.set('Hints: {0}'.format(', '.join(hints) or '-'))

    def _apply_metadata_hints_as_targets(self):
        if not self.loaded:
            return
        self.target_elements = list(self.loaded.metadata_bundle.element_hints)
        self._sync_element_choices()
        self._append_logs('Applied metadata hints as target elements. Click Run pipeline when ready.')
        self.status_var.set('Targets updated')

    def _open_periodic_table(self):
        hints = self.loaded.metadata_bundle.element_hints if self.loaded else []
        dlg = PeriodicTableDialog(self, self.target_elements, self.background_elements, hint_elements=hints)
        self.wait_window(dlg)
        if dlg.result:
            self.target_elements = dlg.result['target_elements']
            self.background_elements = dlg.result['background_elements']
            # drop stale overrides
            allowed = set(self.target_elements + self.background_elements)
            self.reference_overrides = {k: v for k, v in self.reference_overrides.items() if k in allowed}
            self.applied_reference_overrides = {k: v for k, v in self.applied_reference_overrides.items() if k in allowed}
            self.line_show_mode_by_element = {k: v for k, v in self.line_show_mode_by_element.items() if k in allowed}
            self.line_fit_mode_by_element = {k: v for k, v in self.line_fit_mode_by_element.items() if k in allowed}
            self.custom_show_lines_by_element = {k: v for k, v in self.custom_show_lines_by_element.items() if k in allowed}
            self.custom_fit_lines_by_element = {k: v for k, v in self.custom_fit_lines_by_element.items() if k in allowed}
            self._sync_element_choices()
            self._append_logs('Elements updated. Show candidate lines, pick one element, choose a reference line, then apply that element.')
            self.status_var.set('Elements updated')

    def _show_candidate_lines(self):
        self._append_logs('Candidate X-ray lines refreshed on spectrum.')
        self.status_var.set('Candidate lines updated')
        self._schedule_render_loaded()


    def _is_major_line_name(self, line):
        return _is_generic_major_line(line)


    def _open_candidate_display_dialog(self):
        selected_targets = list(self.target_elements or [])
        selected_backgrounds = list(self.background_elements or [])
        if not selected_targets and not selected_backgrounds:
            messagebox.showinfo('Candidate display modes', 'Choose target or background elements first.')
            return
        dlg = CandidateDisplayDialog(self, selected_targets, selected_backgrounds, mode_by_element=self.candidate_show_mode_by_element)
        self.wait_window(dlg)
        if dlg.result is not None:
            self.candidate_show_mode_by_element.update(dlg.result)
            self._append_logs('Updated per-element candidate display modes.')
            self._schedule_render_loaded()

    def _selected_show_lines_for_element(self, element, energy_range=None):
        lines = LineCandidateService.lines_for_element(element, energy_range=energy_range)
        if element in set(self.background_elements):
            fallback_mode = self.background_candidate_mode_var.get() or 'major'
        else:
            fallback_mode = self.target_candidate_mode_var.get() or 'major'
        mode = (self.candidate_show_mode_by_element.get(element) or fallback_mode or 'major').strip().lower()
        custom = set(self.custom_show_lines_by_element.get(element, []))
        if mode == 'custom':
            out = [item for item in lines if str(item.get('line','')) in custom]
        elif mode == 'all':
            out = _family_lines_only(lines)
        else:
            out = _major_lines_only(lines)
        ref = self.reference_overrides.get(element, '')
        if ref and ref not in {str(i.get('line','')) for i in out}:
            for item in lines:
                if str(item.get('line','')) == ref:
                    out.append(item)
                    break
        return out

    def _selected_fit_lines_for_element(self, element, energy_range=None):
        lines = LineCandidateService.lines_for_element(element, energy_range=energy_range)
        mode = (self.line_fit_mode_by_element.get(element) or self.current_fit_mode_var.get() or 'major').strip().lower()
        custom = set(self.custom_fit_lines_by_element.get(element, []))
        if mode == 'custom':
            out = [str(item.get('line','')) for item in lines if str(item.get('line','')) in custom]
        elif mode == 'all':
            out = [str(item.get('line','')) for item in _family_lines_only(lines)]
        else:
            out = [str(item.get('line','')) for item in _major_lines_only(lines)]
        ref = self.reference_overrides.get(element, '')
        if ref and ref not in out:
            out.append(ref)
        return out

    def _open_line_manager(self):
        element = self.current_element_var.get().strip()
        if not element:
            messagebox.showinfo('Line manager', 'Choose an element first.')
            return
        energy_range = self._energy_axis_range()
        lines = LineCandidateService.lines_for_element(element, energy_range=energy_range)
        dlg = LineManagerDialog(self, element, lines,
            show_mode=self.line_show_mode_by_element.get(element, self.current_show_mode_var.get()),
            fit_mode=self.line_fit_mode_by_element.get(element, self.current_fit_mode_var.get()),
            custom_show=self.custom_show_lines_by_element.get(element, []),
            custom_fit=self.custom_fit_lines_by_element.get(element, []),
        )
        self.wait_window(dlg)
        if dlg.result:
            self.line_show_mode_by_element[element] = dlg.result['show_mode']
            self.line_fit_mode_by_element[element] = dlg.result['fit_mode']
            self.custom_show_lines_by_element[element] = dlg.result['custom_show']
            self.custom_fit_lines_by_element[element] = dlg.result['custom_fit']
            self.current_show_mode_var.set(dlg.result['show_mode'])
            self.current_fit_mode_var.set(dlg.result['fit_mode'])
            self._append_logs('Updated line manager for {0}: show={1}, fit={2}'.format(element, dlg.result['show_mode'], dlg.result['fit_mode']))
            self._schedule_render_loaded()

    def _on_current_element_changed(self, event=None):
        element = self.current_element_var.get().strip()
        energy_range = self._energy_axis_range()
        lines = LineCandidateService.lines_for_element(element, energy_range=energy_range) if element else []
        labels = [item['line'] for item in lines]
        self.current_reference_combo['values'] = labels
        preferred = self.reference_overrides.get(element, labels[0] if labels else '')
        if preferred and preferred in labels:
            self.current_reference_var.set(preferred)
        elif labels:
            self.current_reference_var.set(labels[0])
        else:
            self.current_reference_var.set('')
        self.current_show_mode_var.set(self.line_show_mode_by_element.get(element, 'major'))
        self.current_fit_mode_var.set(self.line_fit_mode_by_element.get(element, 'major'))

    def _apply_selected_element(self):
        element = self.current_element_var.get().strip() or self.map_element_var.get().strip()
        if not element:
            messagebox.showinfo('Apply selected element', 'Choose a target element first.')
            return
        energy_range = self._energy_axis_range()
        lines = LineCandidateService.lines_for_element(element, energy_range=energy_range)
        if not lines:
            messagebox.showinfo('Apply selected element', 'No X-ray line candidates are available for this element in the current energy range.')
            return
        ref_line = self.current_reference_var.get().strip() or self.reference_overrides.get(element) or lines[0]['line']
        self.reference_overrides[element] = ref_line
        self.applied_reference_overrides[element] = ref_line
        self.line_show_mode_by_element[element] = self.current_show_mode_var.get().strip() or 'major'
        self.line_fit_mode_by_element[element] = self.current_fit_mode_var.get().strip() or 'major'
        excluded = self._excluded_lines_for_element(element)
        mode = self.global_reconcile_mode.get().strip() or 'auto'
        if mode == 'auto':
            msg = 'Assigned {0} reference -> {1}. Applying selected element with automatic global reconciliation (excluded={2}).'
        else:
            msg = 'Assigned {0} reference -> {1}. Applying selected element in manual mode without immediate global reconciliation (excluded={2}).'
        self._append_logs(msg.format(element, ref_line, excluded))
        self.status_var.set('Applying {0} ({1})...'.format(element, mode))
        self._schedule_manual_solve(element=element)

    def _clear_selected_element_solution(self):
        element = self.current_element_var.get().strip() or self.map_element_var.get().strip()
        if not element:
            return
        if element in self.reference_overrides:
            self.reference_overrides.pop(element, None)
        self.applied_reference_overrides.pop(element, None)
        self.current_manual_solution = None
        self.current_pipeline_result = None
        self._append_logs('Cleared solution for {0}. Candidate lines remain sky-blue until reassigned.'.format(element))
        self.status_var.set('Element cleared')
        self._schedule_render_loaded()

    def _schedule_render_loaded(self):
        if self._pending_render is not None:
            try:
                self.after_cancel(self._pending_render)
            except Exception:
                pass
        self._pending_render = self.after(50, self._render_loaded)

    def _schedule_manual_solve(self, element=None, scope='all', y_override=None, enable_reconciliation=None):
        if self._pending_solve is not None:
            try:
                self.after_cancel(self._pending_solve)
            except Exception:
                pass
        self._pending_solve = self.after(50, lambda: self._solve_assigned_elements(element=element, scope=scope, y_override=y_override, enable_reconciliation=enable_reconciliation))

    def _manual_search_half_window_keV(self):
        try:
            return float(self.search_half_window_var.get().strip()) if self.search_half_window_var.get().strip() else None
        except Exception:
            return None

    def _manual_fit_half_window_keV(self):
        try:
            return float(self.deconv_half_window_var.get().strip()) if self.deconv_half_window_var.get().strip() else None
        except Exception:
            return None

    
    def _manual_deconv_half_window_keV(self):
        # Backward-compatible alias used by logging / residual-summary code paths.
        return self._manual_fit_half_window_keV()
    
    def _candidate_overlay_summary(self, x):
        """Return compact information about currently shown candidate overlays."""
        try:
            energy_range = (float(np.min(x)), float(np.max(x))) if len(x) else None
        except Exception:
            energy_range = None
        selected = list(dict.fromkeys(list(self.target_elements) + list(self.background_elements)))
        summary = {
            'target_default_mode': str(self.target_candidate_mode_var.get()) if hasattr(self, 'target_candidate_mode_var') else 'major',
            'background_default_mode': str(self.background_candidate_mode_var.get()) if hasattr(self, 'background_candidate_mode_var') else 'major',
            'elements': [],
        }
        bg_set = set(self.background_elements)
        for element in selected:
            try:
                lines = self._selected_show_lines_for_element(element, energy_range=energy_range)
            except Exception:
                lines = []
            try:
                edges = LineCandidateService.edges_for_element(element, energy_range=energy_range) if hasattr(LineCandidateService, 'edges_for_element') else []
            except Exception:
                edges = []
            mode = None
            try:
                mode = self.candidate_show_mode_by_element.get(element)
            except Exception:
                mode = None
            if not mode:
                mode = self.background_candidate_mode_var.get() if element in bg_set else self.target_candidate_mode_var.get()
            summary['elements'].append({
                'element': element,
                'role': 'background' if element in bg_set else 'target',
                'mode': str(mode),
                'line_count': len(lines),
                'edge_count': len(edges),
                'lines': [str(item.get('line', '')) for item in lines[:12]],
            })
        return summary

    def _excluded_lines_for_element(self, element):
        key = str(element).strip()
        if not key:
            return []
        return list(self.map_exclude_lines_by_element.get(key, []))

    def _parse_line_list(self, text_value):
        out = []
        for token in str(text_value or '').replace(';', ',').split(','):
            token = token.strip()
            if token:
                out.append(token)
        return out

    def _sync_current_element_exclusions_from_ui(self):
        element = self.map_element_var.get().strip()
        if not element:
            return
        vals = self._parse_line_list(self.map_exclude_var.get())
        self.map_exclude_lines_by_element[element] = vals

    def _run_pipeline_clicked(self):
        if not self.reference_overrides:
            messagebox.showinfo('Solve all assigned elements', 'Assign at least one element reference first.')
            return
        self.status_var.set('Running full global fitting...')
        self._append_logs('Running full global fitting using target + background assignments...')
        self._schedule_manual_solve(element=None)

    def _apply_background_settings(self):
        self._append_logs('Background settings updated: mode={0}, ranges={1}'.format(self.background_mode.get(), self.background_ranges_var.get().strip() or '-'))
        self.status_var.set('Background updated')
        self._schedule_render_loaded()

    def _manual_background_ranges(self):
        ranges = []
        text = self.background_ranges_var.get().strip() if hasattr(self, 'background_ranges_var') else ''
        for token in text.replace(';', ',').split(','):
            token = token.strip()
            if not token or '-' not in token:
                continue
            try:
                a, b = token.split('-', 1)
                lo = float(a.strip()); hi = float(b.strip())
                if hi > lo:
                    ranges.append((lo, hi))
            except Exception:
                continue
        return ranges

    def _estimate_manual_baseline(self, x, y, ranges):
        x = np.asarray(x, dtype=float); y = np.asarray(y, dtype=float)
        if not ranges:
            return np.zeros_like(y)
        pts_x = []; pts_y = []
        for lo, hi in ranges:
            mask = (x >= lo) & (x <= hi)
            if np.any(mask):
                pts_x.append(float(np.mean(x[mask])))
                pts_y.append(float(np.mean(y[mask])))
        if not pts_x:
            return np.zeros_like(y)
        order = np.argsort(pts_x)
        pts_x = np.asarray(pts_x)[order]; pts_y = np.asarray(pts_y)[order]
        if len(pts_x) == 1:
            return np.full_like(y, float(pts_y[0]))
        baseline = np.interp(x, pts_x, pts_y, left=float(pts_y[0]), right=float(pts_y[-1]))
        return baseline

    def _clear_fit_caches(self):
        self.current_manual_solution = None
        if isinstance(getattr(self, 'current_pipeline_result', None), dict):
            self.current_pipeline_result = dict(self.current_pipeline_result)
            self.current_pipeline_result.pop('components', None)
            self.current_pipeline_result.pop('global_reconciliation', None)
        self._last_peak_width_signature = (self.energy_resolution_var.get().strip(), self.fwhm_divisor_var.get().strip())

    def _on_peak_width_param_changed(self, *_args):
        sig = (self.energy_resolution_var.get().strip(), self.fwhm_divisor_var.get().strip())
        if getattr(self, '_last_peak_width_signature', None) == sig:
            return
        if getattr(self, 'loaded', None) is not None:
            self._clear_fit_caches()
            try:
                self._append_logs('Peak-width parameter changed. Existing fit caches cleared.')
            except Exception:
                pass
            self._schedule_render_loaded()

    def _effective_fwhm_kev(self):
        try:
            fwhm = float(self.energy_resolution_var.get().strip()) if self.energy_resolution_var.get().strip() else float(PipelineService.energy_resolution_keV(self.loaded.metadata_bundle if self.loaded else None))
        except Exception:
            fwhm = 0.13
        return max(float(fwhm) / self._fwhm_divisor(), 1e-6)

    def _sigma_kev(self):
        # In this branch we treat the UI energy_resolution value as FWHM and first apply
        # the user divisor. The returned value is then used as the effective FWHM for the
        # solver, which is called with divisor=1.0 so the user setting cannot be bypassed
        # by a hidden hard-coded 2.355 deeper in the stack.
        return max(float(self._effective_fwhm_kev()), 1e-6)


    def _energy_resolution_spec(self):
        model = str(self.resolution_model_var.get().strip()).lower() if hasattr(self, 'resolution_model_var') else 'constant'
        try:
            raw_fwhm = float(self.energy_resolution_var.get().strip()) if self.energy_resolution_var.get().strip() else float(PipelineService.energy_resolution_keV(self.loaded.metadata_bundle if self.loaded else None))
        except Exception:
            raw_fwhm = 0.13
        div = self._fwhm_divisor()
        if model != 'energy dependent':
            return {'mode': 'constant', 'fwhm_keV': max(raw_fwhm, 1e-6), 'divisor': div}
        try:
            a_keV = float(self.resolution_a_var.get().strip())
        except Exception:
            a_keV = 0.055
        try:
            b_keV2_per_keV = float(self.resolution_b_var.get().strip())
        except Exception:
            b_keV2_per_keV = 0.0023525
        return {
            'mode': 'energy_dependent',
            'fwhm_keV': max(raw_fwhm, 1e-6),
            'divisor': div,
            'a_keV': max(a_keV, 1e-9),
            'b_keV2_per_keV': max(b_keV2_per_keV, 0.0),
        }


    
    def _resolution_fwhm_curve_keV(self, x_axis):
        x_axis = np.asarray(x_axis, dtype=float)
        spec = self._energy_resolution_spec()
        if x_axis.size == 0:
            return np.asarray([], dtype=float)
        if spec.get('mode') == 'energy_dependent':
            a = float(spec.get('a_keV', 0.055))
            b = float(spec.get('b_keV2_per_keV', 0.0023525))
            return np.sqrt(np.maximum(a * a + b * np.maximum(x_axis, 0.0), 0.0))
        return np.full_like(x_axis, float(spec.get('fwhm_keV', 0.13)), dtype=float)

    def _active_fit_solution(self):
        for sol in [getattr(self, 'current_manual_solution', None), getattr(self, 'full_manual_solution', None), getattr(self, 'target_manual_solution', None)]:
            if isinstance(sol, dict) and sol.get('reconciled_model') is not None:
                return sol
        for sol in [getattr(self, 'current_manual_solution', None), getattr(self, 'full_manual_solution', None), getattr(self, 'target_manual_solution', None)]:
            if isinstance(sol, dict):
                return sol
        return None

    def _active_fit_model_array(self, x_full, x_analysis):
        sol = self._active_fit_solution()
        if not isinstance(sol, dict):
            return None
        model = sol.get('reconciled_model')
        if model is None:
            model = sol.get('model')
        if model is None:
            return None
        return self._align_to_analysis_axis(x_full, x_analysis, model)

    def _latest_profile_entry(self):
            if getattr(self, 'profile_pair_history', None):
                return self.profile_pair_history[-1]
            if getattr(self, 'profile_history', None):
                item = self.profile_history[-1]
                return {
                    'title': item.get('title', 'Profile'),
                    'x': np.asarray(item.get('x', []), dtype=float),
                    'series': [(name, np.asarray(y, dtype=float)) for name, y in item.get('series', [])],
                    'xlabel': item.get('xlabel', 'Distance'),
                    'ylabel': item.get('ylabel', 'Intensity'),
                }
            return None



    def _refresh_profile_export_choices(self):
            choices = ['Latest']
            pair_history = list(getattr(self, 'profile_pair_history', []) or [])
            for i in range(len(pair_history)):
                choices.append(f'Profile #{i+1}')
            self.profile_export_choices = choices
            try:
                if hasattr(self, 'profile_export_combo'):
                    self.profile_export_combo['values'] = choices
                current = self.profile_export_choice_var.get().strip() if hasattr(self, 'profile_export_choice_var') else 'Latest'
                if not current or current not in choices:
                    self.profile_export_choice_var.set('Latest')
            except Exception:
                pass

    def _selected_profile_entry(self):
            pair_history = list(getattr(self, 'profile_pair_history', []) or [])
            try:
                choice = str(self.profile_export_choice_var.get() or 'Latest')
            except Exception:
                choice = 'Latest'
            if choice == 'Latest':
                return self._latest_profile_entry()
            if choice.startswith('Profile #'):
                try:
                    idx = int(choice.split('#', 1)[1].strip()) - 1
                    if 0 <= idx < len(pair_history):
                        return pair_history[idx]
                except Exception:
                    pass
            return self._latest_profile_entry()

    def _selected_profile_choice(self):
            try:
                return str(self.profile_export_choice_var.get() or 'Latest')
            except Exception:
                return 'Latest'

    def _save_axis_only_figure(self, fig, ax, path):
            fig.canvas.draw()
            renderer = fig.canvas.get_renderer()
            bbox = ax.get_tightbbox(renderer)
            bbox = bbox.transformed(fig.dpi_scale_trans.inverted())
            fig.savefig(path, dpi='figure', bbox_inches=bbox.expanded(1.02, 1.10), pad_inches=0.02)

    def _build_profile_pair_export_figure(self, item):
            tmpfig = Figure(figsize=(9.2, 4.6), dpi=150)
            gs = tmpfig.add_gridspec(1, 2, width_ratios=[1.35, 1.0], wspace=0.22)
            axp = tmpfig.add_subplot(gs[0, 0])
            series = self._profile_series_for_export(item)
            xvals = np.asarray(item.get('x', []), dtype=float)
            for name, y in series:
                axp.plot(xvals, y, label=name)
            axp.set_title(item.get('title', 'Profile'))
            axp.set_xlabel(item.get('xlabel', 'Distance'))
            axp.set_ylabel(item.get('ylabel', 'Intensity'))
            if len(series) > 1:
                axp.legend(fontsize=8, loc='upper right')
            try:
                axp.set_box_aspect(1.0/1.3)
            except Exception:
                pass

            axi = tmpfig.add_subplot(gs[0, 1])
            image = np.asarray(item.get('image'), dtype=float)
            src = item.get('source', 'quant')
            source_key = 'quant' if src == 'quant' else ('map' if src == 'map' else 'image')
            extent, sx, sy, unit = self._physical_extent(image, source_key)
            axi.imshow(image, origin='upper', extent=extent)
            s0, e0 = item.get('start'), item.get('end')
            if s0 is not None and e0 is not None:
                style = self._overlay_style(bright=(np.asarray(image).ndim == 3))
                axi.plot([s0[0]*sx, e0[0]*sx], [s0[1]*sy, e0[1]*sy], color=style['edge'], lw=style['lw']+1.6, solid_capstyle='round')
                axi.plot([s0[0]*sx, e0[0]*sx], [s0[1]*sy, e0[1]*sy], color=style['color'], lw=style['lw'], solid_capstyle='round')
                dx = float(e0[0]-s0[0]); dy = float(e0[1]-s0[1]); length = max((dx*dx+dy*dy)**0.5, 1e-9)
                px = -dy / length; py = dx / length; off = float(item.get('width_px', 0) or 0) / 2.0
                if off > 0:
                    for sign in (-1.0, 1.0):
                        sx0 = (s0[0] + px*off*sign) * sx; sy0 = (s0[1] + py*off*sign) * sy
                        sx1 = (e0[0] + px*off*sign) * sx; sy1 = (e0[1] + py*off*sign) * sy
                        axi.plot([sx0, sx1], [sy0, sy1], color=style['edge'], lw=style['aux_lw']+1.2, ls=style['ls'])
                        axi.plot([sx0, sx1], [sy0, sy1], color=style['color'], lw=style['aux_lw'], ls=style['ls'])
            axi.set_title('Selected line / width', fontsize=9)
            axi.set_xlabel(f'X ({unit})')
            axi.set_ylabel(f'Y ({unit})')
            self._add_scale_bar(axi, image, source_key)
            tmpfig.tight_layout()
            return tmpfig

    def _export_profile_image(self):
            item = self._selected_profile_entry()
            if not item:
                messagebox.showinfo('Export profile image', 'No profile to export yet.')
                return
            path = filedialog.asksaveasfilename(defaultextension='.png', filetypes=[('PNG image', '*.png'), ('PDF', '*.pdf'), ('SVG', '*.svg'), ('All files', '*.*')], title='Export selected profile image')
            if not path:
                return
            try:
                tmpfig = self._build_profile_pair_export_figure(item)
                self._save_figure_object(tmpfig, path)
                self._append_logs('Exported profile image: {0}'.format(path))
            except Exception as exc:
                messagebox.showerror('Export profile image failed', str(exc))

    def _export_profile_data_excel(self):
            item = self._selected_profile_entry()
            if not item:
                messagebox.showinfo('Export profile data', 'No profile data to export yet.')
                return
            path = filedialog.asksaveasfilename(defaultextension='.xlsx', filetypes=[('Excel workbook', '*.xlsx')], title='Export selected profile data to Excel')
            if not path:
                return
            try:
                wb = Workbook()
                ws = wb.active
                ws.title = 'profile'
                ws['A1'] = 'title'; ws['B1'] = item.get('title', 'Profile')
                ws['A2'] = 'xlabel'; ws['B2'] = item.get('xlabel', 'Distance')
                ws['A3'] = 'ylabel'; ws['B3'] = item.get('ylabel', 'Intensity')
                ws.cell(row=5, column=1, value=item.get('xlabel', 'Distance'))
                for j, (name, _y) in enumerate(item.get('series', []), start=2):
                    ws.cell(row=5, column=j, value=name)
                x = np.asarray(item.get('x', []), dtype=float)
                series = self._profile_series_for_export(item)
                n = len(x)
                for i in range(n):
                    ws.cell(row=6+i, column=1, value=float(x[i]))
                    for j, (_name, y) in enumerate(series, start=2):
                        val = float(y[i]) if i < len(y) else None
                        ws.cell(row=6+i, column=j, value=val)
                if item.get('image') is not None:
                    meta = wb.create_sheet('selection_meta')
                    meta['A1'] = 'source'; meta['B1'] = str(item.get('source', 'profile'))
                    if item.get('start') is not None:
                        meta['A2'] = 'start_px'; meta['B2'] = str(tuple(item.get('start')))
                    if item.get('end') is not None:
                        meta['A3'] = 'end_px'; meta['B3'] = str(tuple(item.get('end')))
                    meta['A4'] = 'width_px'; meta['B4'] = int(item.get('width_px', 0))
                wb.save(path)
                self._append_logs('Exported profile data: {0}'.format(path))
            except Exception as exc:
                messagebox.showerror('Export profile data failed', str(exc))

    def _fwhm_divisor(self):
            try:
                v = float(self.fwhm_divisor_var.get().strip()) if self.fwhm_divisor_var.get().strip() else 2.355
            except Exception:
                v = 2.355
            if v <= 0:
                v = 2.355
            return float(v)

    def _current_assignments(self, scope='all'):
            assignments = dict(self.reference_overrides)
            assignments = {k: v for k, v in assignments.items() if v}
            if scope == 'target':
                allowed = set(self.target_elements)
                assignments = {k: v for k, v in assignments.items() if k in allowed}
            elif scope == 'background':
                allowed = set(self.background_elements)
                assignments = {k: v for k, v in assignments.items() if k in allowed}
            return assignments

    def _current_fit_lines_by_element(self, assignments, axis):
            er = (float(np.min(axis)), float(np.max(axis))) if np.asarray(axis).size else None
            return {el: self._selected_fit_lines_for_element(el, energy_range=er) for el in assignments.keys()}

    def _raw_minus_bg_array(self):
            src = self.full_manual_solution or self.current_manual_solution or {}
            arr = src.get('background_subtracted') if isinstance(src, dict) else None
            return np.asarray(arr, dtype=float) if arr is not None else None

    def _show_raw_minus_bg_spectrum(self):
            arr = self._raw_minus_bg_array()
            if arr is None:
                messagebox.showinfo('Raw - BG spectrum', 'Run Full global fitting with background elements first.')
                return
            self.use_raw_minus_bg_display.set(True)
            self._append_logs('Displaying raw - background spectrum on the main EDS plot.')
            self._schedule_render_loaded()

    def _normalized_target_fit_source(self):
            value = str(self.target_fit_source_var.get() or 'Raw - Background').strip().lower()
            if value in ('raw_bg', 'raw - background', 'raw-background'):
                return 'raw_bg'
            return 'raw'

    def _run_target_global_fit(self):
            assignments = self._current_assignments(scope='target')
            if not assignments:
                messagebox.showinfo('Target global fitting', 'Assign at least one target element reference first.')
                return
            source_mode = self._normalized_target_fit_source()
            y_override = None
            if source_mode == 'raw_bg':
                raw_bg = self._raw_minus_bg_array()
                if raw_bg is None:
                    messagebox.showinfo('Target global fitting', 'Run Full global fitting first so background components can be removed.')
                    return
                y_override = raw_bg
                self.use_raw_minus_bg_display.set(True)
                self.show_raw_bg_spectrum_var.set(True)
                self.status_var.set('Solving target elements on raw-BG spectrum...')
                self._append_logs('Solving target elements only on raw-BG spectrum...')
            else:
                self.use_raw_minus_bg_display.set(False)
                self.status_var.set('Solving target elements on raw spectrum...')
                self._append_logs('Solving target elements only on raw spectrum...')
            self._schedule_manual_solve(element=None, scope='target', y_override=y_override, enable_reconciliation=True)

    def _baseline_payload(self):
            if not self.loaded or self.loaded.preview_kind != 'spectrum':
                return None
            preview = SpectrumViewService.build_preview(self.loaded)
            x = np.asarray(preview['x'], dtype=float)
            y = np.asarray(preview['y'], dtype=float)
            if getattr(self, 'use_analysis_range_assign', tk.BooleanVar(value=True)).get():
                x, y = self._apply_analysis_mask(x, y)
            mode = (self.background_mode.get().strip().lower() if hasattr(self, 'background_mode') else 'auto') or 'auto'
            window = int(float(self.baseline_window_var.get()))
            sigma = float(self.baseline_sigma_var.get())
            if mode == 'none':
                baseline = np.zeros_like(y)
            elif mode == 'manual range':
                baseline = self._estimate_manual_baseline(x, y, self._manual_background_ranges())
            else:
                baseline = BaselineService.estimate(y, window=window, smooth_sigma=sigma)
            corrected = BaselineService.subtract(y, baseline) if mode != 'none' else np.asarray(y, dtype=float)
            if not self.energy_resolution_var.get().strip():
                try:
                    default_res = PipelineService.energy_resolution_keV(self.loaded.metadata_bundle)
                    self.energy_resolution_var.set('{0:.4f}'.format(float(default_res)))
                except Exception:
                    pass
            return {
                'x': x,
                'raw': y,
                'baseline': baseline,
                'corrected': corrected,
                'bg_subtracted': None,
                'pipeline': None,
                'window': int(window),
                'smooth_sigma': float(sigma),
                'mode': mode,
                'manual_ranges': self._manual_background_ranges(),
            }

    def _solve_assigned_elements(self, element=None, scope='all', y_override=None, enable_reconciliation=None):
            self._pending_solve = None
            if not self.loaded or self.loaded.preview_kind != 'spectrum':
                return
            baseline_payload = self._baseline_payload()
            axis = np.asarray(baseline_payload['x'], dtype=float)
            corrected = np.asarray(baseline_payload['corrected'] if bool(self.background_apply_on_assign.get()) else baseline_payload['raw'], dtype=float)
            try:
                energy_res = self._energy_resolution_spec()
            except Exception:
                energy_res = {'mode': 'constant', 'fwhm_keV': float(PipelineService.energy_resolution_keV(self.loaded.metadata_bundle)), 'divisor': self._fwhm_divisor()}
            if y_override is not None:
                corrected = np.asarray(y_override, dtype=float)
            if element is not None:
                assignments = dict(self.applied_reference_overrides)
                assignments = {k: v for k, v in assignments.items() if v}
                if scope == 'target':
                    assignments = {k: v for k, v in assignments.items() if k in set(self.target_elements)}
                elif scope == 'background':
                    assignments = {k: v for k, v in assignments.items() if k in set(self.background_elements)}
            else:
                assignments = self._current_assignments(scope=scope)
            if not assignments:
                self.current_manual_solution = None
                self._append_logs('No assigned reference lines. Choose an element and set its reference line first.')
                self._schedule_render_loaded()
                return
            mode = self.global_reconcile_mode.get().strip() or 'auto'
            if enable_reconciliation is None:
                enable_reconciliation = True if element is None else (mode == 'auto')
            solution = ManualDeconvService.solve_assigned(
                axis,
                corrected,
                assignments,
                energy_range=(float(np.min(axis)), float(np.max(axis))),
                energy_resolution_keV=energy_res,
                background_elements=self.background_elements,
                excluded_lines_by_element=self.map_exclude_lines_by_element,
                included_lines_by_element=self._current_fit_lines_by_element(assignments, axis),
                search_half_window_keV=self._manual_search_half_window_keV(),
                fit_half_window_keV=self._manual_fit_half_window_keV(),
                enable_reconciliation=enable_reconciliation,
                fwhm_divisor=1.0,
            )
            self.current_manual_solution = solution
            if scope == 'all':
                self.full_manual_solution = solution
                self.target_manual_solution = None
                self.use_raw_minus_bg_display.set(False)
            elif scope == 'target':
                self.target_manual_solution = solution
            reconcile = solution.get('global_reconciliation', {}) or {}
            deconv_mode = 'manual sequential constrained Gaussian mixture fitting + global reconciliation' if reconcile.get('enabled') else 'manual sequential constrained Gaussian mixture fitting (global reconciliation deferred)'
            self.current_pipeline_result = {'manual_solution': True, 'energy_resolution_keV': energy_res, 'fwhm_divisor': 1.0, 'components': solution.get('components', []), 'order': solution.get('order', []), 'deconvolution_mode': deconv_mode, 'commercial_flow_alignment': ['Spectrum correction', 'Element identification', 'Background handling', 'Overlapped line deconvolution', 'Global reconciliation', 'Quantification placeholder', 'Result'], 'global_reconciliation': reconcile, 'global_reconciliation_mode': mode}
            energy_res_log = float(energy_res.get('fwhm_keV', 0.13)) if isinstance(energy_res, dict) else float(energy_res)
            if reconcile.get('enabled'):
                self._append_logs('Solved elements ({5}): {0} | mode={1} | effective_fwhm_keV={2:.4f} | reconciliation model_sum/measured_sum={3:.4f}/{4:.4f}'.format(solution.get('order', []), mode, energy_res_log, float(reconcile.get('model_sum', 0.0)), float(reconcile.get('measured_sum', 0.0)), scope))
            else:
                self._append_logs('Solved elements ({3}): {0} | mode={1} | effective_fwhm_keV={2:.4f} | global reconciliation deferred'.format(solution.get('order', []), mode, energy_res_log, scope))
            self._schedule_render_loaded()

    def _render_loaded(self):
            self._pending_render = None
            self._pending_solve = None
            if not self.loaded:
                return
            self.status_var.set('Rendering...')
            self.update_idletasks()
            try:
                self._update_info_panel()
                if self.loaded.preview_kind == 'spectrum':
                    self._render_spectrum()
                    self.viewer_tabs.select(self.spectrum_panel)
                    if self.current_map is None:
                        self._clear_plot_panel(self.image_panel, 'Select an image dataset or generate a map')
                        self._clear_plot_panel(self.map_panel, 'Generated maps will appear here')
                elif self.loaded.preview_kind == 'image':
                    image = ImageViewService.build_preview(self.loaded)['image']
                    self._render_image_panel(self.image_panel, image, self.loaded.summary.title)
                    self.current_display_image = np.asarray(image)
                    self.current_display_label = self.loaded.summary.title
                    self.viewer_tabs.select(self.image_panel)
                    self._clear_plot_panel(self.spectrum_panel, 'Select an EDS spectrum dataset to view the spectrum')
                else:
                    self._clear_plot_panel(self.spectrum_panel, 'Unknown dataset')
                    self._clear_plot_panel(self.image_panel, 'Unknown dataset')
            except Exception as exc:
                try:
                    self._append_logs('Render failed: {0}'.format(exc))
                except Exception:
                    pass
                try:
                    messagebox.showerror('Render failed', str(exc))
                except Exception:
                    pass
            finally:
                self.status_var.set('Ready')

    def _clear_plot_panel(self, panel, message):
            panel.fig.clear()
            panel.ax = panel.fig.add_subplot(111)
            panel.ax.text(0.5, 0.5, message, ha='center', va='center', transform=panel.ax.transAxes)
            panel.ax.set_xticks([])
            panel.ax.set_yticks([])
            panel.canvas.draw_idle()


    def _bin_width_keV(self, x):
            x = np.asarray(x, dtype=float)
            if x.size < 2:
                return 1.0
            diffs = np.diff(x)
            diffs = diffs[np.isfinite(diffs)]
            if diffs.size == 0:
                return 1.0
            return float(np.median(np.abs(diffs)))

    def _convert_display_y(self, x, y):
            units = str(getattr(self, 'display_units_var', tk.StringVar(value='counts/channel')).get()) if hasattr(self, 'display_units_var') else 'counts/channel'
            y = np.asarray(y, dtype=float)
            bin_keV = max(self._bin_width_keV(x), 1e-9)
            bin_eV = bin_keV * 1000.0
            live = None
            if self.loaded:
                try:
                    live = float(self.loaded.metadata_bundle.live_time_s)
                except Exception:
                    live = None
            label = 'Intensity (counts/channel)'
            if units == 'counts/keV':
                return y / bin_keV, 'Intensity (counts/keV)'
            if units == 'counts/eV':
                return y / bin_eV, 'Intensity (counts/eV)'
            if units == 'cps/eV':
                denom = bin_eV * (live if live and live > 0 else 1.0)
                return y / denom, 'Intensity (cps/eV)'
            if units == 'pulses/eV':
                return y / bin_eV, 'Intensity (pulses/eV)'
            return y, label

    def _apply_manual_y_limits(self, ax):
            try:
                ymin_txt = self.ymin_var.get().strip()
            except Exception:
                ymin_txt = ''
            try:
                ymax_txt = self.ymax_var.get().strip()
            except Exception:
                ymax_txt = ''
            if not ymin_txt and not ymax_txt:
                return
            ymin, ymax = ax.get_ylim()
            try:
                if ymin_txt:
                    ymin = float(ymin_txt)
            except Exception:
                pass
            try:
                if ymax_txt:
                    ymax = float(ymax_txt)
            except Exception:
                pass
            if ymax > ymin:
                ax.set_ylim(ymin, ymax)

    def _component_color(self, idx):
            colors = ['crimson', 'royalblue', 'darkgreen', 'darkorange', 'purple', 'teal', 'brown', 'magenta']
            return colors[idx % len(colors)]

        
    def _energy_resolution_summary_value(self, spec):
        try:
            if isinstance(spec, dict):
                mode = str(spec.get('mode', 'constant')).lower()
                if mode == 'energy_dependent':
                    a = spec.get('a_keV', '')
                    b = spec.get('b_keV2_per_keV', spec.get('b_keV', ''))
                    d = spec.get('divisor', '')
                    return "energy_dependent(a={0}, b={1}, div={2})".format(a, b, d)
                return spec.get('fwhm_keV', spec.get('value_keV', 0.0))
            return spec
        except Exception:
            return spec

    def _render_spectrum(self):
        panel = self.spectrum_panel
        panel.fig.clear()
        solved_targets = []
        solved_background = []
        compset = set()
        if self.current_manual_solution:
            compset.update({c.get('element') for c in self.current_manual_solution.get('components', [])})
        if self.full_manual_solution:
            compset.update({c.get('element') for c in self.full_manual_solution.get('components', [])})
        solved_targets = sorted({e for e in compset if e in set(self.target_elements)})
        solved_background = sorted({e for e in compset if e in set(self.background_elements)})
        solved_display_elements = solved_background + solved_targets
        n_small = len(solved_display_elements)

        # Main raw spectrum + residual/resolution + per-element spectra
        rows = 2 + max(n_small, 0)
        height_ratios = [4.2, 1.55] + ([1.25] * n_small if n_small > 0 else [])
        gs = panel.fig.add_gridspec(rows, 1, height_ratios=height_ratios, hspace=0.10)
        ax = panel.fig.add_subplot(gs[0])
        residual_ax = panel.fig.add_subplot(gs[1], sharex=ax)
        comp_axes = [panel.fig.add_subplot(gs[idx + 2], sharex=ax) for idx in range(n_small)]
        panel.ax = ax

        preview = SpectrumViewService.build_preview(self.loaded)
        self.current_preview = preview
        x_full = np.asarray(preview['x'], dtype=float)
        y_full = np.asarray(preview['y'], dtype=float)
        x, y = self._apply_analysis_mask(x_full, y_full)

        baseline_payload = self._baseline_payload()
        self.current_baseline = baseline_payload
        display_y = np.asarray(y, dtype=float)
        if self.show_raw_bg_spectrum_var.get() and self._raw_minus_bg_array() is not None:
            display_y = self._align_to_analysis_axis(x_full, x, self._raw_minus_bg_array())
        elif baseline_payload and self.show_corrected_var.get() and not self.show_raw_spectrum_var.get():
            display_y = np.asarray(baseline_payload['corrected'], dtype=float)
        if self.use_raw_minus_bg_display.get() and self._raw_minus_bg_array() is not None:
            display_y = np.asarray(self._raw_minus_bg_array(), dtype=float)
        if self.current_manual_solution and self.show_bg_subtracted_var.get():
            bg = self.current_manual_solution.get('background_subtracted')
            if bg is not None:
                display_y = np.asarray(bg, dtype=float)

        raw_display, raw_label = self._convert_display_y(x, y)
        corrected = self._align_to_analysis_axis(x_full, x, baseline_payload['corrected']) if baseline_payload is not None else np.asarray(y, dtype=float)
        if corrected is None:
            corrected = np.asarray(y, dtype=float)
        corrected_display, _ = self._convert_display_y(x, corrected)
        display_y = self._align_to_analysis_axis(x_full, x, display_y)
        if display_y is None:
            display_y = np.asarray(y, dtype=float)
        display_y_converted, display_label = self._convert_display_y(x, display_y)

        # Main spectrum
        if self.show_raw_spectrum_var.get():
            ax.plot(x, raw_display, label='raw spectrum', linewidth=1.0, color='black', alpha=0.95)
        if baseline_payload and self.show_baseline_var.get():
            baseline_arr = self._align_to_analysis_axis(x_full, x, baseline_payload['baseline'])
            if baseline_arr is not None:
                baseline_display, _ = self._convert_display_y(x, baseline_arr)
                ax.plot(x, baseline_display, label='baseline', linewidth=0.9, color='gray', alpha=0.9)
        if baseline_payload and self.show_corrected_var.get():
            ax.plot(x, corrected_display, label='baseline-subtracted', linewidth=0.9, color='tab:blue', alpha=0.9)
        raw_bg_arr = self._raw_minus_bg_array()
        if self.show_raw_bg_spectrum_var.get() and raw_bg_arr is not None:
            raw_bg_aligned = self._align_to_analysis_axis(x_full, x, raw_bg_arr)
            if raw_bg_aligned is not None:
                raw_bg_display, _ = self._convert_display_y(x, raw_bg_aligned)
                ax.plot(x, raw_bg_display, label='raw-BG spectrum', linewidth=1.0, color='tab:purple', alpha=0.9)
        if self.current_manual_solution and self.show_bg_subtracted_var.get():
            bg = self.current_manual_solution.get('background_subtracted')
            if bg is not None:
                bg_arr = self._align_to_analysis_axis(x_full, x, bg)
                if bg_arr is not None:
                    bg_display, _ = self._convert_display_y(x, bg_arr)
                    ax.plot(x, bg_display, label='background-element line-subtracted', linewidth=1.0, color='tab:green', alpha=0.9)

        model_arr = None
        if self.current_manual_solution and self.current_manual_solution.get('reconciled_model') is not None:
            model_arr = self._align_to_analysis_axis(x_full, x, self.current_manual_solution.get('reconciled_model'))
            if model_arr is not None:
                model_display, _ = self._convert_display_y(x, model_arr)
                ax.plot(x, model_display, label='reconciled assigned sum', linewidth=1.2, color='tab:red', alpha=0.85)
        elif self._active_fit_model_array(x_full, x) is not None:
            model_arr = self._active_fit_model_array(x_full, x)
            model_display, _ = self._convert_display_y(x, model_arr)
            ax.plot(x, model_display, label='current fitting sum', linewidth=1.2, color='tab:red', alpha=0.85)

        peaks = PeakDetectionService.detect_xy(x, display_y)
        hint_elements = list(self.loaded.metadata_bundle.element_hints) + list(self.target_elements)
        candidates = LineCandidateService.suggest(peaks, hint_elements)
        self.current_peaks = peaks
        self.current_candidates = candidates

        for peak in peaks[:12]:
            ax.axvline(float(peak.energy_keV), linewidth=0.6, alpha=0.20, color='0.2')

        ymax = float(np.max(display_y_converted)) if len(display_y_converted) else 1.0
        self._draw_selected_xray_lines(ax, x, display_y_converted, ymax)
        self._draw_solution_templates(ax, x, main_axis=True)

        # Residual spectrum + resolution curve
        if model_arr is None:
            model_arr = self._active_fit_model_array(x_full, x)
        if model_arr is None:
            model_arr = np.zeros_like(y, dtype=float)
        residual = np.asarray(y, dtype=float) - np.asarray(model_arr, dtype=float)
        residual_display, residual_label = self._convert_display_y(x, residual)
        residual_ax.axhline(0.0, color='0.35', linewidth=0.8, alpha=0.8)
        residual_ax.plot(x, residual_display, color='tab:olive', linewidth=0.95, alpha=0.95, label='residual (raw - current fitting)')
        residual_ax.set_ylabel(residual_label.replace('Intensity', 'Residual'), fontsize=8)
        residual_ax.tick_params(axis='y', labelsize=7)
        residual_ax.grid(alpha=0.18, linewidth=0.4)

        res_right = residual_ax.twinx()
        fwhm_curve = self._resolution_fwhm_curve_keV(x)
        res_right.plot(x, fwhm_curve, color='tab:orange', linewidth=1.0, alpha=0.90, label='resolution FWHM')
        res_right.set_ylabel('Resolution FWHM (keV)', color='tab:orange', fontsize=8)
        res_right.tick_params(axis='y', labelcolor='tab:orange', labelsize=7)

        # small legend compose
        lines_l, labels_l = residual_ax.get_legend_handles_labels()
        lines_r, labels_r = res_right.get_legend_handles_labels()
        residual_ax.legend(lines_l + lines_r, labels_l + labels_r, loc='upper right', fontsize=7)

        self._draw_target_components(comp_axes, x, solved_display_elements)

        ax.set_ylabel(display_label)
        title_bits = [preview['title']]
        if self.target_elements:
            title_bits.append('Targets: ' + ', '.join(self.target_elements))
        ax.set_title(' | '.join(title_bits))
        rng = self._analysis_energy_range()
        full = self._full_energy_axis_range()
        if rng and full and (rng[0] > full[0] or rng[1] < full[1]):
            ax.axvspan(full[0], rng[0], color='0.9', alpha=0.35)
            ax.axvspan(rng[1], full[1], color='0.9', alpha=0.35)
            residual_ax.axvspan(full[0], rng[0], color='0.9', alpha=0.20)
            residual_ax.axvspan(rng[1], full[1], color='0.9', alpha=0.20)

        # x labels only on bottom-most visible axis
        if comp_axes:
            ax.tick_params(labelbottom=False)
            residual_ax.tick_params(labelbottom=False)
            comp_axes[-1].set_xlabel('Energy (keV)')
            for cax in comp_axes[:-1]:
                cax.tick_params(labelbottom=False)
        else:
            ax.tick_params(labelbottom=False)
            residual_ax.set_xlabel('Energy (keV)')

        ax.set_xlim(float(np.min(x)), float(np.max(x)))
        self._apply_manual_x_limits(ax)
        self._apply_manual_y_limits(ax)
        ax.legend(loc='upper right', fontsize=8)
        panel.fig.tight_layout()
        panel.canvas.draw_idle()

        peak_lines = [
            {
                'energy_keV': round(p.energy_keV, 4),
                'intensity': round(p.intensity, 2),
                'prominence': round(p.prominence, 2),
            }
            for p in peaks[:25]
        ]
        cand_lines = self._candidate_overlay_summary(x)
        solve_summary = None
        if self.current_manual_solution:
            solve_summary = {
                'order': self.current_manual_solution.get('order', []),
                'component_count': len(self.current_manual_solution.get('components', [])),
                'energy_resolution_keV': self._energy_resolution_summary_value(self.current_manual_solution.get('energy_resolution_keV', 0.0)),
                'fit_modes': sorted(list({comp.get('fit_mode', '') for comp in self.current_manual_solution.get('components', []) if comp.get('fit_mode')})),
                'search_half_window_keV': self._manual_search_half_window_keV(),
                'deconv_half_window_keV': self._manual_deconv_half_window_keV(),
            }
        self.log_text.delete('1.0', tk.END)
        self.log_text.insert(tk.END, json.dumps({
            'preview': {
                'title': preview['title'],
                'energy_min_keV': round(float(np.min(preview['x'])), 4) if len(preview['x']) else None,
                'energy_max_keV': round(float(np.max(preview['x'])), 4) if len(preview['x']) else None,
                'analysis_range': [round(float(np.min(x)), 4), round(float(np.max(x)), 4)] if len(x) else None,
            },
            'display_units': self.display_units_var.get(),
            'energy_resolution_spec': self._energy_resolution_spec(),
            'residual_summary': {
                'min': round(float(np.min(residual)), 4) if len(residual) else None,
                'max': round(float(np.max(residual)), 4) if len(residual) else None,
                'rms': round(float(np.sqrt(np.mean(np.square(residual)))), 4) if len(residual) else None,
            },
            'peaks': peak_lines,
            'candidate_lines': cand_lines,
            'solve_summary': solve_summary,
            'logs': list(self.loaded.metadata_bundle.log_messages[-20:]),
        }, indent=2))


    def _line_label_levels(self, items, threshold_keV=0.08, max_levels=7):
        """
        Assign stagger levels to closely spaced spectral labels so they overlap less.
        Returns a dict keyed by id(item) -> level index.
        """
        try:
            ordered = sorted(
                [it for it in list(items or []) if 'energy_keV' in it],
                key=lambda d: float(d.get('energy_keV', 0.0))
            )
        except Exception:
            return {}

        levels = {}
        last_energy_by_level = []
        thr = max(1e-6, float(threshold_keV or 0.08))
        max_lv = max(1, int(max_levels or 7))

        for item in ordered:
            e = float(item.get('energy_keV', 0.0))
            placed = False
            for lv in range(min(len(last_energy_by_level), max_lv)):
                if abs(e - last_energy_by_level[lv]) >= thr:
                    levels[id(item)] = lv
                    last_energy_by_level[lv] = e
                    placed = True
                    break
            if not placed:
                if len(last_energy_by_level) < max_lv:
                    last_energy_by_level.append(e)
                    levels[id(item)] = len(last_energy_by_level) - 1
                else:
                    # Reuse levels cyclically if we run out.
                    lv = min(range(max_lv), key=lambda k: abs(e - last_energy_by_level[k]))
                    lv = (lv + 1) % max_lv
                    levels[id(item)] = lv
                    last_energy_by_level[lv] = e
        return levels

    def _draw_selected_xray_lines(self, ax, x, y, ymax):
            selected = list(dict.fromkeys(list(self.target_elements) + list(self.background_elements)))
            if not selected:
                return
            energy_range = (float(np.min(x)), float(np.max(x)))
            solved = set((self.current_manual_solution or {}).get('by_element', {}).keys())
            draw_items = []
            for element in selected:
                lines = self._selected_show_lines_for_element(element, energy_range=energy_range)
                edges = LineCandidateService.edges_for_element(element, energy_range=energy_range) if hasattr(LineCandidateService, 'edges_for_element') else []
                chosen_line = self.reference_overrides.get(element, '')
                excluded = set(self._excluded_lines_for_element(element))
                for item in lines:
                    entry = dict(item)
                    entry.update({'kind': 'line', 'element': element, 'is_reference': item['line'] == chosen_line, 'is_solved': element in solved, 'is_background': element in self.background_elements, 'excluded': item['line'] in excluded})
                    draw_items.append(entry)
                for edge in edges:
                    entry = dict(edge)
                    entry.update({'kind': 'edge', 'element': element, 'is_reference': False, 'is_solved': False, 'is_background': False, 'excluded': False, 'line': edge['label']})
                    draw_items.append(entry)
            if not draw_items:
                return
            levels = self._line_label_levels(draw_items, threshold_keV=max(0.04, min(0.12, float(self._manual_search_half_window_keV())/3.0 if hasattr(self,'_manual_search_half_window_keV') else 0.08)), max_levels=7)
            xspan = float(np.max(x) - np.min(x)) if len(x) else 1.0
            for item in sorted(draw_items, key=lambda d: (float(d.get('energy_keV', 0.0)), 0 if d.get('kind') == 'edge' else 1)):
                energy = float(item['energy_keV'])
                idx = int(np.argmin(np.abs(x - energy)))
                local_y = float(y[idx]) if 0 <= idx < len(y) else ymax * (0.4 if item.get('kind') == 'line' else 0.25)
                level = int(levels.get(id(item), 0))
                extra = ymax * (0.05 + 0.035 * level)
                if item.get('kind') == 'edge':
                    top = max(local_y * 1.10 + extra * 0.35, ymax * (0.04 + 0.02 * level))
                    color = 'mediumpurple'
                    style = ':'
                    lw = 0.9
                    alpha = 0.72
                    fsize = 5.8
                else:
                    top = max(local_y * 1.22 + extra, ymax * (0.08 + 0.035 * level))
                    is_ref = bool(item.get('is_reference'))
                    if item.get('is_solved'):
                        line_color = '#B00020'
                        text_color = '#7A0016'
                        lw = 2.2 if is_ref else 1.25
                        alpha = 0.94
                    else:
                        if item.get('is_background'):
                            line_color = '#E67E22'
                            text_color = '#8A4B08'
                        else:
                            line_color = '#1F77B4'
                            text_color = '#0B3C6D'
                        lw = 2.0 if is_ref else 1.05
                        alpha = 0.97 if is_ref else 0.88
                    style = '--' if item.get('is_background') else '-'
                    if item.get('excluded'):
                        line_color = '0.50'
                        text_color = '0.25'
                        alpha = 0.60
                        style = ':'
                    fsize = 6.5 if is_ref else 6.0
                ax.vlines(energy, 0.0, top, colors=line_color if item.get('kind') == 'line' else color, linestyles=style, linewidth=lw, alpha=alpha, zorder=2)
                label = '{0} {1}'.format(item.get('element',''), item.get('line',''))
                xoff = ((level % 3) - 1) * xspan * 0.0025
                fontweight = 'bold' if item.get('is_reference') else 'normal'
                label_color = text_color if item.get('kind') == 'line' else color
                ax.text(energy + xoff, top, label, rotation=90, fontsize=fsize, va='bottom', ha='center', color=label_color, fontweight=fontweight, clip_on=False, zorder=3,
                        bbox=dict(boxstyle='round,pad=0.12', facecolor='white', edgecolor='0.82', linewidth=0.35, alpha=0.82 if item.get('kind')=='line' else 0.35))

    def _draw_solution_templates(self, ax, x, main_axis=False):
            solution = self.current_manual_solution or {}
            components = solution.get('components', [])
            if not components:
                return
            by_element = {}
            for comp in components:
                by_element.setdefault(comp.get('element'), []).append(comp)
            for eidx, element in enumerate(sorted(by_element.keys())):
                color = self._component_color(eidx)
                for comp in sorted(by_element[element], key=lambda d: float(d.get('centroid_keV', 0.0)), reverse=True):
                    template = self._align_to_analysis_axis(self.current_preview['x'], x, comp.get('template', np.zeros_like(self.current_preview['x'])))
                    if template is None:
                        continue
                    template_display, _ = self._convert_display_y(x, template)
                    linestyle = '-' if comp.get('is_reference') else '--'
                    linewidth = 1.3 if comp.get('is_reference') else 1.0
                    alpha = 0.95 if comp.get('is_reference') else 0.8
                    ax.plot(x, template_display, color=color, linewidth=linewidth, linestyle=linestyle, alpha=alpha)
                    centroid = float(comp.get('centroid_keV', comp.get('theory_energy_keV', 0.0)))
                    height = float(np.max(template_display)) if template_display.size else 0.0
                    label = '{0} {1}'.format(comp.get('element',''), comp.get('line',''))
                    ax.text(centroid, height * 1.03 if height > 0 else 0.0, label, color=color, rotation=90, fontsize=6, va='bottom', ha='center')

    def _draw_target_components(self, comp_axes, x, solved_targets):
            if not comp_axes:
                return
            solution = self.current_manual_solution or {}
            full_solution = self.full_manual_solution or {}
            components = []
            seen = set()
            for item in solution.get('components', []):
                if item.get('element') in set(self.target_elements):
                    components.append(item); seen.add((item.get('element'), item.get('line'), float(item.get('centroid_keV', item.get('theory_energy_keV', 0.0)))))
            for item in full_solution.get('components', []):
                key=(item.get('element'), item.get('line'), float(item.get('centroid_keV', item.get('theory_energy_keV', 0.0))))
                if item.get('element') in set(self.background_elements) and key not in seen:
                    components.append(item)
            if not components:
                comp_axes[0].clear()
                comp_axes[0].text(0.5, 0.5, 'Apply one element at a time to show separated components', transform=comp_axes[0].transAxes, ha='center', va='center')
                for ax in comp_axes[1:]:
                    ax.clear(); ax.axis('off')
                return
            by_element = {}
            for item in components:
                by_element.setdefault(item['element'], []).append(item)
            bg_names = sorted([e for e in by_element.keys() if e in set(self.background_elements)])
            tgt_names = solved_targets or sorted([e for e in by_element.keys() if e in set(self.target_elements)])
            names = []
            for _n in bg_names + tgt_names:
                if _n in by_element and _n not in names:
                    names.append(_n)
            for ax_idx, ax in enumerate(comp_axes):
                ax.clear()
                if ax_idx >= len(names):
                    ax.axis('off')
                    continue
                element = names[ax_idx]
                comps = sorted(by_element.get(element, []), key=lambda d: float(d.get('centroid_keV', 0.0)), reverse=True)
                if not comps:
                    ax.axis('off')
                    continue
                color = self._component_color(ax_idx)
                element_sum = np.zeros_like(x, dtype=float)
                for comp in comps:
                    template = self._align_to_analysis_axis(self.current_preview['x'], x, comp.get('template', np.zeros_like(self.current_preview['x'])))
                    if template is None:
                        continue
                    element_sum += template
                    template_display, ylab = self._convert_display_y(x, template)
                    linestyle = '-' if comp.get('is_reference') else '--'
                    ax.plot(x, template_display, color=color, linewidth=1.2, linestyle=linestyle, alpha=0.9)
                    centroid = float(comp.get('centroid_keV', comp.get('theory_energy_keV', 0.0)))
                    ax.axvline(centroid, color=color, linewidth=0.8, alpha=0.25)
                    peak = float(np.max(template_display)) if template_display.size else 0.0
                    label = '{0}'.format(comp.get('line',''))
                    ax.text(centroid, peak * 1.03 if peak > 0 else 0.0, label, color=color, rotation=90, fontsize=6, va='bottom', ha='center')
                sum_display, ylab = self._convert_display_y(x, element_sum)
                ax.plot(x, sum_display, color='black', linewidth=1.8, alpha=0.95, label='solved sum')
                ax.fill_between(x, 0, sum_display, alpha=0.10, color=color)
                ax.legend(loc='upper left', fontsize=7, title=element, title_fontsize=8)
            comp_axes[-1].set_xlabel('Energy (keV)')
    def _render_image_panel(self, panel, image, title, overlay_line=None, overlay_width=None):
            panel.fig.clear()
            ax = panel.fig.add_subplot(111)
            panel.ax = ax
            source = 'quant' if panel is self.quant_panel else ('map' if panel is self.map_panel else 'image')
            extent, sx, sy, unit = self._physical_extent(image, source)
            ax.imshow(image, extent=extent, origin='upper', interpolation='nearest')
            if overlay_line is not None:
                ax.plot([overlay_line[0][0]*sx, overlay_line[1][0]*sx], [overlay_line[0][1]*sy, overlay_line[1][1]*sy], linewidth=2, color='yellow')
                if overlay_width is not None:
                    start_xy, end_xy = overlay_line
                    dx = float(end_xy[0] - start_xy[0]); dy = float(end_xy[1] - start_xy[1])
                    length = max((dx ** 2 + dy ** 2) ** 0.5, 1e-6)
                    px = -dy / length; py = dx / length
                    off = float(overlay_width) / 2.0
                    for sign in (-1.0, 1.0):
                        sx0 = (start_xy[0] + px * off * sign) * sx
                        sy0 = (start_xy[1] + py * off * sign) * sy
                        sx1 = (end_xy[0] + px * off * sign) * sx
                        sy1 = (end_xy[1] + py * off * sign) * sy
                        ax.plot([sx0, sx1], [sy0, sy1], linewidth=1, linestyle='--', color='yellow')
            ax.set_title(title)
            ax.set_xlabel(f'X ({unit})')
            ax.set_ylabel(f'Y ({unit})')
            self._add_scale_bar(ax, image, source)
            panel.canvas.draw_idle()

    def _render_map_gallery(self, preview=None):
            panel = self.map_panel
            panel.fig.clear()
            if not self.generated_maps:
                self.current_combined_map = None
                self._clear_plot_panel(panel, 'Generated maps will appear here')
                return
            maps = [item for item in self.generated_maps if item.get('kind') == 'map']
            if not maps:
                self.current_combined_map = None
                self._clear_plot_panel(panel, 'Generated maps will appear here')
                return
            self._refresh_map_display_arrays()
            arrs = [np.asarray(item.get('map_display', item.get('map_raw', item['map'])), dtype=float) for item in maps]
            combined = np.sum(np.stack(arrs, axis=0), axis=0)
            self.current_combined_map = combined
            def _parse_float(var):
                try:
                    s = var.get().strip()
                    return None if s == '' else float(s)
                except Exception:
                    return None
            vmin = _parse_float(self.map_vmin_var)
            vmax = _parse_float(self.map_vmax_var)
            if vmin is None:
                vmin = min(float(np.nanmin(a)) for a in arrs)
            if vmax is None:
                vmax = max(float(np.nanmax(a)) for a in arrs)
            if vmax <= vmin:
                vmax = vmin + 1.0
            n_small = len(maps)
            cols = min(3, max(1, n_small))
            rows_small = int(np.ceil(n_small / float(cols))) if n_small else 1
            gs = panel.fig.add_gridspec(1 + rows_small, cols, height_ratios=[2.2] + [1.0] * rows_small)
            ax0 = panel.fig.add_subplot(gs[0, :])
            extent0, sx0, sy0, unit0 = self._physical_extent(combined, 'map')
            im0 = ax0.imshow(combined, origin='upper', extent=extent0, cmap='viridis', interpolation='nearest')
            ax0.set_title('Combined map sum')
            panel.fig.colorbar(im0, ax=ax0, fraction=0.022, pad=0.02)
            self._add_scale_bar(ax0, combined, 'map')
            if preview and preview.get('points'):
                pts_px = preview.get('points', [])
                pts = [self._pixel_to_display_coords('map', p[0], p[1], combined) for p in pts_px]
                xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
                style = self._overlay_style(bright=False)
                ax0.scatter(xs, ys, s=36, c=style['color'], edgecolors=style['edge'], zorder=6)
                if len(pts) >= 2:
                    p0, p1 = pts[0], pts[1]
                    p0px, p1px = pts_px[0], pts_px[1]
                    ax0.plot([p0[0], p1[0]], [p0[1], p1[1]], 'y--', lw=2)
                    width_px = float(preview.get('width_px', 0) or 0)
                    if width_px > 0:
                        sxm, sym, _u = self._spatial_calibration('map')
                        dx = float(p1px[0] - p0px[0]); dy = float(p1px[1] - p0px[1])
                        length = max((dx*dx+dy*dy)**0.5, 1e-9)
                        pxn = -dy / length; pyn = dx / length
                        offx = pxn * (width_px/2.0) * sxm
                        offy = pyn * (width_px/2.0) * sym
                        for sign in (-1.0, 1.0):
                            ax0.plot([p0[0] + offx*sign, p1[0] + offx*sign], [p0[1] + offy*sign, p1[1] + offy*sign], color='yellow', lw=1, ls=':')
            idx = 0
            for r in range(rows_small):
                for c in range(cols):
                    ax = panel.fig.add_subplot(gs[1+r, c])
                    if idx < len(maps):
                        item = maps[idx]
                        arr = np.asarray(item.get('map_display', item.get('map_raw', item['map'])), dtype=float)
                        extent, sx, sy, unit = self._physical_extent(arr, 'map')
                        im = ax.imshow(arr, vmin=vmin, vmax=vmax, extent=extent, origin='upper', interpolation='nearest')
                        ax.set_title(item['label'], fontsize=9)
                        ax.set_xticks([]); ax.set_yticks([])
                        self._add_scale_bar(ax, arr, 'map')
                        panel.fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
                    else:
                        ax.axis('off')
                    idx += 1
            self.current_map = combined
            self.current_map_meta = {'label': 'Combined map sum', 'kind': 'map_combined', 'display_filtered': bool(self.map_filter_enabled_var.get())}
            self.current_display_image = combined
            self.current_display_label = 'Combined map sum'
            panel.ax = ax0
            panel.fig.tight_layout()
            panel.canvas.draw_idle()


    def _on_panel_double_click(self, event, panel_name):
            if not getattr(event, 'dblclick', False):
                return
            self._toggle_zoom_window(panel_name)

    def _toggle_zoom_window(self, panel_name):
            if panel_name in self._zoom_windows:
                try:
                    self._zoom_windows.pop(panel_name).destroy()
                except Exception:
                    pass
                return
            panel = getattr(self, panel_name + '_panel')
            win = tk.Toplevel(self)
            win.title(panel_name.capitalize() + ' zoom')
            fig = Figure(figsize=(12, 8), dpi=110)
            canvas = FigureCanvasTkAgg(fig, master=win)
            canvas.get_tk_widget().pack(fill='both', expand=True)
            ax = fig.add_subplot(111)
            self._copy_axes(panel.ax, ax)
            canvas.draw_idle()
            def _close(event=None):
                if getattr(event, 'dblclick', True):
                    try:
                        win.destroy()
                    except Exception:
                        pass
            canvas.mpl_connect('button_press_event', _close)
            win.bind('<Destroy>', lambda e: self._zoom_windows.pop(panel_name, None))
            self._zoom_windows[panel_name] = win

    def _copy_axes(self, src_ax, dst_ax):
            for line in src_ax.lines:
                dst_ax.plot(line.get_xdata(), line.get_ydata(), linestyle=line.get_linestyle(), linewidth=line.get_linewidth())
            for im in src_ax.images:
                dst_ax.imshow(im.get_array())
            for col in src_ax.collections:
                try:
                    segs = col.get_segments()
                    for seg in segs:
                        dst_ax.plot(seg[:,0], seg[:,1], linewidth=1)
                except Exception:
                    pass
            dst_ax.set_title(src_ax.get_title())
            dst_ax.set_xlabel(src_ax.get_xlabel())
            dst_ax.set_ylabel(src_ax.get_ylabel())
    def _set_default_axis_ranges(self):
            if not (self.loaded and self.loaded.preview_kind == 'spectrum'):
                return
            try:
                preview = SpectrumViewService.build_preview(self.loaded)
                x = np.asarray(preview['x'], dtype=float)
                if x.size:
                    self.xmin_var.set('{0:.4f}'.format(float(np.min(x))))
                    self.xmax_var.set('{0:.4f}'.format(float(np.max(x))))
                    self.analysis_xmin_var.set('{0:.4f}'.format(float(np.min(x))))
                    self.analysis_xmax_var.set('{0:.4f}'.format(float(np.max(x))))
            except Exception:
                pass


    def _sync_filter2d_controls_from_target(self, *_args):
            target = (self.filter2d_target_var.get() or 'element map').strip().lower()
            if target == 'quant map':
                self.filter2d_enabled_var.set(bool(self.quant_filter_enabled_var.get()))
                self.filter2d_method_var.set(self.quant_filter_method_var.get())
                self.filter2d_param1_var.set(self.quant_filter_param1_var.get())
                self.filter2d_param2_var.set(self.quant_filter_param2_var.get())
            else:
                self.filter2d_enabled_var.set(bool(self.map_filter_enabled_var.get()))
                self.filter2d_method_var.set(self.map_filter_method_var.get())
                self.filter2d_param1_var.set(self.map_filter_param1_var.get())
                self.filter2d_param2_var.set(self.map_filter_param2_var.get())
            self._update_filter_help_labels()

    def _apply_filter2d_settings(self):
            target = (self.filter2d_target_var.get() or 'element map').strip().lower()
            if target == 'quant map':
                self.quant_filter_enabled_var.set(bool(self.filter2d_enabled_var.get()))
                self.quant_filter_method_var.set(self.filter2d_method_var.get())
                self.quant_filter_param1_var.set(self.filter2d_param1_var.get())
                self.quant_filter_param2_var.set(self.filter2d_param2_var.get())
                self._apply_quant_filter_settings()
            else:
                self.map_filter_enabled_var.set(bool(self.filter2d_enabled_var.get()))
                self.map_filter_method_var.set(self.filter2d_method_var.get())
                self.map_filter_param1_var.set(self.filter2d_param1_var.get())
                self.map_filter_param2_var.set(self.filter2d_param2_var.get())
                self._apply_map_filter_settings()
            self._sync_filter2d_controls_from_target()

    def _export_current_filter2d_target(self):
            target = (self.filter2d_target_var.get() or 'element map').strip().lower()
            if target == 'quant map':
                self._export_quant_maps_bundle()
            else:
                self._export_map_bundle()

    def _filter_help_text(self, family, method):
            method = str(method or '').strip().lower()
            if family in ('map','quant'):
                if method == 'gaussian':
                    return 'Param1 = sigma (blur strength), Param2 = unused'
                if method == 'median':
                    return 'Param1 = kernel size (odd integer), Param2 = unused'
                if method == 'mean':
                    return 'Param1 = kernel size, Param2 = unused'
                if method == 'tv':
                    return 'Param1 = weight (higher = stronger denoise), Param2 = unused'
                if method == 'nlm':
                    return 'Param1 = patch size, Param2 = h strength (blank = auto)'
            else:
                if method == 'savgol':
                    return 'Param1 = window length (odd), Param2 = polynomial order'
                if method == 'gaussian':
                    return 'Param1 = sigma, Param2 = unused'
                if method == 'median':
                    return 'Param1 = kernel size (odd), Param2 = unused'
                if method == 'mean':
                    return 'Param1 = window size, Param2 = unused'
            return 'Set the method first.'

    def _update_filter_help_labels(self):
            try:
                if hasattr(self, 'map_filter_desc_label'):
                    if hasattr(self, 'map_filter_desc_label'):
                        self.map_filter_desc_label.configure(text=self._filter_help_text('map', self.map_filter_method_var.get()))
                if hasattr(self, 'quant_filter_desc_label'):
                    self.quant_filter_desc_label.configure(text=self._filter_help_text('quant', self.quant_filter_method_var.get()))
                if hasattr(self, 'filter2d_desc_label'):
                    fam = 'quant' if (self.filter2d_target_var.get() or '').strip().lower() == 'quant map' else 'map'
                    self.filter2d_desc_label.configure(text=self._filter_help_text(fam, self.filter2d_method_var.get()))
                if hasattr(self, 'profile_filter_desc_label'):
                    txt = self._filter_help_text('profile', self.profile_filter_method_var.get())
                    self.profile_filter_desc_label.configure(text=txt)
                    if hasattr(self, 'profile_filter_desc_label_top'):
                        self.profile_filter_desc_label_top.configure(text=txt)
            except Exception:
                pass

    def _get_quant_element_colors(self):
            palette = [
                '#ff4d4d', '#00c853', '#2962ff', '#ffd600', '#aa00ff', '#00b8d4',
                '#ff6d00', '#7cb342', '#d81b60', '#5d4037', '#3949ab', '#00897b'
            ]
            colors = {}
            for idx, q in enumerate(self.quant_maps):
                colors[q.get('element', f'E{idx+1}')] = palette[idx % len(palette)]
            return colors

    def _compose_quant_rgb(self):
            if not self.quant_maps:
                return None
            colors = self._get_quant_element_colors()
            base = np.zeros((*np.asarray(self.quant_maps[0].get('map_display', self.quant_maps[0].get('map_raw', self.quant_maps[0]['map'])), dtype=float).shape, 3), dtype=float)
            for q in self.quant_maps:
                arr = np.asarray(q.get('map_display', q.get('map_raw', q['map'])), dtype=float)
                if arr.size == 0:
                    continue
                arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
                scale = float(np.percentile(arr, 99.0)) if np.any(arr > 0) else float(np.max(arr))
                if not np.isfinite(scale) or scale <= 0:
                    scale = 1.0
                norm = np.clip(arr / scale, 0.0, 1.0)
                rgb = np.asarray(mcolors.to_rgb(colors.get(q.get('element'), '#ffffff')), dtype=float)
                base += norm[..., None] * rgb[None, None, :]
            mx = float(np.max(base)) if base.size else 0.0
            if mx > 0:
                base = np.clip(base / mx, 0.0, 1.0)
            return base

    def _overlay_style(self, bright=False):
            if bright:
                return {'color': 'white', 'edge': 'black', 'lw': 2.4, 'aux_lw': 1.3, 'ls': '--'}
            return {'color': 'yellow', 'edge': 'black', 'lw': 1.8, 'aux_lw': 0.9, 'ls': '--'}

    def _save_current_panel_figure(self, panel, path):
            fig = getattr(panel, 'fig', None)
            if fig is None or not getattr(fig, 'axes', None):
                raise RuntimeError('Panel figure is not available.')
            fig.canvas.draw()
            fig.savefig(path, dpi='figure')

    def _save_array_png(self, arr, path, cmap_name='turbo', vmin=None, vmax=None, source='image', title='', add_colorbar=True, legend_items=None):
            arr = np.asarray(arr)
            fig = Figure(figsize=(6.6, 6.0), dpi=180)
            ax = fig.add_subplot(111)
            if arr.ndim == 3 and arr.shape[2] in (3, 4):
                ax.imshow(arr, origin='upper', interpolation='nearest', extent=self._physical_extent(arr, source)[0])
            else:
                arrf = np.asarray(arr, dtype=float)
                if vmin is None:
                    vmin = float(np.nanmin(arrf)) if arrf.size else 0.0
                if vmax is None:
                    vmax = float(np.nanmax(arrf)) if arrf.size else 1.0
                if not np.isfinite(vmin):
                    vmin = 0.0
                if not np.isfinite(vmax) or vmax <= vmin:
                    vmax = vmin + 1.0
                extent, _sx, _sy, _unit = self._physical_extent(arrf, source)
                im = ax.imshow(arrf, origin='upper', cmap=cmap_name, vmin=vmin, vmax=vmax, interpolation='nearest', extent=extent)
                if add_colorbar:
                    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
            if title:
                ax.set_title(title)
            extent, _sx, _sy, unit = self._physical_extent(arr, source)
            ax.set_xlabel(f'X ({unit})')
            ax.set_ylabel(f'Y ({unit})')
            self._add_scale_bar(ax, arr, source)
            if legend_items:
                handles = []
                for label, color in legend_items:
                    handles.append(Line2D([0], [0], color=color, lw=4, label=str(label)))
                if handles:
                    ax.legend(handles=handles, fontsize=7, loc='upper right', framealpha=0.85)
            fig.tight_layout()
            fig.savefig(path, dpi=180)

    def _profile_series_for_export(self, item):
            series = []
            for name, y in item.get('series', []):
                arr = np.asarray(y, dtype=float)
                series.append((name, np.asarray(self._apply_profile_filter_to_array(arr), dtype=float)))
            return series

    def _safe_float(self, text, default=None):
            try:
                s = str(text).strip()
                return default if s == '' else float(s)
            except Exception:
                return default

    def _safe_int(self, text, default=None):
            try:
                s = str(text).strip()
                return default if s == '' else int(round(float(s)))
            except Exception:
                return default

    def _map_filter_kwargs(self):
            method = self.map_filter_method_var.get().strip().lower()
            p1 = self._safe_float(self.map_filter_param1_var.get(), 1.0)
            p2 = self._safe_float(self.map_filter_param2_var.get(), None)
            if method == 'gaussian':
                return {'sigma': p1 if p1 is not None else 1.0}
            if method in ('median', 'mean'):
                return {'size': self._safe_int(self.map_filter_param1_var.get(), 3)}
            if method == 'tv':
                return {'weight': p1 if p1 is not None else 0.08}
            if method == 'nlm':
                out = {'patch_size': self._safe_int(self.map_filter_param1_var.get(), 5), 'patch_distance': 6}
                if p2 is not None:
                    out['h'] = p2
                return out
            return {}

    def _quant_filter_kwargs(self):
            method = self.quant_filter_method_var.get().strip().lower()
            p1 = self._safe_float(self.quant_filter_param1_var.get(), 1.0)
            p2 = self._safe_float(self.quant_filter_param2_var.get(), None)
            if method == 'gaussian':
                return {'sigma': p1 if p1 is not None else 1.0}
            if method in ('median', 'mean'):
                return {'size': self._safe_int(self.quant_filter_param1_var.get(), 3)}
            if method == 'tv':
                return {'weight': p1 if p1 is not None else 0.08}
            if method == 'nlm':
                out = {'patch_size': self._safe_int(self.quant_filter_param1_var.get(), 5), 'patch_distance': 6}
                if p2 is not None:
                    out['h'] = p2
                return out
            return {}

    def _profile_filter_kwargs(self):
            method = self.profile_filter_method_var.get().strip().lower()
            if method == 'savgol':
                return {
                    'window_length': self._safe_int(self.profile_filter_param1_var.get(), 9),
                    'polyorder': self._safe_int(self.profile_filter_param2_var.get(), 2),
                }
            if method == 'gaussian':
                return {'sigma': self._safe_float(self.profile_filter_param1_var.get(), 1.0)}
            if method in ('median', 'mean'):
                return {'size': self._safe_int(self.profile_filter_param1_var.get(), 5)}
            return {}

    def _apply_map_filter_to_array(self, arr):
            raw = np.asarray(arr, dtype=float)
            if not self.map_filter_enabled_var.get():
                return raw
            return FilterService.apply_2d(raw, method=self.map_filter_method_var.get(), **self._map_filter_kwargs())

    def _apply_quant_filter_to_array(self, arr):
            raw = np.asarray(arr, dtype=float)
            if not self.quant_filter_enabled_var.get():
                return raw
            return FilterService.apply_2d(raw, method=self.quant_filter_method_var.get(), **self._quant_filter_kwargs())

    def _apply_profile_filter_to_array(self, arr):
            raw = np.asarray(arr, dtype=float)
            if not self.profile_filter_enabled_var.get():
                return raw
            return FilterService.apply_1d(raw, method=self.profile_filter_method_var.get(), **self._profile_filter_kwargs())

    def _refresh_map_display_arrays(self):
            for item in self.generated_maps:
                if item.get('kind') == 'map':
                    raw = np.asarray(item.get('map_raw', item.get('map')), dtype=float)
                    item['map_raw'] = raw
                    item['map_display'] = self._apply_map_filter_to_array(raw)
                    item['display_filtered'] = bool(self.map_filter_enabled_var.get())

    def _refresh_quant_display_arrays(self):
            for item in self.quant_maps:
                raw = np.asarray(item.get('map_raw', item.get('map')), dtype=float)
                item['map_raw'] = raw
                item['map_display'] = self._apply_quant_filter_to_array(raw)
                item['display_filtered'] = bool(self.quant_filter_enabled_var.get())
            if self.quant_maps:
                self.current_quant_map = np.sum(np.stack([np.asarray(q.get('map_display', q.get('map_raw', q['map'])), dtype=float) for q in self.quant_maps], axis=0), axis=0)
                self.current_quant_rgb = self._compose_quant_rgb()

    def _apply_map_filter_settings(self):
            self._refresh_map_display_arrays()
            if self.generated_maps:
                self._render_map_gallery()
            self.map_status_var.set('Map display filter updated')

    def _apply_quant_filter_settings(self):
            self._refresh_quant_display_arrays()
            if self.quant_maps:
                self._render_quant_gallery(area_table=self.current_quant_roi_table if self.current_quant_roi_table else None)
            self.map_status_var.set('Quant display filter updated')

    def _apply_profile_filter_settings(self):
            if self.profile_pair_history:
                self._render_profile_pairs()
            elif self.profile_history:
                self._render_profile_history()
            self.map_status_var.set('Profile display filter updated')

    def _export_array_bundle(self, items, kind='map'):
            if not items:
                messagebox.showinfo('Export', f'No {kind} data to export.')
                return
            directory = filedialog.askdirectory(title=f'Choose folder for {kind} export')
            if not directory:
                return
            manifest = []
            if kind == 'map':
                combined = np.asarray(self.current_combined_map, dtype=float) if self.current_combined_map is not None else None
                if combined is not None and combined.size:
                    combined_path = os.path.join(directory, 'combined_map_sum_display.png')
                    self._save_array_png(combined, combined_path, cmap_name='turbo', source='map', title='Combined map sum', add_colorbar=True)
                    manifest.append({'label': 'Combined map sum', 'display_png': os.path.basename(combined_path), 'display_filtered': bool(self.map_filter_enabled_var.get())})
            for item in items:
                label = str(item.get('label', item.get('element', kind))).replace(' ', '_').replace('/', '_')
                disp = np.asarray(item.get('map_display', item.get('map_raw', item.get('map'))))
                disp_path = os.path.join(directory, f'{label}_display.png')
                if kind == 'quant':
                    self._save_array_png(disp, disp_path, cmap_name='turbo', vmin=0.0, vmax=100.0, source='quant', title=item.get('label', label), add_colorbar=True)
                else:
                    self._save_array_png(disp, disp_path, cmap_name='turbo', source='map', title=item.get('label', label), add_colorbar=True)
                manifest.append({'label': item.get('label', label), 'display_png': os.path.basename(disp_path), 'display_filtered': bool(item.get('display_filtered', False))})
            if kind == 'quant' and self.current_quant_rgb is not None:
                composite_path = os.path.join(directory, 'combined_quant_color.png')
                legend_items = [(q.get('element'), self._get_quant_element_colors().get(q.get('element'), '#ffffff')) for q in self.quant_maps]
                self._save_array_png(self.current_quant_rgb, composite_path, source='quant', title='Combined quant color composite', add_colorbar=False, legend_items=legend_items)
                manifest.append({'label': 'Combined quant color composite', 'display_png': os.path.basename(composite_path), 'display_filtered': bool(self.quant_filter_enabled_var.get())})
            with open(os.path.join(directory, f'{kind}_export_manifest.json'), 'w', encoding='utf-8') as f:
                json.dump(manifest, f, indent=2, ensure_ascii=False)
            messagebox.showinfo('Export', f'Saved {len(manifest)} {kind} PNG files to {directory}')

    def _export_map_bundle(self):
            self._export_array_bundle([m for m in self.generated_maps if m.get('kind') == 'map'], kind='map')

    def _export_quant_maps_bundle(self):
            self._export_array_bundle(self.quant_maps, kind='quant')

    def _clear_generated_maps(self):
            self.generated_maps = []
            self.current_map = None
            self.current_map_meta = None
            self.current_combined_map = None
            for item in self.result_tree.get_children():
                self.result_tree.delete(item)
            self._render_map_gallery()
            self.map_status_var.set('Generated maps cleared')

    def _clear_quant_maps(self):
            self.quant_maps = []
            self.current_quant_map = None
            self.current_quant_rgb = None
            self.current_quant_meta = None
            self.current_quant_roi_table = []
            self.quant_display_mode = 'gallery'
            self._render_quant_gallery()
            self.map_status_var.set('Quantification maps cleared')

    def _return_to_quant_gallery(self):
            self.quant_display_mode = 'gallery'
            self._render_quant_gallery(area_table=self.current_quant_roi_table if self.current_quant_roi_table else None)
            self.viewer_tabs.select(self.quant_panel)

    def _return_to_map_gallery(self):
            self._render_map_gallery()
            self.viewer_tabs.select(self.map_panel)
            self.map_status_var.set('Showing full map gallery')

    def _apply_manual_x_limits(self, ax):
            try:
                xmin_txt = self.xmin_var.get().strip()
            except Exception:
                xmin_txt = ''
            try:
                xmax_txt = self.xmax_var.get().strip()
            except Exception:
                xmax_txt = ''
            if not xmin_txt and not xmax_txt:
                return
            xmin, xmax = ax.get_xlim()
            try:
                if xmin_txt:
                    xmin = float(xmin_txt)
            except Exception:
                pass
            try:
                if xmax_txt:
                    xmax = float(xmax_txt)
            except Exception:
                pass
            if xmax > xmin:
                ax.set_xlim(xmin, xmax)

    def _update_info_panel(self):
            if not self.loaded:
                return
            payload = {
                'summary': self.loaded.summary.__dict__,
                'metadata_bundle': self.loaded.metadata_bundle.__dict__,
                'target_elements': self.target_elements,
                'background_elements': self.background_elements,
                'generated_maps': [
                    {'id': item['id'], 'label': item['label'], 'shape': list(np.asarray(item['map']).shape), 'method': item.get('meta', {}).get('method')} for item in self.generated_maps
                ],
                'current_pipeline': self.current_pipeline_result,
                'processing_flow': ['Spectrum correction (baseline/manual background templates)', 'Element identification', 'Background / residual handling', 'Manual sequential deconvolution (reference-guided all-line bounded Gaussian mixture fitting)', 'Quantification placeholder', 'Result / maps / profiles'],
            }
            self.info_text.delete('1.0', 'end')
            self.info_text.insert('end', json.dumps(payload, indent=2, ensure_ascii=False, default=str))

    def _append_logs(self, message):
            self.logs_text.insert('end', message + '\n')
            self.logs_text.see('end')

    def _full_energy_axis_range(self):
            if not self.loaded or self.loaded.preview_kind != 'spectrum':
                return None
            try:
                axis = np.asarray(self.loaded.signal.axes_manager.signal_axes[0].axis, dtype=float)
                return float(np.min(axis)), float(np.max(axis))
            except Exception:
                return None

    def _analysis_energy_range(self):
            full = self._full_energy_axis_range()
            if full is None:
                return None
            mode = self.analysis_range_mode.get().strip() if hasattr(self,'analysis_range_mode') else 'full'
            if mode == 'full':
                return full
            xmin, xmax = full
            try:
                if self.analysis_xmin_var.get().strip():
                    xmin = max(xmin, float(self.analysis_xmin_var.get().strip()))
            except Exception:
                pass
            try:
                if self.analysis_xmax_var.get().strip():
                    xmax = min(xmax, float(self.analysis_xmax_var.get().strip()))
            except Exception:
                pass
            return (xmin, xmax) if xmax > xmin else full

    def _energy_axis_range(self):
            return self._analysis_energy_range() if getattr(self, 'use_analysis_range_assign', tk.BooleanVar(value=True)).get() else self._full_energy_axis_range()

    def _set_analysis_full_range(self):
            full = self._full_energy_axis_range()
            if full:
                self.analysis_range_mode.set('full')
                self.analysis_xmin_var.set(f'{full[0]:.4f}')
                self.analysis_xmax_var.set(f'{full[1]:.4f}')
                self._schedule_render_loaded()

    def _set_analysis_current_xrange(self):
            try:
                xmin, xmax = self.spectrum_panel.ax.get_xlim()
                if xmax > xmin:
                    self.analysis_range_mode.set('current x-range')
                    self.analysis_xmin_var.set(f'{xmin:.4f}')
                    self.analysis_xmax_var.set(f'{xmax:.4f}')
                    self._schedule_render_loaded()
            except Exception:
                pass

    def _apply_analysis_range(self):
            if self.analysis_range_mode.get().strip() == 'manual' and self._analysis_energy_range() is None:
                messagebox.showinfo('Analysis range', 'Set a valid manual analysis range.')
                return
            self._append_logs('Analysis energy range applied: {0}'.format(self._analysis_energy_range()))
            self._schedule_render_loaded()

    def _apply_analysis_mask(self, x, *ys):
            rng = self._analysis_energy_range()
            if rng is None:
                return (x,) + ys
            x = np.asarray(x, dtype=float)
            mask = (x >= rng[0]) & (x <= rng[1])
            if not np.any(mask):
                return (x,) + ys
            out = [x[mask]]
            for y in ys:
                arr = np.asarray(y)
                out.append(arr[mask] if arr.shape == x.shape else arr)
            return tuple(out)

    def _analysis_mask_for_axis(self, x):
            rng = self._analysis_energy_range()
            x = np.asarray(x, dtype=float)
            if rng is None:
                return np.ones_like(x, dtype=bool)
            mask = (x >= rng[0]) & (x <= rng[1])
            return mask if np.any(mask) else np.ones_like(x, dtype=bool)

    def _align_to_analysis_axis(self, x_full, x_display, arr):
            arr = np.asarray(arr, dtype=float)
            x_full = np.asarray(x_full, dtype=float)
            x_display = np.asarray(x_display, dtype=float)
            if arr.shape == x_display.shape:
                return arr
            if arr.shape == x_full.shape:
                mask = self._analysis_mask_for_axis(x_full)
                return arr[mask]
            return None

    def _spatial_calibration(self, source='image'):
            unit = 'px'; sx = sy = 1.0
            try:
                sig = self.loaded.signal if self.loaded is not None else None
                if sig is None:
                    return sx, sy, unit
                am = sig.axes_manager
                axes = []
                if source == 'image' and getattr(am, 'signal_dimension', 0) == 2:
                    axes = list(getattr(am, 'signal_axes', []))
                elif source in ('map','quant') and getattr(am, 'navigation_dimension', 0) >= 2:
                    try:
                        axes = list(getattr(am, 'navigation_axes', []))
                    except Exception:
                        axes = []
                if len(axes) >= 2:
                    def ax_step(ax):
                        if hasattr(ax, 'scale') and ax.scale not in (None, 0):
                            return float(ax.scale)
                        vals = np.asarray(getattr(ax, 'axis', []), dtype=float)
                        return float(np.median(np.diff(vals))) if vals.size > 1 else 1.0
                    sx = abs(ax_step(axes[0])); sy = abs(ax_step(axes[1]))
                    unit = getattr(axes[0], 'units', '') or getattr(axes[1], 'units', '') or 'px'
            except Exception:
                pass
            return sx, sy, unit

    def _physical_extent(self, image, source='image'):
            sx, sy, unit = self._spatial_calibration(source)
            arr = np.asarray(image)
            h, w = arr.shape[:2]
            unit_norm = str(unit).strip().replace('μ','µ')
            max_extent = max(w * sx, h * sy)
            if unit_norm.lower() in ('um', 'µm') and max_extent < 1.0:
                sx *= 1000.0
                sy *= 1000.0
                unit = 'nm'
            return [0.0, w * sx, h * sy, 0.0], sx, sy, unit

    def _add_scale_bar(self, ax, image, source='image'):
            try:
                extent, sx, sy, unit = self._physical_extent(image, source)
                if unit == 'px':
                    return
                total = extent[1] - extent[0]
                target = total * 0.18
                nice = [1, 2, 5]
                power = 10 ** np.floor(np.log10(max(target, 1e-9)))
                cand = min((n * power for n in nice + [10] if n * power >= target), default=target)
                frac = max(0.08, min(0.22, cand / max(total, 1e-9)))
                x1 = 0.93
                x0 = x1 - frac
                y = 0.08
                ax.text((x0 + x1) / 2.0, y - 0.018, f'{cand:.3g} {unit}', transform=ax.transAxes, clip_on=False, color='white', ha='center', va='top', fontsize=6.5, zorder=13, bbox=dict(boxstyle='round,pad=0.14', facecolor='black', edgecolor='none', alpha=0.35))
                ax.plot([x0, x1], [y, y], transform=ax.transAxes, clip_on=False, color='white', linewidth=1.0, solid_capstyle='butt', zorder=13)
            except Exception:
                pass

    def _on_map_element_changed(self, event=None):
            element = self.map_element_var.get().strip()
            energy_range = self._energy_axis_range()
            lines = []
            if self.current_manual_solution:
                for comp in self.current_manual_solution.get('components', []):
                    if comp.get('element') == element and comp.get('line') not in lines:
                        lines.append(comp.get('line'))
            for item in LineCandidateService.lines_for_element(element, energy_range=energy_range):
                if item['line'] not in lines:
                    lines.append(item['line'])
            if not lines:
                lines = ['Ka', 'La', 'Ma']
            self.map_line_combo['values'] = lines
            excluded = ', '.join(self._excluded_lines_for_element(element))
            self.map_exclude_var.set(excluded)
            if lines and self.map_line_var.get() not in lines:
                self.map_line_var.set(lines[0])

    def _active_signal_for_mapping(self):
            if bool(getattr(self, 'pca_enabled_var', tk.BooleanVar(value=False)).get()) and getattr(self, 'current_pca_signal', None) is not None:
                return self.current_pca_signal
            return self.loaded.signal

    def _apply_pca_settings(self):
            if not self.loaded or self.loaded.summary.dataset_type != 'EDS_SI':
                messagebox.showinfo('PCA noise reduction', 'Select an EDS spectrum-image dataset first.')
                return
            if not bool(self.pca_enabled_var.get()):
                self.current_pca_signal = None
                self.current_pca_summary = None
                self._append_logs('PCA denoising disabled; raw cube will be used for subsequent maps.')
                self.map_status_var.set('PCA denoising disabled.')
                return
            comps = max(1, self._safe_int(self.pca_components_var.get(), 3) or 3)
            try:
                result = PCADenoiseService.apply(self.loaded.signal, components=comps)
                self.current_pca_signal = result.get('signal')
                self.current_pca_summary = result
                ev = result.get('explained_variance_ratio', []) or []
                retained = (100.0 * float(np.sum(ev[:comps]))) if len(ev) else None
                msg = 'PCA denoising ready with {0} components'.format(comps)
                if retained is not None:
                    msg += ' (retained variance ≈ {0:.2f}%)'.format(retained)
                self._append_logs(msg)
                self.map_status_var.set(msg)
                messagebox.showinfo('PCA noise reduction', msg)
            except Exception as exc:
                self.current_pca_signal = None
                self.current_pca_summary = None
                messagebox.showerror('PCA noise reduction failed', str(exc))

    def _show_pca_components(self):
            summary = getattr(self, 'current_pca_summary', None) or {}
            ev = np.asarray(summary.get('explained_variance_ratio', []), dtype=float)
            if ev.size == 0:
                messagebox.showinfo('PCA explained variance', 'Apply PCA first.')
                return
            self.profile_panel.clear()
            self.profile_panel.fig.clear()
            ax = self.profile_panel.fig.add_subplot(111)
            ax.plot(np.arange(1, len(ev) + 1), ev * 100.0, marker='o', linewidth=1.2)
            ax.set_title('PCA explained variance ratio')
            ax.set_xlabel('Component')
            ax.set_ylabel('Explained variance (%)')
            ax.grid(True, alpha=0.25)
            self.profile_panel.fig.tight_layout()
            self.profile_panel.canvas.draw()
            self._profile_plot_axes_by_choice = {'Latest': ax}
            self.viewer_tabs.select(self.profile_panel)

    def _build_component_spectra_figure(self):
            sol = self._active_fit_solution()
            if not isinstance(sol, dict) or not sol.get('components') or self.current_preview is None:
                return None
            fig = Figure(figsize=(8.6, 4.8), dpi=150)
            ax = fig.add_subplot(111)
            x = np.asarray(self.current_preview.get('x', []), dtype=float)
            for comp in sol.get('components', []):
                template = self._align_to_analysis_axis(self.current_preview['x'], x, comp.get('template', np.zeros_like(self.current_preview['x'])))
                if template is None:
                    continue
                label = '{0} {1}'.format(comp.get('element', '?'), comp.get('line', ''))
                ax.plot(x, np.asarray(template, dtype=float), label=label, linewidth=1.0)
            ax.set_title('Separated / fitted spectral components')
            ax.set_xlabel('Energy (keV)')
            ax.set_ylabel('Intensity (a.u.)')
            if len(ax.lines) <= 12:
                ax.legend(fontsize=7, loc='upper right')
            fig.tight_layout()
            return fig

    def _save_figure_object(self, fig, path):
            fig.canvas.draw()
            fig.savefig(path, dpi='figure', bbox_inches='tight', pad_inches=0.04)

    def _export_analysis_bundle(self):
            if not self.loaded:
                messagebox.showinfo('Export analysis bundle', 'Open a dataset first.')
                return
            base = os.path.splitext(os.path.basename(self.current_path or 'analysis_bundle'))[0] + '_analysis_bundle.zip'
            zip_path = filedialog.asksaveasfilename(defaultextension='.zip', initialfile=base, filetypes=[('ZIP archive', '*.zip')], title='Export analysis bundle')
            if not zip_path:
                return
            try:
                with tempfile.TemporaryDirectory() as tmpdir:
                    root = os.path.join(tmpdir, 'analysis_bundle')
                    figures_dir = os.path.join(root, 'figures')
                    data_dir = os.path.join(root, 'data')
                    meta_dir = os.path.join(root, 'metadata')
                    os.makedirs(figures_dir, exist_ok=True)
                    os.makedirs(data_dir, exist_ok=True)
                    os.makedirs(meta_dir, exist_ok=True)

                    # Current rendered views
                    for name, panel in [('spectrum', self.spectrum_panel), ('image', self.image_panel), ('map_gallery', self.map_panel), ('quant_gallery', self.quant_panel), ('profile_view', self.profile_panel)]:
                        if getattr(panel, 'fig', None) and panel.fig.axes:
                            self._save_current_panel_figure(panel, os.path.join(figures_dir, f'{name}.png'))

                    # Per-map data + figures
                    map_manifest = []
                    for item in [m for m in self.generated_maps if m.get('kind') == 'map']:
                        label = str(item.get('label', item.get('element', 'map'))).replace(' ', '_').replace('/', '_')
                        raw = np.asarray(item.get('map_raw', item.get('map')), dtype=float)
                        disp = np.asarray(item.get('map_display', raw), dtype=float)
                        np.save(os.path.join(data_dir, f'{label}_map_raw.npy'), raw)
                        np.save(os.path.join(data_dir, f'{label}_map_display.npy'), disp)
                        self._save_array_png(disp, os.path.join(figures_dir, f'{label}_map_display.png'), source='map', title=item.get('label', label))
                        map_manifest.append({'label': item.get('label', label), 'raw_npy': f'{label}_map_raw.npy', 'display_npy': f'{label}_map_display.npy', 'display_png': f'{label}_map_display.png'})

                    quant_manifest = []
                    for item in list(self.quant_maps or []):
                        label = str(item.get('label', item.get('element', 'quant'))).replace(' ', '_').replace('/', '_')
                        raw = np.asarray(item.get('map_raw', item.get('map')), dtype=float)
                        disp = np.asarray(item.get('map_display', raw), dtype=float)
                        np.save(os.path.join(data_dir, f'{label}_quant_raw.npy'), raw)
                        np.save(os.path.join(data_dir, f'{label}_quant_display.npy'), disp)
                        self._save_array_png(disp, os.path.join(figures_dir, f'{label}_quant_display.png'), source='quant', title=item.get('label', label), vmin=0.0, vmax=100.0)
                        quant_manifest.append({'label': item.get('label', label), 'raw_npy': f'{label}_quant_raw.npy', 'display_npy': f'{label}_quant_display.npy', 'display_png': f'{label}_quant_display.png'})
                    if self.current_combined_map is not None:
                        self._save_array_png(np.asarray(self.current_combined_map, dtype=float), os.path.join(figures_dir, 'combined_map_sum.png'), source='map', title='Combined map sum', add_colorbar=True)
                    if self.current_quant_rgb is not None:
                        legend_items = [(q.get('element'), self._get_quant_element_colors().get(q.get('element'), '#ffffff')) for q in self.quant_maps]
                        self._save_array_png(self.current_quant_rgb, os.path.join(figures_dir, 'combined_quant_color.png'), source='quant', title='Combined quant color composite', add_colorbar=False, legend_items=legend_items)

                    # Profile data
                    profiles_meta = []
                    for i, item in enumerate(self.profile_pair_history or self.profile_history or []):
                        series = self._profile_series_for_export(item)
                        x = np.asarray(item.get('x', []), dtype=float)
                        csv_path = os.path.join(data_dir, f'profile_{i+1}.csv')
                        with open(csv_path, 'w', encoding='utf-8') as f:
                            header = [item.get('xlabel', 'Distance')] + [name for name, _ in series]
                            f.write(','.join(header) + '\n')
                            for idx in range(len(x)):
                                row = [f'{float(x[idx]):.12g}']
                                for _name, y in series:
                                    row.append(f'{float(y[idx]):.12g}' if idx < len(y) else '')
                                f.write(','.join(row) + '\n')
                        profiles_meta.append({'title': item.get('title', f'Profile {i+1}'), 'csv': f'profile_{i+1}.csv'})

                    comp_fig = self._build_component_spectra_figure()
                    if comp_fig is not None:
                        self._save_figure_object(comp_fig, os.path.join(figures_dir, 'separated_component_spectra.png'))

                    pca_meta = {}
                    if self.current_pca_summary:
                        pca_meta = {k: v for k, v in self.current_pca_summary.items() if k != 'signal'}
                        ev = np.asarray(pca_meta.get('explained_variance_ratio', []), dtype=float)
                        if ev.size:
                            fig = Figure(figsize=(6.4, 4.0), dpi=150)
                            ax = fig.add_subplot(111)
                            ax.plot(np.arange(1, len(ev)+1), ev * 100.0, marker='o', linewidth=1.2)
                            ax.set_title('PCA explained variance ratio')
                            ax.set_xlabel('Component')
                            ax.set_ylabel('Explained variance (%)')
                            fig.tight_layout()
                            self._save_figure_object(fig, os.path.join(figures_dir, 'pca_scree.png'))
                        factors = np.asarray(self.current_pca_summary.get('factors', []), dtype=float)
                        if factors.size:
                            x = np.asarray(self.current_pca_summary.get('factor_axis', []), dtype=float)
                            if x.size != factors.shape[-1]:
                                x = np.arange(factors.shape[-1], dtype=float)
                            fig = Figure(figsize=(7.0, 4.6), dpi=150)
                            ax = fig.add_subplot(111)
                            for i, row in enumerate(factors[: min(len(factors), 12)], start=1):
                                ax.plot(x, row, label=f'PC{i}')
                            ax.set_title('PCA component spectra')
                            ax.set_xlabel(self.current_pca_summary.get('factor_axis_label', 'Channel / Energy'))
                            ax.set_ylabel('Loading / intensity')
                            ax.legend(fontsize=8, ncol=2, loc='upper right')
                            fig.tight_layout()
                            self._save_figure_object(fig, os.path.join(figures_dir, 'pca_components.png'))

                    manifest = {
                        'exported_at': datetime.now().isoformat(timespec='seconds'),
                        'source_path': self.current_path,
                        'dataset_title': self.loaded.summary.title,
                        'dataset_type': self.loaded.summary.dataset_type,
                        'target_elements': list(self.target_elements),
                        'background_elements': list(self.background_elements),
                        'background_mode': self.background_mode.get(),
                        'pca_enabled': bool(self.pca_enabled_var.get()),
                        'pca_components': self._safe_int(self.pca_components_var.get(), 3),
                        'pca_summary': pca_meta,
                        'map_filter': {'enabled': bool(self.map_filter_enabled_var.get()), 'method': self.map_filter_method_var.get(), 'param1': self.map_filter_param1_var.get(), 'param2': self.map_filter_param2_var.get()},
                        'quant_filter': {'enabled': bool(self.quant_filter_enabled_var.get()), 'method': self.quant_filter_method_var.get(), 'param1': self.quant_filter_param1_var.get(), 'param2': self.quant_filter_param2_var.get()},
                        'profile_filter': {'enabled': bool(self.profile_filter_enabled_var.get()), 'method': self.profile_filter_method_var.get(), 'param1': self.profile_filter_param1_var.get(), 'param2': self.profile_filter_param2_var.get()},
                        'maps': map_manifest,
                        'quant_maps': quant_manifest,
                        'profiles': profiles_meta,
                    }
                    with open(os.path.join(meta_dir, 'manifest.json'), 'w', encoding='utf-8') as f:
                        json.dump(manifest, f, indent=2, ensure_ascii=False, default=str)

                    sections = []
                    def add_section(title, inner_html):
                        sections.append(f"<section><h2>{html.escape(title)}</h2>{inner_html}</section>")
                    def img_tag(filename, alt=''):
                        return f"<img src='figures/{html.escape(filename)}' alt='{html.escape(alt or filename)}'>"

                    if os.path.exists(os.path.join(figures_dir, 'spectrum.png')):
                        add_section('Spectrum view', img_tag('spectrum.png', 'Spectrum view'))
                    if os.path.exists(os.path.join(figures_dir, 'image.png')):
                        add_section('Image view', img_tag('image.png', 'Image view'))

                    map_imgs = []
                    for item in map_manifest:
                        if item.get('display_png'):
                            map_imgs.append(img_tag(item['display_png'], item.get('label', 'Map')))
                    if map_imgs:
                        add_section('Map Gallery', ''.join(map_imgs))

                    quant_imgs = []
                    if os.path.exists(os.path.join(figures_dir, 'combined_quant_color.png')):
                        quant_imgs.append(img_tag('combined_quant_color.png', 'Combined quant color composite'))
                    for item in quant_manifest:
                        if item.get('display_png'):
                            quant_imgs.append(img_tag(item['display_png'], item.get('label', 'Quant map')))
                    if quant_imgs:
                        add_section('Quantification Gallery', ''.join(quant_imgs))

                    if os.path.exists(os.path.join(figures_dir, 'profile_view.png')):
                        add_section('Profile view', img_tag('profile_view.png', 'Profile view'))
                    if os.path.exists(os.path.join(figures_dir, 'separated_component_spectra.png')):
                        add_section('Separated / fitted component spectra', "<p>These curves are the per-line fitted spectral templates used by the current elemental fit solution. They are not PCA components; they are the reference-aligned line templates for the selected target/background elements over the active analysis energy range.</p>" + img_tag('separated_component_spectra.png', 'Separated / fitted component spectra'))
                    pca_imgs = []
                    if os.path.exists(os.path.join(figures_dir, 'pca_scree.png')):
                        pca_imgs.append(img_tag('pca_scree.png', 'PCA scree plot'))
                    if os.path.exists(os.path.join(figures_dir, 'pca_components.png')):
                        pca_imgs.append(img_tag('pca_components.png', 'PCA component spectra'))
                    if pca_imgs:
                        add_section('PCA', ''.join(pca_imgs))

                    summary_html = f"<section><h2>Summary</h2><pre>{html.escape(json.dumps(manifest, indent=2, ensure_ascii=False, default=str))}</pre></section>"
                    html_doc = f"<!DOCTYPE html><html><head><meta charset='utf-8'><title>EDS analysis bundle</title><style>body{{font-family:Arial,sans-serif;margin:24px;line-height:1.45}} img{{max-width:48%;height:auto;border:1px solid #ccc;margin:8px 12px 20px 0;vertical-align:top}} pre{{background:#f7f7f7;padding:10px;white-space:pre-wrap}} table{{border-collapse:collapse}} td,th{{border:1px solid #ccc;padding:6px 8px}}</style></head><body><h1>EDS analysis bundle</h1><p>This report packages figures, numeric arrays, and metadata for reuse and downstream RAG ingestion.</p>{''.join(sections)}{summary_html}</body></html>"
                    with open(os.path.join(root, 'report.html'), 'w', encoding='utf-8') as f:
                        f.write(html_doc)

                    with zipfile.ZipFile(zip_path, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
                        for dirpath, _dirnames, filenames in os.walk(root):
                            for filename in filenames:
                                abspath = os.path.join(dirpath, filename)
                                relpath = os.path.relpath(abspath, root)
                                zf.write(abspath, arcname=relpath)
                self._append_logs('Exported analysis bundle: {0}'.format(zip_path))
                messagebox.showinfo('Export analysis bundle', 'Saved to {0}'.format(zip_path))
            except Exception as exc:
                messagebox.showerror('Export analysis bundle failed', str(exc))

    def _generate_map(self):
            if not self.loaded or self.loaded.summary.dataset_type != 'EDS_SI':
                messagebox.showinfo('Mapping', 'Select an EDS spectrum-image dataset first.')
                return
            element = self.map_element_var.get().strip()
            self._sync_current_element_exclusions_from_ui()
            line = self.map_line_var.get().strip()
            if not element or not line:
                messagebox.showinfo('Mapping', 'Select an element and line first.')
                return
            try:
                excluded_lines = set(self._excluded_lines_for_element(element))
                if line in excluded_lines:
                    raise ValueError('Selected line is excluded for this element: {0} {1}'.format(element, line))
                half_window = float(self.map_window_var.get())
                gap = float(self.map_gap_var.get())
                result = MappingService.map_for_element_line(
                    self._active_signal_for_mapping(),
                    element,
                    line,
                    half_window_keV=half_window,
                    baseline_mode='sidebands',
                    sideband_gap_keV=gap,
                    target_elements=self.target_elements or [element],
                    background_elements=self.background_elements,
                    metadata_bundle=self.loaded.metadata_bundle,
                    average_pipeline=self.current_pipeline_result,
                    manual_solution=self.current_manual_solution,
                    excluded_lines=excluded_lines,
                )
                map_id = 'map:{0}'.format(len(self.generated_maps) + 1)
                label = '{0} {1} map'.format(element, line)
                item = {
                    'id': map_id,
                    'kind': 'map',
                    'label': label,
                    'element': element,
                    'line': line,
                    'desc': '{0} | {3} | ±{1:.3f} keV | gap={2:.3f}'.format(label, half_window, gap, result.get('method', 'map')), 
                    'map_raw': np.asarray(result['map'], dtype=float),
                    'map_display': self._apply_map_filter_to_array(np.asarray(result['map'], dtype=float)),
                    'map': self._apply_map_filter_to_array(np.asarray(result['map'], dtype=float)),
                    'display_filtered': bool(self.map_filter_enabled_var.get()),
                    'meta': result,
                }
                self.generated_maps.append(item)
                self.result_tree.insert('', 'end', iid=map_id, text=map_id, values=('map', item['desc']))
                self.current_map = np.asarray(item['map_display'], dtype=float)
                item['map'] = self.current_map
                self.current_map_meta = item
                self.current_display_image = self.current_map
                self.current_display_label = label
                bg_count = len(result.get('background_maps', {})) if isinstance(result, dict) else 0
                self.map_status_var.set('Generated {0} with shape {1} using {2} (bg lines={3})'.format(label, tuple(item['map'].shape), result.get('method', 'map'), bg_count))
                self._render_map_gallery()
                self.viewer_tabs.select(self.map_panel)
                self.result_tree.selection_set(map_id)
                self._append_logs('Map generated for {0} {1}'.format(element, line))
                self._update_info_panel()
            except Exception as exc:
                messagebox.showerror('Mapping failed', str(exc))

    def _generate_maps_for_all_targets(self):
            if not self.target_elements:
                messagebox.showinfo('Mapping', 'Select target elements first.')
                return
            if not self.loaded or self.loaded.summary.dataset_type != 'EDS_SI':
                messagebox.showinfo('Mapping', 'Select an EDS spectrum-image dataset first.')
                return
            generated = 0
            last_error = None
            for element in self.target_elements:
                energy_range = self._energy_axis_range()
                available_lines = []
                if self.current_manual_solution:
                    for comp in self.current_manual_solution.get('components', []):
                        if comp.get('element') == element and comp.get('line') not in available_lines:
                            available_lines.append(comp.get('line'))
                for item in LineCandidateService.lines_for_element(element, energy_range=energy_range):
                    if item['line'] not in available_lines:
                        available_lines.append(item['line'])
                excluded = set(self._excluded_lines_for_element(element))
                available_lines = [ln for ln in available_lines if ln not in excluded]
                if not available_lines:
                    continue
                self.map_element_var.set(element)
                self.map_exclude_var.set(', '.join(sorted(excluded)))
                self.map_line_var.set(available_lines[0])
                try:
                    self._generate_map()
                    generated += 1
                except Exception as exc:
                    last_error = str(exc)
            if generated == 0:
                messagebox.showinfo('Mapping', last_error or 'No target maps could be generated with the current energy range.')

    def _on_select_result(self, event=None):
            selected = self.result_tree.selection()
            if not selected:
                return
            result_id = selected[0]
            item = None
            for entry in self.generated_maps:
                if entry['id'] == result_id:
                    item = entry
                    break
            if item is None:
                return
            self.current_map = np.asarray(item.get('map_display', item.get('map_raw', item['map'])), dtype=float)
            item['map'] = self.current_map
            self.current_map_meta = item
            self.current_display_image = self.current_map
            self.current_display_label = item['label']
            self._render_map_gallery()
            self.viewer_tabs.select(self.map_panel)
            self.map_status_var.set('Selected {0} with shape {1}'.format(item['label'], tuple(item['map'].shape)))
            self._append_logs('Selected generated result: {0}'.format(item['label']))

    def _start_profile_pick(self, source):
            if source == 'image':
                if not (self.loaded and self.loaded.preview_kind == 'image'):
                    messagebox.showinfo('Profile', 'Load an image dataset first.')
                    return
            elif source == 'map':
                maps = [item for item in self.generated_maps if item.get('kind') == 'map']
                if not maps:
                    messagebox.showinfo('Profile', 'Generate or select a map first.')
                    return
                # Keep the combined map gallery view visible while picking, like quant mode.
                self._render_map_gallery()
            self.profile_pick_mode = source
            self._profile_points = []
            self._profile_width_source = None
            if source == 'map':
                self.map_status_var.set('Map line: click two points on the large combined map, then a third point to set width.')
            else:
                self.map_status_var.set('Click two points to define the line on the {0} tab'.format(source))
            self.viewer_tabs.select(self.image_panel if source == 'image' else self.map_panel)

    def _on_image_canvas_click(self, event):
            if str(self.profile_pick_mode).startswith('image'):
                self._collect_profile_click(event, source='image')

    def _on_map_canvas_click(self, event):
            if str(self.profile_pick_mode).startswith('map'):
                # Only use clicks from the large combined-map axes during map picking.
                if getattr(event, 'inaxes', None) is not getattr(self.map_panel, 'ax', None):
                    return
                self._collect_profile_click(event, source='map')

    def _collect_profile_click(self, event, source):
            if event.xdata is None or event.ydata is None:
                return
            image = self._current_profile_image(source)
            if image is None:
                return
            panel = self.image_panel if source == 'image' else self.map_panel
            point = self._display_to_pixel_coords(source, float(event.xdata), float(event.ydata), image=image)
            if self.profile_pick_mode == source:
                self._profile_points.append(point)
                if len(self._profile_points) == 1:
                    if source == 'map':
                        self._render_map_gallery(preview={'mode': 'line', 'points': list(self._profile_points)})
                    else:
                        self._render_image_panel(panel, image, 'First point selected')
                        panel.ax.scatter([point[0]], [point[1]], s=40, marker='o')
                        panel.canvas.draw_idle()
                    self.map_status_var.set('First point selected. Click the second point.')
                elif len(self._profile_points) == 2:
                    self.profile_pick_mode = source + ':width'
                    self._profile_width_source = source
                    if source == 'map':
                        self._render_map_gallery(preview={'mode': 'line', 'points': list(self._profile_points)})
                    else:
                        self._render_image_panel(panel, image, 'Select width using third click', overlay_line=(self._profile_points[0], self._profile_points[1]))
                    self.map_status_var.set('Third click: choose left/right averaging width.')
            elif self.profile_pick_mode == source + ':width' and len(self._profile_points) == 2:
                start_xy, end_xy = self._profile_points
                dx = float(end_xy[0] - start_xy[0]); dy = float(end_xy[1] - start_xy[1])
                length = max((dx ** 2 + dy ** 2) ** 0.5, 1e-6)
                dist = abs((point[0] - start_xy[0]) * (-dy / length) + (point[1] - start_xy[1]) * (dx / length))
                width_px = max(1, int(round(dist * 2.0)))
                self.profile_width_var.set(str(width_px))
                self.profile_pick_mode = False
                if source == 'map':
                    self._render_map_gallery(preview={'mode': 'line', 'points': [start_xy, end_xy], 'width_px': width_px})
                self._extract_profile_from_points(start_xy, end_xy, source=source, width_px=width_px)
    def _pixel_to_display_coords(self, source, px, py, image=None):
            image = self._current_profile_image(source) if image is None else image
            if image is None:
                return float(px), float(py)
            arr = np.asarray(image)
            _, sx, sy, _unit = self._physical_extent(arr, 'quant' if source=='quant' else ('map' if source=='map' else 'image'))
            return float(px) * sx, float(py) * sy

    def _display_to_pixel_coords(self, source, x_disp, y_disp, image=None):
            image = self._current_profile_image(source) if image is None else image
            if image is None:
                return float(x_disp), float(y_disp)
            arr = np.asarray(image)
            _, sx, sy, unit = self._physical_extent(arr, 'quant' if source=='quant' else ('map' if source=='map' else 'image'))
            h, w = arr.shape[:2]
            # Map display coordinates to the nearest pixel center.
            px = round(float(x_disp) / max(sx, 1e-12))
            py = round(float(y_disp) / max(sy, 1e-12))
            px = min(max(px, 0.0), max(w - 1.0, 0.0))
            py = min(max(py, 0.0), max(h - 1.0, 0.0))
            return px, py

    def _current_profile_image(self, source):
            if source == 'map':
                if self.current_combined_map is not None:
                    return np.asarray(self.current_combined_map)
                if self.current_map is not None:
                    return np.asarray(self.current_map)
            if source == 'quant' and self.current_quant_map is not None:
                return np.asarray(self.current_quant_map)
            if source == 'image' and self.loaded and self.loaded.preview_kind == 'image':
                preview = ImageViewService.build_preview(self.loaded)
                return np.asarray(preview['image'])
            return None

    def _extract_profile_from_points(self, start_xy, end_xy, source, width_px=None):
            image = self._current_profile_image(source)
            if image is None:
                return
            width_px = int(width_px if width_px is not None else float(self.profile_width_var.get()))
            result = LineProfileService.extract(image, start_xy, end_xy, width_px=width_px)
            self.current_line_profile = result

            source_label = self.current_display_label if source in ('map','quant') else (self.loaded.summary.title if self.loaded else 'image')
            self.profile_panel.clear()
            sx, sy, unit = self._spatial_calibration('quant' if source=='quant' else ('map' if source=='map' else 'image'))
            dx = float(end_xy[0] - start_xy[0]); dy = float(end_xy[1] - start_xy[1])
            line_scale = ((dx*sx)**2 + (dy*sy)**2) ** 0.5 / max((dx**2 + dy**2) ** 0.5, 1e-9) if unit != 'px' else 1.0
            dist = np.asarray(result['distance_px'], dtype=float) * line_scale
            self.profile_panel.ax.set_xlabel('Distance ({0})'.format(unit))
            self.profile_panel.ax.set_ylabel('Intensity')
            length_disp = float(dist[-1]) if dist.size else 0.0
            width_disp = float(width_px) * (sx + sy) / 2.0 if unit != 'px' else float(width_px)
            title = '{0} | line profile (length={1:.3g} {2}, width={3:.3g} {2})'.format(source_label, length_disp, unit, width_disp)
            self.profile_panel.ax.set_title(title)
            xlabel = self.profile_panel.ax.get_xlabel()
            ylabel = self.profile_panel.ax.get_ylabel()
            xvals = dist
            if source == 'map' and self.generated_maps:
                yseries = []
                for item in [m for m in self.generated_maps if m.get('kind') == 'map']:
                    try:
                        rr = LineProfileService.extract(np.asarray(item.get('map_raw', item.get('map')), dtype=float), start_xy, end_xy, width_px=width_px)
                        yseries.append((item.get('element') or item.get('label','map'), self._apply_profile_filter_to_array(rr['intensity'])))
                    except Exception:
                        continue
                if not yseries:
                    yseries = [(source_label, self._apply_profile_filter_to_array(result['intensity']))]
            else:
                yseries = [(source_label, self._apply_profile_filter_to_array(result['intensity']))]
            for name, yv in yseries:
                self.profile_panel.ax.plot(xvals, yv, label=name)
            if len(yseries) > 1:
                self.profile_panel.ax.legend(fontsize=7, loc='upper right')
            self._push_profile_history(title, xvals, yseries, xlabel, ylabel)
            self._push_profile_pair_history(title, xvals, yseries, xlabel, ylabel, image, start_xy, end_xy, width_px, source=source)
            self._render_profile_pairs()
            self.viewer_tabs.select(self.profile_panel)

            overlay_panel = self.quant_panel if source == 'quant' else (self.map_panel if source == 'map' else self.image_panel)
            self._render_image_panel(overlay_panel, image, '{0} | profile line'.format(source_label), overlay_line=(start_xy, end_xy), overlay_width=width_px)
            self._append_logs('Profile extracted from {0} to {1} on {2}'.format(start_xy, end_xy, source_label))


    def _push_profile_history(self, title, x, y_series, xlabel, ylabel):
            entry = {'title': title, 'x': np.asarray(x, dtype=float), 'series': [(name, np.asarray(y, dtype=float)) for name, y in y_series], 'xlabel': xlabel, 'ylabel': ylabel}
            self.profile_history.append(entry)
            self.profile_history = self.profile_history[-6:]
            self._refresh_profile_export_choices()

    def _push_profile_pair_history(self, title, x, y_series, xlabel, ylabel, image, start_xy, end_xy, width_px, source='quant'):
            self.profile_pair_history.append({
                'title': title, 'x': np.asarray(x, dtype=float), 'series': [(name, np.asarray(y, dtype=float)) for name, y in y_series],
                'xlabel': xlabel, 'ylabel': ylabel, 'image': np.asarray(image, dtype=float), 'start': tuple(start_xy), 'end': tuple(end_xy), 'width_px': int(width_px), 'source': source
            })
            self.profile_pair_history = self.profile_pair_history[-20:]
            self._refresh_profile_export_choices()

    def _render_profile_pairs(self):
            if not self.profile_pair_history:
                return self._render_profile_history()
            self._profile_plot_axes_by_choice = {}
            self.profile_panel.clear()
            self.profile_panel.fig.clear()
            n = len(self.profile_pair_history)
            rows = n
            self.profile_panel.set_figure_height(max(4.0, rows * 3.8))
            gs = self.profile_panel.fig.add_gridspec(rows, 2, width_ratios=[1.3, 1.0], hspace=0.55, wspace=0.20)
            for i, item in enumerate(self.profile_pair_history):
                axp = self.profile_panel.fig.add_subplot(gs[i, 0])
                for name, y in item['series']:
                    axp.plot(item['x'], self._apply_profile_filter_to_array(y), label=name)
                axp.set_title(item['title'], fontsize=9)
                axp.set_xlabel(item['xlabel'])
                axp.set_ylabel(item['ylabel'])
                axp.tick_params(labelbottom=True)
                try:
                    axp.set_box_aspect(1.0/1.3)
                except Exception:
                    pass
                if len(item['series']) > 1:
                    axp.legend(fontsize=7, loc='upper right')
                self._profile_plot_axes_by_choice[f'Profile #{i+1}'] = axp
                if i == len(self.profile_pair_history) - 1:
                    self._profile_plot_axes_by_choice['Latest'] = axp
                axi = self.profile_panel.fig.add_subplot(gs[i, 1])
                src = item.get('source','quant')
                extent, sx, sy, unit = self._physical_extent(item['image'], 'quant' if src=='quant' else ('map' if src=='map' else 'image'))
                axi.imshow(item['image'], origin='upper', extent=extent)
                s0,e0=item['start'],item['end']
                style = self._overlay_style(bright=(np.asarray(item['image']).ndim == 3))
                axi.plot([s0[0]*sx,e0[0]*sx],[s0[1]*sy,e0[1]*sy], color=style['edge'], lw=style['lw']+1.6, solid_capstyle='round')
                axi.plot([s0[0]*sx,e0[0]*sx],[s0[1]*sy,e0[1]*sy], color=style['color'], lw=style['lw'], solid_capstyle='round')
                dx=float(e0[0]-s0[0]); dy=float(e0[1]-s0[1]); length=max((dx*dx+dy*dy)**0.5,1e-9)
                px=-dy/length; py=dx/length; off=float(item['width_px'])/2.0
                for sign in (-1.0,1.0):
                    sx0=(s0[0]+px*off*sign)*sx; sy0=(s0[1]+py*off*sign)*sy
                    sx1=(e0[0]+px*off*sign)*sx; sy1=(e0[1]+py*off*sign)*sy
                    axi.plot([sx0,sx1],[sy0,sy1], color=style['edge'], lw=style['aux_lw']+1.2, ls=style['ls'])
                    axi.plot([sx0,sx1],[sy0,sy1], color=style['color'], lw=style['aux_lw'], ls=style['ls'])
                axi.set_title('Selected line / width', fontsize=9)
                axi.set_xlabel(f'X ({unit})'); axi.set_ylabel(f'Y ({unit})')
                self._add_scale_bar(axi, item['image'], 'quant' if src=='quant' else ('map' if src=='map' else 'image'))
            self.profile_panel.fig.tight_layout()
            self.profile_panel.canvas.draw()
            self.profile_panel.update_idletasks()
            try:
                self.profile_panel._scroll_canvas.configure(scrollregion=self.profile_panel._scroll_canvas.bbox('all'))
            except Exception:
                pass

    def _render_profile_history(self):
            if not self.profile_history:
                return
            self._profile_plot_axes_by_choice = {}
            self.profile_panel.clear()
            n = len(self.profile_history)
            self.profile_panel.fig.clear()
            cols = 2 if n > 1 else 1
            rows = int(np.ceil(float(n) / float(cols)))
            self.profile_panel.set_figure_height(max(4.0, rows * 3.2))
            for i, item in enumerate(self.profile_history, start=1):
                ax = self.profile_panel.fig.add_subplot(rows, cols, i)
                for name, y in item['series']:
                    ax.plot(item['x'], self._apply_profile_filter_to_array(y), label=name)
                ax.set_title(item['title'], fontsize=9)
                ax.set_ylabel(item['ylabel'])
                ax.set_xlabel(item['xlabel'])
                ax.tick_params(labelbottom=True)
                if len(item['series']) > 1:
                    ax.legend(fontsize=7, loc='upper right')
                self._profile_plot_axes_by_choice[f'Profile #{i}'] = ax
                if i == len(self.profile_history):
                    self._profile_plot_axes_by_choice['Latest'] = ax
            self.profile_panel.fig.tight_layout()
            self.profile_panel.canvas.draw()
            self.profile_panel.update_idletasks()
            try:
                self.profile_panel._scroll_canvas.configure(scrollregion=self.profile_panel._scroll_canvas.bbox('all'))
            except Exception:
                pass

    def _parse_quant_factors(self):
            out = {}
            text = self.quant_factors_var.get().strip() if hasattr(self, 'quant_factors_var') else ''
            for token in text.replace(';', ',').split(','):
                token = token.strip()
                if not token or '=' not in token:
                    continue
                k,v = token.split('=',1)
                try:
                    out[k.strip()] = float(v.strip())
                except Exception:
                    continue
            return out

    def _run_quantification(self):
            target_set = set(self.target_elements)
            maps = []
            for m in self.generated_maps:
                if m.get('kind') != 'map':
                    continue
                element = m.get('element')
                if element is None:
                    meta = m.get('meta', {}) if isinstance(m.get('meta'), dict) else {}
                    element = meta.get('element')
                if element in target_set:
                    if 'element' not in m:
                        m['element'] = element
                    maps.append(m)
            if not maps:
                messagebox.showinfo('Quantification', 'Generate element maps for target elements first.')
                return
            factors = self._parse_quant_factors()
            stack = []
            names = []
            for item in maps:
                arr = np.asarray(item.get('map_raw', item.get('map')), dtype=float)
                factor = float(factors.get(item.get('element'), 1.0))
                scaled = np.maximum(arr, 0.0) * factor
                stack.append(scaled)
                names.append(item.get('element'))
            stack_arr = np.stack(stack, axis=0)
            total = np.sum(stack_arr, axis=0)
            total_safe = np.where(total > 0, total, 1.0)
            quant_maps = []
            for idx, element in enumerate(names):
                qraw = (stack_arr[idx] / total_safe) * 100.0
                qdisp = self._apply_quant_filter_to_array(qraw)
                quant_maps.append({'element': element, 'map_raw': qraw, 'map_display': qdisp, 'map': qdisp, 'label': f'{element} quant %', 'display_filtered': bool(self.quant_filter_enabled_var.get())})
            self.quant_maps = quant_maps
            self.current_quant_map = np.sum(np.stack([np.asarray(q['map_display'], dtype=float) for q in self.quant_maps], axis=0), axis=0)
            self.current_quant_rgb = self._compose_quant_rgb()
            self.current_quant_meta = {'label': 'Combined quantification sum', 'kind': 'quant_combined'}
            self._render_quant_gallery()
            self.viewer_tabs.select(self.quant_panel)
            self._append_logs('Quantification computed for {0} elements using {1}'.format(len(quant_maps), self.quant_method_var.get()))


    def _render_quant_gallery(self, area_table=None, preview=None):
            panel = self.quant_panel
            panel.fig.clear()
            if not self.quant_maps:
                self._clear_plot_panel(panel, 'Run quantification to show quantification maps')
                return
            self._refresh_quant_display_arrays()
            combined = np.asarray(self.current_quant_map, dtype=float) if self.current_quant_map is not None else np.sum(np.stack([np.asarray(q.get('map_display', q.get('map_raw', q['map'])), dtype=float) for q in self.quant_maps], axis=0), axis=0)
            combined_rgb = np.asarray(self.current_quant_rgb) if self.current_quant_rgb is not None else self._compose_quant_rgb()
            def _parse_float(var):
                try:
                    s = var.get().strip()
                    return None if s == '' else float(s)
                except Exception:
                    return None
            vmin = _parse_float(self.quant_combined_vmin_var)
            vmax = _parse_float(self.quant_combined_vmax_var)
            if vmin is None:
                vmin = 0.0
            if vmax is None:
                vmax = float(np.max(combined)) if np.max(combined) > 0 else 1.0
            n_small = len(self.quant_maps)
            cols = min(3, max(1, n_small))
            rows_small = int(np.ceil(n_small / float(cols))) if n_small else 1
            gs = panel.fig.add_gridspec(1 + rows_small, cols, height_ratios=[2.2] + [1.0] * rows_small)
            ax0 = panel.fig.add_subplot(gs[0, :])
            extent0, sx0, sy0, unit0 = self._physical_extent(combined, 'quant')
            if combined_rgb is not None:
                im = ax0.imshow(combined_rgb, origin='upper', extent=extent0)
                ax0.set_title('Combined quant color composite')
            else:
                im = ax0.imshow(combined, origin='upper', vmin=vmin, vmax=vmax, extent=extent0, cmap='turbo')
                ax0.set_title('Combined quant sum')
                panel.fig.colorbar(im, ax=ax0, fraction=0.022, pad=0.02)
            self._add_scale_bar(ax0, combined, 'quant')
            colors = self._get_quant_element_colors()
            legend_handles = [ax0.plot([], [], color=colors.get(q.get('element'), '#ffffff'), lw=4, label=q.get('element'))[0] for q in self.quant_maps]
            if legend_handles:
                ax0.legend(handles=legend_handles, loc='upper right', fontsize=8, framealpha=0.85)
            # preview overlays on combined
            if preview and preview.get('points'):
                pts_px = preview.get('points', [])
                pts = [self._pixel_to_display_coords('quant', p[0], p[1], self.current_quant_map) for p in pts_px]
                xs = [p[0] for p in pts]
                ys = [p[1] for p in pts]
                style = self._overlay_style(bright=False)
                ax0.scatter(xs, ys, s=36, c=style['color'], edgecolors=style['edge'], zorder=6)
                if len(pts) >= 2:
                    p0, p1 = pts[0], pts[1]
                    p0px, p1px = pts_px[0], pts_px[1]
                    if preview.get('mode') == 'area':
                        import matplotlib.patches as patches
                        x0, y0 = min(p0[0], p1[0]), min(p0[1], p1[1])
                        w, h = abs(p1[0]-p0[0]), abs(p1[1]-p0[1])
                        rect = patches.Rectangle((x0, y0), w, h, fill=False, ec=style['color'], lw=2.2, ls='--')
                        ax0.add_patch(rect)
                    else:
                        ax0.plot([p0[0], p1[0]], [p0[1], p1[1]], color=style['edge'], lw=3.4, ls='--')
                        ax0.plot([p0[0], p1[0]], [p0[1], p1[1]], color=style['color'], lw=2.0, ls='--')
                        width_px = float(preview.get('width_px', 0) or 0)
                        if width_px > 0:
                            sxq, syq, _u = self._spatial_calibration('quant')
                            dx = float(p1px[0] - p0px[0])
                            dy = float(p1px[1] - p0px[1])
                            length = max((dx*dx+dy*dy)**0.5, 1e-9)
                            pxn = -dy / length
                            pyn = dx / length
                            offx = pxn * (width_px/2.0) * sxq
                            offy = pyn * (width_px/2.0) * syq
                            for sign in (-1.0, 1.0):
                                ax0.plot([p0[0] + offx*sign, p1[0] + offx*sign], [p0[1] + offy*sign, p1[1] + offy*sign], color=style['edge'], lw=2.0, ls=':')
                                ax0.plot([p0[0] + offx*sign, p1[0] + offx*sign], [p0[1] + offy*sign, p1[1] + offy*sign], color=style['color'], lw=1.0, ls=':')
            # small maps below
            small_axes=[]
            idx=0
            for r in range(rows_small):
                for c in range(cols):
                    ax = panel.fig.add_subplot(gs[1+r, c])
                    if idx < len(self.quant_maps):
                        q = self.quant_maps[idx]
                        qarr = np.asarray(q.get('map_display', q.get('map_raw', q['map'])), dtype=float)
                        extentq, sxq, syq, unitq = self._physical_extent(qarr, 'quant')
                        im = ax.imshow(qarr, origin='upper', vmin=0.0, vmax=100.0, extent=extentq)
                        ax.set_title(q['label'])
                        self._add_scale_bar(ax, q['map'], 'quant')
                        panel.fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
                    else:
                        ax.axis('off')
                    small_axes.append(ax)
                    idx += 1
            if area_table:
                lines = ['ROI quantification (%):'] + ['{0}: {1:.2f}'.format(k, v) for k, v in area_table]
                panel.fig.text(0.02, 0.88, '\n'.join(lines), fontsize=9, va='top', ha='left', bbox=dict(boxstyle='round', facecolor='white', alpha=0.90))
            panel.fig.tight_layout()
            panel.canvas.draw_idle()


    def _start_quant_pick(self, mode):
            if not self.quant_maps or self.current_quant_map is None:
                messagebox.showinfo('Quantification', 'Run quantification first.')
                return
            self.profile_pick_mode = 'quant:' + mode
            self._profile_points = []
            self._profile_width_source = None
            self.quant_display_mode = 'combined'
            self._render_quant_gallery(area_table=self.current_quant_roi_table if self.current_quant_roi_table else None)
            self.viewer_tabs.select(self.quant_panel)
            if mode == 'area':
                self.map_status_var.set('Quantification area: click first corner on the large combined map.')
            else:
                self.map_status_var.set('Quantification line: click two points, then a third point to set width.')


    def _on_quant_canvas_click(self, event):
            mode = str(self.profile_pick_mode)
            if not mode.startswith('quant:') or event.xdata is None or event.ydata is None:
                return
            pt_disp = (float(event.xdata), float(event.ydata))
            pt = self._display_to_pixel_coords('quant', pt_disp[0], pt_disp[1], self.current_quant_map)
            submode = mode.split(':',1)[1]
            if submode in ('area', 'line') and self.profile_pick_mode == 'quant:' + submode:
                self._profile_points.append(pt)
                preview_pts = list(self._profile_points)
                if len(self._profile_points) == 1:
                    self.quant_display_mode = 'combined'
                    self._render_quant_gallery(area_table=self.current_quant_roi_table if self.current_quant_roi_table else None,
                                              preview={'mode': submode, 'points': preview_pts})
                    if submode == 'area':
                        self.map_status_var.set('First corner selected. Click opposite corner on the large combined map.')
                    else:
                        self.map_status_var.set('First point selected. Click the second point on the large combined map.')
                    return
                if len(self._profile_points) == 2 and submode == 'area':
                    p0, p1 = self._profile_points[:2]
                    x0, y0 = int(round(min(p0[0], p1[0]))), int(round(min(p0[1], p1[1])))
                    x1, y1 = int(round(max(p0[0], p1[0]))), int(round(max(p0[1], p1[1])))
                    table = []
                    for q in self.quant_maps:
                        roi = np.asarray(q['map'])[y0:y1+1, x0:x1+1]
                        val = float(np.mean(roi)) if roi.size else 0.0
                        table.append((q['element'], val))
                    total = sum(v for _, v in table) or 1.0
                    table = [(k, 100.0 * v / total) for k, v in table]
                    self.current_quant_roi_table = table
                    self.quant_display_mode = 'combined'
                    self._render_quant_gallery(area_table=table, preview={'mode': 'area', 'points': preview_pts})
                    self.profile_pick_mode = False
                    self.map_status_var.set('Quantification area selected.')
                    return
                if len(self._profile_points) == 2 and submode == 'line':
                    self.profile_pick_mode = 'quant:line:width'
                    self._profile_width_source = 'quant'
                    self.quant_display_mode = 'combined'
                    self._render_quant_gallery(area_table=self.current_quant_roi_table if self.current_quant_roi_table else None,
                                              preview={'mode': 'line', 'points': preview_pts})
                    self.map_status_var.set('Third click: choose left/right averaging width on the combined quant map.')
                    return
            elif self.profile_pick_mode == 'quant:line:width' and len(self._profile_points) == 2:
                start_xy, end_xy = self._profile_points
                dx = float(end_xy[0] - start_xy[0]); dy = float(end_xy[1] - start_xy[1])
                length = max((dx ** 2 + dy ** 2) ** 0.5, 1e-6)
                dist = abs((pt[0] - start_xy[0]) * (-dy / length) + (pt[1] - start_xy[1]) * (dx / length))
                width_px = max(1, int(round(dist * 2.0)))
                self.profile_width_var.set(str(width_px))
                self.profile_panel.clear()
                for q in self.quant_maps:
                    prof = LineProfileService.extract(np.asarray(q.get('map_raw', q.get('map')), dtype=float), start_xy, end_xy, width_px=width_px)
                    sx, sy, unit = self._spatial_calibration('quant')
                    step = ((sx if sx and sx > 0 else 1.0) + (sy if sy and sy > 0 else (sx if sx and sx > 0 else 1.0))) / 2.0
                    dist = np.asarray(prof['distance_px'], dtype=float) * step
                    self.profile_panel.ax.plot(dist, self._apply_profile_filter_to_array(prof['intensity']), label=q['element'])
                self.profile_panel.ax.set_xlabel(f'Distance ({unit})')
                self.profile_panel.ax.set_ylabel('Quantified %')
                length_disp = float(np.hypot(end_xy[0]-start_xy[0], end_xy[1]-start_xy[1])) * (sx if sx and sx > 0 else 1.0)
                width_disp = float(width_px) * (sx if sx and sx > 0 else 1.0)
                self.profile_panel.ax.set_title(f'Quantification line profile (length={length_disp:.3g} {unit}, width={width_disp:.3g} {unit})')
                self.profile_panel.ax.legend(fontsize=8)
                title = self.profile_panel.ax.get_title()
                xlabel = self.profile_panel.ax.get_xlabel()
                ylabel = self.profile_panel.ax.get_ylabel()
                xvals = self.profile_panel.ax.lines[0].get_xdata() if self.profile_panel.ax.lines else []
                yseries = [(ln.get_label(), ln.get_ydata()) for ln in self.profile_panel.ax.lines]
                self._push_profile_history(title, xvals, yseries, xlabel, ylabel)
                pair_image = self.current_quant_rgb if self.current_quant_rgb is not None else self.current_quant_map
                self._push_profile_pair_history(title, xvals, yseries, xlabel, ylabel, pair_image, start_xy, end_xy, width_px, source='quant')
                self._render_profile_pairs()
                self.viewer_tabs.select(self.profile_panel)
                self.profile_pick_mode = False
                self.quant_display_mode = 'combined'
                preview_pts = [start_xy, end_xy]
                self._render_quant_gallery(area_table=self.current_quant_roi_table if self.current_quant_roi_table else None, preview={'mode':'line','points':preview_pts,'width_px':width_px})
                self.map_status_var.set('Quantification line profile extracted (width={0} px).'.format(width_px))


    def _profile_horizontal_center(self):
            source = 'map' if self.current_map is not None else 'image'
            image = self._current_profile_image(source)
            if image is None:
                messagebox.showinfo('Profile', 'Render an image or map first.')
                return
            h, w = image.shape[:2]
            self._extract_profile_from_points((0.0, h / 2.0), (w - 1.0, h / 2.0), source=source)

    def _export_current_map(self):
            if self.current_map is None:
                messagebox.showinfo('Export map', 'Generate or select a map first.')
                return
            suggested = 'element_map.png'
            if self.current_map_meta and self.current_map_meta.get('label'):
                safe_label = self.current_map_meta['label'].replace(' ', '_').replace('/', '_')
                suggested = safe_label + '.png'
            path = filedialog.asksaveasfilename(defaultextension='.png', initialfile=suggested, filetypes=[('PNG image', '*.png')])
            if not path:
                return
            self._save_array_png(np.asarray(self.current_map), path, cmap_name='turbo', source='map', title=self.current_map_meta.get('label') if self.current_map_meta else 'Element map')
            self._append_logs('Exported map to {0}'.format(path))
            messagebox.showinfo('Export map', 'Saved to {0}'.format(path))

    def _export_manifest(self):
            if not self.summaries:
                messagebox.showinfo('Export manifest', 'Open a file first.')
                return
            filename = os.path.splitext(os.path.basename(self.current_path or 'manifest'))[0] + '_manifest.json'
            path = filedialog.asksaveasfilename(defaultextension='.json', initialfile=filename, filetypes=[('JSON', '*.json')])
            if not path:
                return
            payload = [item.__dict__ for item in self.summaries]
            with open(path, 'w', encoding='utf-8') as f:
                json.dump(payload, f, indent=2, ensure_ascii=False, default=str)
            self._append_logs('Exported manifest to {0}'.format(path))
            messagebox.showinfo('Export manifest', 'Saved to {0}'.format(path))