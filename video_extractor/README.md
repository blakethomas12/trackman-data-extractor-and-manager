# Video OCR Data Extractor

This project is a high-performance, real-time Optical Character Recognition (OCR) tool designed to extract numerical data from live video streams, video files, or specific application windows. It features an advanced command-line interface for power users and a modern, user-friendly GUI for easy setup and operation. The extracted data is sent to a specified web server, making it an ideal companion for the Baseball Pitch Tagging system.

## Features

* **Dual-Mode Operation:**
    * **Modern GUI (`ocr_gui.py`):** A full-featured graphical interface for easy configuration, live video preview, interactive ROI setup, and real-time status monitoring.
    * **Command-Line Script (`dataExtractor.py`):** A powerful, scriptable interface for automated or headless operation.
* **Flexible Video Sources:** Capture from webcams, video files, or network streams.
* **Background Window Capture:** (Windows Only) Capture a specific application or browser window even if it's not in the foreground.
* **Intelligent Frame Processing:**
    * **Frame Stabilization:** Waits for the image to be stable before performing OCR to dramatically improve accuracy.
    * **Change Detection:** Only processes frames when significant changes are detected in the defined Regions of Interest (ROI).
* **Interactive ROI Setup:** Easily define the areas for data extraction by drawing boxes directly on the live video feed.
* **Configurable Preprocessing:** Fine-tune image processing steps (blur, threshold, resize) to optimize OCR accuracy for your specific video source.
* **Configuration Management:** Save and load ROI and preprocessing settings to a JSON file for quick setup in future sessions.
* **Non-Blocking Server Communication:** Sends extracted data to a web server in the background without slowing down video processing.

## File Structure

```
.
├── ocr_gui.py          # The main GUI application
├── dataExtractor.py    # The core OCR processing logic and command-line interface
├── requirements.txt    # A list of required Python packages
└── roi_config.json     # File where ROI and settings are saved (created automatically)
```

## Prerequisites

Before you begin, you must have the following installed on your system:

1.  **Python 3.7+:** Make sure Python is installed and accessible from your command line.
2.  **Google's Tesseract-OCR Engine:** This is a crucial non-Python dependency. `pytesseract` is just a wrapper for it.
    * **Windows:** Download and run the installer from the [Tesseract at UB Mannheim](https://github.com/UB-Mannheim/tesseract/wiki) page. During installation, make sure to note the installation path (e.g., `C:\Program Files\Tesseract-OCR`). You may need to add this path to your system's `PATH` environment variable or specify it directly in the scripts if you encounter issues.
    * **macOS:** Install using Homebrew:
        ```bash
        brew install tesseract
        ```
    * **Linux (Debian/Ubuntu):**
        ```bash
        sudo apt-get update
        sudo apt-get install tesseract-ocr
        ```

## Setup and Installation

1.  **Place Files:** Ensure `ocr_gui.py`, `dataExtractor.py`, and `requirements.txt` are in the same directory.
2.  **Create a Virtual Environment (Recommended):**
    ```bash
    python -m venv venv
    source venv/bin/activate  # On Windows, use `venv\Scripts\activate`
    ```
3.  **Install Python Dependencies:** Install all the required packages using pip and the `requirements.txt` file.
    ```bash
    pip install -r requirements.txt
    ```

## Running the Application

You can run this project in two ways: through the user-friendly GUI or the command-line script.

### 1. Using the GUI (Recommended)

The GUI provides an easy way to configure and run the extractor.

1.  **Start the GUI:**
    ```bash
    python ocr_gui.py
    ```
2.  **Configure Settings:**
    * Go to the **Settings** tab to configure your video source, server URL, and other options.
    * Save your settings.
3.  **Setup Regions of Interest (ROI):**
    * In the **Main Control** tab, click **Setup ROI**.
    * Enter the names for the data fields you want to capture (e.g., `mph, rpm`).
    * A video window will appear. Click and drag to draw boxes around the areas of the screen you want to read data from.
    * Follow the on-screen instructions to skip, redo, or finish the setup.
    * Save the ROI configuration when prompted.
4.  **Start OCR:**
    * Click the **Start OCR** button. The application will begin capturing the video feed, processing the data within your defined ROIs, and sending it to the server.

### 2. Using the Command-Line Script

The `dataExtractor.py` script can be run directly from the terminal, which is useful for automation.

1.  **First-time Setup:** You must run an initial setup to create the `roi_config.json` file.
    ```bash
    # Example for capturing a browser window
    python dataExtractor.py --browser-capture --window-title "YouTube"
    ```
    * This will launch an interactive ROI setup process in your terminal. Follow the prompts to define and save your ROIs.
2.  **Run with Saved Config:** Once `roi_config.json` exists, you can run the extractor non-interactively.
    ```bash
    # Use --skip-setup to run immediately with the saved config
    python dataExtractor.py --browser-capture --window-title "YouTube" --skip-setup
    ```

* For a full list of command-line options, run:
    ```bash
    python dataExtractor.py --help
    