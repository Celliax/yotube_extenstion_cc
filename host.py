# -*- coding: utf-8 -*-
"""
네이티브 메시징 호스트
======================
크롬 확장 프로그램이 유튜브 페이지를 감지하면, 크롬이 이 프로그램을 실행합니다.
이 프로그램은:
  1) 자막 오버레이 프로그램이 이미 실행 중인지 확인 (57821 포트 확인)
  2) 실행 중이 아니면 콘솔 창 없이 자동으로 실행
     - 배포판(exe)이 있으면 그것을 실행
     - 없으면 파이썬 스크립트(youtube_subtitle_overlay.py)를 pythonw로 실행 (개발용)
  3) 결과를 크롬에게 알려주고 종료

직접 실행하는 프로그램이 아니라, install_native_host로 설치한 뒤
크롬이 자동으로 호출하는 용도입니다.
"""

import sys
import os
import json
import struct
import socket
import subprocess

if getattr(sys, "frozen", False):
    # PyInstaller 등으로 exe로 컴파일된 경우: exe 자신이 있는 폴더를 기준으로 함
    HOST_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    HOST_DIR = os.path.dirname(os.path.abspath(__file__))

PROJECT_DIR = os.path.dirname(HOST_DIR)
MAIN_SCRIPT = os.path.join(PROJECT_DIR, "youtube_subtitle_overlay.py")
MAIN_EXE = os.path.join(PROJECT_DIR, "YoutubeSubtitleOverlay.exe")
CHECK_PORT = 57821


def read_message():
    """크롬이 보낸 메시지를 읽습니다 (네이티브 메시징 프로토콜: 4바이트 길이 + JSON)."""
    raw_length = sys.stdin.buffer.read(4)
    if not raw_length or len(raw_length) < 4:
        return None
    length = struct.unpack("<I", raw_length)[0]
    message = sys.stdin.buffer.read(length).decode("utf-8")
    try:
        return json.loads(message)
    except json.JSONDecodeError:
        return None


def send_message(message_dict):
    """크롬에게 응답 메시지를 보냅니다."""
    encoded = json.dumps(message_dict).encode("utf-8")
    sys.stdout.buffer.write(struct.pack("<I", len(encoded)))
    sys.stdout.buffer.write(encoded)
    sys.stdout.buffer.flush()


def is_app_running(port=CHECK_PORT, timeout=0.3):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def find_pythonw():
    """현재 python.exe와 같은 폴더의 pythonw.exe를 찾습니다 (콘솔 창 없이 실행하기 위함)."""
    exe = sys.executable
    directory = os.path.dirname(exe)
    candidate = os.path.join(directory, "pythonw.exe")
    if os.path.exists(candidate):
        return candidate
    return exe


def launch_app():
    creationflags = 0
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        creationflags = subprocess.CREATE_NO_WINDOW
    try:
        if os.path.exists(MAIN_EXE):
            # 배포판: 컴파일된 exe를 바로 실행 (파이썬 설치 불필요)
            subprocess.Popen(
                [MAIN_EXE], cwd=PROJECT_DIR, creationflags=creationflags, close_fds=True,
            )
        else:
            # 개발 모드: 파이썬 스크립트를 pythonw로 실행
            pythonw = find_pythonw()
            subprocess.Popen(
                [pythonw, MAIN_SCRIPT], cwd=PROJECT_DIR, creationflags=creationflags, close_fds=True,
            )
        return True
    except Exception:
        return False


def main():
    read_message()  # 확장 프로그램이 보낸 최초 메시지 내용은 사용하지 않음 (트리거 용도)

    if is_app_running():
        send_message({"status": "already_running"})
        return

    launched = launch_app()
    send_message({"status": "launched" if launched else "launch_failed"})


if __name__ == "__main__":
    main()

