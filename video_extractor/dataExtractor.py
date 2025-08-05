#!/usr/bin/env python3
"""
Optimized Live Video OCR Data Extractor with frame stabilization and instant processing hotkey.
Modified to support background window capturing on Windows OS.
"""

import cv2
import pytesseract
import requests
import json
import time
import re
import numpy as np
from typing import Optional, Dict, Any, List
import argparse
import logging
import pyautogui
import pygetwindow as gw
from collections import deque
import os
import threading
from queue import Queue, Empty
from concurrent.futures import ThreadPoolExecutor
import platform

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class VideoOCRExtractor:
    def __init__(self, video_source: str = 0, server_url: str = "http://localhost:3000/api/ocr_data",
                 browser_capture: bool = False, window_title: str = None):
        """
        Initialize the OCR extractor with non-blocking server communication

        Args:
            video_source: Video source (0 for webcam, URL for stream, or file path)
            server_url: Server endpoint URL
            browser_capture: Enable browser tab capture mode
            window_title: Partial window title to capture (e.g., "YouTube", "Twitch")
        """
        self.video_source = video_source
        self.server_url = server_url
        self.browser_capture = browser_capture
        self.window_title = window_title
        self.cap = None
        self.running = False
        self.target_window = None
        
        # NEW: Rate-limit for browser capture to prevent flickering
        self.capture_fps_limit = 15.0

        # Frame difference detection for change detection
        self.previous_frame = None
        self.frame_buffer = deque(maxlen=2)
        self.min_change_threshold = 0.005
        self.roi_change_threshold = 0.008

        # Frame stabilization settings
        self.frame_stabilization_delay = 0.15  # Wait 150ms after change detection before OCR
        self.last_change_detection_time = 0
        self.stabilization_frames = 3  # Number of frames to capture for stability check
        self.stability_threshold = 0.005  # Maximum allowed change between stability frames

        # Instant processing hotkey control
        self.force_process_next = False

        # Optimized OCR configuration
        self.ocr_config = r'--oem 3 --psm 8 -c tessedit_char_whitelist=0123456789.-'

        # Processing parameters - optimized for speed
        self.frame_skip = 2
        self.frame_count = 0
        self.last_ocr_time = 0
        self.ocr_interval = 0.1

        # ROI coordinates - will be set by user interaction
        self.roi_coords = {}

        # Default field names
        self.default_fields = ['mph', 'rpm', 'horzBreak', 'vertBreak']

        # Data validation - require mph and rpm
        self.required_fields = ['mph', 'rpm']

        # Performance tracking
        self.fps_counter = 0
        self.fps_timer = time.time()
        self.current_fps = 0

        # Non-blocking threading for server communication
        self.data_queue = Queue(maxsize=10)  # Limit queue size to prevent memory issues
        self.sender_thread = None
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="OCR-Sender")

        # Server communication statistics
        self.send_success_count = 0
        self.send_fail_count = 0
        self.last_send_time = 0
        self.send_in_progress = 0

        # Browser capture settings
        if self.browser_capture:
            pyautogui.FAILSAFE = False

        # Pre-compiled regex for number extraction
        self.number_pattern = re.compile(r'\d+\.?\d*')

        # Change detection tracking for logging
        self.change_detection_count = 0
        self.last_change_time = 0

        # Frame stabilization tracking
        self.stabilization_frames_buffer = deque(maxlen=self.stabilization_frames)
        self.waiting_for_stabilization = False

          # Preprocessing control options
        self.preprocessing_enabled = True
        self.blur_enabled = True
        self.threshold_enabled = True
        self.morphology_enabled = True
        self.resize_enabled = True

    def start_data_sender_thread(self):
        """Start background thread for sending data to server with non-blocking approach"""
        self.sender_thread = threading.Thread(target=self._data_sender_worker, daemon=True)
        self.sender_thread.start()

    def _data_sender_worker(self):
        """Non-blocking background worker for sending data to server"""
        print("🚀 DATA SENDER: Background thread started")

        while self.running:
            try:
                # Get data from queue with timeout
                try:
                    data = self.data_queue.get(timeout=0.5)
                except Empty:
                    continue

                # Submit non-blocking send task
                if self.send_in_progress < 2:  # Limit concurrent sends
                    future = self.executor.submit(self._send_data_non_blocking, data)
                    self.send_in_progress += 1

                    # Don't wait for result - let it complete in background
                    future.add_done_callback(self._send_complete_callback)
                else:
                    print("⚠️  SENDER BUSY: Too many concurrent sends, dropping data")

            except Exception as e:
                print(f"❌ SENDER ERROR: {e}")
                continue

        print("🛑 DATA SENDER: Background thread stopped")

    def _send_complete_callback(self, future):
        """Callback when send operation completes"""
        self.send_in_progress = max(0, self.send_in_progress - 1)
        try:
            success = future.result()
            if success:
                self.send_success_count += 1
            else:
                self.send_fail_count += 1
        except Exception as e:
            self.send_fail_count += 1
            print(f"❌ SEND CALLBACK ERROR: {e}")

    def _send_data_non_blocking(self, data: Dict[str, Optional[float]]) -> bool:
        """Non-blocking data send with minimal timeout and fire-and-forget approach"""
        try:
            # Filter out None values
            payload = {k: v for k, v in data.items() if v is not None}

            if not payload:
                return False

            print(f"📤 SENDING (non-blocking): {payload}")

            # Create session with minimal timeouts for fire-and-forget
            session = requests.Session()
            session.timeout = (0.5, 1.0)  # (connect_timeout, read_timeout)

            # Send POST request with minimal timeout
            response = session.post(
                self.server_url,
                json=payload,
                headers={'Content-Type': 'application/json'},
                timeout=(0.5, 1.0)  # Very short timeouts
            )

            # Don't wait for full response processing
            if response.status_code in [200, 201, 202]:  # Accept various success codes
                print(f"✅ SENT OK: {response.status_code}")
                self.last_send_time = time.time()
                return True
            else:
                print(f"⚠️  SENT WARNING: {response.status_code}")
                return False

        except requests.exceptions.Timeout:
            print(f"⏱️  SEND TIMEOUT: Request timed out (expected for fire-and-forget)")
            return True  # Consider timeout as success for fire-and-forget
        except requests.exceptions.ConnectionError:
            print(f"🔌 CONNECTION ERROR: Server unreachable")
            return False
        except Exception as e:
            print(f"❌ SEND ERROR: {e}")
            return False
        finally:
            try:
                session.close()
            except:
                pass

    def find_browser_window(self) -> Optional[Any]:
        """Find the target browser window"""
        try:
            windows = gw.getWindowsWithTitle(self.window_title)
            if windows:
                window = windows[0]
                logger.info(f"Found window: {window.title}")
                return window
            else:
                logger.warning(f"No window found with title containing: {self.window_title}")
                return None
        except Exception as e:
            logger.error(f"Error finding browser window: {e}")
            return None

    def _capture_window_bg_win32(self) -> Optional[np.ndarray]:
        """
        Captures the content of the target window using win32 API (Windows only).
        This method can capture a window even if it is occluded (in the background).
        It CANNOT capture a minimized window.
        """
        try:
            import win32gui
            import win32ui
            from ctypes import windll
        except ImportError:
            if not hasattr(self, '_win32_import_warning_shown'):
                logger.warning("Background capture on Windows requires pywin32: 'pip install pywin32'. Falling back to foreground capture.")
                self._win32_import_warning_shown = True
            return None

        hwnd = self.target_window._hWnd
        if not hwnd:
            return None

        # Check if the window is minimized. If so, we can't capture it.
        if win32gui.IsIconic(hwnd):
            if not hasattr(self, '_minimized_warning_shown'):
                logger.warning(f"Window '{self.target_window.title}' is minimized. Cannot capture. Please restore it (it can remain in the background).")
                self._minimized_warning_shown = True
            return None
        if hasattr(self, '_minimized_warning_shown'):
            delattr(self, '_minimized_warning_shown')

        # Get window dimensions from the client area
        left, top, right, bot = win32gui.GetClientRect(hwnd)
        w = right - left
        h = bot - top
        if w <= 0 or h <= 0:
            return None

        hwndDC = win32gui.GetWindowDC(hwnd)
        mfcDC  = win32ui.CreateDCFromHandle(hwndDC)
        saveDC = mfcDC.CreateCompatibleDC()
        saveBitMap = win32ui.CreateBitmap()
        saveBitMap.CreateCompatibleBitmap(mfcDC, w, h)
        saveDC.SelectObject(saveBitMap)

        # Use PW_CLIENTONLY to capture only the content area, not the window frame.
        result = windll.user32.PrintWindow(hwnd, saveDC.GetSafeHdc(), 1)

        bmpinfo = saveBitMap.GetInfo()
        bmpstr = saveBitMap.GetBitmapBits(True)
        img = np.frombuffer(bmpstr, dtype='uint8').reshape((bmpinfo['bmHeight'], bmpinfo['bmWidth'], 4))

        win32gui.DeleteObject(saveBitMap.GetHandle())
        saveDC.DeleteDC()
        mfcDC.DeleteDC()
        win32gui.ReleaseDC(hwnd, hwndDC)

        if result != 1:
            logger.warning(f"PrintWindow failed for '{self.target_window.title}'. Might be unresponsive.")
            return None

        # The result is BGRA, convert to BGR for OpenCV
        return cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)

    def capture_browser_frame(self) -> Optional[np.ndarray]:
        """
        Capture a frame from the browser window.
        Uses platform-specific APIs for background capture where implemented.
        """
        try:
            # Check if the window handle is still valid before proceeding.
            window_is_valid = False
            if self.target_window:
                if platform.system() == "Windows":
                    try:
                        import win32gui
                        # IsWindow is the correct way to check if a handle points to an existing window.
                        if win32gui.IsWindow(self.target_window._hWnd):
                            window_is_valid = True
                    except (ImportError, AttributeError):
                        # Fallback check if pywin32 is not installed or an error occurs.
                        if self.target_window in gw.getWindowsWithTitle(self.window_title):
                             window_is_valid = True
                else:
                    # A generic check for other OSes.
                    if self.target_window in gw.getWindowsWithTitle(self.window_title):
                        window_is_valid = True

            if not window_is_valid:
                # Attempt to find the window if it's not set or has been closed.
                self.target_window = self.find_browser_window()
                if not self.target_window:
                    time.sleep(1) # Wait a second before trying to find it again.
                    return None

            frame = None
            os_type = platform.system()

            if os_type == "Windows":
                frame = self._capture_window_bg_win32()
            else:
                if not hasattr(self, '_os_warning_shown'):
                    logger.warning(f"Background capture not implemented for {os_type}. The window must be visible and not occluded.")
                    self._os_warning_shown = True

            # Fallback to foreground capture if background capture is not available or failed
            if frame is None:
                if self.target_window.isMinimized:
                    logger.warning(f"Window '{self.target_window.title}' is minimized. Foreground capture will fail.")
                    return None
                if self.target_window.width <= 0 or self.target_window.height <= 0:
                    logger.warning(f"Window '{self.target_window.title}' has invalid dimensions.")
                    return None

                region = (self.target_window.left, self.target_window.top, self.target_window.width, self.target_window.height)
                screenshot = pyautogui.screenshot(region=region)
                frame = cv2.cvtColor(np.array(screenshot), cv2.COLOR_RGB2BGR)

            return frame

        except Exception as e:
            logger.error(f"Error capturing browser frame: {e}")
            self.target_window = None  # Reset target window
            return None

    def initialize_video(self) -> bool:
        """Initialize video capture with optimized settings"""
        try:
            if self.browser_capture:
                if not self.window_title:
                    logger.error("Window title is required for browser capture mode")
                    return False

                self.target_window = self.find_browser_window()
                if not self.target_window:
                    logger.error("Could not find target browser window")
                    return False

                logger.info(f"Browser capture mode initialized for window: {self.target_window.title}")
                return True
            else:
                self.cap = cv2.VideoCapture(self.video_source)
                if not self.cap.isOpened():
                    logger.error(f"Failed to open video source: {self.video_source}")
                    return False

                # Optimize capture settings for speed
                self.cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                self.cap.set(cv2.CAP_PROP_FPS, 30)

                # Try to set resolution (may not work with all sources)
                try:
                    self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
                    self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
                except:
                    pass

                logger.info(f"Video capture initialized successfully")
                return True
        except Exception as e:
            logger.error(f"Error initializing video: {e}")
            return False

    def get_user_fields(self) -> List[str]:
        """Get field names from user input"""
        print("\n" + "="*60)
        print("FIELD NAME SETUP")
        print("="*60)
        print("Enter the names of the data fields you want to extract.")
        print("These will be the labels for each ROI box you'll create.")
        print("Press Enter after each field name, or type 'done' when finished.")
        print("\nDefault fields are available: mph, rpm, horzBreak, vertBreak")
        print("NOTE: 'mph' and 'rpm' are REQUIRED fields for data transmission!")

        use_default = input("\nUse default fields (mph, rpm, horzBreak, vertBreak)? (y/n): ").strip().lower()

        if use_default in ['y', 'yes']:
            return self.default_fields.copy()

        fields = []
        print("\nEnter your custom field names:")
        print("IMPORTANT: Make sure to include 'mph' and 'rpm' fields!")

        while True:
            field_name = input(f"Field #{len(fields) + 1} (or 'done' to finish): ").strip()

            if field_name.lower() == 'done':
                if len(fields) == 0:
                    print("No fields entered. Using default fields.")
                    return self.default_fields.copy()

                # Check if required fields are present
                field_names_lower = [f.lower() for f in fields]
                missing_required = [req for req in self.required_fields if req.lower() not in field_names_lower]

                if missing_required:
                    print(f"\nWARNING: Required fields missing: {missing_required}")
                    print("These fields are required for data transmission to server!")
                    continue_anyway = input("Continue anyway? (y/n): ").strip().lower()
                    if continue_anyway not in ['y', 'yes']:
                        continue

                break

            if field_name == '':
                continue

            if field_name in fields:
                print(f"Field '{field_name}' already exists. Please enter a different name.")
                continue

            # Sanitize field name
            sanitized_name = re.sub(r'[^a-zA-Z0-9_]', '_', field_name)
            if sanitized_name != field_name:
                print(f"Field name sanitized: '{field_name}' -> '{sanitized_name}'")
                field_name = sanitized_name

            fields.append(field_name)
            print(f"Added field: {field_name}")

        return fields

    def setup_rois_interactive(self) -> bool:
        """Interactive ROI setup at startup"""
        if not self.initialize_video():
            return False

        field_names = self.get_user_fields()
        logger.info(f"Setting up ROIs for fields: {field_names}")

        print("\n" + "="*60)
        print("ROI SETUP MODE")
        print("="*60)
        print("Instructions:")
        print("1. You'll see a live video feed")
        print("2. Click and drag to create a box around each data field")
        print("3. Release the mouse to confirm the selection")
        print("4. Press 's' to skip a field if not visible")
        print("5. Press 'r' to redo the current field")
        print("6. Press 'q' to quit setup (will use only configured ROIs)")
        print("="*60)

        # ROI selection variables
        selecting = False
        roi_start = None
        current_roi = None
        current_field_index = 0
        temp_roi_coords = {}

        def mouse_callback(event, x, y, flags, param):
            nonlocal selecting, roi_start, current_roi, current_field_index

            if event == cv2.EVENT_LBUTTONDOWN:
                selecting = True
                roi_start = (x, y)
                current_roi = None
            elif event == cv2.EVENT_MOUSEMOVE and selecting:
                if roi_start:
                    x1, y1 = roi_start
                    w = abs(x - x1)
                    h = abs(y - y1)
                    x_final = min(x1, x)
                    y_final = min(y1, y)
                    current_roi = (x_final, y_final, w, h)
            elif event == cv2.EVENT_LBUTTONUP:
                selecting = False
                if current_roi and current_field_index < len(field_names):
                    x, y, w, h = current_roi
                    if w > 10 and h > 10:
                        field_name = field_names[current_field_index]
                        temp_roi_coords[field_name] = current_roi
                        logger.info(f"ROI set for '{field_name}': {current_roi}")
                        print(f"\n✓ ROI configured for '{field_name}': {current_roi}")
                        current_field_index += 1
                        current_roi = None
                    else:
                        print(f"\n✗ ROI too small ({w}x{h}). Minimum size is 10x10 pixels.")
                        current_roi = None

        cv2.namedWindow('ROI Setup - Live Feed', cv2.WINDOW_NORMAL)
        cv2.resizeWindow('ROI Setup - Live Feed', 1200, 800)
        cv2.setMouseCallback('ROI Setup - Live Feed', mouse_callback)

        while current_field_index < len(field_names):
            if self.browser_capture:
                frame = self.capture_browser_frame()
                if frame is None:
                    time.sleep(0.05)
                    continue
            else:
                ret, frame = self.cap.read()
                if not ret:
                    print("Failed to capture frame. Exiting setup.")
                    break

            display_frame = frame.copy()

            # Draw existing ROIs
            for i, field_name in enumerate(field_names[:current_field_index]):
                if field_name in temp_roi_coords:
                    x, y, w, h = temp_roi_coords[field_name]
                    cv2.rectangle(display_frame, (x, y), (x+w, y+h), (0, 255, 0), 2)
                    cv2.putText(display_frame, field_name, (x, y-10),
                               cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)

            # Draw current ROI being selected
            if current_roi:
                x, y, w, h = current_roi
                cv2.rectangle(display_frame, (x, y), (x+w, y+h), (0, 0, 255), 2)
                cv2.putText(display_frame, "Current Selection", (x, y-10),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)

            # Draw instructions
            current_field = field_names[current_field_index]
            instruction_text = f"Select ROI for: '{current_field}' ({current_field_index+1}/{len(field_names)})"

            cv2.rectangle(display_frame, (10, 10), (800, 60), (0, 0, 0), -1)
            cv2.putText(display_frame, instruction_text, (15, 35),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
            cv2.putText(display_frame, "Controls: s=skip, r=redo, q=quit", (15, display_frame.shape[0] - 20),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)

            cv2.imshow('ROI Setup - Live Feed', display_frame)

            key = cv2.waitKey(1) & 0xFF
            if key == ord('q'):
                print("\nQuitting setup...")
                break
            elif key == ord('s'):
                print(f"\n⏭ Skipping field '{current_field}'")
                current_field_index += 1
            elif key == ord('r') and current_field_index > 0:
                current_field_index -= 1
                skipped_field = field_names[current_field_index]
                if skipped_field in temp_roi_coords:
                    del temp_roi_coords[skipped_field]
                print(f"\n🔄 Redoing field '{skipped_field}'")
                current_roi = None

        cv2.destroyAllWindows()

        self.roi_coords = temp_roi_coords

        print(f"\n" + "="*60)
        print("ROI SETUP COMPLETED")
        print("="*60)
        print(f"Successfully configured {len(self.roi_coords)} ROI(s):")
        for field_name, coords in self.roi_coords.items():
            print(f"  {field_name}: {coords}")

        if len(self.roi_coords) == 0:
            print("No ROIs configured. Cannot proceed with OCR extraction.")
            return False

        # Ask if user wants to save this configuration
        save_config = input(f"\nSave this ROI configuration to file? (y/n): ").strip().lower()
        if save_config in ['y', 'yes']:
            self.save_roi_config()

        return True

    def save_roi_config(self, filename: str = "roi_config.json"):
        """Save ROI configuration to a JSON file"""
        try:
            config_data = {
                'roi_coords': self.roi_coords,
                'video_source': str(self.video_source),
                'browser_capture': self.browser_capture,
                'window_title': self.window_title,
                'created_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                'preprocessing_enabled': self.preprocessing_enabled,
                'blur_enabled': self.blur_enabled,
                'threshold_enabled': self.threshold_enabled,
                'morphology_enabled': self.morphology_enabled,
                'resize_enabled': self.resize_enabled,
            }

            with open(filename, 'w') as f:
                json.dump(config_data, f, indent=2)

            print(f"✓ ROI configuration saved to: {filename}")

        except Exception as e:
            print(f"✗ Failed to save ROI configuration: {e}")

    def load_roi_config(self, filename: str = "roi_config.json") -> bool:
        """Load ROI configuration from a JSON file"""
        try:
            if not os.path.exists(filename):
                return False

            with open(filename, 'r') as f:
                config_data = json.load(f)

            self.roi_coords = config_data.get('roi_coords', {})
            print(f"✓ ROI configuration loaded from: {filename}")
            print(f"Loaded {len(self.roi_coords)} ROI(s): {list(self.roi_coords.keys())}")
            self.preprocessing_enabled = config_data.get('preprocessing_enabled', True)
            self.blur_enabled = config_data.get('blur_enabled', True)
            self.threshold_enabled = config_data.get('threshold_enabled', True)
            self.morphology_enabled = config_data.get('morphology_enabled', True)
            self.resize_enabled = config_data.get('resize_enabled', True)

            print(f"Loaded preprocessing settings:")
            print(f"  Overall: {'Enabled' if self.preprocessing_enabled else 'Disabled'}")
            print(f"  Blur: {'Enabled' if self.blur_enabled else 'Disabled'}")
            print(f"  Threshold: {'Enabled' if self.threshold_enabled else 'Disabled'}")
            print(f"  Morphology: {'Enabled' if self.morphology_enabled else 'Disabled'}")
            print(f"  Resize: {'Enabled' if self.resize_enabled else 'Disabled'}")

            return True

        except Exception as e:
            print(f"✗ Failed to load ROI configuration: {e}")
            return False

    def preprocess_roi(self, roi_image: np.ndarray) -> np.ndarray:
        """Configurable preprocessing for ROI image"""
        if not self.preprocessing_enabled:
            # print("   🔧 PREPROCESSING: Disabled - using raw image") # Too verbose for loop
            return roi_image

        # Convert to grayscale
        if len(roi_image.shape) == 3:
            processed = cv2.cvtColor(roi_image, cv2.COLOR_BGR2GRAY)
        else:
            processed = roi_image.copy()

        # Apply Gaussian blur if enabled
        if self.blur_enabled:
            processed = cv2.GaussianBlur(processed, (3, 3), 0)

        # Apply threshold if enabled
        if self.threshold_enabled:
            _, processed = cv2.threshold(processed, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

        # Apply morphology if enabled
        if self.morphology_enabled:
            kernel = np.ones((1, 1), np.uint8)
            processed = cv2.morphologyEx(processed, cv2.MORPH_CLOSE, kernel)

        # Apply resize if enabled
        if self.resize_enabled:
            height, width = processed.shape
            scale_factor = 3
            processed = cv2.resize(processed, (width * scale_factor, height * scale_factor),
                                 interpolation=cv2.INTER_LINEAR)

        return processed

    def configure_preprocessing(self):
        """Interactive configuration of preprocessing options"""
        print("\n" + "="*60)
        print("PREPROCESSING CONFIGURATION")
        print("="*60)
        print("Configure which preprocessing steps to apply to ROI images before OCR:")
        print("1. Gaussian Blur - Reduces noise")
        print("2. Threshold - Creates binary image")
        print("3. Morphology - Cleans up text")
        print("4. Resize - Enlarges image for better OCR")
        print("="*60)

        enable_all = input("Enable all preprocessing? (y/n): ").strip().lower()
        if enable_all in ['y', 'yes']:
            self.preprocessing_enabled = True
            self.blur_enabled = True
            self.threshold_enabled = True
            self.morphology_enabled = True
            self.resize_enabled = True
            print("✓ All preprocessing enabled")
            return

        disable_all = input("Disable all preprocessing? (y/n): ").strip().lower()
        if disable_all in ['y', 'yes']:
            self.preprocessing_enabled = False
            self.blur_enabled = False
            self.threshold_enabled = False
            self.morphology_enabled = False
            self.resize_enabled = False
            print("✓ All preprocessing disabled")
            return

        # Individual configuration
        print("\nConfigure individual preprocessing steps:")

        self.blur_enabled = input("Enable Gaussian Blur? (y/n): ").strip().lower() in ['y', 'yes']
        self.threshold_enabled = input("Enable Threshold (binary conversion)? (y/n): ").strip().lower() in ['y', 'yes']
        self.morphology_enabled = input("Enable Morphology (text cleanup)? (y/n): ").strip().lower() in ['y', 'yes']
        self.resize_enabled = input("Enable Resize (image enlargement)? (y/n): ").strip().lower() in ['y', 'yes']

        # Set overall preprocessing flag
        self.preprocessing_enabled = any([self.blur_enabled, self.threshold_enabled,
                                        self.morphology_enabled, self.resize_enabled])

        print(f"\nPreprocessing configuration:")
        print(f"  Overall: {'Enabled' if self.preprocessing_enabled else 'Disabled'}")
        print(f"  Blur: {'Enabled' if self.blur_enabled else 'Disabled'}")
        print(f"  Threshold: {'Enabled' if self.threshold_enabled else 'Disabled'}")
        print(f"  Morphology: {'Enabled' if self.morphology_enabled else 'Disabled'}")
        print(f"  Resize: {'Enabled' if self.resize_enabled else 'Disabled'}")

    def check_frame_stability(self, current_frame: np.ndarray) -> bool:
        """Check if frames are stable enough for OCR processing"""
        # Convert to grayscale and downsample for comparison
        current_gray = cv2.cvtColor(current_frame, cv2.COLOR_BGR2GRAY)
        current_small = cv2.resize(current_gray, (current_gray.shape[1]//4, current_gray.shape[0]//4))

        # Add to stabilization buffer
        self.stabilization_frames_buffer.append(current_small.copy())

        # Need at least 2 frames to compare stability
        if len(self.stabilization_frames_buffer) < 2:
            return False

        # Check stability between recent frames
        recent_frames = list(self.stabilization_frames_buffer)
        stability_scores = []

        for i in range(1, len(recent_frames)):
            frame_diff = cv2.absdiff(recent_frames[i-1], recent_frames[i])
            stability_score = np.sum(frame_diff > 20) / frame_diff.size
            stability_scores.append(stability_score)

        max_instability = max(stability_scores) if stability_scores else 1.0
        is_stable = max_instability < self.stability_threshold

        # if is_stable:
        #     print(f"🔒 FRAME STABLE: Max instability {max_instability:.4f} < {self.stability_threshold}")
        # else:
        #     print(f"🔄 FRAME UNSTABLE: Max instability {max_instability:.4f} > {self.stability_threshold}")

        return is_stable

    def detect_significant_change(self, current_frame: np.ndarray) -> bool:
        """Enhanced change detection with frame stabilization logic"""
        if self.previous_frame is None:
            self.previous_frame = current_frame.copy()
            # print(f"🔍 CHANGE DETECTION: First frame captured - initializing comparison baseline")
            return True

        # Convert frames to grayscale for comparison (downsample for speed)
        current_gray = cv2.cvtColor(current_frame, cv2.COLOR_BGR2GRAY)
        previous_gray = cv2.cvtColor(self.previous_frame, cv2.COLOR_BGR2GRAY)

        # Downsample for faster comparison
        current_small = cv2.resize(current_gray, (current_gray.shape[1]//4, current_gray.shape[0]//4))
        previous_small = cv2.resize(previous_gray, (previous_gray.shape[1]//4, previous_gray.shape[0]//4))

        # Add current frame to buffer
        self.frame_buffer.append(current_small.copy())

        # Calculate frame difference
        frame_diff = cv2.absdiff(current_small, previous_small)
        frame_change_percentage = np.sum(frame_diff > 30) / frame_diff.size

        # Check if change is significant
        if frame_change_percentage > self.min_change_threshold:
            roi_changes = []
            for field, (x, y, w, h) in self.roi_coords.items():
                x_small, y_small, w_small, h_small = x//4, y//4, w//4, h//4
                frame_height, frame_width = current_small.shape
                x_small = max(0, min(x_small, frame_width - 1))
                y_small = max(0, min(y_small, frame_height - 1))
                w_small = min(w_small, frame_width - x_small)
                h_small = min(h_small, frame_height - y_small)

                if w_small > 0 and h_small > 0:
                    current_roi = current_small[y_small:y_small+h_small, x_small:x_small+w_small]
                    previous_roi = previous_small[y_small:y_small+h_small, x_small:x_small+w_small]
                    roi_diff = cv2.absdiff(current_roi, previous_roi)
                    roi_change_percentage = np.sum(roi_diff > 20) / roi_diff.size if roi_diff.size > 0 else 0
                    roi_changes.append(roi_change_percentage)

            max_roi_change = max(roi_changes) if roi_changes else 0

            if max_roi_change > self.roi_change_threshold:
                self.change_detection_count += 1
                self.last_change_detection_time = time.time()
                self.waiting_for_stabilization = True
                self.previous_frame = current_frame.copy()
                return True

        return False

    def should_process_frame_now(self, current_frame: np.ndarray) -> bool:
        """Determine if frame should be processed now with stabilization logic"""
        current_time = time.time()

        if self.force_process_next:
            print(f"🚀 INSTANT PROCESSING: Hotkey override - processing immediately!")
            self.force_process_next = False
            self.waiting_for_stabilization = False
            return True

        if not self.waiting_for_stabilization:
            return False

        time_since_change = current_time - self.last_change_detection_time
        if time_since_change < self.frame_stabilization_delay:
            return False

        if self.check_frame_stability(current_frame):
            self.waiting_for_stabilization = False
            return True
        else:
            return False

    def extract_number_from_roi(self, roi_image: np.ndarray, field_name: str = "") -> Optional[float]:
        """Optimized number extraction from ROI with enhanced logging"""
        if roi_image.shape[0] < 10 or roi_image.shape[1] < 10:
            return None

        processed = self.preprocess_roi(roi_image)
        try:
            text = pytesseract.image_to_string(processed, config=self.ocr_config).strip()
            numbers = self.number_pattern.findall(text)
            if numbers:
                return float(numbers[0])
            else:
                return None
        except Exception:
            return None

    def draw_persistent_rois(self, frame: np.ndarray) -> np.ndarray:
        """Draw ROI boxes that persist on every frame"""
        display_frame = frame.copy()

        for field, (x, y, w, h) in self.roi_coords.items():
            frame_height, frame_width = frame.shape[:2]
            x, y = max(0, min(x, frame_width - 1)), max(0, min(y, frame_height - 1))
            w, h = min(w, frame_width - x), min(h, frame_height - y)
            if w <= 0 or h <= 0: continue

            is_required = field.lower() in [req.lower() for req in self.required_fields]
            color = (0, 255, 255) if is_required else (255, 0, 255)
            cv2.rectangle(display_frame, (x, y), (x+w, y+h), color, 2)
            label_y = y - 10 if y > 20 else y + h + 20
            (tw, th), _ = cv2.getTextSize(field, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
            cv2.rectangle(display_frame, (x, label_y - th - 5), (x + tw, label_y + 5), (0, 0, 0), -1)
            cv2.putText(display_frame, field, (x, label_y), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)

        return display_frame

    def extract_data_from_frame(self, frame: np.ndarray) -> Dict[str, Optional[float]]:
        """Extract all numbers from a frame using configured ROIs"""
        extracted_data = {}
        for field, (x, y, w, h) in self.roi_coords.items():
            frame_height, frame_width = frame.shape[:2]
            x, y = max(0, min(x, frame_width - 1)), max(0, min(y, frame_height - 1))
            w, h = min(w, frame_width - x), min(h, frame_height - y)
            if w <= 0 or h <= 0:
                extracted_data[field] = None
                continue
            roi = frame[y:y+h, x:x+w]
            extracted_data[field] = self.extract_number_from_roi(roi, field)
        return extracted_data

    def validate_required_fields(self, data: Dict[str, Optional[float]]) -> bool:
        """Check if all required fields (mph and rpm) are present and valid"""
        for required_field in self.required_fields:
            found = any(field_name.lower() == required_field.lower() and value is not None
                        for field_name, value in data.items())
            if not found:
                return False
        return True

    def calculate_fps(self):
        """Calculate and update FPS counter"""
        self.fps_counter += 1
        current_time = time.time()

        if current_time - self.fps_timer >= 1.0:  # Update every second
            self.current_fps = self.fps_counter / (current_time - self.fps_timer)
            self.fps_counter = 0
            self.fps_timer = current_time

    def run(self):
        """Enhanced main processing loop with frame stabilization and instant processing hotkey"""
        if len(self.roi_coords) == 0:
            logger.error("No ROIs configured. Cannot run OCR extraction.")
            return

        self.running = True
        self.start_data_sender_thread()
        logger.info("Starting optimized video processing with frame stabilization...")
        
        # Performance tracking and state variables
        last_ocr_data = {}
        last_capture_time = 0
        # Fix: Calculate capture interval properly and ensure it's not zero
        capture_interval = 1.0 / self.capture_fps_limit if self.capture_fps_limit > 0 else 0.0
        current_frame = None
        
        # Debug frame rate limiting
        capture_count = 0
        capture_start_time = time.time()

        print(f"\n🎬 STARTING LIVE OCR PROCESSING (WITH FRAME STABILIZATION)")
        if self.browser_capture:
            print(f"   Capture Rate Limit: {self.capture_fps_limit} FPS (interval: {capture_interval:.4f}s)")
        print(f"   Configured ROIs: {list(self.roi_coords.keys())}")
        print("=" * 60)
        print("🔥 HOTKEYS: 'p' = INSTANT PROCESS, 'q' = QUIT")
        print("=" * 60)
        
        try:
            while self.running:
                loop_start_time = time.time()
                
                # --- FIXED: Frame rate limiting logic ---
                should_capture = False
                if self.browser_capture and self.capture_fps_limit > 0:
                    # For browser capture, enforce rate limiting
                    time_since_last_capture = loop_start_time - last_capture_time
                    if time_since_last_capture >= capture_interval:
                        should_capture = True
                        last_capture_time = loop_start_time
                else:
                    # For regular video capture, always try to capture
                    should_capture = True
                
                # Capture frame only when allowed by rate limiter
                if should_capture:
                    newly_captured_frame = None
                    if self.browser_capture:
                        newly_captured_frame = self.capture_browser_frame()
                        if newly_captured_frame is not None:
                            capture_count += 1
                            # Debug: Print actual capture rate every 5 seconds
                            if capture_count % (self.capture_fps_limit * 5) == 0:
                                elapsed = time.time() - capture_start_time
                                actual_fps = capture_count / elapsed if elapsed > 0 else 0
                                print(f"📊 CAPTURE STATS: Target {self.capture_fps_limit} FPS | Actual {actual_fps:.2f} FPS")
                    else:
                        ret, newly_captured_frame = self.cap.read() if self.cap else (False, None)
                        if not ret:
                            newly_captured_frame = None
                    
                    # Update current frame only if we got a new one
                    if newly_captured_frame is not None:
                        current_frame = newly_captured_frame

                # If we have no frame yet, wait and continue
                if current_frame is None:
                    time.sleep(0.01)
                    continue
                
                # Use the latest valid frame for all drawing and processing
                frame = current_frame
                
                self.frame_count += 1
                self.calculate_fps()
                
                # Always draw persistent ROI boxes
                display_frame = self.draw_persistent_rois(frame)
                
                # Add FPS counter and server stats to display
                fps_text = f"Display FPS: {self.current_fps:.1f}"
                if self.browser_capture:
                    capture_fps_text = f"Capture: {self.capture_fps_limit} FPS limit"
                    cv2.putText(display_frame, capture_fps_text, (display_frame.shape[1] - 200, 50), 
                            cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 200, 255), 1)
                
                server_stats = f"Sent: {self.send_success_count} | Failed: {self.send_fail_count} | Q: {self.data_queue.qsize()}"
                stabilization_status = f"Status: {'STABILIZING' if self.waiting_for_stabilization else 'MONITORING'}"
                
                cv2.putText(display_frame, fps_text, (display_frame.shape[1] - 150, 30), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 2)
                cv2.putText(display_frame, server_stats, (10, 30), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 0), 1)
                cv2.putText(display_frame, stabilization_status, (10, 50), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 255) if self.waiting_for_stabilization else (0, 255, 0), 1)
                
                # Check for hotkeys
                key = cv2.waitKey(1) & 0xFF
                if key == ord('q'):
                    break
                elif key == ord('p'):
                    print(f"\n🚀 HOTKEY: 'p' pressed - forcing instant processing!")
                    self.force_process_next = True
                
                # Enhanced processing logic with stabilization
                should_process = False
                if self.frame_count % self.frame_skip == 0 and time.time() - self.last_ocr_time >= self.ocr_interval:
                    change_detected = self.detect_significant_change(frame)
                    
                    if change_detected or self.waiting_for_stabilization:
                        should_process = self.should_process_frame_now(frame)
                
                if should_process:
                    extracted_data = self.extract_data_from_frame(frame)
                    
                    if extracted_data != last_ocr_data:
                        last_ocr_data = extracted_data.copy()
                        if self.validate_required_fields(extracted_data):
                            try:
                                self.data_queue.put_nowait(extracted_data.copy())
                            except:
                                print(f"⚠️  QUEUE FULL: Dropping data")
                    self.last_ocr_time = time.time()
                
                # Add current data values to display
                y_offset = 90
                for field, value in last_ocr_data.items():
                    value_text = f"{field}: {value if value is not None else 'N/A'}"
                    is_required = field.lower() in [req.lower() for req in self.required_fields]
                    cv2.putText(display_frame, value_text, (10, y_offset), 
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255) if is_required else (255, 0, 255), 1)
                    y_offset += 20
                
                cv2.putText(display_frame, "Hotkeys: 'p'=instant, 'q'=quit", (10, display_frame.shape[0] - 10), 
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
                cv2.imshow('Live OCR Feed - Frame Stabilized', display_frame)
                
                # Add small sleep to prevent CPU spinning when rate limiting
                if self.browser_capture and not should_capture:
                    sleep_time = max(0.001, (capture_interval - (time.time() - loop_start_time)) * 0.5)
                    time.sleep(sleep_time)
                    
        except KeyboardInterrupt:
            logger.info("Interrupted by user")
        except Exception as e:
            logger.error(f"Error in main loop: {e}")
        finally:
            self.cleanup()
            
    def cleanup(self):
        """Clean up resources"""
        print("🧹 CLEANUP: Shutting down...")
        self.running = False
        if self.sender_thread and self.sender_thread.is_alive():
            self.sender_thread.join(timeout=2.0)
        if self.executor:
            self.executor.shutdown(wait=False)
        if self.cap:
            self.cap.release()
        cv2.destroyAllWindows()
        logger.info(f"FINAL STATS: Success={self.send_success_count}, Fails={self.send_fail_count}")

def main():
    try:
        pytesseract.get_tesseract_version()
    except Exception as e:
        logger.error(f"Tesseract not found or failed to initialize: {e}")
        return

    parser = argparse.ArgumentParser(description='Enhanced Video OCR Data Extractor with Frame Stabilization')
    parser.add_argument('--video-source', default=0, help='Video source (0 for webcam, URL, or file path)')
    parser.add_argument('--server-url', default='http://localhost:3000/api/ocr_data', help='Server endpoint URL')
    parser.add_argument('--load-config', type=str, default='roi_config.json', help='Load ROI configuration from file')
    parser.add_argument('--skip-setup', action='store_true', help='Skip interactive ROI setup and use loaded config')
    parser.add_argument('--browser-capture', action='store_true', help='Enable browser tab capture mode')
    parser.add_argument('--window-title', type=str, help='Partial window title to capture (required for browser capture)')
    # ... (the rest of the main function remains the same) ...
    parser.add_argument('--stabilization-delay', type=float, default=0.15, help='Delay in seconds to wait after change detection (default: 0.15)')
    parser.add_argument('--stability-threshold', type=float, default=0.005, help='Maximum allowed frame change for stability (default: 0.005)')
    parser.add_argument('--no-preprocessing', action='store_true', help='Disable all image preprocessing')
    parser.add_argument('--no-blur', action='store_true', help='Disable Gaussian blur preprocessing')
    parser.add_argument('--no-threshold', action='store_true', help='Disable threshold preprocessing')
    parser.add_argument('--no-morphology', action='store_true', help='Disable morphology preprocessing')
    parser.add_argument('--no-resize', action='store_true', help='Disable resize preprocessing')
    args = parser.parse_args()

    if args.browser_capture and not args.window_title:
        logger.error("--window-title is required when using --browser-capture")
        return

    video_source = args.video_source
    if isinstance(video_source, str) and video_source.isdigit():
        video_source = int(video_source)

    extractor = VideoOCRExtractor(
        video_source=video_source,
        server_url=args.server_url,
        browser_capture=args.browser_capture,
        window_title=args.window_title
    )

    # Apply command-line settings
    extractor.frame_stabilization_delay = args.stabilization_delay
    extractor.stability_threshold = args.stability_threshold
    if args.no_preprocessing: extractor.preprocessing_enabled = False
    if args.no_blur: extractor.blur_enabled = False
    if args.no_threshold: extractor.threshold_enabled = False
    if args.no_morphology: extractor.morphology_enabled = False
    if args.no_resize: extractor.resize_enabled = False
    extractor.preprocessing_enabled = any([extractor.blur_enabled, extractor.threshold_enabled, extractor.morphology_enabled, extractor.resize_enabled]) and not args.no_preprocessing

    config_loaded = False
    if os.path.exists(args.load_config):
        use_existing = 'y' if args.skip_setup else input(f"Load existing config '{args.load_config}'? (y/n): ").strip().lower()
        if use_existing in ['y', 'yes']:
            config_loaded = extractor.load_roi_config(args.load_config)

    if not config_loaded and not args.skip_setup:
        extractor.configure_preprocessing()
        if not extractor.setup_rois_interactive():
            return
    elif not config_loaded and args.skip_setup:
         logger.error("Skip setup specified, but no valid config file found to load.")
         return

    configured_fields = [field.lower() for field in extractor.roi_coords.keys()]
    missing_required = [req for req in extractor.required_fields if req.lower() not in configured_fields]
    if missing_required:
        print(f"\nWARNING: Required fields not configured in ROIs: {missing_required}")

    print("\nStarting OCR extraction...")
    extractor.run()

if __name__ == "__main__":
    main()