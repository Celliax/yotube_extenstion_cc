# -*- coding: utf-8 -*-
"""
유튜브 자막 오버레이 프로그램 (자동 동기화 지원)
================================================
유튜브 링크를 넣으면 자막만 다운로드해서, 화면 위에 항상 떠 있는
작은 창으로 자막을 보여줍니다. 유튜브 영상 자체는 브라우저에서 그대로 재생합니다.

두 가지 동기화 모드가 있습니다.

1) 수동 모드: 유튜브 재생 버튼을 누르는 순간 이 프로그램의 "▶ 재생" 버튼도
   같이 눌러서 타이밍을 맞춥니다. (크롬 확장 프로그램 없이 바로 사용 가능)

2) 자동 모드: 같이 제공되는 크롬 확장 프로그램(chrome_extension 폴더)을 설치하면
   유튜브의 실제 재생 시간을 실시간으로 읽어와 이 프로그램에 전달합니다.
   재생/일시정지/되감기까지 전부 자동으로 반영됩니다.

[준비물]
- Python 3.8 이상 (Windows에 기본 tkinter 포함되어 있음)
- yt-dlp 설치:  pip install yt-dlp
- (자동 모드) chrome_extension 폴더를 크롬 확장 프로그램으로 설치

[사용법 - 자동 모드]
1) pip install -r requirements.txt
2) python youtube_subtitle_overlay.py 실행
3) 크롬에서 chrome://extensions 접속 → 개발자 모드 켜기 →
   "압축해제된 확장 프로그램을 로드합니다" → chrome_extension 폴더 선택
4) 프로그램 창에서 "자동 동기화 사용" 체크박스를 켭니다.
5) 크롬에서 유튜브 영상을 열고 재생하면, 자막 언어 코드를 입력해둔 채로
   자동으로 자막이 로드되고, 재생 시간에 맞춰 자막이 흘러갑니다.

[한계]
- 자동 모드는 확장 프로그램이 설치된 크롬에서 유튜브 "일반 시청 페이지"
  (youtube.com/watch?v=...)를 열어야 동작합니다. (쇼츠, 임베드 페이지는 미지원)
- 자동 생성 자막(자동 캡션)은 문장이 겹치거나 부정확할 수 있습니다.
"""

import os
import re
import glob
import json
import time
import queue
import threading
import tempfile
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Optional
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

try:
    import yt_dlp
except ImportError:
    yt_dlp = None

SYNC_SERVER_PORT = 57821


# ----------------------------------------------------------------------
# 자막 다운로드 & 파싱
# ----------------------------------------------------------------------

def download_subtitle_vtt(url: str, lang: str, outdir: str) -> Optional[str]:
    """yt-dlp로 자막(vtt)만 다운로드하고 파일 경로를 반환합니다."""
    if yt_dlp is None:
        raise RuntimeError("yt-dlp가 설치되어 있지 않습니다. 'pip install yt-dlp'를 먼저 실행하세요.")

    ydl_opts = {
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": [lang],
        "subtitlesformat": "vtt",
        "outtmpl": os.path.join(outdir, "%(id)s"),
        "quiet": True,
        "no_warnings": True,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        ydl.process_video_result(info, download=True)

    vid = info.get("id", "*")
    candidates = glob.glob(os.path.join(outdir, f"{vid}*.vtt"))
    return candidates[0] if candidates else None


def vtt_time_to_sec(t: str) -> float:
    h, m, s = t.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def parse_vtt(path: str):
    """vtt 파일을 (시작초, 끝초, 텍스트) 리스트로 변환합니다."""
    with open(path, encoding="utf-8") as f:
        content = f.read()

    time_pattern = re.compile(r"(\d+:\d+:\d+\.\d+)\s*-->\s*(\d+:\d+:\d+\.\d+)")
    tag_pattern = re.compile(r"<[^>]+>")

    cues = []
    blocks = re.split(r"\n\s*\n", content)
    last_text = None
    for block in blocks:
        lines = block.strip().splitlines()
        for i, line in enumerate(lines):
            m = time_pattern.search(line)
            if not m:
                continue
            start = vtt_time_to_sec(m.group(1))
            end = vtt_time_to_sec(m.group(2))
            text = " ".join(lines[i + 1:]).strip()
            text = tag_pattern.sub("", text).strip()
            if text and text != last_text:
                cues.append((start, end, text))
                last_text = text
            break

    cues.sort(key=lambda c: c[0])
    return cues


# ----------------------------------------------------------------------
# 크롬 확장 프로그램과 통신하는 로컬 서버
# ----------------------------------------------------------------------

class SyncState:
    """확장 프로그램이 보내주는 유튜브 재생 상태를 저장합니다."""

    def __init__(self):
        self.video_id: Optional[str] = None
        self.current_time: float = 0.0
        self.paused: bool = True
        self.last_seen: float = 0.0
        self.close_requested: bool = False
        self.lock = threading.Lock()

    def update(self, video_id, current_time, paused):
        with self.lock:
            self.video_id = video_id
            self.current_time = current_time
            self.paused = paused
            self.last_seen = time.time()

    def request_close(self):
        with self.lock:
            self.close_requested = True

    def should_close(self):
        with self.lock:
            return self.close_requested

    def snapshot(self):
        with self.lock:
            return {
                "video_id": self.video_id,
                "current_time": self.current_time,
                "paused": self.paused,
                "last_seen": self.last_seen,
            }

    def is_connected(self, timeout=2.0):
        with self.lock:
            return (time.time() - self.last_seen) < timeout


def _make_handler(state: SyncState):
    class Handler(BaseHTTPRequestHandler):
        def _cors(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")

        def do_OPTIONS(self):
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_POST(self):
            if self.path == "/close":
                state.request_close()
                self.send_response(200)
                self._cors()
                self.end_headers()
                return
            if self.path != "/update":
                self.send_response(404)
                self._cors()
                self.end_headers()
                return
            try:
                length = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(length))
                state.update(
                    data.get("videoId") or None,
                    float(data.get("currentTime", 0)),
                    bool(data.get("paused", True)),
                )
                self.send_response(200)
            except Exception:
                self.send_response(400)
            self._cors()
            self.end_headers()

        def log_message(self, fmt, *args):
            pass  # 콘솔에 요청 로그를 남기지 않음

    return Handler


def start_sync_server(state: SyncState, port: int = SYNC_SERVER_PORT):
    """확장 프로그램의 요청을 받는 로컬 서버를 백그라운드에서 시작합니다."""
    server = ThreadingHTTPServer(("127.0.0.1", port), _make_handler(state))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


class SubtitleOverlayApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("유튜브 자막 오버레이")
        self.root.geometry("480x320")
        self.root.resizable(False, False)

        self.cues = []
        self.playing = False
        self.elapsed_base = 0.0
        self.play_start_time = None
        self.offset = 0.0
        self.msg_queue: queue.Queue = queue.Queue()

        self.sync_state = SyncState()
        self.auto_sync_var = tk.BooleanVar(value=True)
        self.loading = False
        self.last_auto_video_id: Optional[str] = None
        try:
            start_sync_server(self.sync_state)
            self.server_ok = True
        except OSError:
            self.server_ok = False

        self._build_controls()
        self._build_overlay()
        self._on_auto_toggle()

        # 컨트롤 창은 시작하자마자 최소화하여, 화면에는 자막 오버레이만 보이도록 합니다.
        # 설정(언어 변경, 오프셋 조정 등)이 필요하면 작업표시줄에서 클릭해 다시 열 수 있습니다.
        self.root.after(100, self.root.iconify)

        self.root.after(100, self._poll_queue)
        self.root.after(100, self._update_loop)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---------------- 메인 컨트롤 창 ----------------
    def _build_controls(self):
        pad = {"padx": 8, "pady": 6}

        frm_url = ttk.Frame(self.root)
        frm_url.pack(fill="x", **pad)
        ttk.Label(frm_url, text="유튜브 링크").pack(anchor="w")
        self.url_entry = ttk.Entry(frm_url)
        self.url_entry.pack(fill="x")

        frm_lang = ttk.Frame(self.root)
        frm_lang.pack(fill="x", **pad)
        ttk.Label(frm_lang, text="자막 언어 코드 (예: ko, en, ja)").pack(anchor="w")
        self.lang_entry = ttk.Entry(frm_lang, width=10)
        self.lang_entry.insert(0, "ko")
        self.lang_entry.pack(anchor="w")

        self.load_btn = ttk.Button(self.root, text="자막 불러오기", command=self._on_load_clicked)
        self.load_btn.pack(**pad)

        frm_auto = ttk.Frame(self.root)
        frm_auto.pack(fill="x", **pad)
        ttk.Checkbutton(
            frm_auto, text="자동 동기화 사용 (크롬 확장 프로그램)",
            variable=self.auto_sync_var, command=self._on_auto_toggle,
        ).pack(side="left")
        self.conn_label = ttk.Label(frm_auto, text="● 확장 프로그램 대기 중", foreground="gray")
        self.conn_label.pack(side="left", padx=10)

        self.status_label = ttk.Label(self.root, text="상태: 대기 중", foreground="gray")
        self.status_label.pack(**pad)

        frm_play = ttk.Frame(self.root)
        frm_play.pack(**pad)
        self.play_btn = ttk.Button(frm_play, text="▶ 재생", command=self._toggle_play)
        self.play_btn.grid(row=0, column=0, padx=4)
        self.restart_btn = ttk.Button(frm_play, text="⟲ 처음으로", command=self._restart)
        self.restart_btn.grid(row=0, column=1, padx=4)
        ttk.Button(frm_play, text="-0.5s", command=lambda: self._adjust_offset(-0.5)).grid(row=0, column=2, padx=4)
        ttk.Button(frm_play, text="+0.5s", command=lambda: self._adjust_offset(0.5)).grid(row=0, column=3, padx=4)

        self.time_label = ttk.Label(self.root, text="경과 시간: 0.0s / 보정: 0.0s")
        self.time_label.pack(**pad)

    # ---------------- 자막 오버레이 창 ----------------
    def _build_overlay(self):
        self.overlay = tk.Toplevel(self.root)
        self.overlay.overrideredirect(True)
        self.overlay.attributes("-topmost", True)
        try:
            self.overlay.attributes("-alpha", 0.85)
        except tk.TclError:
            pass

        screen_w = self.overlay.winfo_screenwidth()
        screen_h = self.overlay.winfo_screenheight()
        # 화면 해상도에 비례해서 크기/위치를 계산합니다.
        # (1920x1080, 2560x1440처럼 같은 16:9 비율이면 동일한 비율로 우측 하단에 붙습니다)
        overlay_w = round(screen_w * 0.25)
        overlay_h = round(screen_h * 0.055)
        margin_right = round(screen_w * 0.008)
        margin_bottom = round(screen_h * 0.04)
        x = screen_w - overlay_w - margin_right
        y = screen_h - overlay_h - margin_bottom
        self.overlay.geometry(f"{overlay_w}x{overlay_h}+{x}+{y}")

        self.overlay_frame = tk.Frame(self.overlay, bg="black")
        self.overlay_frame.pack(fill="both", expand=True)

        self.overlay_label = tk.Label(
            self.overlay_frame,
            text="자막을 불러오면 여기에 표시됩니다",
            font=("맑은 고딕", 15, "bold"),
            fg="white",
            bg="black",
            wraplength=overlay_w - 20,
            justify="center",
        )
        self.overlay_label.pack(expand=True, fill="both")

        # 드래그로 위치 이동
        for widget in (self.overlay_frame, self.overlay_label):
            widget.bind("<ButtonPress-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._on_drag)

    def _start_drag(self, event):
        self._drag_x = event.x
        self._drag_y = event.y

    def _on_drag(self, event):
        x = self.overlay.winfo_x() + (event.x - self._drag_x)
        y = self.overlay.winfo_y() + (event.y - self._drag_y)
        self.overlay.geometry(f"+{x}+{y}")

    # ---------------- 자막 불러오기 (스레드) ----------------
    def _on_load_clicked(self):
        url = self.url_entry.get().strip()
        lang = self.lang_entry.get().strip() or "ko"
        if not url:
            messagebox.showwarning("알림", "유튜브 링크를 입력하세요.")
            return

        self.loading = True
        self.load_btn.config(state="disabled")
        self.status_label.config(text="상태: 자막 다운로드 중...", foreground="blue")
        threading.Thread(target=self._load_worker, args=(url, lang), daemon=True).start()

    def _load_worker(self, url, lang):
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                path = download_subtitle_vtt(url, lang, tmpdir)
                if not path:
                    self.msg_queue.put(("error", f"'{lang}' 자막을 찾지 못했습니다. 다른 언어 코드를 시도해보세요."))
                    return
                cues = parse_vtt(path)
            if not cues:
                self.msg_queue.put(("error", "자막 파일은 받았지만 내용을 해석하지 못했습니다."))
                return
            self.msg_queue.put(("success", cues))
        except Exception as e:
            self.msg_queue.put(("error", str(e)))

    def _poll_queue(self):
        if self.sync_state.should_close():
            return
        try:
            kind, payload = self.msg_queue.get_nowait()
            if kind == "success":
                self.cues = payload
                if not self.auto_sync_var.get():
                    self._restart()
                self.status_label.config(text=f"상태: 자막 {len(self.cues)}개 로드 완료", foreground="green")
            else:
                self.status_label.config(text="상태: 오류 발생", foreground="red")
                messagebox.showerror("오류", payload)
            self.loading = False
            self.load_btn.config(state="normal")
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)

    # ---------------- 자동 동기화 ----------------
    def _on_auto_toggle(self):
        auto = self.auto_sync_var.get()
        state = "disabled" if auto else "normal"
        self.play_btn.config(state=state)
        self.restart_btn.config(state=state)
        if auto and not self.server_ok:
            messagebox.showwarning(
                "알림",
                f"로컬 서버(포트 {SYNC_SERVER_PORT})를 시작하지 못했습니다.\n"
                "다른 프로그램이 이 포트를 쓰고 있을 수 있습니다.",
            )

    def _maybe_auto_load(self, video_id):
        if not video_id or video_id == self.last_auto_video_id or self.loading:
            return
        self.last_auto_video_id = video_id
        lang = self.lang_entry.get().strip() or "ko"
        url = f"https://www.youtube.com/watch?v={video_id}"
        self.loading = True
        self.status_label.config(text="상태: 새 영상 감지, 자막 다운로드 중...", foreground="blue")
        threading.Thread(target=self._load_worker, args=(url, lang), daemon=True).start()

    # ---------------- 재생 제어 ----------------
    def _toggle_play(self):
        if self.playing:
            self.elapsed_base += time.time() - self.play_start_time
            self.playing = False
            self.play_btn.config(text="▶ 재생")
        else:
            self.play_start_time = time.time()
            self.playing = True
            self.play_btn.config(text="⏸ 일시정지")

    def _restart(self):
        self.playing = False
        self.elapsed_base = 0.0
        self.offset = 0.0
        self.play_btn.config(text="▶ 재생")

    def _adjust_offset(self, delta):
        self.offset += delta

    def _get_elapsed(self):
        base = self.elapsed_base + self.offset
        if self.playing:
            return base + (time.time() - self.play_start_time)
        return base

    def _find_cue(self, t):
        for start, end, text in self.cues:
            if start <= t <= end:
                return text
        return ""

    def _update_loop(self):
        if self.sync_state.should_close():
            self._on_close()
            return

        if self.auto_sync_var.get():
            connected = self.sync_state.is_connected()
            self.conn_label.config(
                text="● 확장 프로그램 연결됨" if connected else "● 확장 프로그램 대기 중",
                foreground="green" if connected else "gray",
            )
            snap = self.sync_state.snapshot()
            self._maybe_auto_load(snap["video_id"])
            elapsed = snap["current_time"] + self.offset if connected else 0.0
            self.overlay_label.config(text=self._find_cue(elapsed) or " ")
            self.time_label.config(text=f"경과 시간: {elapsed:0.1f}s / 보정: {self.offset:+0.1f}s")
        else:
            elapsed = self._get_elapsed()
            self.overlay_label.config(text=self._find_cue(elapsed) or " ")
            self.time_label.config(text=f"경과 시간: {elapsed:0.1f}s / 보정: {self.offset:+0.1f}s")
        self.root.after(100, self._update_loop)

    def _on_close(self):
        try:
            self.overlay.destroy()
        except tk.TclError:
            pass
        try:
            self.root.destroy()
        except tk.TclError:
            pass
        os._exit(0)


def main():
    root = tk.Tk()
    SubtitleOverlayApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
