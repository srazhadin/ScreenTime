/**
 * Eye Care Studio & Rest Mini-Games (v4.4)
 * Evidence-based ophthalmic micro-breaks + interactive canvas mini-games
 * + modular EyeVoiceEngine ready for future custom voice packs.
 */

const EYE_EXERCISES = {
  full: {
    id: 'full',
    title: 'Полный комплекс',
    duration: 140,
    tag: '2 мин 20 сек',
    desc: 'Моргание → Восьмёрка → Ловец взгляда → 20-20-20 → Пальминг и дыхание.',
    sequence: ['blink', 'figure8', 'saccades', 'nearfar', 'palming']
  },
  blink: {
    id: 'blink',
    title: 'Осознанное моргание',
    duration: 25,
    tag: 'Слёзная плёнка',
    desc: 'Полное смыкание век с паузой в 2 секунды увлажняет глаза и снимает жжение.'
  },
  figure8: {
    id: 'figure8',
    title: 'Восьмёрка ∞',
    duration: 30,
    tag: 'Мини-игра • Слежение',
    desc: 'Плавно следите глазами за сферой. Нажмите Пробел или кликните в момент золотой вспышки!'
  },
  saccades: {
    id: 'saccades',
    title: 'Ловец взгляда',
    duration: 30,
    tag: 'Мини-игра • Саккады',
    desc: 'Не поворачивая головы, переводите взгляд на светлячков по краям экрана и ловите кликом или Пробелом.'
  },
  nearfar: {
    id: 'nearfar',
    title: 'Вдаль — Вблизь (20-20-20)',
    duration: 25,
    tag: 'Аккомодация',
    desc: 'Чередуйте фокус на точке экрана и объекте за окном в 6+ метрах для снятия спазма.'
  },
  palming: {
    id: 'palming',
    title: 'Пальминг и дыхание',
    duration: 30,
    tag: 'Глубокий отдых',
    desc: 'Разогрейте ладони, прикройте глаза без давления и дышите в ритме 4-4-4.'
  }
};

const VOICE_CUES = {
  blink_start: 'Моргайте мягко и полностью. Закрывайте веки на две секунды.',
  figure8_start: 'Держите голову неподвижно. Плавно следите глазами за светящейся сферой.',
  saccades_start: 'Ловите светлячков взглядом, не поворачивая головы.',
  nearfar_near: 'Сфокусируйтесь на кольце в центре экрана.',
  nearfar_far: 'Теперь посмотрите вдаль, в окно, минимум на шесть метров.',
  palming_rub: 'Энергично потрите ладони друг о друга пять секунд.',
  palming_cover: 'Закройте глаза и прикройте веки тёплыми ладонями без давления.',
  breath_in: 'Спокойный вдох.',
  breath_hold: 'Задержка.',
  breath_out: 'Плавный выдох.',
  session_done: 'Отлично! Разминка для глаз завершена.'
};

class EyeVoiceEngine {
  constructor() {
    this.mode = 'chime'; // 'chime' | 'voice' | 'mute'
    this.voicePack = 'builtin_ru'; // Future: 'elena_ru', 'calm_en', etc. -> ui/audio/voices/<pack>/<cueId>.mp3
    this._audioCtx = null;
  }

  setMode(mode) {
    if (!['chime', 'voice', 'mute'].includes(mode)) return;
    this.mode = mode;
    if (mode === 'mute') this.stop();
  }

  _ensureCtx() {
    if (!this._audioCtx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) this._audioCtx = new AC();
    }
    if (this._audioCtx && this._audioCtx.state === 'suspended') {
      this._audioCtx.resume().catch(() => {});
    }
    return this._audioCtx;
  }

  playChime(freq = 528, durationSec = 0.45, gainVal = 0.08) {
    if (this.mode === 'mute') return;
    try {
      const ctx = this._ensureCtx();
      if (!ctx) return;
      const now = ctx.currentTime;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(freq, now);
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.exponentialRampToValueAtTime(gainVal, now + 0.04);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + durationSec);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + durationSec + 0.02);
    } catch (_) {}
  }

  speakCue(cueId, fallbackText = '') {
    if (this.mode === 'mute') return;
    this.playChime(528, 0.4, 0.06);
    if (this.mode !== 'voice') return;

    const text = VOICE_CUES[cueId] || fallbackText;
    if (!text) return;
    try {
      if ('speechSynthesis' in window) {
        window.speechSynthesis.cancel();
        const utt = new SpeechSynthesisUtterance(text);
        utt.lang = 'ru-RU';
        utt.rate = 0.94;
        utt.pitch = 1.02;
        utt.volume = 0.85;
        window.speechSynthesis.speak(utt);
      }
    } catch (_) {}
  }

  stop() {
    try {
      if ('speechSynthesis' in window) {
        window.speechSynthesis.cancel();
      }
    } catch (_) {}
  }
}

const eyeVoice = new EyeVoiceEngine();

const eyeState = {
  selectedMode: 'full',
  running: false,
  paused: false,
  rafId: null,
  lastTickMs: 0,
  elapsedSec: 0,
  totalSec: 140,
  stepIdx: 0,
  stepElapsedSec: 0,
  score: 0,
  combo: 0,
  // Interactive mini-game state
  fig8FlashUntil: 0,
  fig8NextFlashAt: 4.5,
  fig8CaughtThisFlash: false,
  target: null, // {x, y, r, bornAt}
  particles: [],
  lastCueTag: ''
};

async function initEyeCareView() {
  renderEyeExercisesGrid();
  updateEyeVoiceButtons();
  updateEyeArenaPreview();
  await loadEyeStats();
}

async function loadEyeStats() {
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.get_eye_stats) return;
  try {
    const s = await window.pywebview.api.get_eye_stats();
    const todayEl = document.getElementById('eyeStatToday');
    const streakEl = document.getElementById('eyeStatStreak');
    const bestEl = document.getElementById('eyeStatBest');
    if (todayEl) todayEl.textContent = `${s.today_count || 0}`;
    if (streakEl) streakEl.textContent = `${s.streak_days || 0} дн.`;
    if (bestEl) bestEl.textContent = `${s.best_score || 0}`;
  } catch (err) {
    console.error('Failed to load eye stats:', err);
  }
}

function setEyeVoiceMode(mode) {
  eyeVoice.setMode(mode);
  updateEyeVoiceButtons();
  if (mode !== 'mute') {
    eyeVoice.playChime(660, 0.35, 0.06);
  }
}

function updateEyeVoiceButtons() {
  ['chime', 'voice', 'mute'].forEach(m => {
    const btn = document.getElementById(`btnEyeAudio_${m}`);
    if (btn) btn.classList.toggle('active', eyeVoice.mode === m);
  });
}

function selectEyeExercise(modeId) {
  if (!EYE_EXERCISES[modeId]) return;
  if (eyeState.running) stopEyeCareSession(false);
  eyeState.selectedMode = modeId;
  renderEyeExercisesGrid();
  updateEyeArenaPreview();
}

function renderEyeExercisesGrid() {
  const grid = document.getElementById('eyeExercisesGrid');
  if (!grid) return;
  grid.innerHTML = Object.values(EYE_EXERCISES).map(ex => `
    <button class="eyecare-mode-card ${eyeState.selectedMode === ex.id ? 'active' : ''}" onclick="selectEyeExercise('${ex.id}')">
      <div class="eyecare-card-top">
        <strong>${escapeHtml(ex.title)}</strong>
        <span class="apps-count-badge">${escapeHtml(ex.tag)}</span>
      </div>
      <p class="kpi-sub" style="margin:0;text-align:left;">${escapeHtml(ex.desc)}</p>
    </button>
  `).join('');
}

function getEyeStepsList() {
  const ex = EYE_EXERCISES[eyeState.selectedMode] || EYE_EXERCISES.full;
  if (ex.sequence) {
    return ex.sequence.map(id => EYE_EXERCISES[id]);
  }
  return [ex];
}

function updateEyeArenaPreview() {
  const ex = EYE_EXERCISES[eyeState.selectedMode] || EYE_EXERCISES.full;
  const titleEl = document.getElementById('eyeHudTitle');
  const subEl = document.getElementById('eyeHudSub');
  const timerEl = document.getElementById('eyeHudTimer');
  const scoreEl = document.getElementById('eyeHudScore');
  if (titleEl) titleEl.textContent = ex.title;
  if (subEl) subEl.textContent = ex.desc;
  if (timerEl) timerEl.textContent = formatMmSs(ex.duration);
  if (scoreEl) scoreEl.textContent = '0';
  drawEyeCanvasIdle(ex.title);
}

function formatMmSs(sec) {
  const s = Math.max(0, Math.ceil(sec));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, '0')}:${String(r).padStart(2, '0')}`;
}

function startEyeCareSession() {
  const steps = getEyeStepsList();
  eyeState.running = true;
  eyeState.paused = false;
  eyeState.elapsedSec = 0;
  eyeState.totalSec = steps.reduce((acc, s) => acc + s.duration, 0);
  eyeState.stepIdx = 0;
  eyeState.stepElapsedSec = 0;
  eyeState.score = 0;
  eyeState.combo = 0;
  eyeState.fig8FlashUntil = 0;
  eyeState.fig8NextFlashAt = 4.0;
  eyeState.fig8CaughtThisFlash = false;
  eyeState.target = null;
  eyeState.particles = [];
  eyeState.lastCueTag = '';
  eyeState.lastTickMs = performance.now();

  updateEyeControlButtons();
  triggerStepStartCue(steps[0].id);

  if (eyeState.rafId) cancelAnimationFrame(eyeState.rafId);
  eyeState.rafId = requestAnimationFrame(tickEyeArena);
}

function togglePauseEyeCare() {
  if (!eyeState.running) return;
  eyeState.paused = !eyeState.paused;
  if (!eyeState.paused) {
    eyeState.lastTickMs = performance.now();
  }
  updateEyeControlButtons();
}

function skipEyeStep() {
  if (!eyeState.running) return;
  const steps = getEyeStepsList();
  if (eyeState.stepIdx < steps.length - 1) {
    const rem = Math.max(0, steps[eyeState.stepIdx].duration - eyeState.stepElapsedSec);
    eyeState.elapsedSec += rem;
    eyeState.stepIdx += 1;
    eyeState.stepElapsedSec = 0;
    eyeState.target = null;
    eyeState.lastCueTag = '';
    triggerStepStartCue(steps[eyeState.stepIdx].id);
  } else {
    finishEyeCareSession();
  }
}

function stopEyeCareSession(savePartial = false) {
  if (eyeState.rafId) {
    cancelAnimationFrame(eyeState.rafId);
    eyeState.rafId = null;
  }
  const wasRunning = eyeState.running;
  const elapsed = Math.round(eyeState.elapsedSec);
  const score = eyeState.score;
  eyeState.running = false;
  eyeState.paused = false;
  eyeVoice.stop();
  updateEyeControlButtons();
  updateEyeArenaPreview();

  if (savePartial && wasRunning && elapsed >= 10 && window.pywebview?.api?.save_eye_session) {
    window.pywebview.api.save_eye_session(eyeState.selectedMode, elapsed, score, false).then(() => loadEyeStats()).catch(() => {});
  }
}

async function finishEyeCareSession() {
  if (eyeState.rafId) {
    cancelAnimationFrame(eyeState.rafId);
    eyeState.rafId = null;
  }
  eyeState.running = false;
  eyeState.paused = false;
  updateEyeControlButtons();
  eyeVoice.speakCue('session_done');
  eyeVoice.playChime(784, 0.7, 0.09);

  if (window.pywebview?.api?.save_eye_session) {
    try {
      await window.pywebview.api.save_eye_session(eyeState.selectedMode, Math.round(eyeState.totalSec), eyeState.score, true);
      await loadEyeStats();
    } catch (_) {}
  }

  const titleEl = document.getElementById('eyeHudTitle');
  const subEl = document.getElementById('eyeHudSub');
  if (titleEl) titleEl.textContent = '✨ Разминка завершена!';
  if (subEl) subEl.textContent = `Глаза отдохнули. Набрано очков: ${eyeState.score}`;
  drawEyeCanvasIdle('Отличная работа!');
  if (typeof showToast === 'function') {
    showToast(`Разминка для глаз завершена (+${eyeState.score} очков)`);
  }
}

function updateEyeControlButtons() {
  const btnStart = document.getElementById('btnEyeStart');
  const btnPause = document.getElementById('btnEyePause');
  const btnSkip = document.getElementById('btnEyeSkip');
  const btnStop = document.getElementById('btnEyeStop');
  if (btnStart) btnStart.style.display = eyeState.running ? 'none' : 'inline-flex';
  if (btnPause) {
    btnPause.style.display = eyeState.running ? 'inline-flex' : 'none';
    btnPause.textContent = eyeState.paused ? '▶ Продолжить' : '⏸ Пауза';
  }
  if (btnSkip) btnSkip.style.display = (eyeState.running && getEyeStepsList().length > 1) ? 'inline-flex' : 'none';
  if (btnStop) btnStop.style.display = eyeState.running ? 'inline-flex' : 'none';
}

function triggerStepStartCue(stepId) {
  const map = {
    blink: 'blink_start',
    figure8: 'figure8_start',
    saccades: 'saccades_start',
    nearfar: 'nearfar_near',
    palming: 'palming_rub',
  };
  if (map[stepId]) eyeVoice.speakCue(map[stepId]);
}

function tickEyeArena(nowMs) {
  if (!eyeState.running) return;
  const dt = Math.min(0.1, Math.max(0, (nowMs - eyeState.lastTickMs) / 1000));
  eyeState.lastTickMs = nowMs;

  const steps = getEyeStepsList();
  if (!eyeState.paused) {
    eyeState.elapsedSec += dt;
    eyeState.stepElapsedSec += dt;

    const curStep = steps[eyeState.stepIdx];
    if (eyeState.stepElapsedSec >= curStep.duration) {
      if (eyeState.stepIdx < steps.length - 1) {
        eyeState.stepIdx += 1;
        eyeState.stepElapsedSec = 0;
        eyeState.target = null;
        eyeState.lastCueTag = '';
        triggerStepStartCue(steps[eyeState.stepIdx].id);
      } else {
        finishEyeCareSession();
        return;
      }
    }
  }

  const activeStep = steps[eyeState.stepIdx];
  const timerEl = document.getElementById('eyeHudTimer');
  const scoreEl = document.getElementById('eyeHudScore');
  const titleEl = document.getElementById('eyeHudTitle');
  const subEl = document.getElementById('eyeHudSub');
  const progEl = document.getElementById('eyeProgressFill');

  if (timerEl) timerEl.textContent = formatMmSs(Math.max(0, eyeState.totalSec - eyeState.elapsedSec));
  if (scoreEl) scoreEl.textContent = String(eyeState.score);
  if (titleEl) titleEl.textContent = `${activeStep.title}${steps.length > 1 ? ` (${eyeState.stepIdx + 1}/${steps.length})` : ''}`;
  if (subEl) subEl.textContent = activeStep.desc;
  if (progEl) progEl.style.width = `${Math.min(100, (eyeState.elapsedSec / Math.max(1, eyeState.totalSec)) * 100).toFixed(1)}%`;

  renderEyeCanvasFrame(activeStep.id, eyeState.stepElapsedSec, dt);
  eyeState.rafId = requestAnimationFrame(tickEyeArena);
}

function getEyeCanvasSize() {
  const canvas = document.getElementById('eyeCanvas');
  if (!canvas) return null;
  const rect = canvas.getBoundingClientRect();
  const w = Math.max(320, Math.round(rect.width || 720));
  const h = Math.max(220, Math.round(rect.height || 360));
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
  return { canvas, ctx: canvas.getContext('2d'), w, h };
}

function drawEyeCanvasIdle(headline) {
  const info = getEyeCanvasSize();
  if (!info) return;
  const { ctx, w, h } = info;
  ctx.fillStyle = '#070b12';
  ctx.fillRect(0, 0, w, h);

  const grad = ctx.createRadialGradient(w / 2, h / 2, 10, w / 2, h / 2, Math.max(w, h) * 0.45);
  grad.addColorStop(0, 'rgba(52, 199, 89, 0.14)');
  grad.addColorStop(1, 'rgba(7, 11, 18, 0)');
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, w, h);

  ctx.fillStyle = 'rgba(255,255,255,0.88)';
  ctx.font = '700 20px system-ui, -apple-system, sans-serif';
  ctx.textAlign = 'center';
  ctx.fillText(headline || 'Студия отдыха для глаз', w / 2, h / 2 - 6);
  ctx.fillStyle = 'rgba(255,255,255,0.55)';
  ctx.font = '500 13px system-ui, -apple-system, sans-serif';
  ctx.fillText('Нажмите «Начать разминку» — мягкие цвета без резких вспышек', w / 2, h / 2 + 20);
}

function spawnParticles(x, y, color = '#FFD60A') {
  for (let i = 0; i < 12; i++) {
    const ang = (Math.PI * 2 * i) / 12 + Math.random() * 0.3;
    const spd = 40 + Math.random() * 80;
    eyeState.particles.push({
      x, y,
      vx: Math.cos(ang) * spd,
      vy: Math.sin(ang) * spd,
      life: 0.55,
      color,
    });
  }
}

function renderEyeCanvasFrame(stepId, t, dt) {
  const info = getEyeCanvasSize();
  if (!info) return;
  const { ctx, w, h } = info;

  // Low-glare warm obsidian canvas
  ctx.fillStyle = stepId === 'palming' ? '#040507' : '#070b12';
  ctx.fillRect(0, 0, w, h);

  const cx = w / 2;
  const cy = h / 2;

  if (stepId === 'blink') {
    // 4s cycle: 1.8s open, 2.2s gentle closed hold
    const phase = t % 4.0;
    const closing = phase >= 1.8;
    const openness = closing ? Math.max(0.03, 1 - Math.min(1, (phase - 1.8) * 3.5)) : Math.min(1, phase * 3.5);
    const cueTag = closing ? 'close' : 'open';
    if (eyeState.lastCueTag !== cueTag) {
      eyeState.lastCueTag = cueTag;
      if (closing) eyeVoice.playChime(440, 0.3, 0.05);
    }

    // Soft eye outline
    ctx.save();
    ctx.strokeStyle = closing ? '#34C759' : '#64D2FF';
    ctx.lineWidth = 3;
    ctx.beginPath();
    const rx = 86;
    const ry = 42 * openness;
    ctx.moveTo(cx - rx, cy);
    ctx.quadraticCurveTo(cx, cy - ry * 1.8, cx + rx, cy);
    ctx.quadraticCurveTo(cx, cy + ry * 1.8, cx - rx, cy);
    ctx.stroke();

    if (openness > 0.25) {
      ctx.fillStyle = 'rgba(100, 210, 255, 0.22)';
      ctx.beginPath();
      ctx.arc(cx, cy, 20 * openness, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();

    ctx.fillStyle = 'rgba(255,255,255,0.88)';
    ctx.font = '700 18px system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(closing ? 'Плавно закройте глаза (2 сек)...' : 'Откройте и расслабьте взгляд', cx, cy + 88);
  } else if (stepId === 'figure8') {
    // Lemniscate of Bernoulli / Lissajous figure-8
    const ax = w * 0.34;
    const ay = h * 0.28;
    // Draw faint guide track
    ctx.strokeStyle = 'rgba(255,255,255,0.08)';
    ctx.lineWidth = 2;
    ctx.beginPath();
    for (let i = 0; i <= 120; i++) {
      const a = (i / 120) * Math.PI * 2;
      const px = cx + ax * Math.sin(a);
      const py = cy + ay * Math.sin(a * 2);
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.stroke();

    const speed = 1.05;
    const px = cx + ax * Math.sin(t * speed);
    const py = cy + ay * Math.sin(t * speed * 2);

    if (t >= eyeState.fig8NextFlashAt) {
      eyeState.fig8FlashUntil = t + 1.8;
      eyeState.fig8NextFlashAt = t + 4.8 + Math.random() * 1.5;
      eyeState.fig8CaughtThisFlash = false;
      eyeVoice.playChime(740, 0.25, 0.05);
    }
    const isGolden = t <= eyeState.fig8FlashUntil && !eyeState.fig8CaughtThisFlash;
    const color = isGolden ? '#FFD60A' : '#34C759';

    const g = ctx.createRadialGradient(px, py, 2, px, py, isGolden ? 34 : 24);
    g.addColorStop(0, color);
    g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(px, py, isGolden ? 34 : 24, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = '#ffffff';
    ctx.beginPath();
    ctx.arc(px, py, isGolden ? 10 : 7, 0, Math.PI * 2);
    ctx.fill();

    eyeState.target = { x: px, y: py, r: 28, isGolden };
    ctx.fillStyle = isGolden ? '#FFD60A' : 'rgba(255,255,255,0.65)';
    ctx.font = '600 13px system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(isGolden ? '✨ Золотая вспышка! Жмите Пробел или кликните по сфере!' : 'Следите только глазами • Голова неподвижна', cx, h - 20);
  } else if (stepId === 'saccades') {
    if (!eyeState.target || (t - eyeState.target.bornAt) > 3.2) {
      const marginX = 64;
      const marginY = 56;
      const corners = [
        [marginX, marginY],
        [w - marginX, marginY],
        [marginX, h - marginY],
        [w - marginX, h - marginY],
        [cx, marginY],
        [cx, h - marginY],
        [marginX, cy],
        [w - marginX, cy],
      ];
      const pick = corners[Math.floor(Math.random() * corners.length)];
      eyeState.target = { x: pick[0], y: pick[1], r: 22, bornAt: t };
    }
    const tg = eyeState.target;
    const pulse = 1 + 0.15 * Math.sin(t * 6);
    const g = ctx.createRadialGradient(tg.x, tg.y, 2, tg.x, tg.y, tg.r * 1.6 * pulse);
    g.addColorStop(0, '#FF9F0A');
    g.addColorStop(1, 'rgba(255, 159, 10, 0)');
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(tg.x, tg.y, tg.r * 1.6 * pulse, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = '#FFE680';
    ctx.beginPath();
    ctx.arc(tg.x, tg.y, 9, 0, Math.PI * 2);
    ctx.fill();

    ctx.fillStyle = 'rgba(255,255,255,0.65)';
    ctx.font = '600 13px system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(`Ловите светлячка кликом или Пробелом • Комбо: x${Math.max(1, eyeState.combo)}`, cx, h - 18);
  } else if (stepId === 'nearfar') {
    const cycle = t % 10.0;
    const isFar = cycle >= 5.0;
    const cueTag = isFar ? 'far' : 'near';
    if (eyeState.lastCueTag !== cueTag) {
      eyeState.lastCueTag = cueTag;
      eyeVoice.speakCue(isFar ? 'nearfar_far' : 'nearfar_near');
    }

    if (!isFar) {
      const r = 18 + Math.sin(t * 4) * 3;
      ctx.strokeStyle = '#0A84FF';
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.stroke();
      ctx.fillStyle = '#64D2FF';
      ctx.beginPath();
      ctx.arc(cx, cy, 5, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = 'rgba(255,255,255,0.9)';
      ctx.font = '700 17px system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('БЛИЗКО: сфокусируйтесь на точке в центре', cx, cy + 75);
    } else {
      ctx.strokeStyle = 'rgba(52, 199, 89, 0.45)';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.arc(cx, cy, 78 + Math.sin(t * 2) * 8, 0, Math.PI * 2);
      ctx.stroke();
      ctx.fillStyle = '#34C759';
      ctx.font = '700 18px system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('ВДАЛЬ (20-20-20): посмотрите в окно на 6+ метров', cx, cy - 4);
      ctx.fillStyle = 'rgba(255,255,255,0.6)';
      ctx.font = '500 13px system-ui, sans-serif';
      ctx.fillText('Услышите мягкий звук, когда пора вернуться к экрану', cx, cy + 24);
    }
  } else if (stepId === 'palming') {
    if (t < 5.0) {
      ctx.fillStyle = '#FF9F0A';
      ctx.font = '700 18px system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('Разогрейте ладони друг о друга...', cx, cy - 6);
      ctx.fillStyle = 'rgba(255,255,255,0.6)';
      ctx.font = '500 13px system-ui, sans-serif';
      ctx.fillText(`Осталось ${Math.ceil(5 - t)} сек`, cx, cy + 20);
    } else {
      const bt = (t - 5.0) % 12.0; // 4 in, 4 hold, 4 out
      let label = 'Спокойный вдох (4с)';
      let ratio = 0.5;
      let cue = 'in';
      if (bt < 4.0) {
        ratio = 0.45 + 0.55 * (bt / 4.0);
        label = 'Спокойный вдох (4с)';
        cue = 'in';
      } else if (bt < 8.0) {
        ratio = 1.0;
        label = 'Мягкая задержка (4с)';
        cue = 'hold';
      } else {
        ratio = 1.0 - 0.55 * ((bt - 8.0) / 4.0);
        label = 'Плавный выдох (4с)';
        cue = 'out';
      }
      if (eyeState.lastCueTag !== cue) {
        eyeState.lastCueTag = cue;
        if (cue === 'in') eyeVoice.speakCue(t < 7.0 ? 'palming_cover' : 'breath_in');
        else if (cue === 'out') eyeVoice.playChime(396, 0.4, 0.04);
      }

      const rad = 28 + 48 * ratio;
      const g = ctx.createRadialGradient(cx, cy, 4, cx, cy, rad);
      g.addColorStop(0, 'rgba(175, 82, 222, 0.45)');
      g.addColorStop(1, 'rgba(175, 82, 222, 0.0)');
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.arc(cx, cy, rad, 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = 'rgba(255,255,255,0.85)';
      ctx.font = '700 17px system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText(label, cx, cy + 95);
    }
  }

  // Update & draw catch particles
  for (let i = eyeState.particles.length - 1; i >= 0; i--) {
    const p = eyeState.particles[i];
    p.x += p.vx * dt;
    p.y += p.vy * dt;
    p.life -= dt;
    if (p.life <= 0) {
      eyeState.particles.splice(i, 1);
      continue;
    }
    ctx.globalAlpha = Math.max(0, p.life / 0.55);
    ctx.fillStyle = p.color;
    ctx.beginPath();
    ctx.arc(p.x, p.y, 3, 0, Math.PI * 2);
    ctx.fill();
    ctx.globalAlpha = 1;
  }
}

function handleEyeArenaAction(clickX = null, clickY = null) {
  if (!eyeState.running || eyeState.paused) return;
  const steps = getEyeStepsList();
  const activeStep = steps[eyeState.stepIdx];
  if (!activeStep || !eyeState.target) return;

  if (activeStep.id === 'figure8') {
    if (!eyeState.target.isGolden || eyeState.fig8CaughtThisFlash) return;
    if (clickX !== null && clickY !== null) {
      const dist = Math.hypot(clickX - eyeState.target.x, clickY - eyeState.target.y);
      if (dist > 64) return;
    }
    eyeState.fig8CaughtThisFlash = true;
    eyeState.combo += 1;
    eyeState.score += 25 + eyeState.combo * 5;
    eyeVoice.playChime(880, 0.25, 0.07);
    spawnParticles(eyeState.target.x, eyeState.target.y, '#FFD60A');
  } else if (activeStep.id === 'saccades') {
    if (clickX !== null && clickY !== null) {
      const dist = Math.hypot(clickX - eyeState.target.x, clickY - eyeState.target.y);
      if (dist > 48) return;
    }
    const reactMs = Math.max(150, Math.round((eyeState.stepElapsedSec - eyeState.target.bornAt) * 1000));
    eyeState.combo += 1;
    const bonus = reactMs < 900 ? 15 : 5;
    eyeState.score += 10 + bonus + Math.min(20, eyeState.combo * 2);
    eyeVoice.playChime(784, 0.2, 0.06);
    spawnParticles(eyeState.target.x, eyeState.target.y, '#FF9F0A');
    eyeState.target = null; // Spawn next immediately
  }
}

document.addEventListener('DOMContentLoaded', () => {
  const canvas = document.getElementById('eyeCanvas');
  if (canvas) {
    canvas.addEventListener('mousedown', (e) => {
      const rect = canvas.getBoundingClientRect();
      handleEyeArenaAction(e.clientX - rect.left, e.clientY - rect.top);
    });
  }
});

document.addEventListener('keydown', (e) => {
  if (e.code === 'Space' && typeof currentView !== 'undefined' && currentView === 'eyecare' && eyeState.running) {
    e.preventDefault();
    handleEyeArenaAction(null, null);
  }
});
