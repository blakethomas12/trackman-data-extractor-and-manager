#!/usr/bin/env python3
"""
Modern GUI Frontend for OCR Data Extractor
- Integrated GUI-based ROI Setup
- FIXED ROI DRAGGING with real-time feedback
- OPTIMIZED: Limited to 15 FPS processing
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext, simpledialog
import threading
import json
import os
import sys
import time
from queue import Queue, Empty
import cv2
import numpy as np
from PIL import Image, ImageTk
import logging

# Import your OCR extractor class
try:
    from dataExtractor import VideoOCRExtractor
except ImportError:
    print("Error: Could not import VideoOCRExtractor. Make sure dataExtractor.py is in the same directory.")
    sys.exit(1)

class OCRExtractorGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("OCR Data Extractor")
        self.root.geometry("1200x800")
        self.root.configure(bg='#2b2b2b')

        self.setup_styles()

        # --- Application State ---
        self.extractor = None
        self.is_running = False
        self.video_thread = None
        self.gui_update_thread = None
        self.frame_queue = Queue(maxsize=2)
        self.stats_queue = Queue()

        # --- FPS Control ---
        self.target_fps = 15  # Target FPS for processing
        self.frame_time = 1.0 / self.target_fps  # Time between frames (1/15 ≈ 0.067 seconds)
        self.last_frame_time = 0

        # --- ROI Setup State ---
        self.is_setting_up_roi = False
        self.roi_setup_extractor = None
        self.roi_field_names = []
        self.current_roi_field_index = 0
        self.temp_roi_coords = {}
        self.roi_start_pos = None
        self.roi_current_pos = None # *** ADDED: To track current mouse position for drawing
        self.video_scale_factor = 1.0
        self.video_display_size = (0, 0)
        self.original_frame_dims = (0, 0)

        # --- Settings ---
        self.settings = {
            'video_source': '0',
            'server_url': 'http://localhost:3000/api/ocr_data',
            'browser_capture': False,
            'window_title': '',
            'stabilization_delay': 0.15,
            'stability_threshold': 0.005,
            'preprocessing_enabled': True,
            'blur_enabled': True,
            'threshold_enabled': True,
            'morphology_enabled': True,
            'resize_enabled': True,
            'config_file': 'roi_config.json',
            'target_fps': 15  # Add FPS setting
        }

        self.create_widgets()
        self.load_settings()
        self.setup_logging()
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        self.start_gui_updates()

    def setup_styles(self):
        style = ttk.Style()
        style.theme_use('clam')
        bg_color, fg_color, select_color, accent_color = '#2b2b2b', '#ffffff', '#404040', '#4a9eff'
        style.configure('Title.TLabel', background=bg_color, foreground=accent_color, font=('Arial', 16, 'bold'))
        style.configure('Heading.TLabel', background=bg_color, foreground=fg_color, font=('Arial', 12, 'bold'))
        style.configure('Modern.TLabel', background=bg_color, foreground=fg_color)
        style.configure('Modern.TEntry', fieldbackground='#404040', foreground=fg_color)
        style.configure('Modern.TButton', background='#404040', foreground=fg_color)
        style.configure('Accent.TButton', background=accent_color, foreground='white')
        style.configure('Modern.TCheckbutton', background=bg_color, foreground=fg_color)
        style.configure('Modern.TFrame', background=bg_color)
        style.configure('Modern.TNotebook', background=bg_color)
        style.configure('Modern.TNotebook.Tab', background='#404040', foreground=fg_color)

    def create_widgets(self):
        main_frame = ttk.Frame(self.root, style='Modern.TFrame')
        main_frame.pack(fill='both', expand=True, padx=10, pady=10)
        title_label = ttk.Label(main_frame, text="OCR Data Extractor", style='Title.TLabel')
        title_label.pack(pady=(0, 20))
        self.notebook = ttk.Notebook(main_frame, style='Modern.TNotebook')
        self.notebook.pack(fill='both', expand=True)
        self.create_main_tab()
        self.create_settings_tab()
        self.create_log_tab()

    def create_main_tab(self):
        main_tab = ttk.Frame(self.notebook, style='Modern.TFrame')
        self.notebook.add(main_tab, text="Main Control")
        left_panel = ttk.Frame(main_tab, style='Modern.TFrame')
        left_panel.pack(side='left', fill='y', padx=(0, 10))
        control_frame = ttk.LabelFrame(left_panel, text="Controls", style='Modern.TFrame')
        control_frame.pack(fill='x', pady=(0, 10))
        self.start_button = ttk.Button(control_frame, text="Start OCR", command=self.start_ocr, style='Accent.TButton')
        self.start_button.pack(fill='x', padx=10, pady=5)
        self.stop_button = ttk.Button(control_frame, text="Stop OCR", command=self.stop_ocr, style='Modern.TButton', state='disabled')
        self.stop_button.pack(fill='x', padx=10, pady=5)
        self.setup_roi_button = ttk.Button(control_frame, text="Setup ROI", command=self.setup_roi, style='Modern.TButton')
        self.setup_roi_button.pack(fill='x', padx=10, pady=5)
        self.instant_process_button = ttk.Button(control_frame, text="Instant Process", command=self.instant_process, style='Modern.TButton', state='disabled')
        self.instant_process_button.pack(fill='x', padx=10, pady=5)
        status_frame = ttk.LabelFrame(left_panel, text="Status", style='Modern.TFrame')
        status_frame.pack(fill='x', pady=(0, 10))
        self.status_label = ttk.Label(status_frame, text="Ready", style='Modern.TLabel')
        self.status_label.pack(padx=10, pady=5)
        self.fps_label = ttk.Label(status_frame, text="FPS: 0.0", style='Modern.TLabel')
        self.fps_label.pack(padx=10, pady=2)
        self.server_stats_label = ttk.Label(status_frame, text="Server: Not connected", style='Modern.TLabel')
        self.server_stats_label.pack(padx=10, pady=2)
        self.queue_label = ttk.Label(status_frame, text="Queue: 0", style='Modern.TLabel')
        self.queue_label.pack(padx=10, pady=2)
        data_frame = ttk.LabelFrame(left_panel, text="Current Data", style='Modern.TFrame')
        data_frame.pack(fill='both', expand=True)
        self.data_text = scrolledtext.ScrolledText(data_frame, height=10, width=30, bg='#404040', fg='white', insertbackground='white')
        self.data_text.pack(fill='both', expand=True, padx=10, pady=10)
        right_panel = ttk.Frame(main_tab, style='Modern.TFrame')
        right_panel.pack(side='right', fill='both', expand=True)
        video_frame = ttk.LabelFrame(right_panel, text="Video Feed", style='Modern.TFrame')
        video_frame.pack(fill='both', expand=True)
        self.video_canvas = tk.Canvas(video_frame, bg='#2b2b2b', highlightthickness=0)
        self.video_canvas.pack(fill='both', expand=True)

    def create_settings_tab(self):
        settings_tab = ttk.Frame(self.notebook, style='Modern.TFrame')
        self.notebook.add(settings_tab, text="Settings")
        canvas = tk.Canvas(settings_tab, bg='#2b2b2b', highlightthickness=0)
        scrollbar = ttk.Scrollbar(settings_tab, orient="vertical", command=canvas.yview)
        scrollable_frame = ttk.Frame(canvas, style='Modern.TFrame')
        scrollable_frame.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        # Performance Settings
        perf_frame = ttk.LabelFrame(scrollable_frame, text="Performance", style='Modern.TFrame')
        perf_frame.pack(fill='x', padx=10, pady=5)
        ttk.Label(perf_frame, text="Target FPS:", style='Modern.TLabel').grid(row=0, column=0, sticky='w', padx=5, pady=5)
        self.target_fps_var = tk.IntVar(value=15)
        ttk.Spinbox(perf_frame, from_=1, to=60, textvariable=self.target_fps_var, width=10).grid(row=0, column=1, padx=5, pady=5, sticky='w')

        video_frame = ttk.LabelFrame(scrollable_frame, text="Video Source", style='Modern.TFrame')
        video_frame.pack(fill='x', padx=10, pady=5)
        ttk.Label(video_frame, text="Video Source:", style='Modern.TLabel').grid(row=0, column=0, sticky='w', padx=5, pady=5)
        self.video_source_entry = ttk.Entry(video_frame, style='Modern.TEntry', width=30)
        self.video_source_entry.grid(row=0, column=1, padx=5, pady=5)
        self.browser_capture_var = tk.BooleanVar()
        ttk.Checkbutton(video_frame, text="Browser Capture", variable=self.browser_capture_var, style='Modern.TCheckbutton').grid(row=1, column=0, columnspan=2, sticky='w', padx=5, pady=2)
        ttk.Label(video_frame, text="Window Title:", style='Modern.TLabel').grid(row=2, column=0, sticky='w', padx=5, pady=5)
        self.window_title_entry = ttk.Entry(video_frame, style='Modern.TEntry', width=30)
        self.window_title_entry.grid(row=2, column=1, padx=5, pady=5)

        server_frame = ttk.LabelFrame(scrollable_frame, text="Server Settings", style='Modern.TFrame')
        server_frame.pack(fill='x', padx=10, pady=5)
        ttk.Label(server_frame, text="Server URL:", style='Modern.TLabel').grid(row=0, column=0, sticky='w', padx=5, pady=5)
        self.server_url_entry = ttk.Entry(server_frame, style='Modern.TEntry', width=50)
        self.server_url_entry.grid(row=0, column=1, padx=5, pady=5)

        stab_frame = ttk.LabelFrame(scrollable_frame, text="Frame Stabilization", style='Modern.TFrame')
        stab_frame.pack(fill='x', padx=10, pady=5)
        ttk.Label(stab_frame, text="Stabilization Delay (s):", style='Modern.TLabel').grid(row=0, column=0, sticky='w', padx=5, pady=5)
        self.stab_delay_var = tk.DoubleVar()
        ttk.Spinbox(stab_frame, from_=0.05, to=2.0, increment=0.05, textvariable=self.stab_delay_var, width=10).grid(row=0, column=1, padx=5, pady=5, sticky='w')
        ttk.Label(stab_frame, text="Stability Threshold:", style='Modern.TLabel').grid(row=1, column=0, sticky='w', padx=5, pady=5)
        self.stab_threshold_var = tk.DoubleVar()
        ttk.Spinbox(stab_frame, from_=0.001, to=0.1, increment=0.001, textvariable=self.stab_threshold_var, width=10).grid(row=1, column=1, padx=5, pady=5, sticky='w')

        preprocess_frame = ttk.LabelFrame(scrollable_frame, text="Image Preprocessing", style='Modern.TFrame')
        preprocess_frame.pack(fill='x', padx=10, pady=5)
        self.preprocessing_var = tk.BooleanVar()
        ttk.Checkbutton(preprocess_frame, text="Enable Preprocessing", variable=self.preprocessing_var, style='Modern.TCheckbutton').grid(row=0, column=0, columnspan=2, sticky='w', padx=5, pady=2)
        self.blur_var = tk.BooleanVar()
        ttk.Checkbutton(preprocess_frame, text="Gaussian Blur", variable=self.blur_var, style='Modern.TCheckbutton').grid(row=1, column=0, sticky='w', padx=20, pady=2)
        self.threshold_var = tk.BooleanVar()
        ttk.Checkbutton(preprocess_frame, text="Threshold", variable=self.threshold_var, style='Modern.TCheckbutton').grid(row=1, column=1, sticky='w', padx=5, pady=2)
        self.morphology_var = tk.BooleanVar()
        ttk.Checkbutton(preprocess_frame, text="Morphology", variable=self.morphology_var, style='Modern.TCheckbutton').grid(row=2, column=0, sticky='w', padx=20, pady=2)
        self.resize_var = tk.BooleanVar()
        ttk.Checkbutton(preprocess_frame, text="Resize", variable=self.resize_var, style='Modern.TCheckbutton').grid(row=2, column=1, sticky='w', padx=5, pady=2)

        config_frame = ttk.LabelFrame(scrollable_frame, text="Configuration", style='Modern.TFrame')
        config_frame.pack(fill='x', padx=10, pady=5)
        ttk.Label(config_frame, text="Config File:", style='Modern.TLabel').grid(row=0, column=0, sticky='w', padx=5, pady=5)
        self.config_file_entry = ttk.Entry(config_frame, style='Modern.TEntry', width=30)
        self.config_file_entry.grid(row=0, column=1, padx=5, pady=5)
        ttk.Button(config_frame, text="Browse", command=self.browse_config_file, style='Modern.TButton').grid(row=0, column=2, padx=5, pady=5)

        button_frame = ttk.Frame(scrollable_frame, style='Modern.TFrame')
        button_frame.pack(fill='x', padx=10, pady=10)
        ttk.Button(button_frame, text="Load Settings", command=self.load_settings, style='Modern.TButton').pack(side='left', padx=5)
        ttk.Button(button_frame, text="Save Settings", command=self.save_settings, style='Modern.TButton').pack(side='left', padx=5)
        ttk.Button(button_frame, text="Reset to Defaults", command=self.reset_settings, style='Modern.TButton').pack(side='left', padx=5)

    def create_log_tab(self):
        log_tab = ttk.Frame(self.notebook, style='Modern.TFrame')
        self.notebook.add(log_tab, text="Logs")
        log_frame = ttk.LabelFrame(log_tab, text="Application Logs", style='Modern.TFrame')
        log_frame.pack(fill='both', expand=True, padx=10, pady=10)
        self.log_text = scrolledtext.ScrolledText(log_frame, bg='#1e1e1e', fg='#00ff00', insertbackground='white', font=('Consolas', 9))
        self.log_text.pack(fill='both', expand=True, padx=10, pady=10)
        log_button_frame = ttk.Frame(log_frame, style='Modern.TFrame')
        log_button_frame.pack(fill='x', padx=10, pady=5)
        ttk.Button(log_button_frame, text="Clear Logs", command=self.clear_logs, style='Modern.TButton').pack(side='left', padx=5)
        ttk.Button(log_button_frame, text="Save Logs", command=self.save_logs, style='Modern.TButton').pack(side='left', padx=5)

    def setup_logging(self):
        self.log_queue = Queue()
        class GUILogHandler(logging.Handler):
            def __init__(self, log_queue):
                super().__init__()
                self.log_queue = log_queue
            def emit(self, record):
                self.log_queue.put(self.format(record))
        gui_handler = GUILogHandler(self.log_queue)
        gui_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
        root_logger = logging.getLogger()
        root_logger.addHandler(gui_handler)
        root_logger.setLevel(logging.INFO)

    def start_gui_updates(self):
        self.gui_update_thread = threading.Thread(target=self.gui_update_worker, daemon=True)
        self.gui_update_thread.start()

    def gui_update_worker(self):
        while True:
            try:
                if not self.is_setting_up_roi:
                    try:
                        frame = self.frame_queue.get_nowait()
                        self.update_video_display(frame)
                    except Empty: pass
                try:
                    stats = self.stats_queue.get_nowait()
                    self.update_stats_display(stats)
                except Empty: pass
                try:
                    log_entry = self.log_queue.get_nowait()
                    self.update_log_display(log_entry)
                except Empty: pass
                time.sleep(0.03)
            except Exception as e:
                print(f"GUI update error: {e}")
                time.sleep(0.1)

    def update_video_display(self, frame):
        try:
            h_orig, w_orig = frame.shape[:2]
            self.original_frame_dims = (w_orig, h_orig)
            canvas_w, canvas_h = self.video_canvas.winfo_width(), self.video_canvas.winfo_height()
            if canvas_w < 2 or canvas_h < 2:
                self.root.after(50, lambda: self.update_video_display(frame))
                return
            self.video_scale_factor = min(canvas_w / w_orig, canvas_h / h_orig)
            w_new, h_new = int(w_orig * self.video_scale_factor), int(h_orig * self.video_scale_factor)
            self.video_display_size = (w_new, h_new)
            resized_frame = cv2.resize(frame, (w_new, h_new))
            rgb_frame = cv2.cvtColor(resized_frame, cv2.COLOR_BGR2RGB)
            pil_image = Image.fromarray(rgb_frame)
            self.video_photo = ImageTk.PhotoImage(pil_image)
            self.video_canvas.create_image(canvas_w/2, canvas_h/2, anchor=tk.CENTER, image=self.video_photo)
            self.video_canvas.image = self.video_photo
        except Exception as e:
            logging.error(f"Video display update error: {e}")

    def update_stats_display(self, stats):
        try:
            self.fps_label.configure(text=f"FPS: {stats.get('fps', 0):.1f}")
            server_text = f"Sent: {stats.get('sent', 0)} | Failed: {stats.get('failed', 0)}"
            self.server_stats_label.configure(text=server_text)
            self.queue_label.configure(text=f"Queue: {stats.get('queue_size', 0)}")
            if 'data' in stats and stats['data']:
                data_text = "Current Readings:\n" + "\n".join([f"{k}: {v}" for k, v in stats['data'].items() if v is not None])
                self.data_text.delete(1.0, tk.END)
                self.data_text.insert(tk.END, data_text)
        except Exception as e:
            logging.error(f"Stats display update error: {e}")

    def update_log_display(self, log_entry):
        try:
            self.log_text.insert(tk.END, log_entry + "\n")
            self.log_text.see(tk.END)
        except Exception as e:
            logging.error(f"Log display update error: {e}")

    def browse_config_file(self):
        filename = filedialog.askopenfilename(title="Select Configuration File", filetypes=[("JSON files", "*.json"), ("All files", "*.*")])
        if filename:
            self.config_file_entry.delete(0, tk.END)
            self.config_file_entry.insert(0, filename)

    def load_settings(self):
        try:
            if os.path.exists('gui_settings.json'):
                with open('gui_settings.json', 'r') as f:
                    self.settings.update(json.load(f))
            self.update_gui_from_settings()
            logging.info("Settings loaded successfully")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load settings: {e}")

    def save_settings(self):
        try:
            self.settings.update({
                'video_source': self.video_source_entry.get(), 
                'server_url': self.server_url_entry.get(),
                'browser_capture': self.browser_capture_var.get(), 
                'window_title': self.window_title_entry.get(),
                'stabilization_delay': self.stab_delay_var.get(), 
                'stability_threshold': self.stab_threshold_var.get(),
                'preprocessing_enabled': self.preprocessing_var.get(), 
                'blur_enabled': self.blur_var.get(),
                'threshold_enabled': self.threshold_var.get(), 
                'morphology_enabled': self.morphology_var.get(),
                'resize_enabled': self.resize_var.get(), 
                'config_file': self.config_file_entry.get(),
                'target_fps': self.target_fps_var.get()
            })
            
            # Update internal FPS settings
            self.target_fps = self.settings['target_fps']
            self.frame_time = 1.0 / self.target_fps
            
            with open('gui_settings.json', 'w') as f:
                json.dump(self.settings, f, indent=2)
            logging.info(f"Settings saved successfully - Target FPS: {self.target_fps}")
            if not self.is_running: 
                messagebox.showinfo("Success", "Settings saved successfully!")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save settings: {e}")

    def reset_settings(self):
        self.settings = self.__class__(self.root).settings
        self.update_gui_from_settings()
        logging.info("Settings reset to defaults")

    def update_gui_from_settings(self):
        s = self.settings
        self.video_source_entry.delete(0, tk.END); self.video_source_entry.insert(0, s['video_source'])
        self.server_url_entry.delete(0, tk.END); self.server_url_entry.insert(0, s['server_url'])
        self.browser_capture_var.set(s['browser_capture'])
        self.window_title_entry.delete(0, tk.END); self.window_title_entry.insert(0, s['window_title'])
        self.stab_delay_var.set(s['stabilization_delay']); self.stab_threshold_var.set(s['stability_threshold'])
        self.preprocessing_var.set(s['preprocessing_enabled']); self.blur_var.set(s['blur_enabled'])
        self.threshold_var.set(s['threshold_enabled']); self.morphology_var.set(s['morphology_enabled'])
        self.resize_var.set(s['resize_enabled'])
        self.config_file_entry.delete(0, tk.END); self.config_file_entry.insert(0, s['config_file'])
        self.target_fps_var.set(s.get('target_fps', 15))
        
        # Update internal FPS settings
        self.target_fps = s.get('target_fps', 15)
        self.frame_time = 1.0 / self.target_fps

    def setup_roi(self):
        if self.is_running:
            messagebox.showwarning("Warning", "Please stop OCR before setting up ROI.")
            return
        if self.is_setting_up_roi: return

        field_str = simpledialog.askstring("ROI Field Names",
                                           "Enter the names for each ROI, separated by commas.\n"
                                           "e.g., mph, rpm, horzBreak, vertBreak",
                                           parent=self.root)
        if not field_str:
            logging.warning("ROI setup cancelled by user.")
            return
        
        self.roi_field_names = [name.strip() for name in field_str.split(',') if name.strip()]
        if not self.roi_field_names:
            messagebox.showerror("Error", "No valid field names entered.")
            return
        
        try:
            self.save_settings()
            video_source = self.settings['video_source']
            if video_source.isdigit(): video_source = int(video_source)

            self.roi_setup_extractor = VideoOCRExtractor(
                video_source=video_source,
                server_url=self.settings['server_url'],
                browser_capture=self.settings['browser_capture'],
                window_title=self.settings['window_title']
            )
            if not self.roi_setup_extractor.initialize_video():
                messagebox.showerror("Error", "Failed to initialize video source for ROI setup.")
                self.roi_setup_extractor.cleanup()
                return

            self.is_setting_up_roi = True
            self.temp_roi_coords = {}
            self.current_roi_field_index = 0
            self.status_label.configure(text="Setting up ROI...")
            self.start_button.configure(state='disabled')
            self.stop_button.configure(state='disabled')

            self.video_canvas.bind("<ButtonPress-1>", self.on_roi_mouse_down)
            self.video_canvas.bind("<B1-Motion>", self.on_roi_mouse_move)
            self.video_canvas.bind("<ButtonRelease-1>", self.on_roi_mouse_up)
            self.root.bind("<KeyPress>", self.on_roi_key_press)
            
            logging.info(f"Starting ROI setup for fields: {self.roi_field_names}")
            self.roi_setup_loop()

        except Exception as e:
            messagebox.showerror("Error", f"Failed to start ROI setup: {e}")
            self.end_roi_setup()

    def roi_setup_loop(self):
        if not self.is_setting_up_roi: return

        if self.roi_setup_extractor.browser_capture:
            frame = self.roi_setup_extractor.capture_browser_frame()
        else:
            ret, frame = self.roi_setup_extractor.cap.read()
            if not ret: frame = None
        
        if frame is not None:
            display_frame = frame.copy()
            
            # Draw confirmed ROIs (green)
            for field, (x, y, w, h) in self.temp_roi_coords.items():
                cv2.rectangle(display_frame, (x, y), (x+w, y+h), (0, 255, 0), 2)
                cv2.putText(display_frame, field, (x, y-10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            
            # *** FIX: Draw the box currently being dragged (red) ***
            if self.roi_start_pos and self.roi_current_pos:
                # Convert from image-space coords back to original frame coords for drawing
                start_x = int(self.roi_start_pos[0] / self.video_scale_factor)
                start_y = int(self.roi_start_pos[1] / self.video_scale_factor)
                end_x = int(self.roi_current_pos[0] / self.video_scale_factor)
                end_y = int(self.roi_current_pos[1] / self.video_scale_factor)
                cv2.rectangle(display_frame, (start_x, start_y), (end_x, end_y), (0, 0, 255), 2)

            # Draw instructions
            if self.current_roi_field_index < len(self.roi_field_names):
                field = self.roi_field_names[self.current_roi_field_index]
                text = f"Click and drag to select ROI for: '{field}' (r=redo, s=skip)"
            else:
                text = "All ROIs selected. Press 'q' to finish."
            cv2.rectangle(display_frame, (10, 10), (700, 50), (0,0,0), -1)
            cv2.putText(display_frame, text, (15, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)

            self.update_video_display(display_frame)

        # Limit ROI setup loop to reasonable frame rate (30 FPS max)
        self.root.after(33, self.roi_setup_loop)
    
    def _get_canvas_coords(self, event_x, event_y):
        canvas_w, canvas_h = self.video_canvas.winfo_width(), self.video_canvas.winfo_height()
        img_w, img_h = self.video_display_size
        pad_x, pad_y = (canvas_w - img_w) / 2, (canvas_h - img_h) / 2
        return event_x - pad_x, event_y - pad_y

    def on_roi_mouse_down(self, event):
        if not self.is_setting_up_roi: return
        # *** FIX: Store the starting position in image-space coordinates ***
        self.roi_start_pos = self._get_canvas_coords(event.x, event.y)
        self.roi_current_pos = self.roi_start_pos # Initialize current pos

    def on_roi_mouse_move(self, event):
        if not self.is_setting_up_roi or self.roi_start_pos is None: return
        # *** FIX: Just update the current mouse position ***
        self.roi_current_pos = self._get_canvas_coords(event.x, event.y)

    def on_roi_mouse_up(self, event):
        if not self.is_setting_up_roi or self.roi_start_pos is None: return
        if self.current_roi_field_index >= len(self.roi_field_names): return
        
        end_pos = self._get_canvas_coords(event.x, event.y)

        # Convert image-space coords to original frame coords
        scale = self.video_scale_factor
        x0_img, y0_img = self.roi_start_pos
        x1_img, y1_img = end_pos

        orig_x = int(min(x0_img, x1_img) / scale)
        orig_y = int(min(y0_img, y1_img) / scale)
        orig_w = int(abs(x1_img - x0_img) / scale)
        orig_h = int(abs(y1_img - y0_img) / scale)
        
        # *** FIX: Reset positions after calculating ***
        self.roi_start_pos = None
        self.roi_current_pos = None

        if orig_w > 10 and orig_h > 10:
            field_name = self.roi_field_names[self.current_roi_field_index]
            self.temp_roi_coords[field_name] = (orig_x, orig_y, orig_w, orig_h)
            logging.info(f"ROI for '{field_name}' set to: {(orig_x, orig_y, orig_w, orig_h)}")
            self.current_roi_field_index += 1
            if self.current_roi_field_index >= len(self.roi_field_names):
                self.end_roi_setup()
        else:
            logging.warning("ROI was too small. Please try again.")

    def on_roi_key_press(self, event):
        if not self.is_setting_up_roi: return
        key = event.keysym.lower()

        if key == 's':
            if self.current_roi_field_index < len(self.roi_field_names):
                field = self.roi_field_names[self.current_roi_field_index]
                logging.info(f"Skipped ROI for '{field}'")
                self.current_roi_field_index += 1
                if self.current_roi_field_index >= len(self.roi_field_names):
                    self.end_roi_setup()
        elif key == 'r':
            if self.current_roi_field_index > 0:
                self.current_roi_field_index -= 1
                field = self.roi_field_names[self.current_roi_field_index]
                if field in self.temp_roi_coords:
                    del self.temp_roi_coords[field]
                logging.info(f"Redoing ROI for '{field}'")
        elif key == 'q':
            self.end_roi_setup()

    def end_roi_setup(self):
        if not self.is_setting_up_roi: return
        logging.info("Ending ROI setup.")
        self.is_setting_up_roi = False
        
        self.video_canvas.unbind("<ButtonPress-1>")
        self.video_canvas.unbind("<B1-Motion>")
        self.video_canvas.unbind("<ButtonRelease-1>")
        self.root.unbind("<KeyPress>")

        if self.roi_setup_extractor:
            self.roi_setup_extractor.cleanup()
            self.roi_setup_extractor = None

        if self.temp_roi_coords:
            save = messagebox.askyesno("Save ROIs", "ROI setup complete. Save this configuration?")
            if save:
                dummy_extractor = VideoOCRExtractor() 
                dummy_extractor.roi_coords = self.temp_roi_coords
                config_file = self.settings['config_file']
                dummy_extractor.save_roi_config(config_file)
                messagebox.showinfo("Success", f"ROI configuration saved to {config_file}")
        
        self.status_label.configure(text="Ready")
        self.start_button.configure(state='normal')
        self.stop_button.configure(state='disabled')
        self.video_canvas.delete("all")

    def start_ocr(self):
        if self.is_running: return
        try:
            self.save_settings()
            video_source = self.settings['video_source']
            if video_source.isdigit(): video_source = int(video_source)
            
            self.extractor = VideoOCRExtractor(
                video_source=video_source, 
                server_url=self.settings['server_url'],
                browser_capture=self.settings['browser_capture'], 
                window_title=self.settings['window_title']
            )
            
            # Configure extractor settings
            self.extractor.frame_stabilization_delay = self.settings['stabilization_delay']
            self.extractor.stability_threshold = self.settings['stability_threshold']
            self.extractor.preprocessing_enabled = self.settings['preprocessing_enabled']
            self.extractor.blur_enabled = self.settings['blur_enabled']
            self.extractor.threshold_enabled = self.settings['threshold_enabled']
            self.extractor.morphology_enabled = self.settings['morphology_enabled']
            self.extractor.resize_enabled = self.settings['resize_enabled']
            
            config_file = self.settings['config_file']
            if os.path.exists(config_file):
                if not self.extractor.load_roi_config(config_file):
                    messagebox.showerror("Error", f"Failed to load ROI config: {config_file}")
                    return
            else:
                messagebox.showwarning("Warning", f"Config file not found: {config_file}\nPlease setup ROI first.")
                return
                
            if not self.extractor.roi_coords:
                messagebox.showwarning("Warning", "No ROI configured. Please setup ROI first.")
                return
                
            if not self.extractor.initialize_video():
                messagebox.showerror("Error", "Failed to initialize video source")
                return
                
            self.extractor.running = True
            self.is_running = True
            
            # Reset frame timing
            self.last_frame_time = time.time()
            
            self.video_thread = threading.Thread(target=self.video_worker, daemon=True)
            self.video_thread.start()
            
            self.start_button.configure(state='disabled')
            self.stop_button.configure(state='normal')
            self.instant_process_button.configure(state='normal')
            self.status_label.configure(text=f"Running at {self.target_fps} FPS...")
            
            logging.info(f"OCR processing started at {self.target_fps} FPS")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to start OCR: {e}")
            logging.error(f"Failed to start OCR: {e}")

    def stop_ocr(self):
        if not self.is_running: return
        self.is_running = False
        if self.extractor:
            self.extractor.running = False
            self.extractor.cleanup()
        self.start_button.configure(state='normal')
        self.stop_button.configure(state='disabled')
        self.instant_process_button.configure(state='disabled')
        self.status_label.configure(text="Stopped")
        logging.info("OCR processing stopped")

    def instant_process(self):
        if self.extractor and self.is_running:
            self.extractor.force_process_next = True
            logging.info("Instant processing triggered")

    def video_worker(self):
        try:
            self.extractor.start_data_sender_thread()
            frame_count, last_stats_update, last_data = 0, time.time(), {}
            self.extractor.previous_frame = None
            
            logging.info(f"Video worker started with {self.target_fps} FPS target")
            
            while self.is_running and self.extractor and self.extractor.running:
                try:
                    current_time = time.time()
                    
                    # *** OPTIMIZATION: Frame rate limiting ***
                    time_since_last_frame = current_time - self.last_frame_time
                    if time_since_last_frame < self.frame_time:
                        # Sleep for the remaining time to maintain target FPS
                        sleep_time = self.frame_time - time_since_last_frame
                        time.sleep(sleep_time)
                        current_time = time.time()
                    
                    self.last_frame_time = current_time
                    
                    # Capture frame
                    if self.extractor.browser_capture:
                        frame = self.extractor.capture_browser_frame()
                    else:
                        ret, frame = self.extractor.cap.read()
                        frame = frame if ret else None
                        
                    if frame is None:
                        time.sleep(0.033)  # Brief sleep if no frame available
                        continue
                    
                    frame_count += 1
                    self.extractor.frame_count = frame_count
                    
                    # Calculate actual FPS
                    self.extractor.calculate_fps()
                    
                    # Create display frame with ROI overlays
                    display_frame = self.extractor.draw_persistent_rois(frame)
                    
                    # Update video display (non-blocking)
                    try: 
                        self.frame_queue.put_nowait(display_frame)
                    except:
                        try:
                            self.frame_queue.get_nowait()
                            self.frame_queue.put_nowait(display_frame)
                        except: 
                            pass
                    
                    # *** OPTIMIZATION: Reduce OCR processing frequency ***
                    # Only process OCR every few frames and based on timing
                    should_process = False
                    if (frame_count % max(1, int(self.target_fps // 5)) == 0 and  # Process every ~5th of target FPS
                        time.time() - self.extractor.last_ocr_time >= self.extractor.ocr_interval):
                        
                        if (self.extractor.detect_significant_change(frame) or 
                            self.extractor.waiting_for_stabilization):
                            should_process = self.extractor.should_process_frame_now(frame)
                    
                    # Force processing if requested
                    if hasattr(self.extractor, 'force_process_next') and self.extractor.force_process_next:
                        should_process = True
                        self.extractor.force_process_next = False
                    
                    if should_process:
                        extracted_data = self.extractor.extract_data_from_frame(frame)
                        
                        if extracted_data != last_data:
                            last_data = extracted_data.copy()
                            
                            if self.extractor.validate_required_fields(extracted_data):
                                try: 
                                    self.extractor.data_queue.put_nowait(extracted_data.copy())
                                except:
                                    try:
                                        self.extractor.data_queue.get_nowait()
                                        self.extractor.data_queue.put_nowait(extracted_data.copy())
                                    except: 
                                        logging.error("Failed to queue data")
                        
                        self.extractor.last_ocr_time = time.time()
                    
                    # Update stats periodically
                    if time.time() - last_stats_update >= 1.0:  # Update stats every second
                        stats = {
                            'fps': self.extractor.current_fps, 
                            'sent': self.extractor.send_success_count,
                            'failed': self.extractor.send_fail_count, 
                            'queue_size': self.extractor.data_queue.qsize(), 
                            'data': last_data
                        }
                        
                        try: 
                            self.stats_queue.put_nowait(stats)
                        except:
                            try:
                                self.stats_queue.get_nowait()
                                self.stats_queue.put_nowait(stats)
                            except: 
                                pass
                        
                        last_stats_update = time.time()
                        
                except Exception as e:
                    logging.error(f"Video worker loop error: {e}")
                    time.sleep(0.1)
                    
        except Exception as e:
            logging.error(f"Video worker fatal error: {e}")
        finally:
            logging.info("Video worker stopping")
            if self.extractor: 
                self.extractor.cleanup()

    def clear_logs(self): 
        self.log_text.delete(1.0, tk.END)
        
    def save_logs(self):
        try:
            filename = filedialog.asksaveasfilename(
                title="Save Logs", 
                defaultextension=".txt", 
                filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
            )
            if filename:
                with open(filename, 'w') as f: 
                    f.write(self.log_text.get(1.0, tk.END))
                messagebox.showinfo("Success", f"Logs saved to {filename}")
        except Exception as e: 
            messagebox.showerror("Error", f"Failed to save logs: {e}")

    def on_closing(self):
        if self.is_running: 
            self.stop_ocr()
        if self.is_setting_up_roi: 
            self.end_roi_setup()
        try: 
            self.save_settings()
        except: 
            pass
        self.root.destroy()

def main():
    try:
        import cv2, pytesseract, PIL
        if sys.platform.startswith('win'):
            pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'
        pytesseract.get_tesseract_version()
    except Exception as e:
        print(f"Dependency error: {e}. Please ensure OpenCV, Pillow, and Tesseract are installed and configured.")
        return
        
    root = tk.Tk()
    app = OCRExtractorGUI(root)
    
    try: 
        root.mainloop()
    except KeyboardInterrupt: 
        app.on_closing()

if __name__ == "__main__":
    main()