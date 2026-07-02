// content.js로부터 받은 재생 시간 정보를 로컬 파이썬 프로그램(서버)으로 전달합니다.
// 또한 유튜브 페이지가 열리면 네이티브 메시징을 통해 자막 오버레이 프로그램을
// 자동으로 실행시키고, 열려있던 유튜브 탭이 모두 닫히면 프로그램을 자동으로 종료시킵니다.
// 로컬 프로그램/네이티브 호스트가 없어도 오류 없이 조용히 무시합니다.

const LOCAL_UPDATE_URL = "http://127.0.0.1:57821/update";
const LOCAL_CLOSE_URL = "http://127.0.0.1:57821/close";
const NATIVE_HOST_NAME = "com.claude.subtitle_overlay";
const YT_URL_PATTERN = /^https:\/\/(www\.)?youtube\.com\//;

let nativeCallInFlight = false;
const openYoutubeTabs = new Set();

function ensureOverlayAppRunning() {
  if (nativeCallInFlight) return;
  nativeCallInFlight = true;
  try {
    const port = chrome.runtime.connectNative(NATIVE_HOST_NAME);
    port.onMessage.addListener((msg) => {
      console.log("[유튜브 자막 오버레이] 네이티브 호스트 응답:", msg);
    });
    port.onDisconnect.addListener(() => {
      if (chrome.runtime.lastError) {
        console.log(
          "[유튜브 자막 오버레이] 네이티브 호스트 연결 실패 (설치가 필요할 수 있습니다):",
          chrome.runtime.lastError.message
        );
      }
      nativeCallInFlight = false;
    });
    port.postMessage({ type: "PING" });
  } catch (e) {
    nativeCallInFlight = false;
  }
}

function closeOverlayApp() {
  fetch(LOCAL_CLOSE_URL, { method: "POST" }).catch(() => {
    // 로컬 프로그램이 이미 꺼져 있으면 조용히 무시합니다.
  });
}

chrome.runtime.onMessage.addListener((message, sender) => {
  if (!message) return;

  if (message.type === "YT_PAGE_DETECTED") {
    if (sender.tab && typeof sender.tab.id === "number") {
      openYoutubeTabs.add(sender.tab.id);
    }
    ensureOverlayAppRunning();
    return;
  }

  if (message.type === "YT_SUBTITLE_OVERLAY_TIME_UPDATE") {
    fetch(LOCAL_UPDATE_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        videoId: message.videoId,
        currentTime: message.currentTime,
        paused: message.paused,
      }),
    }).catch(() => {
      // 로컬 프로그램이 실행 중이 아닐 때는 조용히 무시합니다.
    });
  }
});

// 유튜브 탭이 닫히면 목록에서 제거하고, 남은 유튜브 탭이 없으면 프로그램 종료
chrome.tabs.onRemoved.addListener((tabId) => {
  if (openYoutubeTabs.delete(tabId) && openYoutubeTabs.size === 0) {
    closeOverlayApp();
  }
});

// 유튜브 탭에서 다른 사이트로 이동하면 목록에서 제거
chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (changeInfo.url && !YT_URL_PATTERN.test(changeInfo.url)) {
    if (openYoutubeTabs.delete(tabId) && openYoutubeTabs.size === 0) {
      closeOverlayApp();
    }
  }
});
