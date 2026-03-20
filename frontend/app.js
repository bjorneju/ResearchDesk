/**
 * ResearchDesk — app.js
 * Single-page app logic. No framework; plain ES2022.
 */

const ResearchDeskApp = {

  // ── Core state ─────────────────────────────────────────
  chatHistory: [],
  isSending: false,
  isGenerating: false,

  state: {
    activeTab: 'all',
    sidePanel: null,          // null | { type, data }
    projects: [],             // array of project name strings
    scheduleData: {},         // { 'YYYY-MM-DD': [{...blocks}] }
    chatOpen: false,
    tasks: [],                // parsed task objects
    briefSections: null,      // parsed briefing sections
    rawTaskMarkdown: '',      // raw task markdown for re-parsing after updates
    todayTaskTitles: [],      // titles of tasks selected for today (briefing + manually added)
    suggestionCache: {},      // keyed by task title
  },

  // ── Init ───────────────────────────────────────────────
  async init() {
    this._restoreDate();
    this._restoreState();
    this._restoreChat();
    this._bindEvents();
    this._renderScheduleGrid();   // render empty grid immediately

    await Promise.all([
      this.checkAuthStatus(),
      this.loadTasks(),
      this._loadProjects(),
      this._autoLoadBriefing(),
    ]);

    // Update now-line every minute
    this._positionNowLine();
    setInterval(() => this._positionNowLine(), 60_000);
  },

  _restoreDate() {
    const el = document.getElementById('today-date');
    if (!el) return;
    const d = new Date();
    el.textContent = d.toLocaleDateString('en-US', {
      weekday: 'long', year: 'numeric', month: 'long', day: 'numeric',
    });
  },

  _restoreState() {
    try {
      const saved = sessionStorage.getItem('rd_state');
      if (saved) {
        const parsed = JSON.parse(saved);
        if (parsed.activeTab)        this.state.activeTab = parsed.activeTab;
        if (parsed.scheduleData)     this.state.scheduleData = parsed.scheduleData;
        if (parsed.todayTaskTitles)  this.state.todayTaskTitles = parsed.todayTaskTitles;
      }
    } catch { /* ignore */ }
    this._applyTab(this.state.activeTab, false);
  },

  _saveState() {
    try {
      sessionStorage.setItem('rd_state', JSON.stringify({
        activeTab:       this.state.activeTab,
        scheduleData:    this.state.scheduleData,
        todayTaskTitles: this.state.todayTaskTitles,
      }));
    } catch { /* quota exceeded */ }
  },

  _bindEvents() {
    // Tabs
    document.querySelectorAll('.tab-btn').forEach(btn => {
      btn.addEventListener('click', () => this.switchTab(btn.dataset.tab));
    });

    // Top bar buttons
    document.getElementById('btn-generate')
      .addEventListener('click', () => this.generateBriefing());
    document.getElementById('btn-regenerate')
      ?.addEventListener('click', () => this.regenerateBriefing());
    document.getElementById('btn-settings')
      .addEventListener('click', () => this.toggleSettings());
    document.getElementById('btn-chat')
      .addEventListener('click', () => this.openChat());

    // Chat drawer
    document.getElementById('btn-chat-close')
      .addEventListener('click', () => this.closeChat());
    document.getElementById('btn-send')
      .addEventListener('click', () => this.sendChat());
    document.getElementById('chat-input')
      .addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); this.sendChat(); }
      });
    document.getElementById('chat-input')
      .addEventListener('input', (e) => {
        e.target.style.height = 'auto';
        e.target.style.height = Math.min(e.target.scrollHeight, 140) + 'px';
      });

    // Side panel close
    document.getElementById('btn-side-close')
      .addEventListener('click', () => this.closeSidePanel());

    // Brief panel cards
    document.getElementById('card-quick-status')
      .addEventListener('click', () => this._openBriefCard('quickstatus'));
    document.getElementById('card-quick-status')
      .addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') this._openBriefCard('quickstatus'); });
    document.getElementById('card-focus')
      .addEventListener('click', () => this._openBriefCard('focus'));
    document.getElementById('card-focus')
      .addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') this._openBriefCard('focus'); });
    document.getElementById('card-goal-week')
      .addEventListener('click', () => this._openBriefCard('goalweek'));
    document.getElementById('card-goal-week')
      .addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') this._openBriefCard('goalweek'); });
    document.getElementById('card-goal-longterm')
      .addEventListener('click', () => this._openBriefCard('goallong'));
    document.getElementById('card-goal-longterm')
      .addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') this._openBriefCard('goallong'); });

    // Single add-task button
    document.getElementById('btn-add-task')
      ?.addEventListener('click', () => this._openAddTaskPanel());

    document.getElementById('btn-review-tasks')
      ?.addEventListener('click', () => this.openSidePanel('review', {}));

    // End Day
    document.getElementById('btn-end-day')
      .addEventListener('click', () => this.endDay());
    document.getElementById('btn-eod-close')
      .addEventListener('click', () => this._closeEodModal());
    document.querySelector('.eod-modal-backdrop')
      ?.addEventListener('click', () => this._closeEodModal());
  },

  // ── Tab switching ──────────────────────────────────────
  switchTab(tab) {
    if (this.state.activeTab === tab) return;
    this.state.activeTab = tab;
    this._applyTab(tab, true);
    this._saveState();
  },

  _applyTab(tab, animate) {
    // Update tab button states
    document.querySelectorAll('.tab-btn').forEach(btn => {
      const active = btn.dataset.tab === tab;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-selected', String(active));
    });

    // Show/hide panels
    const panels = {
      brief:    document.getElementById('panel-brief'),
      schedule: document.getElementById('panel-schedule'),
      tasks:    document.getElementById('panel-tasks'),
      all:      document.getElementById('panel-all'),
    };
    Object.entries(panels).forEach(([key, el]) => {
      if (!el) return;
      el.classList.toggle('hidden', key !== tab);
    });

    // Re-render as needed when switching to a tab
    if (tab === 'schedule') this._renderScheduleGrid();
    if (tab === 'all') this._renderAllPanel();
  },

  // ── Auth ───────────────────────────────────────────────
  async checkAuthStatus() {
    try {
      const data = await this._fetch('/auth/status');
      this._renderStatusBar(data);
      if (!data.authenticated) {
        document.getElementById('auth-banner').classList.remove('hidden');
      }
    } catch {
      this._renderStatusBar({ authenticated: false, email: null, error: true });
    }
  },

  _renderStatusBar(data) {
    const bar = document.getElementById('status-bar');
    if (!bar) return;
    if (data.error) {
      bar.innerHTML = `<span class="status-pill"><span class="status-dot error"></span><span>Status unavailable</span></span>`;
      return;
    }
    const authDot  = data.authenticated ? 'ok' : 'warn';
    const authText = data.authenticated ? (data.email || 'Google connected') : 'Not connected';
    bar.innerHTML = `<span class="status-pill" title="Google auth status">
      <span class="status-dot ${authDot}"></span>
      <span>${this._esc(authText)}</span>
    </span>`;
  },

  _appendContextHealth(tokens) {
    const pill = document.getElementById('token-pill');
    if (!pill) return;
    pill.textContent = `~${Number(tokens).toLocaleString()} tokens`;
    pill.classList.remove('hidden');
  },

  // ── Briefing ───────────────────────────────────────────
  async generateBriefing() {
    if (this.isGenerating) return;
    this.isGenerating = true;

    const btn     = document.getElementById('btn-generate');
    const loading = document.getElementById('briefing-loading');
    const errEl   = document.getElementById('briefing-error');

    btn.disabled = true;
    loading.classList.remove('hidden');
    errEl.classList.add('hidden');

    try {
      const data = await this._fetch('/api/briefing/generate', { method: 'POST' });
      if (data.error) throw new Error(data.error);
      this._applyBriefingData(data);
    } catch (err) {
      errEl.textContent = `Could not generate briefing: ${err.message}`;
      errEl.classList.remove('hidden');
    } finally {
      loading.classList.add('hidden');
      btn.disabled = false;
      this.isGenerating = false;
    }
  },

  async regenerateBriefing() {
    if (this.isGenerating) return;
    this.isGenerating = true;

    const btn     = document.getElementById('btn-regenerate');
    const loading = document.getElementById('briefing-loading');
    const errEl   = document.getElementById('briefing-error');

    if (btn) btn.disabled = true;
    loading.classList.remove('hidden');
    errEl.classList.add('hidden');

    try {
      const data = await this._fetch('/api/briefing/regenerate', { method: 'POST' });
      if (data.error) throw new Error(data.error);
      this._applyBriefingData(data);
    } catch (err) {
      errEl.textContent = `Could not regenerate briefing: ${err.message}`;
      errEl.classList.remove('hidden');
    } finally {
      loading.classList.add('hidden');
      if (btn) btn.disabled = false;
      this.isGenerating = false;
    }
  },

  async _autoLoadBriefing() {
    try {
      const data = await this._fetch('/api/briefing/morning');
      if (data.error || !data.briefing) return;
      this._applyBriefingData(data);
    } catch { /* silently ignore — user can click Generate */ }
  },

  _applyBriefingData(data) {
    // Parse and store
    this.state.briefSections = this._parseBriefingSections(data.briefing || '');
    const today = this._todayStr();
    this.state.scheduleData[today] = this._parseScheduleMarkdown(data.schedule || '');

    // Infer which tasks are selected for today from the schedule
    this.state.todayTaskTitles = this._inferTodayTasks(this.state.scheduleData[today]);
    this._saveState();

    // Show cached-at indicator if applicable
    const metaEl = document.getElementById('brief-meta');
    const genAtEl = document.getElementById('brief-generated-at');
    if (metaEl && genAtEl) {
      if (data.cached && data.generated_at) {
        const t = new Date(data.generated_at);
        const hhmm = t.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        genAtEl.textContent = `Generated at ${hhmm}`;
        metaEl.classList.remove('hidden');
      } else {
        genAtEl.textContent = '';
        metaEl.classList.remove('hidden');
      }
    }

    // Render all panels
    this._renderBriefPanel();

    // Show follow-up question if present
    const rawBriefing = data.briefing || '';
    const followupQ = this._extractFollowup(rawBriefing);
    if (followupQ) {
      // Reset state: hide addendum, clear input
      document.getElementById('briefing-addendum')?.classList.add('hidden');
      const inp = document.getElementById('followup-input');
      if (inp) inp.value = '';
      this._showFollowup(followupQ, rawBriefing);
    } else {
      document.getElementById('briefing-followup')?.classList.add('hidden');
    }

    this._renderScheduleGrid();
    this._renderAllPanel();

    // Check schedule/task consistency after both are rendered
    setTimeout(() => this.reconcileScheduleAndTasks(), 500);

    if (data.context_health?.token_estimate != null) {
      this._appendContextHealth(data.context_health.token_estimate);
    }
  },

  _extractFollowup(briefingText) {
    // Extract the Follow-up block from the raw briefing text.
    // The block is delimited by: ---\n**Follow-up:** <question>
    const match = briefingText.match(/---\r?\n\*\*Follow-up:\*\* (.+)/);
    return match ? match[1].trim() : null;
  },

  _showFollowup(question, rawBriefing) {
    const container = document.getElementById('briefing-followup');
    const qEl       = document.getElementById('followup-question');
    const errEl     = document.getElementById('followup-error');
    if (!container || !qEl) return;

    // Clone-and-replace button to drop any stale listeners from a previous render
    const oldBtn = document.getElementById('followup-submit');
    const submitBtn = oldBtn.cloneNode(true);
    oldBtn.replaceWith(submitBtn);

    qEl.textContent = question;
    container.classList.remove('hidden');

    submitBtn.addEventListener('click', async () => {
      const userResponse = document.getElementById('followup-input').value.trim();
      if (!userResponse) return;

      submitBtn.disabled = true;
      submitBtn.textContent = 'Adding…';
      errEl.classList.add('hidden');

      try {
        const data = await this._fetch('/api/briefing/followup', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ briefing: rawBriefing, user_response: userResponse }),
        });
        if (data.error) throw new Error(data.error);

        // Render addendum
        const addendumEl = document.getElementById('briefing-addendum');
        const contentEl  = document.getElementById('addendum-content');
        if (addendumEl && contentEl) {
          contentEl.innerHTML = marked.parse(data.addendum || '');
          addendumEl.classList.remove('hidden');
        }

        // Hide the input after successful submission
        container.classList.add('hidden');
      } catch (err) {
        errEl.textContent = `Could not add context: ${err.message}`;
        errEl.classList.remove('hidden');
        submitBtn.disabled = false;
        submitBtn.textContent = 'Add context';
      }
    }, { once: true });
  },

  // Parse briefing markdown into sections
  _parseBriefingSections(text) {
    const sections = { quickStatus: '', focus: '', urgent: [], goalsWeek: '', goalsLong: '' };
    if (!text) return sections;

    // Try to split on markdown headers
    const headerRegex = /^#{1,3}\s+(.+)/gm;
    const parts = [];
    let lastIndex = 0;
    let m;
    while ((m = headerRegex.exec(text)) !== null) {
      if (lastIndex < m.index) {
        parts.push({ title: null, body: text.slice(lastIndex, m.index).trim() });
      }
      const bodyStart = m.index + m[0].length;
      parts.push({ title: m[1].trim(), bodyStart });
      lastIndex = bodyStart;
    }
    if (lastIndex < text.length) {
      parts.push({ title: parts.length ? parts[parts.length - 1]?.title : null, body: text.slice(lastIndex).trim() });
    }

    // Resolve body for each part
    const resolved = [];
    for (let i = 0; i < parts.length; i++) {
      if (parts[i].bodyStart !== undefined) {
        const end = parts[i + 1]?.bodyStart !== undefined
          ? parts[i + 1].bodyStart - parts[i + 1].title.length - 5  // rough
          : text.length;
        parts[i].body = text.slice(parts[i].bodyStart, end).trim();
        delete parts[i].bodyStart;
      }
      resolved.push(parts[i]);
    }

    // Map sections by title keywords
    for (const { title, body } of resolved) {
      if (!body) continue;
      const t = (title || '').toLowerCase();
      if (!title && !sections.quickStatus) {
        sections.quickStatus = body;
      } else if (/status|summary|overview|brief/.test(t) && !sections.quickStatus) {
        sections.quickStatus = body;
      } else if (/focus|recommend|priority/.test(t) && !sections.focus) {
        sections.focus = body;
      } else if (/urgent|critical|immediate|action/.test(t) && !sections.urgent.length) {
        sections.urgent = body.split('\n')
          .filter(l => /^[-*]/.test(l.trim()))
          .map(l => {
            const raw = l.replace(/^[-*]\s+/, '').trim();
            const priority = /!!|urgent|critical/i.test(raw) ? 'high' : 'medium';
            return { text: raw, priority };
          });
      } else if (/this week|weekly|week.{0,5}goal/.test(t) && !sections.goalsWeek) {
        sections.goalsWeek = body;
      } else if (/long.term|ongoing|broader|strategic/.test(t) && !sections.goalsLong) {
        sections.goalsLong = body;
      }
    }

    // If no clear status section, use first paragraph
    if (!sections.quickStatus) {
      sections.quickStatus = text.split('\n\n')[0] || text.substring(0, 500);
    }

    return sections;
  },

  _renderBriefPanel() {
    const s = this.state.briefSections;
    if (!s) return;

    // Quick status
    const qsEl = document.getElementById('brief-quick-status');
    if (qsEl) qsEl.innerHTML = this.renderMarkdown(s.quickStatus);

    // Focus
    const focusEl = document.getElementById('brief-focus');
    if (focusEl) {
      focusEl.innerHTML = s.focus
        ? this.renderMarkdown(s.focus)
        : '<span class="empty-state">No specific focus recommendation.</span>';
    }

    // Urgent items
    const urgentEl = document.getElementById('brief-urgent-list');
    if (urgentEl) {
      if (!s.urgent.length) {
        urgentEl.innerHTML = '<span class="empty-state">No urgent items flagged.</span>';
      } else {
        urgentEl.innerHTML = s.urgent.map((item, i) => `
          <div class="urgent-item" role="button" tabindex="0" data-urgent-idx="${i}"
               aria-label="Edit urgent item">
            <span class="urgent-dot ${item.priority}"></span>
            <span>${this._esc(item.text)}</span>
          </div>`).join('');
        urgentEl.querySelectorAll('.urgent-item').forEach(el => {
          const idx = parseInt(el.dataset.urgentIdx);
          el.addEventListener('click', () => this._openUrgentItemPanel(idx));
          el.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') this._openUrgentItemPanel(idx); });
        });
      }
    }

    // Goals — use raw briefing text if available
    const gwEl = document.getElementById('brief-goal-week');
    if (gwEl) {
      gwEl.innerHTML = s.goalsWeek
        ? this.renderMarkdown(s.goalsWeek)
        : '<span class="empty-state">—</span>';
    }

    const glEl = document.getElementById('brief-goal-longterm');
    if (glEl) {
      glEl.innerHTML = s.goalsLong
        ? this.renderMarkdown(s.goalsLong)
        : '<span class="empty-state">—</span>';
    }
  },

  // Match schedule block titles to task titles to identify today's selected tasks.
  // Returns an array of task title strings.
  _inferTodayTasks(scheduleBlocks) {
    const matched = [];
    if (!scheduleBlocks?.length || !this.state.tasks.length) return matched;

    const normalise = str => str.toLowerCase()
      .replace(/[\[\]()\*_`~]/g, '')   // strip markdown punctuation
      .replace(/\s+/g, ' ').trim();

    for (const task of this.state.tasks) {
      const taskNorm = normalise(task.title);
      if (taskNorm.length < 4) continue;

      for (const block of scheduleBlocks) {
        const blockNorm = normalise(block.title);

        // Exact or substring match in either direction
        if (blockNorm.includes(taskNorm) || taskNorm.includes(blockNorm)) {
          matched.push(task.title);
          break;
        }

        // Word-overlap match: ≥2 significant words in common
        const taskWords  = taskNorm.split(' ').filter(w => w.length > 3);
        const blockWords = new Set(blockNorm.split(' ').filter(w => w.length > 3));
        const overlap    = taskWords.filter(w => blockWords.has(w));
        if (overlap.length >= 2) {
          matched.push(task.title);
          break;
        }
      }
    }
    return matched;
  },

  // Find the task object that best matches a schedule block title, or null.
  _findTaskForBlock(block) {
    const normalise = str => str.toLowerCase().replace(/[\[\]()\*_`~]/g, '').replace(/\s+/g, ' ').trim();
    const blockNorm = normalise(block.title);
    for (const task of this.state.tasks) {
      const taskNorm = normalise(task.title);
      if (taskNorm.length < 4) continue;
      if (blockNorm.includes(taskNorm) || taskNorm.includes(blockNorm)) return task;
      const taskWords  = taskNorm.split(' ').filter(w => w.length > 3);
      const blockWords = new Set(blockNorm.split(' ').filter(w => w.length > 3));
      if (taskWords.filter(w => blockWords.has(w)).length >= 2) return task;
    }
    return null;
  },

  // ── Schedule ───────────────────────────────────────────
  _parseScheduleMarkdown(md) {
    if (!md) return [];
    const blocks = [];
    const lines = md.split('\n');
    let headerPassed = false;

    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed.startsWith('|')) continue;
      // Skip separator row
      if (/^\|[\s\-:|]+\|/.test(trimmed)) { headerPassed = true; continue; }
      if (!headerPassed) { headerPassed = true; continue; } // skip header row

      const cols = trimmed.split('|')
        .filter((_, i, a) => i > 0 && i < a.length - 1)
        .map(c => c.trim());
      if (cols.length < 2) continue;

      const timeStr = cols[0];
      const title   = cols[1];
      const notes   = cols[2] || '';

      // Parse time range: "09:00–10:30", "09:00-10:30", "9:00 - 10:30"
      const tm = timeStr.match(/(\d{1,2}):(\d{2})\s*[–\-\u2013]\s*(\d{1,2}):(\d{2})/);
      let startH = 9, startM = 0, endH = 10, endM = 0;
      if (tm) {
        startH = parseInt(tm[1]); startM = parseInt(tm[2]);
        endH   = parseInt(tm[3]); endM   = parseInt(tm[4]);
      } else {
        const sm = timeStr.match(/(\d{1,2}):(\d{2})/);
        if (sm) { startH = parseInt(sm[1]); startM = parseInt(sm[2]); endH = startH + 1; }
      }

      if (endH < 8 || startH >= 17) continue;
      startH = Math.max(8, startH);
      endH   = Math.min(17, endH);

      const t = title.toLowerCase();
      let type = 'work';
      if (/\bbreak\b|lunch|coffee|rest|physical break/.test(t))    type = 'break';
      else if (/meeting|call|sync|standup|review|interview/.test(t)) type = 'meeting';
      else if (/focus|writing|research|analysis|deep|reading|draft|code/.test(t)) type = 'focus';

      // Extract subtype label for break blocks (text after " — " separator)
      let subtype = null;
      if (type === 'break') {
        const sep = title.indexOf(' — ');
        if (sep >= 0) subtype = title.slice(sep + 3).trim();
        else if (/^lunch$/i.test(title.trim())) subtype = 'lunch';
      }

      blocks.push({
        id: `sb-${blocks.length}`,
        title,
        notes,
        start: `${String(startH).padStart(2,'0')}:${String(startM).padStart(2,'0')}`,
        end:   `${String(endH).padStart(2,'0')}:${String(endM).padStart(2,'0')}`,
        startH, startM, endH, endM,
        type,
        subtype,
      });
    }
    return blocks;
  },

  _renderScheduleGrid() {
    const grid = document.getElementById('week-grid');
    if (!grid) return;
    grid.innerHTML = '';

    const today  = new Date();
    const todayDow = today.getDay(); // 0=Sun

    // Get Monday of current week
    const weekStart = new Date(today);
    weekStart.setDate(today.getDate() - (todayDow === 0 ? 6 : todayDow - 1));

    const days = [];
    for (let i = 0; i < 5; i++) {
      const d = new Date(weekStart);
      d.setDate(weekStart.getDate() + i);
      days.push(d);
    }

    const todayStr = this._todayStr();
    const scheduleBlocks = this.state.scheduleData[todayStr] || [];

    // ── Corner cell (row 1, col 1) ──
    const corner = document.createElement('div');
    corner.className = 'grid-time-label';
    corner.style.gridColumn = '1';
    corner.style.gridRow    = '1';
    corner.style.borderBottom = '2px solid var(--border)';
    grid.appendChild(corner);

    // ── Day headers (row 1, cols 2-6) ──
    const DAY_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri'];
    days.forEach((day, i) => {
      const col = i + 2;
      const isToday = this._dateStr(day) === todayStr;
      const isPast  = day < today && !isToday;

      const hdr = document.createElement('div');
      hdr.className = 'grid-day-header' + (isToday ? ' today' : '');
      hdr.style.gridColumn = String(col);
      hdr.style.gridRow    = '1';

      hdr.innerHTML = `
        <div>${DAY_NAMES[i]}</div>
        <div class="day-number">${day.getDate()}</div>`;
      grid.appendChild(hdr);
    });

    // ── Time labels (col 1, rows 2-10) ──
    for (let h = 8; h <= 16; h++) {
      const row = h - 8 + 2;
      const lbl = document.createElement('div');
      lbl.className = 'grid-time-label';
      lbl.style.gridColumn = '1';
      lbl.style.gridRow    = String(row);
      lbl.textContent = `${String(h).padStart(2,'0')}:00`;
      grid.appendChild(lbl);
    }

    // ── Background cells (rows 2-10, cols 2-6) ──
    days.forEach((day, i) => {
      const col = i + 2;
      const isToday = this._dateStr(day) === todayStr;
      const dayMidnight   = new Date(day);   dayMidnight.setHours(0,0,0,0);
      const todayMidnight = new Date(today); todayMidnight.setHours(0,0,0,0);
      const isPast = dayMidnight < todayMidnight;

      for (let r = 2; r <= 10; r++) {
        const cell = document.createElement('div');
        cell.className = 'grid-cell';
        if (isPast) cell.classList.add('past-day');
        else if (isToday) cell.classList.add('today-col');
        else cell.classList.add('future-col');
        cell.style.gridColumn = String(col);
        cell.style.gridRow    = String(r);
        grid.appendChild(cell);
      }
    });

    // ── Schedule blocks for today ──
    const todayDowAdj = today.getDay();
    const todayColIdx = todayDowAdj === 0 ? -1 : todayDowAdj - 1; // 0=Mon index, -1=weekend

    if (todayColIdx >= 0 && todayColIdx <= 4 && scheduleBlocks.length) {
      const col = todayColIdx + 2;
      scheduleBlocks.forEach(block => {
        const startRow = Math.max(2, block.startH - 8 + 2);
        const span     = Math.max(1, Math.ceil((block.endH * 60 + block.endM - block.startH * 60 - block.startM) / 60));

        // Find a matching task for this block
        const matchedTask = this._findTaskForBlock(block);

        const el = document.createElement('div');
        el.className = `sched-block type-${block.type}`;
        el.style.gridColumn = String(col);
        el.style.gridRow    = `${startRow} / span ${span}`;
        el.innerHTML = `
          <div class="sched-block-title">${this._esc(block.title)}</div>
          <div class="sched-block-time">${this._esc(block.start)}–${this._esc(block.end)}</div>
          ${matchedTask?.project ? `<div class="sched-block-task-tag" style="background:${this._projectColor(matchedTask.project)}">${this._esc(matchedTask.project)}</div>` : ''}`;
        if (block.type === 'break') {
          el.addEventListener('click', e => this.openBreakAction(e, block, todayStr));
        } else {
          el.addEventListener('click', () => this.openSidePanel('schedule', { block, dateStr: todayStr }));
        }
        grid.appendChild(el);
      });
    }

    // Position now line after grid renders
    requestAnimationFrame(() => this._positionNowLine());
  },

  _positionNowLine() {
    const line = document.getElementById('now-line');
    const grid = document.getElementById('week-grid');
    if (!line || !grid) return;

    const now    = new Date();
    const dow    = now.getDay();
    const colIdx = dow === 0 ? -1 : dow - 1; // 0=Mon, 4=Fri; -1=weekend

    if (colIdx < 0 || colIdx > 4) { line.style.display = 'none'; return; }

    const h = now.getHours() + now.getMinutes() / 60;
    if (h < 8 || h > 17) { line.style.display = 'none'; return; }

    const ROW_H  = 56;  // matches --sched-row in CSS
    const HDR_H  = 40;  // matches --sched-hdr
    const TIME_W = 44;  // matches --sched-tcol

    const gridW   = grid.offsetWidth;
    const colW    = (gridW - TIME_W) / 5;
    const topPx   = HDR_H + (h - 8) / 9 * (9 * ROW_H);
    const leftPx  = TIME_W + colIdx * colW;

    line.style.display = 'block';
    line.style.top     = `${topPx}px`;
    line.style.left    = `${leftPx}px`;
    line.style.width   = `${colW}px`;
  },

  // ── Tasks ──────────────────────────────────────────────
  async loadTasks() {
    try {
      const raw = await this._fetch('/api/tasks');
      const md  = typeof raw === 'string' ? raw : (raw?.content ?? '');
      this.state.rawTaskMarkdown = md;
      this.state.tasks = this._parseTasks(md);
      this._renderAllTaskViews();
      this.reconcileScheduleAndTasks();
    } catch (err) {
      console.error('Could not load tasks:', err.message);
    }
  },

  _parseTasks(markdown) {
    if (!markdown) return [];
    const tasks = [];
    let priority      = 'someday';
    let sectionStatus = null; // null = derive from checkbox; set by status section headers

    for (const line of markdown.split('\n')) {
      const trimmed = line.trim();

      // Detect priority section headers — clear any active status section
      if (/^#{1,3}\s+(urgent|today)/i.test(trimmed))            { priority = 'urgent';  sectionStatus = null; continue; }
      if (/^#{1,3}\s+(this\s+)?week/i.test(trimmed))            { priority = 'week';    sectionStatus = null; continue; }
      if (/^#{1,3}\s+(this\s+)?month/i.test(trimmed))           { priority = 'month';   sectionStatus = null; continue; }
      if (/^#{1,3}\s+(someday|backlog|later)/i.test(trimmed))   { priority = 'someday'; sectionStatus = null; continue; }

      // Detect status section headers (Claude often writes these)
      if (/^#{1,3}\s+(in[\s\-]*progress|doing|wip|active)/i.test(trimmed)) { sectionStatus = 'inprogress'; continue; }
      if (/^#{1,3}\s+(done|completed|finished)/i.test(trimmed))             { sectionStatus = 'done';       continue; }
      if (/^#{1,3}\s+(to[\s\-]*do|todo|pending|not started)/i.test(trimmed)){ sectionStatus = 'todo';       continue; }

      // Any other header — keep priority, clear section status
      if (/^#{1,3}\s/.test(trimmed)) { priority = 'someday'; sectionStatus = null; continue; }

      // Match task items: - [ ], - [x], - [/], - [~], - [>]
      const m = trimmed.match(/^[-*]\s+\[([ xX~/>/])\]\s+(.*)/);
      if (!m) continue;

      const checkChar = m[1];
      let text = m[2].trim();

      // Extract project tag: (@ProjectName) or #ProjectName
      const projM = text.match(/\(@([\w][\w\-\s]*)\)/) || text.match(/#([\w][\w\-]*)/);
      const project = projM ? projM[1].trim() : null;
      if (projM) text = text.replace(projM[0], '').trim();

      // Extract due date: [due: YYYY-MM-DD] or due:YYYY-MM-DD
      const dueM = text.match(/\[due:\s*(\d{4}-\d{2}-\d{2})\]/i) || text.match(/due:(\d{4}-\d{2}-\d{2})/i);
      const dueDate = dueM ? dueM[1] : null;
      if (dueM) text = text.replace(dueM[0], '').trim();

      // Extract time estimate: ~2h, ~90min, ~2 h, ~90 min
      const estM = text.match(/~(\d+)\s*(h|min)\b/i);
      const estimate = estM ? `${estM[1]}${estM[2].toLowerCase()}` : null;
      if (estM) text = text.replace(estM[0], '').trim();

      // Strip " — some note" suffix left after tag removal (e.g. "— completed 19 March")
      text = text.replace(/\s+[—\-]\s+.*$/, '').trim();

      // Status: checkbox char overrides section header
      // [/] and [~] and [>] all mean in-progress
      let status = sectionStatus || 'todo';
      if (checkChar === 'x' || checkChar === 'X') status = 'done';
      else if (checkChar === '/' || checkChar === '~' || checkChar === '>') status = 'inprogress';

      // Determine missing required fields (done tasks are exempt)
      const missingFields = [];
      if (status !== 'done') {
        if (!project)  missingFields.push('Project');
        if (!dueDate)  missingFields.push('Due date');
        if (!estimate) missingFields.push('Estimate');
      }
      const incomplete = missingFields.length > 0;

      tasks.push({
        id: `t${tasks.length}`,
        title: text,
        priority,
        status,
        project,
        dueDate,
        estimate,
        incomplete,
        missingFields,
      });
    }

    return tasks;
  },

  _renderAllTaskViews() {
    this.renderTaskSwimlanes();
    this.renderKanban();
    this._renderCompactSwimlanes();
    this._updateReviewBadge();
  },

  _updateReviewBadge() {
    const count = this.state.tasks.filter(t => t.incomplete).length;
    const btn = document.getElementById('btn-review-tasks');
    if (!btn) return;
    btn.textContent = count > 0 ? `Review tasks (${count})` : 'Review tasks';
  },

  renderTaskSwimlanes() {
    const todaySet   = new Set(this.state.todayTaskTitles);
    const hasBriefing = todaySet.size > 0;

    const zones = { urgent: 'cards-urgent', week: 'cards-week', month: 'cards-month' };
    for (const [prio, elId] of Object.entries(zones)) {
      const container = document.getElementById(elId);
      if (!container) continue;

      // With a briefing: show only today's tasks + anything in-progress.
      // Without a briefing: show all non-backlog tasks as a sensible fallback.
      const tasks = this.state.tasks.filter(t => {
        if (t.priority !== prio) return false;
        if (!hasBriefing) return true;
        return todaySet.has(t.title) || t.status === 'inprogress';
      });

      if (!tasks.length) {
        container.innerHTML = hasBriefing
          ? '<span class="empty-state" style="font-size:12px;padding:4px 6px">None scheduled today</span>'
          : '<span class="empty-state" style="font-size:12px;padding:4px 6px">No tasks</span>';
        continue;
      }

      // Sort: active first, done last
      const sorted = [...tasks].sort((a, b) => {
        if (a.status === 'done' && b.status !== 'done') return 1;
        if (a.status !== 'done' && b.status === 'done') return -1;
        return 0;
      });

      container.innerHTML = '';
      sorted.forEach(task => {
        container.appendChild(this._makeTaskCard(task, false));
      });
    }
  },

  renderKanban() {
    const todaySet    = new Set(this.state.todayTaskTitles);
    const hasBriefing = todaySet.size > 0;

    const zones = {
      todo:       'kcards-todo',
      inprogress: 'kcards-inprogress',
      done:       'kcards-done',
    };
    for (const [status, elId] of Object.entries(zones)) {
      const container = document.getElementById(elId);
      if (!container) continue;

      const tasks = this.state.tasks.filter(t => {
        if (t.status !== status) return false;
        if (!hasBriefing) return t.priority !== 'someday';
        return todaySet.has(t.title) || t.status === 'inprogress';
      });
      container.innerHTML = '';
      tasks.forEach(task => {
        container.appendChild(this._makeKanbanCard(task));
      });

      if (!tasks.length) {
        const em = document.createElement('div');
        em.className = 'empty-state';
        em.style.cssText = 'font-size:11px;padding:6px 4px';
        em.textContent = 'Empty';
        container.appendChild(em);
      }
    }
  },

  _makeTaskCard(task, compact) {
    const card = document.createElement('div');
    card.className = 'task-card' + (task.status === 'done' ? ' done-card' : '');

    const cb = document.createElement('input');
    cb.type    = 'checkbox';
    cb.className = 'task-card-check';
    cb.checked  = task.status === 'done';
    cb.setAttribute('aria-label', `Mark "${task.title}" complete`);
    cb.addEventListener('click', (e) => {
      e.stopPropagation();
      this.updateTaskCheckbox(task, cb.checked);
    });

    const body = document.createElement('div');
    body.className = 'task-card-body';

    const title = document.createElement('div');
    title.className = 'task-card-title';
    title.textContent = task.title;
    body.appendChild(title);

    const tags = document.createElement('div');
    tags.className = 'task-card-tags';
    if (task.project) {
      const pill = document.createElement('span');
      pill.className = 'tag-pill tag-project';
      pill.style.background = this._projectColor(task.project);
      pill.textContent = task.project;
      tags.appendChild(pill);
    }
    if (task.dueDate) {
      const pill = document.createElement('span');
      pill.className = `tag-pill tag-due ${this._dueDateClass(task.dueDate)}`;
      pill.textContent = task.dueDate;
      tags.appendChild(pill);
    }
    if (task.status === 'done') {
      const pill = document.createElement('span');
      pill.className = 'tag-pill tag-done';
      pill.textContent = 'done';
      tags.appendChild(pill);
    }
    if (task.incomplete) {
      const pill = document.createElement('span');
      pill.className = 'tag-pill tag-incomplete';
      pill.textContent = `⚠ missing: ${(task.missingFields || []).join(', ')}`;
      tags.appendChild(pill);
    }
    if (tags.children.length) body.appendChild(tags);

    card.appendChild(cb);
    card.appendChild(body);
    card.addEventListener('click', () => this.openSidePanel('task', { task }));
    return card;
  },

  _makeKanbanCard(task) {
    const card = document.createElement('div');
    const prioClass = task.priority === 'urgent' ? 'prio-urgent'
                    : task.priority === 'week'   ? 'prio-week'
                    : task.priority === 'month'  ? 'prio-month' : '';
    card.className = `kanban-card ${prioClass}` + (task.status === 'done' ? ' done-kcard' : '');

    const title = document.createElement('div');
    title.className = 'kanban-card-title';
    title.textContent = task.title;
    card.appendChild(title);

    const tags = document.createElement('div');
    tags.className = 'kanban-card-tags';
    if (task.project) {
      const pill = document.createElement('span');
      pill.className = 'tag-pill tag-project';
      pill.style.background = this._projectColor(task.project);
      pill.textContent = task.project;
      tags.appendChild(pill);
    }
    if (task.dueDate) {
      const pill = document.createElement('span');
      pill.className = `tag-pill tag-due ${this._dueDateClass(task.dueDate)}`;
      pill.textContent = task.dueDate;
      tags.appendChild(pill);
    }
    if (task.incomplete) {
      const pill = document.createElement('span');
      pill.className = 'tag-pill tag-incomplete';
      pill.textContent = `⚠ missing: ${(task.missingFields || []).join(', ')}`;
      tags.appendChild(pill);
    }
    if (tags.children.length) card.appendChild(tags);

    card.addEventListener('click', () => this.openSidePanel('task', { task }));
    return card;
  },

  async updateTaskCheckbox(task, markDone) {
    const instruction = markDone
      ? `mark '${task.title}' as complete`
      : `mark '${task.title}' as incomplete`;
    try {
      const data = await this._fetch('/api/tasks/update', {
        method: 'POST',
        body: JSON.stringify({ instruction }),
      });
      if (data.error) throw new Error(data.error);
      this.state.tasks = this._parseTasks(data.new_tasks ?? '');
      this.state.rawTaskMarkdown = data.new_tasks ?? '';
      this._renderAllTaskViews();
    } catch (err) {
      console.error('Task update failed:', err.message);
    }
  },

  _renderCompactSwimlanes() {
    const container = document.getElementById('all-tasks-content');
    if (!container) return;
    container.innerHTML = '';

    const lanes = [
      { priority: 'urgent', label: 'Urgent',     dotClass: 'urgent-dot' },
      { priority: 'week',   label: 'This week',  dotClass: 'week-dot' },
      { priority: 'month',  label: 'This month', dotClass: 'month-dot' },
    ];

    lanes.forEach(({ priority, label, dotClass }) => {
      const tasks = this.state.tasks.filter(t => t.priority === priority).slice(0, 8);
      if (!tasks.length) return;

      const lane = document.createElement('div');
      lane.className = 'compact-swimlane';

      const lbl = document.createElement('div');
      lbl.className = 'compact-swimlane-label';
      lbl.textContent = label;
      lane.appendChild(lbl);

      tasks.forEach(task => {
        const row = document.createElement('div');
        row.className = 'compact-task' + (task.status === 'done' ? ' done-compact' : '');

        const dot = document.createElement('span');
        dot.className = `compact-task-dot ${dotClass}`;
        row.appendChild(dot);

        const text = document.createElement('span');
        text.textContent = task.title;
        row.appendChild(text);

        lane.appendChild(row);
      });

      container.appendChild(lane);
    });

    if (!container.children.length) {
      container.innerHTML = '<span class="empty-state">No tasks yet.</span>';
    }
  },

  // ── All panel ──────────────────────────────────────────
  _renderAllPanel() {
    // Brief column
    const briefEl = document.getElementById('all-brief-content');
    if (briefEl && this.state.briefSections) {
      const s = this.state.briefSections;
      const combined = [s.quickStatus, s.focus].filter(Boolean).join('\n\n---\n\n');
      briefEl.innerHTML = this.renderMarkdown(combined);
    }

    // Schedule timeline
    const tlEl = document.getElementById('all-timeline');
    if (tlEl) {
      const todayStr = this._todayStr();
      const blocks   = this.state.scheduleData[todayStr] || [];
      tlEl.innerHTML = '';

      if (!blocks.length) {
        tlEl.innerHTML = '<span class="empty-state">Generate a briefing to see today\'s schedule.</span>';
      } else {
        const now    = new Date();
        const nowMin = now.getHours() * 60 + now.getMinutes();
        let   nowInserted = false;

        blocks.forEach(block => {
          const blockEndMin = block.endH * 60 + block.endM;
          const blockStartMin = block.startH * 60 + block.startM;

          // Insert now marker between past and future blocks
          if (!nowInserted && blockStartMin >= nowMin) {
            const marker = document.createElement('div');
            marker.className = 'now-marker-row';
            marker.textContent = `Now — ${now.toLocaleTimeString('en-US', {hour:'2-digit', minute:'2-digit'})}`;
            tlEl.appendChild(marker);
            nowInserted = true;
          }

          const el = document.createElement('div');
          el.className = `timeline-block type-${block.type}`;
          el.innerHTML = `
            <span class="timeline-time">${this._esc(block.start)}</span>
            <span>${this._esc(block.title)}</span>`;
          tlEl.appendChild(el);
        });
      }
    }

    // Tasks (compact swimlanes)
    this._renderCompactSwimlanes();
  },

  // ── Side panel ─────────────────────────────────────────
  openSidePanel(type, data) {
    this.state.sidePanel = { type, data };
    const panel = document.getElementById('side-panel');
    const body  = document.getElementById('side-panel-body');
    const title = document.getElementById('side-panel-title');
    if (!panel || !body || !title) return;

    body.innerHTML = '';

    if (type === 'task') {
      title.textContent = data.task.title ? 'Edit Task' : 'New Task';
      this._renderSidePanelTask(body, data.task, data.autoSuggest || false);
    } else if (type === 'brief') {
      title.textContent = data.label || 'Edit';
      this._renderSidePanelBrief(body, data);
    } else if (type === 'schedule') {
      title.textContent = 'Edit Block';
      this._renderSidePanelSchedule(body, data);
    } else if (type === 'newtask') {
      title.textContent = 'New Task';
      this._renderSidePanelTask(body, { title: '', priority: data.priority || 'someday', status: 'todo', project: null, dueDate: null, estimate: null, incomplete: false, missingFields: [] });
    } else if (type === 'review') {
      const count = this.state.tasks.filter(t => t.incomplete).length;
      title.textContent = `Incomplete Tasks (${count})`;
      this._renderSidePanelReview(body);
    }

    panel.classList.add('open');
    panel.setAttribute('aria-hidden', 'false');
  },

  closeSidePanel() {
    this.state.sidePanel = null;
    const panel = document.getElementById('side-panel');
    panel?.classList.remove('open');
    panel?.setAttribute('aria-hidden', 'true');
  },

  // Break blocks open a small inline popover with extend/skip actions only.
  openBreakAction(evt, block, dateStr) {
    this.closeBreakAction();
    const popover = document.createElement('div');
    popover.id = 'break-action-popover';
    popover.className = 'break-action-popover';
    popover.innerHTML = `
      <div class="break-action-title">${this._esc(block.title)}</div>
      <div class="break-action-time">${this._esc(block.start)}–${this._esc(block.end)}${block.notes ? ' · ' + this._esc(block.notes) : ''}</div>
      <div class="break-action-btns">
        <button class="btn btn-sm btn-primary" id="break-extend">Extend +15 min</button>
        <button class="btn btn-sm btn-ghost" id="break-skip">Skip</button>
      </div>`;
    document.body.appendChild(popover);
    const x = Math.min(evt.clientX, window.innerWidth - 210);
    const y = Math.min(evt.clientY + 8, window.innerHeight - 120);
    popover.style.left = `${x}px`;
    popover.style.top  = `${y}px`;

    document.getElementById('break-extend').addEventListener('click', () => {
      const idx = this.state.scheduleData[dateStr]?.findIndex(b => b.id === block.id) ?? -1;
      if (idx >= 0) {
        const b = this.state.scheduleData[dateStr][idx];
        const newEndMin = b.endH * 60 + b.endM + 15;
        const newEndH = Math.min(17, Math.floor(newEndMin / 60));
        const newEndM = newEndMin % 60;
        this.state.scheduleData[dateStr][idx] = {
          ...b,
          end: `${String(newEndH).padStart(2,'0')}:${String(newEndM).padStart(2,'0')}`,
          endH: newEndH, endM: newEndM,
        };
        this._saveState();
        this._renderScheduleGrid();
        this._renderAllPanel();
      }
      this.closeBreakAction();
    });

    document.getElementById('break-skip').addEventListener('click', () => {
      const blocks = this.state.scheduleData[dateStr];
      if (blocks) {
        this.state.scheduleData[dateStr] = blocks.filter(b => b.id !== block.id);
        this._saveState();
        this._renderScheduleGrid();
        this._renderAllPanel();
      }
      this.closeBreakAction();
    });

    const dismiss = e => {
      if (!popover.contains(e.target)) { this.closeBreakAction(); document.removeEventListener('click', dismiss); }
    };
    setTimeout(() => document.addEventListener('click', dismiss), 0);
  },

  closeBreakAction() {
    document.getElementById('break-action-popover')?.remove();
  },

  _renderSidePanelTask(container, task, autoSuggest = false) {
    const isNew = !task.title;
    const priorityOpts = [
      { value: 'urgent',  label: 'Urgent' },
      { value: 'week',    label: 'This week' },
      { value: 'month',   label: 'This month' },
      { value: 'someday', label: 'Someday' },
    ];
    const statusOpts = [
      { value: 'todo',       label: 'To do' },
      { value: 'inprogress', label: 'In progress' },
      { value: 'done',       label: 'Done' },
    ];

    const projectOptions = this.state.projects.map(p =>
      `<option value="${this._esc(p)}" ${task.project === p ? 'selected' : ''}>${this._esc(p)}</option>`
    ).join('');

    container.innerHTML = `
      <div class="sp-field">
        <label class="sp-label">Title</label>
        <input id="sp-title" class="sp-input" type="text" value="${this._esc(task.title || '')}" placeholder="Task title…" />
      </div>
      <div class="sp-field">
        <label class="sp-label">Priority</label>
        <select id="sp-priority" class="sp-select">
          ${priorityOpts.map(o => `<option value="${o.value}" ${task.priority === o.value ? 'selected' : ''}>${o.label}</option>`).join('')}
        </select>
      </div>
      <div class="sp-field">
        <label class="sp-label">Status</label>
        <select id="sp-status" class="sp-select">
          ${statusOpts.map(o => `<option value="${o.value}" ${task.status === o.value ? 'selected' : ''}>${o.label}</option>`).join('')}
        </select>
      </div>
      <div class="sp-field">
        <label class="sp-label">Project</label>
        <select id="sp-project" class="sp-select">
          <option value="">— No project —</option>
          ${projectOptions}
        </select>
      </div>
      <div class="sp-field">
        <label class="sp-label">Due date</label>
        <input id="sp-due" class="sp-input" type="date" value="${task.dueDate || ''}" />
      </div>
      <div class="sp-field">
        <label class="sp-label">Estimate</label>
        <input id="sp-estimate" class="sp-input" type="text"
          value="${this._esc(task.estimate || '')}"
          placeholder="e.g. 2h, 90min, 8h" />
      </div>
      ${task.incomplete ? `
      <div class="sp-field">
        <button id="sp-suggest" class="btn btn-ghost btn-sm">Suggest missing fields</button>
      </div>` : ''}
      <div class="sp-field">
        <label class="sp-label">Notes</label>
        <textarea id="sp-notes" class="sp-textarea" placeholder="Optional notes…"></textarea>
      </div>
      <div class="sp-actions">
        <button id="sp-save" class="btn btn-primary btn-sm">Save</button>
        ${!isNew ? `<button id="sp-delete" class="btn btn-danger btn-sm">Delete</button>` : ''}
      </div>
      <p class="sp-note">Changes saved to master_tasks.md and logged.</p>`;

    const _applySuggestions = (suggestions) => {
      if (suggestions.project && !task.project) {
        const sel = document.getElementById('sp-project');
        if (sel) sel.value = suggestions.project;
      }
      if (suggestions.dueDate && !task.dueDate) {
        const inp = document.getElementById('sp-due');
        if (inp) inp.value = suggestions.dueDate;
      }
      if (suggestions.estimate && !task.estimate) {
        const inp = document.getElementById('sp-estimate');
        if (inp) inp.value = suggestions.estimate;
      }
      const btn = document.getElementById('sp-suggest');
      if (btn) { btn.textContent = 'Suggestions applied'; btn.disabled = true; }
    };

    const _fetchSuggestions = async () => {
      const cached = this.state.suggestionCache[task.title];
      if (cached) { _applySuggestions(cached); return; }

      const btn = document.getElementById('sp-suggest');
      if (btn) { btn.textContent = 'Thinking…'; btn.disabled = true; }

      try {
        const data = await this._fetch('/api/tasks/suggest-fields', {
          method: 'POST',
          body: JSON.stringify({
            title: task.title,
            project: task.project || null,
            dueDate: task.dueDate || null,
            estimate: task.estimate || null,
            projects: this.state.projects,
          }),
        });
        if (data.error) throw new Error(data.error);
        this.state.suggestionCache[task.title] = data;
        _applySuggestions(data);
      } catch (err) {
        const btn2 = document.getElementById('sp-suggest');
        if (btn2) { btn2.textContent = 'Suggest missing fields'; btn2.disabled = false; }
        console.error('suggest-fields failed:', err.message);
      }
    };

    document.getElementById('sp-suggest')?.addEventListener('click', _fetchSuggestions);

    if (autoSuggest && task.incomplete) {
      _fetchSuggestions();
    }

    document.getElementById('sp-save').addEventListener('click', () => {
      this._saveSidePanelTask(task, isNew);
    });
    if (!isNew) {
      document.getElementById('sp-delete')?.addEventListener('click', () => {
        this._deleteSidePanelTask(task);
      });
    }
  },

  async _saveSidePanelTask(original, isNew) {
    const newTitle    = document.getElementById('sp-title')?.value.trim()    || '';
    const newPriority = document.getElementById('sp-priority')?.value        || 'someday';
    const newStatus   = document.getElementById('sp-status')?.value          || 'todo';
    const newProject  = document.getElementById('sp-project')?.value         || null;
    const newDue      = document.getElementById('sp-due')?.value             || null;
    const newEstimate = document.getElementById('sp-estimate')?.value.trim() || null;

    if (!newTitle) return;

    let instruction;
    if (isNew) {
      const parts = [`add task: '${newTitle}'`];
      if (newPriority !== 'someday') parts.push(`priority ${newPriority}`);
      if (newStatus !== 'todo')      parts.push(`status ${newStatus}`);
      if (newProject)                parts.push(`project ${newProject}`);
      if (newDue)                    parts.push(`due ${newDue}`);
      if (newEstimate)               parts.push(`estimate ~${newEstimate}`);
      instruction = parts.join(', ');
    } else {
      const changes = [];
      if (newTitle !== original.title)       changes.push(`rename to '${newTitle}'`);
      if (newPriority !== original.priority) {
        const map = {urgent:'urgent', week:'this week', month:'this month', someday:'someday'};
        changes.push(`set priority to ${map[newPriority]}`);
      }
      if (newStatus !== original.status) {
        const map = {todo:'to do', inprogress:'in progress', done:'done'};
        changes.push(`mark as ${map[newStatus]}`);
      }
      if ((newProject || '') !== (original.project || '')) {
        changes.push(newProject ? `assign to project ${newProject}` : 'remove project');
      }
      if ((newDue || '') !== (original.dueDate || '')) {
        changes.push(newDue ? `set due date ${newDue}` : 'remove due date');
      }
      if ((newEstimate || '') !== (original.estimate || '')) {
        changes.push(newEstimate ? `set estimate to ~${newEstimate}` : 'remove estimate');
      }
      if (!changes.length) { this.closeSidePanel(); return; }
      instruction = `update task '${original.title}': ${changes.join(', ')}`;
    }

    const btn = document.getElementById('sp-save');
    if (btn) { btn.disabled = true; btn.textContent = 'Saving…'; }

    try {
      const data = await this._fetch('/api/tasks/update', {
        method: 'POST',
        body: JSON.stringify({ instruction }),
      });
      if (data.error) throw new Error(data.error);
      this.state.tasks = this._parseTasks(data.new_tasks ?? '');
      this.state.rawTaskMarkdown = data.new_tasks ?? '';
      this._renderAllTaskViews();
      this.closeSidePanel();
    } catch (err) {
      if (btn) { btn.disabled = false; btn.textContent = 'Save'; }
      console.error('Save task failed:', err.message);
    }
  },

  async _deleteSidePanelTask(task) {
    if (!confirm(`Delete task "${task.title}"?`)) return;
    const btn = document.getElementById('sp-delete');
    if (btn) { btn.disabled = true; }

    try {
      const data = await this._fetch('/api/tasks/update', {
        method: 'POST',
        body: JSON.stringify({ instruction: `remove task: '${task.title}'` }),
      });
      if (data.error) throw new Error(data.error);
      this.state.tasks = this._parseTasks(data.new_tasks ?? '');
      this.state.rawTaskMarkdown = data.new_tasks ?? '';
      this._renderAllTaskViews();
      this.closeSidePanel();
    } catch (err) {
      if (btn) { btn.disabled = false; }
      console.error('Delete task failed:', err.message);
    }
  },

  _renderSidePanelBrief(container, { type, label, content }) {
    container.innerHTML = `
      <div class="sp-field">
        <label class="sp-label">${this._esc(label)}</label>
        <textarea id="sp-brief-content" class="sp-textarea" style="min-height:140px"
          placeholder="Enter content…">${this._esc(content || '')}</textarea>
      </div>
      <div class="sp-actions">
        <button id="sp-save" class="btn btn-primary btn-sm">Save note</button>
      </div>
      <p class="sp-note">Saved to today's daily log.</p>`;

    document.getElementById('sp-save').addEventListener('click', async () => {
      const text = document.getElementById('sp-brief-content').value.trim();
      if (!text) return;
      const btn = document.getElementById('sp-save');
      btn.disabled = true; btn.textContent = 'Saving…';
      try {
        await this._fetch('/api/log', {
          method: 'POST',
          body: JSON.stringify({ content: `[${label}] ${text}` }),
        });
        this.closeSidePanel();
      } catch (err) {
        btn.disabled = false; btn.textContent = 'Save note';
        console.error('Log save failed:', err.message);
      }
    });
  },

  _renderSidePanelSchedule(container, { block, dateStr }) {
    const typeOpts = [
      { value: 'focus',   label: 'Deep focus' },
      { value: 'work',    label: 'Work' },
      { value: 'meeting', label: 'Meeting' },
      { value: 'break',   label: 'Break' },
    ];

    container.innerHTML = `
      <div class="sp-field">
        <label class="sp-label">Title</label>
        <input id="sp-sched-title" class="sp-input" type="text" value="${this._esc(block.title)}" />
      </div>
      <div class="sp-field">
        <label class="sp-label">Start</label>
        <input id="sp-sched-start" class="sp-input" type="time" value="${this._esc(block.start)}" />
      </div>
      <div class="sp-field">
        <label class="sp-label">End</label>
        <input id="sp-sched-end" class="sp-input" type="time" value="${this._esc(block.end)}" />
      </div>
      <div class="sp-field">
        <label class="sp-label">Type</label>
        <select id="sp-sched-type" class="sp-select">
          ${typeOpts.map(o => `<option value="${o.value}" ${block.type === o.value ? 'selected' : ''}>${o.label}</option>`).join('')}
        </select>
      </div>
      <div class="sp-field">
        <label class="sp-label">Notes</label>
        <textarea id="sp-sched-notes" class="sp-textarea">${this._esc(block.notes || '')}</textarea>
      </div>
      <div class="sp-actions">
        <button id="sp-save" class="btn btn-primary btn-sm">Save</button>
      </div>`;

    document.getElementById('sp-save').addEventListener('click', async () => {
      const newTitle = document.getElementById('sp-sched-title').value.trim();
      const newStart = document.getElementById('sp-sched-start').value;
      const newEnd   = document.getElementById('sp-sched-end').value;
      const newType  = document.getElementById('sp-sched-type').value;
      const newNotes = document.getElementById('sp-sched-notes').value.trim();
      if (!newTitle) return;

      // Optimistic update
      const idx = this.state.scheduleData[dateStr]?.findIndex(b => b.id === block.id) ?? -1;
      if (idx >= 0) {
        const updated = { ...block, title: newTitle, start: newStart, end: newEnd, type: newType, notes: newNotes };
        const [sh, sm] = newStart.split(':').map(Number);
        const [eh, em] = newEnd.split(':').map(Number);
        Object.assign(updated, { startH: sh, startM: sm, endH: eh, endM: em });
        this.state.scheduleData[dateStr][idx] = updated;
        this._saveState();
        this._renderScheduleGrid();
        this._renderAllPanel();
      }

      // Log the change
      const logMsg = `Schedule update: "${block.title}" → "${newTitle}" (${newStart}–${newEnd}, ${newType}). ${newNotes}`;
      try {
        await this._fetch('/api/log', {
          method: 'POST',
          body: JSON.stringify({ content: logMsg }),
        });
      } catch { /* log failure is non-critical */ }

      this.closeSidePanel();
    });
  },

  _renderSidePanelReview(container) {
    const incomplete = this.state.tasks.filter(t => t.incomplete);

    if (!incomplete.length) {
      container.innerHTML = '<p class="sp-note" style="padding:16px 4px">All tasks are complete. Nothing to review.</p>';
      return;
    }

    // Group by number of missing fields (ascending — easiest to fix first)
    const groups = { 1: [], 2: [], 3: [] };
    for (const task of incomplete) {
      const n = task.missingFields.length;
      if (groups[n]) groups[n].push(task);
    }

    // Sort alphabetically within each group
    for (const arr of Object.values(groups)) {
      arr.sort((a, b) => a.title.localeCompare(b.title));
    }

    const labels = { 1: 'Missing 1 field', 2: 'Missing 2 fields', 3: 'Missing 3 fields' };
    container.innerHTML = '';

    for (const n of [1, 2, 3]) {
      const arr = groups[n];
      if (!arr.length) continue;

      const header = document.createElement('div');
      header.className = 'review-group-header';
      header.textContent = labels[n];
      container.appendChild(header);

      for (const task of arr) {
        const row = document.createElement('button');
        row.className = 'review-row';
        row.innerHTML = `
          <span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${this._esc(task.title)}</span>
          <span class="tag-pill tag-incomplete" style="flex-shrink:0">⚠ ${this._esc((task.missingFields || []).join(', '))}</span>`;
        row.addEventListener('click', () => {
          this.openSidePanel('task', { task, autoSuggest: true });
        });
        container.appendChild(row);
      }
    }
  },

  // Brief card openers
  _openBriefCard(type) {
    const s = this.state.briefSections;
    const map = {
      quickstatus: { label: 'Quick Status',      content: s?.quickStatus || '' },
      focus:       { label: 'Recommended Focus', content: s?.focus || '' },
      goalweek:    { label: 'This Week\'s Goals', content: s?.goalsWeek || '' },
      goallong:    { label: 'Long-term Goals',   content: s?.goalsLong || '' },
    };
    const info = map[type];
    if (info) this.openSidePanel('brief', { type, ...info });
  },

  _openUrgentItemPanel(idx) {
    const item = this.state.briefSections?.urgent[idx];
    if (!item) return;
    this.openSidePanel('brief', {
      type: 'urgent',
      label: 'Urgent Item',
      content: item.text,
    });
  },

  _openAddTaskPanel() {
    const panel = document.getElementById('side-panel');
    const body  = document.getElementById('side-panel-body');
    const title = document.getElementById('side-panel-title');
    if (!panel || !body || !title) return;

    title.textContent = 'Add Task';
    body.innerHTML = '';

    // ── Create new section ──
    const newSection = document.createElement('div');
    newSection.innerHTML = `
      <div class="sp-field">
        <label class="sp-label">New task title</label>
        <input id="sp-quick-title" class="sp-input" type="text" placeholder="Describe the task…" autocomplete="off" />
      </div>
      <div class="sp-field">
        <label class="sp-label">Priority</label>
        <select id="sp-quick-priority" class="sp-select">
          <option value="urgent">Urgent</option>
          <option value="week">This week</option>
          <option value="month">This month</option>
          <option value="someday" selected>Someday</option>
        </select>
      </div>
      <div class="sp-actions">
        <button id="sp-quick-save" class="btn btn-primary btn-sm">Create task</button>
      </div>`;
    body.appendChild(newSection);

    document.getElementById('sp-quick-save').addEventListener('click', () => {
      this._quickCreateTask();
    });
    document.getElementById('sp-quick-title').addEventListener('keydown', (e) => {
      if (e.key === 'Enter') this._quickCreateTask();
    });
    document.getElementById('sp-quick-title').focus();

    // ── Divider + full task picker (all to-do tasks, including backlog) ──
    const todaySet = new Set(this.state.todayTaskTitles);
    const todo = this.state.tasks.filter(t => t.status === 'todo');
    if (todo.length) {
      const divider = document.createElement('div');
      divider.className = 'sp-picker-divider';
      divider.textContent = 'Or add from backlog';
      body.appendChild(divider);

      const list = document.createElement('div');
      list.className = 'sp-picker-list';
      todo.forEach(task => {
        const isToday = todaySet.has(task.title);
        const row = document.createElement('button');
        row.className = 'sp-picker-row' + (isToday ? ' sp-picker-row-today' : '');
        const prioColor = task.priority === 'urgent' ? 'var(--error)'
                        : task.priority === 'week'   ? 'var(--amber)'
                        : 'var(--muted)';
        row.innerHTML = `
          <span class="sp-picker-dot" style="background:${prioColor}"></span>
          <span class="sp-picker-title">${this._esc(task.title)}</span>
          ${task.project ? `<span class="tag-pill tag-project" style="background:${this._projectColor(task.project)}">${this._esc(task.project)}</span>` : ''}
          ${isToday ? '<span class="sp-picker-today-badge">today</span>' : ''}`;
        row.addEventListener('click', () => {
          // Add to today's task set and open edit panel
          if (!todaySet.has(task.title)) {
            this.state.todayTaskTitles.push(task.title);
            this._saveState();
            this._renderAllTaskViews();
          }
          this.openSidePanel('task', { task });
        });
        list.appendChild(row);
      });
      body.appendChild(list);
    }

    panel.classList.add('open');
    panel.setAttribute('aria-hidden', 'false');
    this.state.sidePanel = { type: 'addtask', data: {} };
  },

  async _quickCreateTask() {
    const titleEl = document.getElementById('sp-quick-title');
    const prioEl  = document.getElementById('sp-quick-priority');
    const text    = titleEl?.value.trim();
    if (!text) { titleEl?.focus(); return; }

    const priority = prioEl?.value || 'someday';
    const btn = document.getElementById('sp-quick-save');
    if (btn) { btn.disabled = true; btn.textContent = 'Creating…'; }

    const map = { urgent: 'urgent', week: 'this week', month: 'this month', someday: 'someday' };
    const instruction = `add task: '${text}', priority ${map[priority]}`;

    try {
      const data = await this._fetch('/api/tasks/update', {
        method: 'POST',
        body: JSON.stringify({ instruction }),
      });
      if (data.error) throw new Error(data.error);
      this.state.tasks = this._parseTasks(data.new_tasks ?? '');
      this.state.rawTaskMarkdown = data.new_tasks ?? '';
      // New task is automatically added to today's view
      if (!this.state.todayTaskTitles.includes(text)) {
        this.state.todayTaskTitles.push(text);
      }
      this._saveState();
      this._renderAllTaskViews();
      this.closeSidePanel();
    } catch (err) {
      if (btn) { btn.disabled = false; btn.textContent = 'Create task'; }
      console.error('Create task failed:', err.message);
    }
  },

  // ── Chat ───────────────────────────────────────────────
  openChat() {
    this.state.chatOpen = true;
    const drawer = document.getElementById('chat-drawer');
    drawer?.classList.add('open');
    drawer?.setAttribute('aria-hidden', 'false');
    document.getElementById('chat-input')?.focus();
  },

  closeChat() {
    this.state.chatOpen = false;
    const drawer = document.getElementById('chat-drawer');
    drawer?.classList.remove('open');
    drawer?.setAttribute('aria-hidden', 'true');
  },

  async sendChat() {
    if (this.isSending) return;
    const input = document.getElementById('chat-input');
    const text  = input.value.trim();
    if (!text) return;

    document.querySelector('.chat-empty')?.remove();

    this.isSending = true;
    input.value = '';
    input.style.height = 'auto';
    document.getElementById('btn-send').disabled = true;
    document.getElementById('chat-error').classList.add('hidden');

    this.chatHistory.push({ role: 'user', content: text });
    this._saveChat();
    this._appendMessage('user', text);

    const typingId = this._appendTypingIndicator();

    try {
      const data = await this._fetch('/api/chat', {
        method: 'POST',
        body: JSON.stringify({ messages: this.chatHistory }),
      });
      this._removeTypingIndicator(typingId);
      if (data.error) throw new Error(data.error);

      const reply = data.response ?? '';
      this.chatHistory.push({ role: 'assistant', content: reply });
      this._saveChat();
      this._appendMessage('assistant', reply);
    } catch (err) {
      this._removeTypingIndicator(typingId);
      const errEl = document.getElementById('chat-error');
      errEl.textContent = `Send failed: ${err.message}`;
      errEl.classList.remove('hidden');
      this.chatHistory.pop();
      this._saveChat();
    } finally {
      this.isSending = false;
      document.getElementById('btn-send').disabled = false;
      input.focus();
    }
  },

  _appendMessage(role, content) {
    const thread = document.getElementById('chat-messages');
    const wrapper = document.createElement('div');
    wrapper.className = `message ${role}`;

    const bubble = document.createElement('div');
    bubble.className = 'message-bubble';

    if (role === 'assistant') {
      const prose = document.createElement('div');
      prose.className = 'prose';
      prose.innerHTML = this.renderMarkdown(content);
      bubble.appendChild(prose);
    } else {
      bubble.textContent = content;
    }

    const meta = document.createElement('div');
    meta.className = 'message-meta';
    meta.textContent = role === 'user' ? 'You' : 'ResearchDesk';

    wrapper.appendChild(bubble);
    wrapper.appendChild(meta);
    thread.appendChild(wrapper);
    thread.scrollTop = thread.scrollHeight;
  },

  _appendTypingIndicator() {
    const id = `typing-${Date.now()}`;
    const thread = document.getElementById('chat-messages');
    const wrapper = document.createElement('div');
    wrapper.className = 'message assistant';
    wrapper.id = id;
    const bubble = document.createElement('div');
    bubble.className = 'message-bubble';
    bubble.innerHTML = `<div class="typing-indicator" aria-label="Thinking…">
      <div class="typing-dot"></div><div class="typing-dot"></div><div class="typing-dot"></div>
    </div>`;
    wrapper.appendChild(bubble);
    thread.appendChild(wrapper);
    thread.scrollTop = thread.scrollHeight;
    return id;
  },

  _removeTypingIndicator(id) {
    document.getElementById(id)?.remove();
  },

  _saveChat() {
    try { sessionStorage.setItem('rd_chat', JSON.stringify(this.chatHistory)); } catch { /* ignore */ }
  },

  _restoreChat() {
    try {
      const saved = sessionStorage.getItem('rd_chat');
      if (saved) {
        this.chatHistory = JSON.parse(saved);
        const thread = document.getElementById('chat-messages');
        thread.innerHTML = '';
        this.chatHistory.forEach(({ role, content }) => this._appendMessage(role, content));
        return;
      }
    } catch { /* ignore */ }
    const thread = document.getElementById('chat-messages');
    thread.innerHTML = '<div class="chat-empty">Ask me anything about your day, research, or tasks.</div>';
  },

  // ── End of Day ─────────────────────────────────────────
  async endDay() {
    const btn     = document.getElementById('btn-end-day');
    const modal   = document.getElementById('eod-modal');
    const loading = document.getElementById('eod-modal-loading');
    const content = document.getElementById('eod-modal-content');
    const errEl   = document.getElementById('eod-modal-error');

    btn.disabled = true;
    errEl.classList.add('hidden');
    content.classList.add('hidden');
    loading.classList.remove('hidden');
    modal.classList.remove('hidden');

    try {
      const data = await this._fetch('/api/eod/summarize', {
        method: 'POST',
        body: JSON.stringify({ messages: this.chatHistory }),
      });
      if (data.error) throw new Error(data.error);

      document.getElementById('eod-log-entry').innerHTML =
        this.renderMarkdown(data.log_entry || '');
      document.getElementById('eod-task-updates').innerHTML =
        this.renderMarkdown(data.task_updates || '');

      loading.classList.add('hidden');
      content.classList.remove('hidden');

      // Clear session chat history
      this.chatHistory = [];
      this._saveChat();

      // Refresh tasks
      this.state.tasks = this._parseTasks(data.task_updates || '');
      this.state.rawTaskMarkdown = data.task_updates || '';
      this._renderAllTaskViews();
    } catch (err) {
      loading.classList.add('hidden');
      errEl.textContent = `Could not save day: ${err.message}`;
      errEl.classList.remove('hidden');
    } finally {
      btn.disabled = false;
    }
  },

  _closeEodModal() {
    document.getElementById('eod-modal').classList.add('hidden');
  },

  // ── Settings ───────────────────────────────────────────
  toggleSettings() {
    const panel = document.getElementById('settings-panel');
    const btn   = document.getElementById('btn-settings');
    const isOpen = !panel.classList.toggle('hidden');
    btn.setAttribute('aria-expanded', String(isOpen));
    if (isOpen) {
      this._loadSettingsHealth();
      this._loadSettingsContext();
      this.loadProjects();
    }
  },

  async _loadSettingsHealth() {
    const container = document.getElementById('settings-health');
    try {
      const data = await this._fetch('/api/status');
      const checks = [
        { key: 'anthropic',    label: 'Anthropic API key' },
        { key: 'google_auth',  label: 'Google auth' },
        { key: 'memory_files', label: 'Memory files' },
        { key: 'projects_dir', label: 'Projects folder' },
      ];
      container.innerHTML = checks.map(({ key, label }) => {
        const ok = data[key];
        return `<div class="settings-health-row">
          <span class="status-dot ${ok ? 'ok' : 'warn'}"></span>
          <span>${this._esc(label)}</span>
          <span style="margin-left:auto;color:var(--${ok ? 'success' : 'amber'})">${ok ? 'OK' : 'Missing'}</span>
        </div>`;
      }).join('');
    } catch (err) {
      container.innerHTML = `<span class="settings-loading">Error: ${this._esc(err.message)}</span>`;
    }
  },

  async _loadSettingsContext() {
    const container = document.getElementById('settings-context');
    try {
      const data    = await this._fetch('/api/context/health');
      const counts  = data.token_counts || {};
      const budgets = data.budgets      || {};
      const layers  = Object.keys(counts);

      if (!layers.length) {
        container.innerHTML = '<span class="settings-loading">No data</span>';
        return;
      }

      container.innerHTML = layers.map(layer => {
        const count  = counts[layer]  ?? 0;
        const budget = budgets[layer] ?? 1;
        const pct    = Math.min(100, Math.round((count / budget) * 100));
        const over   = count > budget;
        return `<div class="settings-ctx-row">
          <span class="settings-ctx-label">${this._esc(layer)}</span>
          <div class="settings-ctx-bar-wrap">
            <div class="settings-ctx-bar${over ? ' over' : ''}" style="width:${pct}%"></div>
          </div>
          <span class="settings-ctx-tokens">${Number(count).toLocaleString()}</span>
        </div>`;
      }).join('');

      const total = data.total_tokens ?? 0;
      container.innerHTML += `<div class="settings-ctx-row" style="margin-top:5px;border-top:1px solid var(--border);padding-top:5px">
        <span class="settings-ctx-label" style="color:var(--text);font-weight:700">Total</span>
        <div class="settings-ctx-bar-wrap"></div>
        <span class="settings-ctx-tokens" style="color:var(--text);font-weight:700">${Number(total).toLocaleString()}</span>
      </div>`;
    } catch (err) {
      container.innerHTML = `<span class="settings-loading">Error: ${this._esc(err.message)}</span>`;
    }
  },

  // ── Projects ───────────────────────────────────────────
  async _loadProjects() {
    try {
      const data = await this._fetch('/api/projects/list');
      // data is an array of {name, has_brief, ...} objects
      const names = Array.isArray(data) ? data.map(p => p.name || p).filter(Boolean) : [];
      this.state.projects = names;
    } catch { /* non-critical */ }
  },

  async loadProjects() {
    const container = document.getElementById('settings-projects-list');
    if (!container) return;
    container.innerHTML = '<span class="settings-loading">Loading…</span>';
    try {
      const projects = await this._fetch('/api/projects/list');
      // Update cached names too
      if (Array.isArray(projects)) {
        this.state.projects = projects.map(p => p.name || p).filter(Boolean);
      }
      this._renderProjectList(projects);
    } catch (err) {
      container.innerHTML = `<span class="settings-loading">Error: ${this._esc(err.message)}</span>`;
    }
  },

  _renderProjectList(projects) {
    const container = document.getElementById('settings-projects-list');
    if (!projects || !projects.length) {
      container.innerHTML = '<span class="settings-loading">No project folders found.</span>';
      return;
    }
    container.innerHTML = projects.map(p => {
      const name = p.name || p;
      let badgeDot = 'warn', badgeText = 'No brief';
      if (p.has_brief && p.brief_outdated) { badgeDot = 'warn'; badgeText = 'Outdated'; }
      else if (p.has_brief) { badgeDot = 'ok'; badgeText = `Brief (${p.brief_date})`; }
      const noSrc = !p.source_files?.length;
      return `<div class="project-row" id="project-row-${this._esc(name)}">
        <div class="project-row-header">
          <span class="project-name">${this._esc(name)}</span>
          <span class="status-pill"><span class="status-dot ${badgeDot}"></span><span>${this._esc(badgeText)}</span></span>
          <button class="btn btn-ghost btn-sm" id="btn-brief-${this._esc(name)}"
            onclick="ResearchDeskApp.generateProjectBrief('${this._esc(name)}', this)"
            ${noSrc ? 'disabled title="No source files"' : ''}>Generate Brief</button>
        </div>
        <div class="project-brief-result hidden" id="brief-result-${this._esc(name)}"></div>
      </div>`;
    }).join('');
  },

  async generateProjectBrief(name, btn) {
    btn.disabled = true;
    btn.textContent = 'Generating…';
    const resultEl = document.getElementById(`brief-result-${name}`);
    if (resultEl) { resultEl.classList.add('hidden'); resultEl.innerHTML = ''; }

    try {
      const data = await this._fetch(`/api/projects/${encodeURIComponent(name)}/generate-brief`, { method: 'POST' });
      if (data.error) throw new Error(data.error);
      if (resultEl) {
        const skipped = data.sources_skipped?.length
          ? `<p class="project-brief-note">Skipped: ${this._esc(data.sources_skipped.join(', '))}</p>`
          : '';
        resultEl.innerHTML = `<div class="prose">${this.renderMarkdown(data.brief)}</div>${skipped}`;
        resultEl.classList.remove('hidden');
      }
      await this.loadProjects();
    } catch (err) {
      if (resultEl) {
        resultEl.innerHTML = `<span class="inline-error" style="display:block">Error: ${this._esc(err.message)}</span>`;
        resultEl.classList.remove('hidden');
      }
      btn.disabled = false;
      btn.textContent = 'Generate Brief';
    }
  },

  async openFolder(folderKey) {
    const msgEl = document.getElementById('settings-folder-msg');
    msgEl.className = 'settings-folder-msg';
    msgEl.classList.remove('hidden');
    msgEl.textContent = `Opening ${folderKey}/…`;
    try {
      const data = await this._fetch(`/api/open-folder?path=${encodeURIComponent(folderKey)}`);
      if (data.error) throw new Error(data.error);
      msgEl.textContent = `Opened: ${data.opened}`;
    } catch (err) {
      msgEl.classList.add('error');
      msgEl.textContent = `Could not open: ${err.message}`;
    }
  },

  // ── Utilities ──────────────────────────────────────────
  renderMarkdown(text) {
    if (!text) return '';
    if (typeof marked !== 'undefined') return marked.parse(text, { breaks: true });
    return this._esc(text).replace(/\n/g, '<br>');
  },

  _esc(str) {
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  },

  async _fetch(url, options = {}) {
    const defaults = { headers: { 'Content-Type': 'application/json' } };
    const merged   = { ...defaults, ...options, headers: { ...defaults.headers, ...(options.headers ?? {}) } };
    const res      = await fetch(url, merged);
    if (!res.ok) {
      let msg = `HTTP ${res.status}`;
      try { const j = await res.json(); msg = j.detail ?? j.error ?? msg; } catch { /* ignore */ }
      throw new Error(msg);
    }
    return res.json();
  },

  _todayStr() {
    return this._dateStr(new Date());
  },

  _dateStr(d) {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    return `${y}-${m}-${day}`;
  },

  _projectColor(name) {
    const colors = ['#1B3A6B', '#C17F2A', '#0F6E56', '#7C3AED', '#BE185D', '#0369A1'];
    let hash = 0;
    for (const c of name) hash = ((hash << 5) - hash) + c.charCodeAt(0);
    return colors[Math.abs(hash) % colors.length];
  },

  _dueDateClass(dueDate) {
    if (!dueDate) return '';
    const due = new Date(dueDate + 'T00:00:00');
    const today = new Date(); today.setHours(0, 0, 0, 0);
    const nextWeek = new Date(today); nextWeek.setDate(today.getDate() + 7);
    if (due <= today) return 'due-overdue';
    if (due <= nextWeek) return 'due-soon';
    return 'due-future';
  },

  // ── Schedule / task reconciliation ─────────────────────
  reconcileScheduleAndTasks() {
    /**
     * Compares today's schedule blocks against the task list.
     * Highlights work blocks that have no matching task card.
     *
     * Three possible states per block:
     * - matched — schedule block has a corresponding task (good)
     * - schedule only — block is in schedule but not in task board (warn)
     * - task only — task exists but isn't scheduled today (informational, not flagged)
     */
    const todayStr = this._todayStr();
    const scheduleBlocks = this.state.scheduleData[todayStr] || [];
    if (!scheduleBlocks.length || !this.state.tasks.length) return;

    // Ignore non-work blocks
    const workBlocks = scheduleBlocks.filter(block => {
      if (block.type === 'break') return false;
      const t = block.title.toLowerCase();
      return !/morning start|end.of.day|wrap|email.*admin|admin.*email|meeting prep|physical break/.test(t);
    });

    if (!workBlocks.length) return;

    // Blocks that don't match any task using existing fuzzy logic
    const scheduleOnlyBlocks = workBlocks.filter(block => !this._findTaskForBlock(block));

    // Remove any existing banner
    document.getElementById('schedule-task-mismatch')?.remove();

    if (scheduleOnlyBlocks.length === 0) return;

    const banner = document.createElement('div');
    banner.id = 'schedule-task-mismatch';
    banner.style.cssText = `
      background: #FAEEDA;
      border: 0.5px solid #C17F2A;
      border-radius: 8px;
      padding: 8px 12px;
      font-size: 12px;
      color: #854F0B;
      margin-bottom: 10px;
      display: flex;
      align-items: flex-start;
      gap: 8px;
    `;
    banner.innerHTML = `
      <span style="flex-shrink:0;">⚠️</span>
      <div>
        <strong>Schedule has tasks not in your task board:</strong>
        ${scheduleOnlyBlocks.map(b => `<div style="margin-top:3px;">· ${this._esc(b.title)}</div>`).join('')}
        <button onclick="ResearchDeskApp.fixTaskMismatch(this)" style="
          margin-top: 6px;
          padding: 3px 10px;
          border-radius: 6px;
          border: 0.5px solid #C17F2A;
          background: transparent;
          color: #854F0B;
          font-size: 11px;
          cursor: pointer;
        ">Add missing tasks →</button>
      </div>
    `;

    const tasksPanel = document.getElementById('panel-tasks');
    if (tasksPanel) {
      tasksPanel.insertBefore(banner, tasksPanel.firstChild);
    }
  },

  async fixTaskMismatch(btn) {
    /**
     * Calls the backend reconciliation endpoint which asks Claude to:
     * 1. Read the current schedule
     * 2. Read the current task list
     * 3. Add any scheduled tasks that are missing from the task list
     * 4. Return the updated task list
     */
    try {
      btn.textContent = 'Fixing…';
      btn.disabled = true;

      // Reconstruct a markdown table from parsed schedule blocks
      const todayStr = this._todayStr();
      const blocks = this.state.scheduleData[todayStr] || [];
      const scheduleText = [
        '| Time | Block | Notes |',
        '|------|-------|-------|',
        ...blocks.map(b => `| ${b.start}–${b.end} | ${b.title} | ${b.notes || ''} |`),
      ].join('\n');

      const response = await fetch('/api/tasks/reconcile', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ schedule_text: scheduleText }),
      });

      const data = await response.json();
      if (data.error) throw new Error(data.error);

      // Reload tasks and recheck
      await this.loadTasks();

    } catch (e) {
      console.error('Reconcile failed:', e);
      btn.textContent = 'Failed — try again';
      btn.disabled = false;
    }
  },
};

// ── Boot ────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => ResearchDeskApp.init());
