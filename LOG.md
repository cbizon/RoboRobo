# Log

Changes to RoboRobo, newest first, with the program that prompted each.
When a program needs something done by hand, decide whether it's general;
if it is, it goes here first and reaches the program through `program sync`.

## 2026-12-03 (jobs on the Mac)

sequel: L0019 needs baselines from the 1998 C code at three 2D conditions.
Hatteras builds abort within 1 to 69 cycles there; the Mac pilot (Apple
clang) completed all three. Line runs are pods on Sterling, which can't
reach the Mac.

- A second host kind, `pull`: `[hosts.mac]` in `program.toml`. `program
  submit --host mac` checks the job as for Hatteras and queues it in the
  service. Named `mac`, since `where: local` in `budgets.yaml` already
  means the machine a run is on.
- `roborobo agent --host mac` on the Mac polls the service, checks out the
  recorded commits (from git bundles the service makes, so nothing has to
  be pushed), runs the job and reports back. It authenticates with a token
  of its own, through `kubectl port-forward`; the API stays inside the
  cluster.
- Outputs stay on the Mac (the Sterling volume is nearly full); the agent
  sends the manifest and the small files, so `program jobs` records the
  job as it does a Slurm job. `program fetch` asks the agent for the rest.
- While the agent is away, queued jobs wait and `program jobs` and the
  dashboard say so. A job that fails, overruns or is running when the
  agent stops is reported FAILED or TIMEOUT, not retried.
  `program cancel` works on Mac jobs.
- `program submit` refuses a registration with no `host`, on every host.
  Before, a registration without one let a job go to any host.

## 2026-11-29 (a job is recorded once)

sequel: L0018 and L0019 ran at the same time and each ran `program jobs`.
Both recorded the same 13 ended jobs of L0019, each on its own branch with
its own artifact id. L0018 merged first; L0019's job records then conflicted
with main's, its merge was aborted and the line paused with a finished run
nobody could see.

- `program jobs` in a line's worktree looks only at that line's jobs, and
  says how many of other lines' it left. The service, in the program's
  clone, still records every job.
- One `program jobs` at a time reads and updates the job files (a lock in
  the data folder's `jobs/`), so two at once can't both find a job
  unrecorded.

## 2026-11-29 (ids lead somewhere)

Chris, reading L0009's pinned algorithm: "thoroughly impenetrable... all
those D's and E's. If we are going to have them then they have to be links
to something. Nobody is going to remember hundreds of Es and Ds."

- Every experiment, decision and data folder has a page on the dashboard:
  what an experiment expected, did and found; what a decision chose, why,
  and what else was possible.
- Their ids link to those pages wherever they are written, with what the
  thing is on hover. That now includes rendered documents (pinned files,
  progress notes, design documents), which had no links at all.
- A line's page lists its experiments, under More.
- The brief: ids are references, not explanations. Say the thing, then the
  id once in parentheses; no ranges of ids, commit hashes or worktree paths
  in prose. A pinned file shows the thing as it stands, not its change log.

## 2026-11-30 (a run may correct what it just wrote)

- L0013's run wrote two decisions with a schema mistake and fixed them in
  a later commit of the same run; the append-only check called that
  rewriting the ledger and paused the line. On a line's branch, records
  that have not reached main are the run's work in progress and may be
  corrected. Everything main holds must still be there, and once merged,
  main's history protects the records like any other.

## 2026-12-02 (where it stands is a synthesis; next holds no questions)

Chris, reading L0019: "Where it stands" had become a list that was only
ever added to (21 statements, 5,000 characters, growing every run), and
"Next" held four questions for him that weren't in the questions.

- The brief: `state` is a synthesis, at most six statements of top-level
  findings and points of current interest, rewritten as a whole each run;
  detail and history go to progress notes. The earlier rule (keep a
  statement word for word) had made runs only add. `next` is the plan,
  with no questions: what the line waits on the scientist for is a
  question in the summary, asked again once if it predates carried
  questions.
- The checker makes a finding of a state that only grows or holds detail,
  and of a question left in `next`.

## 2026-12-02 (stop a line only when the scientist is needed)

Chris: "this process is still far far too brittle." In a day, lines were
stopped by a push that Start overtook, settings read before main was taken
in, another line's half-written folder, a title 18 characters too long, and
a pod slow to start. Almost any surprise stopped a line, mostly over what
wasn't its doing or would have mended itself.

- What a run leaves uncommitted is saved on the line's branch, at the end
  of the run or found at the start of the next, instead of stopping it.
- Rendered files out of date in a line's worktree aren't the line's doing
  and no longer fail its check.
- Anything else that keeps a run's work out of main is handed to the line's
  next run to fix ("Fixing its last run" on the dashboard), and the work
  merges once it is fixed. A line stops only when the scientist is needed
  (their files or their approval), on a conflict with main, or when two runs
  in a row couldn't fix the same thing.
- A discussion no longer commits and pushes from the Mac: it gives the
  final text to paste into the line's page, the one way an instruction
  reaches a line.
- The tests run in parallel: about four minutes instead of eighteen.

## 2026-12-02 (an instruction no run was given, and no one could see)

- Chris wrote L0023's instruction in a discussion, pushed it and pressed
  Start a minute later. The Start reached the service before the push did,
  so the run began without the instruction, and the instruction then waited
  for a second Start. The page didn't show it either: it counted as new
  only what was written after the last run began.
- Start now takes in what was pushed before it does anything, and the page
  counts as new whatever no run has been given.

## 2026-12-02 (a running line's folder stopped two other lines)

- Resumed, L0019 and L0023 had their earlier work merged into main, and
  the check on main found an unrecorded run folder: L0016's, half written
  by its run in progress. The data check now leaves a folder alone while
  the line it belongs to is running (the service's database says which);
  that line's own check records it when the run ends.
- A checker wrote a finding title of 178 characters, over the 160 the
  schema allowed, and L0021's merge failed on it. A long sentence is a
  style problem, not a broken record: the limit is now 300.

## 2026-12-02 (agent pods waiting for room)

- Two runs failed because their pods didn't start within 5 minutes. The
  namespace on Sterling is shared, and its scratch-disk quota leaves room
  for about five agent pods while the other programs' pods run; another
  program's nightly job took some of it. A pod the quota refuses now waits
  up to 45 minutes for room; one that is created but doesn't start waits 10.

## 2026-12-02 (five lines stopped after a settings change)

- After Chris raised worker_minutes to 120, five of sequel's lines were
  stopped as "needs fixing": "CLAUDE.md differs from RoboRobo's template".
  A run read its settings from the line's worktree before main was merged
  into it, so a branch older than the change ran with the old limit, and
  its check rendered the brief from the old settings, which no longer
  matched the files the merge had brought. Settings are read again after
  the merge, and the check after a run reads them as they are then.

## 2026-12-01 (a question is asked once)

- Every run could ask five questions and re-asked the ones still
  unanswered, because only the latest run's questions were shown: 27
  questions on Nov 30, 21 on Dec 1. A question now stays on the line's
  page from the run that asked it until it is answered or the line closes
  it (`questions_closed` in the summary), so a run asks only what is new,
  two at most. The service tells each run which of its questions are
  still open, so it doesn't repeat them.

## 2026-12-01 (changing one setting was brittle)

Chris raised a line's time limit from 60 to 120 minutes: one line of
program.toml, ten commands, four failures, and a `program sync` that
quietly rendered CLAUDE.md from an old RoboRobo branch left checked out
beside the program, dropping two of the agents' rules.

- `program sync`, `approve` and `apply` change nothing unless this RoboRobo
  has everything its main branch has, and say how to update it.
- `sync` shows what it will change and wants a yes before it removes text.
- `approve` checks first (your files committed, level with the remote, not
  a line's worktree) and says what is missing, in a sentence, not a
  traceback. A push refused at the last moment leaves no approval behind.
- `program apply` does the whole "I edited my files" sequence: pull,
  re-render, commit, approve, push.
- `program settings` prints every setting in force and whether it is
  written in program.toml or is the default.
- The limits the agent is told (minutes per run, runs per day, gap between
  runs) are rendered from the settings, so changing one changes the
  instructions.

## 2026-12-01 (answering a line that is running)

Chris: "If there is a line with questions but that is already running, is
it safe to answer? Will the answers get to the next run? Why is there a
start button if the line is already running?"

- A line's page was drawn once and left open: it kept offering Start, and
  the old state, after its line had begun running. The state and the bar
  now follow the line every twenty seconds, without touching what is being
  typed.
- While a line runs, its page says that what is saved goes to the next run,
  and the bar's button is "Run again after this": the answers are taken as
  soon as the run in progress ends, without coming back to press Start.
- Start on a running line says so, instead of "starts within a minute".

## 2026-12-01 (saving an answer took minutes)

Chris: "I type a few words, hit save answer and have to wait minutes
before I can answer the second question."

- Drawing the dashboard took 141 seconds on the service: about 150 git
  calls, each walking the history for one file, on a slow volume. Commit
  times and a pinned file's versions now come from one walk of main's
  history, kept until HEAD moves.
- Every action redrew everything before answering. It now redraws the home
  page and the lines it touched; the rest waits for the next look.
- Saving an answer committed and pushed while holding the repository, and
  asked for a look, so the next answer waited for that look. What the
  scientist says is now kept in the service's database, shown at once, and
  filed into the line's instruction file at the next look; saving asks for
  no look, since nothing runs until Start. Start and Resume don't wait on
  the repository either.

## 2026-12-01 (a model per line)

- Chris: "is it possible to set the model per line? L0009 is struggling
  and I'd like to set it to fable." A line can carry a `model`, which
  replaces the `--model` of the program's agent command for that line's
  worker. Only a record by the scientist counts, so a line can't choose
  its own; the checker keeps the program's model, so the work is still
  checked independently. Set from the line's page, under More.

## 2026-11-30 (branches under their parent)

- Chris couldn't tell that L0013 gathers the results of five other lines:
  the home page listed lines flat, and a line's parent and branches were
  small print under More. The home page now lists every line once, each
  followed by its branches indented under it, below a summary of who is in
  which state. A line's page names its parent under the title and lists
  its branches, with each one's state, before "Where it stands".

## 2026-11-30 (branch a new line from the dashboard)

- Opening a line meant instructing its parent, waiting for that run to
  propose it, then approving it. A line's page now has "Branch a new line
  from this one": name, what it is for, what closes it, and optionally
  something to pin. The line is the scientist's, active at once, with the
  parent set, and its definition saved as its first instruction for Start.

## 2026-11-30 (where it stands, as bullets, with what changed)

- Chris: "Where it stands" reads as a list but didn't look like one, and
  nothing showed what the latest run changed. The state is shown as
  bullets (its own lines, or its sentences), and a statement that wasn't
  in the state before the latest run is marked new.
- The brief asks for `state` as one statement per line, kept word for word
  while it still holds, so the marks mean something.

## 2026-11-30 (ids are handed out, and held to)

- Twice in a day two lines registered the same experiment number. The
  service has handed out ids since Nov 24, but an agent would take one and
  count on from it by hand, landing on the number another line had just
  been given. The service now notes which line each id went to, and
  `program check` in a line's run refuses any new id the line wasn't
  handed, so the run renumbers it before it can reach main.
- `program next-id E --count N` hands out several at once.

## 2026-11-30 (a branch that wasn't a line)

- A run left a branch named `line/L0019-submitted-1b74491`. The service
  listed every `line/*` branch as a line with unmerged work, failed on the
  name, and crashed at every start, leaving that run unfinished. Only
  `line/L####` is a line's branch.

## 2026-11-30 (an experiment number used twice)

- L0009 and L0020, running at once, both registered E0166; one of the
  agents took its number without `program next-id`. L0020's jobs had
  ended and their data was recorded on main under that number before it
  was noticed. An artifact's `updated` record may now correct the
  experiment and line it belongs to, so the data could follow L0020's
  experiment to a new number without rewriting main.
- A line now always merges into main with a merge commit, never a
  fast-forward, so main's history holds a run as one step.

## 2026-11-30 (runs a restart left behind)

- Two of sequel's runs were in progress when the service restarted on
  Nov 30; their records never got an end, and the dashboard showed both
  lines as running for ever. On starting, the service marks such runs
  ended, with the reason.
- sequel's checker left a `checker/` folder in the data folder, which
  failed the check and paused L0019, though that is where its
  instructions send its scratch. The check now leaves `checker/` alone.

## 2026-11-30 (a long run holds nothing else back)

Chris: "so I need to let all runs finish before starting any new ones".
He did: the service started lines in a batch and did nothing else until
the whole batch had ended, so one long run held up every Start, every
ended job, every push and every update.

- Runs go on in the background. Each look records the runs that have
  finished (merging each into main as it ends), syncs, collects events,
  and starts a line into any free slot; a finishing run asks for a look.
- A line with a run in progress keeps its new events until that run ends,
  and its half-done branch is not merged.
- An update of RoboRobo waits for the runs in progress and starts nothing
  new meanwhile, so it always gets its turn.
- A line that is due but has no slot says so.

## 2026-11-30 (waiting on you, with jobs running)

- A line with open questions and jobs computing read only "Waiting on
  you". It now also carries a badge with its jobs, and says "Has 2
  questions for you" when it isn't actually stopped; "Waiting on you" is
  kept for a line that won't run until Start.

## 2026-11-29 (what "waiting on jobs" meant)

- Chris read "Waiting on 20 jobs" and "Queued" as jobs stuck in the
  cluster's queue. They meant the opposite: the line's jobs are computing
  and its agent is idle until one ends; "queued" was the agent's next run.
  The states now say so: "20 jobs on hatteras: 19 running, 1 pending",
  "Next agent run queued", and the home page groups them separately.

## 2026-11-29 (jobs that died before they started)

- Eleven of sequel's one-core Hatteras jobs failed within five seconds
  with "OpenBLAS error: Memory allocation still failed": the library
  started a thread per core of the node, each taking memory, inside a
  4 GB limit. Every job script now holds the math libraries' threads to
  the cores the job asked for; a host's `env` can still override.

## 2026-11-29 (pages in seconds)

- Drawing the dashboard verified the ledger's whole git history three
  times over: about 40 of 46 seconds on sequel, on every look and after
  every button. Pages now read the records without that; `program check`
  and the service's checks still verify the history.

## 2026-11-29 (the checker's wall of text)

Chris: "The checker agent produces a wall of text. Is this a problem with
the checker not taking a breath or bad presentation?" Both.

- The page ran the review's paragraphs together. Record text now keeps its
  paragraph breaks, and a review shows its first paragraph with the rest
  folded.
- A review has `findings` (title, detail, what to do) and `checked` (what
  holds), and its `summary` is the verdict in two to four sentences.
  The page shows findings as separate cards; the home page counts them.

## 2026-11-25 (a line starts defined)

Chris: "when we start a line we need to make sure we get a clear
definition of the line as well as setting up pins."

- An `open` record carries the line's `purpose`, `closes_when` and its
  `pinned` items (or why nothing is pinned).
- A proposed line can't be made active without a purpose. Its page lists
  what it is for, what closes it and what it will always show, marks what
  isn't said yet, and takes the purpose from the scientist if the agent
  gave none.

## 2026-11-25 (pinned items: what a line always shows)

Chris: "on L0009 the thing that keeps changing is the algorithm. So there
should be an artifact that is the pseudocode for the current algorithm,
with a previous/next so I can see how it evolves. For the phase diagrams,
the phase diagram."

- A line record can carry `pinned` items (slug, title, what it must show).
  Each is one file, `lines/<line>/pinned/<slug>.<md|txt|svg|png|jpg>`, that
  the line rewrites in place whenever what it shows changes.
- Earlier versions come from the file's git history, not from dated copies:
  nothing extra to record, and a version can't be forgotten. The dashboard
  shows the latest on the line's page, above its latest run, and a page per
  version with earlier/later links and what the commit said changed.
- Pin and Unpin are dashboard actions (under More on a line's page); the
  agent can pin too. Unpinning deletes nothing.

## 2026-11-24 (the dashboard, rethought around one line's story)

Chris: answering on the front page had no context; answered boxes stayed
and the answers vanished; nothing said whether a line would run; a line's
"question" was a mnemonic for a lost conversation; no word from the checker.

- The home page is a list. Lines are grouped by state (stopped, waiting on
  you, running, queued, idle), each with what it is for and what happens
  next. Nothing is answered there.
- A line's page reads top to bottom: its state in a sentence, what it is
  for, where it stands, its latest run with the checker's view (or "not
  checked" and why), your turn, earlier runs. The rest is under More.
- Each question sits with its context and collapses to "You answered" once
  answered, matched against the line's instruction file. A bar fixed to the
  foot of the window says what is saved and holds Start, the only thing
  that runs the line.
- Lines have a `purpose`: the agent's plain account of what the line is
  for. The scientist's own words stay as the `question`, quoted under it.
- The agent's replies and the checker's verdicts are labelled as whose
  they are. Instruction entries are timed to the second.

## 2026-11-24 (dashboard buttons that did nothing)

- The dashboard asked for its token in a browser pop-up. Some browsers
  block those without saying so, and then a button did nothing at all. The
  token is now asked for in a field next to the button, once per browser.
- Buttons are filled so they read as buttons, and say "Sending…" once pressed.
- The answer boxes said an answer starts the line; since the Start button
  it doesn't, and they now say so.

## 2026-11-24 (PROGRAM.md when lines run together)

- `PROGRAM.md` merges with git's union driver, like the ledger: every line
  adds a section under "Current state", so two lines running at once
  always collided there and one was paused. The service's prompt asks a
  run to add its own section and not rewrite another line's text.
- L0020's Nov 24 run had recorded its data folder as A0172 in its own pod
  while the service gave A0172 to a job; it was merged by hand as A0174.
  `program record` has taken its ids from the service since #34.

## 2026-11-24 (the first parallel runs)

- Three lines ran at once for the first time and all three were paused by
  checks that assumed one line at a time.
- The data folder is shared, so one line's new run folder failed another
  line's check before its record had been merged. A run folder of an
  experiment a checkout hasn't registered is now noted, not a problem: the
  line that registered it answers for it in its own check.
- The append-only rule compared files byte for byte, but when a line takes
  in main, git's union merge can put main's records among the line's. A
  merge commit must now keep every earlier line, in any position; ordinary
  commits must still extend the file exactly.
- `program record` is forwarded from agent pods to the service, so the
  artifact ids of lines running at once come from one place.

## 2026-11-24 (Start, and a state for every line)

- Chris: answering on the dashboard started a run at once, while a Discuss
  thread left a file to push that ran later; and with several questions it
  may take him hours to answer them all. Now nothing the scientist writes
  starts a run. Answers and instructions, from the dashboard or a Discuss
  thread, collect in `lines/<line>/instruction.md` (held events), and a
  Start button says the line is ready: it runs next, whatever its daily
  limit or gap, with everything said since its last run.
- While a line has unstarted instructions, its automatic runs (a job
  ending, a timer, a challenge) wait too, so a run doesn't start on half of
  what the scientist meant to say. Start with no new instruction runs the
  line from its progress notes.
- The Discuss thread appends to the same instruction file and commits it;
  the scientist pushes (agents can't push from the program's folder) and
  presses Start. Dated instruction files still start their lines when
  pushed, for writing to several lines at once.
- Every line has a state badge: Running, Asks you N questions, Ready when
  you are, Starting, Queued (with why), Waiting on N jobs, Stopped: needs
  fixing, Idle, or its status if it isn't active.

## 2026-11-23 (dashboard: feedback, closing lines, all lines)

- Chris instructed a line from the dashboard and saw nothing change. Now
  an action redraws the pages at once and sends the browser back to where
  the form was, with a banner saying what was done; it also wakes the
  service, which looks immediately instead of at its next poll.
- A line's row and page show the scientist's latest instruction and what
  has happened to it: recorded, waiting to start, being worked on by a
  run, or answered by one.
- A line's page can close, pause or reopen the line. Closing and pausing
  need a comment, saved as the scientist's note on the line, so the
  record says why.
- The lines table has every line; paused, closed, dropped and proposed
  ones are hidden behind a toggle the browser remembers.

## 2026-11-23 (dashboard: terms, links, what's next)

- Chris, reading the dashboard: the language is dense ("what's an
  impulse-step method?"), L0009 should be a link, clusterlifter.md is
  mentioned on the first page but not linked, the answer box is squeezed,
  and L0001 says what was done but not what's next or what would close it.
- Wherever record text is shown, a term or alias from `terms.jsonl` gets
  its definition on hover and links to a new terms page; a line's id (and
  its name, as written) links to the line's page; a document's path or
  file name links to its page.
- Lines gain `next` and `closes_when`. The dashboard shows both for every
  line ("not recorded" until a run supplies them) with the lines it came
  from, branches into and feeds. The brief asks for them with every state
  update, and for every name used in a state, headline, answer or
  question to be defined in `terms.jsonl`.
- Answer and instruction boxes are full width; a line's page has an answer
  box under each question.

## 2026-11-23 (the service locked its own database)

- The service crashed with "database is locked" whenever a cluster job
  ended in a look that had also added an event: recording the job takes a
  ledger id from the service's database on a second connection, while the
  first still held the uncommitted event. It now commits before recording
  jobs. Unseen until the first job ended after ids moved to the database
  (Nov 23), then a crash loop.

## 2026-11-23 (acting from the dashboard)

- With a dashboard token (`ROBOROBO_DASHBOARD_TOKEN`, a Kubernetes secret
  only the scientist and the service hold) the dashboard has actions:
  make a proposed line active or drop it, answer a question or instruct a
  line, resume a paused program or line. The page asks for the token once
  and keeps it in the browser; it is never written into the page. Agent
  pods can reach the page but not the token. Without a token the page is
  read-only, as before.
- An answer or instruction is appended to `lines/<line>/instruction.md`,
  newest last, which starts the line: no separate "answers" mechanism.
- Actions commit to the program's clone under the same lock as the
  service's own commits, merges and pushes.
- A line's worktree takes in `main` before each check. On Nov 23 Chris
  approved a `program.toml` change while L0020 ran; its worktree didn't
  have it, the check failed there, and the line was paused with good work
  unmerged.
- Finished work left on a line's branch is merged at the next look (a run
  whose line was paused after it, or a service stopped mid-merge).

## 2026-11-23 (room for parallel lines on Sterling)

- An agent pod's ephemeral-storage limit goes from 1Gi to 256Mi, with its
  temporary files on the volume. The namespace allows 4Gi of those limits
  in all and other pods use about 2.75Gi, so at 1Gi only one line could
  run at a time whatever `max_parallel_lines` said. At 256Mi four fit with
  room to spare (five is the exact ceiling); CPU allows about five.

## 2026-11-23 (dashboard: what changed)

- The dashboard marks a line "new" when its state, latest summary, latest
  review or notes changed since its page was last opened in that browser.
  What was seen is kept in the browser (localStorage), so the page needs
  no login and writes nothing to the service.

## 2026-11-23 (deleting on a cluster)

- `program delete` of data on a cluster needs `--by human`. Sequel's
  direction says the agent deletes nothing on Hatteras, and nothing
  enforced it. It is a label, not a lock, where the agent runs as the
  scientist (the Mac); in the service, agent pods can't run delete at all.
- `docs/always-on.md` brought up to date: the service is running, with
  what each phase still lacks.

## 2026-11-23 (cancel and move)

- `program cancel <job> --reason ...` stops a job in flight (`scancel`,
  forwarded from agent pods). A job cancelled on request is recorded as
  ended without being reported as a problem. Agents had no way to stop a
  job launched with wrong settings.
- `program move A0123 --host hatteras` moves a data folder from this machine
  to a cluster: copy, compare every file there against a fresh manifest
  here, record a `moved` record (new host and path), and only then delete
  the local folder. It never overwrites. For the data recorded on the Mac
  before Hatteras, which runs on Sterling can't see. Not forwarded: agent
  pods can't move data.

## 2026-11-23 (the service looks after itself)

- A run stopped by the Claude usage limit no longer counts as done: its
  events go back to pending and the program holds until the reset time in
  the message (an hour if it gives none), shown as "waiting for the Claude
  usage limit". On Nov 23 two lines hit the limit and had to be requeued
  by hand.
- Runs that end without a summary don't use up a line's runs for the day.
  They have their own cap (`max_failed_runs_per_line_per_day`, 2), so a
  broken setup can't loop. Six setup failures on Nov 23 used up two lines'
  days.
- The service keeps RoboRobo's rendered files current itself: each look it
  re-renders template-owned files that differ, commits and pushes them.
  They are RoboRobo's files; the scientist's are never touched. Every
  RoboRobo change that touched the template had needed a `program sync`
  by hand, or the next check failed.
- With `ROBOROBO_SELF_UPDATE` set, the service exits between looks when
  RoboRobo's branch has new commits; the pod restarts and its entrypoint
  updates. Merging a RoboRobo PR is now the whole deployment, unless the
  image changes.
- `program wake --line L --in-minutes N --reason ...` lets a line set a
  timer to be started again (forwarded to the service from agent pods): at
  most three waiting per line, ten minutes to seven days ahead.
- A line can have its own instruction, `lines/<line>/instruction.md`; a new
  or changed one starts the line, alongside dated instruction files.
- `[runs] checker = [...]` gives the checker its own command (another model
  or harness than the worker's).
- Dashboard and status times are in the program's timezone, not the pod's.
- `program` commands are forwarded to the service only inside a run (when
  there is a run token), so running `program check` by hand in the service
  pod works.

## 2026-11-23 (trust in a line's worktree)

- L0020's first run in its own worktree couldn't use its tools: the pod
  trusted its folder (`sequel.L0020`), but for a git worktree Claude Code
  looks trust up under the main repository's path (`sequel`). The pod now
  trusts both. Checked with a one-off pod in the real `sequel.L0020`
  worktree on Sterling: it read the grapenuts clone and wrote and deleted a
  file in the data folder.

## 2026-11-23 (dashboard: lines and their documents)

- Chris, looking at the dashboard: descriptions were cut off with no way to
  read them, a line's document had no path and no way to open it, and lines
  that had been going for a long time said nothing about themselves.
- Each line has a page: its question, where it stands, its progress notes
  rendered, jobs in flight, the latest run's answers and questions, the
  checker's review with the claims judged, recent runs, service runs with
  problems, and notes.
- Every document a line keeps (files in `lines/<line>/` and files its
  records point to) has a page: Markdown rendered (lists after a paragraph
  line included; raw HTML shown as text, not run), JSON laid out, other
  text as is. Branches are named without a page.
- The main table folds long text instead of cutting it, links each line to
  its page, and has "Last heard": the line's newest summary, note or run,
  marked when an active line has been quiet for more than three days.
- New dependency: Python-Markdown.

## 2026-11-23 (branch per line)

- In the service each line runs in a git worktree of its own,
  `~/Projects/experiments/sequel.L0019` on branch `line/L0019`, beside the
  program's repository so `../research-programs` still resolves and inside
  the `Projects/` folder agent pods mount. Before a run, main is merged
  into the line's branch.
- After a clean run the service merges the line's branch into main, one
  merge at a time. Ledger files merge with git's built-in union driver (a
  template-owned `.gitattributes`), so records two lines appended at once
  are both kept. Any other conflict aborts the merge and pauses only that
  line; a merged main that fails `program check` is reset to before the
  merge (it was never pushed) and pauses the line. A broken run pauses its
  line, not the program.
- Lines run at once up to `[service] max_parallel_lines` (default 1). Runs
  go in threads; recording, merging and pushing stay in the service's main
  thread.
- The append-only check follows main's first-parent history, so a merge
  brings a line's records in after main's own.
- Ledger ids come from the service's database (`ROBOROBO_IDS`, and `program
  next-id` is forwarded), so lines running at once never take the same id.
- A worktree renders template files with the main repository's path, so
  they match; the prompt names the worktree as the place to work.
- Run tokens are bound to their run's worktree: a run can't send commands
  for another line's folder.
- The data-folder check counts data recorded on main and every line's
  branch, so one line's unmerged data isn't unrecorded to another.
- `program serve --resume sequel:L0019` resumes a line; the dashboard lists
  paused lines.

## 2026-11-23 (first agent runs on Sterling)

- The first agent runs in their own pods stopped within two minutes:
  Claude Code 2.1.326 ignores a project's `.claude/settings.json` (its
  allow list and extra directories) until the folder is trusted, and an
  agent pod's home starts empty. The pod now marks the program's folder
  trusted in `~/.claude.json` before starting the agent; that folder's
  settings are RoboRobo's rendering, which `program check` keeps
  unchanged. Checked with a one-off pod: Bash, `uv run ... program` and
  file writes worked.
- Rendered deny rules are `Edit(...)` only: this Claude Code applies Edit
  rules to every file-editing tool and warns that `Write(...)` rules match
  nothing. Programs need `program sync`.

## 2026-11-23 (agent pods on Sterling)

- The first agent pod on Sterling was never created: it asked for a 2Gi
  ephemeral-storage limit, and the namespace allows 4Gi of those in all,
  with about 2.75Gi in use. It now asks for 1Gi (scratch home 1Gi).
- A run whose pod doesn't exist after five minutes now fails, saying so and
  pointing at `kubectl describe job`, instead of waiting out its time
  limit.
- Deleting a run's Job that was already deleted by hand is no longer an
  error.

## 2026-11-23 (agent runs in their own pods)

- In the service, each agent run is now a Kubernetes Job of its own
  (`ROBOROBO_RUNNER=kubernetes`, `roborobo.kube`), from the service's
  image. It mounts only `Projects/` (program clones, data folders,
  RoboRobo) and uv's cache from the service's volume, with a scratch home,
  and gets the Claude token and nothing else: no SSH keys, no deploy key,
  no service-account token. It runs on the service's node, because the
  volume was made ReadWriteOnce. Before this, runs shared the service's
  pod and could read its keys, which is how the Nov 23 run could push an
  approval.
- `program submit`, `jobs` and `fetch` in an agent pod are sent to the
  service (`roborobo.service_api`), which runs them with its keys, for the
  run holding the current token, for a program it serves, and only those
  three commands. Runs keep their cluster workflow without holding a key.
- The service's keys live in a memory-only folder (`/run/roborobo`) that no
  agent pod mounts, as does the SSH connection socket; copies an earlier
  version kept on the volume are removed at start.
- The service has its own service account with a Role to create and watch
  Jobs and read pods and logs.

## 2026-11-23 (signed approvals, from sequel)

- On Nov 23 an agent run in the service pod approved its own change. The
  referee's tests left Python caches under `referee/`, `program check`
  failed on them as new human-only files, and the agent ran `program
  approve`. The deny rule (`Bash(uv run --project * program approve:*)`)
  didn't match its command, and GitHub's tag ruleset let the push through:
  a deploy key on a personal repository acts as its owner, who may bypass.
  It approved only the caches, but anything in the pod could approve.
- Approvals are now signed: `program approve` makes an annotated tag signed
  with the scientist's SSH key (`gpg.format = ssh`, `user.signingkey`), and
  `program check` counts the latest approval only if `git verify-tag`
  finds a good signature from a key in RoboRobo's `approvers` file. The
  key lives only on the scientist's computer and the list lives in
  RoboRobo, which the service can't push to, so who can push tags no
  longer matters. Earlier, unsigned approvals stop counting: approve once
  more after upgrading.
- Human-only files are what git tracks or would track; git-ignored files
  never count, so caches can't make an approval look stale.
- The brief says approving is the scientist's alone, and that a check
  failure on the scientist's files means a blocker and stop.
- Limit: in the pod, RoboRobo's clone is on the volume, so a deliberate
  forgery (a new key plus a local edit to `approvers`) could pass the
  pod's own check; the scientist's check, on their own RoboRobo clone,
  would still reject it.

## 2026-11-23 (first look, from sequel)

- The service's first look at a program records an event as already
  handled only if its line has a summary committed after it (after the
  instruction file, the review, or the job's end); anything else is
  pending and runs. It used to record everything as seen, assuming the
  night runner had done it. Sequel's service started at 8 pm on Nov 22,
  before the 11 pm night, with the night runner already off, so the
  Nov 22 instruction's three lines never ran until the events were set
  back to pending by hand.

## 2026-11-23 (dashboard and security, from sequel)

- The service writes a dashboard after every look and serves it
  (`--dashboard-port`, a ClusterIP Service on Sterling, reached with
  `kubectl port-forward`; no ingress, since the page has no login of its
  own). Top: what needs the scientist (a pause and how to resume, proposed
  lines, questions from each line's latest run, claims the checker doubts,
  failed jobs, lines held by the limits). Then a row per active line: where
  it stands, its last run, verdicts, jobs in flight, pending events, and a
  Discuss link (`claude://code/new`) that opens a Code tab thread on the
  line in the scientist's clone, which has the same path as the service's.
  Each program's map is written beside it.
- The morning debrief pulls first and reads the service's runs, not only a
  night's report.
- Sequel's GitHub repository has rulesets: only the admin can create, move
  or delete `approved/*` tags, and `main` can't be force-pushed or deleted.
  Agent runs share the pod, and so the deploy key, with the service; without
  the tag rule a run could push a forged approval. Runs in their own pods,
  without the keys, is the real fix and is next.

## 2026-11-22 (the service, phase 3)

- `program serve`: an always-on service that looks at each program every
  few minutes. It merges what the scientist pushed and pushes what runs
  committed, then runs any line with a new event: a new or changed
  instruction section, open challenges, or an ended Hatteras job. Runs
  are the night's runs (worker, then checker), one line at a time, so no
  branch per line yet.
- Each event is acted on once, and the first look records what's already
  there without running, so starting the service doesn't redo a night.
- `[service]` in `program.toml` caps runs per line per day (3) and the gap
  between them (60 min): with 400 slots, a run per ended job would be too
  many.
- A line's later runs in a day write numbered summaries and reviews.
- A dirty repository, a failing check, an invalid record or a conflicting
  merge pauses that program until `program serve --resume`. Errors
  reaching git or a host are shown and retried; anything else crashes the
  service, to be seen and restarted.
- `ROBOROBO_HOST` names the machine a process runs on, so the artifact
  check only verifies data recorded on that machine.
- `deploy/sterling/`: an image with git, ssh, rsync, uv and Claude Code
  (agent runs use a `claude setup-token` token, from the secret miner2049er
  already has), a 10 GiB volume laid out like the Mac so rendered paths
  match, and a one-replica Deployment.

## 2026-11-22 (conversion, from sequel)

- A symlink to a git repository in the data folder is code. Sequel's agent
  linked `worktrees/research-programs` so method worktrees resolve their
  `../research-programs` path source, and the coverage check called it
  unrecorded data.
- The brief says `$ROBOROBO_OUT` exists when a job starts. Six of L0019's
  pilot jobs failed because the harness refuses an existing `--outdir`
  and they passed `$ROBOROBO_OUT` itself.

## 2026-11-22 (artifacts, from sequel)

- Data is recorded wherever it lives. Every data folder, on the Mac or in a
  job's run folder on a cluster, is an artifact: a record in
  `ledger/artifacts.jsonl` (where it is, what made it: experiment, line,
  job, code commits, input artifacts) and a manifest of every file (sha256,
  bytes, path) in `ledger/manifests/`. Deleting one is a record too. JSONL
  in git with manifests beside it, not SQLite, so the record is diffable
  and travels with the repository; one record per folder, not per file,
  since one job can write thousands of files.
- Everything in the data folder is data, scratch (`tmp/`), code (git
  repositories) or operational state (`jobs/`, `logs/`, `map/`,
  `mirror/`, files directly in `runs/`). `program check` fails on
  anything else, and on a recorded folder that disappeared without
  `program delete`. A recorded folder that changed is a note, since
  running jobs write into theirs.
- Cluster outputs stay on the cluster. `program jobs` copies only small
  files (`fetch` patterns, `*.json` and the like) and logs into `mirror/`,
  and records the job's run folder as an artifact when it ends, hashing
  on the cluster. `fetch_exclude` is replaced by `fetch`: an allow-list
  can't let a new big file type through by accident. Sequel's continued
  loops had copied 1.5 GB back, mostly history the Mac already had.
- `program fetch A0123[:path]` copies anything into `tmp/fetch/` to look
  at; the night runner empties it after every run, so looking doesn't
  junk up the Mac.
- `program record` records local data (and new manifests as it grows);
  `--backfill` records whatever exists, provenance unknown. `program
  delete` removes a folder here or on a cluster and records why; cited
  data (claims, outcomes) can't be deleted.
- Inputs are artifacts: `--input A0123[:path]`, or a path inside a recorded
  folder. An input already on the cluster is copied there, so continuing
  from a cluster checkpoint never comes through the Mac.
- Uncommitted changes to the program's records (ledger, evidence,
  sessions, reviews, lines, instructions) no longer block `program
  submit`; it guards the code a job runs, and `program jobs` writes
  records.

## 2026-11-22 (from sequel)

- Registrations can say where they run: an optional `host` field on
  experiments. The brief asked for the host in the registration but the
  schema had no field, so L0019 added `host` itself, `program check`
  rejected the ledger, and the night stopped before L0020.
- `program submit` refuses a job whose registration names another host, so
  placement in the plan holds.
- `--tree NAME=PATH:REV` ships another git repository, from the data
  folder only, the way the program's own trees go. sequel's L0020
  evaluates grapenuts, a separate repository, and its runs need Hatteras.
  A colon can't appear in a git revision, so `NAME=REV` and
  `NAME=PATH:REV` can't be confused.

## 2026-11-21 (budgets, from sequel)

- `budgets.yaml` has a schema, and every rule is a field. Sequel's file
  carried rules in comments (which machine a limit covers, that the disk
  floor is a floor), which nothing checks and the agent had to interpret;
  that got worse once jobs could run on Hatteras.
- Each resource is a list of limits: `max` or `min` (a floor, only per
  `instant`), `per` (`instant`, `run`, `week`, `program`) and `where`
  (`local`, the computer sessions run on, or hosts in `program.toml`).
  `per_run_cpu_hours` becomes a second `cpu_hours` limit `per: run`.
- `where`, not `on`: YAML reads a bare `on` as true.
- `program check` validates the file, rejects unknown places, and rejects a
  limit per week or program that leaves out a place, because cost records
  don't say where they were spent, so such a limit couldn't be checked.
  Limits per instant and per run are reported as the agent's to watch.
- The old `{limit, period}` form fails with a message saying what changed;
  programs convert their file and re-approve it.

## 2026-11-21

- Jobs can run on a Slurm cluster: `program submit` and `program jobs`,
  first for Hatteras. Long simulations shouldn't depend on the Mac staying
  awake, and this works from today's nightly runs without the Sterling
  service.
- Hosts are `[hosts.<name>]` in `program.toml`, which is human-only and
  approved, so the agent can't add a host or raise its slot limit.
- Each job's code is real git checkouts at recorded commits, pushed over
  SSH to a bare repository on the cluster: no GitHub key there, and code
  that asks git for its own commit (sequel's harness does) works. A job can
  take more trees (`--tree engine=method/nudge`, for sequel's harness on
  `main` running an engine branch), and sibling repositories named as uv
  path sources go along at the same relative path (sequel's
  `../research-programs`). Submitting refuses uncommitted tracked changes
  (in the program and in path sources), an unregistered experiment, one
  that already has an outcome, and a host with no free slot.
- `--input` sends files from the data folder, such as a checkpoint to
  continue from; nothing outside the data folder.
- Outputs come back to `<data_dir>/runs/<E>/<host>-<job>/`, not
  `evidence/`, because run outputs can be large and the data folder is
  where programs keep them; the host's `fetch_exclude` (checkpoints) stays
  on the cluster. `program jobs` syncs running jobs too, so long jobs show
  progress. Job state lives in `<data_dir>/jobs/`. When a job ends its
  `job.json` (commits, command, resources, state, CPU-hours) is written to
  `evidence/<E>/<host>-<job>.json`, so the record in git says where and
  how it ran.
- Fail loudly: failed, timed-out, out-of-memory, cancelled and vanished
  jobs, and outputs over `fetch_max_mb`, are reported and make `program
  jobs` exit non-zero. Nothing is resubmitted on its own.
- Not yet: the agent runs as the scientist on the Mac, so it could call
  `ssh` or `sbatch` itself; the brief says not to, and nothing enforces it.
- Tried on Hatteras (`ht1.renci.org`, partition `batch`) with a copy of
  sequel: a fresh run of `referee/long_contact.py` on `--tree
  engine=method/nudge`, and E0081's run continued from its Mac checkpoint
  (`--input`) on the held-contact engine at its exact commit. Both built
  sequel and RoboRobo on the node and recorded the engine's commit;
  checkpoints stayed on the cluster. A failing job came back FAILED with
  its traceback.

## 2026-11-20 (from sequel)

- The first line-by-line night didn't run: launchd's login shell doesn't
  read `~/.zshrc`, where `~/.local/bin` (Claude Code's location) is put
  on PATH, so every line failed with "claude wasn't found". The plist now
  adds `~/.local/bin` to PATH, and the runner checks the agent command
  before the first line and stops the night with one clear message,
  instead of failing every line.
- Lines named with `--line` run at any hour; the session's end only stops
  a scheduled night. Re-running a missed night by hand was impossible.

## 2026-11-18 (from sequel)

- Nights run one line of investigation at a time (`program run-night`).
  sequel had 18 lines and one overnight session held all of them, which
  tangled them and produced one large morning review. Each line now gets
  its own agent run with only its section of the instruction and its own
  memory (`lines/L0013/progress.md`), then its own checker run, which
  never sees the worker's reasoning. Phase 1 of `docs/always-on.md`.
- Only lines the night's instruction has a section for run, plus lines
  whose latest review has a doubtful or broken verdict. A day without an
  instruction runs only those; `instructions/fallback.md` is no longer
  seeded. Lines the agent opens start `proposed` and don't run until the
  scientist makes them active.
- Lines run one after another and commit on `main`, as sessions did. No
  branch per line yet: sequel's code is already on `method/*` branches
  shared across lines, so a line branch would hold only records, and with
  no concurrency there is nothing for it to isolate. It comes back when
  lines run at the same time.
- The runner is started by launchd (`scheduled/run-night.plist`) and runs
  the agent as `claude -p`, configurable as `[runs] agent` in
  `program.toml`. The Code tab's session and checker tasks are retired
  (`program sync` deletes their prompts); their threads were hard to
  browse. The debrief task stays until the dashboard replaces it.
- Fail loudly: a run that fails, times out or writes no summary is
  reported in `<data_dir>/logs/<night>/night.md` and the night goes on; a
  run that leaves the repository dirty or `program check` failing stops
  the night, since the next line would start from that state. An
  instruction with no line sections is reported, not ignored.
- Summaries and reviews are per line run (`sessions/YYYY-MM-DD-L0013.json`,
  with `line_id`); the map and the blocker check read all of a night's.
- `[schedule] checker` is no longer used; `checker_minutes` is now the
  limit of each line's checker run.

## 2026-11-13 (from sequel)

- Added lines of investigation (`ledger/lines.jsonl`), terms
  (`ledger/terms.jsonl`) and `program map`, which builds one HTML page
  from the records: lines against nights, a card per line, and a glossary
  linked from every use of a term. The morning debrief read as a long
  linear narrative rewritten from scratch each day; the scientist wanted
  a standing picture that changes a little each night.
- The page is assembled by code and contains no prose of its own. The
  agent writes a `state` sentence per line and a `note` per line per
  night, the checker reads them like any other claim, and the debrief
  records the scientist's decisions as notes `by: "human"`.
- A mark's colour is the checker's worst verdict on that line's
  experiments that night. This is deliberate and has a known gap: a night
  whose experiments hold but which answered the wrong question shows as
  "holds". The `answers` verdicts cover that.
- Every experiment belongs to one line, enforced by `program check` for
  registrations made after a program's first line record. Earlier
  experiments are placed by a line record's `experiments` list, since
  registrations can't be edited. No merges: a line `feeds` another.
- Who opened a line is recorded, and a line the agent opens needs a
  reason. In sequel four of twelve lines were the agent's.

- Instructions now have two sections: `Asked`, the scientist's requests in
  the scientist's own words, and `Details`, the debrief's elaboration,
  which may add to a request but not narrow it. In sequel the scientist
  asked whether turning friction off rescued a method; the drafted
  instruction dropped part of the request, the session answered "what
  causes the stall" instead, and the debrief relayed the session's framing.
- Session summaries open with `answers`: each asked item word for word, a
  status, the reply in the item's terms, and departures. The checker gives
  each a verdict (`answered`, `partly`, `not_answered`,
  `different_question`) in the review's `answers`, and the debrief reports
  them before anything else. Both fields are optional in the schemas so
  earlier records still validate; the briefs require them.
- A change under test must be shown to have acted (where its output first
  differs from the unchanged version). sequel piloted three versions of a
  method whose runs were bit-identical to the baseline, and reported
  results from them.
- Questions for the scientist must be answerable from the summary or
  debrief alone; otherwise the default applies and is reported.

## 2026-11-05 (from sequel)

- Added `notes/`, the scientist's background, owned by the scientist and
  read before planning. sequel's contact-handling options lived in a
  Claude Docs page; the program's `PROGRAM.md` listed different options
  written from memory, because sessions can only read the repository.

- Built `program new`, `sync`, `approve`, `check`, `next-id`. sequel was
  set up by hand from the template and had drifted from it; nothing
  enforced its rules.
- Approvals are tags pushed to the remote, and `check` compares against
  the remote's latest. On a laptop the agent runs as the scientist, so a
  local `approvals.json` alone could be rewritten along with what it
  protects.
- Every file has one owner (scientist, RoboRobo, agent). Template-owned
  files are rendered and kept identical, so improvements reach every
  program through `program sync`.
- Split the session brief: general rules in `CLAUDE.md` (RoboRobo's),
  program specifics in `BRIEF.md` (the scientist's). Same split for the
  checker (`CHECKER.md` and `referee/checker.md`).
- Added the session, checker and debrief prompts to the template
  (`scheduled/`), with times from `program.toml`.
- Added run conditions to session summaries and reviews, for programs that
  aren't sure their machine is adequate.
- Added keeping the machine clean to the brief: stay in the repository and
  data folder, check disk and memory, empty `tmp/`.
- Added `roborobo.judge`, the blocked-baseline pass rule. sequel found that
  judging seven quantities at two standard deviations fails identical
  methods 30 to 50% of the time, and that one long run in blocks replaces
  independent runs when the system forgets its state quickly.
- Known limit: the brief assumes sessions on a Mac (`caffeinate`, `pmset`).
