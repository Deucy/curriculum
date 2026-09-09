/* Time Budget — a project & task time tracker.
 *
 * Everything lives in localStorage, there is no build step and no server.
 * Open index.html in a browser and it works.
 *
 * Data model
 *   project { id, name, client, color, estimateH, dueDate, archived, createdAt }
 *   task    { id, projectId, title, notes, estimateH, dueDate, done, createdAt, completedAt }
 *   entry   { id, taskId, projectId, start, end, note }   // ms epoch; end === null means running
 */

(function () {
  'use strict';

  /* ---------------------------------------------------------------- storage */

  var KEY = 'timeBudget.v1';
  var state = load();

  function blank() {
    return { version: 1, projects: [], tasks: [], entries: [] };
  }

  function load() {
    try {
      var raw = localStorage.getItem(KEY);
      if (!raw) return blank();
      var data = JSON.parse(raw);
      if (!data || !Array.isArray(data.projects)) return blank();
      data.tasks = data.tasks || [];
      data.entries = data.entries || [];
      return data;
    } catch (err) {
      console.warn('Could not read saved data, starting fresh.', err);
      return blank();
    }
  }

  function save() {
    try {
      localStorage.setItem(KEY, JSON.stringify(state));
    } catch (err) {
      toast('Could not save — storage may be full or blocked.');
    }
  }

  /* ------------------------------------------------------------------ utils */

  var HOUR = 3600000;
  var DAY = 86400000;

  function uid() {
    return Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
  }

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function hoursToMs(hours) {
    return Math.round((Number(hours) || 0) * HOUR);
  }

  // "2h 05m" — the shape people read off a timesheet.
  function fmtDur(ms) {
    ms = Math.max(0, Math.round(ms || 0));
    var totalMin = Math.floor(ms / 60000);
    var h = Math.floor(totalMin / 60);
    var m = totalMin % 60;
    if (h === 0) return m + 'm';
    return h + 'h ' + (m < 10 ? '0' : '') + m + 'm';
  }

  // "1:04:09" — for a timer that is ticking in front of you.
  function fmtClock(ms) {
    var s = Math.max(0, Math.floor((ms || 0) / 1000));
    var parts = [Math.floor(s / 3600), Math.floor(s / 60) % 60, s % 60];
    return parts
      .map(function (n, i) { return i === 0 ? String(n) : (n < 10 ? '0' + n : String(n)); })
      .join(':');
  }

  function fmtHours(ms) {
    return (Math.round((ms / HOUR) * 10) / 10) + 'h';
  }

  function startOfDay(date) {
    var d = new Date(date);
    d.setHours(0, 0, 0, 0);
    return d;
  }

  function todayISO() {
    return toISO(new Date());
  }

  function toISO(date) {
    var d = new Date(date);
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  }

  function pad(n) { return n < 10 ? '0' + n : String(n); }

  function fromISO(iso) {
    var bits = String(iso).split('-');
    return new Date(Number(bits[0]), Number(bits[1]) - 1, Number(bits[2]));
  }

  function daysUntil(iso) {
    if (!iso) return null;
    return Math.round((startOfDay(fromISO(iso)) - startOfDay(new Date())) / DAY);
  }

  // Mon–Fri between today and the due date, inclusive. A budget spread over
  // "days left" that includes the weekend flatters the plan.
  function workdaysUntil(iso) {
    var days = daysUntil(iso);
    if (days == null || days < 0) return 0;
    var count = 0;
    var cursor = startOfDay(new Date());
    for (var i = 0; i <= days; i++) {
      var dow = cursor.getDay();
      if (dow !== 0 && dow !== 6) count++;
      cursor = new Date(cursor.getTime() + DAY);
    }
    return count;
  }

  function fmtDue(iso) {
    if (!iso) return '';
    var days = daysUntil(iso);
    if (days === 0) return 'due today';
    if (days === 1) return 'due tomorrow';
    if (days === -1) return '1 day overdue';
    if (days < 0) return Math.abs(days) + ' days overdue';
    if (days <= 6) return 'due in ' + days + ' days';
    return 'due ' + fromISO(iso).toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
  }

  function fmtDateTime(ms) {
    var d = new Date(ms);
    return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) + ', ' +
      d.toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' });
  }

  var PALETTE = ['#3d5afe', '#00897b', '#c2185b', '#f9a825', '#7b1fa2', '#0288d1', '#e64a19', '#558b2f'];

  /* -------------------------------------------------------------- selectors */

  function project(id) {
    return state.projects.find(function (p) { return p.id === id; });
  }

  function task(id) {
    return state.tasks.find(function (t) { return t.id === id; });
  }

  function tasksOf(projectId) {
    return state.tasks.filter(function (t) { return t.projectId === projectId; });
  }

  function runningEntry() {
    return state.entries.find(function (e) { return !e.end; });
  }

  function entryMs(entry) {
    return (entry.end || Date.now()) - entry.start;
  }

  function loggedForTask(taskId) {
    return state.entries.reduce(function (sum, e) {
      return e.taskId === taskId ? sum + entryMs(e) : sum;
    }, 0);
  }

  function loggedForProject(projectId) {
    return state.entries.reduce(function (sum, e) {
      return e.projectId === projectId ? sum + entryMs(e) : sum;
    }, 0);
  }

  function loggedBetween(fromMs, toMs) {
    return state.entries.reduce(function (sum, e) {
      var start = Math.max(e.start, fromMs);
      var end = Math.min(e.end || Date.now(), toMs);
      return end > start ? sum + (end - start) : sum;
    }, 0);
  }

  // A project's budget is its own estimate when set, otherwise the sum of its
  // task estimates — so a plan built bottom-up still gets a budget bar.
  function budgetMsForProject(p) {
    if (p.estimateH) return hoursToMs(p.estimateH);
    var sum = tasksOf(p.id).reduce(function (acc, t) { return acc + hoursToMs(t.estimateH); }, 0);
    return sum;
  }

  function openTasks(projectId) {
    return tasksOf(projectId).filter(function (t) { return !t.done; });
  }

  /* ------------------------------------------------------- risk / pace logic */

  // The heart of "am I about to fall behind?".
  function taskRisk(t) {
    if (t.done) return { level: 'done', label: 'done' };

    var logged = loggedForTask(t.id);
    var budget = hoursToMs(t.estimateH);
    var days = daysUntil(t.dueDate);

    if (days != null && days < 0) return { level: 'danger', label: fmtDue(t.dueDate) };
    if (budget && logged > budget) {
      return { level: 'danger', label: 'over by ' + fmtDur(logged - budget) };
    }
    if (days != null && days <= 2) return { level: 'warn', label: fmtDue(t.dueDate) };
    if (budget && logged >= budget * 0.8) return { level: 'warn', label: 'near budget' };
    if (t.dueDate) return { level: 'ok', label: fmtDue(t.dueDate) };
    return { level: 'ok', label: '' };
  }

  // How much time a project still needs each workday to land on time.
  function pace(p) {
    var budget = budgetMsForProject(p);
    var logged = loggedForProject(p.id);
    var remaining = Math.max(0, budget - logged);
    var days = workdaysUntil(p.dueDate);

    var result = {
      budget: budget,
      logged: logged,
      remaining: remaining,
      pct: budget ? logged / budget : 0,
      workdays: days,
      perDay: null,
      level: 'ok'
    };

    if (budget && logged > budget) result.level = 'over';
    else if (budget && result.pct >= 0.85) result.level = 'warn';

    if (!p.dueDate || !budget) return result;

    if (days <= 0) {
      // Past due with work still budgeted.
      result.level = remaining > 0 ? 'over' : result.level;
      return result;
    }

    result.perDay = remaining / days;
    if (result.perDay > 6 * HOUR) result.level = 'over';
    else if (result.perDay > 4 * HOUR && result.level === 'ok') result.level = 'warn';
    return result;
  }

  function barClass(level) {
    if (level === 'over') return 'bar over';
    if (level === 'warn') return 'bar warn';
    return 'bar';
  }

  /* Everything worth interrupting someone about, most urgent first. */
  function alerts() {
    var out = [];
    var active = state.projects.filter(function (p) { return !p.archived; });

    state.tasks.forEach(function (t) {
      if (t.done) return;
      var p = project(t.projectId);
      if (!p || p.archived) return;
      var days = daysUntil(t.dueDate);
      var logged = loggedForTask(t.id);
      var budget = hoursToMs(t.estimateH);

      if (days != null && days < 0) {
        out.push({ rank: 0, level: 'danger', text: '<strong>' + esc(t.title) + '</strong> is ' + fmtDue(t.dueDate) + ' · ' + esc(p.name), href: '#/project/' + p.id });
      } else if (budget && logged > budget) {
        out.push({ rank: 1, level: 'danger', text: '<strong>' + esc(t.title) + '</strong> is over its ' + esc(t.estimateH) + 'h estimate by ' + fmtDur(logged - budget), href: '#/project/' + p.id });
      } else if (days != null && days <= 2) {
        out.push({ rank: 2, level: 'warn', text: '<strong>' + esc(t.title) + '</strong> is ' + fmtDue(t.dueDate) + ' · ' + fmtDur(Math.max(0, budget - logged)) + ' of budget left', href: '#/project/' + p.id });
      } else if (budget && logged >= budget * 0.8) {
        out.push({ rank: 3, level: 'warn', text: '<strong>' + esc(t.title) + '</strong> has used ' + Math.round((logged / budget) * 100) + '% of its estimate', href: '#/project/' + p.id });
      }
    });

    active.forEach(function (p) {
      var pc = pace(p);
      if (pc.level === 'over' && pc.budget && pc.logged > pc.budget) {
        out.push({ rank: 1, level: 'danger', text: '<strong>' + esc(p.name) + '</strong> is over budget by ' + fmtDur(pc.logged - pc.budget), href: '#/project/' + p.id });
      } else if (pc.perDay != null && pc.perDay > 4 * HOUR && openTasks(p.id).length) {
        out.push({ rank: 2, level: 'warn', text: '<strong>' + esc(p.name) + '</strong> needs ' + fmtHours(pc.perDay) + '/day for the next ' + pc.workdays + ' workdays to finish on time', href: '#/project/' + p.id });
      }
    });

    return out.sort(function (a, b) { return a.rank - b.rank; });
  }

  /* ------------------------------------------------------------ timer control */

  function startTimer(taskId) {
    var t = task(taskId);
    if (!t) return;
    var running = runningEntry();
    if (running) {
      if (running.taskId === taskId) return;
      stopTimer(true);
    }
    state.entries.push({
      id: uid(),
      taskId: taskId,
      projectId: t.projectId,
      start: Date.now(),
      end: null,
      note: ''
    });
    save();
    render();
    toast('Timer started — ' + t.title);
  }

  function stopTimer(quiet) {
    var running = runningEntry();
    if (!running) return;
    running.end = Date.now();
    // A stray click that logs three seconds is noise, not data.
    if (running.end - running.start < 5000) {
      state.entries = state.entries.filter(function (e) { return e.id !== running.id; });
      save();
      if (!quiet) { render(); toast('Too short to log — discarded.'); }
      return;
    }
    save();
    if (!quiet) {
      render();
      toast('Logged ' + fmtDur(running.end - running.start));
    }
  }

  /* -------------------------------------------------------------- rendering */

  var viewEl = document.getElementById('view');
  var timerbarEl = document.getElementById('timerbar');

  function route() {
    var hash = location.hash.replace(/^#\/?/, '') || 'dashboard';
    var bits = hash.split('/');
    return { name: bits[0], id: bits[1] };
  }

  function render() {
    var r = route();
    renderTimerbar();

    document.querySelectorAll('.nav a').forEach(function (a) {
      var name = a.getAttribute('data-nav');
      a.classList.toggle('active', name === r.name || (r.name === 'project' && name === 'projects'));
    });

    var count = alerts().length;
    var badge = document.getElementById('nav-alert-count');
    badge.textContent = count;
    badge.className = 'badge pill ' + (count ? 'pill-danger' : 'pill-muted');
    badge.hidden = !count;

    if (r.name === 'projects') viewEl.innerHTML = viewProjects();
    else if (r.name === 'project') viewEl.innerHTML = viewProject(r.id);
    else if (r.name === 'log') viewEl.innerHTML = viewLog();
    else viewEl.innerHTML = viewDashboard();

    window.scrollTo(0, 0);
  }

  function renderTimerbar() {
    var running = runningEntry();
    if (!running) {
      timerbarEl.hidden = true;
      timerbarEl.innerHTML = '';
      document.title = 'Time Budget';
      return;
    }
    var t = task(running.taskId);
    var p = project(running.projectId);
    timerbarEl.hidden = false;
    timerbarEl.innerHTML =
      '<span class="pulse"></span>' +
      '<span class="elapsed mono" data-live-clock="' + running.start + '">' + fmtClock(entryMs(running)) + '</span>' +
      '<span class="what"><strong>' + esc(t ? t.title : 'Task') + '</strong>' +
      '<span class="muted"> · ' + esc(p ? p.name : '') + '</span></span>' +
      '<button class="btn btn-primary btn-sm" data-action="stop-timer">Stop timer</button>';
  }

  /* --- dashboard --- */

  function viewDashboard() {
    var now = Date.now();
    var todayStart = startOfDay(new Date()).getTime();
    var weekStart = todayStart - ((new Date().getDay() + 6) % 7) * DAY; // Monday
    var today = loggedBetween(todayStart, now);
    var week = loggedBetween(weekStart, now);

    var active = state.projects.filter(function (p) { return !p.archived; });
    var open = state.tasks.filter(function (t) {
      var p = project(t.projectId);
      return !t.done && p && !p.archived;
    });
    var remainingBudget = open.reduce(function (sum, t) {
      return sum + Math.max(0, hoursToMs(t.estimateH) - loggedForTask(t.id));
    }, 0);

    var list = alerts();

    var html = '<div class="page-head"><div>' +
      '<h1>Dashboard</h1>' +
      '<p class="muted sub">' + new Date().toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric' }) + '</p>' +
      '</div><div class="btn-row">' +
      '<button class="btn" data-action="new-project">New project</button>' +
      (active.length ? '<button class="btn btn-primary" data-action="new-task">New task</button>' : '') +
      '</div></div>';

    if (!state.projects.length) {
      return html + '<div class="empty">' +
        '<h3>Nothing tracked yet</h3>' +
        '<p>Start by adding a project and giving it an hour budget and a due date.<br>' +
        'Every task you add gets its own estimate, and the app tells you when you are drifting.</p>' +
        '<div class="btn-row" style="justify-content:center;margin-top:14px">' +
        '<button class="btn btn-primary" data-action="new-project">Add a project</button>' +
        '<button class="btn" data-action="load-sample">Load sample data</button>' +
        '</div></div>';
    }

    html += '<div class="grid grid-stats">' +
      stat('Today', fmtDur(today), open.length + ' open task' + (open.length === 1 ? '' : 's')) +
      stat('This week', fmtDur(week), 'since Monday') +
      stat('Budget left', fmtDur(remainingBudget), 'across open tasks') +
      stat('Needs attention', String(list.length), list.length ? 'see below' : 'all on track') +
      '</div>';

    html += '<div class="card"><div class="card-head"><h2>Needs attention</h2>' +
      '<span class="muted tiny">overdue, over budget, or coming up fast</span></div>';
    if (!list.length) {
      html += '<div class="alert"><span class="grow">Nothing is overdue or over budget. Carry on.</span></div>';
    } else {
      html += '<div class="alerts">' + list.slice(0, 8).map(function (a) {
        return '<a class="alert ' + a.level + '" href="' + a.href + '"><span class="grow">' + a.text + '</span>' +
          '<span class="muted tiny">view</span></a>';
      }).join('') + '</div>';
      if (list.length > 8) html += '<p class="muted tiny" style="margin-top:8px">+ ' + (list.length - 8) + ' more</p>';
    }
    html += '</div>';

    // What to work on next: soonest due date first, undated last.
    var next = open.slice().sort(function (a, b) {
      var da = a.dueDate ? daysUntil(a.dueDate) : 9999;
      var db = b.dueDate ? daysUntil(b.dueDate) : 9999;
      return da - db;
    }).slice(0, 6);

    html += '<div class="card"><div class="card-head"><h2>Up next</h2>' +
      '<a class="btn btn-ghost btn-sm" href="#/projects">All projects</a></div>';
    html += next.length
      ? '<div class="list">' + next.map(function (t) { return taskRow(t, true); }).join('') + '</div>'
      : '<div class="empty">No open tasks. Add one to start planning.</div>';
    html += '</div>';

    return html;
  }

  function stat(label, value, foot) {
    return '<div class="card stat"><div class="label">' + esc(label) + '</div>' +
      '<div class="value">' + esc(value) + '</div>' +
      '<div class="foot">' + esc(foot) + '</div></div>';
  }

  /* --- projects --- */

  function viewProjects() {
    var active = state.projects.filter(function (p) { return !p.archived; });
    var archived = state.projects.filter(function (p) { return p.archived; });

    var html = '<div class="page-head"><div><h1>Projects</h1>' +
      '<p class="muted sub">Budget, spend, and the pace each one needs</p></div>' +
      '<div class="btn-row">' +
      '<button class="btn" data-action="new-project">New project</button>' +
      (active.length ? '<button class="btn btn-primary" data-action="new-task">New task</button>' : '') +
      '</div></div>';

    if (!active.length && !archived.length) {
      return html + '<div class="empty"><h3>No projects yet</h3>' +
        '<p>A project holds the tasks and the total hour budget you are working against.</p>' +
        '<div class="btn-row" style="justify-content:center;margin-top:14px">' +
        '<button class="btn btn-primary" data-action="new-project">Add a project</button>' +
        '<button class="btn" data-action="load-sample">Load sample data</button></div></div>';
    }

    html += '<div class="grid grid-projects">' + active.map(projectCard).join('') + '</div>';

    if (archived.length) {
      html += '<div class="card"><div class="card-head"><h2>Archived</h2></div><div class="list">' +
        archived.map(function (p) {
          return '<div class="row"><span class="dot" style="background:' + esc(p.color) + '"></span>' +
            '<span class="grow"><a class="title" href="#/project/' + p.id + '">' + esc(p.name) + '</a></span>' +
            '<span class="muted tiny mono">' + fmtDur(loggedForProject(p.id)) + '</span>' +
            '<button class="btn btn-ghost btn-sm" data-action="toggle-archive" data-id="' + p.id + '">Restore</button></div>';
        }).join('') + '</div></div>';
    }

    return html;
  }

  function projectCard(p) {
    var pc = pace(p);
    var open = openTasks(p.id).length;
    var total = tasksOf(p.id).length;
    var pctText = pc.budget ? Math.round(pc.pct * 100) + '%' : '—';

    var paceLine = '';
    if (pc.perDay != null && open) {
      paceLine = '<p class="tiny ' + (pc.level === 'ok' ? 'muted' : '') + '" style="margin-top:8px">' +
        (pc.level === 'ok' ? '' : '⚠ ') + 'Needs <strong>' + fmtHours(pc.perDay) + '/day</strong> for ' +
        pc.workdays + ' workday' + (pc.workdays === 1 ? '' : 's') + '</p>';
    } else if (p.dueDate && open && pc.workdays <= 0) {
      paceLine = '<p class="tiny" style="margin-top:8px">⚠ Past its due date with ' + open + ' task' + (open === 1 ? '' : 's') + ' open</p>';
    }

    return '<a class="card" href="#/project/' + p.id + '">' +
      '<div class="card-head" style="margin-bottom:8px">' +
      '<h2 style="display:flex;align-items:center;gap:8px">' +
      '<span class="dot" style="background:' + esc(p.color) + '"></span>' + esc(p.name) + '</h2>' +
      (p.dueDate ? '<span class="pill ' + duePill(p.dueDate) + '">' + esc(fmtDue(p.dueDate)) + '</span>' : '') +
      '</div>' +
      (p.client ? '<p class="muted tiny" style="margin-bottom:10px">' + esc(p.client) + '</p>' : '') +
      '<div class="budget-line"><span class="mono">' + fmtDur(pc.logged) + ' logged</span>' +
      '<span class="muted mono">' + (pc.budget ? fmtHours(pc.budget) + ' budget · ' + pctText : 'no budget set') + '</span></div>' +
      '<div class="' + barClass(pc.level) + '"><span style="width:' + Math.min(100, pc.pct * 100) + '%"></span></div>' +
      paceLine +
      '<p class="muted tiny" style="margin-top:10px">' + open + ' open · ' + (total - open) + ' done</p>' +
      '</a>';
  }

  function duePill(iso) {
    var days = daysUntil(iso);
    if (days < 0) return 'pill-danger';
    if (days <= 2) return 'pill-warn';
    return 'pill-muted';
  }

  /* --- single project --- */

  function viewProject(id) {
    var p = project(id);
    if (!p) return '<div class="empty"><h3>Project not found</h3><p><a href="#/projects">Back to projects</a></p></div>';

    var pc = pace(p);
    var list = tasksOf(p.id);
    var open = list.filter(function (t) { return !t.done; });
    var done = list.filter(function (t) { return t.done; });

    var html = '<div class="page-head"><div>' +
      '<p class="muted tiny"><a href="#/projects">← Projects</a></p>' +
      '<h1 style="display:flex;align-items:center;gap:9px;margin-top:4px">' +
      '<span class="dot" style="background:' + esc(p.color) + '"></span>' + esc(p.name) + '</h1>' +
      '<p class="muted sub">' + (p.client ? esc(p.client) + ' · ' : '') +
      (p.dueDate ? esc(fmtDue(p.dueDate)) : 'no due date') + '</p></div>' +
      '<div class="btn-row">' +
      '<button class="btn btn-ghost btn-sm" data-action="toggle-archive" data-id="' + p.id + '">' + (p.archived ? 'Restore' : 'Archive') + '</button>' +
      '<button class="btn btn-ghost btn-sm btn-danger" data-action="delete-project" data-id="' + p.id + '">Delete</button>' +
      '<button class="btn" data-action="edit-project" data-id="' + p.id + '">Edit</button>' +
      '<button class="btn btn-primary" data-action="new-task" data-project="' + p.id + '">New task</button>' +
      '</div></div>';

    // Budget panel — the "how much time should I allow" answer.
    html += '<div class="card"><div class="card-head"><h2>Time budget</h2>' +
      '<span class="muted tiny">' + (p.estimateH ? 'project estimate' : 'summed from task estimates') + '</span></div>' +
      '<div class="grid grid-stats" style="margin-bottom:14px">' +
      stat('Budget', pc.budget ? fmtHours(pc.budget) : '—', p.estimateH ? 'set on project' : 'from ' + list.length + ' tasks') +
      stat('Logged', fmtDur(pc.logged), pc.budget ? Math.round(pc.pct * 100) + '% of budget' : '') +
      stat('Remaining', pc.budget ? fmtDur(pc.remaining) : '—', pc.budget && pc.logged > pc.budget ? 'over by ' + fmtDur(pc.logged - pc.budget) : '') +
      stat('Pace needed', pc.perDay != null ? fmtHours(pc.perDay) + '/day' : '—',
        pc.perDay != null ? pc.workdays + ' workdays left' : (p.dueDate ? 'past due date' : 'set a due date')) +
      '</div>' +
      '<div class="' + barClass(pc.level) + '"><span style="width:' + Math.min(100, pc.pct * 100) + '%"></span></div>';

    if (pc.level === 'over') {
      html += '<div class="alert danger" style="margin-top:12px"><span class="grow">' +
        (pc.logged > pc.budget
          ? 'This project has passed its budget. Re-estimate the open tasks or move the deadline.'
          : 'The remaining budget does not fit in the workdays left. Something has to give.') +
        '</span></div>';
    } else if (pc.level === 'warn') {
      html += '<div class="alert warn" style="margin-top:12px"><span class="grow">Tight, but doable. Keep an eye on it.</span></div>';
    }
    html += '</div>';

    html += '<div class="card"><div class="card-head"><h2>Tasks</h2>' +
      '<span class="muted tiny">' + open.length + ' open</span></div>';
    html += open.length
      ? '<div class="list">' + open.map(function (t) { return taskRow(t, false); }).join('') + '</div>'
      : '<div class="empty">No open tasks. <button class="btn btn-sm" data-action="new-task" data-project="' + p.id + '">Add one</button></div>';

    if (done.length) {
      html += '<div class="card-head" style="margin:20px 0 0"><h3 class="muted">Completed (' + done.length + ')</h3></div>' +
        '<div class="list">' + done.map(function (t) { return taskRow(t, false); }).join('') + '</div>';
    }
    html += '</div>';

    return html;
  }

  function taskRow(t, showProject) {
    var p = project(t.projectId);
    var logged = loggedForTask(t.id);
    var budget = hoursToMs(t.estimateH);
    var risk = taskRisk(t);
    var running = runningEntry();
    var isRunning = running && running.taskId === t.id;
    var pct = budget ? Math.min(100, (logged / budget) * 100) : 0;

    var level = 'ok';
    if (budget && logged > budget) level = 'over';
    else if (budget && logged >= budget * 0.8) level = 'warn';

    var pillClass = risk.level === 'danger' ? 'pill-danger'
      : risk.level === 'warn' ? 'pill-warn'
        : risk.level === 'done' ? 'pill-ok' : 'pill-muted';

    return '<div class="row' + (t.done ? ' done' : '') + '">' +
      '<input type="checkbox" style="width:auto;flex:none" ' + (t.done ? 'checked' : '') +
      ' data-action="toggle-task" data-id="' + t.id + '" aria-label="Mark complete">' +
      '<span class="grow">' +
      '<span class="title">' + esc(t.title) + '</span>' +
      '<span class="row-meta">' +
      (showProject && p ? '<span class="pill pill-muted"><span class="dot" style="background:' + esc(p.color) + ';vertical-align:-1px;margin-right:4px"></span>' + esc(p.name) + '</span>' : '') +
      (risk.label ? '<span class="pill ' + pillClass + '">' + esc(risk.label) + '</span>' : '') +
      '<span class="muted tiny mono">' + fmtDur(logged) + (budget ? ' of ' + esc(t.estimateH) + 'h' : ' logged') + '</span>' +
      '</span></span>' +
      (budget ? '<span class="task-budget"><span class="' + barClass(level) + '"><span style="width:' + pct + '%"></span></span></span>' : '<span class="task-budget"></span>') +
      '<span class="btn-row">' +
      (t.done ? '' : (isRunning
        ? '<button class="btn btn-primary btn-sm" data-action="stop-timer">Stop</button>'
        : '<button class="btn btn-sm" data-action="start-timer" data-id="' + t.id + '">Start</button>')) +
      '<button class="btn btn-ghost btn-sm" data-action="add-entry" data-id="' + t.id + '" title="Log time manually">+ time</button>' +
      '<button class="btn btn-ghost btn-sm" data-action="edit-task" data-id="' + t.id + '" title="Edit task">Edit</button>' +
      '</span></div>';
  }

  /* --- time log --- */

  function viewLog() {
    var entries = state.entries.slice().sort(function (a, b) { return b.start - a.start; });

    var html = '<div class="page-head"><div><h1>Time log</h1>' +
      '<p class="muted sub">Every entry, newest first</p></div></div>';

    if (!entries.length) {
      return html + '<div class="empty"><h3>No time logged yet</h3>' +
        '<p>Start a timer on a task, or log time by hand with <strong>+ time</strong>.</p></div>';
    }

    // Group by calendar day so a week reads like a timesheet.
    var groups = {};
    entries.forEach(function (e) {
      var key = toISO(new Date(e.start));
      (groups[key] = groups[key] || []).push(e);
    });

    Object.keys(groups).sort().reverse().forEach(function (key) {
      var dayEntries = groups[key];
      var total = dayEntries.reduce(function (sum, e) { return sum + entryMs(e); }, 0);
      var label = key === todayISO()
        ? 'Today'
        : fromISO(key).toLocaleDateString(undefined, { weekday: 'long', month: 'short', day: 'numeric' });

      html += '<div class="card"><div class="card-head"><h2>' + esc(label) + '</h2>' +
        '<span class="mono muted">' + fmtDur(total) + '</span></div><div class="list">';

      html += dayEntries.map(function (e) {
        var t = task(e.taskId);
        var p = project(e.projectId);
        return '<div class="row">' +
          '<span class="dot" style="background:' + esc(p ? p.color : '#999') + '"></span>' +
          '<span class="grow"><span class="title">' + esc(t ? t.title : 'Deleted task') + '</span>' +
          '<span class="row-meta"><span class="muted tiny">' + esc(p ? p.name : '—') + ' · ' +
          fmtDateTime(e.start) + (e.end ? ' – ' + new Date(e.end).toLocaleTimeString(undefined, { hour: 'numeric', minute: '2-digit' }) : ' · running') + '</span>' +
          (e.note ? '<span class="muted tiny">“' + esc(e.note) + '”</span>' : '') +
          '</span></span>' +
          '<span class="mono">' + fmtDur(entryMs(e)) + '</span>' +
          '<span class="btn-row">' +
          (e.end ? '<button class="btn btn-ghost btn-sm" data-action="edit-entry" data-id="' + e.id + '">Edit</button>' : '') +
          '<button class="btn btn-ghost btn-sm btn-danger" data-action="delete-entry" data-id="' + e.id + '">Delete</button>' +
          '</span></div>';
      }).join('');

      html += '</div></div>';
    });

    return html;
  }

  /* ---------------------------------------------------------------- dialogs */

  var dialogEl = document.getElementById('dialog');
  var dialogForm = document.getElementById('dialog-form');
  var dialogSubmit = null;

  function openDialog(opts) {
    dialogSubmit = opts.onSubmit;
    dialogForm.innerHTML = '<h2>' + esc(opts.title) + '</h2>' +
      opts.fields.map(fieldHTML).join('') +
      '<div class="dialog-actions">' +
      (opts.deleteAction
        ? '<button type="button" class="btn btn-ghost btn-danger" style="margin-right:auto" data-action="' +
          esc(opts.deleteAction) + '" data-id="' + esc(opts.deleteId) + '">Delete</button>'
        : '') +
      '<button type="button" class="btn" data-action="close-dialog">Cancel</button>' +
      '<button type="submit" class="btn btn-primary">' + esc(opts.submitLabel || 'Save') + '</button>' +
      '</div>';
    dialogEl.showModal();
    var first = dialogForm.querySelector('input, select, textarea');
    if (first) first.focus();
  }

  function fieldHTML(f) {
    if (f.row) return '<div class="field-row">' + f.row.map(fieldHTML).join('') + '</div>';
    var label = '<label for="f-' + f.name + '">' + esc(f.label) +
      (f.hint ? ' <span class="hint">' + esc(f.hint) + '</span>' : '') + '</label>';
    var input;
    if (f.type === 'select') {
      input = '<select id="f-' + f.name + '" name="' + f.name + '">' + f.options.map(function (o) {
        return '<option value="' + esc(o.value) + '"' + (String(o.value) === String(f.value) ? ' selected' : '') + '>' + esc(o.label) + '</option>';
      }).join('') + '</select>';
    } else if (f.type === 'textarea') {
      input = '<textarea id="f-' + f.name + '" name="' + f.name + '">' + esc(f.value || '') + '</textarea>';
    } else {
      input = '<input id="f-' + f.name + '" name="' + f.name + '" type="' + (f.type || 'text') + '"' +
        ' value="' + esc(f.value == null ? '' : f.value) + '"' +
        (f.placeholder ? ' placeholder="' + esc(f.placeholder) + '"' : '') +
        (f.required ? ' required' : '') +
        (f.step ? ' step="' + esc(f.step) + '"' : '') +
        (f.min != null ? ' min="' + esc(f.min) + '"' : '') + '>';
    }
    return '<div class="field">' + label + input + '</div>';
  }

  dialogForm.addEventListener('submit', function (event) {
    event.preventDefault();
    var data = {};
    new FormData(dialogForm).forEach(function (value, key) { data[key] = value; });
    var handler = dialogSubmit;
    dialogEl.close();
    if (handler) handler(data);
  });

  function projectDialog(existing) {
    var p = existing || {};
    openDialog({
      title: existing ? 'Edit project' : 'New project',
      submitLabel: existing ? 'Save changes' : 'Create project',
      fields: [
        { name: 'name', label: 'Project name', value: p.name, required: true, placeholder: 'Website redesign' },
        { name: 'client', label: 'Client or team', hint: '(optional)', value: p.client },
        {
          row: [
            { name: 'estimateH', label: 'Hour budget', hint: '(optional)', type: 'number', step: '0.25', min: '0', value: p.estimateH, placeholder: '40' },
            { name: 'dueDate', label: 'Due date', hint: '(optional)', type: 'date', value: p.dueDate }
          ]
        },
        {
          name: 'color', label: 'Colour', type: 'select', value: p.color || PALETTE[state.projects.length % PALETTE.length],
          options: PALETTE.map(function (c, i) { return { value: c, label: ['Blue', 'Teal', 'Pink', 'Amber', 'Purple', 'Sky', 'Orange', 'Green'][i] }; })
        }
      ],
      onSubmit: function (data) {
        if (!data.name.trim()) return;
        if (existing) {
          Object.assign(existing, {
            name: data.name.trim(),
            client: data.client.trim(),
            estimateH: data.estimateH ? Number(data.estimateH) : null,
            dueDate: data.dueDate || null,
            color: data.color
          });
        } else {
          state.projects.push({
            id: uid(),
            name: data.name.trim(),
            client: data.client.trim(),
            estimateH: data.estimateH ? Number(data.estimateH) : null,
            dueDate: data.dueDate || null,
            color: data.color,
            archived: false,
            createdAt: Date.now()
          });
        }
        save();
        render();
        toast(existing ? 'Project updated' : 'Project created');
      }
    });
  }

  function taskDialog(existing, presetProjectId) {
    var t = existing || {};
    var options = state.projects.filter(function (p) { return !p.archived; })
      .map(function (p) { return { value: p.id, label: p.name }; });
    if (!options.length) {
      toast('Add a project first.');
      return projectDialog(null);
    }
    openDialog({
      title: existing ? 'Edit task' : 'New task',
      submitLabel: existing ? 'Save changes' : 'Add task',
      deleteAction: existing ? 'delete-task' : null,
      deleteId: existing ? existing.id : null,
      fields: [
        { name: 'title', label: 'Task', value: t.title, required: true, placeholder: 'Draft the homepage copy' },
        { name: 'projectId', label: 'Project', type: 'select', value: t.projectId || presetProjectId || options[0].value, options: options },
        {
          row: [
            { name: 'estimateH', label: 'Time to allow', hint: 'hours', type: 'number', step: '0.25', min: '0', value: t.estimateH, placeholder: '3' },
            { name: 'dueDate', label: 'Due date', hint: '(optional)', type: 'date', value: t.dueDate }
          ]
        },
        { name: 'notes', label: 'Notes', hint: '(optional)', type: 'textarea', value: t.notes }
      ],
      onSubmit: function (data) {
        if (!data.title.trim()) return;
        if (existing) {
          Object.assign(existing, {
            title: data.title.trim(),
            projectId: data.projectId,
            estimateH: data.estimateH ? Number(data.estimateH) : null,
            dueDate: data.dueDate || null,
            notes: data.notes.trim()
          });
          // Keep already-logged entries pointing at the right project.
          state.entries.forEach(function (e) {
            if (e.taskId === existing.id) e.projectId = existing.projectId;
          });
        } else {
          state.tasks.push({
            id: uid(),
            projectId: data.projectId,
            title: data.title.trim(),
            notes: data.notes.trim(),
            estimateH: data.estimateH ? Number(data.estimateH) : null,
            dueDate: data.dueDate || null,
            done: false,
            createdAt: Date.now(),
            completedAt: null
          });
        }
        save();
        render();
        toast(existing ? 'Task updated' : 'Task added');
      }
    });
  }

  function entryDialog(existing, taskId) {
    var e = existing;
    var when = e ? new Date(e.start) : new Date();
    var durationH = e ? Math.round((entryMs(e) / HOUR) * 100) / 100 : 1;

    openDialog({
      title: e ? 'Edit time entry' : 'Log time',
      submitLabel: e ? 'Save changes' : 'Log it',
      fields: [
        {
          row: [
            { name: 'date', label: 'Date', type: 'date', value: toISO(when), required: true },
            { name: 'time', label: 'Started at', type: 'time', value: pad(when.getHours()) + ':' + pad(when.getMinutes()), required: true }
          ]
        },
        { name: 'hours', label: 'Hours worked', type: 'number', step: '0.25', min: '0', value: durationH, required: true },
        { name: 'note', label: 'Note', hint: '(optional)', value: e ? e.note : '', placeholder: 'What did you do?' }
      ],
      onSubmit: function (data) {
        var hours = Number(data.hours);
        if (!(hours > 0)) return toast('Enter more than zero hours.');
        var timeBits = String(data.time).split(':');
        var start = fromISO(data.date);
        start.setHours(Number(timeBits[0]) || 0, Number(timeBits[1]) || 0, 0, 0);
        var startMs = start.getTime();

        if (e) {
          e.start = startMs;
          e.end = startMs + hoursToMs(hours);
          e.note = data.note.trim();
        } else {
          var t = task(taskId);
          if (!t) return;
          state.entries.push({
            id: uid(),
            taskId: taskId,
            projectId: t.projectId,
            start: startMs,
            end: startMs + hoursToMs(hours),
            note: data.note.trim()
          });
        }
        save();
        render();
        toast(e ? 'Entry updated' : 'Logged ' + fmtDur(hoursToMs(hours)));
      }
    });
  }

  /* ----------------------------------------------------------------- actions */

  var ACTIONS = {
    'new-project': function () { projectDialog(null); },
    'edit-project': function (el) { projectDialog(project(el.dataset.id)); },

    'delete-project': function (el) {
      var p = project(el.dataset.id);
      if (!p) return;
      var count = tasksOf(p.id).length;
      if (!confirm('Delete "' + p.name + '"' + (count ? ' and its ' + count + ' task(s) and logged time' : '') + '? This cannot be undone.')) return;
      state.tasks = state.tasks.filter(function (t) { return t.projectId !== p.id; });
      state.entries = state.entries.filter(function (e) { return e.projectId !== p.id; });
      state.projects = state.projects.filter(function (x) { return x.id !== p.id; });
      save();
      location.hash = '#/projects';
      render();
      toast('Project deleted');
    },

    'toggle-archive': function (el) {
      var p = project(el.dataset.id);
      if (!p) return;
      p.archived = !p.archived;
      save();
      render();
      toast(p.archived ? 'Project archived' : 'Project restored');
    },

    'new-task': function (el) { taskDialog(null, el.dataset.project); },
    'edit-task': function (el) { taskDialog(task(el.dataset.id)); },

    'toggle-task': function (el) {
      var t = task(el.dataset.id);
      if (!t) return;
      t.done = !t.done;
      t.completedAt = t.done ? Date.now() : null;
      // Finishing a task you are timing should stop the clock too.
      var running = runningEntry();
      if (t.done && running && running.taskId === t.id) stopTimer(true);
      save();
      render();
    },

    'delete-task': function (el) {
      var t = task(el.dataset.id);
      if (!t) return;
      var logged = loggedForTask(t.id);
      if (!confirm('Delete "' + t.title + '"' + (logged ? ' and the ' + fmtDur(logged) + ' logged against it' : '') + '? This cannot be undone.')) return;
      if (dialogEl.open) dialogEl.close();
      state.entries = state.entries.filter(function (e) { return e.taskId !== t.id; });
      state.tasks = state.tasks.filter(function (x) { return x.id !== t.id; });
      save();
      render();
      toast('Task deleted');
    },

    'start-timer': function (el) { startTimer(el.dataset.id); },
    'stop-timer': function () { stopTimer(false); },

    'add-entry': function (el) { entryDialog(null, el.dataset.id); },
    'edit-entry': function (el) {
      var entry = state.entries.find(function (x) { return x.id === el.dataset.id; });
      if (entry) entryDialog(entry);
    },
    'delete-entry': function (el) {
      if (!confirm('Delete this time entry?')) return;
      state.entries = state.entries.filter(function (x) { return x.id !== el.dataset.id; });
      save();
      render();
      toast('Entry deleted');
    },

    'close-dialog': function () { dialogEl.close(); },
    'load-sample': function () { loadSample(); }
  };

  document.addEventListener('click', function (event) {
    var el = event.target.closest('[data-action]');
    if (!el) return;
    var fn = ACTIONS[el.dataset.action];
    if (!fn) return;
    // Checkboxes fire their own change; let anchors inside cards not navigate.
    if (el.tagName !== 'INPUT') event.preventDefault();
    event.stopPropagation();
    fn(el);
  });

  /* ------------------------------------------------------------ export/import */

  document.getElementById('btn-export').addEventListener('click', function () {
    var blob = new Blob([JSON.stringify(state, null, 2)], { type: 'application/json' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = 'time-budget-' + todayISO() + '.json';
    a.click();
    URL.revokeObjectURL(url);
    toast('Exported');
  });

  document.getElementById('btn-import').addEventListener('click', function () {
    document.getElementById('import-file').click();
  });

  document.getElementById('import-file').addEventListener('change', function (event) {
    var file = event.target.files[0];
    if (!file) return;
    var reader = new FileReader();
    reader.onload = function () {
      try {
        var data = JSON.parse(reader.result);
        if (!data || !Array.isArray(data.projects)) throw new Error('Not a Time Budget export');
        if (!confirm('Replace everything currently tracked with this file?')) return;
        state = { version: 1, projects: data.projects, tasks: data.tasks || [], entries: data.entries || [] };
        save();
        render();
        toast('Data imported');
      } catch (err) {
        toast('That file could not be read.');
      }
    };
    reader.readAsText(file);
    event.target.value = '';
  });

  /* ------------------------------------------------------------------- toast */

  var toastEl = document.getElementById('toast');
  var toastTimer = null;

  function toast(message) {
    toastEl.textContent = message;
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toastEl.hidden = true; }, 2600);
  }

  /* ------------------------------------------------------------- sample data */

  function loadSample() {
    if (state.projects.length && !confirm('Replace what you have with sample data?')) return;
    var now = Date.now();
    var soon = toISO(new Date(now + 4 * DAY));
    var projectDue = toISO(new Date(now + 9 * DAY));
    var past = toISO(new Date(now - 1 * DAY));
    var later = toISO(new Date(now + 18 * DAY));

    var p1 = { id: uid(), name: 'Website redesign', client: 'Acme Co', estimateH: 50, dueDate: projectDue, color: PALETTE[0], archived: false, createdAt: now };
    var p2 = { id: uid(), name: 'Q4 reporting', client: 'Internal', estimateH: 20, dueDate: later, color: PALETTE[1], archived: false, createdAt: now };

    var t1 = { id: uid(), projectId: p1.id, title: 'Homepage wireframes', estimateH: 8, dueDate: past, notes: '', done: false, createdAt: now, completedAt: null };
    var t2 = { id: uid(), projectId: p1.id, title: 'Build the component library', estimateH: 16, dueDate: soon, notes: '', done: false, createdAt: now, completedAt: null };
    var t3 = { id: uid(), projectId: p1.id, title: 'Content audit', estimateH: 4, dueDate: null, notes: '', done: true, createdAt: now, completedAt: now };
    var t4 = { id: uid(), projectId: p2.id, title: 'Pull the sales numbers', estimateH: 3, dueDate: later, notes: '', done: false, createdAt: now, completedAt: null };

    state = {
      version: 1,
      projects: [p1, p2],
      tasks: [t1, t2, t3, t4],
      entries: [
        { id: uid(), taskId: t1.id, projectId: p1.id, start: now - 2 * DAY, end: now - 2 * DAY + 5 * HOUR, note: 'First pass' },
        { id: uid(), taskId: t1.id, projectId: p1.id, start: now - DAY, end: now - DAY + 4.5 * HOUR, note: 'Revisions after feedback' },
        { id: uid(), taskId: t2.id, projectId: p1.id, start: now - 3 * HOUR, end: now - 0.5 * HOUR, note: 'Buttons and forms' },
        { id: uid(), taskId: t3.id, projectId: p1.id, start: now - 5 * DAY, end: now - 5 * DAY + 3 * HOUR, note: '' }
      ]
    };
    save();
    location.hash = '#/dashboard';
    render();
    toast('Sample data loaded');
  }

  /* -------------------------------------------------------------------- boot */

  // Tick the running clock without re-rendering (which would eat focus).
  setInterval(function () {
    var running = runningEntry();
    document.querySelectorAll('[data-live-clock]').forEach(function (el) {
      el.textContent = fmtClock(Date.now() - Number(el.dataset.liveClock));
    });
    if (running) {
      document.title = fmtClock(entryMs(running)) + ' · Time Budget';
    }
  }, 1000);

  window.addEventListener('hashchange', render);
  // A timer left running in another tab should not be double-counted here.
  window.addEventListener('storage', function (event) {
    if (event.key === KEY) { state = load(); render(); }
  });

  render();
})();
