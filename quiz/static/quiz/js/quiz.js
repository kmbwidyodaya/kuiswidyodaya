(function () {
  const config = window.QUIZ_CONFIG;
  const game = document.getElementById('game');
  const lockIcon = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="10" width="14" height="11" rx="2"></rect><path d="M8 10V7a4 4 0 1 1 8 0v3"></path></svg>';
  const coinIcon = `<img class="coin-icon" src="${escapeHtml(config.coinLogoUrl)}" alt="">`;
  const soundPlayers = {};
  let audioContext = null;
  let isActivePlayer = false;
  let timerIsQuestionPhase = false;
  let countdownPhaseKey = '';
  let countdownSoundPlayed = false;
  let lastSfxKey = '';
  let lastPhaseKey = '';
  let lastRenderSignature = null;
  let lobbyCountdownTarget = null;
  let lobbyServerOffset = 0;
  let lobbyCountdownTimer = null;
  let statusRequestInFlight = false;
  let serverClockOffsetMs = null;
  let timerDeadlineMs = null;
  let timerDurationSeconds = 10;

  function ensureAudio() {
    if (!audioContext) {
      const AudioContext = window.AudioContext || window.webkitAudioContext;
      if (AudioContext) audioContext = new AudioContext();
    }
    if (audioContext && audioContext.state === 'suspended') audioContext.resume();
  }

  function tone(frequency, duration, volume, delay) {
    if (!audioContext) return;
    const oscillator = audioContext.createOscillator();
    const gain = audioContext.createGain();
    oscillator.frequency.value = frequency;
    oscillator.type = 'sine';
    gain.gain.setValueAtTime(volume, audioContext.currentTime + (delay || 0));
    gain.gain.exponentialRampToValueAtTime(0.001, audioContext.currentTime + (delay || 0) + duration);
    oscillator.connect(gain);
    gain.connect(audioContext.destination);
    oscillator.start(audioContext.currentTime + (delay || 0));
    oscillator.stop(audioContext.currentTime + (delay || 0) + duration);
  }

  function playCorrect() {
    playSound('correct');
  }

  function playCountdown() {
    playSound('countdown');
  }

  function playSound(name) {
    if (!isActivePlayer) return;
    const url = name === 'countdown' ? config.countdownSoundUrl : config.correctSoundUrl;
    if (!url) return;

    let sound = soundPlayers[name];
    if (!sound) {
      sound = new Audio(url);
      sound.preload = 'auto';
      sound.volume = .75;
      soundPlayers[name] = sound;
    }
    sound.currentTime = 0;
    const playback = sound.play();
    if (playback && typeof playback.catch === 'function') {
      playback.catch(error => console.warn(`Gagal memutar suara ${name}:`, error));
    }
  }

  function playWrong() {
    if (!isActivePlayer) return;
    ensureAudio();
    tone(220, .22, .08, 0); tone(174, .32, .08, .18);
  }

  function formatCountdown(seconds) {
    const value = Math.max(0, Math.ceil(seconds));
    const hours = Math.floor(value / 3600);
    const minutes = Math.floor((value % 3600) / 60);
    const secs = value % 60;
    return { hours, minutes, secs };
  }

  function updateLobbyCountdown() {
    if (lobbyCountdownTarget === null) return;
    const time = formatCountdown(
      (lobbyCountdownTarget - (Date.now() + lobbyServerOffset)) / 1000
    );
    const hours = document.getElementById('lobby-hours');
    const minutes = document.getElementById('lobby-minutes');
    const seconds = document.getElementById('lobby-seconds');
    if (hours && minutes && seconds) {
      hours.textContent = String(time.hours).padStart(2, '0');
      minutes.textContent = String(time.minutes).padStart(2, '0');
      seconds.textContent = String(time.secs).padStart(2, '0');
    }
  }

  function updateLobbyPlayerCount(count) {
    const playerCount = document.getElementById('lobby-player-count');
    if (playerCount) {
      playerCount.textContent = `${Number(count || 0).toLocaleString('id-ID')} pemain sedang menunggu`;
    }
  }

  function stopLobbyCountdown() {
    if (lobbyCountdownTimer) {
      clearInterval(lobbyCountdownTimer);
      lobbyCountdownTimer = null;
    }
    lobbyCountdownTarget = null;
  }

  function fitGameViewport() {
    if (!document.body.classList.contains('quiz-page')) return;
    document.body.classList.toggle('allow-page-scroll', game.scrollHeight > window.innerHeight + 1);
  }

  window.addEventListener('resize', fitGameViewport);

  function syncServerClock(serverTime, receivedAt) {
    const serverTimestamp = Date.parse(serverTime);
    if (!Number.isFinite(serverTimestamp)) return;

    const sampledOffset = serverTimestamp - receivedAt;
    if (serverClockOffsetMs === null) {
      serverClockOffsetMs = sampledOffset;
      return;
    }

    const correction = sampledOffset - serverClockOffsetMs;
    serverClockOffsetMs += Math.max(-50, Math.min(50, correction));
  }

  function estimatedServerTime() {
    return serverClockOffsetMs === null
      ? Date.now()
      : performance.now() + serverClockOffsetMs;
  }

  async function fetchStatus() {
    if (statusRequestInFlight) return;
    statusRequestInFlight = true;
    try {
      const response = await fetch(config.statusUrl, { headers: { 'Cache-Control': 'no-cache' } });
      if (!response.ok) throw new Error('Gagal memuat status');
      const data = await response.json();
      syncServerClock(data.server_time, performance.now());
      render(data);
    } catch (error) {
      lastRenderSignature = null;
      game.innerHTML = '<div class="lobby-card"><h2>Gagal memuat kuis</h2><p>Coba muat ulang halaman.</p></div>';
      fitGameViewport();
    } finally {
      statusRequestInFlight = false;
    }
  }

  async function submitAnswer(option, button) {
    if (button.disabled) return;
    button.disabled = true;
    document.querySelectorAll('.option').forEach(item => item.disabled = true);
    const body = new URLSearchParams({ option });
    let response;
    try {
      response = await fetch(config.answerUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded', 'X-CSRFToken': config.csrfToken },
        body
      });
    } catch (error) {
      console.error('Gagal mengirim jawaban:', error);
      document.querySelectorAll('.option').forEach(item => item.disabled = false);
      alert('Koneksi ke server terputus. Silakan coba lagi.');
      return;
    }

    let data;
    try {
      data = await response.json();
    } catch (error) {
      console.error('Respons pengiriman jawaban bukan JSON:', error);
      document.querySelectorAll('.option').forEach(item => item.disabled = false);
      alert(`Server gagal memproses jawaban (HTTP ${response.status}). Muat ulang halaman jika masalah berlanjut.`);
      return;
    }
    if (response.ok) {
      button.classList.add('selected');
      button.querySelector('.answer-label')?.remove();
      button.insertAdjacentHTML('beforeend', `<span class="answer-label">${lockIcon}Jawabanmu</span>`);
    } else {
      document.querySelectorAll('.option').forEach(item => item.disabled = false);
      alert(data.detail || `Jawaban belum dapat dikirim (HTTP ${response.status}).`);
    }
  }

  function render(data) {
    if (typeof window.setQuizBackgroundMusicEnabled === 'function') {
      window.setQuizBackgroundMusicEnabled(
        data.status === 'SCHEDULED' || data.status === 'FINISHED'
      );
    }
    const parsedDeadline = data.phase_ends_at ? Date.parse(data.phase_ends_at) : NaN;
    timerDeadlineMs = Number.isFinite(parsedDeadline) ? parsedDeadline : null;
    const nextCountdownPhaseKey = `${data.session_id}-${data.question_number}-${data.phase}`;
    if (nextCountdownPhaseKey !== countdownPhaseKey) {
      countdownPhaseKey = nextCountdownPhaseKey;
      countdownSoundPlayed = false;
    }
    timerIsQuestionPhase = data.phase === 'QUESTION';
    isActivePlayer = Boolean(data.player && data.player.status === 'ACTIVE');
    const reportedDuration = Number(data.phase_duration_seconds);
    timerDurationSeconds = Number.isFinite(reportedDuration) && reportedDuration > 0
      ? reportedDuration
      : 10;

    const renderState = { ...data };
    delete renderState.server_time;
    const renderSignature = JSON.stringify(renderState);
    if (renderSignature === lastRenderSignature) {
      updateCurrentTimer();
      return;
    }
    lastRenderSignature = renderSignature;

    const player = data.player;
    if (data.status === 'SCHEDULED') {
      document.body.classList.remove('is-winner');
      const startTimestamp = Date.parse(data.starts_at);
      if (
        document.body.classList.contains('is-lobby') &&
        lobbyCountdownTarget === startTimestamp &&
        document.getElementById('lobby-hours')
      ) {
        updateLobbyCountdown();
        updateLobbyPlayerCount(data.waiting_count);
        return;
      }

      document.body.classList.add('is-lobby');
      stopLobbyCountdown();
      lobbyCountdownTarget = startTimestamp;
      lobbyServerOffset = Date.parse(data.server_time) - Date.now();
      game.innerHTML = `
        <div class="lobby-home">
          <img class="game-logo lobby-logo" src="${config.logoUrl}" alt="Kuis Widyodaya">
          <section class="lobby-card">
            <h1>Total Hadiah Sesi Berikutnya</h1>
            <div class="lobby-prize">
              ${coinIcon}
              <strong>${Number(data.total_prize).toLocaleString('id-ID')}</strong>
            </div>
            <h2>Sesi Dimulai Dalam</h2>
            <div class="countdown">
              <span id="lobby-hours"></span><b>:</b>
              <span id="lobby-minutes"></span><b>:</b>
              <span id="lobby-seconds"></span>
            </div>
          </section>
          <p class="lobby-player-count" id="lobby-player-count">${Number(data.waiting_count || 0).toLocaleString('id-ID')} pemain sedang menunggu</p>
          <button class="reminder-button" type="button">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/></svg>
            Ingatkan Saya
          </button>
        </div>`;
      updateLobbyCountdown();
      updateLobbyPlayerCount(data.waiting_count);
      lobbyCountdownTimer = setInterval(updateLobbyCountdown, 1000);
      fitGameViewport();
      return;
    }
    stopLobbyCountdown();
    document.body.classList.remove('is-lobby');
    const logoMarkup = `<img class="game-logo gameplay-logo" src="${config.logoUrl}" alt="Kuis Widyodaya">`;
    if (data.status === 'FINISHED') {
      const winner = player.is_winner === true;
      document.body.classList.toggle('is-winner', winner);
      const nextSessionLabel = data.next_session
        ? new Date(data.next_session.starts_at).toLocaleString('id-ID', {
          day: '2-digit',
          month: '2-digit',
          hour: '2-digit',
          minute: '2-digit'
        })
        : null;
      const nextSessionMarkup = data.next_session
        ? `<form class="next-session-reminder" method="post" action="${escapeHtml(config.joinUrlTemplate.replace(/\/0\/join\/$/, `/${data.next_session.id}/join/`))}">
            <input type="hidden" name="csrfmiddlewaretoken" value="${escapeHtml(config.csrfToken)}">
            <span>Sesi Kuis berikutnya ${escapeHtml(nextSessionLabel)}</span>
            <button class="result-reminder-button" type="submit">Main Sekarang</button>
          </form>`
        : '<div class="next-session-reminder">Sesi berikutnya belum dijadwalkan</div>';
      const winnerMascotMarkup = `<img class="winner-mascot" src="${escapeHtml(config.winnerMascotUrl)}" alt="Maskot Kuis Widyodaya membawa piala">`;
      let content;
      if (winner) {
        content = `
          <div class="winner-results">
            ${logoMarkup}
            <section class="winner-card">
              <h2>SELAMAT! KAMU MENANG</h2>
              <div class="winner-prize">
                ${coinIcon}
                <strong>${Number(player.prize_earned).toLocaleString('id-ID')}</strong>
              </div>
            </section>
            <div class="winner-stats">
              <section>
                <strong>Total Hadiah</strong>
                <span>${Number(data.total_prize).toLocaleString('id-ID')} Koin</span>
              </section>
              <section>
                <strong>Total Pemenang</strong>
                <span>${Number(data.winners_count).toLocaleString('id-ID')} dari ${Number(data.total_players).toLocaleString('id-ID')} pemain</span>
              </section>
            </div>
            ${winnerMascotMarkup}
            ${nextSessionMarkup}
          </div>`;
      } else {
        document.body.classList.remove('is-winner');
        const survival = player.joined_late
          ? 'Kamu masuk terlambat dan menjadi penonton.'
          : (player.eliminated_on_question
            ? `Kamu bertahan sampai soal ${player.eliminated_on_question}.`
            : 'Kamu belum menjawab semua soal dengan benar.');
        const winnerShare = data.winners_count
          ? Math.floor(Number(data.total_prize) / data.winners_count)
          : 0;
        const consolationCard = player.eliminated_by_wrong_answer
          ? `<div class="consolation-card">
              <div class="consolation-gift"><img src="${escapeHtml(config.giftLogoUrl)}" alt="Hadiah koin"></div>
              <div class="consolation-copy">
                <p class="consolation-thanks">Terima kasih sudah bermain Kuis Widyodaya.</p>
                <div class="consolation-earned">
                  <span>Kamu mendapat</span>
                  <span class="consolation-amount">${coinIcon}<strong>${Number(player.prize_earned || 0).toLocaleString('id-ID')}</strong></span>
                </div>
              </div>
            </div>`
          : '';
        content = `
          <div class="eliminated-results">
            <div class="result-card eliminated-result">
              <p class="share-caption">Hadiah dibagikan rata kepada ${data.winners_count} pemenang</p>
              <div class="earned">${winnerShare.toLocaleString('id-ID')} ${coinIcon}</div>
              <p class="total-summary">Total hadiah ${Number(data.total_prize).toLocaleString('id-ID')} · ${data.total_players} pemain</p>
            </div>
            <h2 class="survival-message">${escapeHtml(survival)}</h2>
            ${consolationCard}
          </div>`;
      }
      game.innerHTML = winner ? content : `${logoMarkup}${content}${nextSessionMarkup}`;
      fitGameViewport();
      return;
    }

    document.body.classList.remove('is-winner');
    const active = player.status === 'ACTIVE';
    const remain = timerDeadlineMs === null
      ? 0
      : Math.max(0, (timerDeadlineMs - estimatedServerTime()) / 1000);
    const optionsRevealed = data.options_revealed !== false;
    const progress = data.question_total ? Array.from({length: data.question_total}, (_, i) =>
      `<i class="${i < data.question_number ? 'done' : ''}"></i>`).join('') : '';

    const options = (optionsRevealed ? Object.entries(data.options || {}) : []).map(([letter, text]) => {
      let classes = 'option';
      const selected = player.answer === letter;
      const revealing = data.phase === 'REVEAL' || data.status === 'FINISHED';
      const correct = revealing && letter === data.correct_option;
      const incorrectSelection = revealing && selected && player.answer_correct === false &&
        (active || player.eliminated_on_question === data.question_number);
      if (!active) classes += ' spectator-option';
      if (revealing) {
        if (correct) classes += ' correct';
        else if (incorrectSelection) classes += ' wrong';
      } else if (selected) {
        classes += ' selected';
      }
      return `<button class="${classes}" data-option="${letter}" ${!active || data.phase !== 'QUESTION' || player.answer ? 'disabled' : ''}>
        <span class="letter">${letter}</span><span>${escapeHtml(text)}</span>
        ${selected ? `<span class="answer-label">${revealing ? '' : lockIcon}Jawabanmu</span>` : ''}
        ${correct ? '<span class="check" aria-label="Jawaban benar">✓</span>' : ''}
        ${incorrectSelection ? '<span class="wrong-mark" aria-label="Jawaban salah">×</span>' : ''}
      </button>`;
    }).join('');

    const answeredWrong = player.eliminated_by_wrong_answer === true;
    const spectatorBanner = `<div class="status-banner spectator-banner${answeredWrong ? ' eliminated-banner' : ''}">
          <div class="spectator-title${answeredWrong ? ' eliminated-title' : ''}">
            ${answeredWrong
              ? '<span class="eliminated-icon" aria-hidden="true">×</span>'
              : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6S2 12 2 12Z"></path><circle cx="12" cy="12" r="2.5"></circle></svg>'}
            <strong>${answeredWrong ? 'Jawabanmu Salah' : 'Mode Penonton'}</strong>
          </div>
          <div>${answeredWrong
            ? 'Kamu salah menjawab. Tonton kuis sampai akhir untuk dapat <strong>Koin Widyodaya/Voucher!</strong>'
            : player.joined_late
              ? 'Kamu Terlambat! Datang sebelum sesi berikutnya dimulai untuk bermain Kuis'
              : 'Tonton sampai akhir kuis untuk dapat <strong>Koin Widyodaya/Voucher</strong>'}</div>
        </div>`;
    const explanationBanner = data.phase === 'REVEAL' && data.explanation
      ? `<div class="explanation-banner" role="status">
          <span class="explanation-info" aria-hidden="true">i</span>
          <span class="explanation-bulb" aria-hidden="true">💡</span>
          <span class="explanation-copy">${escapeHtml(data.explanation)}</span>
        </div>`
      : '';

    game.innerHTML = `${logoMarkup}
      <div class="top-panel ${active ? '' : 'spectator-panel'}">
        <div>Pemain Saat Ini<strong>${data.active_count}</strong></div>
        <div>Potensi Koinmu<strong>${coinIcon}${Number(data.potential_prize || data.total_prize).toLocaleString('id-ID')}</strong></div>
      </div>
      ${!active ? spectatorBanner : ''}
      <div class="question-progress">${progress}</div>
      <div class="question-meta"><span>Soal ${data.question_number}/${data.question_total}</span><span>${data.phase === 'REVEAL' ? 'PEMBAHASAN' : 'JAWAB SEKARANG'}</span></div>
      <section class="question-card">
        ${active && data.phase === 'QUESTION' ? `<div class="timer">
          <div class="timer-ring" id="timer">${Math.ceil(remain)}</div>
          <div class="timer-track"><i id="timer-bar" style="width:${Math.max(0, Math.min(100, remain * 10))}%"></i></div>
        </div>` : ''}
        ${explanationBanner}
        <h2>${escapeHtml(data.question || '')}</h2>
        ${!active ? `<div class="spectator-lock">${lockIcon}<strong>Hanya pemain aktif yang bisa menjawab</strong></div>` : ''}
        ${optionsRevealed
          ? `<div class="options">${options}</div>`
          : `<div class="options-hidden-message" role="status" aria-live="polite">
              <span class="options-ready-dots" aria-hidden="true"><i></i><i></i><i></i></span>
              <strong>Siap-siap pilih jawaban...</strong>
            </div>`}
        ${data.phase === 'REVEAL' || !active ? `<div class="next-question" id="next-question">${data.question_number >= data.question_total ? 'Sesi selesai dalam' : 'Soal berikutnya dalam'} <strong id="next-question-time">${Math.ceil(remain)}</strong> detik</div>` : ''}
      </section>`;

    fitGameViewport();
    document.querySelectorAll('.option:not(:disabled)').forEach(button => {
      button.addEventListener('click', () => submitAnswer(button.dataset.option, button));
    });
    startClientTimer();

    if (data.phase === 'REVEAL' && player.answer != null) {
      const sfxKey = `${data.session_id}-${data.question_number}-reveal`;
      if (sfxKey !== lastSfxKey) {
        lastSfxKey = sfxKey;
        if (player.answer_correct) playCorrect(); else playWrong();
      }
    }
  }

  function updateCurrentTimer() {
    if (timerDeadlineMs === null) return;
    const seconds = Math.max(0, (timerDeadlineMs - estimatedServerTime()) / 1000);
    const timer = document.getElementById('timer');
    const bar = document.getElementById('timer-bar');
    const nextTime = document.getElementById('next-question-time');
    if (timer) timer.textContent = Math.ceil(seconds);
    if (bar) {
      bar.style.width = `${Math.max(0, Math.min(100, seconds / timerDurationSeconds * 100))}%`;
    }
    if (nextTime) nextTime.textContent = Math.ceil(seconds);
    if (
      timerIsQuestionPhase &&
      isActivePlayer &&
      !countdownSoundPlayed &&
      seconds <= 3 &&
      seconds > 2
    ) {
      countdownSoundPlayed = true;
      playCountdown();
    }
  }

  function startClientTimer() {
    clearInterval(window.quizTimer);
    updateCurrentTimer();
    window.quizTimer = setInterval(updateCurrentTimer, 100);
  }

  function escapeHtml(value) {
    const div = document.createElement('div');
    div.textContent = value == null ? '' : String(value);
    return div.innerHTML;
  }

  fetchStatus();
  setInterval(fetchStatus, 1000);
})();
