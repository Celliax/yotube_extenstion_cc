# -*- coding: utf-8 -*-
"""
네이티브 메시징 호스트 설치 스크립트 (Windows 전용)
======================================================
크롬이 "유튜브 자막 오버레이" 확장 프로그램을 통해 파이썬 프로그램을
자동으로 실행할 수 있도록, 이 스크립트가 아래 작업을 대신 해줍니다.

  1) pythonw.exe 경로를 자동으로 찾아 run_host.bat 생성
  2) 네이티브 메시징 호스트 매니페스트(json) 생성
  3) 윈도우 레지스트리(현재 사용자 영역)에 등록

확장 프로그램(chrome_extension/manifest.json)에 고정된 key가 들어있어서
어디에 설치하든 확장 프로그램 ID가 항상 동일합니다. 그래서 별도로 ID를
입력할 필요 없이 이 스크립트만 실행하면 됩니다.

[사용법]
1) 크롬에서 chrome_extension 폴더를 "압축해제된 확장 프로그램"으로 설치
2) 명령 프롬프트에서 아래 실행:
     python install_native_host.py
3) "설치 완료" 메시지가 나오면 크롬을 완전히 재시작

이 스크립트는 관리자 권한이 필요 없습니다 (현재 로그인한 사용자 계정에만 등록됩니다).
"""

import sys
import os
import json

HOST_NAME = "com.claude.subtitle_overlay"

# chrome_extension/manifest.json에 고정된 key로부터 계산된 확장 프로그램 ID.
# 이 값은 manifest.json의 "key" 필드가 바뀌지 않는 한 항상 동일합니다.
EXTENSION_ID = "mficielakophhjjojhokapiakckfdpjm"


def get_here():
    """이 스크립트(또는 컴파일된 exe)가 있는 폴더를 반환합니다."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def find_pythonw():
    exe = sys.executable
    directory = os.path.dirname(exe)
    candidate = os.path.join(directory, "pythonw.exe")
    if os.path.exists(candidate):
        return candidate
    print("경고: pythonw.exe를 찾지 못해 python.exe를 대신 사용합니다.")
    print("      (자동 실행 시 검은 콘솔 창이 잠깐 나타날 수 있습니다)")
    return exe


def main():
    if os.name != "nt":
        print("이 설치 스크립트는 Windows 전용입니다.")
        sys.exit(1)

    import winreg  # Windows 전용 모듈이므로 여기서 import

    here = get_here()
    host_exe = os.path.join(here, "SubtitleOverlayHost.exe")

    if os.path.exists(host_exe):
        # 배포판: 컴파일된 host exe를 그대로 사용합니다.
        # exe 경로는 JSON에 유니코드로 직접 들어가므로, 배치파일에서 생기던
        # 한글 경로 인코딩 문제가 애초에 발생하지 않습니다.
        host_path = host_exe
        print(f"컴파일된 호스트 실행 파일을 사용합니다: {host_exe}")
    else:
        # 개발 모드: pythonw.exe로 host.py를 실행하는 배치파일을 생성합니다.
        host_script = os.path.join(here, "host.py")
        pythonw_path = find_pythonw()
        bat_path = os.path.join(here, "run_host.bat")
        # 한글(비ASCII) 경로가 포함될 수 있으므로, cmd.exe가 UTF-8로 읽도록
        # 맨 앞에 chcp 65001을 추가합니다.
        with open(bat_path, "w", encoding="utf-8", newline="\r\n") as f:
            f.write("@echo off\r\n")
            f.write("chcp 65001 > nul\r\n")
            f.write(f'"{pythonw_path}" "{host_script}"\r\n')
        host_path = bat_path
        print(f"개발 모드용 실행 배치파일을 생성했습니다: {bat_path}")

    # 네이티브 메시징 매니페스트 생성
    manifest = {
        "name": HOST_NAME,
        "description": "유튜브 자막 오버레이 - 유튜브 감지 시 프로그램 자동 실행",
        "path": host_path,
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{EXTENSION_ID}/"],
    }
    manifest_path = os.path.join(here, f"{HOST_NAME}.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    # 레지스트리 등록 (현재 사용자 영역, 관리자 권한 불필요)
    key_path = r"Software\Google\Chrome\NativeMessagingHosts\%s" % HOST_NAME
    key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path)
    winreg.SetValue(key, "", winreg.REG_SZ, manifest_path)
    winreg.CloseKey(key)

    print("설치 완료!")
    print(f"- 매니페스트: {manifest_path}")
    print("- 레지스트리(HKEY_CURRENT_USER)에 등록되었습니다.")
    print("")
    print("이제 크롬을 완전히 종료했다가 다시 실행한 뒤,")
    print("유튜브 페이지를 열어 자동 실행이 되는지 확인해보세요.")


if __name__ == "__main__":
    main()

