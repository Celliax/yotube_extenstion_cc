// 유튜브 페이지에 삽입되어, 0.25초마다 현재 영상의 재생 시간을 백그라운드로 전달합니다.

// 페이지에 스크립트가 삽입될 때 한 번, "유튜브 페이지가 열렸다"는 신호를 보냅니다.
// 백그라운드에서 이 신호를 받아 자막 오버레이 프로그램을 자동으로 실행시킵니다.
chrome.runtime.sendMessage({ type: "YT_PAGE_DETECTED" });

function getVideoId() {
  try {
    const params = new URLSearchParams(window.location.search);
    return params.get("v") || null;
  } catch (e) {
    return null;
  }
}

setInterval(() => {
  const video = document.querySelector("video");
  if (!video) return;

  const videoId = getVideoId();
  if (!videoId) return;

  chrome.runtime.sendMessage({
    type: "YT_SUBTITLE_OVERLAY_TIME_UPDATE",
    videoId: videoId,
    currentTime: video.currentTime,
    paused: video.paused,
  });
}, 250);
