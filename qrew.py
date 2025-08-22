import sys
import webbrowser
import ctypes
import threading
import os
import numpy as np
import re
import subprocess
import uuid
from PIL import Image, ImageDraw, ImageFont, ImageEnhance, ImageTk
from pyzbar.pyzbar import decode
from pynput import keyboard
import tkinter as tk
from tkinter import messagebox
from tkinter import ttk
from pystray import MenuItem as item
import pystray

# 중복 실행 방지를 위한 Windows 라이브러리
try:
    import win32event
    import win32api
    import winerror
    import win32gui
    from win32con import (
        SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN,
        HKEY_CURRENT_USER, KEY_READ, WM_SETTINGCHANGE, GWL_WNDPROC
    )
except ImportError:
    print("FATAL ERROR: pywin32 라이브러리가 설치되지 않았습니다.")
    print("터미널에서 'pip install pywin32' 명령어를 실행해주세요.")
    sys.exit(1)


# --- 설정 ---
def resource_path(relative_path):
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)


HOTKEY_COMBINATION = {keyboard.Key.ctrl_l, keyboard.KeyCode.from_char('q')}


class QRCodeScannerApp:
    def __init__(self, main_root):
        self.main_root = main_root
        self.current_keys = set()
        self.overlay_window = None
        self.screenshot = None
        self.scanner_active = False
        self.hotkey_enabled = True
        self.listener = None
        self.icon = None
        self.qr_images = []
        self.last_known_theme_is_light = None  # [추가] 마지막으로 확인된 테마 상태 저장
        self.app_icon_image = self.load_app_icon()
        self.click_timer = None  # [추가] 싱글/더블 클릭 구분을 위한 타이머
        self.about_window_instance = None  # [추가] 정보 창 인스턴스 추적

    def load_app_icon(self):
        try:
            return ImageTk.PhotoImage(Image.open(resource_path("icon.png")))
        except FileNotFoundError:
            print("'icon.png' 파일을 찾을 수 없어 창 아이콘을 설정하지 않습니다.")
            return None

    def set_icon(self, icon):
        self.icon = icon

    def shutdown_app(self):
        print("\n프로그램을 종료합니다.")
        if self.listener and self.listener.is_alive():
            self.listener.stop()
        if self.icon:
            self.icon.stop()
        self.main_root.destroy()
        os._exit(0)

    def on_press(self, key):
        if not self.hotkey_enabled:
            return
        if key == keyboard.KeyCode.from_char('\x11'):
            self.activate_scanner_from_thread()
            return
        if key in HOTKEY_COMBINATION:
            self.current_keys.add(key)
            if all(k in self.current_keys for k in HOTKEY_COMBINATION):
                self.activate_scanner_from_thread()

    def on_release(self, key):
        try:
            self.current_keys.remove(key)
        except KeyError:
            pass

    def start_listener(self):
        print("QREW가 실행 중입니다... (단축키: Ctrl + Q)")
        print("프로그램을 종료하려면 트레이 아이콘 메뉴를 이용하세요.")
        with keyboard.Listener(on_press=self.on_press, on_release=self.on_release) as listener:
            self.listener = listener
            listener.join()

    def activate_scanner_from_thread(self):
        if not self.scanner_active:
            self.scanner_active = True
            print("단축키 감지! 스캐너를 활성화합니다.")
            self.main_root.after(0, self.activate_scanner_main)

    def activate_scanner_main(self):
        if self.overlay_window and self.overlay_window.winfo_exists():
            return
        self.capture_screen()
        self.create_overlay_window()
        self.scan_for_qrcodes()

    def capture_screen(self):
        try:
            from PIL import ImageGrab
            self.screenshot = ImageGrab.grab(all_screens=True)
        except Exception as e:
            print(f"화면 캡처 오류: {e}")
            self.screenshot = None

    def create_overlay_window(self):
        if not self.screenshot:
            self.scanner_active = False
            return
        self.overlay_window = tk.Toplevel(self.main_root)
        self.overlay_window.title("QREW")
        if self.app_icon_image:
            self.overlay_window.iconphoto(False, self.app_icon_image)
        self.overlay_window.overrideredirect(True)
        self.overlay_window.attributes('-topmost', True)
        v_left = win32api.GetSystemMetrics(SM_XVIRTUALSCREEN)
        v_top = win32api.GetSystemMetrics(SM_YVIRTUALSCREEN)
        v_width = win32api.GetSystemMetrics(SM_CXVIRTUALSCREEN)
        v_height = win32api.GetSystemMetrics(SM_CYVIRTUALSCREEN)
        self.overlay_window.geometry(f"{v_width}x{v_height}+{v_left}+{v_top}")
        self.overlay_window.bind('<Escape>', self.close_window)
        self.canvas = tk.Canvas(self.overlay_window, width=v_width, height=v_height, highlightthickness=0)
        self.canvas.pack()
        enhancer = ImageEnhance.Brightness(self.screenshot)
        dark_image = enhancer.enhance(0.5)
        self.tk_image = ImageTk.PhotoImage(dark_image)
        self.canvas.create_image(0, 0, anchor=tk.NW, image=self.tk_image)
        self.overlay_window.focus_force()

    def get_monitors_info(self):
        monitors = []
        try:
            for monitor_info in win32api.EnumDisplayMonitors():
                monitors.append(monitor_info[2])
        except Exception as e:
            print(f"모니터 정보 조회 중 오류 발생: {e}")
            try:
                primary_width = win32api.GetSystemMetrics(0)
                primary_height = win32api.GetSystemMetrics(1)
                monitors.append((0, 0, primary_width, primary_height))
            except Exception as e2:
                print(f"주 모니터 정보 조회 실패: {e2}")
        return monitors

    def scan_for_qrcodes(self):
        if not self.screenshot or not self.overlay_window: return

        # [개선] QR코드 정보, 좌표, 모니터 정보를 함께 저장할 리스트
        self.qr_images = []
        all_results = []

        v_left = win32api.GetSystemMetrics(SM_XVIRTUALSCREEN)
        v_top = win32api.GetSystemMetrics(SM_YVIRTUALSCREEN)

        monitors = self.get_monitors_info()
        print(f"탐지 대상 모니터 {len(monitors)}개를 찾았습니다: {monitors}")

        for i, monitor_rect in enumerate(monitors):
            mon_left, mon_top, mon_right, mon_bottom = monitor_rect
            print(f"모니터 #{i+1} (영역: {monitor_rect}) 스캔 중...")
            crop_box = (mon_left - v_left, mon_top - v_top, mon_right - v_left, mon_bottom - v_top)
            monitor_screenshot = self.screenshot.crop(crop_box)

            try:
                decoded_objects = decode(monitor_screenshot)
                if decoded_objects:
                    print(f"  -> pyzbar가 {len(decoded_objects)}개의 QR 코드를 찾았습니다.")
                    for obj in decoded_objects:
                        url = obj.data.decode('utf-8')
                        points = np.array([(p.x, p.y) for p in obj.polygon], dtype=np.float32)
                        points[:, 0] += crop_box[0]
                        points[:, 1] += crop_box[1]
                        all_results.append({
                            'url': url,
                            'points': points,
                            'monitor_rect': monitor_rect
                        })
            except Exception as e:
                print(f"  -> 모니터 #{i+1} 스캔 중 오류 발생: {e}")

        if not all_results:
            print("모든 모니터에서 QR 코드를 찾지 못했습니다.")
            primary_screen_width = win32api.GetSystemMetrics(0)
            center_x = -v_left + (primary_screen_width / 2)
            self.canvas.create_text(
                center_x, 50,
                text="QR 코드를 찾지 못했습니다. Esc를 눌러 종료하세요.",
                fill="white", font=("Arial", 16, "bold"), anchor="center")
            return

        print(f"총 {len(all_results)}개의 QR 코드를 찾았습니다.")
        for result in all_results:
            url = result['url']
            points_array = result['points']
            monitor_rect = result['monitor_rect']

            points_array = points_array.astype(int)
            left = np.min(points_array[:, 0])
            top = np.min(points_array[:, 1])
            right = np.max(points_array[:, 0])
            bottom = np.max(points_array[:, 1])
            
            qr_original_crop = self.screenshot.crop((left, top, right, bottom))
            tk_qr_image = ImageTk.PhotoImage(qr_original_crop)
            self.canvas.create_image(left, top, anchor=tk.NW, image=tk_qr_image)
            self.qr_images.append(tk_qr_image)

            # 버튼의 중앙 X, Y 좌표를 먼저 계산
            btn_x, btn_y = left + (right - left) / 2, top - 20

            # --- [개선] QR 코드 내용에 따라 버튼 동작 분기 ---
            # www, mailto 및 다른 URI 스킴도 링크로 인식하도록 확장
            link_prefixes = ('http://', 'https://', 'www.', 'mailto:', 'file:///', 'tel:', 'sms:', 'spotify:', 'steam://', 'WIFI:')
            is_link = url.startswith(link_prefixes)

            if is_link:
                # 1. 내용이 URL일 경우: 기존과 동일하게 링크 열기 버튼 생성
                display_text = url if len(url) <= 60 else url[:57] + '...'
                button = tk.Button(
                    self.overlay_window, text=display_text, bg="#3b82f6", fg="white",
                    font=("Arial", 10, "bold"), cursor="hand2", relief="flat",
                    padx=10, pady=5, command=lambda u=url: self.open_link_and_close(u))
            elif url.startswith('WIFI:'):
                # 1b. 내용이 Wi-Fi 정보일 경우: Wi-Fi 연결 버튼 생성
                wifi_ssid = re.search(r'S:([^;]+)', url)
                display_text = f"Wi-Fi 연결: {wifi_ssid.group(1) if wifi_ssid else '알 수 없음'}"
                button = tk.Button(
                    self.overlay_window, text=display_text, bg="#16a34a", fg="white", # 초록색 버튼
                    font=("Arial", 10, "bold"), cursor="hand2", relief="flat",
                    padx=10, pady=5, command=lambda u=url: self._handle_wifi_connect(u))
            else:
                # 2. 내용이 일반 텍스트일 경우
                if len(url) <= 50:
                    # 2a. 50자 이하: 클릭 안 되는 비활성화 버튼 생성
                    button = tk.Button(
                        self.overlay_window, text=url, bg="#555555", fg="#bbbbbb",
                        font=("Arial", 10, "bold"), cursor="arrow", relief="flat",
                        padx=10, pady=5, state=tk.DISABLED)
                else:
                    # 2b. 50자 초과: 클릭 시 내용 토글되는 버튼 생성
                    short_text = url[:47] + '...'
                    full_text = url if len(url) <= 500 else url[:497] + '...'

                    # QR코드가 속한 모니터의 경계를 캔버스 좌표로 변환
                    mon_left, mon_top, mon_right, mon_bottom = monitor_rect
                    canvas_mon_left = mon_left - v_left
                    canvas_mon_right = mon_right - v_left

                    # 버튼 중앙에서 모니터 좌/우 경계까지의 거리 계산
                    space_to_left = btn_x - canvas_mon_left
                    space_to_right = canvas_mon_right - btn_x

                    # 둘 중 더 짧은 거리의 2배를 최대 너비로 설정 (좌우 대칭)
                    max_wrap_width = min(space_to_left, space_to_right) * 2
                    # 약간의 여백(padding)을 주고, 최소 너비를 보장
                    wrap_length = max(100, max_wrap_width - 40)

                    # Label을 버튼처럼 스타일링하고, wraplength로 자동 줄바꿈 설정
                    button = tk.Label(
                        self.overlay_window, text=short_text, bg="#4f46e5", fg="white",
                        font=("Arial", 10, "bold"), cursor="hand2", relief="flat",
                        padx=10, pady=5, wraplength=wrap_length)

                    # Label에는 command가 없으므로 bind로 클릭 이벤트 연결
                    button.bind("<Button-1>", lambda event, b=button, s=short_text, f=full_text: self._toggle_text_display(b, s, f))

            self.canvas.create_window(btn_x, btn_y, window=button, anchor="s")

    def _toggle_text_display(self, widget, short_text, full_text):
        """버튼의 텍스트를 짧은 버전과 긴 버전으로 토글하는 헬퍼 함수"""
        if widget.cget("text") == short_text:
            widget.config(text=full_text)
        else:
            widget.config(text=short_text)

    def _handle_wifi_connect(self, wifi_string):
        """WIFI: 문자열을 파싱하여 netsh로 Wi-Fi에 연결하는 함수"""
        self.close_window()
        try:
            ssid_match = re.search(r'S:([^;]+)', wifi_string)
            type_match = re.search(r'T:([^;]+)', wifi_string)
            pass_match = re.search(r'P:([^;]+)', wifi_string)

            if not ssid_match:
                messagebox.showerror("Wi-Fi 연결 실패", "네트워크 이름(SSID)을 찾을 수 없습니다.")
                return

            ssid = ssid_match.group(1)
            auth_type = type_match.group(1) if type_match else 'nopass'
            password = pass_match.group(1) if pass_match else ''

            auth_map = {'WPA': 'WPA2PSK', 'WEP': 'WEP', 'nopass': 'open'}
            key_type_map = {'WPA': 'passPhrase', 'WEP': 'networkKey', 'nopass': 'passPhrase'}

            xml_profile = f"""<?xml version="1.0"?>
<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">
    <name>{ssid}</name>
    <SSIDConfig><SSID><name>{ssid}</name></SSID></SSIDConfig>
    <connectionType>ESS</connectionType>
    <connectionMode>auto</connectionMode>
    <MSM>
        <security>
            <authEncryption>
                <authentication>{auth_map.get(auth_type, 'WPA2PSK')}</authentication>
                <encryption>AES</encryption>
                <useOneX>false</useOneX>
            </authEncryption>
            <sharedKey>
                <keyType>{key_type_map.get(auth_type, 'passPhrase')}</keyType>
                <protected>false</protected>
                <keyMaterial>{password}</keyMaterial>
            </sharedKey>
        </security>
    </MSM>
</WLANProfile>"""

            temp_filename = f"{uuid.uuid4()}.xml"
            with open(temp_filename, 'w') as f:
                f.write(xml_profile)

            subprocess.run(f'netsh wlan add profile filename="{temp_filename}"', check=True, shell=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            result = subprocess.run(f'netsh wlan connect name="{ssid}"', check=True, shell=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            messagebox.showinfo("Wi-Fi 연결 성공", f"'{ssid}' 네트워크에 성공적으로 연결되었습니다.")
        except Exception as e:
            messagebox.showerror("Wi-Fi 연결 실패", f"오류가 발생했습니다:\n{e}")
        finally:
            if 'temp_filename' in locals() and os.path.exists(temp_filename):
                os.remove(temp_filename)

    def open_link_and_close(self, url):
        print(f"링크 여는 중: {url}")
        webbrowser.open(url)
        self.close_window()

    def close_window(self, event=None):
        if self.overlay_window:
            self.overlay_window.destroy()
            self.overlay_window = None
            self.scanner_active = False
            print("스캐너가 비활성화되었습니다. 다시 대기합니다...")

    def toggle_hotkey(self):
        self.hotkey_enabled = not self.hotkey_enabled
        status = "활성화" if self.hotkey_enabled else "비활성화"
        print(f"단축키가 {status}되었습니다.")
        if self.icon:
            self.icon.notify(f"단축키 {status}", "QREW")

    def update_tray_icon(self):
        """Windows 테마 변경에 따라 트레이 아이콘을 다시 로드하고 업데이트합니다."""
        if self.icon:
            new_icon_image = load_tray_icon()
            self.icon.icon = new_icon_image

    def check_for_theme_change(self):
        """주기적으로 Windows 테마를 확인하고, 변경되었을 경우 아이콘을 업데이트합니다."""
        current_is_light = is_windows_light_theme()

        # 마지막으로 확인된 테마와 현재 테마가 다를 경우에만 아이콘 업데이트
        if self.last_known_theme_is_light is None or self.last_known_theme_is_light != current_is_light:
            print("Windows 테마 변경 감지! 아이콘을 업데이트합니다.")
            self.update_tray_icon()
            self.last_known_theme_is_light = current_is_light

        # 2초 후에 이 함수를 다시 실행하도록 예약합니다.
        self.main_root.after(1000, self.check_for_theme_change)

    def get_windows_double_click_time(self):
        """Windows 설정에서 더블클릭 간격(초)을 가져옵니다."""
        try:
            # GetDoubleClickTime은 밀리초(ms)를 반환합니다.
            ms = win32gui.GetDoubleClickTime()
            # 초(s) 단위로 변환하여 반환합니다.
            return ms / 1000.0
        except Exception as e:
            print(f"더블클릭 시간 가져오기 실패 (기본값 0.25초 사용): {e}")
            return 0.25

    def on_tray_left_click(self):
        """트레이 아이콘 왼쪽 클릭을 처리하여 싱글/더블 클릭을 구분합니다."""
        # 타이머가 실행 중이면, 더블 클릭으로 간주합니다.
        if self.click_timer and self.click_timer.is_alive():
            self.click_timer.cancel()
            self.click_timer = None
            # 메인 스레드에서 더블 클릭 액션을 안전하게 실행합니다.
            self.main_root.after(0, self._execute_double_click_action)
        else:
            # [개선] Windows 설정에 맞는 더블클릭 간격으로 타이머를 시작합니다.
            double_click_interval_sec = self.get_windows_double_click_time()
            self.click_timer = threading.Timer(double_click_interval_sec, self._execute_single_click_action)
            self.click_timer.start()

    def _execute_single_click_action(self):
        """타이머에 의해 실행되는 싱글 클릭 액션입니다. (스레드에서 실행됨)"""
        print("트레이 아이콘 싱글 클릭 감지!")
        self.activate_scanner_from_thread()  # 스캐너 활성화 (스레드 안전)
        self.click_timer = None

    def _execute_double_click_action(self):
        """메인 스레드에서 실행되는 더블 클릭 액션입니다."""
        print("트레이 아이콘 더블 클릭 감지!")
        self.show_about_window()  # 정보 창 표시

    def show_about_window(self):
        """간단한 프로그램 정보 창을 표시합니다."""
        # [개선] 정보 창이 이미 열려 있으면 새로 띄우지 않고 포커스를 줍니다.
        if self.about_window_instance and self.about_window_instance.winfo_exists():
            self.about_window_instance.focus_force()
            return

        about_win = tk.Toplevel(self.main_root)
        self.about_window_instance = about_win  # 창 인스턴스 저장
        about_win.title("QREW 정보")
        about_win.resizable(False, False)
        about_win.attributes('-topmost', True)

        # [개선] 창이 닫힐 때 인스턴스 참조를 초기화하는 함수
        def on_about_close():
            self.about_window_instance = None
            about_win.destroy()

        about_win.protocol("WM_DELETE_WINDOW", on_about_close)

        main_frame = ttk.Frame(about_win, padding="20 20 20 20")
        main_frame.pack(expand=True, fill="both")

        # 왼쪽: 아이콘
        icon_label = ttk.Label(main_frame, image=self.app_icon_image)
        icon_label.pack(side="left", padx=(0, 20))

        # 구분선
        separator = ttk.Separator(main_frame, orient='vertical')
        separator.pack(side="left", fill='y', padx=5)

        # 오른쪽: 텍스트 정보
        info_frame = ttk.Frame(main_frame)
        info_frame.pack(side="left", fill="x", expand=True)

        ttk.Label(info_frame, text="QREW (QR Executor for Windows)", font=("Arial", 12, "bold")).pack(anchor='w')
        ttk.Label(info_frame, text="Created by gomgom", font=("Arial", 10)).pack(anchor='w', pady=(5, 10))
        ttk.Label(info_frame, text="Copyright (c) 2024 gomgom\nMIT License", foreground="gray", font=("Arial", 8)).pack(
            anchor='w')

        # 닫기 버튼
        button_frame = ttk.Frame(about_win, padding="0 10 10 10")
        button_frame.pack(fill='x')
        close_button = ttk.Button(button_frame, text="닫기", command=on_about_close)
        close_button.pack(side="right")

        # 창을 화면 중앙에 위치시키기
        about_win.update_idletasks()
        x = self.main_root.winfo_screenwidth() // 2 - about_win.winfo_width() // 2
        y = self.main_root.winfo_screenheight() // 2 - about_win.winfo_height() // 2
        about_win.geometry(f"+{x}+{y}")
        about_win.focus_force()


def create_fallback_icon():
    width, height = 64, 64
    image = Image.new('RGB', (width, height), color='white')
    dc = ImageDraw.Draw(image)
    dc.rectangle([10, 10, 30, 30], fill='black')
    dc.rectangle([14, 14, 26, 26], fill='white')
    dc.rectangle([18, 18, 22, 22], fill='black')
    dc.rectangle([34, 10, 54, 10], fill='black')
    dc.rectangle([44, 20, 54, 30], fill='black')
    dc.rectangle([10, 34, 10, 54], fill='black')
    dc.rectangle([20, 44, 30, 54], fill='black')
    dc.rectangle([34, 34, 54, 54], fill='black')
    return image

def is_windows_light_theme():
    """Windows 레지스트리를 읽어 현재 앱 테마가 라이트 모드인지 확인합니다."""
    key = None
    try:
        # 레지스트리 키 경로와 값 이름
        key_path = r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize'
        value_name = 'AppsUseLightTheme'
        # 레지스트리 키 열기
        key = win32api.RegOpenKeyEx(HKEY_CURRENT_USER, key_path, 0, KEY_READ)
        # 값 읽기 (value는 1 또는 0, type은 REG_DWORD)
        value, _ = win32api.RegQueryValueEx(key, value_name)
        return value == 1  # 값이 1이면 라이트 테마
    except Exception as e:
        print(f"Windows 테마 감지 실패 (기본값 사용): {e}")
        return True  # 오류 발생 시 안전하게 라이트 모드로 간주
    finally:
        # 리소스 누수를 방지하기 위해 항상 레지스트리 키를 닫습니다.
        if key:
            win32api.RegCloseKey(key)

def load_tray_icon():
    try:
        # [개선] is_windows_light_theme()을 한 번만 호출하여 효율성 증대
        is_light = is_windows_light_theme()
        # [개선] Windows 테마에 따라 적절한 아이콘 로드
        icon_filename = "icon.png" if is_light else "icon_white.png"
        print(f"Windows 테마 감지: {'라이트' if is_light else '다크'}. '{icon_filename}' 아이콘을 로드합니다.")
        return Image.open(resource_path(icon_filename))
    except FileNotFoundError:
        print(f"아이콘 파일을 찾을 수 없어 기본 아이콘을 생성합니다.")
        return create_fallback_icon()


if __name__ == "__main__":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (ImportError, AttributeError):
        ctypes.windll.user32.SetProcessDPIAware()

    mutex_name = "QREW_MUTEX_SINGLE_INSTANCE_UNIQUE_ID"
    mutex = win32event.CreateMutex(None, 1, mutex_name)
    last_error = win32api.GetLastError()

    if last_error == winerror.ERROR_ALREADY_EXISTS:
        root = tk.Tk()
        root.withdraw()
        messagebox.showwarning("QREW", "QREW가 이미 실행 중입니다.")
        root.destroy()
        sys.exit(0)

    root = tk.Tk()
    root.withdraw()

    app = QRCodeScannerApp(root)

    def on_toggle_clicked(icon, menu_item):
        app.toggle_hotkey()

    def is_hotkey_enabled(menu_item):
        return app.hotkey_enabled

    def on_exit_clicked(icon, menu_item):
        app.shutdown_app()

    def on_tray_left_click_wrapper(icon, menu_item):
        app.on_tray_left_click()

    menu = (
        item('QR 스캔 (Ctrl+Q)', on_tray_left_click_wrapper, default=True),
        item('정보', app.show_about_window),
        item('QR Executor for Windows', None, enabled=False),
        pystray.Menu.SEPARATOR,
        item('단축키 활성화/비활성화', on_toggle_clicked, checked=is_hotkey_enabled),
        pystray.Menu.SEPARATOR,
        item('종료', on_exit_clicked)
    )

    icon_image = load_tray_icon()
    icon = pystray.Icon("qrew", icon_image, "QREW", menu)
    app.set_icon(icon)

    def run_icon():
        icon.run()

    icon_thread = threading.Thread(target=run_icon, daemon=True)
    icon_thread.start()

    listener_thread = threading.Thread(target=app.start_listener, daemon=True)
    listener_thread.start()

    # [변경] 주기적인 테마 확인(Polling) 시작
    # 프로그램 시작 시 즉시 한 번 확인하고, 그 후 2초마다 반복 확인
    app.check_for_theme_change()

    root.mainloop()
