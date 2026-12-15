// Loaded by index.html after the main script. Adds accounts, Settings data and the Premium prompt.
(function () {
  let me = null;
  const mins = s => Math.round(s / 60);

  async function loadMe() {
    const r = await fetch('/api/auth/me');
    if (r.status === 401) { location.href = '/login'; return null; }
    me = await r.json();
    const isAdmin = me.plan === 'admin';
    const u = document.querySelector('.side .user');
    if (u) u.lastChild.textContent = me.name;
    const w = document.querySelector('.menu .who');
    if (w) w.textContent = me.name + (isAdmin ? ' · Admin' : me.plan === 'premium' ? ' · Premium' : '');
    VIEWS.dashboard = isAdmin ? 'Admin Dashboard' : 'Dashboard';
    if (dLink && dLink.lastChild) dLink.lastChild.textContent = VIEWS.dashboard;
    if (location.hash === '#/dashboard') $('pageTitle').textContent = VIEWS.dashboard;
    return me;
  }

  async function logout() {
    try { await fetch('/api/auth/logout', { method: 'POST' }); } catch (e) {}
    location.href = '/';
  }
  $('miOut').onclick = $('logoutBtn').onclick = logout;

  // ---- Premium prompt ----
  const css = document.createElement('style');
  css.textContent = '.qbm{position:fixed;inset:0;background:#0007;display:grid;place-items:center;z-index:60;padding:1rem}' +
    '.qbm>div{background:var(--surface);color:var(--ink);border:1px solid var(--line);border-radius:14px;padding:1.5rem;max-width:420px;width:100%;box-shadow:0 12px 40px #0005}' +
    '.qbm h3{margin:0 0 .4rem}.qbm p{color:var(--muted);margin:.3rem 0 1rem}.qbm .row{justify-content:flex-end}' +
    '.ubar{height:10px;background:var(--line);border-radius:999px;overflow:hidden;margin:.5rem 0}.ubar i{display:block;height:100%;background:var(--accent)}';
  document.head.append(css);

  async function upgrade() {
    const r = await fetch('/api/billing/upgrade', { method: 'POST' });
    if (!r.ok) { toast('Could not upgrade. Please try again.'); return false; }
    await loadMe();
    toast('You are on Premium (demo checkout, no payment taken).');
    return true;
  }

  function showUpgrade() {
    if (me && me.plan === 'admin') return;
    if (document.querySelector('.qbm')) return;
    const wrap = el('div', 'qbm'), box = el('div'), row = el('div', 'row');
    const up = el('button', 'primary', 'Upgrade to Premium'), no = el('button', 0, 'Not now');
    up.onclick = async () => { if (await upgrade()) wrap.remove(); };
    no.onclick = () => wrap.remove();
    row.append(no, up);
    box.append(el('h3', 0, 'You have used today’s free recording time'),
      el('p', 0, 'Your notes and quizzes are saved. Premium gives you far more daily recording time and AI use. Your allowance also resets tomorrow.'), row);
    wrap.append(box);
    document.body.append(wrap);
  }
  window.qbShowUpgrade = showUpgrade;

  // ---- server messages: limit reached or logged out ----
  const baseHandle = handleMessage;
  handleMessage = function (ev) {
    let m = null;
    try { m = JSON.parse(ev.data); } catch (e) {}
    if (m && m.type === 'auth_required') { location.href = '/login'; return; }
    if (m && m.type === 'limit') {
      if (me && me.plan === 'admin') return;
      showUpgrade();
      setStatus('Daily recording limit reached.', true);
      if (recording) stopBtn.click();
      return;
    }
    baseHandle(ev);
  };

  // ---- Settings: show the signed-in user's own data ----
  const baseSettings = showSettings;
  showSettings = async function (root) {
    const data = await loadMe();
    if (!data) return;
    const box = el('div', 'box'), used = data.limit_seconds ? Math.min(100, data.used_seconds / data.limit_seconds * 100) : 0;
    const bar = el('div', 'ubar'), fill = el('i'); fill.style.width = used + '%'; bar.append(fill);
    const rows = [['Name', data.name], ['Email', data.email],
      ['Plan', data.plan === 'admin' ? 'Admin' : data.plan === 'premium' ? 'Premium' : 'Free'],
      ['Member since', when(data.created_at)], ['Lectures saved', data.lectures]];
    box.append(el('h4', 0, 'Account'));
    rows.forEach(([k, v]) => { const p = el('p'); p.append(el('b', 0, k + ': '), document.createTextNode(v)); box.append(p); });
    if (data.plan === 'admin') box.append(el('h4', 0, 'Recording time today'),
      el('p', 'msg', 'Admin account: there is no daily limit. ' + mins(data.used_seconds) + ' minutes recorded today.'));
    else box.append(el('h4', 0, 'Recording time today'), bar,
      el('p', 'msg', mins(data.used_seconds) + ' of ' + mins(data.limit_seconds) + ' minutes used. It resets every day.'));
    if (data.plan === 'free') {
      const b = el('button', 'primary', 'Upgrade to Premium');
      b.onclick = async () => { if (await upgrade()) route(); };
      box.append(b);
    }
    root.append(box);
    baseSettings(root);
    root.querySelectorAll('h4').forEach(h => {          // remove the old "arrives with login" note
      if (h.textContent === 'Account' && h.nextElementSibling && h.nextElementSibling.textContent.includes('arrive with login')) {
        h.nextElementSibling.remove(); h.remove();
      }
    });
  };

  // ================= Dashboard: the home page after login =================
  VIEWS.dashboard = 'Dashboard';
  const sym = svgEl('symbol', { id: 'i-home', viewBox: '0 0 24 24' });
  sym.append(svgEl('path', { d: 'M3 11l9-8 9 8M5 9.5V21h14V9.5M10 21v-6h4v6' }));
  document.querySelector('svg defs').append(sym);
  const dLink = el('a', 'sl');
  dLink.href = '#/dashboard'; dLink.dataset.v = 'dashboard';
  dLink.append(ic('home'), 'Dashboard');
  document.querySelector('.side nav').prepend(dLink);

  const dcss = document.createElement('style');
  dcss.textContent = '.dash-head{display:flex;align-items:center;justify-content:space-between;gap:1rem;flex-wrap:wrap;margin-bottom:.4rem}' +
    '.dash-head h2{margin:0}.bigbtn{display:inline-flex;align-items:center;gap:.6rem;padding:.85rem 1.5rem;font-size:1.05rem;border-radius:12px;box-shadow:0 6px 18px rgba(15,118,110,.28)}' +
    '.recent{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:1rem}.recent .card{margin:0;display:flex;flex-direction:column}' +
    '.recent h4{margin:0 0 .2rem}.recent .acts{margin-top:auto}.qa{display:flex;gap:.6rem;flex-wrap:wrap;margin-top:1.2rem}' +
    '.planstrip{display:flex;align-items:center;gap:1rem;flex-wrap:wrap}.planstrip .grow{flex:1;min-width:200px}' +
    '.adm-badge{display:inline-flex;align-items:center;padding:.15rem .6rem;border-radius:999px;font-size:.78rem;font-weight:700;letter-spacing:.03em;background:var(--accent-tint);color:var(--accent);vertical-align:middle;margin-left:.5rem}' +
    '.adm-badge.free{background:var(--bg);color:var(--muted);border:1px solid var(--line)}' +
    '.adm-badge.premium{background:var(--half-tint);color:var(--half)}' +
    '.adm-badge.admin{background:var(--good-tint);color:var(--good)}' +
    '.adm-banner{display:flex;align-items:center;justify-content:space-between;gap:1rem;flex-wrap:wrap;border-left:4px solid var(--accent)}' +
    '.adm-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:1rem;margin-top:1rem}' +
    '.adm-table-wrap{overflow-x:auto;margin-top:.7rem}' +
    '.adm-table{width:100%;border-collapse:collapse;font-size:.92rem}' +
    '.adm-table th,.adm-table td{padding:.6rem .55rem;border-bottom:1px solid var(--line);text-align:left;vertical-align:middle}' +
    '.adm-table th{color:var(--muted);font-size:.8rem;text-transform:uppercase;letter-spacing:.04em;font-weight:600}' +
    '.adm-table tr:last-child td{border-bottom:0}' +
    '.adm-acts{display:flex;gap:.35rem;flex-wrap:wrap}' +
    '.adm-acts button{padding:.28rem .58rem;font-size:.8rem}' +
    '.adm-acts button.danger{color:var(--bad)}' +
    '.adm-kv{display:grid;grid-template-columns:1fr auto;gap:.45rem 1rem;margin-top:.5rem;font-size:.92rem}' +
    '.adm-kv span{color:var(--muted)}.adm-sess{padding:.65rem 0;border-bottom:1px solid var(--line);display:flex;align-items:flex-start;justify-content:space-between;gap:.8rem}' +
    '.adm-sess:last-child{border-bottom:0}';
  document.head.append(dcss);

  async function adminAction(url, method, body, okMsg) {
    const r = await fetch(url, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { toast(d.error || d.detail || 'Action failed.'); return false; }
    if (okMsg) toast(okMsg);
    return true;
  }

  async function showAdminDashboard(root, tok, data) {
    const ov = await fetch('/api/admin/overview').then(r => r.json()).catch(() => null);
    if (tok !== navTok) return;
    if (!ov || ov.error || ov.detail) {
      root.append(el('p', 'msg err', (ov && (ov.error || ov.detail)) || 'Could not load admin overview.'));
      return;
    }

    const s = ov.stats;
    const head = el('div', 'dash-head');
    const titleWrap = el('div'), h2 = el('h2', 0, 'Admin Dashboard');
    h2.append(el('span', 'adm-badge admin', 'Admin'));
    titleWrap.append(h2);
    const btnRow = el('div', 'row');
    const refBtn = el('button', 0, 'Refresh');
    refBtn.onclick = () => showDashboard();
    const start = el('button', 'primary bigbtn', 'Start demo recording');
    start.prepend(ic('mic'));
    start.onclick = () => { go('transcript'); startBtn.click(); };
    btnRow.append(refBtn, start);
    head.append(titleWrap, btnRow);
    root.append(head, el('p', 'sub', 'Platform overview, account plans, daily usage and system status.'));

    const banner = el('div', 'card adm-banner');
    const bLeft = el('div');
    bLeft.append(el('b', 0, 'Plan: Admin · No daily recording limit'),
      el('small', 0, 'Demo-safe unlimited recording. ' + mins(data.used_seconds) + ' min recorded by you today · ' + data.lectures + ' personal lectures saved.'));
    const bRight = el('div', 'row');
    const histBtn = el('button', 0, 'My History'), setBtn = el('button', 0, 'Settings');
    histBtn.onclick = () => go('history');
    setBtn.onclick = () => go('settings');
    bRight.append(histBtn, setBtn);
    banner.append(bLeft, bRight);
    root.append(banner);

    const tiles = el('div', 'stats four');
    [
      ['Total users', s.total_users, s.free_users + ' free · ' + s.premium_users + ' premium · ' + s.admin_users + ' admin'],
      ['Total lectures', s.total_sessions, s.sessions_today + ' recorded today'],
      ['AI outputs generated', s.total_notes + s.total_quizzes + s.total_suggestions,
        s.total_notes + ' notes · ' + s.total_quizzes + ' quizzes · ' + s.total_suggestions + ' suggestions'],
      ['Platform usage today', fmtDur(s.used_today_seconds), 'All-time recorded: ' + fmtDur(s.total_used_seconds)]
    ].forEach(([n, v, hint]) => {
      const x = el('div', 'stat');
      x.append(el('b', 0, v), el('span', 0, n), el('small', 'msg', hint));
      tiles.append(x);
    });
    root.append(tiles);

    const fv = v => v < 600 ? (v / 60).toFixed(1) : String(Math.round(v / 60));
    const charts = el('div', 'charts');
    const c1 = el('div', 'chartcard');
    c1.append(el('h3', 0, 'Platform recording activity'), el('p', 'sub', 'Total minutes across all users, last 7 days'),
      barChart(ov.daily_usage.map(d => ({
        l: new Date(d.day + 'T12:00:00').toLocaleDateString('en-US', { weekday: 'short' }),
        v: d.seconds
      })), fv));
    const c2 = el('div', 'chartcard');
    c2.append(el('h3', 0, 'Users by plan'), el('p', 'sub', 'Current account distribution'),
      pieChart([
        { l: 'Free', v: s.free_users },
        { l: 'Premium', v: s.premium_users },
        { l: 'Admin', v: s.admin_users }
      ]));
    charts.append(c1, c2);
    root.append(charts);

    // ---- User Management ----
    const uCard = el('div', 'card');
    uCard.style.marginTop = '1rem';
    const uHead = el('div', 'row');
    uHead.append(el('h3', 'grow', 'User management (' + ov.users.length + ')'));
    const uSearch = el('input');
    uSearch.type = 'search'; uSearch.placeholder = 'Filter by name or email';
    const uFilter = el('select');
    [['all', 'All plans'], ['free', 'Free'], ['premium', 'Premium'], ['admin', 'Admin']].forEach(([v, t]) => {
      const o = el('option', 0, t); o.value = v; uFilter.append(o);
    });
    uHead.append(uSearch, uFilter);
    const tWrap = el('div', 'adm-table-wrap');
    uCard.append(uHead, tWrap);
    root.append(uCard);

    function drawUsers() {
      const term = uSearch.value.trim().toLowerCase();
      const pf = uFilter.value;
      const rows = ov.users.filter(u =>
        (pf === 'all' || u.effective_plan === pf) &&
        ((u.name + ' ' + u.email).toLowerCase().includes(term))
      );
      tWrap.textContent = '';
      if (!rows.length) { tWrap.append(el('p', 'msg', 'No matching users.')); return; }
      const tbl = el('table', 'adm-table'), thead = el('thead'), hr = el('tr');
      ['User', 'Plan', 'Lectures', 'Used today', 'Joined', 'Actions'].forEach(h => hr.append(el('th', 0, h)));
      thead.append(hr);
      const tbody = el('tbody');
      rows.forEach(u => {
        const tr = el('tr');
        const tdUser = el('td');
        tdUser.append(el('b', 0, u.name), el('small', 0, u.email));
        const tdPlan = el('td');
        const pLabel = u.effective_plan === 'admin' ? 'Admin' : u.effective_plan === 'premium' ? 'Premium' : 'Free';
        tdPlan.append(el('span', 'adm-badge ' + u.effective_plan, pLabel));
        const tdLec = el('td', 0, String(u.lectures));
        const usedTxt = u.effective_plan === 'admin'
          ? mins(u.used_today) + ' min · Unlimited'
          : mins(u.used_today) + ' / ' + mins(u.limit_seconds) + ' min';
        const tdUse = el('td', 0, usedTxt);
        const tdJoin = el('td', 0, when(u.created_at).split(' · ')[0]);
        const tdAct = el('td'), acts = el('div', 'adm-acts');
        if (u.id === data.id) {
          acts.append(el('small', 'msg', 'Current admin'));
        } else {
          if (u.role !== 'admin') {
            const nextPlan = u.plan === 'premium' ? 'free' : 'premium';
            const pb = el('button', 0, u.plan === 'premium' ? 'Set Free' : 'Make Premium');
            pb.onclick = async () => {
              if (await adminAction('/api/admin/users/' + u.id, 'PATCH', { plan: nextPlan }, 'Updated ' + u.name + ' to ' + nextPlan + '.')) showDashboard();
            };
            acts.append(pb);
          }
          const rb = el('button', 0, u.role === 'admin' ? 'Remove Admin' : 'Make Admin');
          rb.onclick = async () => {
            const nextRole = u.role === 'admin' ? 'student' : 'admin';
            if (await adminAction('/api/admin/users/' + u.id, 'PATCH', { role: nextRole }, 'Updated role for ' + u.name + '.')) showDashboard();
          };
          acts.append(rb);
          if (u.role !== 'admin' && u.used_today > 0) {
            const rst = el('button', 0, 'Reset cap');
            rst.onclick = async () => {
              if (await adminAction('/api/admin/users/' + u.id + '/reset-usage', 'POST', null, 'Reset today\'s usage for ' + u.name + '.')) showDashboard();
            };
            acts.append(rst);
          }
          const del = el('button', 'danger', 'Delete');
          del.onclick = async () => {
            if (!confirm('Delete user ' + u.name + ' (' + u.email + ') and all their sessions?')) return;
            if (await adminAction('/api/admin/users/' + u.id, 'DELETE', null, 'Deleted ' + u.name + '.')) showDashboard();
          };
          acts.append(del);
        }
        tdAct.append(acts);
        tr.append(tdUser, tdPlan, tdLec, tdUse, tdJoin, tdAct);
        tbody.append(tr);
      });
      tbl.append(thead, tbody);
      tWrap.append(tbl);
    }
    uSearch.oninput = uFilter.onchange = drawUsers;
    drawUsers();

    // ---- Bottom grid: Recent platform sessions + System status ----
    const bGrid = el('div', 'adm-grid');
    const sCard = el('div', 'card');
    sCard.append(el('h3', 0, 'Recent platform sessions'));
    if (!ov.recent_sessions.length) {
      sCard.append(el('p', 'msg', 'No sessions recorded yet.'));
    } else {
      ov.recent_sessions.forEach(item => {
        const row = el('div', 'adm-sess'), info = el('div', 'grow');
        const flags = [item.has_notes ? 'Notes' : null, item.has_quiz ? 'Quiz' : null].filter(Boolean).join(' · ') || 'Transcript only';
        info.append(
          el('b', 0, label(item)),
          el('small', 0, item.user_name + (item.user_email ? ' (' + item.user_email + ')' : '') + ' · ' + when(item.created_at) + ' · ' + flags)
        );
        const del = el('button', 0, 'Delete');
        del.style.color = 'var(--bad)';
        del.onclick = async () => {
          if (!confirm('Delete session "' + label(item) + '"?')) return;
          if (await adminAction('/api/admin/sessions/' + item.id, 'DELETE', null, 'Session deleted.')) showDashboard();
        };
        row.append(info, del);
        sCard.append(row);
      });
    }

    const sysCard = el('div', 'card');
    sysCard.append(el('h3', 0, 'System & plan configuration'));
    const kv = el('div', 'adm-kv');
    [
      ['Groq API key', ov.system.groq_configured ? 'Configured' : 'Not set (local fallback only)'],
      ['ADMIN_EMAIL env', ov.system.admin_email_configured ? 'Configured' : 'Not set'],
      ['Local Whisper', ov.system.whisper_local],
      ['Notes & Quiz LLM', ov.system.llm_model],
      ['Free daily cap', ov.system.free_daily_minutes + ' min / day'],
      ['Premium daily cap', ov.system.premium_daily_minutes + ' min / day'],
      ['Admin daily cap', 'Unlimited (no cap)']
    ].forEach(([k, v]) => {
      kv.append(el('span', 0, k), el('b', 0, v));
    });
    sysCard.append(kv);

    bGrid.append(sCard, sysCard);
    root.append(bGrid);
  }

  async function showDashboard() {
    const tok = ++navTok, root = $('vOther');
    root.textContent = '';
    let data = null;
    try { data = await loadMe(); } catch (e) {}
    if (tok !== navTok || !data) return;
    if (data.plan === 'admin') return showAdminDashboard(root, tok, data);

    let list = [];
    try { list = await fetch('/api/sessions').then(r => r.json()); } catch (e) {}
    if (tok !== navTok) return;
    if (!Array.isArray(list)) list = [];

    const hr = new Date().getHours(), part = hr < 12 ? 'morning' : hr < 17 ? 'afternoon' : 'evening';
    const head = el('div', 'dash-head'), start = el('button', 'primary bigbtn', 'Start new recording');
    start.prepend(ic('mic'));
    start.onclick = () => { go('transcript'); startBtn.click(); };
    head.append(el('h2', 0, 'Good ' + part + ', ' + data.name.split(' ')[0]), start);
    root.append(head, el('p', 'sub', 'Here is where your studying stands today.'));

    if (data.plan === 'free') {
      const strip = el('div', 'card planstrip'), g = el('div', 'grow'), bar = el('div', 'gbar'), fill = el('i');
      fill.style.width = Math.min(100, data.used_seconds / data.limit_seconds * 100) + '%'; bar.append(fill);
      g.append(el('b', 0, 'Free plan'), el('small', 0, mins(data.used_seconds) + ' of ' + mins(data.limit_seconds) + ' recording minutes used today'), bar);
      const up = el('button', 0, 'Upgrade to Premium');
      up.onclick = async () => { if (await upgrade()) route(); };
      strip.append(g, up); root.append(strip);
    }

    const t = store.get(TKEY, {}), goal = store.get(GKEY, 60), days = [];
    for (let i = 6; i >= 0; i--) { const d = new Date(); d.setDate(d.getDate() - i); days.push(d); }
    const week = days.reduce((a, d) => a + (t[dayKey(d)] || 0), 0), today = t[dayKey()] || 0;
    const tiles = el('div', 'stats four');
    [['Sessions recorded', list.length], ['Study time this week', fmtDur(week)],
     ['Notes generated', list.filter(s => s.has_notes).length], ['Quizzes generated', list.filter(s => s.has_quiz).length]]
      .forEach(([n, v]) => { const x = el('div', 'stat'); x.append(el('b', 0, v), el('span', 0, n)); tiles.append(x); });
    root.append(tiles, el('h3', 0, 'Continue where you left off'));

    if (!list.length) root.append(el('p', 'msg', 'No sessions yet. Press Start new recording to begin.'));
    const recent = el('div', 'recent');
    list.slice(0, 3).forEach(s => {
      const c = el('div', 'card'), acts = el('div', 'acts');
      const open = el('button', 'primary', 'Open'), nb = el('button', 0, 'View Notes'), qb = el('button', 0, 'Take Quiz');
      open.onclick = () => { sid = s.id; topicTab = 'notes'; go('topic'); };
      nb.onclick = () => { sid = s.id; go('notes'); };
      qb.onclick = () => { sid = s.id; go('quiz'); };
      acts.append(open, nb, qb);
      c.append(el('h4', 0, label(s)), el('small', 0, when(s.created_at)), el('p', 'prev', s.preview || 'No transcript preview.'), acts);
      recent.append(c);
    });
    root.append(recent, el('h3', 0, 'Today’s progress'));

    const fv = v => v < 600 ? (v / 60).toFixed(1) : String(Math.round(v / 60));
    const gcard = el('div', 'chartcard'), gb = el('div', 'gbar'), gi = el('i');
    gi.style.width = Math.min(100, today / (goal * 60) * 100) + '%'; gb.append(gi);
    gcard.append(el('h3', 0, 'Today’s goal'), el('p', 'sub', Math.floor(today / 60) + ' / ' + goal + ' minutes'), gb,
      el('p', 'msg', 'Change your goal in Settings.'));
    const ccard = el('div', 'chartcard');
    ccard.append(el('h3', 0, 'Time recorded'), el('p', 'sub', 'Minutes per day, last 7 days'),
      barChart(days.map(d => ({ l: d.toLocaleDateString('en-US', { weekday: 'short' }), v: t[dayKey(d)] || 0 })), fv));
    const grid = el('div', 'charts'); grid.append(gcard, ccard); root.append(grid);

    const qa = el('div', 'qa noprint');
    [['View all history', () => go('history')],
     ['Create quiz from last session', () => { if (list[0]) { sid = list[0].id; go('quiz'); } else toast('Record a session first.'); }],
     ['Go to Learning Progress', () => go('progress')]].forEach(([n, f]) => { const b = el('button', 0, n); b.onclick = f; qa.append(b); });
    root.append(qa);
  }

  const baseOther = showOther;
  showOther = function (view) { return view === 'dashboard' ? showDashboard() : baseOther(view); };
  if (!location.hash) location.hash = '#/dashboard';
  else if (location.hash === '#/dashboard') route();

  loadMe();
})();