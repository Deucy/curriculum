/* The child's side of the companion.

   Three things here are deliberate and worth not "tidying away" later:

   1. Every question is spoken aloud. At five, reading the question is
      harder than answering it, so the voice is not a nice-to-have - it is
      what makes the app usable at all. The browser's speech synthesis
      works offline using the voices already installed on the machine.

   2. Response time is measured from when the question finishes being
      spoken, not from when it appears. Timing from paint would just
      measure how long the sentence took to read out.

   3. A wrong answer shows the right one, says it, and moves on. No buzzer,
      no score deduction, no retry loop. The item is already scheduled to
      come back in a few minutes; that is where the learning happens. */

const state = {
  sessionId: null,
  items: [],
  index: 0,
  results: [],
  shownAt: 0,
  answered: false,
  learnerName: "friend",
};

const el = (id) => document.getElementById(id);
const screens = ["start", "question", "done"];

function show(name) {
  screens.forEach((s) => {
    el("screen-" + s).classList.toggle("active", s === name);
  });
}

/* ---- speech ------------------------------------------------------- */

let voice = null;

function pickVoice() {
  const voices = window.speechSynthesis ? speechSynthesis.getVoices() : [];
  if (!voices.length) return;
  // Prefer a local English voice. Remote voices need the network, which
  // this app deliberately does not use.
  voice =
    voices.find((v) => v.localService && /^en/i.test(v.lang)) ||
    voices.find((v) => /^en/i.test(v.lang)) ||
    voices[0];
}

if (window.speechSynthesis) {
  pickVoice();
  speechSynthesis.onvoiceschanged = pickVoice;
}

function speak(text, onDone) {
  if (!window.speechSynthesis || !text) {
    if (onDone) onDone();
    return;
  }
  speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(text);
  if (voice) utterance.voice = voice;
  utterance.rate = 0.9;   // a shade slower than default, for young ears
  utterance.pitch = 1.05;
  let finished = false;
  const finish = () => {
    if (finished) return;
    finished = true;
    if (onDone) onDone();
  };
  utterance.onend = finish;
  utterance.onerror = finish;
  // Some browsers never fire onend for short utterances; do not let the
  // timer for the question hang on it.
  setTimeout(finish, Math.min(9000, 1200 + text.length * 90));
  speechSynthesis.speak(utterance);
}

/* ---- api ---------------------------------------------------------- */

async function post(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  return response.json();
}

/* ---- session flow -------------------------------------------------- */

async function startSession() {
  const data = await post("/api/session/start", {});
  if (data.error || !data.items || !data.items.length) {
    el("greeting").textContent = "Nothing to practise right now!";
    return;
  }
  state.sessionId = data.session_id;
  state.items = data.items;
  state.index = 0;
  state.results = [];
  state.learnerName = data.learner_name || "friend";
  renderProgress();
  show("question");
  askCurrent();
}

function renderProgress() {
  const bar = el("progress");
  bar.innerHTML = "";
  state.items.forEach((_, i) => {
    const pip = document.createElement("span");
    pip.className = "pip";
    if (i < state.results.length) {
      pip.classList.add(state.results[i] ? "done" : "missed");
    } else if (i === state.index) {
      pip.classList.add("current");
    }
    bar.appendChild(pip);
  });
}

function askCurrent() {
  const item = state.items[state.index];
  if (!item) return finishSession("finished");

  state.answered = false;
  el("feedback").className = "feedback";
  el("feedback").innerHTML = "";
  el("prompt").textContent = item.prompt;

  // Counting dots, when the item calls for them.
  const dots = el("dots");
  dots.innerHTML = "";
  dots.hidden = !item.dots;
  for (let i = 0; i < (item.dots || 0); i++) {
    const d = document.createElement("span");
    d.className = "dot";
    dots.appendChild(d);
  }

  const choices = el("choices");
  const typed = el("typed");
  choices.innerHTML = "";

  if (item.item_type === "choice" && item.choices.length) {
    typed.hidden = true;
    choices.hidden = false;
    item.choices.forEach((option) => {
      const button = document.createElement("button");
      button.className = "choice";
      button.textContent = option;
      button.addEventListener("click", () => submit(option, button));
      choices.appendChild(button);
    });
  } else {
    choices.hidden = true;
    typed.hidden = false;
    const input = el("typed-input");
    input.value = "";
    input.type = item.item_type === "number" ? "tel" : "text";
    el("keypad").hidden = item.item_type !== "number";
    if (item.item_type === "number") buildKeypad();
    // Do not steal focus on a touch device - the on-screen keyboard
    // covering the question is worse than one extra tap.
    if (!("ontouchstart" in window)) input.focus();
  }

  renderProgress();
  // Start the clock only once he has actually heard the question.
  state.shownAt = performance.now();
  speak(item.speech || item.prompt, () => {
    state.shownAt = performance.now();
  });
}

function buildKeypad() {
  const pad = el("keypad");
  if (pad.dataset.built) return;
  pad.innerHTML = "";
  ["1", "2", "3", "4", "5", "6", "7", "8", "9", "←", "0", "✓"].forEach((key) => {
    const button = document.createElement("button");
    button.textContent = key;
    button.addEventListener("click", () => {
      const input = el("typed-input");
      if (key === "←") input.value = input.value.slice(0, -1);
      else if (key === "✓") el("typed-submit").click();
      else input.value += key;
    });
    pad.appendChild(button);
  });
  pad.dataset.built = "1";
}

async function submit(response, button) {
  if (state.answered) return;
  state.answered = true;

  const item = state.items[state.index];
  const elapsed = Math.round(performance.now() - state.shownAt);

  document.querySelectorAll(".choice").forEach((b) => (b.disabled = true));

  const result = await post("/api/answer", {
    session_id: state.sessionId,
    item_key: item.item_key,
    response: response,
    response_ms: elapsed,
    position: state.index,
  });

  state.results.push(!!result.correct);
  renderProgress();

  const feedback = el("feedback");
  feedback.classList.add("show");

  if (result.correct) {
    if (button) button.classList.add("chosen-right");
    feedback.classList.add("right");
    feedback.textContent = pick(["Yes! ✓", "That's it! ✓", "Well done! ✓", "Perfect! ✓"]);
    speak(pick(["Yes!", "That's it!", "Well done!"]));
  } else {
    if (button) button.classList.add("chosen-wrong");
    feedback.classList.add("wrong");
    feedback.innerHTML =
      "Not quite — it was <strong>" + escapeHtml(result.correct_answer) + "</strong>." +
      (result.hint ? '<span class="hint">' + escapeHtml(result.hint) + "</span>" : "");
    // Mark the right option so he sees it, not just reads it.
    document.querySelectorAll(".choice").forEach((b) => {
      if (b.textContent === result.correct_answer) b.classList.add("reveal");
    });
    speak("Not quite. It was " + result.correct_answer + ".");
  }

  const pause = result.correct ? 1100 : 2600;
  setTimeout(() => {
    state.index += 1;
    if (result.fatigue && result.fatigue.fatigued) {
      // He is tiring. Stop on a whole number of questions rather than
      // pushing to the end of the round.
      finishSession(result.fatigue.reason);
    } else if (state.index >= state.items.length) {
      finishSession("finished");
    } else {
      askCurrent();
    }
  }, pause);
}

async function finishSession(reason) {
  const summary = await post("/api/session/end", {
    session_id: state.sessionId,
    reason: reason,
  });

  const correct = summary.correct || 0;
  const total = summary.items || 0;
  const ratio = total ? correct / total : 0;
  const starCount = Math.max(1, Math.min(5, Math.round(ratio * 5)));

  el("stars").textContent = "⭐".repeat(starCount);
  el("tally").textContent = total
    ? "You got " + correct + " out of " + total + "."
    : "See you next time!";

  const title =
    reason === "accuracy_drop" || reason === "slowdown"
      ? "Great effort — let's stop there"
      : pick(["Nice work!", "Brilliant!", "You did it!", "Great job!"]);
  el("done-title").textContent = title;

  show("done");
  speak(title + " You got " + correct + " out of " + total + ".");
}

/* ---- curiosity ----------------------------------------------------- */

function openAsk() {
  el("ask-modal").classList.add("show");
  el("ask-answer").hidden = true;
  el("ask-text").value = "";
  el("ask-text").hidden = false;
  el("ask-send").hidden = false;
  setTimeout(() => el("ask-text").focus(), 50);
}

function closeAsk() {
  el("ask-modal").classList.remove("show");
  if (window.speechSynthesis) speechSynthesis.cancel();
}

async function sendQuestion() {
  const text = el("ask-text").value.trim();
  if (!text) return;
  const data = await post("/api/ask", { text: text });
  const answer = el("ask-answer");
  answer.textContent = data.answer || "";
  answer.hidden = false;
  el("ask-text").hidden = true;
  el("ask-send").hidden = true;
  speak(data.answer || "");
}

/* ---- helpers ------------------------------------------------------- */

function pick(list) {
  return list[Math.floor(Math.random() * list.length)];
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text == null ? "" : String(text);
  return div.innerHTML;
}

/* ---- wiring -------------------------------------------------------- */

el("start-button").addEventListener("click", startSession);
el("again-button").addEventListener("click", startSession);
el("replay").addEventListener("click", () => {
  const item = state.items[state.index];
  if (item) speak(item.speech || item.prompt);
});
el("typed-submit").addEventListener("click", () => {
  const value = el("typed-input").value.trim();
  if (value) submit(value, null);
});
el("typed-input").addEventListener("keydown", (event) => {
  if (event.key === "Enter") el("typed-submit").click();
});
["ask-open", "ask-open-start", "ask-open-done"].forEach((id) => {
  const button = el(id);
  if (button) button.addEventListener("click", openAsk);
});
el("ask-send").addEventListener("click", sendQuestion);
el("ask-close").addEventListener("click", closeAsk);
el("ask-modal").addEventListener("click", (event) => {
  if (event.target === el("ask-modal")) closeAsk();
});

fetch("/api/dashboard")
  .then((r) => r.json())
  .then((d) => {
    if (d && d.learner_name) {
      state.learnerName = d.learner_name;
      el("greeting").textContent = "Hello, " + d.learner_name + "!";
    }
  })
  .catch(() => {});
