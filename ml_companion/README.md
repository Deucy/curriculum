# Learning Companion

An adaptive learning companion for a 5–7 year old. It learns how *he*
learns — what he knows, what he is about to forget, and what he is ready
for next — and builds each short practice session around that.

It runs entirely on your computer. No internet, no accounts, no
dependencies to install. His answers, the models fitted to him, and the
questions he asks never leave the machine.

```bash
cd ml_companion
python3 run.py
```

That is the whole setup. It opens a browser at `http://127.0.0.1:8777`.
Python 3.10 or newer, and nothing else — no `pip install`, no build step.

- **Child view** — `http://127.0.0.1:8777/`
- **Parent dashboard** — `http://127.0.0.1:8777/parent`

---

## What it does

Every question is **read aloud** using the voices already on your computer,
because at five, reading the question is harder than answering it. Buttons
are large, wrong answers are never punished, and sessions are about twelve
questions — short enough to end while he still wants more.

It covers four things:

| | |
|---|---|
| **Numbers** | counting, reading numerals, comparing, addition and subtraction to 20, doubles, number bonds to ten, missing addends, skip counting |
| **Reading** | letter sounds, first sounds, rhyming, sounding out short words, the three Dolch sight-word lists |
| **Spelling** | typing short words and sight words from hearing them |
| **School work** | this week's spelling list or topic questions, added by you |

Plus a **Curiosity Journal**: a big "I have a question" button he can press
at any time. More on that below, including what it honestly cannot do.

---

## The machine learning

Three models, all fitted to your son's own data, all running locally. None
of this is a language model; it is the classical educational-measurement
toolkit, which is the right tool for this job and small enough to run in
plain Python.

### 1. Knowledge tracing — *what does he know?*

**Bayesian Knowledge Tracing** ([Corbett & Anderson, 1995][bkt]). For each
skill it maintains the probability that he has genuinely learned it,
updating after every answer through a model that accounts for the two ways
a child's answers mislead you: **slipping** (knows it, taps wrong) and
**guessing** (doesn't know it, picks right).

Four parameters per skill — prior, learn rate, slip, guess. They start at
hand-picked defaults tuned for a young child on a touchscreen, and are
then **re-fit to his own answer history** by coarse-to-fine grid search
once a skill has enough observations. When they are re-fit, his whole
history is replayed under the new parameters rather than carried forward,
so the estimate always corresponds to one coherent model.

### 2. Forgetting — *when should he see it again?*

**Half-life regression** ([Settles & Meeder, 2016][hlr]). Recall decays as
`2^(-elapsed / half_life)`, and the half-life is itself learned:
`half_life = 2^(θ·x)` over a few features — successes, failures, whether
the skill is mastered — fitted by gradient descent on his actual review
history.

One deliberate departure from the paper: the half-life error term is
measured in **log space**. A half-life ranges from fifteen minutes to a
year, so squared error on the raw value is dominated entirely by the long
end, and a single badly-predicted month-long interval drives the weights
hard negative. In log space "predicted 1 day, actually 2" counts the same
as "predicted 100 days, actually 200", which is the right notion of
wrongness. The published formulation did not converge here; this one does.

Items come back when predicted recall drops to about **0.88** — well before
he would actually fail them. Catching a fact on the way down is much
cheaper than re-teaching it.

### 3. Fluency and fatigue — *does he really know it?*

Accuracy alone flatters a young child. Answering 7 + 5 correctly in nine
seconds means counting up from seven; answering in one second means the
fact is retrieved. So response times are modelled too, and a **slow correct
answer moves the mastery estimate only part of the way**. Without this, a
child who counts on his fingers reads as fluent.

The same signal watches for fatigue within a session — a fall in accuracy
or a marked slowdown ends the session early on a good note, because a tired
child's wrong answers teach the model things about him that are not true.

### Putting it together — choosing the next question

Each session is assembled from every item he could be shown, scored by all
three models:

- **Opens with a win.** The first two questions are ones he is very likely
  to get right.
- **Aims just below comfortable** — a predicted success rate around 0.82.
  Adult systems target lower; for a young child, willingness is worth more
  than information gain.
- **Half review, a quarter new, the rest at target difficulty.**
- **Interleaved** — consecutive questions come from different skills, which
  beats blocked practice for retention. The ordering provably hits the
  minimum possible number of same-skill repeats.
- **Prerequisites are respected.** Skills form a graph; nothing unlocks
  before its foundations are solid.

### What "mastered" means

Mastery requires **both** high confidence *and* real coverage — he must
have met a fair sample of a skill's facts, not just answered six in a row.
Half the pool, floor of eight, ceiling of thirty.

This is load-bearing. Without it a four-answer streak marked an 89-item
skill "mastered", and because the engine stops introducing new items from a
mastered skill, coverage could then never grow past the streak that
triggered it. Confidence without coverage is a claim the data does not
support.

---

## The Curiosity Journal — and its honest limit

He can ask anything, at any point, and nothing he asks is ever dropped.

**A fully offline program cannot answer arbitrary questions.** There is no
language model here, so "why do we have shadows?" cannot be answered out of
nowhere. What happens instead:

1. The question is matched against a curated bank of things children this
   age actually ask — the sky, rain, dinosaurs, teeth, volcanoes, why he
   has to sleep. Matching weights each word by how *distinctive* it is, so
   "rainbow" is decisive on its own while "cold" never is.
2. Anything it cannot answer is saved, he is told so warmly, and it lands
   in **your** queue on the dashboard — a running list of exactly what your
   son is curious about, waiting for you.

If you later want machine answers for the unmatched ones, there is exactly
one hook — `curiosity.set_answerer()` — that takes any callable and gets
first refusal on every question. Nothing else changes. Until you do that,
no question text leaves the machine.

---

## Adding his school work

On the dashboard, under **School work**. Three kinds:

- **Spelling** — he hears the word and types it
- **Reading** — he hears the word and picks it out of four
- **Questions** — your own question, answer, and three wrong options

They become real skills immediately: same knowledge model, same forgetting
curve, same sessions. They are also given priority in the new-material
queue, because this week's spelling list is time-sensitive in a way the
addition table is not.

Stored as plain JSON in `~/.learning_companion/custom_content.json`, so you
can edit it in any text editor if that is faster.

---

## Privacy

Everything lives in `~/.learning_companion/` — one SQLite file and one JSON
file. The server binds to `127.0.0.1`, so it is reachable from this
computer and from nowhere else: not from another machine on your wifi, not
from the internet.

Back it up by copying that folder. Delete his data by deleting it.

The **correct answer is never sent to the browser** — the page posts back
what he tapped and the server grades it. That keeps the answer key out of
reach of a child who works out how to open developer tools, which happens
sooner than you would think.

---

## Running the tests

```bash
python3 -m unittest discover -s ml_companion/tests -v
```

136 tests, standard library only. They cover the three models (including
parameter recovery on synthetic learners), the item pools, the session
policy, the full answer loop against a real database, and the HTTP layer
against a real socket.

Several encode bugs found during development and worth keeping fixed:

- two skills sharing an `item_key` would share one forgetting curve
- a "mastered" skill that stopped teaching itself before it was covered
- an added spelling list that never reached a session
- listen-and-choose items whose printed instruction contained the answer
  (asking a child to find the word *find* under the words "Find the word")

---

## Known characteristics

**The forgetting model is approximate at the extremes.** On synthetic
learners it recovers half-lives within roughly a factor of two at the long
end, partly because "number of successes" and "is mastered" are correlated
features. This is absorbed by reviewing at 0.88 predicted recall rather
than at the half-life: measured effective recall at review time stays
between 0.78 and 0.91 across fast, typical and slow forgetters. It is worth
knowing about before trusting a specific predicted interval.

**Reading is tested by ear, not by eye.** Real reading means looking at a
word and saying it, and grading that needs speech recognition — a
microphone and, realistically, audio leaving the house. So the voice says
the word and he picks it from four written options. That genuinely tests
sound-to-print mapping, which is the skill that matters at this age, but it
is not the same as hearing him read aloud. Do that part yourself.

**It is a companion, not a teacher.** It rehearses and schedules; it does
not explain a concept he has never met. The dashboard's "Worth a look"
section exists to tell you where to sit down with him.

---

## Layout

```
ml_companion/
├── run.py                     start here
├── companion/
│   ├── config.py              paths, session shape, tuning constants
│   ├── db.py                  SQLite schema and accessors
│   ├── engine.py              the loop: ask → record → update → reschedule
│   ├── server.py              local HTTP server and JSON API
│   ├── models/
│   │   ├── bkt.py             Bayesian Knowledge Tracing + parameter fitting
│   │   ├── recall.py          half-life regression
│   │   ├── fluency.py         response-time and fatigue models
│   │   └── selector.py        session assembly policy
│   ├── content/
│   │   ├── skills.py          the skill graph and prerequisites
│   │   ├── items.py           what a practice item is
│   │   ├── math_gen.py        number item pools
│   │   ├── reading.py         phonics, sight-word and spelling pools
│   │   ├── wordlists.py       Dolch lists, CVC families, letter sounds
│   │   ├── custom.py          your school-work lists
│   │   └── curiosity.py       question capture, fact bank, parent queue
│   └── web/                   the two pages
└── tests/
```

[bkt]: https://doi.org/10.1007/BF01099821
[hlr]: https://aclanthology.org/P16-1174/

Word lists are the Dolch lists (Edward Dolch, 1936), long out of copyright.
