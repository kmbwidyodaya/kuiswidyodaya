(function () {
  const audio = document.getElementById('quiz-background-audio');
  if (!audio) return;

  let mode = 'off';
  let playPending = false;
  let playAttempt = 0;

  function startAudio() {
    if (mode === 'off' || !audio.paused || playPending) return;
    playPending = true;
    const currentAttempt = ++playAttempt;
    const playback = audio.play();
    if (!playback || typeof playback.then !== 'function') {
      playPending = false;
      return;
    }
    playback.then(() => {
      if (currentAttempt !== playAttempt) return;
      playPending = false;
      if (mode === 'off') audio.pause();
    }).catch(error => {
      if (currentAttempt !== playAttempt) return;
      playPending = false;
      if (mode !== 'off' && error.name !== 'NotAllowedError') {
        console.warn('Gagal memutar backsound kuis:', error);
      }
    });
  }

  function setMode(nextMode) {
    const validMode = ['background', 'quiz', 'off'].includes(nextMode) ? nextMode : 'off';
    if (mode === validMode) return;

    mode = validMode;
    playAttempt += 1;
    playPending = false;
    audio.pause();
    if (mode === 'off') {
      audio.currentTime = 0;
      return;
    }

    audio.src = mode === 'quiz' ? audio.dataset.quizSrc : audio.dataset.backgroundSrc;
    audio.load();
    startAudio();
  }

  window.setQuizBackgroundMusicMode = setMode;
  document.addEventListener('pointerdown', startAudio);
  document.addEventListener('keydown', startAudio);
  setMode(document.body.dataset.backgroundMusic === 'off' ? 'off' : 'background');
})();
