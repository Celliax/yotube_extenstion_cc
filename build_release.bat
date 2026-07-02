@echo off
REM ============================================================
REM  배포용 exe 빌드 스크립트 (Windows 전용)
REM  PyInstaller가 설치된 Windows PC에서 실행하세요.
REM  Linux/Mac에서는 Windows용 exe를 만들 수 없습니다 (반드시 Windows에서 빌드).
REM ============================================================

setlocal
set ROOT=%~dp0..
set DIST=%ROOT%\dist_release
set WORK=%ROOT%\build\_work
set SPEC=%ROOT%\build\_spec

echo [0/4] 빌드 도구 설치 (pyinstaller, yt-dlp)...
pip install --upgrade pyinstaller yt-dlp
if errorlevel 1 goto :error

echo.
echo [1/4] 메인 프로그램 빌드: YoutubeSubtitleOverlay.exe
pyinstaller --onefile --windowed --name YoutubeSubtitleOverlay ^
    --distpath "%DIST%" --workpath "%WORK%" --specpath "%SPEC%" ^
    "%ROOT%\youtube_subtitle_overlay.py"
if errorlevel 1 goto :error

echo.
echo [2/4] 네이티브 호스트 빌드: SubtitleOverlayHost.exe
pyinstaller --onefile --windowed --name SubtitleOverlayHost ^
    --distpath "%DIST%\native_host" --workpath "%WORK%" --specpath "%SPEC%" ^
    "%ROOT%\native_host\host.py"
if errorlevel 1 goto :error

echo.
echo [3/4] 설치 프로그램 빌드: InstallNativeHost.exe
pyinstaller --onefile --console --name InstallNativeHost ^
    --distpath "%DIST%\native_host" --workpath "%WORK%" --specpath "%SPEC%" ^
    "%ROOT%\native_host\install_native_host.py"
if errorlevel 1 goto :error

echo.
echo [4/4] 크롬 확장 프로그램 폴더 복사...
xcopy /E /I /Y "%ROOT%\chrome_extension" "%DIST%\chrome_extension" >nul

echo.
echo ============================================================
echo  빌드 완료! 배포용 폴더: %DIST%
echo  이 폴더 전체를 압축해서 배포하면 됩니다.
echo ============================================================
goto :end

:error
echo.
echo 빌드 중 오류가 발생했습니다. 위 로그를 확인하세요.
exit /b 1

:end
endlocal
