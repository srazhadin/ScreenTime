/**
 * iOS Screen Time UI Logic
 * Interacts with pywebview Python backend and renders Apple-style charts & lists.
 * High-performance, non-blocking UI with debouncing and canvas optimization.
 */

// Application State
const THEME_ORDER = ['dark', 'amoled', 'aurora', 'light'];
const THEME_LABELS = {
  dark: 'Obsidian',
  amoled: 'Midnight AMOLED',
  aurora: 'Aurora',
  light: 'iOS Light'
};

let currentView = 'day'; // 'day' | 'week' | 'focus' | 'restrictions' | 'analytics'
let currentTheme = 'dark';
let isMiniMode = false;
let livePollTimer = null;
let livePollMs = 2000;
let appsSubTab = 'apps'; // 'apps' or 'timeline'
let selectedDate = getTodayDateString();
let selectedCategoryFilter = null; // { id, name, color } or null
let currentData = null;
let currentTimelineData = null;
let currentAnalyticsData = null;
let currentFocusData = null;
let currentRestrictionsData = null;
let currentWeeklyDigest = null;
let currentSecurityStatus = { pin_enabled: false, strict_mode: false };
let currentFriendsData = null;
let currentPrivacyCatalog = null;
let privacyTab = 'apps';
let leaderboardSort = 'focus';
const FRIEND_AVATARS = ['🚀', '🦉', '🦊', '🐱', '⚡', '🎧', '💻', '🧠', '🔥', '🌟', '🎮', '☕'];
let pinModalState = null;
let selectedFocusMinutes = 25;
let selectedFocusMode = 'work';
let selectedFocusShieldCats = new Set(['games', 'entertainment']);
let selectedDowntimeCats = new Set(['games', 'entertainment']);
let liveStatus = null;
let isInitialized = false;
let isFetchingData = false;
let needsRefetch = false;
let isFetchingAnalytics = false;
let filterTimeout = null;
let mainChartBars = [];
let toastTimer = null;

// App Detail View State
let detailExe = null;
let detailPeriod = 'day'; // 'day' | 'week' | 'all'
let detailDate = getTodayDateString();
let currentDetailData = null;
let isFetchingDetail = false;
let needsRefetchDetail = false;
let detailSessionsVisibleLimit = 25;
let detailChartBars = [];
let profileChartBars = [];

function showToast(msg) {
  const el = document.getElementById('uiToast');
  if (!el || !msg) return;
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    el.classList.remove('show');
  }, 2600);
}

function toLocalDateString(d) {
  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

function getTodayDateString() {
  return toLocalDateString(new Date());
}

function escapeHtml(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function pluralizeRu(n, one, few, many) {
  const abs = Math.abs(Number(n) || 0) % 100;
  const n1 = abs % 10;
  if (abs > 10 && abs < 20) return many;
  if (n1 > 1 && n1 < 5) return few;
  if (n1 === 1) return one;
  return many;
}

function pad2(num) {
  return String(num).padStart(2, '0');
}

// Format seconds into human readable Russian string
function formatDuration(totalSeconds) {
  if (!totalSeconds || totalSeconds <= 0) return '0 мин';
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;

  if (hours > 0) {
    return `${hours} ч ${minutes.toString().padStart(2, '0')} мин`;
  }
  if (minutes > 0) {
    return `${minutes} мин ${seconds > 0 ? seconds + ' с' : ''}`;
  }
  return `${seconds} сек`;
}

function formatDurationShort(totalSeconds) {
  if (!totalSeconds || totalSeconds <= 0) return '0м';
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  if (hours > 0) {
    return `${hours}ч ${minutes}м`;
  }
  if (minutes > 0) {
    return `${minutes}м`;
  }
  return `${totalSeconds}с`;
}

function formatMMSS(totalSeconds) {
  const sec = Math.max(0, Math.floor(Number(totalSeconds) || 0));
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  return `${pad2(m)}:${pad2(s)}`;
}

// Format date into Russian label (e.g., "Сегодня, 2 ноября")
function formatDateLabel(dateStr) {
  if (!dateStr) return '';
  const [y, m, d] = dateStr.split('-').map(Number);
  const dateObj = new Date(y, m - 1, d);
  const todayStr = getTodayDateString();

  const months = [
    'января', 'февраля', 'марта', 'апреля', 'мая', 'июня',
    'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'
  ];

  const daysOfWeek = [
    'Воскресенье', 'Понедельник', 'Вторник', 'Среда', 'Четверг', 'Пятница', 'Суббота'
  ];

  if (dateStr === todayStr) {
    return `Сегодня, ${d} ${months[m - 1]}`;
  }

  const yest = new Date();
  yest.setDate(yest.getDate() - 1);
  if (dateStr === toLocalDateString(yest)) {
    return `Вчера, ${d} ${months[m - 1]}`;
  }

  return `${daysOfWeek[dateObj.getDay()]}, ${d} ${months[m - 1]}`;
}

function formatDateShort(dateStr) {
  if (!dateStr) return '';
  const [, m, d] = dateStr.split('-').map(Number);
  const months = ['янв.', 'фев.', 'мар.', 'апр.', 'мая', 'июн.', 'июл.', 'авг.', 'сен.', 'окт.', 'нояб.', 'дек.'];
  return `${d} ${months[m - 1] || ''}`;
}

// Sidebar View Switch
function switchView(view) {
  const validViews = ['day', 'week', 'focus', 'restrictions', 'analytics', 'friends', 'eyecare'];
  if (!validViews.includes(view)) view = 'day';

  if (currentView === 'eyecare' && view !== 'eyecare' && typeof stopEyeCareSession === 'function') {
    stopEyeCareSession(false);
  }

  if (detailExe) {
    detailExe = null;
    currentDetailData = null;
    const detEl = document.getElementById('appDetailView');
    if (detEl) detEl.style.display = 'none';
  }

  currentView = view;
  selectedCategoryFilter = null;

  const navMap = {
    day: 'navDay',
    week: 'navWeek',
    focus: 'navFocus',
    restrictions: 'navRestrictions',
    analytics: 'navAnalytics',
    friends: 'navFriends',
    eyecare: 'navEyeCare'
  };
  Object.entries(navMap).forEach(([k, id]) => {
    const el = document.getElementById(id);
    if (el) el.classList.toggle('active', k === view);
  });

  const overviewEl = document.getElementById('overviewView');
  const focusEl = document.getElementById('focusView');
  const restrEl = document.getElementById('restrictionsView');
  const analyticsEl = document.getElementById('analyticsView');
  const friendsEl = document.getElementById('friendsView');
  const eyecareEl = document.getElementById('eyecareView');

  if (overviewEl) overviewEl.style.display = (view === 'day' || view === 'week') ? 'flex' : 'none';
  if (focusEl) focusEl.style.display = (view === 'focus') ? 'flex' : 'none';
  if (restrEl) restrEl.style.display = (view === 'restrictions') ? 'flex' : 'none';
  if (analyticsEl) analyticsEl.style.display = (view === 'analytics') ? 'flex' : 'none';
  if (friendsEl) friendsEl.style.display = (view === 'friends') ? 'flex' : 'none';
  if (eyecareEl) eyecareEl.style.display = (view === 'eyecare') ? 'flex' : 'none';

  const stageEl = document.getElementById('contentStage');
  if (stageEl) stageEl.scrollTop = 0;

  if (view === 'focus') {
    loadFocusData();
    return;
  }
  if (view === 'restrictions') {
    loadRestrictions();
    return;
  }
  if (view === 'analytics') {
    loadAnalytics();
    return;
  }
  if (view === 'friends') {
    loadFriends();
    return;
  }
  if (view === 'eyecare') {
    if (typeof initEyeCareView === 'function') initEyeCareView();
    return;
  }

  const weekBar = document.getElementById('weekDaysBar');
  if (weekBar) weekBar.style.display = (view === 'week') ? 'grid' : 'none';

  const copyBtn = document.getElementById('btnCopyReport');
  if (copyBtn) copyBtn.style.display = (view === 'day') ? 'inline-flex' : 'none';

  const timelineTabBtn = document.getElementById('btnAppsTabTimeline');
  if (timelineTabBtn) {
    timelineTabBtn.style.display = (view === 'week') ? 'none' : 'inline-block';
  }
  if (view === 'week' && appsSubTab === 'timeline') {
    switchAppsSubTab('apps');
  }

  loadData();
}

// Date Navigation
function navigateDate(offset) {
  const [y, m, d] = selectedDate.split('-').map(Number);
  const dateObj = new Date(y, m - 1, d);

  if (currentView === 'day') {
    dateObj.setDate(dateObj.getDate() + offset);
  } else {
    dateObj.setDate(dateObj.getDate() + (offset * 7));
  }

  selectedDate = toLocalDateString(dateObj);
  document.getElementById('currentDateLabel').textContent = formatDateLabel(selectedDate);
  loadData();
}

function goToToday() {
  selectedDate = getTodayDateString();
  document.getElementById('currentDateLabel').textContent = formatDateLabel(selectedDate);
  loadData();
}

// Load Real Data from Python Backend with queuing lock
async function loadData() {
  if (currentView !== 'day' && currentView !== 'week') return;
  if (isFetchingData) {
    needsRefetch = true;
    return;
  }
  isFetchingData = true;
  needsRefetch = false;

  const todayStr = getTodayDateString();
  const isToday = (selectedDate === todayStr);
  const btnToday = document.getElementById('btnToday');
  if (btnToday) {
    btnToday.classList.toggle('is-hidden', isToday);
  }

  if (!window.pywebview || !window.pywebview.api) {
    isFetchingData = false;
    return;
  }

  try {
    if (currentView === 'day') {
      currentData = await window.pywebview.api.get_day_data(selectedDate);
    } else {
      currentData = await window.pywebview.api.get_week_data(selectedDate);
    }
    renderUI();
    if (appsSubTab === 'timeline' && currentView === 'day') {
      loadDayTimeline();
    }
  } catch (err) {
    console.error('Failed to load data:', err);
  } finally {
    isFetchingData = false;
    if (needsRefetch) {
      needsRefetch = false;
      loadData();
    }
  }
}

// Render Complete UI
function renderUI() {
  if (currentView === 'analytics') {
    if (currentAnalyticsData) renderAnalytics();
    return;
  }
  if (currentView === 'focus') {
    if (currentFocusData) renderFocusView();
    return;
  }
  if (currentView === 'restrictions') {
    if (currentRestrictionsData) renderRestrictions();
    return;
  }
  if (!currentData) return;

  if (currentView === 'day') {
    renderDayView();
  } else {
    renderWeekView();
  }

  renderTopSites(currentData.top_sites || []);
  renderAppsList(currentData.apps || []);
}

function renderTopSites(sites) {
  const card = document.getElementById('topSitesCard');
  const listEl = document.getElementById('topSitesList');
  const badgeEl = document.getElementById('topSitesCountBadge');
  if (!card || !listEl) return;

  if (!sites || sites.length === 0) {
    card.style.display = 'none';
    listEl.innerHTML = '';
    return;
  }

  card.style.display = 'flex';
  if (badgeEl) badgeEl.textContent = String(sites.length);
  listEl.innerHTML = '';

  const maxSec = Math.max(1, ...sites.map(s => s.seconds || 0));
  const frag = document.createDocumentFragment();
  sites.forEach(s => {
    const row = document.createElement('div');
    row.className = 'site-row';
    const relPct = Math.round(((s.seconds || 0) / maxSec) * 100);
    const col = s.color || '#007AFF';
    row.innerHTML = `
      <div class="site-row-top">
        <span class="site-name-wrap">
          <span class="site-dot" style="background-color:${escapeHtml(col)};"></span>
          <span class="site-name" title="${escapeHtml(s.name)}">${escapeHtml(s.name)}</span>
        </span>
        <span class="site-time">${formatDurationShort(s.seconds)} <span style="color:var(--text-secondary);font-weight:500;">(${s.percentage}%)</span></span>
      </div>
      <div class="site-bar-track">
        <div class="site-bar-fill" style="width:${relPct}%;background-color:${escapeHtml(col)};"></div>
      </div>
    `;
    frag.appendChild(row);
  });
  listEl.appendChild(frag);
}

// Render Day View
function renderDayView() {
  document.getElementById('currentDateLabel').textContent = formatDateLabel(selectedDate);
  document.getElementById('summaryCaption').textContent = 'ЭКРАННОЕ ВРЕМЯ ЗА ДЕНЬ';
  
  const totalSec = currentData.total_active_seconds || 0;
  document.getElementById('summaryBigTime').textContent = formatDuration(totalSec);

  // Idle notice
  const idleSec = currentData.total_idle_seconds || 0;
  const idleNotice = document.getElementById('summaryIdleNotice');
  if (idleSec > 0) {
    idleNotice.style.display = 'flex';
    document.getElementById('idleNoticeText').textContent = 
      `Отошел от ПК (клавиатура и мышь не использовались): ${formatDuration(idleSec)}`;
  } else {
    idleNotice.style.display = 'none';
  }

  // Daily Goal progress bar
  const goalWrap = document.getElementById('dailyGoalBarWrap');
  const goalMin = currentData.daily_goal_minutes || 0;
  if (goalWrap) {
    if (goalMin > 0) {
      const goalSec = goalMin * 60;
      const pct = Math.round((totalSec / goalSec) * 100);
      const barFill = document.getElementById('dailyGoalFill');
      document.getElementById('dailyGoalLabel').textContent = `Дневная цель: ${formatDuration(goalSec)}`;
      document.getElementById('dailyGoalPercent').textContent = `${pct}% (${formatDurationShort(totalSec)} / ${formatDurationShort(goalSec)})`;
      barFill.style.width = `${Math.min(100, pct)}%`;
      barFill.className = `daily-goal-fill${pct >= 100 ? ' exceeded' : (pct >= 80 ? ' warn' : '')}`;
      goalWrap.style.display = 'flex';
    } else {
      goalWrap.style.display = 'none';
    }
  }

  // Comparison pill
  renderComparison(currentData.diff_seconds, currentData.diff_percent);

  // Stacked Category Bar & Chips
  renderCategoryBreakdown(currentData.categories || [], totalSec);

  // Hourly Canvas Chart
  renderDayChart(currentData.hourly || {});
}

// Render Week View
function renderWeekView() {
  const startParts = (currentData.week_start || '').split('-');
  const endParts = (currentData.week_end || '').split('-');
  if (startParts.length === 3 && endParts.length === 3) {
    document.getElementById('currentDateLabel').textContent = 
      `${startParts[2]} ${getMonthShort(startParts[1])} – ${endParts[2]} ${getMonthShort(endParts[1])}`;
  } else {
    document.getElementById('currentDateLabel').textContent = 'Текущая неделя';
  }

  document.getElementById('summaryCaption').textContent = 'СРЕДНЕЕ В ДЕНЬ ЗА НЕДЕЛЮ';
  
  const avgSec = currentData.daily_average_seconds || 0;
  const totalSec = currentData.total_active_seconds || 0;
  document.getElementById('summaryBigTime').textContent = formatDuration(avgSec);

  const goalWrap = document.getElementById('dailyGoalBarWrap');
  if (goalWrap) goalWrap.style.display = 'none';

  // Idle notice
  const idleSec = currentData.total_idle_seconds || 0;
  const idleNotice = document.getElementById('summaryIdleNotice');
  idleNotice.style.display = 'flex';
  document.getElementById('idleNoticeText').textContent = 
    `Всего за неделю: ${formatDuration(totalSec)} • В режиме ожидания: ${formatDuration(idleSec)}`;

  // Comparison
  document.getElementById('summaryComparison').innerHTML = '';

  // Render Week Days Selector Pills
  renderWeekDaysBar(currentData.days || []);

  // Stacked Category Bar & Chips
  renderCategoryBreakdown(currentData.categories || [], totalSec);

  // Week Canvas Chart
  renderWeekChart(currentData.days || [], avgSec);
}

function getMonthShort(mStr) {
  const names = ['янв.', 'фев.', 'мар.', 'апр.', 'мая', 'июн.', 'июл.', 'авг.', 'сен.', 'окт.', 'нояб.', 'дек.'];
  return names[Number(mStr) - 1] || '';
}

// Render Comparison Pill
function renderComparison(diffSec, diffPct) {
  const compContainer = document.getElementById('summaryComparison');
  if (diffSec === undefined || diffSec === 0) {
    compContainer.innerHTML = '';
    return;
  }

  const isUp = diffSec > 0;
  const arrow = isUp ? '↑' : '↓';
  const cls = isUp ? 'up' : 'down';
  const sign = isUp ? '+' : '';
  const absHours = Math.abs(diffSec);

  compContainer.innerHTML = `
    <span class="comparison-pill ${cls}">
      ${arrow} ${sign}${diffPct}% (${formatDurationShort(absHours)}) со вчера
    </span>
  `;
}

// Render Week Days Bar Pills
function renderWeekDaysBar(days) {
  const bar = document.getElementById('weekDaysBar');
  bar.innerHTML = '';

  days.forEach(day => {
    const pill = document.createElement('div');
    pill.className = `day-pill ${day.is_selected ? 'active' : ''}`;
    pill.onclick = () => {
      selectedDate = day.date;
      switchView('day');
    };

    pill.innerHTML = `
      <span class="day-name">${day.short_day}</span>
      <span class="day-num">${day.day_number}</span>
      <span class="day-time">${day.active_seconds > 0 ? formatDurationShort(day.active_seconds) : '—'}</span>
    `;

    bar.appendChild(pill);
  });
}

// Render Category Stacked Bar and Clickable Filter Chips
function toggleCategoryFilter(cat) {
  if (selectedCategoryFilter && selectedCategoryFilter.id === cat.id) {
    selectedCategoryFilter = null;
  } else {
    selectedCategoryFilter = { id: cat.id, name: cat.name, color: cat.color };
  }
  if (currentData) {
    renderCategoryBreakdown(currentData.categories || [], currentData.total_active_seconds || 0);
    renderAppsList(currentData.apps || []);
  }
}

function clearCategoryFilter() {
  selectedCategoryFilter = null;
  if (currentData) {
    renderCategoryBreakdown(currentData.categories || [], currentData.total_active_seconds || 0);
    renderAppsList(currentData.apps || []);
  }
}

function renderCategoryBreakdown(categories, totalSec) {
  const stackedBar = document.getElementById('categoryStackedBar');
  const chipsRow = document.getElementById('categoryChipsRow');
  stackedBar.innerHTML = '';
  chipsRow.innerHTML = '';

  if (!categories || categories.length === 0 || totalSec === 0) {
    stackedBar.style.display = 'none';
    chipsRow.style.display = 'none';
    return;
  }

  stackedBar.style.display = 'flex';
  chipsRow.style.display = 'flex';

  categories.forEach(cat => {
    if (cat.seconds <= 0) return;

    // Segment
    const seg = document.createElement('div');
    seg.className = 'cat-segment';
    seg.style.width = `${cat.percentage}%`;
    seg.style.backgroundColor = cat.color;
    seg.style.cursor = 'pointer';
    seg.title = `${cat.name}: ${formatDuration(cat.seconds)} (${cat.percentage}%)`;
    seg.addEventListener('click', () => toggleCategoryFilter(cat));
    stackedBar.appendChild(seg);

    // Chip
    const isSel = selectedCategoryFilter && selectedCategoryFilter.id === cat.id;
    const chip = document.createElement('div');
    chip.className = `category-chip clickable${isSel ? ' selected' : ''}`;
    chip.innerHTML = `
      <span class="category-dot" style="background-color: ${cat.color};"></span>
      <span class="category-name">${escapeHtml(cat.name)}</span>
      <span class="category-chip-time">${formatDurationShort(cat.seconds)}</span>
    `;
    chip.addEventListener('click', () => toggleCategoryFilter(cat));
    chipsRow.appendChild(chip);
  });
}

// ========================================================
// iOS Bar Chart Rendering (Day View) - Optimized
// ========================================================
function renderDayChart(hourly) {
  const canvas = document.getElementById('screenTimeChart');
  const labelsRow = document.getElementById('chartLabelsRow');
  const tooltip = document.getElementById('mainChartTooltip');
  mainChartBars = [];
  if (tooltip) tooltip.style.display = 'none';

  const dpr = window.devicePixelRatio || 1;
  const rect = canvas.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return;

  const targetW = Math.round(rect.width * dpr);
  const targetH = Math.round(rect.height * dpr);

  if (canvas.width !== targetW || canvas.height !== targetH) {
    canvas.width = targetW;
    canvas.height = targetH;
  }
  
  const ctx = canvas.getContext('2d');
  ctx.save();
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, rect.width, rect.height);

  const hours = Array.from({ length: 24 }, (_, i) => i);
  const maxSec = Math.max(3600, ...hours.map(h => hourly[h]?.total || 0));

  // Subtle 60m Guideline
  ctx.strokeStyle = getComputedStyle(document.body).getPropertyValue('--list-divider') || 'rgba(255,255,255,0.06)';
  ctx.lineWidth = 1;
  ctx.setLineDash([4, 4]);

  const lineY60 = rect.height - (3600 / maxSec) * (rect.height - 24);
  if (lineY60 > 10 && lineY60 < rect.height - 10) {
    ctx.beginPath();
    ctx.moveTo(0, lineY60);
    ctx.lineTo(rect.width, lineY60);
    ctx.stroke();
  }

  ctx.setLineDash([]);

  // Bar rendering
  const totalBars = 24;
  const barSpacing = rect.width / totalBars;
  const barWidth = Math.max(4, barSpacing * 0.6);

  hours.forEach(h => {
    const data = hourly[h] || { total: 0, categories: {} };
    const hSec = data.total;
    const x = h * barSpacing + (barSpacing - barWidth) / 2;

    if (hSec > 0) {
      const barHeight = Math.max(4, (hSec / maxSec) * (rect.height - 24));
      const y = rect.height - barHeight - 4;

      let primaryCat = 'browsers';
      let maxCatSec = 0;
      for (const [c, s] of Object.entries(data.categories)) {
        if (s > maxCatSec) {
          maxCatSec = s;
          primaryCat = c;
        }
      }

      const color = getCategoryColor(primaryCat);
      ctx.fillStyle = color;

      roundRect(ctx, x, y, barWidth, barHeight, 3);
      ctx.fill();

      mainChartBars.push({
        x: h * barSpacing,
        w: barSpacing,
        top: y,
        cx: x + barWidth / 2,
        label: `${pad2(h)}:00–${pad2(h)}:59 • ${formatDuration(hSec)}`,
        date: null,
      });
    } else {
      ctx.fillStyle = getComputedStyle(document.body).getPropertyValue('--list-divider') || 'rgba(255,255,255,0.04)';
      roundRect(ctx, x, rect.height - 6, barWidth, 3, 1.5);
      ctx.fill();
    }
  });

  ctx.restore();

  labelsRow.innerHTML = `
    <span>00:00</span>
    <span>06:00</span>
    <span>12:00</span>
    <span>18:00</span>
    <span>23:59</span>
  `;
}

// ========================================================
// iOS Bar Chart Rendering (Week View) - Optimized
// ========================================================
function renderWeekChart(days, avgSec) {
  const canvas = document.getElementById('screenTimeChart');
  const labelsRow = document.getElementById('chartLabelsRow');
  const tooltip = document.getElementById('mainChartTooltip');
  mainChartBars = [];
  if (tooltip) tooltip.style.display = 'none';

  const dpr = window.devicePixelRatio || 1;
  const rect = canvas.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return;

  const targetW = Math.round(rect.width * dpr);
  const targetH = Math.round(rect.height * dpr);

  if (canvas.width !== targetW || canvas.height !== targetH) {
    canvas.width = targetW;
    canvas.height = targetH;
  }
  
  const ctx = canvas.getContext('2d');
  ctx.save();
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, rect.width, rect.height);

  const maxSec = Math.max(3600, avgSec * 1.3, ...days.map(d => d.active_seconds || 0));

  // Dashed Average Line
  if (avgSec > 0) {
    const avgY = rect.height - (avgSec / maxSec) * (rect.height - 30);
    ctx.strokeStyle = '#8E8E93';
    ctx.lineWidth = 1.2;
    ctx.setLineDash([4, 4]);

    ctx.beginPath();
    ctx.moveTo(0, avgY);
    ctx.lineTo(rect.width, avgY);
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.fillStyle = '#8E8E93';
    ctx.font = '10px -apple-system, BlinkMacSystemFont, sans-serif';
    ctx.fillText(`Среднее: ${formatDurationShort(avgSec)}`, 8, Math.max(12, avgY - 4));
  }

  // Draw 7 Day Bars
  const barSpacing = rect.width / 7;
  const barWidth = Math.min(32, barSpacing * 0.5);

  days.forEach((day, idx) => {
    const x = idx * barSpacing + (barSpacing - barWidth) / 2;
    const sec = day.active_seconds || 0;

    if (sec > 0) {
      const barHeight = Math.max(6, (sec / maxSec) * (rect.height - 30));
      const y = rect.height - barHeight - 4;

      ctx.fillStyle = day.is_selected ? '#007AFF' : '#5856D6';

      roundRect(ctx, x, y, barWidth, barHeight, 5);
      ctx.fill();

      mainChartBars.push({
        x: idx * barSpacing,
        w: barSpacing,
        top: y,
        cx: x + barWidth / 2,
        label: `${formatDateShort(day.date)} (${day.short_day}) • ${formatDuration(sec)}`,
        date: day.date,
      });
    } else {
      ctx.fillStyle = getComputedStyle(document.body).getPropertyValue('--list-divider') || 'rgba(255,255,255,0.06)';
      roundRect(ctx, x, rect.height - 8, barWidth, 4, 2);
      ctx.fill();
    }
  });

  ctx.restore();
  labelsRow.innerHTML = days.map(d => `<span>${d.short_day}</span>`).join('');
}

function setupMainChartHoverListeners() {
  const canvas = document.getElementById('screenTimeChart');
  const tooltip = document.getElementById('mainChartTooltip');
  if (!canvas || !tooltip) return;

  canvas.addEventListener('mousemove', (e) => {
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const hit = mainChartBars.find(b => mx >= b.x && mx <= b.x + b.w);
    if (hit) {
      tooltip.textContent = hit.label;
      tooltip.style.left = `${Math.max(70, Math.min(rect.width - 70, hit.cx))}px`;
      tooltip.style.top = `${Math.max(26, hit.top - 6)}px`;
      tooltip.style.display = 'block';
      canvas.style.cursor = hit.date ? 'pointer' : 'default';
    } else {
      tooltip.style.display = 'none';
      canvas.style.cursor = 'default';
    }
  });

  canvas.addEventListener('mouseleave', () => {
    tooltip.style.display = 'none';
    canvas.style.cursor = 'default';
  });

  canvas.addEventListener('click', (e) => {
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const hit = mainChartBars.find(b => mx >= b.x && mx <= b.x + b.w);
    if (hit && hit.date) {
      selectedDate = hit.date;
      switchView('day');
    }
  });
}

// Canvas Rounded Rectangle Helper
function roundRect(ctx, x, y, width, height, radius) {
  if (width < 2 * radius) radius = width / 2;
  if (height < 2 * radius) radius = height / 2;
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.arcTo(x + width, y, x + width, y + height, radius);
  ctx.arcTo(x + width, y + height, x, y + height, radius);
  ctx.arcTo(x, y + height, x, y, radius);
  ctx.arcTo(x, y, x + width, y, radius);
  ctx.closePath();
}

function getCategoryColor(catId) {
  const map = {
    browsers: '#007AFF',
    development: '#FF9500',
    social: '#34C759',
    entertainment: '#AF52DE',
    games: '#FF2D55',
    productivity: '#5856D6',
    system: '#8E8E93',
    other: '#64D2FF'
  };
  return map[catId] || '#64D2FF';
}

// ========================================================
// Apps List & Day Timeline Sub-Tab Rendering
// ========================================================
function buildAppIconHtml(icon, name, catColor) {
  if (icon) {
    return `<img src="${escapeHtml(icon)}" class="app-icon-img" alt="${escapeHtml(name)}" />`;
  }
  const letter = (name || 'A').charAt(0).toUpperCase();
  return `<div class="app-icon-fallback" style="background-color: ${catColor};">${escapeHtml(letter)}</div>`;
}

function renderAppsList(apps) {
  const listEl = document.getElementById('appsList');
  const emptyEl = document.getElementById('emptyState');
  const filterWrap = document.getElementById('activeCategoryFilterWrap');
  const query = (document.getElementById('appSearchInput').value || '').toLowerCase().trim();
  listEl.innerHTML = '';

  if (filterWrap) {
    if (selectedCategoryFilter) {
      filterWrap.style.display = 'flex';
      filterWrap.innerHTML = `
        <span><span class="category-dot" style="display:inline-block;margin-right:6px;background-color:${selectedCategoryFilter.color};"></span>Фильтр: ${escapeHtml(selectedCategoryFilter.name)}</span>
        <button class="filter-clear-btn" onclick="clearCategoryFilter()">Сбросить ✕</button>
      `;
    } else {
      filterWrap.style.display = 'none';
      filterWrap.innerHTML = '';
    }
  }

  const filtered = (apps || []).filter(app => {
    if (selectedCategoryFilter && app.category_id !== selectedCategoryFilter.id) {
      return false;
    }
    return (app.name || '').toLowerCase().includes(query) ||
           (app.exe || '').toLowerCase().includes(query) ||
           (app.category_name || '').toLowerCase().includes(query);
  });

  if (appsSubTab === 'apps') {
    document.getElementById('appsCountBadge').textContent = `${filtered.length} прилож.`;
  }

  if (filtered.length === 0) {
    emptyEl.style.display = 'block';
    return;
  }
  emptyEl.style.display = 'none';

  const maxSec = Math.max(1, ...filtered.map(a => a.seconds));
  const frag = document.createDocumentFragment();

  filtered.forEach(app => {
    const row = document.createElement('div');
    row.className = 'app-row';
    row.addEventListener('click', () => openAppDetail(app.exe));

    const relativePct = Math.round((app.seconds / maxSec) * 100);
    const catColor = app.category_color || getCategoryColor(app.category_id);
    const iconHtml = buildAppIconHtml(app.icon, app.name, catColor);

    const metaParts = [];
    metaParts.push(`<span class="app-meta-share">${app.percentage ?? 0}%</span>`);
    if (currentView === 'day') {
      if (app.first_time && app.last_time) {
        metaParts.push(`<span>• ${escapeHtml(app.first_time)}–${escapeHtml(app.last_time)}</span>`);
      }
      if (app.has_exact_sessions) {
        metaParts.push(`<span>• ${app.sessions_count} ${pluralizeRu(app.sessions_count, 'сессия', 'сессии', 'сессий')}</span>`);
      } else if (app.active_hours_count) {
        metaParts.push(`<span>• ${app.active_hours_count} активн. ч.</span>`);
      }
    } else {
      const daysCnt = app.active_days || 1;
      metaParts.push(`<span>• ${daysCnt} ${pluralizeRu(daysCnt, 'день', 'дня', 'дней')}</span>`);
      if (app.has_exact_sessions) {
        metaParts.push(`<span>• ${app.sessions_count} ${pluralizeRu(app.sessions_count, 'сессия', 'сессии', 'сессий')}</span>`);
      }
    }

    let limitPillHtml = '';
    if (currentView === 'day' && app.daily_limit_minutes > 0) {
      const limCls = app.limit_exceeded ? 'exceeded' : (app.limit_percent >= 80 ? 'warn' : '');
      const limLabel = app.limit_exceeded
        ? (selectedDate === getTodayDateString()
            ? '🔒 Заблокировано'
            : `Лимит ${formatDurationShort(app.daily_limit_minutes * 60)}!`)
        : `${formatDurationShort(app.seconds)} / ${formatDurationShort(app.daily_limit_minutes * 60)}`;
      limitPillHtml = `<span class="app-limit-pill ${limCls}">${escapeHtml(limLabel)}</span>`;
    }

    row.innerHTML = `
      <div class="app-row-left">
        <div class="app-icon-wrapper">
          ${iconHtml}
        </div>
        <div class="app-details">
          <div class="app-name-row">
            <span class="app-name">${escapeHtml(app.name)}</span>
            <span class="app-category-badge" style="color: ${catColor}; border: 1px solid ${catColor}33;">
              ${escapeHtml(app.category_name)}
            </span>
            ${limitPillHtml}
          </div>
          <div class="app-meta-line">
            ${metaParts.join(' ')}
          </div>
        </div>
      </div>

      <div class="app-row-right-wrap">
        <div class="app-row-right">
          <span class="app-time">${formatDuration(app.seconds)}</span>
          <div class="app-progress-bar">
            <div class="app-progress-fill" style="width: ${relativePct}%; background-color: ${catColor};"></div>
          </div>
        </div>
        <div class="app-row-chevron" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
            <polyline points="9 18 15 12 9 6"></polyline>
          </svg>
        </div>
      </div>
    `;

    frag.appendChild(row);
  });

  listEl.appendChild(frag);
}

function switchAppsSubTab(tab) {
  if (appsSubTab === tab) return;
  appsSubTab = tab;

  document.getElementById('btnAppsTabApps').classList.toggle('active', tab === 'apps');
  document.getElementById('btnAppsTabTimeline').classList.toggle('active', tab === 'timeline');

  const appsContainer = document.getElementById('appsSectionContainer');
  const timelineSection = document.getElementById('dayTimelineSection');
  const cardTitle = document.getElementById('appsCardTitle');

  if (tab === 'apps') {
    appsContainer.style.display = 'block';
    timelineSection.style.display = 'none';
    cardTitle.textContent = 'Самые используемые';
    if (currentData) renderAppsList(currentData.apps || []);
  } else {
    appsContainer.style.display = 'none';
    timelineSection.style.display = 'block';
    cardTitle.textContent = 'Хронология дня';
    loadDayTimeline();
  }
}

async function loadDayTimeline() {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    currentTimelineData = await window.pywebview.api.get_day_timeline(selectedDate);
    renderDayTimeline();
  } catch (err) {
    console.error('Failed to load timeline:', err);
  }
}

function renderDayTimeline() {
  const summaryEl = document.getElementById('timelineSummaryBar');
  const listEl = document.getElementById('dayTimelineList');
  const emptyEl = document.getElementById('timelineEmptyState');
  const query = (document.getElementById('appSearchInput').value || '').toLowerCase().trim();

  listEl.innerHTML = '';

  if (!currentTimelineData || !currentTimelineData.items || currentTimelineData.items.length === 0) {
    summaryEl.style.display = 'none';
    emptyEl.style.display = 'block';
    if (appsSubTab === 'timeline') {
      document.getElementById('appsCountBadge').textContent = '0 записей';
    }
    return;
  }

  const filtered = currentTimelineData.items.filter(item => {
    return (item.name || '').toLowerCase().includes(query) ||
           (item.exe || '').toLowerCase().includes(query) ||
           (item.window_title || '').toLowerCase().includes(query) ||
           (item.category_name || '').toLowerCase().includes(query);
  });

  if (appsSubTab === 'timeline') {
    document.getElementById('appsCountBadge').textContent = `${filtered.length} ${pluralizeRu(filtered.length, 'запись', 'записи', 'записей')}`;
  }

  const firstT = currentTimelineData.first_activity_time || '—';
  const lastT = currentTimelineData.last_activity_time || '—';
  const modeBadge = currentTimelineData.has_exact_sessions
    ? '<span class="mode-tag exact">Точные сессии</span>'
    : '<span class="mode-tag">Почасовые интервалы (история)</span>';

  summaryEl.style.display = 'flex';
  summaryEl.innerHTML = `
    <span>Первая активность: <strong>${escapeHtml(firstT)}</strong> • Последняя: <strong>${escapeHtml(lastT)}</strong> • Всего: <strong>${currentTimelineData.total_sessions}</strong></span>
    ${modeBadge}
  `;

  if (filtered.length === 0) {
    emptyEl.style.display = 'block';
    return;
  }
  emptyEl.style.display = 'none';

  const frag = document.createDocumentFragment();
  filtered.forEach(item => {
    const row = document.createElement('div');
    row.className = 'timeline-item';
    row.addEventListener('click', () => openAppDetail(item.exe));

    const catColor = item.category_color || getCategoryColor(item.category_id);
    const smallIconHtml = item.icon
      ? `<img src="${escapeHtml(item.icon)}" alt="${escapeHtml(item.name)}" />`
      : `<span>${escapeHtml((item.name || 'A').charAt(0).toUpperCase())}</span>`;

    const timeStart = item.is_hourly_fallback ? item.start_hm : (item.start_time || item.start_hm);
    const timeEnd = item.is_hourly_fallback ? item.end_hm : (item.end_time || item.end_hm);
    const titleStr = item.window_title ? escapeHtml(item.window_title) : escapeHtml(item.exe);

    row.innerHTML = `
      <div class="timeline-time-col">
        <span class="timeline-time-start">${escapeHtml(timeStart)}</span>
        <span class="timeline-time-end">до ${escapeHtml(timeEnd)}</span>
      </div>
      <div class="timeline-dot-rail">
        <span class="timeline-dot" style="background-color: ${catColor};"></span>
        <span class="timeline-line"></span>
      </div>
      <div class="timeline-content">
        <div class="timeline-app-row">
          <div class="timeline-app-icon" style="background-color: ${item.icon ? 'transparent' : catColor};">
            ${smallIconHtml}
          </div>
          <span class="timeline-app-name">${escapeHtml(item.name)}</span>
          <span class="app-category-badge" style="color: ${catColor}; border: 1px solid ${catColor}33;">
            ${escapeHtml(item.category_name)}
          </span>
        </div>
        <div class="timeline-title" title="${titleStr}">${titleStr}</div>
      </div>
      <div class="timeline-duration">${formatDuration(item.duration_seconds)}</div>
    `;

    frag.appendChild(row);
  });

  listEl.appendChild(frag);
}

function filterApps() {
  clearTimeout(filterTimeout);
  filterTimeout = setTimeout(() => {
    if (appsSubTab === 'timeline' && currentView === 'day') {
      renderDayTimeline();
    } else if (currentData) {
      renderAppsList(currentData.apps || []);
    }
  }, 100);
}

// ========================================================
// Live Real-Time Activity Monitoring
// ========================================================
let isPollingLive = false;
async function pollLiveStatus() {
  if (isPollingLive || document.hidden || !window.pywebview || !window.pywebview.api) return;
  isPollingLive = true;

  try {
    const status = await window.pywebview.api.get_live_status();
    updateLiveStatusBar(status);
  } catch (err) {
    // Silent fail
  } finally {
    isPollingLive = false;
  }
}

function ensureLivePollingInterval(ms) {
  if (livePollMs === ms && livePollTimer !== null) return;
  livePollMs = ms;
  if (livePollTimer !== null) {
    clearInterval(livePollTimer);
  }
  livePollTimer = setInterval(pollLiveStatus, livePollMs);
}

function updateLiveStatusBar(status) {
  if (!status) return;
  liveStatus = status;

  const bar = document.getElementById('liveStatusBar');
  const dot = document.getElementById('statusDot');
  const title = document.getElementById('liveStatusTitle');
  const sub = document.getElementById('liveStatusSub');
  const badge = document.getElementById('liveStatusBadge');
  const chevron = document.getElementById('liveStatusChevron');
  const adminBadge = document.getElementById('adminBadge');

  if (adminBadge) {
    adminBadge.style.display = status.is_admin ? 'inline-flex' : 'none';
  }

  const canOpenDetail = !status.is_paused && !status.is_idle && Boolean(status.exe);
  if (bar) bar.classList.toggle('clickable', canOpenDetail);
  if (chevron) chevron.style.display = canOpenDetail ? 'inline' : 'none';

  if (status.is_paused) {
    dot.className = 'status-indicator-dot paused';
    title.textContent = 'Трекинг приостановлен';
    sub.textContent = 'Время не записывается';
    badge.className = 'live-status-badge paused';
    badge.textContent = 'Пауза';
  } else if (status.is_idle) {
    dot.className = 'status-indicator-dot idle';
    title.textContent = `Отошёл (AFK • ${status.idle_seconds}с)`;
    sub.textContent = 'Бездействие мыши и клав.';
    badge.className = 'live-status-badge idle';
    badge.textContent = 'AFK';
  } else {
    dot.className = 'status-indicator-dot';
    title.textContent = status.name || status.exe || 'Рабочий стол';
    let subMsg = `Сессия: ${formatDurationShort(status.session_seconds)}`;
    if (status.smart_afk_active) {
      subMsg += ' • Видео/звонок активен';
      badge.className = 'live-status-badge smart-afk';
      badge.textContent = '🎧 Видео/Звук';
    } else {
      if (status.continuous_active_seconds && status.continuous_active_seconds >= 60) {
        subMsg += ` • Без перерыва ${formatDurationShort(status.continuous_active_seconds)}`;
      } else {
        subMsg += ' • Активно';
      }
      badge.className = 'live-status-badge';
      badge.textContent = 'Активен';
    }
    sub.textContent = subMsg;
  }

  // Quick pause buttons (Sidebar + Mini HUD)
  const quickBtn = document.getElementById('btnQuickPause');
  const quickLbl = document.getElementById('quickPauseLabel');
  if (quickBtn && quickLbl) {
    quickBtn.classList.toggle('paused', Boolean(status.is_paused));
    quickLbl.textContent = status.is_paused ? '▶ Продолжить' : '⏸ Пауза';
  }

  // Sidebar Restrictions badge
  const blkBadge = document.getElementById('navBlockedBadge');
  if (blkBadge) {
    const cnt = Number(status.blocked_count || 0);
    if (cnt > 0) {
      blkBadge.style.display = 'inline-block';
      blkBadge.textContent = String(cnt);
    } else {
      blkBadge.style.display = 'none';
    }
  }

  // Focus badges (Sidebar + Titlebar + Mini HUD)
  const f = status.focus || {};
  const isFocusActive = Boolean(f.active);
  const fText = isFocusActive ? formatMMSS(f.remaining_seconds) : '';
  const navFocusBadge = document.getElementById('navFocusBadge');
  if (navFocusBadge) {
    navFocusBadge.style.display = isFocusActive ? 'inline-block' : 'none';
    if (isFocusActive) navFocusBadge.textContent = fText;
  }
  const tbFocusPill = document.getElementById('titlebarFocusPill');
  const tbFocusText = document.getElementById('titlebarFocusText');
  if (tbFocusPill && tbFocusText) {
    tbFocusPill.style.display = isFocusActive ? 'inline-flex' : 'none';
    if (isFocusActive) {
      const prefix = f.mode === 'break' ? 'Перерыв' : 'Фокус';
      tbFocusText.textContent = `${prefix} ${fText}${f.paused ? ' (пауза)' : ''}`;
    }
  }

  // Mini HUD updates
  const miniDot = document.getElementById('miniStatusDot');
  if (miniDot) {
    miniDot.className = status.is_paused
      ? 'status-indicator-dot paused'
      : (status.is_idle ? 'status-indicator-dot idle' : 'status-indicator-dot');
  }
  const miniTodayEl = document.getElementById('miniTodayTime');
  if (miniTodayEl) miniTodayEl.textContent = formatDuration(status.today_total_seconds || 0);

  const miniPauseBtn = document.getElementById('btnMiniPauseTracking');
  if (miniPauseBtn) {
    miniPauseBtn.classList.toggle('paused', Boolean(status.is_paused));
    miniPauseBtn.textContent = status.is_paused ? '▶ Возобновить' : '⏸ Пауза';
  }

  const miniGoalWrap = document.getElementById('miniGoalWrap');
  const miniGoalMin = Number(status.daily_goal_minutes || 0);
  if (miniGoalWrap) {
    if (miniGoalMin > 0) {
      const pct = Math.round(((status.today_total_seconds || 0) / (miniGoalMin * 60)) * 100);
      const miniFill = document.getElementById('miniGoalFill');
      const miniPct = document.getElementById('miniGoalPct');
      if (miniFill) {
        miniFill.style.width = `${Math.min(100, pct)}%`;
        miniFill.className = `daily-goal-fill${pct >= 100 ? ' exceeded' : (pct >= 80 ? ' warn' : '')}`;
      }
      if (miniPct) miniPct.textContent = `${pct}%`;
      miniGoalWrap.style.display = 'flex';
    } else {
      miniGoalWrap.style.display = 'none';
    }
  }

  const miniAppEl = document.getElementById('miniActiveApp');
  const miniSessEl = document.getElementById('miniSessionTime');
  if (miniAppEl && miniSessEl) {
    if (status.is_paused) {
      miniAppEl.textContent = 'Трекинг на паузе';
      miniSessEl.textContent = '—';
    } else if (status.is_idle) {
      miniAppEl.textContent = 'Отошёл от ПК (AFK)';
      miniSessEl.textContent = `${status.idle_seconds}с`;
    } else {
      miniAppEl.textContent = status.name || status.exe || 'Рабочий стол';
      miniSessEl.textContent = formatDurationShort(status.session_seconds || 0);
    }
  }

  const miniFocusBar = document.getElementById('miniFocusBar');
  if (miniFocusBar) {
    miniFocusBar.style.display = isFocusActive ? 'flex' : 'none';
    if (isFocusActive) {
      const miniTimer = document.getElementById('miniFocusTimer');
      const miniFocusPause = document.getElementById('btnMiniFocusPause');
      if (miniTimer) miniTimer.textContent = `${f.mode === 'break' ? 'Перерыв' : 'Фокус'} • ${fText}`;
      if (miniFocusPause) miniFocusPause.textContent = f.paused ? '▶' : '⏸';
    }
  }

  if (currentView === 'focus' && typeof updateFocusTimerVisuals === 'function') {
    updateFocusTimerVisuals(f);
  }

  ensureLivePollingInterval((isFocusActive || isMiniMode) ? 1000 : 2000);
}

function openLiveAppDetail() {
  if (liveStatus && !liveStatus.is_paused && !liveStatus.is_idle && liveStatus.exe) {
    openAppDetail(liveStatus.exe);
  }
}

// ========================================================
// App Detail Drill-Down View
// ========================================================
function openAppDetail(exeName, preferredPeriod = null) {
  if (!exeName) return;
  detailExe = exeName;
  detailPeriod = preferredPeriod || ((currentView === 'week') ? 'week' : (currentView === 'analytics' ? 'all' : 'day'));
  detailDate = selectedDate;
  detailSessionsVisibleLimit = 25;

  ['overviewView', 'focusView', 'restrictionsView', 'analyticsView'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.style.display = 'none';
  });

  document.getElementById('appDetailView').style.display = 'flex';
  updateDetailPeriodButtons();
  const stageEl = document.getElementById('contentStage');
  if (stageEl) stageEl.scrollTop = 0;

  loadAppDetail();
}

function closeAppDetail() {
  if (!detailExe) return;
  detailExe = null;
  currentDetailData = null;

  document.getElementById('appDetailView').style.display = 'none';

  const overviewEl = document.getElementById('overviewView');
  const focusEl = document.getElementById('focusView');
  const restrEl = document.getElementById('restrictionsView');
  const analyticsEl = document.getElementById('analyticsView');

  if (overviewEl) overviewEl.style.display = (currentView === 'day' || currentView === 'week') ? 'flex' : 'none';
  if (focusEl) focusEl.style.display = (currentView === 'focus') ? 'flex' : 'none';
  if (restrEl) restrEl.style.display = (currentView === 'restrictions') ? 'flex' : 'none';
  if (analyticsEl) analyticsEl.style.display = (currentView === 'analytics') ? 'flex' : 'none';

  requestAnimationFrame(() => {
    if (currentView === 'focus') {
      loadFocusData();
    } else if (currentView === 'restrictions') {
      loadRestrictions();
    } else if (currentView === 'analytics') {
      loadAnalytics();
    } else {
      renderUI();
      loadData();
    }
  });
}

function updateDetailPeriodButtons() {
  document.getElementById('btnDetailDay').classList.toggle('active', detailPeriod === 'day');
  document.getElementById('btnDetailWeek').classList.toggle('active', detailPeriod === 'week');
  document.getElementById('btnDetailAll').classList.toggle('active', detailPeriod === 'all');
  document.getElementById('detailDateNav').style.display = (detailPeriod === 'all') ? 'none' : 'flex';
}

function switchDetailPeriod(period) {
  if (detailPeriod === period) return;
  detailPeriod = period;
  detailSessionsVisibleLimit = 25;
  updateDetailPeriodButtons();
  loadAppDetail();
}

function navigateDetailDate(offset) {
  const [y, m, d] = detailDate.split('-').map(Number);
  const dateObj = new Date(y, m - 1, d);

  if (detailPeriod === 'day') {
    dateObj.setDate(dateObj.getDate() + offset);
  } else if (detailPeriod === 'week') {
    dateObj.setDate(dateObj.getDate() + (offset * 7));
  }

  detailDate = toLocalDateString(dateObj);
  detailSessionsVisibleLimit = 25;
  loadAppDetail();
}

function goToDetailToday() {
  detailDate = getTodayDateString();
  detailSessionsVisibleLimit = 25;
  loadAppDetail();
}

function showMoreDetailSessions() {
  detailSessionsVisibleLimit += 30;
  if (currentDetailData) {
    renderDetailSessionsList(currentDetailData);
  }
}

async function loadAppDetail() {
  if (!detailExe) return;
  if (isFetchingDetail) {
    needsRefetchDetail = true;
    return;
  }
  isFetchingDetail = true;
  needsRefetchDetail = false;

  if (!window.pywebview || !window.pywebview.api) {
    isFetchingDetail = false;
    return;
  }

  try {
    currentDetailData = await window.pywebview.api.get_app_details(detailExe, detailPeriod, detailDate);
    if (detailExe) {
      renderAppDetail();
    }
  } catch (err) {
    console.error('Failed to load app details:', err);
  } finally {
    isFetchingDetail = false;
    if (needsRefetchDetail && detailExe) {
      needsRefetchDetail = false;
      loadAppDetail();
    }
  }
}

async function saveDetailOverride() {
  if (!detailExe || !window.pywebview || !window.pywebview.api) return;
  const catEl = document.getElementById('detailCategorySelect');
  const nameEl = document.getElementById('detailCustomNameInput');
  const customName = nameEl ? nameEl.value.trim() : '';
  const customCat = catEl ? catEl.value : '';
  try {
    await window.pywebview.api.set_app_override(detailExe, customName, customCat);
    showToast('Настройки приложения сохранены');
    loadAppDetail();
  } catch (err) {
    console.error('Failed to save override:', err);
  }
}

async function saveDetailLimit(pin = '') {
  if (!detailExe || !window.pywebview || !window.pywebview.api) return;
  const limEl = document.getElementById('detailLimitSelect');
  const wkndEl = document.getElementById('detailWeekendLimitSelect');
  const mins = Number(limEl ? limEl.value : 0);
  const wkndMins = wkndEl ? Number(wkndEl.value) : 0;
  try {
    const res = await window.pywebview.api.set_app_limit(detailExe, mins, wkndMins, pin);
    if (res && res.status === 'pin_required') {
      openPinVerifyModal('Введите PIN-код для изменения лимита приложения', async (enteredPin) => saveDetailLimit(enteredPin), () => loadAppDetail());
      return res;
    }
    if (res && (res.status === 'error' || res.status === 'locked')) {
      showToast(res.message || 'Не удалось установить лимит');
      loadAppDetail();
      return res;
    }
    if (res && res.is_blocked) {
      showToast('Лимит исчерпан — приложение заблокировано');
    } else {
      showToast(mins > 0 ? `Установлен лимит: ${formatDuration(mins * 60)}/день` : 'Лимит снят');
    }
    loadAppDetail();
    return res;
  } catch (err) {
    console.error('Failed to save limit:', err);
  }
}

async function extendDetailLimit(extraMins = 15, pin = '') {
  if (!detailExe || !window.pywebview || !window.pywebview.api) return;
  try {
    const res = await window.pywebview.api.extend_app_limit_today(detailExe, extraMins, pin);
    if (res && res.status === 'pin_required') {
      openPinVerifyModal(`Введите PIN-код, чтобы добавить +${extraMins} мин`, async (enteredPin) => extendDetailLimit(extraMins, enteredPin));
      return res;
    }
    if (res && res.status === 'ok') {
      showToast(`Добавлено +${extraMins} мин — приложение разблокировано`);
      loadAppDetail();
    } else {
      showToast((res && res.message) || 'Не удалось продлить лимит');
    }
    return res;
  } catch (err) {
    console.error('Failed to extend limit:', err);
  }
}

function removeDetailLimit() {
  const limEl = document.getElementById('detailLimitSelect');
  const wkndEl = document.getElementById('detailWeekendLimitSelect');
  if (limEl) limEl.value = '0';
  if (wkndEl) wkndEl.value = '0';
  saveDetailLimit();
}

function renderAppDetail() {
  const d = currentDetailData;
  if (!d) return;

  const catColor = d.category_color || getCategoryColor(d.category_id);

  // Hero card
  document.getElementById('detailAppIcon').innerHTML = buildAppIconHtml(d.icon, d.name, catColor);
  document.getElementById('detailAppName').textContent = d.name || d.exe;
  const catBadge = document.getElementById('detailAppCategory');
  catBadge.textContent = d.category_name || 'Другое';
  catBadge.style.color = catColor;
  catBadge.style.border = `1px solid ${catColor}33`;
  document.getElementById('detailAppExe').textContent = d.exe;

  // Manage controls (category, daily limit, custom display name)
  const catSelect = document.getElementById('detailCategorySelect');
  if (catSelect) catSelect.value = d.custom_category_id || d.category_id || 'other';

  const protectedNote = document.getElementById('detailProtectedNote');
  if (protectedNote) {
    protectedNote.style.display = d.is_protected ? 'block' : 'none';
  }

  const limSelect = document.getElementById('detailLimitSelect');
  if (limSelect) {
    limSelect.disabled = Boolean(d.is_protected);
    limSelect.querySelectorAll('option.custom-limit-opt').forEach(o => o.remove());
    const limVal = String(d.daily_limit_minutes || 0);
    if (d.daily_limit_minutes > 0 && !Array.from(limSelect.options).some(o => o.value === limVal)) {
      const opt = document.createElement('option');
      opt.className = 'custom-limit-opt';
      opt.value = limVal;
      opt.textContent = `${formatDuration(d.daily_limit_minutes * 60)} / день (продлён)`;
      limSelect.appendChild(opt);
    }
    limSelect.value = limVal;
  }

  const wkndLimSelect = document.getElementById('detailWeekendLimitSelect');
  if (wkndLimSelect) {
    wkndLimSelect.disabled = Boolean(d.is_protected);
    wkndLimSelect.value = String(d.weekend_limit_minutes || 0);
  }

  const hideFriendsChk = document.getElementById('chkDetailHideFromFriends');
  if (hideFriendsChk) {
    hideFriendsChk.checked = Boolean(d.is_hidden_from_friends);
  }

  const blockedBanner = document.getElementById('detailBlockedBanner');
  if (blockedBanner) {
    blockedBanner.style.display = d.is_blocked ? 'flex' : 'none';
    if (d.is_blocked) {
      const bTitle = document.getElementById('detailBlockedTitle');
      const bSub = document.getElementById('detailBlockedSub');
      const bAct = document.getElementById('detailBlockedActions');
      const reason = d.block_reason || 'daily_limit';
      if (reason === 'focus_mode') {
        if (bTitle) bTitle.textContent = '🎯 Заблокировано режимом Focus Shield';
        if (bSub) bSub.textContent = 'Приложение временно закрыто на время активной фокус-сессии.';
        if (bAct) bAct.style.display = 'none';
      } else if (reason === 'downtime') {
        if (bTitle) bTitle.textContent = '🌙 Тихие часы активны';
        if (bSub) bSub.textContent = 'Запуск ограничен расписанием отдыха в разделе «Ограничения».';
        if (bAct) bAct.style.display = 'none';
      } else if (reason === 'category_limit') {
        if (bTitle) bTitle.textContent = '📂 Дневной лимит категории исчерпан';
        if (bSub) bSub.textContent = 'Суммарное время категории достигло дневного лимита (до 00:00).';
        if (bAct) bAct.style.display = 'none';
      } else {
        if (bTitle) bTitle.textContent = '🔒 Приложение заблокировано — дневной лимит исчерпан';
        if (bSub) bSub.textContent = 'Запуск заблокирован системой до 00:00 при любых способах открытия.';
        if (bAct) bAct.style.display = 'flex';
      }
    }
  }

  const nameInput = document.getElementById('detailCustomNameInput');
  if (nameInput && document.activeElement !== nameInput) {
    nameInput.value = d.custom_name || d.name || '';
  }

  const limProgWrap = document.getElementById('detailLimitProgressWrap');
  if (limProgWrap) {
    if (d.daily_limit_minutes > 0) {
      const limSec = d.daily_limit_minutes * 60;
      const usedSec = d.today_seconds || 0;
      const pct = Math.round((usedSec / limSec) * 100);
      const fill = document.getElementById('detailLimitProgressFill');
      document.getElementById('detailLimitProgressLabel').textContent =
        `Сегодня использовано: ${formatDuration(usedSec)} из ${formatDuration(limSec)}`;
      document.getElementById('detailLimitProgressPct').textContent = `${pct}%`;
      fill.style.width = `${Math.min(100, pct)}%`;
      fill.className = `daily-goal-fill${pct >= 100 ? ' exceeded' : (pct >= 80 ? ' warn' : '')}`;
      limProgWrap.style.display = 'flex';
    } else {
      limProgWrap.style.display = 'none';
    }
  }

  // Date nav label
  const todayStr = getTodayDateString();
  const btnDetToday = document.getElementById('btnDetailToday');
  if (btnDetToday) {
    btnDetToday.classList.toggle('is-hidden', detailDate === todayStr);
  }
  if (detailPeriod === 'day') {
    document.getElementById('detailDateLabel').textContent = formatDateLabel(detailDate);
  } else if (detailPeriod === 'week') {
    const sp = (d.period_start || '').split('-');
    const ep = (d.period_end || '').split('-');
    if (sp.length === 3 && ep.length === 3) {
      document.getElementById('detailDateLabel').textContent = `${sp[2]} ${getMonthShort(sp[1])} – ${ep[2]} ${getMonthShort(ep[1])}`;
    } else {
      document.getElementById('detailDateLabel').textContent = 'Неделя';
    }
  }

  // KPI 1: Period Time & Delta
  const kpiLabel = document.getElementById('kpiPeriodLabel');
  kpiLabel.textContent = (detailPeriod === 'day') ? 'ВРЕМЯ ЗА ДЕНЬ' : (detailPeriod === 'week' ? 'ВРЕМЯ ЗА НЕДЕЛЮ' : 'ВРЕМЯ ЗА ВСЁ ВРЕМЯ');
  document.getElementById('kpiPeriodTime').textContent = formatDuration(d.period_seconds);
  document.getElementById('kpiPeriodSub').textContent = `${d.share_percent ?? 0}% от всего экранного времени`;

  const deltaEl = document.getElementById('kpiPeriodDelta');
  if (detailPeriod !== 'all' && d.diff_seconds !== undefined && d.diff_seconds !== 0) {
    const isUp = d.diff_seconds > 0;
    deltaEl.className = `comparison-pill ${isUp ? 'up' : 'down'}`;
    const pctText = d.prev_period_seconds > 0 ? `${isUp ? '+' : ''}${d.diff_percent}%` : (isUp ? '+' : '') + formatDurationShort(Math.abs(d.diff_seconds));
    deltaEl.textContent = `${isUp ? '↑' : '↓'} ${pctText}`;
    deltaEl.style.display = 'inline-block';
  } else {
    deltaEl.style.display = 'none';
  }

  // KPI 2: Sessions & Duration
  if (d.has_exact_sessions) {
    document.getElementById('kpiSessionsCount').textContent = `${d.sessions_count} ${pluralizeRu(d.sessions_count, 'сессия', 'сессии', 'сессий')}`;
    document.getElementById('kpiSessionsSub').textContent = d.sessions_count > 0
      ? `Средняя: ${formatDuration(d.avg_session_seconds)} • Макс: ${formatDuration(d.longest_session_seconds)}`
      : 'Сессии не зафиксированы';
  } else {
    document.getElementById('kpiSessionsCount').textContent = `${d.sessions_count} ${pluralizeRu(d.sessions_count, 'интервал', 'интервала', 'интервалов')}`;
    document.getElementById('kpiSessionsSub').textContent = d.sessions_count > 0
      ? `Макс за час: ${formatDuration(d.longest_session_seconds)} (почасовая история)`
      : 'Нет данных за период';
  }

  // KPI 3: Active Window Time & Peak Hour
  document.getElementById('kpiTimeWindow').textContent = (d.first_time && d.last_time)
    ? `${d.first_time} – ${d.last_time}`
    : '—';
  if (d.peak_hour !== null && d.peak_hour !== undefined && d.peak_hour_seconds > 0) {
    document.getElementById('kpiTimeWindowSub').textContent = `Пик: ${pad2(d.peak_hour)}:00–${pad2(d.peak_hour)}:59 (${formatDurationShort(d.peak_hour_seconds)})`;
  } else {
    document.getElementById('kpiTimeWindowSub').textContent = 'Пик активности не зафиксирован';
  }

  // KPI 4: All-time summary
  document.getElementById('kpiAllTime').textContent = formatDuration(d.all_time_seconds);
  let allSub = `${d.active_days_count} ${pluralizeRu(d.active_days_count, 'день', 'дня', 'дней')} • В среднем ${formatDurationShort(d.daily_average_seconds)}/д`;
  if (d.record_day_date && d.record_day_seconds > 0) {
    allSub += ` • Рекорд: ${formatDurationShort(d.record_day_seconds)} (${formatDateShort(d.record_day_date)})`;
  }
  document.getElementById('kpiAllTimeSub').textContent = allSub;

  // Render Charts (inside rAF so canvas layout measurements are guaranteed non-zero)
  requestAnimationFrame(() => {
    if (!detailExe) return;
    renderDetailChart(d, catColor);

    const profileCard = document.getElementById('detailHourlyProfileCard');
    if (detailPeriod === 'week' || detailPeriod === 'all') {
      profileCard.style.display = 'flex';
      renderHourlyProfileChart(d, catColor);
    } else {
      profileCard.style.display = 'none';
    }
  });

  // Render Window Titles
  renderDetailWindowsList(d, catColor);

  // Render Sessions Timeline
  renderDetailSessionsList(d, catColor);

  // Render Active Days (week / all)
  renderDetailDaysList(d, catColor);
}

function renderDetailChart(d, catColor) {
  const canvas = document.getElementById('appDetailChart');
  const labelsRow = document.getElementById('detailChartLabels');
  const titleEl = document.getElementById('detailChartTitle');
  const badgeEl = document.getElementById('detailChartBadge');

  detailChartBars = [];
  document.getElementById('detailChartTooltip').style.display = 'none';

  const dpr = window.devicePixelRatio || 1;
  const rect = canvas.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return;

  const targetW = Math.round(rect.width * dpr);
  const targetH = Math.round(rect.height * dpr);
  if (canvas.width !== targetW || canvas.height !== targetH) {
    canvas.width = targetW;
    canvas.height = targetH;
  }

  const ctx = canvas.getContext('2d');
  ctx.save();
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, rect.width, rect.height);

  const dividerColor = getComputedStyle(document.body).getPropertyValue('--list-divider') || 'rgba(255,255,255,0.06)';

  if (detailPeriod === 'day') {
    titleEl.textContent = 'Активность по часам';
    badgeEl.textContent = (d.peak_hour !== null && d.peak_hour_seconds > 0)
      ? `Пик: ${pad2(d.peak_hour)}:00 (${formatDurationShort(d.peak_hour_seconds)})`
      : formatDuration(d.period_seconds);

    const hourly = d.hourly || {};
    const hours = Array.from({ length: 24 }, (_, i) => i);
    const maxSec = Math.max(60, ...hours.map(h => hourly[h] || 0));

    // Reference max guideline
    ctx.strokeStyle = dividerColor;
    ctx.lineWidth = 1;
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(0, 14);
    ctx.lineTo(rect.width, 14);
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.fillStyle = '#8E8E93';
    ctx.font = '10px -apple-system, BlinkMacSystemFont, sans-serif';
    ctx.fillText(formatDurationShort(maxSec), 4, 11);

    const barSpacing = rect.width / 24;
    const barWidth = Math.max(5, barSpacing * 0.62);

    hours.forEach(h => {
      const sec = hourly[h] || 0;
      const x = h * barSpacing + (barSpacing - barWidth) / 2;

      if (sec > 0) {
        const barH = Math.max(5, (sec / maxSec) * (rect.height - 24));
        const y = rect.height - barH - 4;
        ctx.fillStyle = (h === d.peak_hour) ? catColor : `${catColor}CC`;
        roundRect(ctx, x, y, barWidth, barH, 3);
        ctx.fill();

        detailChartBars.push({
          x: h * barSpacing,
          w: barSpacing,
          top: y,
          cx: x + barWidth / 2,
          label: `${pad2(h)}:00–${pad2(h)}:59 • ${formatDuration(sec)}`,
          date: null,
        });
      } else {
        ctx.fillStyle = dividerColor;
        roundRect(ctx, x, rect.height - 6, barWidth, 3, 1.5);
        ctx.fill();
      }
    });

    labelsRow.innerHTML = '<span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>23:59</span>';
  } else {
    const days = d.daily || [];
    const isWeek = (detailPeriod === 'week');
    titleEl.textContent = isWeek ? 'Активность по дням недели' : 'Динамика за последние 14 дней';

    const activeValues = days.map(item => item.seconds || 0).filter(v => v > 0);
    const avgVal = activeValues.length > 0 ? Math.round(activeValues.reduce((a, b) => a + b, 0) / activeValues.length) : 0;
    badgeEl.textContent = avgVal > 0 ? `Среднее: ${formatDurationShort(avgVal)}/д` : 'Нет активности';

    const maxSec = Math.max(60, avgVal * 1.2, ...days.map(item => item.seconds || 0));

    if (avgVal > 0) {
      const avgY = rect.height - (avgVal / maxSec) * (rect.height - 28) - 4;
      ctx.strokeStyle = '#8E8E93';
      ctx.lineWidth = 1.1;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(0, avgY);
      ctx.lineTo(rect.width, avgY);
      ctx.stroke();
      ctx.setLineDash([]);

      ctx.fillStyle = '#8E8E93';
      ctx.font = '10px -apple-system, BlinkMacSystemFont, sans-serif';
      ctx.fillText(`Среднее: ${formatDurationShort(avgVal)}`, 6, Math.max(12, avgY - 4));
    }

    const count = Math.max(1, days.length);
    const barSpacing = rect.width / count;
    const barWidth = Math.min(34, Math.max(8, barSpacing * 0.56));

    days.forEach((day, idx) => {
      const sec = day.seconds || 0;
      const x = idx * barSpacing + (barSpacing - barWidth) / 2;

      if (sec > 0) {
        const barH = Math.max(6, (sec / maxSec) * (rect.height - 28));
        const y = rect.height - barH - 4;
        ctx.fillStyle = (isWeek && day.is_selected) ? '#007AFF' : catColor;
        roundRect(ctx, x, y, barWidth, barH, 4);
        ctx.fill();

        detailChartBars.push({
          x: idx * barSpacing,
          w: barSpacing,
          top: y,
          cx: x + barWidth / 2,
          label: `${formatDateShort(day.date)} (${day.short_day}) • ${formatDuration(sec)}`,
          date: day.date,
        });
      } else {
        ctx.fillStyle = dividerColor;
        roundRect(ctx, x, rect.height - 7, barWidth, 3, 1.5);
        ctx.fill();
      }
    });

    if (isWeek) {
      labelsRow.innerHTML = days.map(item => `<span>${escapeHtml(item.short_day)}</span>`).join('');
    } else {
      labelsRow.innerHTML = days.map((item, i) => `<span>${i % 2 === 0 || i === days.length - 1 ? escapeHtml(item.short_label) : ''}</span>`).join('');
    }
  }

  ctx.restore();
}

function renderHourlyProfileChart(d, catColor) {
  const canvas = document.getElementById('appHourlyProfileChart');
  const peakBadge = document.getElementById('detailProfilePeakBadge');
  profileChartBars = [];
  document.getElementById('profileChartTooltip').style.display = 'none';

  peakBadge.textContent = (d.peak_hour !== null && d.peak_hour_seconds > 0)
    ? `Чаще всего: ${pad2(d.peak_hour)}:00–${pad2(d.peak_hour)}:59 (${formatDurationShort(d.peak_hour_seconds)})`
    : 'Нет данных';

  const dpr = window.devicePixelRatio || 1;
  const rect = canvas.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return;

  const targetW = Math.round(rect.width * dpr);
  const targetH = Math.round(rect.height * dpr);
  if (canvas.width !== targetW || canvas.height !== targetH) {
    canvas.width = targetW;
    canvas.height = targetH;
  }

  const ctx = canvas.getContext('2d');
  ctx.save();
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, rect.width, rect.height);

  const dividerColor = getComputedStyle(document.body).getPropertyValue('--list-divider') || 'rgba(255,255,255,0.06)';
  const hourly = d.hourly || {};
  const hours = Array.from({ length: 24 }, (_, i) => i);
  const maxSec = Math.max(60, ...hours.map(h => hourly[h] || 0));

  const barSpacing = rect.width / 24;
  const barWidth = Math.max(5, barSpacing * 0.62);

  hours.forEach(h => {
    const sec = hourly[h] || 0;
    const x = h * barSpacing + (barSpacing - barWidth) / 2;

    if (sec > 0) {
      const barH = Math.max(4, (sec / maxSec) * (rect.height - 16));
      const y = rect.height - barH - 4;
      ctx.fillStyle = (h === d.peak_hour) ? catColor : `${catColor}AA`;
      roundRect(ctx, x, y, barWidth, barH, 3);
      ctx.fill();

      profileChartBars.push({
        x: h * barSpacing,
        w: barSpacing,
        top: y,
        cx: x + barWidth / 2,
        label: `${pad2(h)}:00–${pad2(h)}:59 • ${formatDuration(sec)}`,
      });
    } else {
      ctx.fillStyle = dividerColor;
      roundRect(ctx, x, rect.height - 6, barWidth, 3, 1.5);
      ctx.fill();
    }
  });

  ctx.restore();
}

function setupDetailChartHoverListeners() {
  const detailCanvas = document.getElementById('appDetailChart');
  const detailTooltip = document.getElementById('detailChartTooltip');

  if (detailCanvas && detailTooltip) {
    detailCanvas.addEventListener('mousemove', (e) => {
      const rect = detailCanvas.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const hit = detailChartBars.find(b => mx >= b.x && mx <= b.x + b.w);
      if (hit) {
        detailTooltip.textContent = hit.label;
        detailTooltip.style.left = `${Math.max(70, Math.min(rect.width - 70, hit.cx))}px`;
        detailTooltip.style.top = `${Math.max(26, hit.top - 6)}px`;
        detailTooltip.style.display = 'block';
        detailCanvas.style.cursor = hit.date ? 'pointer' : 'default';
      } else {
        detailTooltip.style.display = 'none';
        detailCanvas.style.cursor = 'default';
      }
    });

    detailCanvas.addEventListener('mouseleave', () => {
      detailTooltip.style.display = 'none';
      detailCanvas.style.cursor = 'default';
    });

    detailCanvas.addEventListener('click', (e) => {
      const rect = detailCanvas.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const hit = detailChartBars.find(b => mx >= b.x && mx <= b.x + b.w);
      if (hit && hit.date) {
        detailDate = hit.date;
        switchDetailPeriod('day');
      }
    });
  }

  const profileCanvas = document.getElementById('appHourlyProfileChart');
  const profileTooltip = document.getElementById('profileChartTooltip');

  if (profileCanvas && profileTooltip) {
    profileCanvas.addEventListener('mousemove', (e) => {
      const rect = profileCanvas.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const hit = profileChartBars.find(b => mx >= b.x && mx <= b.x + b.w);
      if (hit) {
        profileTooltip.textContent = hit.label;
        profileTooltip.style.left = `${Math.max(70, Math.min(rect.width - 70, hit.cx))}px`;
        profileTooltip.style.top = `${Math.max(24, hit.top - 6)}px`;
        profileTooltip.style.display = 'block';
      } else {
        profileTooltip.style.display = 'none';
      }
    });

    profileCanvas.addEventListener('mouseleave', () => {
      profileTooltip.style.display = 'none';
    });
  }
}

function renderDetailWindowsList(d, catColor) {
  const listEl = document.getElementById('detailWindowsList');
  const countEl = document.getElementById('detailWindowsCount');
  const windows = d.windows || [];

  countEl.textContent = `${windows.length} ${pluralizeRu(windows.length, 'окно', 'окна', 'окон')}`;
  listEl.innerHTML = '';

  if (windows.length === 0) {
    listEl.innerHTML = '<div class="detail-empty-inline">Названия окон или вкладок за выбранный период не зафиксированы.</div>';
    return;
  }

  const maxSec = Math.max(1, ...windows.map(w => w.seconds));
  const frag = document.createDocumentFragment();

  windows.forEach(w => {
    const row = document.createElement('div');
    row.className = 'window-row';
    const relPct = Math.round((w.seconds / maxSec) * 100);
    const titleSafe = escapeHtml(w.title);

    row.innerHTML = `
      <div class="window-row-top">
        <span class="window-title-text" title="${titleSafe}">${titleSafe}</span>
        <span class="window-row-meta">${formatDuration(w.seconds)} <span class="window-row-pct">(${w.percentage}%)</span></span>
      </div>
      <div class="window-bar-track">
        <div class="window-bar-fill" style="width: ${relPct}%; background-color: ${catColor};"></div>
      </div>
    `;
    frag.appendChild(row);
  });

  listEl.appendChild(frag);
}

function renderDetailSessionsList(d, catColor) {
  const listEl = document.getElementById('detailSessionsList');
  const badgeEl = document.getElementById('detailSessionsBadge');
  const modeTag = document.getElementById('detailSessionsModeTag');
  const moreBtn = document.getElementById('btnShowMoreSessions');

  const color = catColor || d.category_color || getCategoryColor(d.category_id);
  const sessions = d.sessions || [];

  listEl.innerHTML = '';
  modeTag.className = d.has_exact_sessions ? 'mode-tag exact' : 'mode-tag';
  modeTag.textContent = d.has_exact_sessions ? 'Точные сессии' : 'Почасовая сводка (история)';

  if (sessions.length === 0) {
    badgeEl.textContent = '0';
    moreBtn.style.display = 'none';
    listEl.innerHTML = '<div class="detail-empty-inline">За выбранный период нет зафиксированных интервалов.</div>';
    return;
  }

  const visible = sessions.slice(0, detailSessionsVisibleLimit);
  badgeEl.textContent = (sessions.length > visible.length)
    ? `${visible.length} из ${d.sessions_count}`
    : `${d.sessions_count}`;

  const maxSec = Math.max(1, ...sessions.map(s => s.duration_seconds));
  const frag = document.createDocumentFragment();

  visible.forEach(s => {
    const row = document.createElement('div');
    row.className = 'session-row';

    const relPct = Math.round((s.duration_seconds / maxSec) * 100);
    const timeRange = s.is_hourly_fallback
      ? `${s.start_hm}–${s.end_hm}`
      : `${s.start_time}–${s.end_time}`;
    const dateChip = (detailPeriod !== 'day' && s.date)
      ? `<span class="session-date-chip">${escapeHtml(formatDateShort(s.date))}</span>`
      : '';
    const titleSafe = s.window_title
      ? escapeHtml(s.window_title)
      : (s.is_hourly_fallback ? 'Суммарно за час' : 'Без заголовка окна');

    row.innerHTML = `
      <div class="session-left">
        <span class="session-time-badge">${dateChip}${escapeHtml(timeRange)}</span>
        <span class="session-title" title="${titleSafe}">${titleSafe}</span>
      </div>
      <div class="session-right">
        <span class="session-duration">${formatDuration(s.duration_seconds)}</span>
        <div class="session-bar-track">
          <div class="session-bar-fill" style="width: ${relPct}%; background-color: ${color};"></div>
        </div>
      </div>
    `;
    frag.appendChild(row);
  });

  listEl.appendChild(frag);

  const remaining = sessions.length - visible.length;
  if (remaining > 0) {
    moreBtn.style.display = 'block';
    moreBtn.textContent = `Показать ещё (${remaining})`;
  } else {
    moreBtn.style.display = 'none';
  }
}

function renderDetailDaysList(d, catColor) {
  const card = document.getElementById('detailDaysCard');
  const listEl = document.getElementById('detailDaysList');
  const countEl = document.getElementById('detailDaysCount');

  if (detailPeriod === 'day') {
    card.style.display = 'none';
    return;
  }

  card.style.display = 'flex';
  const days = d.active_days_list || [];
  countEl.textContent = `${days.length} ${pluralizeRu(days.length, 'день', 'дня', 'дней')}`;
  listEl.innerHTML = '';

  if (days.length === 0) {
    listEl.innerHTML = '<div class="detail-empty-inline">В этом периоде приложение не запускалось.</div>';
    return;
  }

  const maxSec = Math.max(1, ...days.map(item => item.seconds));
  const frag = document.createDocumentFragment();

  days.forEach(item => {
    const row = document.createElement('div');
    row.className = 'detail-day-row';
    row.addEventListener('click', () => {
      detailDate = item.date;
      switchDetailPeriod('day');
    });

    const relPct = Math.round((item.seconds / maxSec) * 100);
    const metaText = item.has_exact_sessions
      ? `${item.first_time}–${item.last_time} • ${item.sessions_count} ${pluralizeRu(item.sessions_count, 'сессия', 'сессии', 'сессий')}`
      : `${item.first_time}–${item.last_time} • ${item.sessions_count} активн. ч.`;

    row.innerHTML = `
      <div class="detail-day-left">
        <span class="detail-day-date">${escapeHtml(formatDateLabel(item.date))}</span>
        <span class="detail-day-meta">${escapeHtml(metaText)}</span>
      </div>
      <div class="detail-day-right">
        <div class="detail-day-bar-track">
          <div class="detail-day-bar-fill" style="width: ${relPct}%; background-color: ${catColor};"></div>
        </div>
        <span class="app-time">${formatDuration(item.seconds)}</span>
      </div>
    `;
    frag.appendChild(row);
  });

  listEl.appendChild(frag);
}

// ========================================================
// Analytics Dashboard View
// ========================================================
async function loadAnalytics() {
  if (isFetchingAnalytics) return;
  if (!window.pywebview || !window.pywebview.api) return;

  isFetchingAnalytics = true;
  try {
    const [analyticsRes, digestRes] = await Promise.all([
      window.pywebview.api.get_analytics(),
      window.pywebview.api.get_weekly_digest ? window.pywebview.api.get_weekly_digest() : Promise.resolve(null),
    ]);
    currentAnalyticsData = analyticsRes;
    currentWeeklyDigest = digestRes;
    renderAnalytics();
  } catch (err) {
    console.error('Failed to load analytics:', err);
  } finally {
    isFetchingAnalytics = false;
  }
}

function renderWeeklyDigest() {
  const card = document.getElementById('weeklyDigestCard');
  if (!card) return;
  const d = currentWeeklyDigest;
  if (!d) {
    card.style.display = 'none';
    return;
  }
  card.style.display = 'block';
  const periodEl = document.getElementById('digestPeriodBadge');
  const deltaEl = document.getElementById('digestDeltaPill');
  const statsEl = document.getElementById('digestStatsRow');
  const linesEl = document.getElementById('digestLines');

  if (periodEl) {
    periodEl.textContent = `${d.week_start || ''} — ${d.week_end || ''}`;
  }
  if (deltaEl) {
    const deltaPct = Number(d.diff_percent || 0);
    if (d.prev_week_seconds > 0) {
      deltaEl.style.display = 'inline-flex';
      deltaEl.className = 'comparison-pill ' + (deltaPct > 0 ? 'up' : (deltaPct < 0 ? 'down' : 'same'));
      deltaEl.textContent = deltaPct === 0 ? 'Как на прошлой неделе' : `${deltaPct > 0 ? '+' : ''}${deltaPct}% к прошлой`;
    } else {
      deltaEl.style.display = 'none';
    }
  }
  if (statsEl) {
    const topAppName = d.top_app && d.top_app.name ? d.top_app.name : '—';
    const topAppTime = d.top_app && d.top_app.seconds ? formatDurationShort(d.top_app.seconds) : '';
    const topSiteName = d.top_site && d.top_site.name ? d.top_site.name : '—';
    const topSiteTime = d.top_site && d.top_site.seconds ? formatDurationShort(d.top_site.seconds) : '';
    const bestDay = d.best_focus_day && d.best_focus_day.date
      ? `${d.best_focus_day.date} (${d.best_focus_day.focus_pct || 0}%)`
      : '—';
    statsEl.innerHTML = `
      <div class="digest-stat-box">
        <span class="digest-stat-label">Всего за 7 дней</span>
        <span class="digest-stat-val">${formatDurationShort(d.this_week_seconds || 0)}</span>
      </div>
      <div class="digest-stat-box">
        <span class="digest-stat-label">Топ приложение</span>
        <span class="digest-stat-val">${escapeHtml(topAppName)}${topAppTime ? ` • ${topAppTime}` : ''}</span>
      </div>
      <div class="digest-stat-box">
        <span class="digest-stat-label">Топ сайт</span>
        <span class="digest-stat-val">${escapeHtml(topSiteName)}${topSiteTime ? ` • ${topSiteTime}` : ''}</span>
      </div>
      <div class="digest-stat-box">
        <span class="digest-stat-label">Лучший фокус-день</span>
        <span class="digest-stat-val">${escapeHtml(bestDay)}</span>
      </div>
    `;
  }
  if (linesEl) {
    const lines = Array.isArray(d.summary_lines) ? d.summary_lines : [];
    linesEl.innerHTML = lines.map(txt => `<div class="digest-line-item">• ${escapeHtml(txt)}</div>`).join('');
  }
}

function renderAnalytics() {
  renderWeeklyDigest();
  const a = currentAnalyticsData;
  if (!a) return;

  // 1. Focus Score SVG Ring
  const score = Math.min(100, Math.max(0, Number(a.focus_score || 0)));
  const circumference = 2 * Math.PI * 40; // r = 40
  const ringEl = document.getElementById('focusRingProgress');
  if (ringEl) {
    ringEl.style.strokeDasharray = circumference.toFixed(2);
    ringEl.style.strokeDashoffset = (circumference * (1 - score / 100)).toFixed(2);
    ringEl.style.stroke = score >= 70 ? '#34C759' : (score >= 45 ? '#FF9500' : '#AF52DE');
  }
  document.getElementById('focusScoreValue').textContent = `${score}%`;
  document.getElementById('focusScoreLabel').textContent = a.focus_label || '—';

  const fb = a.focus_breakdown || {};
  document.getElementById('focusProdTime').textContent = formatDurationShort(fb.productive_seconds || 0);
  document.getElementById('focusNeutralTime').textContent = formatDurationShort((fb.browsers_other_seconds || 0) + (fb.social_seconds || 0));
  document.getElementById('focusLeisureTime').textContent = formatDurationShort(fb.leisure_seconds || 0);

  // 2. Chronotype & Streaks
  const ch = a.chronotype || {};
  document.getElementById('chronoEmoji').textContent = ch.emoji || '☀️';
  document.getElementById('chronoTitle').textContent = ch.title || 'Дневной ритм';
  document.getElementById('chronoDesc').textContent = ch.desc || '';
  document.getElementById('streakCurrent').textContent = `${a.current_streak_days || 0} ${pluralizeRu(a.current_streak_days || 0, 'день', 'дня', 'дней')}`;
  document.getElementById('streakLongest').textContent = `${a.longest_streak_days || 0} ${pluralizeRu(a.longest_streak_days || 0, 'день', 'дня', 'дней')}`;
  document.getElementById('weekdayVsWeekend').textContent =
    `Будни (средн.): ${formatDurationShort(a.weekday_avg_seconds || 0)} • Выходные (средн.): ${formatDurationShort(a.weekend_avg_seconds || 0)}`;

  // 3. Insights Grid
  const insightsEl = document.getElementById('analyticsInsightsGrid');
  insightsEl.innerHTML = '';
  const insights = a.insights || [];
  if (insights.length > 0) {
    insightsEl.style.display = 'grid';
    insights.forEach(item => {
      const card = document.createElement('div');
      card.className = 'insight-card';
      card.innerHTML = `
        <span class="insight-icon">${escapeHtml(item.icon || '✨')}</span>
        <div>
          <div class="insight-title">${escapeHtml(item.title)}</div>
          <div class="insight-text">${escapeHtml(item.text)}</div>
        </div>
      `;
      insightsEl.appendChild(card);
    });
  } else {
    insightsEl.style.display = 'none';
  }

  // 3b. Achievements Grid
  renderAchievements(a.achievements || []);

  // 4. 6-Week Activity Heatmap
  const summaryText = `Всего: ${formatDuration(a.total_all_time_seconds || 0)} за ${a.total_days_tracked || 0} ${pluralizeRu(a.total_days_tracked || 0, 'день', 'дня', 'дней')} • Среднее: ${formatDurationShort(a.daily_average_seconds || 0)}/д`;
  document.getElementById('analyticsTotalSummary').textContent = summaryText;

  const gridEl = document.getElementById('heatmapGrid');
  const tooltipEl = document.getElementById('heatmapTooltip');
  gridEl.innerHTML = '';
  if (tooltipEl) tooltipEl.style.display = 'none';

  const frag = document.createDocumentFragment();
  (a.heatmap || []).forEach(cell => {
    const div = document.createElement('div');
    div.className = `heatmap-cell level-${cell.level}${cell.is_today ? ' today' : ''}${cell.is_future ? ' future' : ''}`;
    div.textContent = String(cell.day_number);

    if (!cell.is_future) {
      div.addEventListener('mouseenter', () => {
        if (!tooltipEl) return;
        const label = cell.seconds > 0
          ? `${formatDateLabel(cell.date)} • ${formatDuration(cell.seconds)}`
          : `${formatDateLabel(cell.date)} • Нет активности`;
        tooltipEl.textContent = label;
        const parentRect = gridEl.parentElement.getBoundingClientRect();
        const cellRect = div.getBoundingClientRect();
        const cx = cellRect.left - parentRect.left + cellRect.width / 2;
        const top = cellRect.top - parentRect.top - 6;
        tooltipEl.style.left = `${Math.max(85, Math.min(parentRect.width - 85, cx))}px`;
        tooltipEl.style.top = `${Math.max(24, top)}px`;
        tooltipEl.style.display = 'block';
      });
      div.addEventListener('mouseleave', () => {
        if (tooltipEl) tooltipEl.style.display = 'none';
      });
      div.addEventListener('click', () => {
        selectedDate = cell.date;
        switchView('day');
      });
    }
    frag.appendChild(div);
  });
  gridEl.appendChild(frag);

  // 5. Active Limits Today
  const limList = document.getElementById('analyticsLimitsList');
  const limCount = document.getElementById('analyticsLimitsCount');
  const limits = a.active_limits || [];
  limCount.textContent = `${limits.length}`;
  limList.innerHTML = '';

  if (limits.length === 0) {
    limList.innerHTML = '<div class="detail-empty-inline">Лимиты ещё не заданы. Нажмите на любое приложение в списке, чтобы задать дневной лимит времени.</div>';
  } else {
    limits.forEach(lim => {
      const row = document.createElement('div');
      row.className = 'limit-overview-row';
      row.addEventListener('click', () => openAppDetail(lim.exe, 'day'));

      const limSec = lim.daily_limit_minutes * 60;
      const pct = Math.round(lim.percent || 0);
      const fillCls = lim.exceeded ? 'exceeded' : (pct >= 80 ? 'warn' : '');
      row.innerHTML = `
        <div class="daily-goal-top">
          <span style="color:var(--text-primary);font-weight:700;">${lim.exceeded ? '🔒 ' : ''}${escapeHtml(lim.name)}</span>
          <span>${formatDurationShort(lim.today_seconds)} / ${formatDurationShort(limSec)} (${pct}%)</span>
        </div>
        <div class="daily-goal-track">
          <div class="daily-goal-fill ${fillCls}" style="width: ${Math.min(100, pct)}%;"></div>
        </div>
      `;
      limList.appendChild(row);
    });
  }

  // 6. Top All-Time Apps
  const topEl = document.getElementById('analyticsTopAppsList');
  const topApps = a.top_apps || [];
  document.getElementById('analyticsTopCount').textContent = `Топ-${topApps.length}`;
  topEl.innerHTML = '';

  if (topApps.length === 0) {
    topEl.innerHTML = '<div class="detail-empty-inline">Пока нет сохранённых данных за всё время.</div>';
  } else {
    const maxSec = Math.max(1, ...topApps.map(x => x.seconds));
    const topFrag = document.createDocumentFragment();
    topApps.forEach(app => {
      const row = document.createElement('div');
      row.className = 'app-row';
      row.addEventListener('click', () => openAppDetail(app.exe, 'all'));

      const relPct = Math.round((app.seconds / maxSec) * 100);
      const catColor = app.category_color || getCategoryColor(app.category_id);
      const iconHtml = buildAppIconHtml(app.icon, app.name, catColor);

      row.innerHTML = `
        <div class="app-row-left">
          <div class="app-icon-wrapper">${iconHtml}</div>
          <div class="app-details">
            <div class="app-name-row">
              <span class="app-name">${escapeHtml(app.name)}</span>
              <span class="app-category-badge" style="color: ${catColor}; border: 1px solid ${catColor}33;">${escapeHtml(app.category_name)}</span>
            </div>
            <div class="app-meta-line">
              <span class="app-meta-share">${app.percentage ?? 0}%</span>
              <span>• ${app.active_days} ${pluralizeRu(app.active_days, 'день', 'дня', 'дней')}</span>
            </div>
          </div>
        </div>
        <div class="app-row-right-wrap">
          <div class="app-row-right">
            <span class="app-time">${formatDuration(app.seconds)}</span>
            <div class="app-progress-bar">
              <div class="app-progress-fill" style="width: ${relPct}%; background-color: ${catColor};"></div>
            </div>
          </div>
          <div class="app-row-chevron" aria-hidden="true">
            <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
              <polyline points="9 18 15 12 9 6"></polyline>
            </svg>
          </div>
        </div>
      `;
      topFrag.appendChild(row);
    });
    topEl.appendChild(topFrag);
  }
}

function renderAchievements(list) {
  const gridEl = document.getElementById('achievementsGrid');
  const badgeEl = document.getElementById('achievementsCountBadge');
  if (!gridEl) return;

  const items = list || [];
  const unlockedCnt = items.filter(x => x.unlocked).length;
  if (badgeEl) badgeEl.textContent = `${unlockedCnt} / ${items.length}`;

  gridEl.innerHTML = '';
  const frag = document.createDocumentFragment();
  items.forEach(item => {
    const tile = document.createElement('div');
    tile.className = `achievement-tile${item.unlocked ? ' unlocked' : ''}`;
    const pct = Math.min(100, Math.max(0, Number(item.progress_pct || 0)));
    tile.innerHTML = `
      <span class="ach-icon">${escapeHtml(item.icon || '🏆')}</span>
      <div class="ach-info">
        <div class="ach-title">${escapeHtml(item.title)}</div>
        <div class="ach-desc">${escapeHtml(item.desc)}</div>
        <div class="ach-prog-row">
          <div class="ach-bar-track">
            <div class="ach-bar-fill" style="width: ${pct}%;"></div>
          </div>
          <span>${escapeHtml(item.progress_text || '')}</span>
        </div>
      </div>
    `;
    frag.appendChild(tile);
  });
  gridEl.appendChild(frag);
}

// ========================================================
// Deep Focus / Pomodoro + Focus Shield View
// ========================================================
function selectFocusPreset(mins, mode, btnEl) {
  selectedFocusMinutes = Number(mins) || 25;
  selectedFocusMode = (mode === 'break') ? 'break' : 'work';

  document.querySelectorAll('#focusPresetsRow .preset-pill').forEach(b => b.classList.remove('active'));
  if (btnEl) btnEl.classList.add('active');

  const isActive = currentFocusData && currentFocusData.status && currentFocusData.status.active;
  if (!isActive) {
    const timerEl = document.getElementById('focusTimerText');
    const phaseEl = document.getElementById('focusPhaseLabel');
    const ringEl = document.getElementById('focusTimerRing');
    const startBtn = document.getElementById('btnFocusStart');
    if (timerEl) timerEl.textContent = formatMMSS(selectedFocusMinutes * 60);
    if (phaseEl) phaseEl.textContent = selectedFocusMode === 'break' ? 'ГОТОВ К ПЕРЕРЫВУ' : 'ГОТОВ К ФОКУСУ';
    if (ringEl) {
      ringEl.classList.toggle('break', selectedFocusMode === 'break');
      ringEl.style.strokeDashoffset = '0';
    }
    if (startBtn) {
      startBtn.textContent = selectedFocusMode === 'break' ? '☕ Начать перерыв' : '🎯 Начать фокус';
    }
  }
}

function toggleFocusShieldCategory(catId) {
  if (selectedFocusShieldCats.has(catId)) {
    selectedFocusShieldCats.delete(catId);
  } else {
    selectedFocusShieldCats.add(catId);
  }
  document.querySelectorAll('#focusShieldChips .shield-chip').forEach(btn => {
    const c = btn.getAttribute('data-cat');
    btn.classList.toggle('active', selectedFocusShieldCats.has(c));
  });
}

async function startFocus() {
  if (!window.pywebview || !window.pywebview.api) return;
  const labelEl = document.getElementById('focusLabelInput');
  const label = labelEl ? labelEl.value.trim() : '';
  const cats = selectedFocusMode === 'work' ? Array.from(selectedFocusShieldCats) : [];
  try {
    await window.pywebview.api.start_focus_session(selectedFocusMinutes, label, cats, selectedFocusMode);
    showToast(selectedFocusMode === 'break'
      ? `Перерыв ${selectedFocusMinutes} мин запущен`
      : `Фокус ${selectedFocusMinutes} мин запущен${cats.length ? ' (Focus Shield активен)' : ''}`);
    await loadFocusData();
    pollLiveStatus();
  } catch (err) {
    console.error('Failed to start focus:', err);
  }
}

async function togglePauseFocus() {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    await window.pywebview.api.toggle_pause_focus();
    await loadFocusData();
    pollLiveStatus();
  } catch (err) {
    console.error('Failed to pause/resume focus:', err);
  }
}

async function stopFocus(pin = '') {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    const res = await window.pywebview.api.stop_focus_session(pin);
    if (res && res.status === 'pin_required') {
      openPinVerifyModal((enteredPin) => stopFocus(enteredPin));
      return;
    }
    if (res && res.status === 'locked') {
      showToast(res.message || 'Заблокировано строгим режимом');
      return;
    }
    showToast('Фокус-сессия завершена — Focus Shield снят');
    await loadFocusData();
    pollLiveStatus();
  } catch (err) {
    console.error('Failed to stop focus:', err);
  }
}

function updateFocusTimerVisuals(fStatus) {
  const f = fStatus || {};
  const ringEl = document.getElementById('focusTimerRing');
  const timerEl = document.getElementById('focusTimerText');
  const phaseEl = document.getElementById('focusPhaseLabel');
  const startBtn = document.getElementById('btnFocusStart');
  const pauseBtn = document.getElementById('btnFocusPause');
  const stopBtn = document.getElementById('btnFocusStop');
  const labelInput = document.getElementById('focusLabelInput');

  const circumference = 2 * Math.PI * 86; // r=86 -> 540.35

  if (f.active) {
    const planned = Math.max(1, Number(f.planned_seconds || 1));
    const remaining = Math.max(0, Number(f.remaining_seconds || 0));
    const ratio = remaining / planned;
    if (ringEl) {
      ringEl.classList.toggle('break', f.mode === 'break');
      ringEl.style.strokeDasharray = circumference.toFixed(2);
      ringEl.style.strokeDashoffset = (circumference * (1 - ratio)).toFixed(2);
    }
    if (timerEl) timerEl.textContent = formatMMSS(remaining);
    if (phaseEl) {
      if (f.paused) {
        phaseEl.textContent = 'ПАУЗА';
      } else {
        phaseEl.textContent = f.mode === 'break' ? 'ИДЁТ ПЕРЕРЫВ' : 'ГЛУБОКИЙ ФОКУС';
      }
    }
    if (startBtn) startBtn.style.display = 'none';
    if (pauseBtn) {
      pauseBtn.style.display = 'inline-block';
      pauseBtn.textContent = f.paused ? '▶ Продолжить' : '⏸ Пауза';
    }
    if (stopBtn) stopBtn.style.display = 'inline-block';
    if (labelInput && document.activeElement !== labelInput && f.label) {
      labelInput.value = f.label;
    }
  } else {
    if (ringEl) {
      ringEl.classList.toggle('break', selectedFocusMode === 'break');
      ringEl.style.strokeDasharray = circumference.toFixed(2);
      ringEl.style.strokeDashoffset = '0';
    }
    if (timerEl) timerEl.textContent = formatMMSS(selectedFocusMinutes * 60);
    if (phaseEl) phaseEl.textContent = selectedFocusMode === 'break' ? 'ГОТОВ К ПЕРЕРЫВУ' : 'ГОТОВ К ФОКУСУ';
    if (startBtn) {
      startBtn.style.display = 'inline-block';
      startBtn.textContent = selectedFocusMode === 'break' ? '☕ Начать перерыв' : '🎯 Начать фокус';
    }
    if (pauseBtn) pauseBtn.style.display = 'none';
    if (stopBtn) stopBtn.style.display = 'none';
  }
}

async function loadFocusData() {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    currentFocusData = await window.pywebview.api.get_focus_data();
    renderFocusView();
  } catch (err) {
    console.error('Failed to load focus data:', err);
  }
}

function renderFocusView() {
  if (!currentFocusData) return;
  const f = currentFocusData.status || {};
  const h = currentFocusData.history || {};

  updateFocusTimerVisuals(f);

  const cntEl = document.getElementById('focusTodayCount');
  const minsEl = document.getElementById('focusTodayMins');
  const totEl = document.getElementById('focusTotalHours');
  if (cntEl) cntEl.textContent = String(h.today_completed_count || 0);
  if (minsEl) minsEl.textContent = formatDuration((h.today_focus_minutes || 0) * 60);
  if (totEl) totEl.textContent = `Всего: ${formatDuration((h.total_focus_minutes || 0) * 60)} (${h.total_completed_count || 0} сессий)`;

  const listEl = document.getElementById('focusHistoryList');
  if (!listEl) return;
  const sessions = h.sessions || [];
  listEl.innerHTML = '';

  if (sessions.length === 0) {
    listEl.innerHTML = '<div class="detail-empty-inline">Завершённых фокус-сессий пока нет. Запустите первый таймер выше!</div>';
    return;
  }

  const frag = document.createDocumentFragment();
  sessions.forEach(s => {
    const row = document.createElement('div');
    row.className = 'focus-hist-row';
    const titleText = s.label || `Фокус (${s.planned_minutes} мин)`;
    const shieldText = (s.blocked_categories && s.blocked_categories.length > 0)
      ? ` • Shield: ${s.blocked_categories.length} кат.`
      : '';
    row.innerHTML = `
      <div class="focus-hist-left">
        <span>${s.completed ? '🎯' : '⏹️'}</span>
        <div style="min-width:0;flex:1;">
          <div class="focus-hist-title">${escapeHtml(titleText)}</div>
          <div class="focus-hist-meta">${escapeHtml(formatDateShort(s.date))} • ${escapeHtml(s.start_hm || '')}–${escapeHtml(s.end_hm || '')}${escapeHtml(shieldText)}</div>
        </div>
      </div>
      <span class="focus-hist-badge${s.completed ? '' : ' stopped'}">${s.completed ? `✓ ${s.actual_minutes} мин` : `${s.actual_minutes} / ${s.planned_minutes} мин`}</span>
    `;
    frag.appendChild(row);
  });
  listEl.appendChild(frag);
}

// ========================================================
// Restrictions, Category Limits & Downtime ("Тихие часы")
// ========================================================
const MANAGEABLE_CATEGORIES = [
  { id: 'games', name: 'Игры', emoji: '🎮' },
  { id: 'entertainment', name: 'Медиа и видео', emoji: '🎬' },
  { id: 'social', name: 'Общение', emoji: '💬' },
  { id: 'browsers', name: 'Браузеры', emoji: '🌐' },
  { id: 'development', name: 'Разработка', emoji: '💻' },
  { id: 'productivity', name: 'Продуктивность', emoji: '💼' },
  { id: 'other', name: 'Другое', emoji: '🧩' }
];

const REASON_LABELS = {
  daily_limit: 'Дневной лимит',
  category_limit: 'Лимит категории',
  focus_mode: 'Focus Shield',
  downtime: 'Тихие часы'
};

async function loadRestrictions() {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    const [restRes, secRes] = await Promise.all([
      window.pywebview.api.get_restrictions(),
      window.pywebview.api.get_security_status ? window.pywebview.api.get_security_status() : Promise.resolve(null),
    ]);
    currentRestrictionsData = restRes;
    if (secRes) currentSecurityStatus = secRes;
    renderRestrictions();
  } catch (err) {
    console.error('Failed to load restrictions:', err);
  }
}

function renderDowntimeCategoryChips() {
  const wrap = document.getElementById('downtimeCategoryChips');
  if (!wrap) return;
  wrap.innerHTML = '';
  MANAGEABLE_CATEGORIES.forEach(c => {
    const btn = document.createElement('button');
    btn.className = `shield-chip${selectedDowntimeCats.has(c.id) ? ' active' : ''}`;
    btn.setAttribute('data-cat', c.id);
    btn.textContent = `${c.emoji} ${c.name}`;
    btn.addEventListener('click', () => toggleDowntimeCategory(c.id));
    wrap.appendChild(btn);
  });
}

function toggleDowntimeCategory(catId) {
  if (selectedDowntimeCats.has(catId)) {
    selectedDowntimeCats.delete(catId);
  } else {
    selectedDowntimeCats.add(catId);
  }
  renderDowntimeCategoryChips();
}

function toggleDowntimeWeekendRow() {
  const chk = document.getElementById('chkDowntimeWeekend');
  const row = document.getElementById('downtimeWeekendRow');
  if (row) row.style.display = chk && chk.checked ? 'flex' : 'none';
}

async function saveDowntimeSettings(pin = '') {
  if (!window.pywebview || !window.pywebview.api) return;
  const cfg = {
    enabled: Boolean(document.getElementById('chkDowntimeEnabled')?.checked),
    start: document.getElementById('downtimeStart')?.value || '23:00',
    end: document.getElementById('downtimeEnd')?.value || '07:00',
    weekend_enabled: Boolean(document.getElementById('chkDowntimeWeekend')?.checked),
    weekend_start: document.getElementById('downtimeWeekendStart')?.value || '00:00',
    weekend_end: document.getElementById('downtimeWeekendEnd')?.value || '09:00',
    warn_before: Boolean(document.getElementById('chkDowntimeWarn')?.checked),
    categories: Array.from(selectedDowntimeCats)
  };
  try {
    const res = await window.pywebview.api.save_downtime_config(cfg, pin);
    if (res && res.status === 'pin_required') {
      openPinVerifyModal((enteredPin) => saveDowntimeSettings(enteredPin));
      return;
    }
    if (res && res.status === 'locked') {
      showToast(res.message || 'Заблокировано строгим режимом');
      await loadRestrictions();
      return;
    }
    showToast(cfg.enabled ? `Тихие часы сохранены (${cfg.start}–${cfg.end})` : 'Тихие часы отключены');
    await loadRestrictions();
    pollLiveStatus();
  } catch (err) {
    console.error('Failed to save downtime config:', err);
  }
}

async function saveCategoryLimit(categoryId, mins, pin = '') {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    const res = await window.pywebview.api.set_category_limit(categoryId, Number(mins || 0), pin);
    if (res && res.status === 'pin_required') {
      openPinVerifyModal((enteredPin) => saveCategoryLimit(categoryId, mins, enteredPin));
      return;
    }
    if (res && res.status === 'locked') {
      showToast(res.message || 'Заблокировано строгим режимом');
      await loadRestrictions();
      return;
    }
    if (res && res.status === 'ok') {
      showToast(mins > 0 ? `Лимит категории: ${formatDuration(mins * 60)}/день` : 'Лимит категории снят');
      await loadRestrictions();
      pollLiveStatus();
    } else {
      showToast((res && res.message) || 'Не удалось сохранить лимит категории');
    }
  } catch (err) {
    console.error('Failed to save category limit:', err);
  }
}

async function quickExtendApp(exeName, extraMins = 15, pin = '') {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    const res = await window.pywebview.api.extend_app_limit_today(exeName, extraMins, pin);
    if (res && res.status === 'pin_required') {
      openPinVerifyModal((enteredPin) => quickExtendApp(exeName, extraMins, enteredPin));
      return;
    }
    if (res && res.status === 'locked') {
      showToast(res.message || 'Заблокировано строгим режимом');
      return;
    }
    if (res && res.status === 'ok') {
      showToast(`Добавлено +${extraMins} мин — разблокировано`);
      await loadRestrictions();
      pollLiveStatus();
    }
  } catch (err) {
    console.error('Failed quick extend:', err);
  }
}

async function quickRemoveAppLimit(exeName, pin = '') {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    const res = await window.pywebview.api.set_app_limit(exeName, 0, null, pin);
    if (res && res.status === 'pin_required') {
      openPinVerifyModal((enteredPin) => quickRemoveAppLimit(exeName, enteredPin));
      return;
    }
    if (res && res.status === 'locked') {
      showToast(res.message || 'Заблокировано строгим режимом');
      return;
    }
    showToast('Лимит снят — приложение разблокировано');
    await loadRestrictions();
    pollLiveStatus();
  } catch (err) {
    console.error('Failed quick remove:', err);
  }
}

function renderSecurityCard() {
  const sec = currentSecurityStatus || { pin_enabled: false, strict_mode: false };
  const badge = document.getElementById('securityStatusBadge');
  const btn = document.getElementById('btnPinManage');
  const chkStrict = document.getElementById('chkStrictMode');

  if (badge) {
    badge.classList.toggle('active', Boolean(sec.pin_enabled || sec.strict_mode));
    if (sec.strict_mode && sec.pin_enabled) badge.textContent = 'PIN + Строгий';
    else if (sec.strict_mode) badge.textContent = 'Строгий режим';
    else if (sec.pin_enabled) badge.textContent = 'PIN включён';
    else badge.textContent = 'Выключена';
  }
  if (btn) {
    btn.textContent = sec.pin_enabled ? 'Изменить / Снять PIN' : 'Задать PIN-код';
  }
  if (chkStrict) {
    chkStrict.checked = Boolean(sec.strict_mode);
  }
}

async function onStrictModeToggled(pin = '') {
  if (!window.pywebview || !window.pywebview.api) return;
  const chk = document.getElementById('chkStrictMode');
  const desired = Boolean(chk?.checked);
  try {
    const res = await window.pywebview.api.set_strict_mode(desired, pin);
    if (res && res.status === 'pin_required') {
      openPinVerifyModal(
        (enteredPin) => onStrictModeToggled(enteredPin),
        () => { if (chk) chk.checked = !desired; }
      );
      return;
    }
    if (res && res.status === 'ok') {
      currentSecurityStatus = {
        ...currentSecurityStatus,
        strict_mode: Boolean(res.strict_mode),
      };
      renderSecurityCard();
      showToast(desired ? 'Строгий режим включён' : 'Строгий режим выключен');
    } else {
      if (chk) chk.checked = !desired;
      showToast((res && res.message) || 'Не удалось изменить режим');
    }
  } catch (err) {
    console.error('Strict mode toggle error:', err);
    if (chk) chk.checked = !desired;
  }
}

function openPinSetupModal() {
  const modal = document.getElementById('pinModal');
  if (!modal) return;
  const sec = currentSecurityStatus || { pin_enabled: false };
  pinModalState = { mode: 'setup', onSuccess: null, onCancel: null };

  document.getElementById('pinModalTitle').textContent = sec.pin_enabled ? 'Изменить или снять PIN-код' : 'Задать PIN-код';
  document.getElementById('pinModalSubtitle').textContent = sec.pin_enabled
    ? 'Введите текущий PIN и новый PIN (4–12 символов).'
    : 'PIN защитит отключение лимитов, фокуса и тихих часов.';

  const curWrap = document.getElementById('pinCurrentWrap');
  const newWrap = document.getElementById('pinNewWrap');
  const btnRemove = document.getElementById('btnPinRemove');
  const btnSubmit = document.getElementById('btnPinSubmit');
  const errEl = document.getElementById('pinModalError');

  if (curWrap) curWrap.style.display = sec.pin_enabled ? 'flex' : 'none';
  if (newWrap) newWrap.style.display = 'flex';
  if (btnRemove) btnRemove.style.display = sec.pin_enabled ? 'inline-flex' : 'none';
  if (btnSubmit) btnSubmit.textContent = 'Сохранить';
  if (errEl) errEl.textContent = '';

  const curInput = document.getElementById('pinCurrentInput');
  const newInput = document.getElementById('pinNewInput');
  if (curInput) curInput.value = '';
  if (newInput) newInput.value = '';

  modal.style.display = 'flex';
  setTimeout(() => (sec.pin_enabled ? curInput : newInput)?.focus(), 30);
}

function openPinVerifyModal(onSuccess, onCancel = null) {
  const modal = document.getElementById('pinModal');
  if (!modal) return;
  pinModalState = { mode: 'verify', onSuccess, onCancel };

  document.getElementById('pinModalTitle').textContent = 'Введите PIN-код';
  document.getElementById('pinModalSubtitle').textContent = 'Для ослабления или снятия ограничения требуется PIN-код.';

  const curWrap = document.getElementById('pinCurrentWrap');
  const newWrap = document.getElementById('pinNewWrap');
  const btnRemove = document.getElementById('btnPinRemove');
  const btnSubmit = document.getElementById('btnPinSubmit');
  const errEl = document.getElementById('pinModalError');

  if (curWrap) curWrap.style.display = 'flex';
  if (newWrap) newWrap.style.display = 'none';
  if (btnRemove) btnRemove.style.display = 'none';
  if (btnSubmit) btnSubmit.textContent = 'Подтвердить';
  if (errEl) errEl.textContent = '';

  const curInput = document.getElementById('pinCurrentInput');
  if (curInput) curInput.value = '';
  modal.style.display = 'flex';
  setTimeout(() => curInput?.focus(), 30);
}

async function submitPinModal() {
  if (!window.pywebview || !window.pywebview.api) return;
  const errEl = document.getElementById('pinModalError');
  const curPin = document.getElementById('pinCurrentInput')?.value || '';
  const newPin = document.getElementById('pinNewInput')?.value || '';

  if (pinModalState.mode === 'verify') {
    const check = await window.pywebview.api.verify_pin_code(curPin);
    if (!check || !check.valid) {
      if (errEl) errEl.textContent = 'Неверный PIN-код';
      return;
    }
    const cb = pinModalState.onSuccess;
    pinModalState.onCancel = null;
    closePinModal(true);
    if (cb) cb(curPin);
    return;
  }

  // setup mode
  const res = await window.pywebview.api.set_pin_code(newPin, curPin);
  if (!res || res.status !== 'ok') {
    if (errEl) errEl.textContent = (res && res.message) || 'Не удалось сохранить PIN';
    return;
  }
  currentSecurityStatus = {
    ...currentSecurityStatus,
    pin_enabled: Boolean(res.pin_enabled),
  };
  renderSecurityCard();
  closePinModal(true);
  showToast('PIN-код сохранён');
}

async function removePinFromModal() {
  if (!window.pywebview || !window.pywebview.api) return;
  const errEl = document.getElementById('pinModalError');
  const curPin = document.getElementById('pinCurrentInput')?.value || '';
  const res = await window.pywebview.api.set_pin_code('', curPin);
  if (!res || res.status !== 'ok') {
    if (errEl) errEl.textContent = (res && res.message) || 'Неверный текущий PIN-код';
    return;
  }
  currentSecurityStatus = {
    ...currentSecurityStatus,
    pin_enabled: false,
  };
  renderSecurityCard();
  closePinModal(true);
  showToast('PIN-код снят');
}

function closePinModal(skipCancel = false) {
  const modal = document.getElementById('pinModal');
  if (modal) modal.style.display = 'none';
  if (!skipCancel && pinModalState.onCancel) {
    try { pinModalState.onCancel(); } catch (_) {}
  }
  pinModalState = { mode: 'verify', onSuccess: null, onCancel: null };
}

function renderRestrictions() {
  renderSecurityCard();
  const r = currentRestrictionsData;
  if (!r) return;

  // 1. Downtime
  const dt = r.downtime || {};
  const chkDt = document.getElementById('chkDowntimeEnabled');
  const startDt = document.getElementById('downtimeStart');
  const endDt = document.getElementById('downtimeEnd');
  const chkDtWknd = document.getElementById('chkDowntimeWeekend');
  const wkndStartDt = document.getElementById('downtimeWeekendStart');
  const wkndEndDt = document.getElementById('downtimeWeekendEnd');
  const warnDt = document.getElementById('chkDowntimeWarn');
  const badgeDt = document.getElementById('downtimeStatusBadge');

  if (chkDt) chkDt.checked = Boolean(dt.enabled);
  if (startDt) startDt.value = dt.start || '23:00';
  if (endDt) endDt.value = dt.end || '07:00';
  if (chkDtWknd) chkDtWknd.checked = Boolean(dt.weekend_enabled);
  if (wkndStartDt) wkndStartDt.value = dt.weekend_start || '00:00';
  if (wkndEndDt) wkndEndDt.value = dt.weekend_end || '09:00';
  toggleDowntimeWeekendRow();
  if (warnDt) warnDt.checked = dt.warn_before !== false;
  if (badgeDt) {
    badgeDt.classList.toggle('active', Boolean(dt.is_active));
    badgeDt.textContent = dt.is_active ? 'Активны сейчас' : (dt.enabled ? `По расписанию ${dt.start}–${dt.end}` : 'Выключены');
  }
  selectedDowntimeCats = new Set(dt.categories || ['games', 'entertainment']);
  renderDowntimeCategoryChips();

  // 2. Currently Blocked Apps
  const blkListEl = document.getElementById('activeBlocksList');
  const blkCntEl = document.getElementById('activeBlocksCount');
  const blocked = r.currently_blocked || [];
  if (blkCntEl) blkCntEl.textContent = String(blocked.length);
  if (blkListEl) {
    blkListEl.innerHTML = '';
    if (blocked.length === 0) {
      blkListEl.innerHTML = '<div class="detail-empty-inline">Сейчас нет заблокированных приложений.</div>';
    } else {
      const frag = document.createDocumentFragment();
      blocked.forEach(item => {
        const row = document.createElement('div');
        row.className = 'blocked-item-row';
        const reason = item.reason || 'daily_limit';
        const reasonText = REASON_LABELS[reason] || 'Ограничено';
        const actionsHtml = reason === 'daily_limit'
          ? `<button class="btn-unlock" onclick="quickExtendApp('${escapeHtml(item.exe)}', 15)">+15 мин</button>
             <button class="btn-danger" onclick="quickRemoveAppLimit('${escapeHtml(item.exe)}')">Снять</button>`
          : `<button class="btn-secondary-sm" onclick="openAppDetail('${escapeHtml(item.exe)}', 'day')">Открыть</button>`;

        row.innerHTML = `
          <div class="blocked-item-left">
            <span class="reason-pill ${escapeHtml(reason)}">${escapeHtml(reasonText)}</span>
            <div style="min-width:0;flex:1;">
              <div class="blocked-item-title">${escapeHtml(item.app_name || item.exe)}</div>
              <div class="blocked-item-exe">${escapeHtml(item.exe)} • Сегодня: ${formatDurationShort(item.today_seconds || 0)}</div>
            </div>
          </div>
          <div class="blocked-item-right">${actionsHtml}</div>
        `;
        frag.appendChild(row);
      });
      blkListEl.appendChild(frag);
    }
  }

  // 3. Category Limits
  const catGridEl = document.getElementById('categoryLimitsList');
  if (catGridEl) {
    catGridEl.innerHTML = '';
    const limitOptions = [
      { v: 0, label: 'Без лимита' },
      { v: 15, label: '15 мин' },
      { v: 30, label: '30 мин' },
      { v: 45, label: '45 мин' },
      { v: 60, label: '1 час' },
      { v: 90, label: '1.5 часа' },
      { v: 120, label: '2 часа' },
      { v: 180, label: '3 часа' },
      { v: 240, label: '4 часа' }
    ];
    const frag = document.createDocumentFragment();
    (r.category_limits || []).forEach(cat => {
      const card = document.createElement('div');
      card.className = 'cat-limit-card';
      const pct = Math.min(100, Math.round(cat.percent || 0));
      const fillCls = cat.exceeded ? 'exceeded' : (pct >= 80 ? 'warn' : '');
      const optsHtml = limitOptions.map(o =>
        `<option value="${o.v}" ${Number(cat.daily_limit_minutes || 0) === o.v ? 'selected' : ''}>${o.label}</option>`
      ).join('');

      card.innerHTML = `
        <div class="cat-limit-top">
          <span class="cat-limit-name">
            <span class="category-dot" style="background-color:${escapeHtml(cat.color)};"></span>
            ${escapeHtml(cat.name)}
          </span>
          <strong style="font-size:12px;">${formatDurationShort(cat.today_seconds || 0)}</strong>
        </div>
        ${cat.daily_limit_minutes > 0 ? `
          <div class="daily-goal-track">
            <div class="daily-goal-fill ${fillCls}" style="width: ${pct}%;"></div>
          </div>` : ''}
        <div class="cat-limit-row">
          <span>${cat.daily_limit_minutes > 0 ? `Использовано ${Math.round(cat.percent || 0)}%` : 'Лимит не задан'}</span>
          <select onchange="saveCategoryLimit('${escapeHtml(cat.id)}', this.value)">${optsHtml}</select>
        </div>
      `;
      frag.appendChild(card);
    });
    catGridEl.appendChild(frag);
  }

  // 4. Individual App Limits
  const appLimEl = document.getElementById('restrictionsAppLimitsList');
  const appLimCnt = document.getElementById('restrictionsAppLimitsCount');
  const appLimits = r.app_limits || [];
  if (appLimCnt) appLimCnt.textContent = String(appLimits.length);
  if (appLimEl) {
    appLimEl.innerHTML = '';
    if (appLimits.length === 0) {
      appLimEl.innerHTML = '<div class="detail-empty-inline">Индивидуальные лимиты ещё не заданы. Откройте любое приложение во вкладке «День», чтобы задать лимит.</div>';
    } else {
      appLimits.forEach(lim => {
        const row = document.createElement('div');
        row.className = 'limit-overview-row';
        row.addEventListener('click', () => openAppDetail(lim.exe, 'day'));
        const pct = Math.round(lim.percent || 0);
        const fillCls = lim.exceeded ? 'exceeded' : (pct >= 80 ? 'warn' : '');
        row.innerHTML = `
          <div class="daily-goal-top">
            <span style="color:var(--text-primary);font-weight:700;">${lim.is_blocked ? '🔒 ' : ''}${escapeHtml(lim.name)}</span>
            <span>${formatDurationShort(lim.today_seconds)} / ${formatDurationShort(lim.daily_limit_minutes * 60)} (${pct}%)</span>
          </div>
          <div class="daily-goal-track">
            <div class="daily-goal-fill ${fillCls}" style="width: ${Math.min(100, pct)}%;"></div>
          </div>
        `;
        appLimEl.appendChild(row);
      });
    }
  }
}

// ========================================================
// Quick Actions, Daily Report & Custom Window Controls
// ========================================================
async function copyDailyReport() {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    const res = await window.pywebview.api.get_daily_report_text(selectedDate);
    const text = (res && res.text) ? res.text : '';
    if (!text) return;

    let copied = false;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      try {
        await navigator.clipboard.writeText(text);
        copied = true;
      } catch (e) {
        copied = false;
      }
    }
    if (!copied) {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      try {
        copied = document.execCommand('copy');
      } catch (e) {
        copied = false;
      }
      document.body.removeChild(ta);
    }
    showToast(copied ? 'Отчёт скопирован в буфер обмена' : 'Не удалось скопировать отчёт');
  } catch (err) {
    console.error('Failed to copy report:', err);
  }
}

async function toggleQuickPause() {
  if (!window.pywebview || !window.pywebview.api) return;
  const nextPaused = !(liveStatus && liveStatus.is_paused);
  try {
    await window.pywebview.api.save_settings({ is_paused: nextPaused });
    const chk = document.getElementById('chkPauseTracking');
    if (chk) chk.checked = nextPaused;
    showToast(nextPaused ? 'Трекинг приостановлен' : 'Трекинг возобновлён');
    pollLiveStatus();
  } catch (err) {
    console.error('Failed to toggle quick pause:', err);
  }
}

function onTitlebarMouseDown(e) {
  if (!e || e.button !== 0) return;
  if (e.target.closest('.no-drag, button, input, select, a')) return;
  if (window.pywebview && window.pywebview.api) {
    window.pywebview.api.start_window_drag();
  }
}

function onTitlebarDblClick(e) {
  if (!e || e.target.closest('.no-drag, button, input, select, a')) return;
  toggleMaximizeWindow();
}

function startWindowResize(edge) {
  if (window.pywebview && window.pywebview.api) {
    window.pywebview.api.start_window_resize(edge);
  }
}

function minimizeMainWindow() {
  if (window.pywebview && window.pywebview.api) {
    window.pywebview.api.minimize_window();
  }
}

async function toggleMaximizeWindow() {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    const res = await window.pywebview.api.toggle_maximize();
    document.body.classList.toggle('is-maximized', Boolean(res && res.maximized));
  } catch (err) {
    console.error('Maximize toggle failed:', err);
  }
}

async function togglePinOnTop() {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    const res = await window.pywebview.api.toggle_always_on_top();
    const pinned = Boolean(res && res.on_top);
    const btn = document.getElementById('btnPinTop');
    if (btn) btn.classList.toggle('active', pinned);
    showToast(pinned ? 'Окно закреплено поверх всех окон' : 'Закрепление снято');
  } catch (err) {
    console.error('Pin toggle failed:', err);
  }
}

async function toggleMiniMode(enable = null) {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    const res = await window.pywebview.api.toggle_mini_mode(enable);
    isMiniMode = Boolean(res && res.mini_mode);
    document.body.classList.toggle('mini-mode', isMiniMode);
    document.body.classList.toggle('is-maximized', Boolean(res && res.maximized));
    const pinBtn = document.getElementById('btnPinTop');
    if (pinBtn) pinBtn.classList.toggle('active', Boolean(res && res.on_top));

    const isFocusActive = Boolean(liveStatus && liveStatus.focus && liveStatus.focus.active);
    ensureLivePollingInterval((isMiniMode || isFocusActive) ? 1000 : 2000);
    pollLiveStatus();

    if (!isMiniMode) {
      requestAnimationFrame(() => {
        if (detailExe && currentDetailData) {
          renderAppDetail();
        } else if (currentView === 'analytics' && currentAnalyticsData) {
          renderAnalytics();
        } else if (currentView === 'focus') {
          loadFocusData();
        } else if (currentView === 'restrictions') {
          loadRestrictions();
        } else if (currentData) {
          renderUI();
        }
      });
    }
  } catch (err) {
    console.error('Mini mode toggle failed:', err);
  }
}

function closeMainWindow() {
  if (window.pywebview && window.pywebview.api) {
    window.pywebview.api.close_window();
  }
}

// ========================================================
// Settings & System Controls
// ========================================================
function openSettings() {
  document.getElementById('settingsModal').style.display = 'flex';
  loadSettings();
}

function closeSettings() {
  document.getElementById('settingsModal').style.display = 'none';
}

function handleModalOverlayClick(e) {
  if (e.target.id === 'settingsModal') {
    closeSettings();
  }
}

async function loadSettings() {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    const s = await window.pywebview.api.get_settings();
    document.getElementById('selectIdleTimeout').value = String(s.idle_timeout_seconds || 60);
    document.getElementById('chkAutostart').checked = Boolean(s.autostart);
    document.getElementById('chkCloseToTray').checked = Boolean(s.close_to_tray);
    document.getElementById('chkPauseTracking').checked = Boolean(s.is_paused);
    const themeVal = THEME_ORDER.includes(s.theme) ? s.theme : 'dark';
    document.getElementById('selectTheme').value = themeVal;
    const brEl = document.getElementById('selectBreakReminder');
    if (brEl) brEl.value = String(s.break_reminder_minutes || 0);
    const dgEl = document.getElementById('selectDailyGoal');
    if (dgEl) dgEl.value = String(s.daily_goal_minutes || 0);
    const smartAudioEl = document.getElementById('chkSmartAfkAudio');
    if (smartAudioEl) smartAudioEl.checked = s.smart_afk_audio !== false;
    const smartAppsEl = document.getElementById('inputSmartAfkApps');
    if (smartAppsEl) smartAppsEl.value = s.smart_afk_apps || '';
    const updEl = document.getElementById('chkAutoCheckUpdates');
    if (updEl) updEl.checked = s.auto_check_updates !== false;
    refreshUpdateStatus();
    applyTheme(themeVal);
  } catch (err) {
    console.error('Failed to load settings:', err);
  }
}

async function onSettingChanged() {
  if (!window.pywebview || !window.pywebview.api) return;

  const newSettings = {
    idle_timeout_seconds: Number(document.getElementById('selectIdleTimeout').value),
    autostart: document.getElementById('chkAutostart').checked,
    close_to_tray: document.getElementById('chkCloseToTray').checked,
    is_paused: document.getElementById('chkPauseTracking').checked,
    theme: document.getElementById('selectTheme').value
  };

  const brEl = document.getElementById('selectBreakReminder');
  if (brEl) newSettings.break_reminder_minutes = Number(brEl.value);
  const dgEl = document.getElementById('selectDailyGoal');
  if (dgEl) newSettings.daily_goal_minutes = Number(dgEl.value);
  const smartAudioEl = document.getElementById('chkSmartAfkAudio');
  if (smartAudioEl) newSettings.smart_afk_audio = Boolean(smartAudioEl.checked);
  const smartAppsEl = document.getElementById('inputSmartAfkApps');
  if (smartAppsEl) newSettings.smart_afk_apps = smartAppsEl.value || '';
  const updEl = document.getElementById('chkAutoCheckUpdates');
  if (updEl) newSettings.auto_check_updates = Boolean(updEl.checked);

  try {
    await window.pywebview.api.save_settings(newSettings);
    pollLiveStatus();
    if (!detailExe && (currentView === 'day' || currentView === 'week')) {
      loadData();
    }
  } catch (err) {
    console.error('Failed to save settings:', err);
  }
}

async function backupDatabase() {
  if (!window.pywebview || !window.pywebview.api) return;
  const statusEl = document.getElementById('exportStatusText');
  try {
    const res = await window.pywebview.api.backup_database();
    if (res && res.status === 'ok') {
      if (statusEl) statusEl.textContent = `Бэкап сохранён: ${res.path}`;
      showToast('Резервная копия базы сохранена');
    } else if (res && res.status === 'cancelled') {
      // user cancelled save dialog
    } else {
      showToast((res && res.message) || 'Не удалось сохранить бэкап');
    }
  } catch (err) {
    console.error('Backup failed:', err);
    showToast('Ошибка создания резервной копии');
  }
}

async function importDatabase() {
  if (!window.pywebview || !window.pywebview.api) return;
  const statusEl = document.getElementById('exportStatusText');
  try {
    const res = await window.pywebview.api.import_database();
    if (res && res.status === 'ok') {
      if (statusEl) statusEl.textContent = `Импортировано записей: +${res.imported_rows || 0}`;
      showToast(`Данные объединены (+${res.imported_rows || 0} записей)`);
      if (currentView === 'day' || currentView === 'week') loadData();
    } else if (res && res.status === 'cancelled') {
      // user cancelled open dialog
    } else {
      showToast((res && res.message) || 'Не удалось импортировать базу');
    }
  } catch (err) {
    console.error('Import failed:', err);
    showToast('Ошибка импорта базы данных');
  }
}

async function exportDataCsv() {
  if (!window.pywebview || !window.pywebview.api) return;
  const statusEl = document.getElementById('exportStatusText');
  try {
    const res = await window.pywebview.api.export_csv(true);
    if (res && res.status === 'ok') {
      if (statusEl) statusEl.textContent = `Сохранено: exports/${res.filename} (${res.rows} строк)`;
      showToast(`Экспортировано в CSV (${res.rows} записей)`);
    } else {
      showToast('Ошибка экспорта CSV');
    }
  } catch (err) {
    console.error('Export failed:', err);
    showToast('Ошибка экспорта CSV');
  }
}

async function testNotification() {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    await window.pywebview.api.test_notification();
    showToast('Тестовое уведомление отправлено');
  } catch (err) {
    console.error('Failed to trigger test notification:', err);
    showToast('Не удалось отправить уведомление');
  }
}

function onThemeChanged() {
  const theme = document.getElementById('selectTheme').value;
  applyTheme(theme);
  onSettingChanged();
}

function applyTheme(theme) {
  const t = THEME_ORDER.includes(theme) ? theme : 'dark';
  currentTheme = t;
  document.body.classList.remove('theme-dark', 'theme-amoled', 'theme-aurora', 'theme-light');
  document.body.classList.add(`theme-${t}`);

  const sel = document.getElementById('selectTheme');
  if (sel && sel.value !== t) sel.value = t;

  if (detailExe && currentDetailData) {
    renderAppDetail();
  } else if (currentView === 'analytics' && currentAnalyticsData) {
    renderAnalytics();
  } else if ((currentView === 'day' || currentView === 'week') && currentData) {
    renderUI();
  }
}

async function cycleTheme() {
  const idx = THEME_ORDER.indexOf(currentTheme);
  const next = THEME_ORDER[(idx + 1) % THEME_ORDER.length];
  applyTheme(next);
  showToast(`Тема: ${THEME_LABELS[next] || next}`);
  if (window.pywebview && window.pywebview.api) {
    try {
      await window.pywebview.api.save_settings({ theme: next });
    } catch (err) {
      console.error('Failed to persist theme:', err);
    }
  }
}

function hideToTray() {
  if (window.pywebview && window.pywebview.api) {
    window.pywebview.api.hide_to_tray();
  }
}

async function confirmClearData() {
  if (confirm('Вы уверены, что хотите безвозвратно очистить всю историю активности?')) {
    if (window.pywebview && window.pywebview.api) {
      await window.pywebview.api.clear_all_data();
      showToast('История активности очищена');
      if (detailExe) {
        closeAppDetail();
      } else if (currentView === 'focus') {
        loadFocusData();
      } else if (currentView === 'restrictions') {
        loadRestrictions();
      } else if (currentView === 'analytics') {
        loadAnalytics();
      } else {
        loadData();
      }
      closeSettings();
    }
  }
}

// Keyboard shortcuts (1-5 views, Ctrl+K search, Left/Right dates, Esc close)
document.addEventListener('keydown', (e) => {
  const modal = document.getElementById('settingsModal');
  const modalOpen = Boolean(modal && modal.style.display === 'flex');

  if (e.key === 'Escape') {
    if (modalOpen) {
      closeSettings();
    } else if (detailExe) {
      closeAppDetail();
    }
    return;
  }

  if (modalOpen || isMiniMode) return;

  const activeTag = document.activeElement ? document.activeElement.tagName : '';
  const isTyping = activeTag === 'INPUT' || activeTag === 'TEXTAREA' || activeTag === 'SELECT';

  if ((e.ctrlKey || e.metaKey) && (e.key.toLowerCase() === 'k' || e.code === 'KeyK')) {
    e.preventDefault();
    if (currentView !== 'day' && currentView !== 'week') {
      switchView('day');
    } else if (detailExe) {
      closeAppDetail();
    }
    requestAnimationFrame(() => {
      const inp = document.getElementById('appSearchInput');
      if (inp) {
        inp.focus();
        inp.select();
      }
    });
    return;
  }

  if (isTyping || e.ctrlKey || e.altKey || e.metaKey) return;

  const tabByKey = {
    '1': 'day',
    '2': 'week',
    '3': 'focus',
    '4': 'restrictions',
    '5': 'analytics',
    '6': 'friends',
    '7': 'eyecare'
  };
  if (tabByKey[e.key]) {
    e.preventDefault();
    switchView(tabByKey[e.key]);
    return;
  }

  if (!detailExe && (currentView === 'day' || currentView === 'week')) {
    if (e.key === 'ArrowLeft') {
      e.preventDefault();
      navigateDate(-1);
    } else if (e.key === 'ArrowRight') {
      e.preventDefault();
      navigateDate(1);
    }
  }
});

// Window resize handler with debounce
let resizeTimer = null;
window.addEventListener('resize', () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => {
    if (isMiniMode) return;
    if (detailExe && currentDetailData) {
      renderAppDetail();
    } else if ((currentView === 'day' || currentView === 'week') && currentData) {
      renderUI();
    }
  }, 150);
});

// ========================================================
// v4.1 OTA Auto-Update UI
// ========================================================
let updateBannerDismissed = false;
let updatePollTimer = null;

async function refreshUpdateStatus() {
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.get_update_status) return;
  try {
    const st = await window.pywebview.api.get_update_status();
    renderUpdateBanner(st);
  } catch (err) {
    console.error('Failed to get update status:', err);
  }
}

function renderUpdateBanner(st) {
  if (!st) return;
  const verEl = document.getElementById('appVersionLabel');
  if (verEl && st.current_version) {
    verEl.textContent = `${st.current_version}${st.is_portable ? ' (Pocket)' : ''}`;
  }

  const settingsDesc = document.getElementById('settingsUpdateStatus');
  if (settingsDesc) {
    if (st.state === 'available' && st.available_update) {
      settingsDesc.textContent = `Доступна новая версия v${st.available_update.version}`;
    } else if (st.state === 'up_to_date') {
      settingsDesc.textContent = `У вас актуальная версия v${st.current_version}`;
    } else if (st.state === 'downloading') {
      settingsDesc.textContent = `Загрузка обновления: ${st.progress_percent || 0}%`;
    } else if (st.state === 'verifying') {
      settingsDesc.textContent = 'Проверка подписи SHA-256...';
    } else if (st.state === 'installing') {
      settingsDesc.textContent = 'Запуск установщика обновления...';
    } else if (st.state === 'error' && st.error) {
      settingsDesc.textContent = st.error;
    }
  }

  const banner = document.getElementById('updateBanner');
  if (!banner) return;

  const activeStates = ['available', 'downloading', 'verifying', 'installing'];
  if (!activeStates.includes(st.state) || (st.state === 'available' && updateBannerDismissed)) {
    banner.style.display = 'none';
    if (updatePollTimer) {
      clearInterval(updatePollTimer);
      updatePollTimer = null;
    }
    return;
  }

  const rel = st.available_update || {};
  banner.style.display = 'flex';
  const badge = document.getElementById('updateBadgeVersion');
  if (badge && rel.version) badge.textContent = `v${rel.version}`;
  const titleEl = document.getElementById('updateBannerTitle');
  const notesEl = document.getElementById('updateBannerNotes');
  const progWrap = document.getElementById('updateProgressWrap');
  const progFill = document.getElementById('updateProgressFill');
  const progLbl = document.getElementById('updateProgressLabel');
  const btnInstall = document.getElementById('btnInstallUpdateNow');

  if (st.state === 'available') {
    if (titleEl) titleEl.textContent = `Доступно обновление Screen Time v${rel.version}`;
    if (notesEl) notesEl.textContent = rel.notes || 'Нажмите «Обновить сейчас» для автоматической установки';
    if (progWrap) progWrap.style.display = 'none';
    if (btnInstall) {
      btnInstall.style.display = 'inline-flex';
      btnInstall.disabled = false;
    }
  } else {
    if (progWrap) progWrap.style.display = 'flex';
    if (btnInstall) btnInstall.style.display = 'none';
    const pct = Math.max(0, Math.min(100, Number(st.progress_percent || 0)));
    if (progFill) progFill.style.width = `${pct}%`;
    if (progLbl) progLbl.textContent = `${pct}%`;
    if (st.state === 'downloading') {
      if (titleEl) titleEl.textContent = `Загрузка обновления v${rel.version || ''}...`;
      if (notesEl) notesEl.textContent = 'Файл проверяется по SHA-256 и установится автоматически';
    } else if (st.state === 'verifying') {
      if (titleEl) titleEl.textContent = 'Проверка целостности SHA-256...';
    } else if (st.state === 'installing') {
      if (titleEl) titleEl.textContent = 'Установка обновления — приложение скоро перезапустится';
    }
    if (!updatePollTimer) {
      updatePollTimer = setInterval(refreshUpdateStatus, 500);
    }
  }
}

async function checkUpdatesManually() {
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.check_for_updates) return;
  const desc = document.getElementById('settingsUpdateStatus');
  if (desc) desc.textContent = 'Проверяю наличие обновлений...';
  updateBannerDismissed = false;
  try {
    const st = await window.pywebview.api.check_for_updates();
    renderUpdateBanner(st);
    if (st.state === 'available' && st.available_update) {
      showToast(`Доступна версия v${st.available_update.version}!`);
    } else if (st.state === 'up_to_date') {
      showToast('У вас последняя версия программы');
    } else if (st.state === 'error') {
      showToast(st.error || 'Не удалось проверить обновления');
    }
  } catch (err) {
    console.error('Check updates failed:', err);
    showToast('Ошибка проверки обновлений');
  }
}

async function startAppUpdate() {
  if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.install_available_update) return;
  try {
    const res = await window.pywebview.api.install_available_update();
    if (res && (res.status === 'started' || res.status === 'already_running')) {
      refreshUpdateStatus();
      if (!updatePollTimer) {
        updatePollTimer = setInterval(refreshUpdateStatus, 500);
      }
    } else {
      showToast((res && res.message) || 'Не удалось запустить обновление');
    }
  } catch (err) {
    console.error('Install update failed:', err);
    showToast('Ошибка запуска обновления');
  }
}

function dismissUpdateBanner() {
  updateBannerDismissed = true;
  const banner = document.getElementById('updateBanner');
  if (banner) banner.style.display = 'none';
}

// App Initialization
function initApp() {
  if (isInitialized) return;
  isInitialized = true;

  setupMainChartHoverListeners();
  setupDetailChartHoverListeners();
  loadSettings();
  loadData();
  pollLiveStatus();
  setTimeout(refreshUpdateStatus, 2500);

  // Adaptive live polling (2s normal, 1s in Focus / Mini HUD)
  ensureLivePollingInterval(2000);

  // Re-fetch accumulated data only every 15 seconds in the background
  setInterval(() => {
    if (!document.hidden && !isMiniMode) {
      if (detailExe) {
        loadAppDetail();
      } else if (currentView === 'focus') {
        loadFocusData();
      } else if (currentView === 'restrictions') {
        loadRestrictions();
      } else if (currentView === 'analytics') {
        loadAnalytics();
      } else if (currentView === 'friends') {
        loadFriends(false);
      } else {
        loadData();
      }
    }
  }, 15000);
}

window.addEventListener('pywebviewready', initApp);

document.addEventListener('DOMContentLoaded', () => {
  const checkTimer = setInterval(() => {
    if (window.pywebview && window.pywebview.api) {
      clearInterval(checkTimer);
      initApp();
    }
  }, 50);
});

// ========================================================
// Friends, Leaderboard & Privacy Center (v4.0)
// ========================================================
async function toggleAppHiddenFromDetail() {
  if (!detailExe || !window.pywebview || !window.pywebview.api) return;
  const chk = document.getElementById('chkDetailHideFromFriends');
  const hidden = Boolean(chk && chk.checked);
  const label = (currentDetailData && currentDetailData.name) || detailExe;
  try {
    const res = await window.pywebview.api.toggle_privacy_rule('app', detailExe, hidden, label);
    if (res && res.status === 'ok') {
      showToast(hidden ? `${label} скрыто от друзей` : `${label} снова видно друзьям`);
      if (currentDetailData) currentDetailData.is_hidden_from_friends = hidden;
    }
  } catch (err) {
    console.error('Failed to toggle detail privacy:', err);
  }
}

async function loadFriends(forceSync = false) {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    const [dashRes, privRes] = await Promise.all([
      window.pywebview.api.get_friends_dashboard(Boolean(forceSync)),
      window.pywebview.api.get_privacy_catalog(),
    ]);
    currentFriendsData = dashRes;
    currentPrivacyCatalog = privRes;
    renderFriends();
    renderPrivacyCatalog();
  } catch (err) {
    console.error('Failed to load friends dashboard:', err);
  }
}

async function manualSyncFriends() {
  const badge = document.getElementById('friendSyncStatusBadge');
  if (badge) badge.textContent = 'Синхронизация...';
  await loadFriends(true);
  if (currentFriendsData && currentFriendsData.online) {
    showToast('Данные друзей синхронизированы');
  } else {
    showToast('Не удалось связаться с сервером друзей');
  }
}

function renderFriends() {
  const d = currentFriendsData;
  if (!d) return;

  const p = d.profile || {};
  const avBtn = document.getElementById('btnMyAvatar');
  if (avBtn) avBtn.textContent = p.avatar || '🚀';
  const nameInp = document.getElementById('inputFriendDisplayName');
  if (nameInp && document.activeElement !== nameInp) nameInp.value = p.display_name || '';
  const stInp = document.getElementById('inputFriendStatus');
  if (stInp && document.activeElement !== stInp) stInp.value = p.status_text || '';
  const idText = document.getElementById('myFriendIdText');
  if (idText) idText.textContent = p.friend_id || 'ST-••••-••••';

  const syncBadge = document.getElementById('friendSyncStatusBadge');
  if (syncBadge) {
    syncBadge.className = 'friend-sync-pill ' + (d.online ? 'online' : 'offline');
    if (d.online) {
      const tsStr = d.last_sync_ts ? new Date(d.last_sync_ts * 1000).toLocaleTimeString('ru-RU', { hour: '2-digit', minute: '2-digit' }) : 'сейчас';
      syncBadge.textContent = `Онлайн • ${tsStr}`;
    } else {
      syncBadge.textContent = d.last_error ? `Офлайн (${d.last_error})` : 'Офлайн';
    }
  }

  const chkLive = document.getElementById('chkFriendShowLiveApp');
  if (chkLive) chkLive.checked = p.show_live_app !== false;
  const chkInv = document.getElementById('chkFriendInvisible');
  if (chkInv) chkInv.checked = Boolean(p.invisible_mode);
  const chkHideTot = document.getElementById('chkFriendHideFromTotal');
  if (chkHideTot) chkHideTot.checked = Boolean(p.hide_from_total);

  // Incoming & Outgoing requests
  const incoming = Array.isArray(d.incoming_requests) ? d.incoming_requests : [];
  const outgoing = Array.isArray(d.outgoing_requests) ? d.outgoing_requests : [];
  const navBadge = document.getElementById('navFriendsBadge');
  if (navBadge) {
    if (incoming.length > 0) {
      navBadge.style.display = 'inline-flex';
      navBadge.textContent = String(incoming.length);
    } else {
      navBadge.style.display = 'none';
    }
  }

  const reqWrap = document.getElementById('friendRequestsWrap');
  if (reqWrap) {
    if (incoming.length === 0 && outgoing.length === 0) {
      reqWrap.style.display = 'none';
      reqWrap.innerHTML = '';
    } else {
      reqWrap.style.display = 'flex';
      let html = '';
      incoming.forEach(r => {
        html += `
          <div class="friend-req-row">
            <div class="friend-req-left">
              <span>${escapeHtml(r.avatar || '👤')}</span>
              <strong>${escapeHtml(r.display_name || r.friend_id)}</strong>
              <span class="kpi-sub" style="margin:0;">(${escapeHtml(r.friend_id)}) хочет видеть ваше время</span>
            </div>
            <div class="friend-req-actions">
              <button class="btn-primary" style="padding:5px 10px;font-size:12px;" onclick="respondFriendReq('${escapeHtml(r.friend_id)}','accept')">Принять</button>
              <button class="btn-danger" style="padding:5px 10px;font-size:12px;" onclick="respondFriendReq('${escapeHtml(r.friend_id)}','decline')">Отклонить</button>
            </div>
          </div>`;
      });
      outgoing.forEach(r => {
        html += `
          <div class="friend-req-row">
            <div class="friend-req-left">
              <span>${escapeHtml(r.avatar || '👤')}</span>
              <span>Исходящая заявка для <strong>${escapeHtml(r.display_name || r.friend_id)}</strong> (${escapeHtml(r.friend_id)})</span>
            </div>
            <span class="apps-count-badge">Ожидает</span>
          </div>`;
      });
      reqWrap.innerHTML = html;
    }
  }

  // Friends Grid
  const friends = Array.isArray(d.friends) ? d.friends : [];
  const cntBadge = document.getElementById('friendsCountBadge');
  if (cntBadge) cntBadge.textContent = String(friends.length);
  const grid = document.getElementById('friendsGrid');
  if (grid) {
    if (friends.length === 0) {
      grid.innerHTML = `<div class="detail-empty-inline" style="grid-column:1/-1;">Пока нет добавленных друзей. Скопируйте свой ID <strong>${escapeHtml(p.friend_id || '')}</strong> и отправьте другу, или введите ID друга выше.</div>`;
    } else {
      grid.innerHTML = friends.map(f => {
        const dotCls = f.is_online ? (f.live_status === 'focus' ? 'focus' : (f.live_status === 'idle' ? 'idle' : 'active')) : '';
        const statusLabel = !f.is_online ? 'Офлайн' : (f.live_status === 'focus' ? 'В фокусе' : (f.live_status === 'idle' ? 'Неактивен' : 'Онлайн'));
        const topApps = Array.isArray(f.top_apps) ? f.top_apps.slice(0, 3) : [];
        const topSites = Array.isArray(f.top_sites) ? f.top_sites.slice(0, 2) : [];
        const previewHtml = [
          ...topApps.map(a => `<div class="friend-top-item"><span>📱 ${escapeHtml(a.name)}</span><strong>${formatDurationShort(a.seconds || 0)}</strong></div>`),
          ...topSites.map(s => `<div class="friend-top-item"><span>🌐 ${escapeHtml(s.name)}</span><strong>${formatDurationShort(s.seconds || 0)}</strong></div>`),
        ].join('') || '<div class="friend-top-item"><span>Нет открытой статистики за сегодня</span></div>';

        return `
          <div class="friend-card">
            <div class="friend-card-head">
              <div class="friend-card-user">
                <div class="friend-card-avatar">
                  <span>${escapeHtml(f.avatar || '👤')}</span>
                  <span class="friend-status-dot ${dotCls}" title="${escapeHtml(statusLabel)}"></span>
                </div>
                <div style="min-width:0;">
                  <div class="friend-card-title">${escapeHtml(f.display_name || f.friend_id)}</div>
                  <div class="friend-card-sub">${escapeHtml(f.status_text || statusLabel)}</div>
                </div>
              </div>
              <button class="btn-secondary-sm" style="padding:4px 8px;font-size:11px;" onclick="removeFriendConfirm('${escapeHtml(f.friend_id)}','${escapeHtml(f.display_name || f.friend_id)}')" title="Удалить из друзей">✕</button>
            </div>

            ${f.live_app_name ? `<div class="friend-live-pill">🟢 Сейчас: <strong>${escapeHtml(f.live_app_name)}</strong></div>` : ''}

            <div class="friend-card-metrics">
              <div class="friend-metric-box">
                <span class="friend-metric-lbl">Сегодня</span>
                <span class="friend-metric-val">${formatDurationShort(f.today_total_seconds || 0)}</span>
              </div>
              <div class="friend-metric-box">
                <span class="friend-metric-lbl">Неделя</span>
                <span class="friend-metric-val">${formatDurationShort(f.week_total_seconds || 0)}</span>
              </div>
              <div class="friend-metric-box">
                <span class="friend-metric-lbl">Фокус</span>
                <span class="friend-metric-val">${Math.round(f.focus_score || 0)}%</span>
              </div>
            </div>

            <div class="friend-top-preview">${previewHtml}</div>

            <div class="friend-card-actions">
              <div class="nudge-bar">
                <button class="nudge-btn" onclick="sendFriendNudgeUi('${escapeHtml(f.friend_id)}','🔥','Красавчик, отличный темп!')" title="Поддержать">🔥</button>
                <button class="nudge-btn" onclick="sendFriendNudgeUi('${escapeHtml(f.friend_id)}','👀','Как успехи?')" title="Подмигнуть">👀</button>
                <button class="nudge-btn" onclick="sendFriendNudgeUi('${escapeHtml(f.friend_id)}','☕','Пора на перерыв!')" title="Позвать на перерыв">☕</button>
                <button class="nudge-btn" onclick="sendFriendNudgeUi('${escapeHtml(f.friend_id)}','💪','Держи фокус!')" title="Зарядить на фокус">💪</button>
              </div>
              <button class="btn-primary" style="padding:5px 10px;font-size:12px;" onclick="openFriendCompare('${escapeHtml(f.friend_id)}')">Сравнить</button>
            </div>
          </div>`;
      }).join('');
    }
  }

  renderFriendsLeaderboard();
}

function setLeaderboardSort(mode) {
  leaderboardSort = mode === 'time' ? 'time' : 'focus';
  document.getElementById('btnLbFocus')?.classList.toggle('active', leaderboardSort === 'focus');
  document.getElementById('btnLbTime')?.classList.toggle('active', leaderboardSort === 'time');
  renderFriendsLeaderboard();
}

function renderFriendsLeaderboard() {
  const listEl = document.getElementById('friendsLeaderboardList');
  if (!listEl || !currentFriendsData) return;
  const d = currentFriendsData;
  const p = d.profile || {};
  const mySnap = d.my_snapshot || {};

  const entries = [
    {
      id: p.friend_id || 'ME',
      name: `${p.display_name || 'Вы'} (Вы)`,
      avatar: p.avatar || '🚀',
      focus: Number(mySnap.focus_score || 0),
      weekSec: Number(mySnap.week_total_seconds || 0),
      isMe: true,
    },
    ...(d.friends || []).map(f => ({
      id: f.friend_id,
      name: f.display_name || f.friend_id,
      avatar: f.avatar || '👤',
      focus: Number(f.focus_score || 0),
      weekSec: Number(f.week_total_seconds || 0),
      isMe: false,
    })),
  ];

  entries.sort((a, b) => (leaderboardSort === 'time' ? b.weekSec - a.weekSec : b.focus - a.focus));
  const medals = ['🥇', '🥈', '🥉'];

  listEl.innerHTML = entries.map((e, i) => `
    <div class="lb-row ${e.isMe ? 'me' : ''}">
      <div class="lb-left">
        <span class="lb-rank">${medals[i] || (i + 1)}</span>
        <span>${escapeHtml(e.avatar)}</span>
        <span style="font-size:13px;font-weight:${e.isMe ? '700' : '500'};">${escapeHtml(e.name)}</span>
      </div>
      <span class="lb-val">${leaderboardSort === 'time' ? formatDurationShort(e.weekSec) : `${Math.round(e.focus)}% фокуса`}</span>
    </div>
  `).join('');
}

function switchPrivacyTab(tab) {
  privacyTab = tab === 'sites' ? 'sites' : 'apps';
  document.getElementById('btnPrivacyTabApps')?.classList.toggle('active', privacyTab === 'apps');
  document.getElementById('btnPrivacyTabSites')?.classList.toggle('active', privacyTab === 'sites');
  renderPrivacyCatalog();
}

function renderPrivacyCatalog() {
  const listEl = document.getElementById('privacyCatalogList');
  const countEl = document.getElementById('privacyHiddenCount');
  if (!listEl || !currentPrivacyCatalog) return;

  const apps = currentPrivacyCatalog.apps || [];
  const sites = currentPrivacyCatalog.sites || [];
  const totalHidden = apps.filter(a => a.is_hidden).length + sites.filter(s => s.is_hidden).length;
  if (countEl) countEl.textContent = `${totalHidden} скрыто`;

  const q = (document.getElementById('inputPrivacySearch')?.value || '').trim().toLowerCase();
  const items = (privacyTab === 'sites' ? sites : apps).filter(item =>
    !q || (item.name || '').toLowerCase().includes(q) || (item.target_id || '').toLowerCase().includes(q)
  );

  if (items.length === 0) {
    listEl.innerHTML = '<div class="detail-empty-inline">Ничего не найдено. Вы можете добавить приложение или сайт вручную кнопкой «+ Скрыть».</div>';
    return;
  }

  listEl.innerHTML = items.map(item => `
    <div class="privacy-row ${item.is_hidden ? 'hidden-item' : ''}">
      <div class="privacy-row-left">
        <span class="category-dot" style="background-color:${escapeHtml(item.color || '#8E8E93')};"></span>
        <div style="min-width:0;">
          <div class="privacy-row-name">${escapeHtml(item.name || item.target_id)}</div>
          <div class="privacy-row-sub">${escapeHtml(item.target_id)}${item.seconds ? ` • ${formatDurationShort(item.seconds)}` : ''}</div>
        </div>
      </div>
      <label class="ios-switch" title="${item.is_hidden ? 'Скрыто от друзей' : 'Видно друзьям'}">
        <input type="checkbox" ${item.is_hidden ? 'checked' : ''} onchange="togglePrivacyCatalogItem('${privacyTab === 'sites' ? 'site' : 'app'}','${escapeHtml(item.target_id)}',this.checked,'${escapeHtml(item.name || item.target_id)}')">
        <span class="slider"></span>
      </label>
    </div>
  `).join('');
}

async function togglePrivacyCatalogItem(ruleType, targetId, hidden, displayLabel) {
  if (!window.pywebview || !window.pywebview.api) return;
  try {
    const res = await window.pywebview.api.toggle_privacy_rule(ruleType, targetId, Boolean(hidden), displayLabel);
    if (res && res.status === 'ok') {
      currentPrivacyCatalog = await window.pywebview.api.get_privacy_catalog();
      renderPrivacyCatalog();
      showToast(hidden ? `${displayLabel} скрыто от друзей` : `${displayLabel} открыто для друзей`);
    }
  } catch (err) {
    console.error('Failed privacy toggle:', err);
  }
}

async function addManualPrivacyRule() {
  const inp = document.getElementById('inputPrivacySearch');
  const raw = (inp?.value || '').trim();
  if (!raw) {
    showToast('Введите название сайта или .exe процесса');
    return;
  }
  const ruleType = privacyTab === 'sites' ? 'site' : 'app';
  const targetId = raw.toLowerCase();
  await togglePrivacyCatalogItem(ruleType, targetId, true, raw);
  if (inp) inp.value = '';
}

async function cycleMyFriendAvatar() {
  if (!currentFriendsData || !window.pywebview || !window.pywebview.api) return;
  const cur = (currentFriendsData.profile && currentFriendsData.profile.avatar) || '🚀';
  const idx = FRIEND_AVATARS.indexOf(cur);
  const next = FRIEND_AVATARS[(idx + 1) % FRIEND_AVATARS.length];
  const btn = document.getElementById('btnMyAvatar');
  if (btn) btn.textContent = next;
  const res = await window.pywebview.api.update_friend_profile({ avatar: next });
  if (res && res.status === 'ok') {
    await loadFriends(false);
  }
}

async function saveMyFriendProfile() {
  if (!window.pywebview || !window.pywebview.api) return;
  const displayName = (document.getElementById('inputFriendDisplayName')?.value || '').trim();
  const statusText = (document.getElementById('inputFriendStatus')?.value || '').trim();
  const res = await window.pywebview.api.update_friend_profile({
    display_name: displayName || 'Пользователь',
    status_text: statusText,
  });
  if (res && res.status === 'ok') {
    showToast('Профиль обновлён');
    await loadFriends(false);
  } else {
    showToast((res && res.message) || 'Не удалось обновить профиль');
  }
}

async function onFriendQuickOptionChanged() {
  if (!window.pywebview || !window.pywebview.api) return;
  const opts = {
    show_live_app: Boolean(document.getElementById('chkFriendShowLiveApp')?.checked),
    invisible_mode: Boolean(document.getElementById('chkFriendInvisible')?.checked),
    hide_from_total: Boolean(document.getElementById('chkFriendHideFromTotal')?.checked),
  };
  await window.pywebview.api.set_friend_privacy_options(opts);
  showToast('Настройки приватности сохранены');
  await loadFriends(false);
}

async function copyMyFriendId() {
  const txt = document.getElementById('myFriendIdText')?.textContent || '';
  if (!txt || txt.includes('•')) {
    showToast('ID ещё загружается...');
    return;
  }
  try {
    await navigator.clipboard.writeText(txt);
    showToast(`ID скопирован: ${txt}`);
  } catch {
    showToast(`Ваш ID: ${txt}`);
  }
}

async function sendFriendRequestFromUi() {
  if (!window.pywebview || !window.pywebview.api) return;
  const inp = document.getElementById('inputAddFriendId');
  const tid = (inp?.value || '').trim().toUpperCase();
  if (!tid) {
    showToast('Введите ID друга (например, ST-7A9K-4M2P)');
    return;
  }
  const res = await window.pywebview.api.send_friend_request(tid);
  if (res && res.status === 'ok') {
    if (inp) inp.value = '';
    const msgMap = {
      accepted: 'Вы теперь друзья!',
      pending: 'Заявка отправлена!',
      already_friends: 'Вы уже в списке друзей',
      already_pending: 'Заявка уже отправлена ранее',
    };
    showToast(msgMap[res.result] || 'Заявка отправлена');
    await loadFriends(false);
  } else {
    showToast((res && res.message) || 'Ошибка отправки заявки');
  }
}

async function respondFriendReq(requesterId, action) {
  if (!window.pywebview || !window.pywebview.api) return;
  const res = await window.pywebview.api.respond_friend_request(requesterId, action);
  if (res && res.status === 'ok') {
    showToast(action === 'accept' ? 'Друг добавлен!' : 'Заявка отклонена');
    await loadFriends(false);
  }
}

async function removeFriendConfirm(friendId, name) {
  if (!window.pywebview || !window.pywebview.api) return;
  const res = await window.pywebview.api.remove_friend(friendId);
  if (res && res.status === 'ok') {
    showToast(`${name} удалён(а) из друзей`);
    await loadFriends(false);
  }
}

async function sendFriendNudgeUi(toId, emoji, message) {
  if (!window.pywebview || !window.pywebview.api) return;
  const res = await window.pywebview.api.send_friend_nudge(toId, emoji, message);
  if (res && res.status === 'ok') {
    showToast(`Отправлено: ${emoji} ${message}`);
  } else {
    showToast((res && res.message) || 'Подождите немного перед следующей реакцией');
  }
}

function openFriendCompare(friendId) {
  if (!currentFriendsData) return;
  const f = (currentFriendsData.friends || []).find(x => x.friend_id === friendId);
  if (!f) return;
  const my = currentFriendsData.my_snapshot || {};
  const myProf = currentFriendsData.profile || {};

  document.getElementById('compareFriendAvatar').textContent = f.avatar || '👤';
  document.getElementById('compareFriendName').textContent = `${myProf.display_name || 'Вы'} vs ${f.display_name || f.friend_id}`;
  document.getElementById('compareFriendSub').textContent = f.status_text || (f.is_online ? 'Сейчас в сети' : 'Офлайн');

  const bodyEl = document.getElementById('compareModalBody');
  const myAppsHtml = (my.top_apps || []).slice(0, 5).map(a => `<div class="friend-top-item"><span>${escapeHtml(a.name)}</span><strong>${formatDurationShort(a.seconds || 0)}</strong></div>`).join('') || '<div class="kpi-sub">Нет данных</div>';
  const fAppsHtml = (f.top_apps || []).slice(0, 5).map(a => `<div class="friend-top-item"><span>${escapeHtml(a.name)}</span><strong>${formatDurationShort(a.seconds || 0)}</strong></div>`).join('') || '<div class="kpi-sub">Нет данных</div>';
  const mySitesHtml = (my.top_sites || []).slice(0, 4).map(s => `<div class="friend-top-item"><span>🌐 ${escapeHtml(s.name)}</span><strong>${formatDurationShort(s.seconds || 0)}</strong></div>`).join('') || '<div class="kpi-sub">Нет данных</div>';
  const fSitesHtml = (f.top_sites || []).slice(0, 4).map(s => `<div class="friend-top-item"><span>🌐 ${escapeHtml(s.name)}</span><strong>${formatDurationShort(s.seconds || 0)}</strong></div>`).join('') || '<div class="kpi-sub">Нет данных</div>';

  bodyEl.innerHTML = `
    <div class="compare-kpis-grid">
      <div class="compare-kpi-card">
        <span class="friend-metric-lbl">Сегодня (Вы / Друг)</span>
        <span class="friend-metric-val">${formatDurationShort(my.today_total_seconds || 0)} / ${formatDurationShort(f.today_total_seconds || 0)}</span>
      </div>
      <div class="compare-kpi-card">
        <span class="friend-metric-lbl">Неделя (Вы / Друг)</span>
        <span class="friend-metric-val">${formatDurationShort(my.week_total_seconds || 0)} / ${formatDurationShort(f.week_total_seconds || 0)}</span>
      </div>
      <div class="compare-kpi-card">
        <span class="friend-metric-lbl">Фокус-индекс</span>
        <span class="friend-metric-val">${Math.round(my.focus_score || 0)}% / ${Math.round(f.focus_score || 0)}%</span>
      </div>
    </div>
    <div class="compare-cols">
      <div class="compare-col-box">
        <h4>${escapeHtml(myProf.avatar || '🚀')} ${escapeHtml(myProf.display_name || 'Вы')} — Топ</h4>
        ${myAppsHtml}
        <h4 style="margin-top:6px;">Сайты</h4>
        ${mySitesHtml}
      </div>
      <div class="compare-col-box">
        <h4>${escapeHtml(f.avatar || '👤')} ${escapeHtml(f.display_name || f.friend_id)} — Топ</h4>
        ${fAppsHtml}
        <h4 style="margin-top:6px;">Сайты</h4>
        ${fSitesHtml}
      </div>
    </div>
  `;

  document.getElementById('friendCompareModal').style.display = 'flex';
}

function closeFriendCompare() {
  const m = document.getElementById('friendCompareModal');
  if (m) m.style.display = 'none';
}
