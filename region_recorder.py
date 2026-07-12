"""
화면 영역 지정 녹화 프로그램 (Region Screen Recorder)
=====================================================
드래그로 화면의 원하는 영역을 지정해서 MP4 영상으로 녹화합니다.

필요 라이브러리 설치:
    pip install mss opencv-python numpy

실행:
    python region_recorder.py

사용법:
    1. 프로그램 실행 후 [영역 선택] 버튼 클릭
    2. 화면이 어두워지면 마우스로 녹화할 영역을 드래그
    3. [녹화 시작] 클릭 → 녹화 중에는 [녹화 중지] 버튼으로 종료
    4. 저장된 mp4 파일 경로가 표시됩니다

지원 OS: Windows, macOS, Linux
(macOS는 시스템 설정 > 개인정보 보호 > 화면 기록 권한 허용 필요)
"""

import datetime
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox

try:
    import cv2
    import numpy as np
    from mss import mss
except ImportError:
    print("필요한 라이브러리가 없습니다. 아래 명령어로 설치해주세요:\n")
    print("    pip install mss opencv-python numpy")
    sys.exit(1)


class RegionSelector:
    """반투명 전체화면 오버레이에서 마우스 드래그로 영역을 선택"""

    def __init__(self, parent):
        self.parent = parent
        self.region = None  # (left, top, width, height)

    def select(self):
        self.region = None
        overlay = tk.Toplevel(self.parent)
        overlay.attributes("-fullscreen", True)
        overlay.attributes("-alpha", 0.3)
        overlay.attributes("-topmost", True)
        overlay.configure(bg="black")
        overlay.config(cursor="crosshair")

        canvas = tk.Canvas(overlay, bg="black", highlightthickness=0)
        canvas.pack(fill="both", expand=True)

        canvas.create_text(
            overlay.winfo_screenwidth() // 2, 60,
            text="녹화할 영역을 드래그하세요 (ESC: 취소)",
            fill="white", font=("Arial", 18, "bold"),
        )

        state = {"start": None, "rect": None}

        def on_press(event):
            state["start"] = (event.x_root, event.y_root)
            state["rect"] = canvas.create_rectangle(
                event.x, event.y, event.x, event.y,
                outline="#00ff88", width=2, fill="#00ff88", stipple="gray25",
            )

        def on_drag(event):
            if state["rect"] is not None:
                sx, sy = state["start"]
                # 캔버스 좌표계로 변환
                ox = sx - overlay.winfo_rootx()
                oy = sy - overlay.winfo_rooty()
                canvas.coords(state["rect"], ox, oy, event.x, event.y)

        def on_release(event):
            sx, sy = state["start"]
            ex, ey = event.x_root, event.y_root
            left, top = min(sx, ex), min(sy, ey)
            width, height = abs(ex - sx), abs(ey - sy)
            if width >= 10 and height >= 10:
                self.region = (left, top, width, height)
            overlay.destroy()

        def on_escape(event):
            overlay.destroy()

        canvas.bind("<ButtonPress-1>", on_press)
        canvas.bind("<B1-Motion>", on_drag)
        canvas.bind("<ButtonRelease-1>", on_release)
        overlay.bind("<Escape>", on_escape)

        overlay.grab_set()
        self.parent.wait_window(overlay)
        return self.region


class ScreenRecorder:
    """지정된 영역을 mss로 캡처하여 mp4로 저장"""

    def __init__(self, fps=60):
        self.fps = fps
        self.recording = False
        self.thread = None
        self.output_path = None

    def start(self, region, output_dir="."):
        left, top, width, height = region
        # 영상 코덱 호환을 위해 짝수 크기로 보정
        width -= width % 2
        height -= height % 2
        if width < 10 or height < 10:
            raise ValueError("녹화 영역이 너무 작습니다.")

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.output_path = os.path.join(output_dir, f"recording_{timestamp}.mp4")

        self.recording = True
        self.thread = threading.Thread(
            target=self._record_loop,
            args=(left, top, width, height),
            daemon=True,
        )
        self.thread.start()

    def _record_loop(self, left, top, width, height):
        monitor = {"left": left, "top": top, "width": width, "height": height}
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(self.output_path, fourcc, self.fps, (width, height))
        frame_interval = 1.0 / self.fps

        with mss() as sct:
            next_frame_time = time.perf_counter()
            while self.recording:
                img = np.array(sct.grab(monitor))          # BGRA
                frame = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
                # 고해상도 디스플레이(레티나 등)에서 캡처 크기가 다를 수 있어 보정
                if frame.shape[1] != width or frame.shape[0] != height:
                    frame = cv2.resize(frame, (width, height))
                writer.write(frame)

                next_frame_time += frame_interval
                sleep_time = next_frame_time - time.perf_counter()
                if sleep_time > 0:
                    time.sleep(sleep_time)
                else:
                    next_frame_time = time.perf_counter()

        writer.release()

    def stop(self):
        self.recording = False
        if self.thread is not None:
            self.thread.join(timeout=5)
        return self.output_path


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("영역 녹화기")
        self.root.geometry("360x330")
        self.root.resizable(False, False)
        self.root.attributes("-topmost", True)

        self.selector = RegionSelector(self.root)
        self.recorder = ScreenRecorder(fps=60)
        self.region = None
        self.record_start_time = None
        # 저장 폴더 기본값: 스크립트가 있는 폴더
        self.output_dir = os.path.dirname(os.path.abspath(__file__))

        self._build_ui()

    def _build_ui(self):
        pad = {"padx": 16, "pady": 6}

        self.region_label = tk.Label(
            self.root, text="선택된 영역: 없음", font=("Arial", 11)
        )
        self.region_label.pack(**pad)

        self.select_btn = tk.Button(
            self.root, text="📐 영역 선택", font=("Arial", 12),
            command=self.on_select_region, width=20, height=1,
        )
        self.select_btn.pack(**pad)

        self.record_btn = tk.Button(
            self.root, text="⏺ 녹화 시작", font=("Arial", 12, "bold"),
            command=self.on_toggle_record, width=20, height=1,
            state="disabled", fg="red",
        )
        self.record_btn.pack(**pad)

        # 저장 폴더 설정
        folder_frame = tk.Frame(self.root)
        folder_frame.pack(fill="x", **pad)
        self.folder_btn = tk.Button(
            folder_frame, text="📁 저장 폴더 선택", font=("Arial", 10),
            command=self.on_select_folder,
        )
        self.folder_btn.pack(side="left")
        self.folder_label = tk.Label(
            folder_frame, text=self._short_path(self.output_dir),
            font=("Arial", 9), fg="gray", anchor="w",
        )
        self.folder_label.pack(side="left", padx=8, fill="x", expand=True)

        # FPS 설정
        fps_frame = tk.Frame(self.root)
        fps_frame.pack(**pad)
        tk.Label(fps_frame, text="FPS:", font=("Arial", 10)).pack(side="left")
        self.fps_var = tk.IntVar(value=60)
        tk.Spinbox(
            fps_frame, from_=5, to=60, increment=5,
            textvariable=self.fps_var, width=5,
        ).pack(side="left", padx=6)

        self.status_label = tk.Label(
            self.root, text="영역을 먼저 선택해주세요",
            font=("Arial", 10), fg="gray",
        )
        self.status_label.pack(**pad)

    @staticmethod
    def _short_path(path, max_len=30):
        """라벨에 표시하기 좋게 긴 경로를 앞부분 생략"""
        return path if len(path) <= max_len else "..." + path[-(max_len - 3):]

    def on_select_folder(self):
        folder = filedialog.askdirectory(
            title="영상을 저장할 폴더 선택",
            initialdir=self.output_dir,
        )
        if folder:
            self.output_dir = folder
            self.folder_label.config(text=self._short_path(folder))
            self.status_label.config(text="저장 폴더가 변경되었습니다", fg="gray")

    def on_select_region(self):
        self.root.withdraw()          # 선택 중에는 메인 창 숨김
        time.sleep(0.2)
        try:
            region = self.selector.select()
        finally:
            self.root.deiconify()

        if region:
            self.region = region
            l, t, w, h = region
            self.region_label.config(text=f"선택된 영역: {w} x {h} (위치 {l}, {t})")
            self.record_btn.config(state="normal")
            self.status_label.config(text="녹화 시작 버튼을 눌러주세요", fg="gray")
        else:
            self.status_label.config(text="영역 선택이 취소되었습니다", fg="gray")

    def on_toggle_record(self):
        if not self.recorder.recording:
            self._start_recording()
        else:
            self._stop_recording()

    def _start_recording(self):
        try:
            self.recorder.fps = self.fps_var.get()
            if not os.path.isdir(self.output_dir):
                messagebox.showerror("오류", "저장 폴더가 존재하지 않습니다.\n다시 선택해주세요.")
                return
            self.recorder.start(self.region, output_dir=self.output_dir)
        except Exception as e:
            messagebox.showerror("오류", f"녹화를 시작할 수 없습니다:\n{e}")
            return

        self.record_start_time = time.time()
        self.record_btn.config(text="⏹ 녹화 중지")
        self.select_btn.config(state="disabled")
        self._update_timer()

    def _update_timer(self):
        if self.recorder.recording:
            elapsed = int(time.time() - self.record_start_time)
            m, s = divmod(elapsed, 60)
            self.status_label.config(text=f"🔴 녹화 중... {m:02d}:{s:02d}", fg="red")
            self.root.after(500, self._update_timer)

    def _stop_recording(self):
        path = self.recorder.stop()
        self.record_btn.config(text="⏺ 녹화 시작")
        self.select_btn.config(state="normal")
        self.status_label.config(text="저장 완료!", fg="green")
        messagebox.showinfo("저장 완료", f"영상이 저장되었습니다:\n{path}")

    def run(self):
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.mainloop()

    def _on_close(self):
        if self.recorder.recording:
            self.recorder.stop()
        self.root.destroy()


if __name__ == "__main__":
    App().run()