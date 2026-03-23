/**
 * ResearchDesk — app.js
 * Single-page app logic. No framework; plain ES2022.
 */

const ResearchDeskApp = {

  // ── Timeline constants ──────────────────────────────────
  TL_START:   8 * 60,        // 08:00 in minutes from midnight
  TL_END:     18 * 60,       // 18:00 in minutes from midnight
  PX_PER_MIN: 1.5,           // 1.5px per minute → 900px total (10h × 60 × 1.5)

  // ── Core state ─────────────────────────────────────────
  chatHistory: [],
  isSending: false,
  isGenerating: false,

  state: {
    activeTab:       'brief',
    sidePanel:       null,        // null | { type, data }
    projects:        [],
    scheduleData:       {},       // { 'YYYY-MM-DD': [{...blocks}] } — AI schedule blocks (legacy)
    scheduleSlots:      [],       // structured slots from AI [{slot, time, task_id, rationale}]
    scheduleApproved:   false,    // true once researcher clicks "Approve Schedule" today
    calendarEvents:     [],       // today's Google Calendar events
    chatOpen:           false,
    tasks:              [],       // unified task objects from /api/tasks
    briefSections:      null,
    briefCollapsed:     false,    // brief header collapsed state
    leftPanelMode:      'default',// 'default' | 'repo'
    rightShowsTimeline: false,    // in repo mode: right panel shows timeline instead of kanban
    repoFilter:         '',
    suggestionCache:    {},
  },

  // ── Init ───────────────────────────────────────────────
  async init() {
    this._restoreDate();
    this._restoreState();
    this._restoreChat();
    this._bindEvents();
    this._restoreEodState();

    await Promise.all([
      this.checkAuthStatus(),
      this.loadTasks(),
      this._loadProjects(),
      this._autoLoadBriefing(),
      this._loadCalendarEvents(),
    ]);

    this._positionTimelineNowLine();
    setInterval(() => this._positionTimelineNowLine(), 60_000);
  },

  _restoreEodState() {
    try {
      const doneDate = sessionStorage.getItem('rd_eod_done_date');
      if (doneDate === this._todayStr()) {
        const btn = document.getElementById('btn-end-day');
        if (btn) { btn.disabled = true; btn.textContent = 'Day Ended ✓'; }
      }
    } catch { /* ignore */ }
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
        const p = JSON.parse(saved);
        if (p.activeTab)          this.state.activeTab = p.activeTab;
        if (p.scheduleData)       this.state.scheduleData = p.scheduleData;
        if (p.scheduleSlots)      this.state.scheduleSlots = p.scheduleSlots;
        if (p.scheduleApproved)   this.state.scheduleApproved = p.scheduleApproved;
        if (p.leftPanelMode)      this.state.leftPanelMode = p.leftPanelMode;
        if (p.rightShowsTimeline) this.state.rightShowsTimeline = p.rightShowsTimeline;
      }
      const collapsed = localStorage.getItem('rd_brief_collapsed');
      if (collapsed !== null) this.state.briefCollapsed = collapsed === 'true';
    } catch { /* ignore */ }
    this._applyTab(this.state.activeTab, false);
    this._applyBriefCollapsed();
  },

  _saveState() {
    try {
      sessionStorage.setItem('rd_state', JSON.stringify({
        activeTab:          this.state.activeTab,
        scheduleData:       this.state.scheduleData,
        scheduleSlots:      this.state.scheduleSlots,
        scheduleApproved:   this.state.scheduleApproved,
        leftPanelMode:      this.state.leftPanelMode,
        rightShowsTimeline: this.state.rightShowsTimeline,
      }));
    } catch { /* quota exceeded */ }
  },

  _bindEvents() {
    // Tabs
    document.querySelectorAll('.tab-btn').forEach(btn => {
      btn.addEventListener('click', () => this.switchTab(btn.dataset.tab));
    });

    // Top bar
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

    // Side panel (modal)
    document.getElementById('btn-side-close')
      .addEventListener('click', () => this.closeSidePanel());
    document.getElementById('side-panel-backdrop')
      ?.addEventListener('click', () => this.closeSidePanel());

    // Brief panel cards
    const briefCards = {
      'card-quick-status': 'quickstatus',
      'card-deadlines':    'deadlines',
    };
    for (const [id, type] of Object.entries(briefCards)) {
      const el = document.getElementById(id);
      if (!el) continue;
      el.addEventListener('click', () => this._openBriefCard(type));
      el.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') this._openBriefCard(type); });
    }

    // Brief collapsible header
    document.getElementById('btn-brief-expand')
      ?.addEventListener('click', () => this._setBriefCollapsed(false));
    document.getElementById('btn-brief-collapse')
      ?.addEventListener('click', () => this._setBriefCollapsed(true));

    // Add task
    document.getElementById('btn-add-task')
      ?.addEventListener('click', () => this._openAddTaskPanel());
    document.getElementById('btn-review-tasks')
      ?.addEventListener('click', () => this.openSidePanel('review', {}));

    // Repo toggle, right-panel toggle, schedule refresh
    document.getElementById('btn-toggle-repo')
      ?.addEventListener('click', () => this._toggleRepo());
    document.getElementById('btn-toggle-right')
      ?.addEventListener('click', () => this._toggleRightPanel());
    document.getElementById('btn-refresh-schedule')
      ?.addEventListener('click', () => this._refreshSchedule());

    // Schedule approval
    document.getElementById('btn-approve-schedule')
      ?.addEventListener('click', () => this._approveSchedule());

    // Repo search
    document.getElementById('repo-search')
      ?.addEventListener('input', (e) => {
        this.state.repoFilter = e.target.value;
        this._renderRepo();
      });

    // End Day — intercepts click to show confirmation screen
    document.getElementById('btn-end-day')
      .addEventListener('click', () => this._showEodConfirmation());
    document.getElementById('btn-eod-close')
      .addEventListener('click', () => this._closeEodModal());
    document.querySelector('.eod-modal-backdrop')
      ?.addEventListener('click', () => this._closeEodModal());

    // EOD confirmation screen
    document.getElementById('btn-eod-cancel')
      ?.addEventListener('click', () => this._closeEodConfirmation());
    document.querySelector('.eod-confirm-backdrop')
      ?.addEventListener('click', () => this._closeEodConfirmation());
    document.getElementById('btn-eod-confirm')
      ?.addEventListener('click', () => this._confirmAndRunEod());
    document.getElementById('eod-confirm-add')
      ?.addEventListener('click', () => this._toggleEodAddForm(true));
    document.getElementById('eod-add-cancel')
      ?.addEventListener('click', () => this._toggleEodAddForm(false));
    document.getElementById('eod-add-save')
      ?.addEventListener('click', () => this._eodAddUnscheduledTask());

    // Drag-and-drop setup (delegate from document)
    this._bindDragDrop();
  },

  // ── Tab switching ──────────────────────────────────────
  switchTab(tab) {
    if (this.state.activeTab === tab) return;
    this.state.activeTab = tab;
    this._applyTab(tab, true);
    this._saveState();
  },

  _applyTab(tab, _animate) {
    document.querySelectorAll('.tab-btn').forEach(btn => {
      const active = btn.dataset.tab === tab;
      btn.classList.toggle('active', active);
      btn.setAttribute('aria-selected', String(active));
    });

    const panels = {
      brief:          document.getElementById('panel-brief'),
      tasksschedule:  document.getElementById('panel-tasksschedule'),
      overview:       document.getElementById('panel-overview'),
      history:        document.getElementById('panel-history'),
    };
    Object.entries(panels).forEach(([key, el]) => {
      if (!el) return;
      el.classList.toggle('hidden', key !== tab);
    });

    if (tab === 'tasksschedule') {
      this._applyLeftPanelMode();
      if (this.state.scheduleSlots?.length) this._renderScheduleProposal();
      this._renderTimeline();
      this._renderRepo();
      this._renderKanban();
      this._positionTimelineNowLine();
    }
    if (tab === 'overview') this._renderOverview();
    if (tab === 'history') this._initHistoryTab();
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

  // ── Brief collapsible header ───────────────────────────
  _setBriefCollapsed(collapsed) {
    this.state.briefCollapsed = collapsed;
    try { localStorage.setItem('rd_brief_collapsed', String(collapsed)); } catch { /* ignore */ }
    this._applyBriefCollapsed();
  },

  _applyBriefCollapsed() {
    const c = document.getElementById('brief-header-collapsed');
    const e = document.getElementById('brief-header-expanded');
    if (!c || !e) return;
    if (this.state.briefCollapsed) {
      c.classList.remove('hidden');
      e.classList.add('hidden');
    } else {
      c.classList.add('hidden');
      e.classList.remove('hidden');
    }
  },

  _updateBriefHeader() {
    const s = this.state.briefSections;
    if (!s) return;

    // Pills (collapsed view) — show first line of quick summary or deadlines count
    const focusPill  = document.getElementById('brief-header-focus');
    const energyPill = document.getElementById('brief-header-energy');
    if (focusPill) {
      const src = s.focus || s.quickStatus || '';
      if (src) {
        const firstLine = src.replace(/#+\s*/g, '').split('\n')[0].replace(/[*_`]/g, '').trim();
        focusPill.textContent = firstLine.length > 50 ? firstLine.slice(0, 48) + '…' : firstLine;
      }
    }
    if (energyPill) energyPill.textContent = '';

    // Bullets (expanded view)
    const focusVal  = document.getElementById('brief-bullet-focus-val');
    const urgentVal = document.getElementById('brief-bullet-urgent-val');
    const goalVal   = document.getElementById('brief-bullet-goal-val');

    if (focusVal) {
      const src = s.focus || s.quickStatus || '';
      const line = src.replace(/#+\s*/g, '').split('\n')[0].replace(/[*_`]/g, '').trim();
      focusVal.textContent = line.length > 80 ? line.slice(0, 78) + '…' : line;
    }
    if (urgentVal) {
      // Show deadline count if available, else urgent items
      const dlLines = s.deadlines ? s.deadlines.split('\n').filter(l => /^[-*]/.test(l.trim())).length : 0;
      urgentVal.textContent = dlLines
        ? `${dlLines} deadline${dlLines === 1 ? '' : 's'}`
        : (s.urgent?.length ? `${s.urgent.length} item${s.urgent.length === 1 ? '' : 's'}` : 'None');
    }
    if (goalVal) {
      const src = s.goalsWeek || s.deadlines || '';
      const line = src.replace(/#+\s*/g, '').split('\n').find(l => l.trim()) || '';
      goalVal.textContent = line.replace(/^[-*]\s+/, '').replace(/[*_`]/g, '').trim().slice(0, 80);
    }
  },

  // ── Briefing ───────────────────────────────────────────
  async _runBriefingStream(force = false) {
    const btn         = force
      ? document.getElementById('btn-regenerate')
      : document.getElementById('btn-generate');
    const loading     = document.getElementById('briefing-loading');
    const loadingSpan = loading?.querySelector('span');
    const errEl       = document.getElementById('briefing-error');

    if (btn) btn.disabled = true;
    loading?.classList.remove('hidden');
    errEl?.classList.add('hidden');

    const stageLabels = {
      loading_cache:       'Loading cached briefing…',
      assembling_context:  'Assembling context…',
      generating_briefing: 'Generating briefing…',
      generating_schedule: 'Generating schedule…',
    };

    let briefingText = '';
    let firstChunkReceived = false;

    await new Promise((resolve, reject) => {
      const url = force ? '/api/briefing/stream?force=true' : '/api/briefing/stream';
      const source = new EventSource(url);
      let settled = false;

      const done = (err) => {
        if (settled) return;
        settled = true;
        source.close();
        if (err) reject(err); else resolve();
      };

      source.addEventListener('stage', e => {
        const d = JSON.parse(e.data);
        if (loadingSpan) loadingSpan.textContent = stageLabels[d.stage] || d.label || 'Working…';
      });

      source.addEventListener('chunk', e => {
        const d = JSON.parse(e.data);
        briefingText += d.text;
        if (!firstChunkReceived) {
          firstChunkReceived = true;
          loading?.classList.add('hidden');
        }
        this.state.briefSections = this._parseBriefingSections(briefingText);
        this._renderBriefPanel();
      });

      source.addEventListener('done', e => {
        const d = JSON.parse(e.data);
        this._applyBriefingData({
          briefing:       d.briefing ?? briefingText,
          schedule:       d.schedule,
          context_health: d.context_health,
          cached:         d.cached,
          generated_at:   d.generated_at,
        });
        done();
      });

      source.addEventListener('error', e => {
        if (e.data) {
          try { done(new Error(JSON.parse(e.data).error || 'Unknown error')); return; }
          catch { /* fall through */ }
        }
        done(new Error('Stream connection error'));
      });

      source.onerror = () => done(new Error('Could not connect to server'));
    });
  },

  async generateBriefing() {
    if (this.isGenerating) return;
    this.isGenerating = true;
    const errEl = document.getElementById('briefing-error');
    try {
      await this._runBriefingStream(false);
    } catch (err) {
      document.getElementById('briefing-loading')?.classList.add('hidden');
      if (errEl) { errEl.textContent = `Could not generate briefing: ${err.message}`; errEl.classList.remove('hidden'); }
    } finally {
      document.getElementById('briefing-loading')?.classList.add('hidden');
      const btn = document.getElementById('btn-generate');
      if (btn) btn.disabled = false;
      this.isGenerating = false;
    }
  },

  async regenerateBriefing() {
    if (this.isGenerating) return;
    this.isGenerating = true;
    const errEl = document.getElementById('briefing-error');
    try {
      await this._runBriefingStream(true);
    } catch (err) {
      document.getElementById('briefing-loading')?.classList.add('hidden');
      if (errEl) { errEl.textContent = `Could not regenerate briefing: ${err.message}`; errEl.classList.remove('hidden'); }
    } finally {
      document.getElementById('briefing-loading')?.classList.add('hidden');
      const btn = document.getElementById('btn-regenerate');
      if (btn) btn.disabled = false;
      this.isGenerating = false;
    }
  },

  async _autoLoadBriefing() {
    try {
      const data = await this._fetch('/api/briefing/morning');
      if (data.error || !data.briefing) return;
      this._applyBriefingData(data);
    } catch { /* silently ignore */ }
  },

  _applyBriefingData(data) {
    this.state.briefSections = this._parseBriefingSections(data.briefing || '');
    const today = this._todayStr();

    // Handle structured (new) vs markdown-string (legacy) schedule
    const schedule = data.schedule;
    if (typeof schedule === 'object' && schedule !== null && Array.isArray(schedule.slots) && schedule.slots.length) {
      this.state.scheduleSlots = schedule.slots;
      // Reset approval state when fresh briefing arrives (new day / regenerated)
      const storedDate = sessionStorage.getItem('rd_schedule_approved_date');
      if (storedDate !== today) {
        this.state.scheduleApproved = false;
      }
    } else {
      // Legacy markdown schedule — parse into blocks for timeline seeding
      const md = typeof schedule === 'string' ? schedule : '';
      this.state.scheduleData[today] = this._parseScheduleMarkdown(md);
    }
    this._saveState();

    const metaEl  = document.getElementById('brief-meta');
    const genAtEl = document.getElementById('brief-generated-at');
    if (metaEl && genAtEl) {
      if (data.cached && data.generated_at) {
        const t = new Date(data.generated_at);
        const hhmm = t.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        genAtEl.textContent = `Generated at ${hhmm}`;
      } else {
        genAtEl.textContent = '';
      }
      metaEl.classList.remove('hidden');
    }

    this._renderBriefPanel();
    this._updateBriefHeader();

    const rawBriefing = data.briefing || '';
    const followupQ = this._extractFollowup(rawBriefing);
    if (followupQ) {
      document.getElementById('briefing-addendum')?.classList.add('hidden');
      const inp = document.getElementById('followup-input');
      if (inp) inp.value = '';
      this._showFollowup(followupQ, rawBriefing);
    } else {
      document.getElementById('briefing-followup')?.classList.add('hidden');
    }

    // Seed sidecar from schedule
    if (this.state.scheduleSlots?.length) {
      this._renderScheduleProposal();
      this._seedScheduleFromSlots(this.state.scheduleSlots);
    } else {
      this._seedScheduleFromBriefing(this.state.scheduleData[today] || []);
    }

    // Re-render active panels
    if (this.state.activeTab === 'tasksschedule') {
      this._renderTimeline();
      this._renderKanban();
    }
    if (this.state.activeTab === 'overview') this._renderOverview();
    else this._renderOverview(); // always update overview data

    if (data.context_health?.token_estimate != null) {
      this._appendContextHealth(data.context_health.token_estimate);
    }
  },

  _extractFollowup(briefingText) {
    const match = briefingText.match(/---\r?\n\*\*Follow-up:\*\* (.+)/);
    return match ? match[1].trim() : null;
  },

  _showFollowup(question, rawBriefing) {
    const container = document.getElementById('briefing-followup');
    const qEl       = document.getElementById('followup-question');
    const errEl     = document.getElementById('followup-error');
    if (!container || !qEl) return;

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
        const addendumEl = document.getElementById('briefing-addendum');
        const contentEl  = document.getElementById('addendum-content');
        if (addendumEl && contentEl) {
          contentEl.innerHTML = marked.parse(data.addendum || '');
          addendumEl.classList.remove('hidden');
        }
        container.classList.add('hidden');
      } catch (err) {
        errEl.textContent = `Could not add context: ${err.message}`;
        errEl.classList.remove('hidden');
        submitBtn.disabled = false;
        submitBtn.textContent = 'Add context';
      }
    }, { once: true });
  },

  _parseBriefingSections(text) {
    const sections = { quickStatus: '', deadlines: '', focus: '', urgent: [], goalsWeek: '', goalsLong: '' };
    if (!text) return sections;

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

    const resolved = [];
    for (let i = 0; i < parts.length; i++) {
      if (parts[i].bodyStart !== undefined) {
        const end = parts[i + 1]?.bodyStart !== undefined
          ? parts[i + 1].bodyStart - parts[i + 1].title.length - 5
          : text.length;
        parts[i].body = text.slice(parts[i].bodyStart, end).trim();
        delete parts[i].bodyStart;
      }
      resolved.push(parts[i]);
    }

    for (const { title, body } of resolved) {
      if (!body) continue;
      const t = (title || '').toLowerCase();
      if (!title && !sections.quickStatus) {
        sections.quickStatus = body;
      } else if (/quick.summary|status|summary|overview|brief/.test(t) && !sections.quickStatus) {
        sections.quickStatus = body;
      } else if (/deadline|upcoming/.test(t) && !sections.deadlines) {
        sections.deadlines = body;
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

    if (!sections.quickStatus) {
      sections.quickStatus = text.split('\n\n')[0] || text.substring(0, 500);
    }
    return sections;
  },

  _renderBriefPanel() {
    const s = this.state.briefSections;
    if (!s) return;

    const qsEl = document.getElementById('brief-quick-status');
    if (qsEl) qsEl.innerHTML = this.renderMarkdown(s.quickStatus);

    const dlEl = document.getElementById('brief-deadlines');
    if (dlEl) {
      dlEl.innerHTML = s.deadlines
        ? this.renderMarkdown(s.deadlines)
        : '<span class="empty-state">No upcoming deadlines.</span>';
    }

    // Legacy elements — render if still present in DOM
    const focusEl = document.getElementById('brief-focus');
    if (focusEl) {
      focusEl.innerHTML = s.focus
        ? this.renderMarkdown(s.focus)
        : '<span class="empty-state">No specific focus recommendation.</span>';
    }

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

  // ── Schedule markdown parser (AI output → blocks) ─────
  _parseScheduleMarkdown(md) {
    if (!md) return [];
    const blocks = [];
    const lines = md.split('\n');
    let headerPassed = false;

    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed.startsWith('|')) continue;
      if (/^\|[\s\-:|]+\|/.test(trimmed)) { headerPassed = true; continue; }
      if (!headerPassed) { headerPassed = true; continue; }

      const cols = trimmed.split('|')
        .filter((_, i, a) => i > 0 && i < a.length - 1)
        .map(c => c.trim());
      if (cols.length < 2) continue;

      const timeStr = cols[0];
      const title   = cols[1];
      const notes   = cols[2] || '';

      const tm = timeStr.match(/(\d{1,2}):(\d{2})\s*[–\-\u2013]\s*(\d{1,2}):(\d{2})/);
      let startH = 9, startM = 30, endH = 10, endM = 30;
      if (tm) {
        startH = parseInt(tm[1]); startM = parseInt(tm[2]);
        endH   = parseInt(tm[3]); endM   = parseInt(tm[4]);
      } else {
        const sm = timeStr.match(/(\d{1,2}):(\d{2})/);
        if (sm) { startH = parseInt(sm[1]); startM = parseInt(sm[2]); endH = startH + 1; }
      }

      const t = title.toLowerCase();
      let type = 'work';
      if (/\bbreak\b|lunch|coffee|rest|physical break/.test(t))    type = 'break';
      else if (/meeting|call|sync|standup|review|interview/.test(t)) type = 'meeting';
      else if (/focus|writing|research|analysis|deep|reading|draft|code/.test(t)) type = 'focus';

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

  // ── Tasks loading ──────────────────────────────────────
  async loadTasks() {
    try {
      const data = await this._fetch('/api/tasks');
      this.state.tasks = Array.isArray(data.tasks) ? data.tasks : [];
      this._renderAllTaskViews();
    } catch (err) {
      console.error('Could not load tasks:', err.message);
    }
  },

  _renderAllTaskViews() {
    this._renderTimeline();
    this._renderRepo();
    this._renderKanban();
    this._renderOverview();
    this._updateReviewBadge();
  },

  _updateReviewBadge() {
    const incomplete = this.state.tasks.filter(t => !t.done && t.urgency !== 'done' &&
      (!t.project || !t.due || !t.estimate)).length;
    const btn = document.getElementById('btn-review-tasks');
    if (!btn) return;
    btn.textContent = incomplete > 0 ? `Review tasks (${incomplete})` : 'Review tasks';
  },

  // ── Timeline ───────────────────────────────────────────
  _renderTimeline() {
    for (const id of ['ts-timeline', 'ts-timeline-right']) {
      const container = document.getElementById(id);
      if (container) this._renderTimelineInto(container);
    }
  },

  _renderTimelineInto(container) {
    container.innerHTML = '';
    const today = this._todayStr();
    const totalMin = this.TL_END - this.TL_START; // 450 min
    const totalPx  = totalMin * this.PX_PER_MIN;  // 900px

    container.style.height = totalPx + 'px';
    container.style.position = 'relative';

    // Time ruler (hour labels + grid lines)
    for (let m = 0; m <= totalMin; m += 60) {
      const h = Math.floor((this.TL_START + m) / 60);
      const mm = (this.TL_START + m) % 60;
      const top = m * this.PX_PER_MIN;

      const ruler = document.createElement('div');
      ruler.className = 'tl-ruler-line';
      ruler.style.top = top + 'px';
      ruler.innerHTML = `<span class="tl-ruler-label">${String(h).padStart(2,'0')}:${String(mm).padStart(2,'0')}</span>`;
      container.appendChild(ruler);
    }

    // Half-hour lines (lighter)
    for (let m = 30; m < totalMin; m += 60) {
      const top = m * this.PX_PER_MIN;
      const halfLine = document.createElement('div');
      halfLine.className = 'tl-ruler-line tl-ruler-half';
      halfLine.style.top = top + 'px';
      container.appendChild(halfLine);
    }

    // Task blocks (scheduled today)
    const scheduledTasks = this.state.tasks.filter(t =>
      t.scheduled_date === today && t.scheduled_start
    );

    // Break blocks: AI-generated + gap-fills (rendered behind task blocks)
    this._fillGapsWithBreaks(today, scheduledTasks);
    const allBreaks = (this.state.scheduleData[today] || []).filter(b => b.type === 'break');
    allBreaks.forEach(block => {
      const startMin = block.startH * 60 + block.startM - this.TL_START;
      const endMin   = block.endH * 60 + block.endM - this.TL_START;
      if (endMin <= 0 || startMin >= totalMin) return;
      const top    = Math.max(0, startMin) * this.PX_PER_MIN;
      const height = Math.max(8, (Math.min(endMin, totalMin) - Math.max(0, startMin)) * this.PX_PER_MIN);

      const el = document.createElement('div');
      el.className = 'tl-block tl-block-break';
      el.style.top    = top + 'px';
      el.style.height = height + 'px';
      el.draggable = true;
      el.dataset.blockId = block.id;
      el.innerHTML = `
        <span class="tl-block-title">${this._esc(block.subtype || block.title)}</span>
        <div class="tl-resize-handle tl-break-resize" data-block-id="${block.id}"></div>`;
      el.addEventListener('click', e => {
        if (e.target.classList.contains('tl-resize-handle')) return;
        this.openBreakAction(e, block, today);
      });
      container.appendChild(el);

      const handle = el.querySelector('.tl-break-resize');
      if (handle) this._bindBreakResize(handle, block, today);
    });

    scheduledTasks.forEach(task => {
      const [sh, sm] = (task.scheduled_start || '09:30').split(':').map(Number);
      const [eh, em] = (task.scheduled_end   || '10:30').split(':').map(Number);
      const startMin = sh * 60 + sm - this.TL_START;
      const endMin   = eh * 60 + em - this.TL_START;
      if (endMin <= 0 || startMin >= totalMin) return;

      const top    = Math.max(0, startMin) * this.PX_PER_MIN;
      const height = Math.max(24, (Math.min(endMin, totalMin) - Math.max(0, startMin)) * this.PX_PER_MIN);

      const el = document.createElement('div');
      el.className = `tl-block tl-block-task type-${this._schedType(task)}`;
      el.style.top    = top + 'px';
      el.style.height = height + 'px';
      el.draggable = true;
      el.dataset.taskId = task.id;

      el.innerHTML = `
        <div class="tl-block-title">${this._esc(task.title)}</div>
        <div class="tl-block-time">${task.scheduled_start}–${task.scheduled_end || '?'}</div>
        ${task.project ? `<span class="tl-block-project" style="background:${this._projectColor(task.project)}">${this._esc(task.project)}</span>` : ''}
        <div class="tl-resize-handle" data-task-id="${task.id}"></div>`;

      el.addEventListener('click', (e) => {
        if (e.target.classList.contains('tl-resize-handle')) return;
        this.openSidePanel('task', { task });
      });
      container.appendChild(el);

      // Resize handle
      const handle = el.querySelector('.tl-resize-handle');
      if (handle) this._bindTimelineResize(handle, task, container);
    });

    // Calendar event blocks (non-draggable, read-only overlay)
    (this.state.calendarEvents || []).forEach(evt => {
      if (!evt.start_time || !evt.end_time) return;
      let startDt, endDt;
      try { startDt = new Date(evt.start_time); endDt = new Date(evt.end_time); }
      catch { return; }
      const startMin = startDt.getHours() * 60 + startDt.getMinutes() - this.TL_START;
      const endMin   = endDt.getHours() * 60 + endDt.getMinutes() - this.TL_START;
      if (endMin <= 0 || startMin >= totalMin) return;
      const top    = Math.max(0, startMin) * this.PX_PER_MIN;
      const height = Math.max(24, (Math.min(endMin, totalMin) - Math.max(0, startMin)) * this.PX_PER_MIN);
      const fmt = dt => `${String(dt.getHours()).padStart(2,'0')}:${String(dt.getMinutes()).padStart(2,'0')}`;
      const el = document.createElement('div');
      el.className = 'tl-block tl-block-calendar';
      el.style.top    = top + 'px';
      el.style.height = height + 'px';
      el.innerHTML = `
        <div class="tl-block-title">${this._esc(evt.title)}</div>
        <div class="tl-block-time">${fmt(startDt)}–${fmt(endDt)}</div>`;
      container.appendChild(el);
    });

    this._detectCollisions(scheduledTasks);
    this._positionTimelineNowLine();
  },

  _schedType(task) {
    const t = (task.title || '').toLowerCase();
    if (/meeting|call|sync|standup|review|interview/.test(t)) return 'meeting';
    if (/focus|writing|research|analysis|deep|reading|draft|code/.test(t)) return 'focus';
    return 'work';
  },

  _positionTimelineNowLine() {
    const now = new Date();
    const nowMin = now.getHours() * 60 + now.getMinutes();
    const inRange = nowMin >= this.TL_START && nowMin <= this.TL_END;
    const top = (nowMin - this.TL_START) * this.PX_PER_MIN;
    for (const id of ['ts-now-line', 'ts-now-line-right']) {
      const line = document.getElementById(id);
      if (!line) continue;
      line.style.display = inRange ? 'block' : 'none';
      if (inRange) line.style.top = top + 'px';
    }
  },

  async _loadCalendarEvents() {
    try {
      const events = await this._fetch('/api/calendar/today');
      if (Array.isArray(events)) {
        this.state.calendarEvents = events;
        this._renderTimeline();
      }
    } catch { /* non-critical — calendar may be unavailable */ }
  },

  // Timeline resize handle binding
  _bindTimelineResize(handle, task, container) {
    handle.addEventListener('mousedown', (e) => {
      e.stopPropagation();
      e.preventDefault();
      const blockEl   = handle.closest('.tl-block-task');
      const startY    = e.clientY;
      const startH    = parseInt(blockEl.style.height);
      const origEnd   = task.scheduled_end || '10:30';
      const [eh, em]  = origEnd.split(':').map(Number);
      const origEndMin = eh * 60 + em;

      const onMove = (me) => {
        const dy       = me.clientY - startY;
        const newH     = Math.max(24, startH + dy);
        const addMin   = Math.round(dy / this.PX_PER_MIN / 5) * 5;
        const newEndMin = Math.min(this.TL_END, origEndMin + addMin);
        const newEH    = Math.floor(newEndMin / 60);
        const newEM    = newEndMin % 60;
        blockEl.style.height = newH + 'px';
        const timeEl = blockEl.querySelector('.tl-block-time');
        if (timeEl) timeEl.textContent = `${task.scheduled_start}–${String(newEH).padStart(2,'0')}:${String(newEM).padStart(2,'0')}`;
      };

      const onUp = (ue) => {
        document.removeEventListener('mousemove', onMove);
        document.removeEventListener('mouseup', onUp);
        const dy       = ue.clientY - startY;
        const addMin   = Math.round(dy / this.PX_PER_MIN / 5) * 5;
        const newEndMin = Math.min(this.TL_END, Math.max(origEndMin + 15, origEndMin + addMin));
        const newEH    = Math.floor(newEndMin / 60);
        const newEM    = newEndMin % 60;
        const newEnd   = `${String(newEH).padStart(2,'0')}:${String(newEM).padStart(2,'0')}`;
        this._patchTask(task.id, { scheduled_end: newEnd });
      };

      document.addEventListener('mousemove', onMove);
      document.addEventListener('mouseup', onUp);
    });
  },

  // Break block resize handle binding
  _bindBreakResize(handle, block, dateStr) {
    handle.addEventListener('mousedown', (e) => {
      e.stopPropagation();
      e.preventDefault();
      const blockEl  = handle.closest('.tl-block-break');
      const startY   = e.clientY;
      const startH   = parseInt(blockEl.style.height);
      const origEndMin = block.endH * 60 + block.endM;

      const onMove = (me) => {
        const dy   = me.clientY - startY;
        blockEl.style.height = Math.max(8, startH + dy) + 'px';
      };

      const onUp = (ue) => {
        document.removeEventListener('mousemove', onMove);
        document.removeEventListener('mouseup', onUp);
        const addMin    = Math.round((ue.clientY - startY) / this.PX_PER_MIN / 5) * 5;
        const newEndMin = Math.min(this.TL_END, Math.max(origEndMin + 5, origEndMin + addMin));
        const newEndH   = Math.floor(newEndMin / 60);
        const newEndM   = newEndMin % 60;
        const newEnd    = `${String(newEndH).padStart(2,'0')}:${String(newEndM).padStart(2,'0')}`;
        const blocks    = this.state.scheduleData[dateStr];
        const idx       = blocks?.findIndex(b => b.id === block.id) ?? -1;
        if (idx >= 0) {
          this.state.scheduleData[dateStr][idx] = { ...blocks[idx], endH: newEndH, endM: newEndM, end: newEnd };
          this._saveState();
          this._renderTimeline();
        }
      };

      document.addEventListener('mousemove', onMove);
      document.addEventListener('mouseup', onUp);
    });
  },

  // Recompute gap-fill break blocks and merge with AI breaks in scheduleData
  _fillGapsWithBreaks(today, scheduledTasks) {
    const toMin  = t => { const [h, m] = (t || '00:00').split(':').map(Number); return h * 60 + m; };
    const fmtMin = m => `${String(Math.floor(m / 60)).padStart(2,'0')}:${String(m % 60).padStart(2,'0')}`;

    // Keep non-gap blocks (AI-generated breaks and other types)
    const existing  = this.state.scheduleData[today] || [];
    const keepBlocks = existing.filter(b => !b.id.startsWith('gap-'));

    // Occupied intervals: tasks + non-gap schedule blocks
    const occupied = [
      ...scheduledTasks
        .filter(t => t.scheduled_start && t.scheduled_end)
        .map(t => ({ s: toMin(t.scheduled_start), e: toMin(t.scheduled_end) })),
      ...keepBlocks.map(b => ({ s: b.startH * 60 + b.startM, e: b.endH * 60 + b.endM })),
    ].sort((a, b) => a.s - b.s);

    // Merge overlapping intervals
    const merged = [];
    for (const iv of occupied) {
      if (merged.length && iv.s < merged[merged.length - 1].e) {
        merged[merged.length - 1].e = Math.max(merged[merged.length - 1].e, iv.e);
      } else {
        merged.push({ s: iv.s, e: iv.e });
      }
    }

    // Generate gap blocks for all uncovered intervals
    const gapBlocks = [];
    let cursor = this.TL_START;
    for (const iv of merged) {
      if (iv.s > cursor + 4) {
        const startH = Math.floor(cursor / 60), startM = cursor % 60;
        const endH   = Math.floor(iv.s / 60),   endM   = iv.s % 60;
        gapBlocks.push({
          id: `gap-${cursor}-${iv.s}`, title: 'Free time', notes: '',
          start: fmtMin(cursor), end: fmtMin(iv.s),
          startH, startM, endH, endM, type: 'break', subtype: null,
        });
      }
      cursor = Math.max(cursor, iv.e);
    }
    if (cursor < this.TL_END - 4) {
      const startH = Math.floor(cursor / 60), startM = cursor % 60;
      const endH   = Math.floor(this.TL_END / 60), endM = this.TL_END % 60;
      gapBlocks.push({
        id: `gap-${cursor}-${this.TL_END}`, title: 'Free time', notes: '',
        start: fmtMin(cursor), end: fmtMin(this.TL_END),
        startH, startM, endH, endM, type: 'break', subtype: null,
      });
    }

    // Only update state if anything changed
    const newBlocks = [...keepBlocks, ...gapBlocks];
    const changed = JSON.stringify(newBlocks.map(b => b.id)) !== JSON.stringify(existing.map(b => b.id));
    if (changed) {
      this.state.scheduleData[today] = newBlocks;
      // Don't _saveState here — caller will do so after rendering
    }
  },

  // Ensure at least MIN_WORK_MIN of active tasks are scheduled; return patches
  _ensureMinWorkTime(today) {
    const MIN_WORK_MIN = 300; // 5 hours
    const toMin  = t => { const [h, m] = (t || '00:00').split(':').map(Number); return h * 60 + m; };
    const fmtMin = m => `${String(Math.floor(m / 60)).padStart(2,'0')}:${String(m % 60).padStart(2,'0')}`;

    const scheduled = this.state.tasks.filter(t =>
      t.scheduled_date === today && t.scheduled_start && t.scheduled_end
    );
    const totalWorkMin = scheduled.reduce(
      (sum, t) => sum + Math.max(0, toMin(t.scheduled_end) - toMin(t.scheduled_start)), 0
    );
    if (totalWorkMin >= MIN_WORK_MIN) return [];

    const urgencyOrder = { urgent: 0, this_week: 1, this_month: 2, someday: 3 };
    const unscheduled  = this.state.tasks
      .filter(t => !t.done && t.urgency !== 'done' && !(t.scheduled_date === today && t.scheduled_start))
      .sort((a, b) => (urgencyOrder[a.urgency] ?? 4) - (urgencyOrder[b.urgency] ?? 4));

    let lastEnd  = scheduled.reduce((max, t) => Math.max(max, toMin(t.scheduled_end)), this.TL_START);
    let remaining = MIN_WORK_MIN - totalWorkMin;
    const patches = [];

    for (const task of unscheduled) {
      if (remaining <= 0 || lastEnd >= this.TL_END - 30) break;
      const dur    = task.estimate ? this._estimateToMin(task.estimate) : 60;
      const endMin = Math.min(this.TL_END, lastEnd + dur);
      patches.push({ id: task.id, fields: {
        scheduled_start: fmtMin(lastEnd),
        scheduled_end:   fmtMin(endMin),
        scheduled_date:  today,
        kanban_column:   task.kanban_column || 'todo',
      }});
      remaining -= (endMin - lastEnd);
      lastEnd = endMin;
    }
    return patches;
  },

  // Handle a dragged break block dropped on the timeline
  _handleBreakDrop(blockId, zone, e) {
    const today  = this._todayStr();
    const blocks = this.state.scheduleData[today] || [];
    const idx    = blocks.findIndex(b => b.id === blockId);
    if (idx < 0) return;

    const block  = blocks[idx];
    const durMin = block.endH * 60 + block.endM - (block.startH * 60 + block.startM);
    const rect   = zone.getBoundingClientRect();
    const offsetY = e.clientY - rect.top + zone.scrollTop;
    const dropMin = Math.round(offsetY / this.PX_PER_MIN / 5) * 5;
    const newStartMin = Math.min(this.TL_START + Math.max(0, dropMin), this.TL_END - Math.max(5, durMin));
    const newEndMin   = Math.min(this.TL_END, newStartMin + durMin);
    const fmtMin  = m => `${String(Math.floor(m / 60)).padStart(2,'0')}:${String(m % 60).padStart(2,'0')}`;

    this.state.scheduleData[today][idx] = {
      ...block,
      startH: Math.floor(newStartMin / 60), startM: newStartMin % 60,
      endH:   Math.floor(newEndMin / 60),   endM:   newEndMin % 60,
      start:  fmtMin(newStartMin), end: fmtMin(newEndMin),
    };
    this._saveState();
    this._renderTimeline();
  },

  // Collision detection: flag overlapping blocks
  _detectCollisions(scheduledTasks) {
    const today = this._todayStr();
    const toMin = t => {
      const [h, m] = (t || '00:00').split(':').map(Number);
      return h * 60 + m;
    };

    // Reset collision state
    const container = document.getElementById('ts-timeline');
    container?.querySelectorAll('.tl-block-task').forEach(el => el.classList.remove('tl-collision'));

    for (let i = 0; i < scheduledTasks.length; i++) {
      for (let j = i + 1; j < scheduledTasks.length; j++) {
        const a = scheduledTasks[i];
        const b = scheduledTasks[j];
        const aStart = toMin(a.scheduled_start), aEnd = toMin(a.scheduled_end);
        const bStart = toMin(b.scheduled_start), bEnd = toMin(b.scheduled_end);
        if (aStart < bEnd && bStart < aEnd) {
          // Mark both blocks and kanban cards
          container?.querySelector(`[data-task-id="${a.id}"]`)?.classList.add('tl-collision');
          container?.querySelector(`[data-task-id="${b.id}"]`)?.classList.add('tl-collision');
          document.querySelector(`#kcards-todo [data-task-id="${a.id}"]`)?.classList.add('kanban-collision');
          document.querySelector(`#kcards-todo [data-task-id="${b.id}"]`)?.classList.add('kanban-collision');
        }
      }
    }
  },

  // Seed schedule from AI briefing: match blocks to tasks, PATCH sidecar
  async _seedScheduleFromBriefing(aiBlocks) {
    const today = this._todayStr();
    const workBlocks = aiBlocks.filter(b => b.type !== 'break');
    if (!workBlocks.length || !this.state.tasks.length) return;

    const patches = [];
    for (const block of workBlocks) {
      const task = this._findTaskForBlock(block);
      if (!task) continue;
      // Only seed if not already scheduled today
      if (task.scheduled_date === today && task.scheduled_start) continue;
      patches.push({ id: task.id, fields: {
        scheduled_start: block.start,
        scheduled_end:   block.end,
        scheduled_date:  today,
        kanban_column:   task.kanban_column || 'todo',
      }});
    }

    for (const { id, fields } of patches) {
      try {
        await this._fetch(`/api/tasks/${encodeURIComponent(id)}`, {
          method: 'PATCH',
          body: JSON.stringify(fields),
        });
      } catch { /* non-critical */ }
    }

    if (patches.length > 0) await this.loadTasks();

    // Ensure at least 5 hours of active work; add more tasks if needed
    const fillPatches = this._ensureMinWorkTime(today);
    for (const { id, fields } of fillPatches) {
      try {
        await this._fetch(`/api/tasks/${encodeURIComponent(id)}`, {
          method: 'PATCH',
          body: JSON.stringify(fields),
        });
      } catch { /* non-critical */ }
    }
    if (fillPatches.length > 0) await this.loadTasks();
  },

  // Refresh schedule: regenerate from current task state via API, then re-seed
  async _refreshSchedule() {
    const btn = document.getElementById('btn-refresh-schedule');
    if (btn) { btn.disabled = true; btn.textContent = '⟳'; }

    const today = this._todayStr();
    try {
      const data = await this._fetch('/api/briefing/schedule/refresh', { method: 'POST' });
      if (data.error) throw new Error(data.error);

      // Handle structured (new) vs markdown-string (legacy) schedule
      const schedule = data.schedule;
      if (typeof schedule === 'object' && schedule !== null && Array.isArray(schedule.slots)) {
        this.state.scheduleSlots = schedule.slots;
        this.state.scheduleApproved = false;
        sessionStorage.removeItem('rd_schedule_approved_date');
        this._saveState();
        this._renderScheduleProposal();
        await this._seedScheduleFromSlots(schedule.slots);
      } else {
        const md = typeof schedule === 'string' ? schedule : '';
        this.state.scheduleData[today] = this._parseScheduleMarkdown(md);
        this._saveState();
        await this._seedScheduleFromBriefing(this.state.scheduleData[today] || []);
      }

      await this.loadTasks();
    } catch (err) {
      this._showErrorToast(`Schedule refresh failed: ${err.message}`);
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = '↺ Refresh'; }
    }
  },

  // ── Fixed schedule proposal (F1) ──────────────────────

  // Fixed slot definitions — must match schedule.md skill
  _SLOT_DEFS: [
    { slot: 1, time: '10:00–11:00', start: '10:00', end: '11:00', label: 'Slot 1' },
    { slot: 2, time: '11:00–12:00', start: '11:00', end: '12:00', label: 'Slot 2' },
    { slot: 3, time: '13:00–14:00', start: '13:00', end: '14:00', label: 'Slot 3' },
    { slot: 4, time: '14:00–15:00', start: '14:00', end: '15:00', label: 'Slot 4' },
    { slot: 5, time: '15:30–16:30', start: '15:30', end: '16:30', label: 'Slot 5' },
  ],

  _renderScheduleProposal() {
    const container = document.getElementById('schedule-proposal');
    const slotsEl   = document.getElementById('sp-slots');
    const approveBtn = document.getElementById('btn-approve-schedule');
    if (!container || !slotsEl) return;

    const slots   = this.state.scheduleSlots || [];
    const tasks   = this.state.tasks.filter(t => !t.done && t.urgency !== 'done');
    const approved = this.state.scheduleApproved;
    const today   = this._todayStr();

    // Build a map: slot index → AI suggestion
    const slotMap = {};
    for (const s of slots) slotMap[s.slot] = s;

    slotsEl.innerHTML = '';

    // Fixed rows for the entire day template
    const allRows = [
      { time: '09:30–10:00', label: 'Morning prep', fixed: true },
      { time: '10:00–11:00', slot: 1 },
      { time: '11:00–12:00', slot: 2 },
      { time: '12:00–13:00', label: 'Lunch',        fixed: true },
      { time: '13:00–14:00', slot: 3 },
      { time: '14:00–15:00', slot: 4 },
      { time: '15:00–15:30', label: 'Active break',  fixed: true },
      { time: '15:30–16:30', slot: 5 },
      { time: '16:30–17:00', label: 'Wrap-up',       fixed: true },
    ];

    // Always render dropdowns — approved state pre-selects from current task assignment
    for (const row of allRows) {
      const div = document.createElement('div');
      div.className = 'sp-slot-row';

      const timeEl = document.createElement('div');
      timeEl.className = 'sp-slot-time';
      timeEl.textContent = row.time;
      div.appendChild(timeEl);

      if (row.fixed) {
        const fixedEl = document.createElement('div');
        fixedEl.className = 'sp-slot-fixed';
        fixedEl.textContent = row.label;
        div.appendChild(fixedEl);
      } else {
        const def = this._SLOT_DEFS.find(d => d.slot === row.slot);
        const suggestion = slotMap[row.slot];

        // When approved: pre-select whichever task is currently assigned to this slot's time.
        // When unapproved: use AI suggestion.
        let suggestedId = suggestion?.task_id || '';
        if (approved && def) {
          const assigned = this.state.tasks.find(t =>
            t.scheduled_date === today && t.scheduled_start === def.start
          );
          if (assigned) suggestedId = assigned.id;
        }

        const sel = document.createElement('select');
        sel.className = 'sp-slot-select';
        sel.dataset.slot = row.slot;

        const emptyOpt = document.createElement('option');
        emptyOpt.value = '';
        emptyOpt.textContent = '— pick a task —';
        sel.appendChild(emptyOpt);

        for (const task of tasks) {
          const opt = document.createElement('option');
          opt.value = task.id;
          opt.textContent = task.title.length > 50 ? task.title.slice(0, 48) + '…' : task.title;
          if (task.id === suggestedId) opt.selected = true;
          sel.appendChild(opt);
        }

        // Fallback: title-based match if no exact ID match
        if (!sel.value && suggestedId) {
          for (const opt of sel.options) {
            const task = tasks.find(t => t.id === opt.value);
            if (task && this._findTaskForBlock({ title: suggestedId })?.id === task.id) {
              opt.selected = true;
              break;
            }
          }
        }

        div.appendChild(sel);

        if (!approved && suggestion?.rationale) {
          const ratEl = document.createElement('div');
          ratEl.className = 'sp-slot-rationale';
          ratEl.title = suggestion.rationale;
          ratEl.textContent = suggestion.rationale;
          div.appendChild(ratEl);
        }
      }

      slotsEl.appendChild(div);
    }

    if (approveBtn) {
      approveBtn.disabled = false;
      approveBtn.textContent = approved ? 'Update Schedule' : 'Approve Schedule';
    }

    container.classList.remove('hidden');
  },

  async _approveSchedule() {
    const btn = document.getElementById('btn-approve-schedule');
    if (!btn || btn.disabled) return;
    btn.disabled = true;
    btn.textContent = 'Approving…';

    // Collect the currently-selected task IDs from each slot dropdown
    const taskIds = [];
    document.querySelectorAll('.sp-slot-select').forEach(sel => {
      if (sel.value) taskIds.push(sel.value);
    });

    if (!taskIds.length) {
      btn.disabled = false;
      btn.textContent = 'Approve Schedule';
      return;
    }

    try {
      // Capture slot→task mapping from dropdowns before they're disabled
      const today = this._todayStr();
      const slotDefs = this._SLOT_DEFS;
      const timePatches = [];
      document.querySelectorAll('.sp-slot-select').forEach(sel => {
        if (!sel.value) return;
        const slotNum = parseInt(sel.dataset.slot);
        const def = slotDefs.find(d => d.slot === slotNum);
        if (!def) return;
        timePatches.push({ id: sel.value, scheduled_start: def.start, scheduled_end: def.end, scheduled_date: today });
      });

      await this._fetch('/api/schedule/approve', {
        method: 'POST',
        body: JSON.stringify({ task_ids: taskIds }),
      });

      // Seed timeline with actual slot times (parallel PATCHes)
      await Promise.all(timePatches.map(({ id, ...fields }) =>
        this._fetch(`/api/tasks/${encodeURIComponent(id)}`, {
          method: 'PATCH',
          body: JSON.stringify(fields),
        }).catch(() => {})
      ));

      this.state.scheduleApproved = true;
      try { sessionStorage.setItem('rd_schedule_approved_date', this._todayStr()); } catch { /* ignore */ }
      this._saveState();
      this._renderScheduleProposal();
      await this.loadTasks();
    } catch (err) {
      this._showErrorToast(`Approve failed: ${err.message}`);
      btn.disabled = false;
      btn.textContent = 'Approve Schedule';
    }
  },

  // Seed timeline from structured slots (F1)
  async _seedScheduleFromSlots(slots) {
    if (!slots?.length || !this.state.tasks.length) return;
    const today = this._todayStr();
    const slotDefs = this._SLOT_DEFS;

    const patches = [];
    for (const slot of slots) {
      const def = slotDefs.find(d => d.slot === slot.slot);
      if (!def) continue;

      // Find matching task: by ID first, then by title fuzzy match
      const task = this.state.tasks.find(t => t.id === slot.task_id)
                || this._findTaskForBlock({ title: slot.task_id });
      if (!task) continue;

      patches.push({ id: task.id, fields: {
        scheduled_start: def.start,
        scheduled_end:   def.end,
        scheduled_date:  today,
        kanban_column:   task.kanban_column || 'todo',
      }});
    }

    for (const { id, fields } of patches) {
      try {
        await this._fetch(`/api/tasks/${encodeURIComponent(id)}`, {
          method: 'PATCH',
          body: JSON.stringify(fields),
        });
      } catch { /* non-critical */ }
    }

    if (patches.length > 0) await this.loadTasks();
  },

  // Find task object matching an AI schedule block (fuzzy)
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

  // ── Repo ───────────────────────────────────────────────
  _renderRepo() {
    const container = document.getElementById('ts-repo-list');
    if (!container) return;
    container.innerHTML = '';
    const filter = (this.state.repoFilter || '').toLowerCase();

    // Repo = tasks without kanban_column (not assigned today)
    let repoTasks = this.state.tasks.filter(t => !t.kanban_column && !t.done && t.urgency !== 'done');
    if (filter) {
      repoTasks = repoTasks.filter(t =>
        t.title.toLowerCase().includes(filter) ||
        (t.project || '').toLowerCase().includes(filter)
      );
    }

    if (!repoTasks.length) {
      container.innerHTML = '<div class="ts-empty">No tasks in repository.</div>';
      return;
    }

    const groups = [
      { key: 'urgent',     label: 'Urgent' },
      { key: 'this_week',  label: 'This Week' },
      { key: 'this_month', label: 'This Month' },
      { key: 'someday',    label: 'Someday' },
    ];

    for (const { key, label } of groups) {
      const tasks = repoTasks.filter(t => t.urgency === key);
      if (!tasks.length) continue;

      const section = document.createElement('div');
      section.className = 'ts-repo-group';

      const header = document.createElement('div');
      header.className = 'ts-repo-group-header';
      header.textContent = label;
      section.appendChild(header);

      tasks.forEach(task => {
        const row = document.createElement('div');
        row.className = 'repo-row';
        row.draggable = true;
        row.dataset.taskId = task.id;
        const prioColor = this._urgencyColor(task.urgency);
        row.innerHTML = `
          <span class="repo-row-dot" style="background:${prioColor}"></span>
          <span class="repo-row-title">${this._esc(task.title)}</span>
          ${task.project ? `<span class="tag-pill tag-project" style="background:${this._projectColor(task.project)}">${this._esc(task.project)}</span>` : ''}
          ${task.estimate ? `<span class="repo-row-est">${this._esc(task.estimate)}</span>` : ''}`;
        row.addEventListener('click', () => this.openSidePanel('task', { task }));
        section.appendChild(row);
      });

      container.appendChild(section);
    }
  },

  // ── Kanban ─────────────────────────────────────────────
  _renderKanban() {
    const cols = { todo: 'kcards-todo', inprogress: 'kcards-inprogress', done: 'kcards-done' };
    const counts = { todo: 0, inprogress: 0, done: 0 };

    for (const [colKey, elId] of Object.entries(cols)) {
      const container = document.getElementById(elId);
      if (!container) continue;
      container.innerHTML = '';

      const tasks = this.state.tasks.filter(t => t.kanban_column === colKey);
      counts[colKey] = tasks.length;

      tasks.forEach(task => {
        const card = this._makeKanbanCard(task);
        container.appendChild(card);
      });

      if (!tasks.length) {
        const em = document.createElement('div');
        em.className = 'kanban-empty';
        em.textContent = 'Empty';
        container.appendChild(em);
      }
    }

    // Update count badges
    for (const [col, count] of Object.entries(counts)) {
      const badge = document.getElementById(`kcount-${col}`);
      if (badge) badge.textContent = count;
    }
  },

  _makeKanbanCard(task) {
    const today = this._todayStr();
    const prioClass = task.urgency === 'urgent'     ? 'prio-urgent'
                    : task.urgency === 'this_week'  ? 'prio-week'
                    : task.urgency === 'this_month' ? 'prio-month' : '';
    const isScheduled   = task.scheduled_date === today && task.scheduled_start;
    // Amber if in kanban (assigned) but not scheduled for today's timeline
    const isUnscheduled = task.kanban_column !== 'done' && !isScheduled;

    const card = document.createElement('div');
    card.className = [`kanban-card`, prioClass, isUnscheduled ? 'kanban-unscheduled' : ''].filter(Boolean).join(' ');
    card.dataset.taskId = task.id;
    card.draggable = true;

    const timesScheduled  = task.times_scheduled  || 0;
    const timeSpentHours  = task.time_spent_hours || 0;
    const showMetrics     = timesScheduled > 0 || timeSpentHours > 0;
    const metricsText     = [
      timesScheduled > 0 ? `${timesScheduled} scheduled` : null,
      timeSpentHours > 0 ? `${timeSpentHours} hrs` : null,
    ].filter(Boolean).join(' · ');

    card.innerHTML = `
      <div class="kanban-card-title">${this._esc(task.title)}</div>
      <div class="kanban-card-tags">
        ${task.project ? `<span class="tag-pill tag-project" style="background:${this._projectColor(task.project)}">${this._esc(task.project)}</span>` : ''}
        ${isScheduled ? `<span class="tag-pill" style="background:var(--accent-lt);color:var(--accent)">${task.scheduled_start}</span>` : ''}
        ${isUnscheduled ? `<span class="tag-pill" style="background:var(--amber-lt);color:var(--amber)">unscheduled</span>` : ''}
        ${task.due ? `<span class="tag-pill tag-due ${this._dueDateClass(task.due)}">${this._esc(task.due)}</span>` : ''}
      </div>
      ${showMetrics ? `<div class="kanban-metrics">⏱ ${this._esc(metricsText)}</div>` : ''}`;
    card.addEventListener('click', () => this.openSidePanel('task', { task }));
    return card;
  },

  // ── Overview ───────────────────────────────────────────
  _renderOverview() {
    const today = this._todayStr();

    // Col 1: schedule timeline (condensed)
    const tlEl = document.getElementById('overview-timeline');
    if (tlEl) {
      const blocks = this.state.scheduleData[today] || [];
      if (!blocks.length) {
        tlEl.innerHTML = '<span class="empty-state">Generate a briefing to see today\'s schedule.</span>';
      } else {
        const now = new Date();
        const nowMin = now.getHours() * 60 + now.getMinutes();
        let nowInserted = false;
        tlEl.innerHTML = '';
        blocks.forEach(block => {
          const blockStartMin = block.startH * 60 + block.startM;
          if (!nowInserted && blockStartMin >= nowMin) {
            const marker = document.createElement('div');
            marker.className = 'now-marker-row';
            marker.textContent = `Now — ${now.toLocaleTimeString('en-US', {hour:'2-digit', minute:'2-digit'})}`;
            tlEl.appendChild(marker);
            nowInserted = true;
          }
          const el = document.createElement('div');
          el.className = `timeline-block type-${block.type}`;
          el.innerHTML = `<span class="timeline-time">${this._esc(block.start)}</span><span>${this._esc(block.title)}</span>`;
          tlEl.appendChild(el);
        });
      }
    }

    // Col 2: kanban snapshot
    const kanbanCols = { todo: 'ov-list-todo', inprogress: 'ov-list-inprogress', done: 'ov-list-done' };
    for (const [col, listId] of Object.entries(kanbanCols)) {
      const listEl  = document.getElementById(listId);
      const countEl = document.getElementById(`ov-count-${col}`);
      if (!listEl) continue;
      const tasks = this.state.tasks.filter(t => t.kanban_column === col);
      if (countEl) countEl.textContent = tasks.length;
      listEl.innerHTML = tasks.map(t =>
        `<li class="ov-task-item">${this._esc(t.title)}</li>`
      ).join('') || '<li class="ov-task-item empty">—</li>';
    }

    // Col 3: brief summary
    const briefEl = document.getElementById('overview-brief');
    if (briefEl && this.state.briefSections) {
      const s = this.state.briefSections;
      const combined = [s.quickStatus, s.focus].filter(Boolean).join('\n\n---\n\n');
      briefEl.innerHTML = combined
        ? this.renderMarkdown(combined)
        : '<span class="empty-state">Generate a briefing to see a summary.</span>';
    }
  },

  // ── Left panel mode (repo toggle / right toggle) ──────
  _toggleRepo() {
    const btn      = document.getElementById('btn-toggle-repo');
    const rightBtn = document.getElementById('btn-toggle-right');

    if (this.state.leftPanelMode === 'default') {
      this.state.leftPanelMode = 'repo';
      if (btn) { btn.textContent = 'Hide Repo'; btn.setAttribute('aria-pressed', 'true'); }
      rightBtn?.classList.remove('hidden');
    } else {
      this.state.leftPanelMode = 'default';
      this.state.rightShowsTimeline = false;
      if (btn) { btn.textContent = 'Show Repo'; btn.setAttribute('aria-pressed', 'false'); }
      rightBtn?.classList.add('hidden');
    }
    this._applyLeftPanelMode();
    this._saveState();
  },

  _toggleRightPanel() {
    this.state.rightShowsTimeline = !this.state.rightShowsTimeline;
    const btn = document.getElementById('btn-toggle-right');
    if (btn) btn.textContent = this.state.rightShowsTimeline ? '⇄ Kanban' : '⇄ Schedule';
    this._applyLeftPanelMode();
    if (this.state.rightShowsTimeline) {
      this._renderTimeline();
      this._positionTimelineNowLine();
    }
    this._saveState();
  },

  _applyLeftPanelMode() {
    const slotTimeline = document.getElementById('ts-slot-timeline');
    const slotRepo     = document.getElementById('ts-slot-repo');
    const kanbanWrap   = document.getElementById('ts-kanban-wrap');
    const rightSched   = document.getElementById('ts-right-sched');
    const rightBtn     = document.getElementById('btn-toggle-right');

    if (this.state.leftPanelMode === 'default') {
      slotTimeline?.classList.remove('hidden');
      slotRepo?.classList.add('hidden');
      kanbanWrap?.classList.remove('hidden');
      rightSched?.classList.add('hidden');
      rightBtn?.classList.add('hidden');
    } else {
      // repo mode: left shows repo
      slotTimeline?.classList.add('hidden');
      slotRepo?.classList.remove('hidden');
      rightBtn?.classList.remove('hidden');
      if (this.state.rightShowsTimeline) {
        kanbanWrap?.classList.add('hidden');
        rightSched?.classList.remove('hidden');
        if (rightBtn) rightBtn.textContent = '⇄ Kanban';
      } else {
        kanbanWrap?.classList.remove('hidden');
        rightSched?.classList.add('hidden');
        if (rightBtn) rightBtn.textContent = '⇄ Schedule';
      }
    }
  },

  // ── Patch task (optimistic PATCH /api/tasks/{id}) ─────
  async _patchTask(taskId, fields) {
    // Optimistic update
    const prevTasks = this.state.tasks;
    this.state.tasks = this.state.tasks.map(t =>
      t.id === taskId ? { ...t, ...fields } : t
    );
    this._renderAllTaskViews();

    try {
      const data = await this._fetch(`/api/tasks/${encodeURIComponent(taskId)}`, {
        method: 'PATCH',
        body: JSON.stringify(fields),
      });
      if (data.tasks) {
        this.state.tasks = data.tasks;
        this._renderAllTaskViews();
      }
    } catch (err) {
      // Revert on failure
      this.state.tasks = prevTasks;
      this._renderAllTaskViews();
      this._showErrorToast('Update failed — reverted');
    }
  },

  // ── Drag-and-drop ──────────────────────────────────────
  _bindDragDrop() {
    let dragTaskId   = null;
    let dragBlockId  = null; // for break/free-time blocks
    let dragSource   = null; // 'repo' | 'today-list' | 'kanban' | 'timeline' | 'break'

    document.addEventListener('dragstart', (e) => {
      // Check for break block first (has data-block-id but not data-task-id)
      const blockEl = e.target.closest('[data-block-id]');
      if (blockEl && !blockEl.dataset.taskId) {
        dragBlockId = blockEl.dataset.blockId;
        dragSource  = 'break';
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', 'block:' + dragBlockId);
        blockEl.classList.add('dragging');
        return;
      }

      const el = e.target.closest('[data-task-id]');
      if (!el) return;
      dragTaskId = el.dataset.taskId;

      if (el.closest('#ts-repo-list'))       dragSource = 'repo';
      else if (el.closest('#ts-today-list')) dragSource = 'today-list';
      else if (el.closest('.kanban-cards'))  dragSource = 'kanban';
      else if (el.closest('#ts-timeline'))   dragSource = 'timeline';
      else if (el.closest('#ts-timeline-right')) dragSource = 'timeline';

      e.dataTransfer.effectAllowed = 'move';
      e.dataTransfer.setData('text/plain', dragTaskId);
      el.classList.add('dragging');
    });

    document.addEventListener('dragend', (e) => {
      e.target.closest('[data-task-id]')?.classList.remove('dragging');
      e.target.closest('[data-block-id]')?.classList.remove('dragging');
      document.querySelectorAll('.drop-target-active').forEach(el => el.classList.remove('drop-target-active'));
      dragTaskId  = null;
      dragBlockId = null;
      dragSource  = null;
    });

    document.addEventListener('dragover', (e) => {
      const zone = e.target.closest('[data-dropzone]');
      if (!zone) return;
      e.preventDefault();
      e.dataTransfer.dropEffect = 'move';
      document.querySelectorAll('.drop-target-active').forEach(el => el.classList.remove('drop-target-active'));
      zone.classList.add('drop-target-active');
    });

    document.addEventListener('dragleave', (e) => {
      const zone = e.target.closest('[data-dropzone]');
      if (zone && !zone.contains(e.relatedTarget)) {
        zone.classList.remove('drop-target-active');
      }
    });

    document.addEventListener('drop', (e) => {
      const zone = e.target.closest('[data-dropzone]');
      if (!zone) return;
      e.preventDefault();
      zone.classList.remove('drop-target-active');
      if (dragBlockId) {
        if (zone.dataset.dropzone === 'timeline') this._handleBreakDrop(dragBlockId, zone, e);
        dragBlockId = null;
        dragSource  = null;
        return;
      }
      if (!dragTaskId) return;
      this._handleDrop(dragTaskId, dragSource, zone, e);
    });
  },

  _handleDrop(taskId, source, zone, e) {
    const target = zone.dataset.dropzone;
    const task   = this.state.tasks.find(t => t.id === taskId);
    if (!task) return;
    const today  = this._todayStr();

    if (target === 'timeline') {
      // Calculate time from drop Y position, clamped so the block always renders
      const rect    = zone.getBoundingClientRect();
      const offsetY = e.clientY - rect.top + zone.scrollTop;
      const dropMin = Math.round(offsetY / this.PX_PER_MIN / 5) * 5;
      const durMin  = task.estimate ? this._estimateToMin(task.estimate) : 60;
      const startMin = Math.min(
        this.TL_START + Math.max(0, dropMin),
        this.TL_END - Math.max(30, durMin),
      );
      const endMin   = Math.min(this.TL_END, startMin + durMin);
      const fmtMin   = m => `${String(Math.floor(m / 60)).padStart(2,'0')}:${String(m % 60).padStart(2,'0')}`;
      this._patchTask(taskId, {
        kanban_column:   task.kanban_column || 'todo',
        scheduled_start: fmtMin(startMin),
        scheduled_end:   fmtMin(endMin),
        scheduled_date:  today,
      });

    } else if (target === 'kanban') {
      const column = zone.dataset.column;
      if (column && task.kanban_column !== column) {
        const patch = { kanban_column: column };
        // If not yet assigned, set scheduled_date to today
        if (!task.kanban_column) patch.scheduled_date = today;
        this._patchTask(taskId, patch);
      }

    } else if (target === 'repo') {
      // Return to repo: clear kanban + schedule
      this._patchTask(taskId, {
        kanban_column:   null,
        scheduled_start: null,
        scheduled_end:   null,
        scheduled_date:  null,
      });
    }
  },

  _estimateToMin(estimate) {
    if (!estimate) return 60;
    const m = String(estimate).match(/(\d+)\s*(h|min)/i);
    if (!m) return 60;
    return m[2].toLowerCase() === 'h' ? parseInt(m[1]) * 60 : parseInt(m[1]);
  },

  // ── Tasks (checkbox update via NL) ────────────────────
  async updateTaskCheckbox(task, markDone) {
    const instruction = markDone
      ? `mark '${task.title}' as complete`
      : `mark '${task.title}' as incomplete`;
    // Optimistic
    const prevTasks = this.state.tasks;
    this.state.tasks = this.state.tasks.map(t =>
      t.id === task.id ? { ...t, done: markDone, kanban_column: markDone ? 'done' : (t.kanban_column === 'done' ? 'todo' : t.kanban_column) } : t
    );
    this._renderAllTaskViews();
    try {
      await this._fetch('/api/tasks/update', { method: 'POST', body: JSON.stringify({ instruction }) });
      await this.loadTasks();
    } catch {
      this.state.tasks = prevTasks;
      this._renderAllTaskViews();
      this._showErrorToast('Save failed — reverted');
    }
  },

  // ── Side panel (modal) ─────────────────────────────────
  openSidePanel(type, data) {
    this.state.sidePanel = { type, data };
    const panel = document.getElementById('side-panel');
    const body  = document.getElementById('side-panel-body');
    const title = document.getElementById('side-panel-title');
    if (!panel || !body || !title) return;

    body.innerHTML = '';

    if (type === 'task') {
      title.textContent = data.task?.title ? 'Edit Task' : 'New Task';
      this._renderSidePanelTask(body, data.task, data.autoSuggest || false);
    } else if (type === 'brief') {
      title.textContent = data.label || 'Edit';
      this._renderSidePanelBrief(body, data);
    } else if (type === 'schedule') {
      title.textContent = 'Edit Block';
      this._renderSidePanelSchedule(body, data);
    } else if (type === 'newtask') {
      title.textContent = 'New Task';
      this._renderSidePanelTask(body, { title: '', urgency: data.urgency || 'someday', done: false, project: null, due: null, estimate: null });
    } else if (type === 'review') {
      const count = this._getIncompleteTasks().length;
      title.textContent = `Incomplete Tasks (${count})`;
      this._renderSidePanelReview(body);
    }

    panel.classList.remove('hidden');
    panel.setAttribute('aria-hidden', 'false');
  },

  closeSidePanel() {
    this.state.sidePanel = null;
    const panel = document.getElementById('side-panel');
    panel?.classList.add('hidden');
    panel?.setAttribute('aria-hidden', 'true');
  },

  _getIncompleteTasks() {
    return this.state.tasks.filter(t => !t.done && (!t.project || !t.due || !t.estimate));
  },

  // Break blocks open a small inline popover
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
        this._renderTimeline();
      }
      this.closeBreakAction();
    });

    document.getElementById('break-skip').addEventListener('click', () => {
      const blocks = this.state.scheduleData[dateStr];
      if (blocks) {
        this.state.scheduleData[dateStr] = blocks.filter(b => b.id !== block.id);
        this._saveState();
        this._renderTimeline();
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

  // ── Side panel renderers ───────────────────────────────
  _renderSidePanelTask(container, task, autoSuggest = false) {
    const isNew = !task?.title;
    const urgencyOpts = [
      { value: 'urgent',     label: 'Urgent / Today' },
      { value: 'this_week',  label: 'This Week' },
      { value: 'this_month', label: 'This Month' },
      { value: 'someday',    label: 'Someday' },
    ];

    const projectOptions = this.state.projects.map(p =>
      `<option value="${this._esc(p)}" ${task?.project === p ? 'selected' : ''}>${this._esc(p)}</option>`
    ).join('');

    const hasIncomplete = task && !task.done && (!task.project || !task.due || !task.estimate);

    const sessions = task?.work_sessions || [];
    const sessionsHtml = this._renderSessionsHtml(sessions, task?.id);

    container.innerHTML = `
      <div class="sp-field">
        <label class="sp-label">Title</label>
        <input id="sp-title" class="sp-input" type="text" value="${this._esc(task?.title || '')}" placeholder="Task title…" />
      </div>
      <div class="sp-field">
        <label class="sp-label">Priority</label>
        <select id="sp-priority" class="sp-select">
          ${urgencyOpts.map(o => `<option value="${o.value}" ${(task?.urgency || 'someday') === o.value ? 'selected' : ''}>${o.label}</option>`).join('')}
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
        <input id="sp-due" class="sp-input" type="date" value="${task?.due || ''}" />
      </div>
      <div class="sp-field">
        <label class="sp-label">Estimate</label>
        <input id="sp-estimate" class="sp-input" type="text"
          value="${this._esc(task?.estimate || '')}"
          placeholder="e.g. 2h, 90min" />
      </div>
      ${hasIncomplete ? `
      <div class="sp-field">
        <button id="sp-suggest" class="btn btn-ghost btn-sm">Suggest missing fields</button>
      </div>` : ''}
      <div class="sp-field">
        <label class="sp-label">Notes</label>
        <textarea id="sp-notes" class="sp-textarea" placeholder="Optional notes…">${this._esc(task?.notes || '')}</textarea>
      </div>
      <div class="sp-actions">
        <button id="sp-save" class="btn btn-primary btn-sm">Save</button>
        ${!isNew ? `<button id="sp-delete" class="btn btn-danger btn-sm">Delete</button>` : ''}
      </div>
      <p class="sp-note">Changes saved to master_tasks.md.</p>
      ${!isNew ? `
      <div class="sp-sessions-section" id="sp-sessions-section">
        <div class="sp-sessions-header">
          <span class="sp-label">Work Sessions</span>
          <button id="sp-add-session" class="btn btn-ghost btn-sm">+ Add session</button>
        </div>
        <div id="sp-sessions-list">${sessionsHtml}</div>
        <div class="sp-sessions-footer">
          Times scheduled: ${task?.times_scheduled || 0} · Total: ${task?.time_spent_hours || 0} hrs
        </div>
      </div>` : ''}`;

    const _applySuggestions = (suggestions) => {
      if (suggestions.project && !task?.project) {
        const sel = document.getElementById('sp-project');
        if (sel) sel.value = suggestions.project;
      }
      if (suggestions.dueDate && !task?.due) {
        const inp = document.getElementById('sp-due');
        if (inp) inp.value = suggestions.dueDate;
      }
      if (suggestions.estimate && !task?.estimate) {
        const inp = document.getElementById('sp-estimate');
        if (inp) inp.value = suggestions.estimate;
      }
      const btn = document.getElementById('sp-suggest');
      if (btn) { btn.textContent = 'Suggestions applied'; btn.disabled = true; }
    };

    const _fetchSuggestions = async () => {
      const cached = task?.title ? this.state.suggestionCache[task.title] : null;
      if (cached) { _applySuggestions(cached); return; }
      const btn = document.getElementById('sp-suggest');
      if (btn) { btn.textContent = 'Thinking…'; btn.disabled = true; }
      try {
        const data = await this._fetch('/api/tasks/suggest-fields', {
          method: 'POST',
          body: JSON.stringify({
            title:    task?.title || '',
            project:  task?.project || null,
            dueDate:  task?.due || null,
            estimate: task?.estimate || null,
            projects: this.state.projects,
          }),
        });
        if (data.error) throw new Error(data.error);
        if (task?.title) this.state.suggestionCache[task.title] = data;
        _applySuggestions(data);
      } catch {
        const btn2 = document.getElementById('sp-suggest');
        if (btn2) { btn2.textContent = 'Suggest missing fields'; btn2.disabled = false; }
      }
    };

    document.getElementById('sp-suggest')?.addEventListener('click', _fetchSuggestions);
    if (autoSuggest && hasIncomplete) _fetchSuggestions();

    // Session management
    if (!isNew && task?.id) {
      document.getElementById('sp-add-session')?.addEventListener('click', () => {
        this._addSessionRow(task.id);
      });
      this._bindSessionEdits(task.id, sessions);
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

  // ── Work sessions rendering + editing ─────────────────

  _renderSessionsHtml(sessions, _taskId) {
    if (!sessions || !sessions.length) {
      return '<div class="sp-sessions-empty">No sessions recorded.</div>';
    }
    // Group by date
    const byDate = {};
    sessions.forEach((s, i) => {
      const d = s.date || 'unknown';
      if (!byDate[d]) byDate[d] = [];
      byDate[d].push({ ...s, _idx: i });
    });
    let html = '';
    for (const [d, rows] of Object.entries(byDate).sort()) {
      html += `<div class="sp-session-date">${this._esc(d)}</div>`;
      rows.forEach(s => {
        html += `
        <div class="sp-session-row" data-idx="${s._idx}">
          <span class="sp-session-times" data-idx="${s._idx}">
            ${this._esc(s.start || '?')} → ${this._esc(s.end || '?')}
            <span class="sp-session-hrs">(${s.hours ?? 0} hrs)</span>
          </span>
          <button class="sp-session-edit btn btn-ghost btn-sm" data-idx="${s._idx}" title="Edit session">✎</button>
        </div>
        <div class="sp-session-edit-form hidden" data-edit-idx="${s._idx}">
          <input class="sp-input sp-session-date-in" type="date" value="${this._esc(s.date || '')}" placeholder="date" />
          <input class="sp-input sp-session-start-in" type="time" value="${this._esc(s.start || '')}" />
          <input class="sp-input sp-session-end-in" type="time" value="${this._esc(s.end || '')}" />
          <button class="sp-session-save-btn btn btn-primary btn-sm" data-save-idx="${s._idx}">Save</button>
          <button class="sp-session-del-btn btn btn-danger btn-sm" data-del-idx="${s._idx}">✕</button>
        </div>`;
      });
    }
    return html;
  },

  _bindSessionEdits(taskId, sessions) {
    const listEl = document.getElementById('sp-sessions-list');
    if (!listEl) return;

    const _currentSessions = () => {
      // Collect current session list (may be edited in-memory)
      return [...sessions];
    };

    const _save = async (newSessions) => {
      try {
        const data = await this._fetch(`/api/tasks/${encodeURIComponent(taskId)}/sessions`, {
          method: 'PATCH',
          body: JSON.stringify({ sessions: newSessions }),
        });
        if (data.tasks) {
          this.state.tasks = data.tasks;
          const updated = this.state.tasks.find(t => t.id === taskId);
          if (updated) {
            sessions.length = 0;
            sessions.push(...(updated.work_sessions || []));
            listEl.innerHTML = this._renderSessionsHtml(sessions, taskId);
            this._bindSessionEdits(taskId, sessions);
            // Update footer
            const footer = document.querySelector('.sp-sessions-footer');
            if (footer) {
              footer.textContent = `Times scheduled: ${updated.times_scheduled || 0} · Total: ${updated.time_spent_hours || 0} hrs`;
            }
            this._renderAllTaskViews();
          }
        }
      } catch (err) {
        this._showErrorToast(`Session save failed: ${err.message}`);
      }
    };

    listEl.querySelectorAll('.sp-session-edit').forEach(btn => {
      btn.addEventListener('click', () => {
        const idx = btn.dataset.idx;
        listEl.querySelectorAll(`.sp-session-edit-form[data-edit-idx="${idx}"]`).forEach(f => f.classList.toggle('hidden'));
      });
    });

    listEl.querySelectorAll('.sp-session-save-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        const idx = parseInt(btn.dataset.saveIdx);
        const form = listEl.querySelector(`.sp-session-edit-form[data-edit-idx="${idx}"]`);
        if (!form) return;
        const newDate  = form.querySelector('.sp-session-date-in')?.value || sessions[idx]?.date;
        const newStart = form.querySelector('.sp-session-start-in')?.value || sessions[idx]?.start;
        const newEnd   = form.querySelector('.sp-session-end-in')?.value   || sessions[idx]?.end;
        // Recompute hours
        const [sh, sm] = (newStart || '0:0').split(':').map(Number);
        const [eh, em] = (newEnd   || '0:0').split(':').map(Number);
        const hours = Math.max(0, Math.round(((eh * 60 + em) - (sh * 60 + sm)) / 60 * 100) / 100);
        const updated = [...sessions];
        updated[idx] = { date: newDate, start: newStart, end: newEnd, hours };
        await _save(updated);
      });
    });

    listEl.querySelectorAll('.sp-session-del-btn').forEach(btn => {
      btn.addEventListener('click', async () => {
        const idx = parseInt(btn.dataset.delIdx);
        const updated = sessions.filter((_, i) => i !== idx);
        await _save(updated);
      });
    });
  },

  _addSessionRow(taskId) {
    const listEl = document.getElementById('sp-sessions-list');
    if (!listEl) return;
    const today = this._todayStr();
    const form = document.createElement('div');
    form.className = 'sp-session-edit-form sp-session-new-form';
    form.innerHTML = `
      <span class="sp-label" style="grid-column:1/-1">New session:</span>
      <input class="sp-input sp-session-date-in" type="date" value="${today}" />
      <input class="sp-input sp-session-start-in" type="time" />
      <input class="sp-input sp-session-end-in"   type="time" />
      <button class="sp-session-new-save btn btn-primary btn-sm">Add</button>
      <button class="sp-session-new-cancel btn btn-ghost btn-sm">Cancel</button>`;
    listEl.appendChild(form);

    form.querySelector('.sp-session-new-cancel').addEventListener('click', () => form.remove());
    form.querySelector('.sp-session-new-save').addEventListener('click', async () => {
      const newDate  = form.querySelector('.sp-session-date-in').value;
      const newStart = form.querySelector('.sp-session-start-in').value;
      const newEnd   = form.querySelector('.sp-session-end-in').value;
      if (!newDate || !newStart || !newEnd) return;
      const [sh, sm] = newStart.split(':').map(Number);
      const [eh, em] = newEnd.split(':').map(Number);
      const hours = Math.max(0, Math.round(((eh * 60 + em) - (sh * 60 + sm)) / 60 * 100) / 100);
      const task = this.state.tasks.find(t => t.id === taskId);
      const existing = task?.work_sessions || [];
      const updated = [...existing, { date: newDate, start: newStart, end: newEnd, hours }];
      try {
        const data = await this._fetch(`/api/tasks/${encodeURIComponent(taskId)}/sessions`, {
          method: 'PATCH',
          body: JSON.stringify({ sessions: updated }),
        });
        if (data.tasks) {
          this.state.tasks = data.tasks;
          const refreshed = this.state.tasks.find(t => t.id === taskId);
          if (refreshed) {
            listEl.innerHTML = this._renderSessionsHtml(refreshed.work_sessions || [], taskId);
            this._bindSessionEdits(taskId, refreshed.work_sessions || []);
            this._renderAllTaskViews();
          }
        }
      } catch (err) {
        this._showErrorToast(`Add session failed: ${err.message}`);
      }
    });
  },

  async _saveSidePanelTask(original, isNew) {
    const newTitle    = document.getElementById('sp-title')?.value.trim() || '';
    const newPriority = document.getElementById('sp-priority')?.value    || 'someday';
    const newProject  = document.getElementById('sp-project')?.value     || null;
    const newDue      = document.getElementById('sp-due')?.value         || null;
    const newEstimate = document.getElementById('sp-estimate')?.value.trim() || null;
    const timeSpentRaw = document.getElementById('sp-time-spent')?.value;
    const newTimeSpent = timeSpentRaw !== '' && timeSpentRaw != null ? parseFloat(timeSpentRaw) : null;

    if (!newTitle) return;

    // Direct PATCH for time_spent_hours (bypasses AI instruction flow)
    if (!isNew && original?.id && newTimeSpent !== null && newTimeSpent !== (original.time_spent_hours || 0)) {
      try {
        await this._fetch(`/api/tasks/${encodeURIComponent(original.id)}`, {
          method: 'PATCH',
          body: JSON.stringify({ time_spent_hours: newTimeSpent }),
        });
      } catch { /* non-critical */ }
    }

    let instruction;
    if (isNew) {
      const parts = [`add task: '${newTitle}'`];
      const prioMap = { urgent: 'urgent', this_week: 'this week', this_month: 'this month', someday: 'someday' };
      if (newPriority !== 'someday') parts.push(`priority ${prioMap[newPriority] || newPriority}`);
      if (newProject)  parts.push(`project ${newProject}`);
      if (newDue)      parts.push(`due ${newDue}`);
      if (newEstimate) parts.push(`estimate ~${newEstimate}`);
      instruction = parts.join(', ');
    } else {
      const changes = [];
      if (newTitle !== original?.title) changes.push(`rename to '${newTitle}'`);
      if (newPriority !== original?.urgency) {
        const map = { urgent: 'urgent', this_week: 'this week', this_month: 'this month', someday: 'someday' };
        changes.push(`set priority to ${map[newPriority] || newPriority}`);
      }
      if ((newProject || '') !== (original?.project || '')) {
        changes.push(newProject ? `assign to project ${newProject}` : 'remove project');
      }
      if ((newDue || '') !== (original?.due || '')) {
        changes.push(newDue ? `set due date ${newDue}` : 'remove due date');
      }
      if ((newEstimate || '') !== (original?.estimate || '')) {
        changes.push(newEstimate ? `set estimate to ~${newEstimate}` : 'remove estimate');
      }
      if (!changes.length) { this.closeSidePanel(); await this.loadTasks(); return; }
      instruction = `update task '${original?.title}': ${changes.join(', ')}`;
    }

    this.closeSidePanel();

    try {
      const data = await this._fetch('/api/tasks/update', {
        method: 'POST',
        body: JSON.stringify({ instruction }),
      });
      if (data.error) throw new Error(data.error);
      await this.loadTasks();
    } catch (err) {
      this._showErrorToast('Save failed');
    }
  },

  async _deleteSidePanelTask(task) {
    if (!confirm(`Delete task "${task.title}"?`)) return;
    this.closeSidePanel();
    try {
      await this._fetch('/api/tasks/update', {
        method: 'POST',
        body: JSON.stringify({ instruction: `remove task: '${task.title}'` }),
      });
      await this.loadTasks();
    } catch {
      this._showErrorToast('Delete failed');
    }
  },

  _renderSidePanelBrief(container, { label, content }) {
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
      } catch {
        btn.disabled = false; btn.textContent = 'Save note';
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

      const idx = this.state.scheduleData[dateStr]?.findIndex(b => b.id === block.id) ?? -1;
      if (idx >= 0) {
        const [sh, sm] = newStart.split(':').map(Number);
        const [eh, em] = newEnd.split(':').map(Number);
        this.state.scheduleData[dateStr][idx] = {
          ...block, title: newTitle, start: newStart, end: newEnd, type: newType, notes: newNotes,
          startH: sh, startM: sm, endH: eh, endM: em,
        };
        this._saveState();
        this._renderTimeline();
      }
      try {
        await this._fetch('/api/log', {
          method: 'POST',
          body: JSON.stringify({ content: `Schedule update: "${block.title}" → "${newTitle}" (${newStart}–${newEnd}, ${newType})` }),
        });
      } catch { /* non-critical */ }
      this.closeSidePanel();
    });
  },

  _renderSidePanelReview(container) {
    const incomplete = this._getIncompleteTasks();
    if (!incomplete.length) {
      container.innerHTML = '<p class="sp-note" style="padding:16px 4px">All tasks are complete. Nothing to review.</p>';
      return;
    }

    // Group by missing field count
    const byCount = {};
    for (const task of incomplete) {
      const missing = [];
      if (!task.project)  missing.push('Project');
      if (!task.due)      missing.push('Due date');
      if (!task.estimate) missing.push('Estimate');
      const n = missing.length;
      if (!byCount[n]) byCount[n] = [];
      byCount[n].push({ task, missing });
    }

    container.innerHTML = '';
    const labels = { 1: 'Missing 1 field', 2: 'Missing 2 fields', 3: 'Missing 3 fields' };
    for (const n of [1, 2, 3]) {
      const arr = byCount[n];
      if (!arr?.length) continue;
      const header = document.createElement('div');
      header.className = 'review-group-header';
      header.textContent = labels[n];
      container.appendChild(header);
      for (const { task, missing } of arr) {
        const row = document.createElement('button');
        row.className = 'review-row';
        row.innerHTML = `
          <span style="flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${this._esc(task.title)}</span>
          <span class="tag-pill tag-incomplete" style="flex-shrink:0">⚠ ${this._esc(missing.join(', '))}</span>`;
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
      quickstatus: { label: 'Quick Status',        content: s?.quickStatus || '' },
      deadlines:   { label: 'Upcoming Deadlines',  content: s?.deadlines   || '' },
      focus:       { label: 'Recommended Focus',   content: s?.focus       || '' },
      goalweek:    { label: 'This Week\'s Goals',  content: s?.goalsWeek   || '' },
      goallong:    { label: 'Long-term Goals',     content: s?.goalsLong   || '' },
    };
    const info = map[type];
    if (info) this.openSidePanel('brief', { type, ...info });
  },

  _openUrgentItemPanel(idx) {
    const item = this.state.briefSections?.urgent[idx];
    if (!item) return;
    this.openSidePanel('brief', { type: 'urgent', label: 'Urgent Item', content: item.text });
  },

  _openAddTaskPanel() {
    const panel = document.getElementById('side-panel');
    const body  = document.getElementById('side-panel-body');
    const title = document.getElementById('side-panel-title');
    if (!panel || !body || !title) return;

    title.textContent = 'Add Task';
    body.innerHTML = '';

    const newSection = document.createElement('div');
    newSection.innerHTML = `
      <div class="sp-field">
        <label class="sp-label">New task title</label>
        <input id="sp-quick-title" class="sp-input" type="text" placeholder="Describe the task…" autocomplete="off" />
      </div>
      <div class="sp-field">
        <label class="sp-label">Priority</label>
        <select id="sp-quick-priority" class="sp-select">
          <option value="urgent">Urgent / Today</option>
          <option value="this_week">This week</option>
          <option value="this_month">This month</option>
          <option value="someday" selected>Someday</option>
        </select>
      </div>
      <div class="sp-actions">
        <button id="sp-quick-save" class="btn btn-primary btn-sm">Create task</button>
      </div>`;
    body.appendChild(newSection);

    document.getElementById('sp-quick-save').addEventListener('click', () => this._quickCreateTask());
    document.getElementById('sp-quick-title').addEventListener('keydown', (e) => {
      if (e.key === 'Enter') this._quickCreateTask();
    });
    document.getElementById('sp-quick-title').focus();

    // Backlog picker
    const repoTasks = this.state.tasks.filter(t => !t.kanban_column && !t.done);
    if (repoTasks.length) {
      const divider = document.createElement('div');
      divider.className = 'sp-picker-divider';
      divider.textContent = 'Or assign from repo';
      body.appendChild(divider);

      const list = document.createElement('div');
      list.className = 'sp-picker-list';
      repoTasks.slice(0, 20).forEach(task => {
        const row = document.createElement('button');
        row.className = 'sp-picker-row';
        row.innerHTML = `
          <span class="sp-picker-dot" style="background:${this._urgencyColor(task.urgency)}"></span>
          <span class="sp-picker-title">${this._esc(task.title)}</span>
          ${task.project ? `<span class="tag-pill tag-project" style="background:${this._projectColor(task.project)}">${this._esc(task.project)}</span>` : ''}`;
        row.addEventListener('click', () => {
          this._patchTask(task.id, { kanban_column: 'todo' });
          this.closeSidePanel();
        });
        list.appendChild(row);
      });
      body.appendChild(list);
    }

    panel.classList.remove('hidden');
    panel.setAttribute('aria-hidden', 'false');
    this.state.sidePanel = { type: 'addtask', data: {} };
  },

  async _quickCreateTask() {
    const titleEl = document.getElementById('sp-quick-title');
    const prioEl  = document.getElementById('sp-quick-priority');
    const text    = titleEl?.value.trim();
    if (!text) { titleEl?.focus(); return; }

    const priority = prioEl?.value || 'someday';
    const prioMap  = { urgent: 'urgent', this_week: 'this week', this_month: 'this month', someday: 'someday' };
    const instruction = `add task: '${text}', priority ${prioMap[priority]}`;

    this.closeSidePanel();
    try {
      await this._fetch('/api/tasks/update', { method: 'POST', body: JSON.stringify({ instruction }) });
      await this.loadTasks();
    } catch {
      this._showErrorToast('Create failed');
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

  // ── EOD Confirmation Screen ────────────────────────────

  async _showEodConfirmation() {
    const btn = document.getElementById('btn-end-day');
    if (btn && btn.disabled) return;

    // Build the task list: scheduled today OR has work sessions today
    const today = this._todayStr();
    const worked = this.state.tasks.filter(t => {
      const scheduledToday = t.scheduled_date === today;
      const workedToday = (t.work_sessions || []).some(s => s.date === today);
      return scheduledToday || workedToday;
    });

    const tbody = document.getElementById('eod-confirm-tbody');
    if (tbody) {
      tbody.innerHTML = '';
      worked.forEach(task => {
        const sessions = (task.work_sessions || []).filter(s => s.date === today);
        const start = sessions[0]?.start || task.scheduled_start || '';
        const end = sessions[sessions.length - 1]?.end || task.scheduled_end || '';
        const hrs = sessions.length
          ? Math.round(sessions.reduce((a, s) => a + (s.hours || 0), 0) * 100) / 100
          : (task.time_spent_hours || 0);
        const slot = task.scheduled_start
          ? `${task.scheduled_start}–${task.scheduled_end || '?'}`
          : '—';
        const tr = document.createElement('tr');
        tr.dataset.taskId = task.id;
        tr.innerHTML = `
          <td class="eod-col-task">${this._esc(task.title)}</td>
          <td class="eod-col-slot">${this._esc(slot)}</td>
          <td class="eod-col-time"><input type="time" class="eod-time-in eod-start-in" value="${this._esc(start)}" /></td>
          <td class="eod-col-time"><input type="time" class="eod-time-in eod-end-in" value="${this._esc(end)}" /></td>
          <td class="eod-col-hrs"><input type="number" class="eod-hrs-in" min="0" step="0.1" value="${hrs}" style="width:56px" /></td>
          <td><button class="btn btn-ghost btn-sm eod-open-detail" data-task-id="${task.id}" title="Edit sessions">✎</button></td>`;

        // Auto-recompute hours when start/end change
        const recalc = () => {
          const s = tr.querySelector('.eod-start-in').value;
          const e = tr.querySelector('.eod-end-in').value;
          if (s && e) {
            const [sh, sm] = s.split(':').map(Number);
            const [eh, em] = e.split(':').map(Number);
            const computed = Math.max(0, Math.round(((eh * 60 + em) - (sh * 60 + sm)) / 60 * 100) / 100);
            tr.querySelector('.eod-hrs-in').value = computed;
          }
        };
        tr.querySelector('.eod-start-in').addEventListener('change', recalc);
        tr.querySelector('.eod-end-in').addEventListener('change', recalc);
        tr.querySelector('.eod-open-detail').addEventListener('click', () => {
          this.openSidePanel('task', { task });
        });
        tbody.appendChild(tr);
      });

      if (!worked.length) {
        tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--muted);padding:12px">No tasks worked on today.</td></tr>';
      }
    }

    // Populate project dropdown in add-form
    const projSel = document.getElementById('eod-add-project');
    if (projSel) {
      projSel.innerHTML = '<option value="">— No project —</option>' +
        this.state.projects.map(p => `<option value="${this._esc(p)}">${this._esc(p)}</option>`).join('');
    }

    document.getElementById('eod-confirm')?.classList.remove('hidden');
  },

  _closeEodConfirmation() {
    document.getElementById('eod-confirm')?.classList.add('hidden');
    this._toggleEodAddForm(false);
  },

  _toggleEodAddForm(show) {
    document.getElementById('eod-confirm-add-form')?.classList.toggle('hidden', !show);
    document.getElementById('eod-confirm-add')?.classList.toggle('hidden', show);
  },

  async _eodAddUnscheduledTask() {
    const title   = document.getElementById('eod-add-title')?.value.trim();
    const project = document.getElementById('eod-add-project')?.value || null;
    const start   = document.getElementById('eod-add-start')?.value;
    const end     = document.getElementById('eod-add-end')?.value;
    if (!title || !start || !end) { this._showErrorToast('Title, start, and end time are required.'); return; }

    const [sh, sm] = start.split(':').map(Number);
    const [eh, em] = end.split(':').map(Number);
    const hours = Math.max(0, Math.round(((eh * 60 + em) - (sh * 60 + sm)) / 60 * 100) / 100);
    const today = this._todayStr();

    // Create the task in BACKLOG
    const prjPart = project ? `, project ${project}` : '';
    const instruction = `add task to BACKLOG: '${title}'${prjPart}`;
    try {
      await this._fetch('/api/tasks/update', { method: 'POST', body: JSON.stringify({ instruction }) });
      await this.loadTasks();

      // Find the new task and add the session
      const newTask = this.state.tasks.find(t => t.title === title);
      if (newTask) {
        await this._fetch(`/api/tasks/${encodeURIComponent(newTask.id)}/sessions`, {
          method: 'PATCH',
          body: JSON.stringify({ sessions: [{ date: today, start, end, hours }] }),
        });
        await this.loadTasks();
      }
      this._toggleEodAddForm(false);
      // Refresh confirmation screen
      await this._showEodConfirmation();
    } catch (err) {
      this._showErrorToast(`Add task failed: ${err.message}`);
    }
  },

  async _confirmAndRunEod() {
    // Save any edited session data from the confirmation table
    const today = this._todayStr();
    const tbody = document.getElementById('eod-confirm-tbody');
    if (tbody) {
      const rows = tbody.querySelectorAll('tr[data-task-id]');
      for (const tr of rows) {
        const taskId = tr.dataset.taskId;
        const start  = tr.querySelector('.eod-start-in')?.value;
        const end    = tr.querySelector('.eod-end-in')?.value;
        const hrs    = parseFloat(tr.querySelector('.eod-hrs-in')?.value) || 0;
        const task   = this.state.tasks.find(t => t.id === taskId);
        if (!task) continue;
        const existing = (task.work_sessions || []).filter(s => s.date !== today);
        const updated  = [...existing, { date: today, start: start || '00:00', end: end || '00:00', hours: hrs }];
        try {
          await this._fetch(`/api/tasks/${encodeURIComponent(taskId)}/sessions`, {
            method: 'PATCH',
            body: JSON.stringify({ sessions: updated }),
          });
        } catch { /* non-critical */ }
      }
    }
    this._closeEodConfirmation();
    this.endDay();
  },

  // ── End of Day ─────────────────────────────────────────
  async endDay() {
    const btn      = document.getElementById('btn-end-day');
    const modal    = document.getElementById('eod-modal');
    const loading  = document.getElementById('eod-modal-loading');
    const stageEl  = document.getElementById('eod-stage-label');
    const content  = document.getElementById('eod-modal-content');
    const errEl    = document.getElementById('eod-modal-error');

    btn.disabled = true;
    errEl.classList.add('hidden');
    content.classList.add('hidden');
    loading.classList.remove('hidden');
    modal.classList.remove('hidden');

    // Simulate stage labels while waiting for single API response
    const stages = [
      'Generating daily summary…',
      'Updating projects…',
      'Updating tasks…',
      'Logging metrics…',
    ];
    let stageIdx = 0;
    if (stageEl) stageEl.textContent = stages[0];
    const stageTimer = setInterval(() => {
      stageIdx = (stageIdx + 1) % stages.length;
      if (stageEl) stageEl.textContent = stages[stageIdx];
    }, 2200);

    try {
      const data = await this._fetch('/api/eod/summarize', {
        method: 'POST',
        body: JSON.stringify({ messages: this.chatHistory }),
      });
      clearInterval(stageTimer);
      if (stageEl) stageEl.textContent = 'Done';
      if (data.error) throw new Error(data.error);

      document.getElementById('eod-log-entry').innerHTML  = this.renderMarkdown(data.log_entry || '');
      document.getElementById('eod-task-updates').innerHTML = this.renderMarkdown(data.task_updates || '');

      loading.classList.add('hidden');
      content.classList.remove('hidden');

      // Mark End Day as done for the rest of the session
      btn.textContent = 'Day Ended ✓';
      try { sessionStorage.setItem('rd_eod_done_date', this._todayStr()); } catch { /* ignore */ }

      this.chatHistory = [];
      this._saveChat();
      await this.loadTasks();
    } catch (err) {
      clearInterval(stageTimer);
      loading.classList.add('hidden');
      errEl.textContent = `Could not save day: ${err.message}`;
      errEl.classList.remove('hidden');
      btn.disabled = false;
    }
  },

  _closeEodModal() {
    document.getElementById('eod-modal').classList.add('hidden');
  },

  // ── History Tab ────────────────────────────────────────

  // History state
  _histState: {
    year: null, month: null,       // currently displayed month
    selectedDate: null,            // selected YYYY-MM-DD
    availableDates: new Set(),     // dates with log files
    logExpanded: true,
    briefExpanded: false,
  },

  async _initHistoryTab() {
    if (!this._histState.year) {
      const now = new Date();
      this._histState.year  = now.getFullYear();
      this._histState.month = now.getMonth(); // 0-based
    }
    await this._loadAvailableDates();
    this._renderMiniCalendar();

    // Bind calendar navigation
    document.getElementById('hist-cal-prev')?.addEventListener('click', () => {
      this._histState.month--;
      if (this._histState.month < 0) { this._histState.month = 11; this._histState.year--; }
      this._renderMiniCalendar();
    });
    document.getElementById('hist-cal-next')?.addEventListener('click', () => {
      this._histState.month++;
      if (this._histState.month > 11) { this._histState.month = 0; this._histState.year++; }
      this._renderMiniCalendar();
    });

    // Bind collapsible sections
    document.getElementById('hist-briefing-toggle')?.addEventListener('click', () => {
      this._histState.briefExpanded = !this._histState.briefExpanded;
      const body = document.getElementById('hist-briefing-body');
      const toggle = document.getElementById('hist-briefing-toggle');
      body?.classList.toggle('hidden', !this._histState.briefExpanded);
      if (toggle) toggle.setAttribute('aria-expanded', String(this._histState.briefExpanded));
      const chev = toggle?.querySelector('.hist-section-chevron');
      if (chev) chev.textContent = this._histState.briefExpanded ? '▴' : '▾';
    });
    document.getElementById('hist-log-toggle')?.addEventListener('click', () => {
      this._histState.logExpanded = !this._histState.logExpanded;
      const body = document.getElementById('hist-log-body');
      const toggle = document.getElementById('hist-log-toggle');
      body?.classList.toggle('hidden', !this._histState.logExpanded);
      if (toggle) toggle.setAttribute('aria-expanded', String(this._histState.logExpanded));
      const chev = toggle?.querySelector('.hist-section-chevron');
      if (chev) chev.textContent = this._histState.logExpanded ? '▴' : '▾';
    });

    // Auto-select most recent available date
    if (!this._histState.selectedDate && this._histState.availableDates.size) {
      const sorted = [...this._histState.availableDates].sort();
      const last = sorted[sorted.length - 1];
      this._selectHistoryDate(last);
    }
  },

  async _loadAvailableDates() {
    try {
      const data = await this._fetch('/api/history/available-dates');
      this._histState.availableDates = new Set(data.dates || []);
    } catch { /* non-critical */ }
  },

  _renderMiniCalendar() {
    const grid = document.getElementById('hist-cal-grid');
    const label = document.getElementById('hist-cal-label');
    if (!grid) return;

    const { year, month, selectedDate, availableDates } = this._histState;
    const monthNames = ['January','February','March','April','May','June',
                        'July','August','September','October','November','December'];
    if (label) label.textContent = `${monthNames[month]} ${year}`;

    const todayStr = this._todayStr();
    const firstDay = new Date(year, month, 1);
    const lastDay  = new Date(year, month + 1, 0);
    // Start grid on Monday (0=Mon … 6=Sun)
    let startDow = firstDay.getDay(); // 0=Sun
    startDow = (startDow + 6) % 7;   // shift so Monday=0

    grid.innerHTML = '';

    // Day headers
    ['Mo','Tu','We','Th','Fr','Sa','Su'].forEach(d => {
      const h = document.createElement('div');
      h.className = 'hist-cal-dow';
      h.textContent = d;
      grid.appendChild(h);
    });

    // Leading empty cells
    for (let i = 0; i < startDow; i++) {
      const emp = document.createElement('div');
      emp.className = 'hist-cal-cell empty';
      grid.appendChild(emp);
    }

    // Day cells
    for (let day = 1; day <= lastDay.getDate(); day++) {
      const ds = `${year}-${String(month + 1).padStart(2,'0')}-${String(day).padStart(2,'0')}`;
      const cell = document.createElement('div');
      cell.className = 'hist-cal-cell';
      if (ds === todayStr) cell.classList.add('today');
      if (ds === selectedDate) cell.classList.add('selected');

      if (availableDates.has(ds)) {
        cell.classList.add('has-log');
        cell.title = ds;
        cell.addEventListener('click', () => this._selectHistoryDate(ds));
      } else {
        cell.classList.add('no-log');
      }

      const dayEl = document.createElement('span');
      dayEl.textContent = day;
      cell.appendChild(dayEl);

      if (availableDates.has(ds)) {
        const dot = document.createElement('span');
        dot.className = 'hist-cal-dot';
        cell.appendChild(dot);
      }

      grid.appendChild(cell);
    }
  },

  async _selectHistoryDate(dateStr) {
    this._histState.selectedDate = dateStr;
    // Navigate calendar to correct month if needed
    const [y, m] = dateStr.split('-').map(Number);
    if (this._histState.year !== y || this._histState.month !== m - 1) {
      this._histState.year  = y;
      this._histState.month = m - 1;
      this._renderMiniCalendar();
    } else {
      this._renderMiniCalendar(); // re-render to update selected
    }

    // Show loading state
    document.getElementById('hist-day-empty')?.classList.add('hidden');
    const content = document.getElementById('hist-day-content');
    content?.classList.remove('hidden');
    document.getElementById('hist-schedule-body').innerHTML = '<span class="empty-state">Loading…</span>';
    document.getElementById('hist-briefing-body').innerHTML = '';
    document.getElementById('hist-log-body').innerHTML = '<span class="empty-state">Loading…</span>';

    try {
      const data = await this._fetch(`/api/history/${encodeURIComponent(dateStr)}`);
      this._renderHistoryDay(data);
    } catch (err) {
      document.getElementById('hist-schedule-body').innerHTML =
        `<span class="empty-state">Error loading: ${this._esc(err.message)}</span>`;
    }
  },

  _renderHistoryDay(data) {
    // Briefing section
    const briefBody = document.getElementById('hist-briefing-body');
    if (briefBody) {
      briefBody.innerHTML = data.briefing
        ? this.renderMarkdown(data.briefing)
        : '<span class="empty-state">No briefing recorded for this day.</span>';
      briefBody.classList.toggle('hidden', !this._histState.briefExpanded);
    }

    // Schedule section — render as read-only vertical timeline
    const schedBody = document.getElementById('hist-schedule-body');
    if (schedBody) {
      const schedule = data.confirmed_schedule || data.approved_schedule;
      const isApprovedOnly = !data.confirmed_schedule && data.approved_schedule;
      if (!schedule || !schedule.length) {
        schedBody.innerHTML = '<span class="empty-state">No schedule recorded for this day.</span>';
      } else {
        let html = '';
        if (isApprovedOnly) {
          html += '<div class="hist-sched-notice">EOD not completed — showing approved schedule.</div>';
        }
        html += '<div class="hist-sched-list">';
        schedule.forEach(row => {
          const slot = row.slot || '?';
          const taskName = row.task || '—';
          const hrs = row.hours != null ? `${row.hours} hrs` : '';
          const startEnd = row.start && row.end ? `${row.start}–${row.end}` : '';
          html += `<div class="hist-sched-row">
            <span class="hist-sched-time">${this._esc(slot)}</span>
            <span class="hist-sched-task">${this._esc(taskName)}</span>
            ${startEnd ? `<span class="hist-sched-actual">${this._esc(startEnd)}</span>` : ''}
            ${hrs ? `<span class="hist-sched-hrs">${this._esc(hrs)}</span>` : ''}
          </div>`;
        });
        html += '</div>';
        schedBody.innerHTML = html;
      }
    }

    // Daily log section
    const logBody = document.getElementById('hist-log-body');
    if (logBody) {
      logBody.innerHTML = data.daily_log
        ? this.renderMarkdown(data.daily_log)
        : '<span class="empty-state">No log recorded for this day.</span>';
      logBody.classList.toggle('hidden', !this._histState.logExpanded);
    }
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
      const budgets = data.budgets || {};
      const layers  = Object.keys(counts);
      if (!layers.length) { container.innerHTML = '<span class="settings-loading">No data</span>'; return; }
      container.innerHTML = layers.map(layer => {
        const count  = counts[layer] ?? 0;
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
      this.state.projects = Array.isArray(data) ? data.map(p => p.name || p).filter(Boolean) : [];
    } catch { /* non-critical */ }
  },

  async loadProjects() {
    const container = document.getElementById('settings-projects-list');
    if (!container) return;
    container.innerHTML = '<span class="settings-loading">Loading…</span>';
    try {
      const projects = await this._fetch('/api/projects/list');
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

  _showErrorToast(message) {
    const toast = document.getElementById('error-toast');
    if (!toast) return;
    toast.textContent = message;
    toast.classList.add('visible');
    clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => toast.classList.remove('visible'), 4000);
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

  _todayStr() { return this._dateStr(new Date()); },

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

  _urgencyColor(urgency) {
    const map = {
      urgent:     'var(--error)',
      this_week:  'var(--amber)',
      this_month: 'var(--muted)',
      done:       '#22C55E',
      someday:    'var(--border)',
    };
    return map[urgency] || 'var(--border)';
  },

  _dueDateClass(dueDate) {
    if (!dueDate) return '';
    const due   = new Date(dueDate + 'T00:00:00');
    const today = new Date(); today.setHours(0, 0, 0, 0);
    const nextWeek = new Date(today); nextWeek.setDate(today.getDate() + 7);
    if (due <= today) return 'due-overdue';
    if (due <= nextWeek) return 'due-soon';
    return 'due-future';
  },
};

// ── Boot ────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => ResearchDeskApp.init());
