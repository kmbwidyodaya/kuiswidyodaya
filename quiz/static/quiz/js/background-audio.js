(function () {
  const audio = document.getElementById('quiz-background-audio');
  if (!audio) return;

  let enabled = document.body.dataset.backgroundMusic !== 'off';
  let playPending = false;

  function startAudio() {
    if (!enabled || !audio.paused || playPending) return;
    playPending = true;
    const playback = audio.play();
    if (!playback || typeof playback.then !== 'function') {
      playPending = false;
      return;
    }
    playback.then(() => {
      playPending = false;
      if (!enabled) audio.pause();
    }).catch(error => {
      playPending = false;
      if (enabled && error.name !== 'NotAllowedError') {
        console.warn('Gagal memutar backsound kuis:', error);
      }
    });
  }

  function setEnabled(value) {
    const nextEnabled = Boolean(value);
    if (enabled === nextEnabled) return;
    enabled = nextEnabled;
    if (enabled) {
      startAudio();
    } else {
      audio.pause();
      audio.currentTime = 0;
    }
  }

  window.setQuizBackgroundMusicEnabled = setEnabled;
  document.addEventListener('pointerdown', startAudio, { once: true });
  document.addEventListener('keydown', startAudio, { once: true });
  startAudio();
})();
