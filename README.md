# QREW (QR Executor for Windows)

![QREW Icon](icon.png)

**The fastest way to scan QR codes on your Windows screen.**

QREW is a lightweight and powerful utility for Windows that lets you instantly scan any QR code visible on your screen. No need to reach for your phone anymore! Simply press a hotkey, and QREW will find the QR code, decode it, and let you act on its content, whether it's a website link, a Wi-Fi network, or plain text.

---

## ✨ Key Features

*   **Instant Screen Scanning:** Press `Ctrl+Q` anytime to scan your entire screen for QR codes.
*   **Multi-Monitor Support:** Seamlessly scans across all connected displays.
*   **Intelligent Content Handling:**
    *   **URLs:** Opens web links (`http`, `https`, `www`) and other URI schemes (`mailto`, `spotify`, etc.) in your default browser or app.
    *   **Wi-Fi Networks:** Connects to Wi-Fi networks directly with a single click.
    *   **Plain Text:** Displays short text directly and provides a toggleable, word-wrapped view for long text, ensuring it never overflows your screen.
*   **Lightweight & Efficient:** Runs quietly in the background with minimal system resource usage.

---

## 🚀 Installation

### For Users

1.  Go to the **Releases** page.
2.  Download the latest `QREW.exe` file.
3.  Run it! No installation required.

### For Developers

```bash
# 1. Clone the repository
git clone https://github.com/gomgom/QREW.git
cd QREW

# 2. Create a virtual environment (recommended)
python -m venv .venv
.\.venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run the application
python qrew.py
```

---

## 📖 How to Use

1.  Run `QREW.exe` or `python qrew.py`. The QREW icon will appear in your system tray.
2.  When you see a QR code on your screen, press **`Ctrl+Q`**.
3.  Alternatively, **single-click** the tray icon.
4.  The screen will dim, and QREW will highlight any found QR codes with clickable buttons.
5.  **Right-click** the tray icon for more options like disabling the hotkey or exiting the application.

---

## 🛠️ Build from Source

This project uses `PyInstaller` to create a single executable file.

1.  Ensure you have all dependencies installed from `requirements.txt`.
2.  Install PyInstaller: `pip install pyinstaller`.
3.  Run the build command using the provided spec file:
    ```bash
    pyinstaller qrew.spec
    ```
4.  The final `QREW.exe` will be located in the `dist` folder.

---

## 📄 License

This project is licensed under the MIT License. See the LICENSE file for details.