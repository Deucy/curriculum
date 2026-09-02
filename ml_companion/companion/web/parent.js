/* Parent dashboard.

   The chart is hand-built SVG rather than a charting library, because the
   whole app is meant to run with nothing installed and no network - and a
   single line with a hover layer is not worth a dependency you cannot
   fetch offline anyway. */

const el = (id) => document.getElementById(id);
let DATA = null;

const DOMAIN_LABELS = {
  math: "Numbers",
  reading: "Reading",
  spelling: "Spelling",
  custom: "School work",
};

const STATUS = {
  mastered: { mark: "●", label: "Mastered" },
  getting_there: { mark: "◐", label: "Getting there" },
  learning: { mark: "○", label: "Learning" },
  locked: { mark: "–", label: "Not yet unlocked" },
};

/* ---- helpers ------------------------------------------------------- */

function text(tag, className, content) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (content !== undefined) node.textContent = content;
  return node;
}

function percent(value) {
  return Math.round((value || 0) * 100) + "%";
}

function formatDate(seconds) {
  return new Date(seconds * 1000).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
  });
}

function formatSeconds(ms) {
  if (ms == null) return "—";
  return (ms / 1000).toFixed(1) + "s";
}

async function post(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  return response.json();
}

/* ---- headline ------------------------------------------------------ */

function renderHeadline(data) {
  const s = data.summary;
  el("page-title").textContent = data.learner_name + "'s progress";
  el("hero").textContent = s.skills_mastered + " of " + s.skills_total;
  el("hero-label").textContent = "skills mastered";

  const tiles = [
    {
      label: "Practice streak",
      value: s.streak_days + (s.streak_days === 1 ? " day" : " days"),
      sub: s.streak_days ? "keep it going" : "no sessions yet",
    },
    {
      label: "Overall accuracy",
      value: s.total_attempts ? percent(s.accuracy) : "—",
      sub: s.total_attempts + " answers so far",
    },
    {
      label: "Due for review",
      value: String(s.due_now),
      sub: "facts ready to come back",
    },
    {
      label: "Sessions",
      value: String(s.sessions),
      sub: "finished rounds",
    },
  ];

  const container = el("tiles");
  container.innerHTML = "";
  tiles.forEach((t) => {
    const tile = text("div", "tile");
    tile.appendChild(text("div", "label", t.label));
    tile.appendChild(text("div", "value", t.value));
    tile.appendChild(text("div", "sub", t.sub));
    container.appendChild(tile);
  });
}

/* ---- accuracy chart ------------------------------------------------ */

const SVG_NS = "http://www.w3.org/2000/svg";

function svgEl(name, attrs) {
  const node = document.createElementNS(SVG_NS, name);
  Object.entries(attrs || {}).forEach(([k, v]) => node.setAttribute(k, v));
  return node;
}

function renderChart(sessions) {
  const area = el("chart-area");
  area.innerHTML = "";

  // Oldest first, and only sessions with answers in them.
  const points = sessions
    .filter((s) => s.n_items > 0)
    .slice()
    .reverse()
    .map((s) => ({
      date: s.started_at,
      accuracy: s.n_correct / s.n_items,
      items: s.n_items,
      correct: s.n_correct,
    }));

  if (points.length < 2) {
    area.appendChild(
      text("p", "empty", "Two finished sessions and this chart appears.")
    );
    el("chart-table").innerHTML = "";
    return;
  }

  // A fixed viewBox scaled by CSS, rather than a pixel width derived from
  // the point count - otherwise a short history renders a narrow chart
  // marooned in the left half of a wide panel.
  const width = 980;
  const height = 260;
  const pad = { top: 16, right: 20, bottom: 34, left: 78 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const x = (i) =>
    pad.left + (points.length === 1 ? plotW / 2 : (i / (points.length - 1)) * plotW);
  const y = (value) => pad.top + plotH - value * plotH;

  const svg = svgEl("svg", {
    class: "chart",
    width: width,
    height: height,
    viewBox: `0 0 ${width} ${height}`,
    role: "img",
    "aria-label":
      "Accuracy for each finished session, oldest on the left. " +
      "The numbers are also available as a table below.",
  });

  // Gridlines and y ticks at 0, 50, 82 (the target), 100.
  [0, 0.5, 0.82, 1].forEach((value) => {
    svg.appendChild(
      svgEl("line", {
        class: "grid",
        x1: pad.left,
        x2: pad.left + plotW,
        y1: y(value),
        y2: y(value),
        "stroke-dasharray": value === 0.82 ? "4 4" : "",
      })
    );
    const tick = svgEl("text", {
      class: "tick",
      x: pad.left - 8,
      y: y(value) + 4,
      "text-anchor": "end",
    });
    // The target is named on its own axis tick rather than floated inside
    // the plot, where it collided with the last data point.
    tick.textContent =
      Math.round(value * 100) + "%" + (value === 0.82 ? " target" : "");
    svg.appendChild(tick);
  });

  svg.appendChild(
    svgEl("line", {
      class: "axis",
      x1: pad.left,
      x2: pad.left + plotW,
      y1: y(0),
      y2: y(0),
    })
  );

  // First and last date only - a tick per session collides fast.
  [0, points.length - 1].forEach((i) => {
    const tick = svgEl("text", {
      class: "tick",
      x: x(i),
      y: height - 12,
      "text-anchor": i === 0 ? "start" : "end",
    });
    tick.textContent = formatDate(points[i].date);
    svg.appendChild(tick);
  });

  const path = points
    .map((p, i) => (i === 0 ? "M" : "L") + x(i) + " " + y(p.accuracy))
    .join(" ");
  svg.appendChild(svgEl("path", { class: "line", d: path }));

  const crosshair = svgEl("line", {
    class: "crosshair",
    y1: pad.top,
    y2: pad.top + plotH,
    opacity: 0,
  });
  svg.appendChild(crosshair);

  points.forEach((p, i) => {
    svg.appendChild(
      svgEl("circle", { class: "marker", cx: x(i), cy: y(p.accuracy), r: 5 })
    );
  });

  // Hit targets are wider than the markers so hovering is forgiving.
  const tooltip = el("tooltip");
  points.forEach((p, i) => {
    const band = plotW / points.length;
    const hit = svgEl("rect", {
      class: "hit",
      x: x(i) - band / 2,
      y: pad.top,
      width: band,
      height: plotH,
    });
    const showTip = () => {
      crosshair.setAttribute("x1", x(i));
      crosshair.setAttribute("x2", x(i));
      crosshair.setAttribute("opacity", 1);
      tooltip.innerHTML = "";
      tooltip.appendChild(text("div", "tt-title", formatDate(p.date)));
      tooltip.appendChild(
        text("div", "tt-row", percent(p.accuracy) + " — " + p.correct + " of " + p.items)
      );
      const box = svg.getBoundingClientRect();
      tooltip.style.left = box.left + window.scrollX + x(i) + 14 + "px";
      tooltip.style.top = box.top + window.scrollY + y(p.accuracy) - 10 + "px";
      tooltip.classList.add("show");
    };
    const hideTip = () => {
      crosshair.setAttribute("opacity", 0);
      tooltip.classList.remove("show");
    };
    hit.addEventListener("mouseenter", showTip);
    hit.addEventListener("mousemove", showTip);
    hit.addEventListener("mouseleave", hideTip);
    svg.appendChild(hit);
  });

  area.appendChild(svg);
  renderChartTable(points);
}

function renderChartTable(points) {
  const host = el("chart-table");
  host.innerHTML = "";
  const table = text("table", "data");
  const head = document.createElement("tr");
  ["Session", "Answered", "Correct", "Accuracy"].forEach((label) => {
    head.appendChild(text("th", null, label));
  });
  table.appendChild(head);
  points.forEach((p) => {
    const row = document.createElement("tr");
    row.appendChild(text("td", null, formatDate(p.date)));
    row.appendChild(text("td", null, String(p.items)));
    row.appendChild(text("td", null, String(p.correct)));
    row.appendChild(text("td", null, percent(p.accuracy)));
    table.appendChild(row);
  });
  host.appendChild(table);
}

/* ---- skills -------------------------------------------------------- */

function meterFor(mastery) {
  const meter = text("div", "meter");
  meter.setAttribute("role", "img");
  meter.setAttribute("aria-label", percent(mastery) + " mastery");
  const fill = document.createElement("span");
  fill.style.width = Math.max(2, Math.round(mastery * 100)) + "%";
  // Sequential ramp: darker as mastery rises. Magnitude only - the state
  // is spelled out in the badge beside it.
  const step =
    mastery >= 0.9 ? "--m-650" :
    mastery >= 0.7 ? "--m-550" :
    mastery >= 0.5 ? "--m-450" :
    mastery >= 0.3 ? "--m-350" : "--m-250";
  fill.style.background = "var(" + step + ")";
  meter.appendChild(fill);
  return meter;
}

function badgeFor(status) {
  const spec = STATUS[status] || STATUS.learning;
  const badge = text("span", "badge " + status);
  badge.appendChild(text("span", "mark", spec.mark));
  badge.appendChild(text("span", null, spec.label));
  return badge;
}

function renderSkills(skills) {
  const host = el("skills");
  host.innerHTML = "";

  ["math", "reading", "spelling", "custom"].forEach((domain) => {
    const rows = skills.filter((s) => s.domain === domain);
    if (!rows.length) return;

    host.appendChild(text("h3", "domain-title", DOMAIN_LABELS[domain] || domain));

    const table = text("table", "data");
    const head = document.createElement("tr");
    ["Skill", "Mastery", "State", "Practised", "Speed"].forEach((label, i) => {
      const th = text("th", i >= 3 ? "hide-narrow" : null, label);
      head.appendChild(th);
    });
    table.appendChild(head);

    rows.forEach((skill) => {
      const row = document.createElement("tr");

      const nameCell = document.createElement("td");
      nameCell.appendChild(text("div", "skill-name", skill.title));
      nameCell.appendChild(text("div", "skill-blurb", skill.blurb));
      row.appendChild(nameCell);

      const meterCell = document.createElement("td");
      if (skill.status === "locked") {
        // A locked skill's "mastery" is just the model's prior, not
        // progress. Drawing a bar for it reads as "15% of the way there"
        // on something he has never been shown.
        meterCell.appendChild(text("span", "empty", "—"));
      } else {
        const holder = text("div", "row");
        holder.style.marginTop = "0";
        holder.appendChild(meterFor(skill.mastery));
        holder.appendChild(text("span", null, percent(skill.mastery)));
        meterCell.appendChild(holder);
      }
      row.appendChild(meterCell);

      const stateCell = document.createElement("td");
      stateCell.appendChild(badgeFor(skill.status));
      row.appendChild(stateCell);

      const seen = skill.n_right + skill.n_wrong;
      row.appendChild(
        text("td", "hide-narrow",
          seen ? seen + " answers · " + skill.seen_items + "/" + skill.pool_size + " facts"
               : "—")
      );

      const speed = skill.median_ms
        ? formatSeconds(skill.median_ms) + (skill.is_fluent ? " · fluent" : " · still working")
        : "—";
      row.appendChild(text("td", "hide-narrow", speed));

      table.appendChild(row);
    });

    host.appendChild(table);
  });
}

function renderAttention(attention) {
  const host = el("attention");
  host.innerHTML = "";
  if (!attention.length) {
    host.appendChild(
      text("p", "empty",
        "Nothing is stuck. Anything he is finding hard will show up here.")
    );
    return;
  }
  attention.forEach((skill) => {
    const item = text("div", "attention-item");
    item.appendChild(text("div", "skill-name", skill.title));
    const seen = skill.n_right + skill.n_wrong;
    item.appendChild(
      text("div", "skill-blurb",
        seen + " answers, " + percent(skill.n_right / Math.max(1, seen)) +
        " right — the model still puts mastery at " + percent(skill.mastery) +
        ". Worth sitting with him on this one.")
    );
    host.appendChild(item);
  });
}

/* ---- questions ------------------------------------------------------ */

function renderQuestions(questions) {
  const host = el("questions");
  host.innerHTML = "";
  if (!questions.length) {
    host.appendChild(text("p", "empty", "He has not asked anything yet."));
    return;
  }

  questions.forEach((q) => {
    const item = text("div", "question");
    item.appendChild(text("div", "q-text", q.text));

    const waiting = q.needs_parent && !q.answered_at;
    const meta = text("div", "q-meta",
      new Date(q.asked_at * 1000).toLocaleString() +
      (waiting ? " · waiting for you"
               : q.answered_at ? " · you answered this"
               : " · answered from the fact bank"));
    item.appendChild(meta);

    if (q.reply && !waiting) {
      item.appendChild(text("div", "q-reply", q.reply));
    }
    if (q.parent_answer) {
      item.appendChild(text("div", "q-reply", "You said: " + q.parent_answer));
    }

    if (waiting) {
      const box = document.createElement("textarea");
      box.placeholder = "Write what you told him, so it is not lost…";
      box.style.marginTop = "8px";
      const row = text("div", "row");
      const save = text("button", "action ghost", "Save answer");
      save.addEventListener("click", async () => {
        if (!box.value.trim()) return;
        await post("/api/question/answer", { id: q.id, answer: box.value });
        load();
      });
      row.appendChild(save);
      item.appendChild(box);
      item.appendChild(row);
    }

    host.appendChild(item);
  });
}

/* ---- custom lists ---------------------------------------------------- */

function renderCustomLists(lists) {
  const host = el("custom-lists");
  host.innerHTML = "";
  if (!lists.length) {
    host.appendChild(text("p", "empty", "No school work added yet."));
    return;
  }
  lists.forEach((list) => {
    const item = text("div", "attention-item");
    const count = list.kind === "quiz"
      ? list.questions.length + " questions"
      : list.words.length + " words";
    item.appendChild(text("div", "skill-name", list.title));
    item.appendChild(text("div", "skill-blurb", list.kind + " · " + count));
    const row = text("div", "row");
    const remove = text("button", "action danger", "Remove");
    remove.addEventListener("click", async () => {
      await post("/api/custom/delete", { id: list.id });
      load();
    });
    row.appendChild(remove);
    item.appendChild(row);
    host.appendChild(item);
  });
}

function parseWords(raw) {
  return raw
    .split(/[\n,]/)
    .map((w) => w.trim())
    .filter(Boolean);
}

function parseQuiz(raw) {
  return raw
    .split("\n")
    .map((line) => line.split("|").map((part) => part.trim()))
    .filter((parts) => parts.length >= 2 && parts[0] && parts[1])
    .map((parts) => ({
      q: parts[0],
      a: parts[1],
      choices: parts[2] ? parts[2].split(",").map((c) => c.trim()).filter(Boolean) : [],
    }));
}

/* ---- model info ------------------------------------------------------ */

function renderModel(model) {
  const host = el("model-info");
  host.innerHTML = "";
  const rows = [
    ["Skills with parameters fitted to him", model.skills_with_fitted_params],
    ["Answers until the next automatic re-fit", model.attempts_until_refit],
    ["Forgetting curve · base", model.recall_weights.bias.toFixed(3)],
    ["Forgetting curve · per correct answer", model.recall_weights.sqrt_right.toFixed(3)],
    ["Forgetting curve · per wrong answer", model.recall_weights.sqrt_wrong.toFixed(3)],
    ["Forgetting curve · mastered bonus", model.recall_weights.mastered.toFixed(3)],
    ["External answerer for open questions", model.external_answerer ? "on" : "off (fully offline)"],
  ];
  rows.forEach(([label, value]) => {
    host.appendChild(text("dt", null, label));
    host.appendChild(text("dd", null, String(value)));
  });
}

/* ---- load ------------------------------------------------------------ */

async function load() {
  const response = await fetch("/api/dashboard");
  DATA = await response.json();
  renderHeadline(DATA);
  renderChart(DATA.recent_sessions || []);
  renderAttention(DATA.attention || []);
  renderSkills(DATA.skills || []);
  renderQuestions(DATA.questions || []);
  renderCustomLists(DATA.custom_lists || []);
  renderModel(DATA.model);
  el("learner-name").value = DATA.learner_name;
  el("data-note").textContent =
    "Everything — his answers, the models, his questions — is stored in " +
    DATA.data_dir +
    " on this computer. Nothing is sent anywhere. Delete that folder and it is gone.";
}

/* ---- wiring ---------------------------------------------------------- */

el("toggle-table").addEventListener("click", () => {
  const table = el("chart-table");
  const button = el("toggle-table");
  const hidden = table.hasAttribute("hidden");
  if (hidden) table.removeAttribute("hidden");
  else table.setAttribute("hidden", "");
  button.setAttribute("aria-expanded", String(hidden));
  button.textContent = hidden ? "Hide the numbers" : "Show the numbers";
});

el("list-kind").addEventListener("change", () => {
  const isQuiz = el("list-kind").value === "quiz";
  el("quiz-field").hidden = !isQuiz;
  el("words-field").hidden = isQuiz;
});

el("save-list").addEventListener("click", async () => {
  const kind = el("list-kind").value;
  const payload = {
    title: el("list-title").value.trim(),
    kind: kind,
  };
  if (kind === "quiz") payload.questions = parseQuiz(el("list-quiz").value);
  else payload.words = parseWords(el("list-words").value);

  const result = await post("/api/custom/save", payload);
  const status = el("save-status");
  if (result.error) {
    status.textContent = result.error;
    return;
  }
  status.textContent = "Saved — it is in the rotation from his next session.";
  el("list-title").value = "";
  el("list-words").value = "";
  el("list-quiz").value = "";
  load();
  setTimeout(() => (status.textContent = ""), 4000);
});

el("save-name").addEventListener("click", async () => {
  await post("/api/settings", { learner_name: el("learner-name").value });
  el("name-status").textContent = "Saved.";
  setTimeout(() => (el("name-status").textContent = ""), 2500);
  load();
});

el("refit").addEventListener("click", async () => {
  el("refit-status").textContent = "Fitting…";
  const result = await post("/api/refit", {});
  const fitted = (result.skills_fitted || []).length;
  el("refit-status").textContent =
    fitted || result.recall_fitted
      ? "Re-fit " + fitted + " skill(s)" +
        (result.recall_fitted ? " and the forgetting curve." : ".")
      : "Not enough history yet — keep practising.";
  load();
});

load();
