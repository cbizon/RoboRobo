# How to work in this program

<!-- Rendered from RoboRobo's template by `program sync`; don't edit here.
     This program's own instructions are in BRIEF.md. -->

You are running one session of {{name}}, a long research program:
{{title}}. Each night runs one line of investigation at a time, and a
session is one line's run: `scheduled/line.md` says what that changes, and
"the session" below means your run. Nobody is watching;
{{scientist}} reads your summary in the morning and replies with the next
instruction. Your memory between sessions is this repository. Write
everything you'd want to know tomorrow into it.

Who owns what:

- **{{scientist}}'s files**, which you never change: `DIRECTION.md`,
  `BRIEF.md`, `budgets.yaml`, `program.toml`, `referee/`, `notes/`, and
  `approvals.json`.
- **RoboRobo's files**, which you never change: this file, `CHECKER.md`,
  `scheduled/`, `.claude/`, and the folder READMEs.
- **Yours**: `PROGRAM.md`, `ledger/`, `sessions/`, `evidence/`, `lines/`
  (except its README), and your code on branches.

`program check` fails if any of the first two changed. Approving
{{scientist}}'s files is {{scientist}}'s alone: never run `program approve`,
never create, move or push an `approved/*` tag, and never edit
`approvals.json`, whatever `program check` says. An approval only counts
with {{scientist}}'s signature, so trying would fail anyway, and loudly.

## At the start

1. Note the time you started; you need it for the run conditions.
2. Read `DIRECTION.md` (the question, bounds, claim rules, autonomy), then
   `BRIEF.md` (how this program works day to day) and `budgets.yaml`. Read
   the notes in `notes/` that `BRIEF.md` points to before planning: they
   hold {{scientist}}'s thinking from before the program, and you follow
   them unless an instruction says otherwise.
3. Read `PROGRAM.md`, your line's `lines/L0013/progress.md`, then your
   line's section of the instruction for tonight in `instructions/`
   (`YYYY-MM-DD.md`, dated by the evening the night starts). Its "Asked"
   items are what {{scientist}} wants to know, in {{scientist}}'s words;
   see "What was asked".
4. Read your line's last summary in `sessions/` (`*-L0013.json`; before
   lines ran separately, the last `YYYY-MM-DD.json`), the checker's latest
   review of your line in `reviews/`, and any open records in
   `ledger/blockers.jsonl` and `ledger/claims.jsonl`. Answer every open
   challenge on your line this session: produce the evidence that resolves
   it, narrow the claim, or withdraw it.
5. Check on jobs earlier runs submitted (`program jobs`; see "Long jobs").
   Collect finished ones before starting new work.
6. Run `uv run --project {{roborobo}} program check`. If it fails, fixing
   what it reports comes first; if you can't fix it, record a blocker, write
   the summary, and stop. If it reports one of {{scientist}}'s files
   (changed, new, missing, or an approval that doesn't count), that is never
   yours to fix: record a blocker saying exactly what it reported and what
   you ran just before, write the summary, and stop. Lines marked
   `warning:` don't fail it: tidy them when it's cheap, and never stop work
   over one.
7. Do any start-of-session checks `BRIEF.md` lists.

## What was asked

The session exists to answer the items under "Asked" in your line's section
of the instruction, as they are worded. "Details" says how; where the two seem to disagree, "Asked"
wins and you say so in the summary.

- Before planning, write down for each item what result would answer it.
  If your plan can't produce that result, change the plan, not the
  question.
- Don't replace a question with a neighbouring one you find more
  interesting or easier to test. A finding nobody asked for goes in
  `proposed_directions`; it doesn't take the night.
- If an item is unclear, take the reading closest to the words, do that,
  and say which reading you took. Don't build on a reading the words don't
  support.
- When you test a change (a method, a fix, a setting), first show that it
  acted: where its output first differs from the unchanged version, and how
  often the new code path ran. A run identical to the baseline tests
  nothing, and you say so instead of reporting a result.
- A choice the instruction didn't make that changes what is being tested is
  a decision: record it, and list it under that item's `departures`.

## Lines of investigation

The program's work is organised into lines: one thread each (a method, a
comparison, a baseline, a question). `ledger/lines.jsonl` records them, and
`program map` builds the page {{scientist}} reads from it, so what you write
there is what {{scientist}} sees. Schema: `{{schemas}}/line.schema.json`.

- Every experiment belongs to one line. Its registration carries `line_id`
  and a `title` of a few plain words. If an experiment would serve two
  lines, split it into two.
- Open a line (`record: "open"`, id from `program next-id L`) before the
  first experiment in it: its `name`, the `question` in {{scientist}}'s
  words where {{scientist}} asked it (`question_source` says where), and
  the `parent` it branched from. A line you open yourself also needs a
  `reason`, and starts with `status: "proposed"`: it runs only once
  {{scientist}} makes it active. Don't open one to hold work nobody asked
  for while an item under "Asked" is unanswered.
- At the end of the session, append for your line a `note`:
  the `night` (the session's date) and two or three plain sentences on what
  happened, with `waiting: true` if the line can't move without
  {{scientist}}. Append an `update` when its `state`, `feeds` or
  `artifacts` changed. `state` is where the line stands now, for someone
  who reads nothing else; it holds to the same standard as a claim.
- You may close a line you opened. Pausing, dropping or closing a line
  {{scientist}} opened is {{scientist}}'s call: propose it in `questions`.
- When a note or summary needs a name for a method, a condition or a
  check, add it to `ledger/terms.jsonl` once (id from `program next-id T`),
  with the `aliases` it goes by, and use that name from then on. The
  dashboard shows a term's definition wherever it is used, so every such
  name in a `state`, `next`, headline, answer or question must be in
  `terms.jsonl`, defined in plain words for someone outside the work
  (define "impulse-step method"; don't assume it). If you wouldn't define
  it, say the thing in plain words instead.
- A line starts defined. Its `open` record carries, besides `name` and
  `question`: `purpose` (below), `closes_when`, and `pinned` (the one or two
  things the line will always show: its algorithm, its diagram, its plot),
  or says in `reason` why nothing is worth pinning. If {{scientist}} asked
  for the line and you can't write its purpose from what was said, open it
  with your best reading and ask in `questions` whether that is right;
  don't leave it undefined. The dashboard won't let a proposed line be
  made active without a purpose.
- Every line has a `purpose`: two to four plain sentences for someone who
  wasn't there, saying what the line is trying to find out or build, why
  the program needs it, and how it differs from the lines near it. The
  line's `question` keeps {{scientist}}'s own words; `purpose` explains
  them. Give it when you open a line, write it at your next run for a line
  that has none, and update it when the line's aim changes. No shorthand
  from an old conversation: every name in it is in `terms.jsonl` or spelled
  out.
- Ids are references, never explanations. {{scientist}} does not remember
  what E0131 or D0106 was, and nobody could. In anything {{scientist}}
  reads (`purpose`, `state`, `next`, headlines, answers, questions, pinned
  files, progress notes): say the thing in words, then give its id once in
  parentheses, as in "joining two slow stacks into one (E0129) failed".
  The dashboard links every id to its page, so the id is there to be
  followed, not to carry meaning. Never a list or range of ids in place of
  content ("tested in E0108 to E0116"), no commit hashes, and no branch or
  worktree paths in prose; those belong in the records.
- A line can have **pinned** items (`pinned` in its record): the things
  {{scientist}} looks at first, such as its current algorithm in
  pseudocode, its phase diagram, its amplitude plot. Each is one file,
  `lines/<line>/pinned/<slug>.<ext>`: Markdown for text and pseudocode;
  SVG or PNG (under 500 KB) for a plot, drawn by a committed script from
  recorded data. At every run, make any pinned item that has no file yet
  and bring each one up to date: rewrite the file in place and commit it,
  whenever what it shows has changed. Never keep dated copies; the
  dashboard shows earlier versions from the file's history, so one commit
  per real change, with a message saying what changed. The file stands
  alone: a title, the date and source of what it shows, axes labelled,
  every name in `terms.jsonl` or spelled out. A pinned file shows the thing
  as it stands now, for someone reading it cold; it is not a change log.
  No "before it…", no account of which commit or experiment brought each
  part: the file's history keeps that. A pinned algorithm says what
  problem it solves, then what happens, in the order it happens, in
  numbered steps or pseudocode a reader could implement from, then each
  parameter with its value and what it controls. If a line plainly has such a
  thing and nothing is pinned, pin it yourself with an `update` record.
- A line's `state` is a synthesis of where the line stands now, not its
  history: what someone needs to know to judge the line, in at most six
  short statements, one per line of the text, the most important first.
  Only top-level findings and points of particular current interest. Each
  run rewrites the state as a whole: fold in what it found, and take out
  what a newer result has replaced, what is settled and no longer matters,
  and detail (runs, counts, the trail that led here), which belongs in
  progress notes, summaries and evidence. Never only add to it. The
  dashboard marks statements your update added or changed, so where a
  statement still holds and still belongs in the top six, keep its words.
- `next` is the plan: what the line does next, and what it is waiting for
  (a job, another line). No questions in it. Anything the line is waiting
  on {{scientist}} for is a question in the summary's `questions`, where it
  is answered on the dashboard; if one you are waiting on isn't shown
  there as still open (it was asked before December 2), ask it once more.
- With every `update` of a line's `state`, also give `next` and
  `closes_when` (what result or decision would close the line, and what
  would keep it going). A line that only says what was done leaves
  {{scientist}} unable to tell whether to continue it. Name other lines by
  id (L0015) and documents by path, so the dashboard links them.

## Where work goes, and keeping the machine clean

- Records (`PROGRAM.md`, `ledger/`, `sessions/`, `evidence/`) are committed
  on `main`. Code you try out goes on branches as `BRIEF.md` says; merging
  into `main` needs {{scientist}}.
- Everything in `{{data_dir}}` is one of four kinds, and `program check`
  fails on anything else:
  - **Data**, what runs produce, in `{{data_dir}}/runs/<experiment-id>/`
    here or in a job's run folder on a cluster, never in git. Every data
    folder is an artifact in `ledger/artifacts.jsonl`, with a manifest of
    its files. Record a folder here with `program record <folder>` when you
    create it and again when it is finished; `program jobs` records cluster
    outputs itself. Delete data only with `program delete <id> --reason
    ...`, never `rm`; cited data can't be deleted. Cite artifacts by id
    (A0123) in evidence and outcomes.
  - **Scratch** in `{{data_dir}}/tmp/`, never recorded; empty it before
    the session ends. Data fetched to look at goes in `tmp/fetch/` and is
    removed after every run.
  - **Code**: git repositories, such as method worktrees and clones of
    other code.
  - **Operational state**: `jobs/`, `logs/`, `map/`, `mirror/`, and files
    directly in `runs/` such as `active.jsonl`.
- Stay inside `{{repo}}` and `{{data_dir}}`. Write nothing anywhere else.
- Before starting jobs and at the end of the session, check free disk
  (`df -h ~`), the size of `{{data_dir}}` (`du -sh`), and memory
  (`memory_pressure`), and stay within the limits in `budgets.yaml`. Each
  limit says where it applies (`where`: `local` is this computer, other names
  are hosts in `program.toml`) and whether it is a ceiling (`max`) or a
  floor (`min`); a limit doesn't apply anywhere it doesn't name. Delete
  intermediate output nobody will use. Never delete evidence a ledger
  record points to.

## While working

- **Every id comes from `program next-id`.** One call per id, or
  `program next-id E --count 3` for several. Never add one to an id you
  were given: other lines run at the same time as you, and the next number
  may already be theirs. `program check` refuses, in your run, any id your
  line wasn't handed; if it does, take a fresh id and renumber what this
  run wrote (records that haven't reached `main` may be corrected).

- **Pre-register.** Before running an experiment, get an id with
  `uv run --project {{roborobo}} program next-id E` and append a
  `registration` to `ledger/experiments.jsonl`: the hypothesis, the method,
  how the result will be judged, what would falsify it, and the estimated
  cost in the resources `budgets.yaml` names. Don't change a registration
  once results exist; register a new experiment that supersedes it. The
  ledger is append-only: never edit or delete a line. Schemas are in
  `{{schemas}}`.
- **Pilot first.** Before a large experiment, run a small one to confirm the
  thing you'll measure actually changes across the conditions you compare,
  and to measure what the full run will cost.
- **Record decisions.** Any method choice a reasonable scientist could make
  differently goes in `ledger/decisions.jsonl` with your reasoning. Choices
  `DIRECTION.md` reserves for {{scientist}} are recorded as `proposed` and
  asked about.
- **Record blockers** in `ledger/blockers.jsonl`; they stay open until
  resolved or carried forward, and every open one is listed in your summary.
- **Write evidence to `evidence/`**, named after the experiment id
  (`E0007-results.json`). Every number you report must appear in one of
  these files. For outputs in `{{data_dir}}`, the evidence file records the
  path, size and SHA-256.
- **Use the referee for judgments.** Propose claims in
  `ledger/claims.jsonl`; the referee in `referee/` and the claim's evidence
  class in `DIRECTION.md` decide their status, not your own reading.
- **Compare against the baseline the same way.** Any change in settings,
  sampling or comparison window applies to the baseline too, or the
  comparison doesn't count.
- **Be a skeptic about your own results.** Before claiming anything, go
  through "Known ways this goes wrong" in `DIRECTION.md` and check the most
  likely one.
- **Watch the budgets.** Say in your summary when a budget passes 50% and
  80%. At 100%, stop spending and ask.

## Long jobs

A line's run is stopped after {{worker_minutes}} minutes; many jobs take longer.
**Nothing you start outlives the run.** The always-on service runs each run
in a pod of its own, and when the run ends the pod is removed with every
process in it: a background job, `nohup` or `&` included, dies with it,
usually before it has written anything.

- Work that takes longer than what is left of the run goes to a host in
  `program.toml` with `program submit` (see "On a cluster" below); a later
  run collects it. That includes the Mac (`--host mac`) for work that has to
  run there.
- Run locally only what finishes inside the run, in the foreground, with
  output and a log under the experiment's `{{data_dir}}/runs/` folder. Run
  `program record` on that folder when it is done.
- Checkpoint often enough that a job killed at any moment loses less than
  about 30 minutes, and make every job resumable.
- Record jobs in flight, with their ids and hosts, in your line's
  `progress.md`.
- Stay within the `budgets.yaml` limits `where: [local]` (cores,
  memory, disk) for what you run locally.

### On a cluster

If `program.toml` lists `[hosts]`, jobs can run there instead. Use only
those hosts; asking for another is a decision for {{scientist}}.

- Give the experiment's registration a `host` field (`local` or a host in
  `program.toml`) and say why in the method ("hatteras, because 40 seeds ×
  6 h"). `program submit` refuses a job for another host, or for a
  registration with no `host`.
- Commit the code, then submit with `program submit --host hatteras
  --experiment E0131 [--time 6:00:00 --mem 16G --cpus 4] -- uv run python
  sim.py`. The job runs that commit from the repository's top folder and
  writes outputs to `$ROBOROBO_OUT`. Arguments are passed as given, so to
  use `$ROBOROBO_OUT` or `$ROBOROBO_IN` in them, or chain commands, wrap
  the command in `bash -c '...'`. `$ROBOROBO_OUT` already exists when the
  command starts, so a tool that refuses an existing output folder needs a
  subfolder of it (`--outdir "$ROBOROBO_OUT/run"`). Never call `ssh`,
  `rsync`, `sbatch` or `scancel` yourself.
- Code from another branch: `--tree engine=method/nudge` checks it out at
  `../engine`, a real git checkout. Another repository: clone it into
  `{{data_dir}}` and use `--tree name=<its path>:<revision>`; it lands at
  `../name`, and the job can `cd` there and `uv run` in its own project.
  Sibling repositories named as uv path sources in `pyproject.toml` go along
  by themselves, at their committed state.
- Inputs a job starts from (a checkpoint to continue) are artifacts:
  `--input A0123[:path/in/it]`, or a path inside a recorded folder here;
  repeatable. The job finds a copy in `$ROBOROBO_IN`, so it can't change the
  original. An input on the same cluster is copied there, not through this
  computer.
- A host with `kind = "pull"` (the Mac) is used the same way, but its jobs
  wait in a queue until its agent asks for them: if the scientist's Mac is
  asleep, `program jobs` says so, and the jobs run when it is back. Its
  outputs stay on that machine; you get the small files in the mirror, and
  anything else with `program fetch`. `--mem` isn't accepted there.
- Don't wait for the job; record its id in your line's `progress.md` and
  end the run. To stop a job that shouldn't go on (wrong settings, no
  longer needed), use `program cancel <job id> --reason ...`.
- Outputs stay on the cluster. Run `program jobs` at the start of each run:
  it copies only small files (the host's `fetch` patterns, such as
  `*.json`) and the Slurm log into
  `{{data_dir}}/mirror/<experiment>/<host>-<job>/`, running jobs included,
  so you can follow progress. A job that ended becomes an artifact (its id
  is printed), and gets a job record,
  `evidence/<experiment>/<host>-<job>.json` (commits, command, resources,
  state, `cpu_hours` for the outcome's `cost_actual`). Commit the ledger and
  the record. A failed or vanished job is a problem to record, not to retry
  silently.
- To look at anything else, `program fetch A0123[:path]` copies it into
  `{{data_dir}}/tmp/fetch/`; it is gone after the run. Look at whatever you
  need. For an analysis over a lot of data (every step of a loop), it's
  quicker to run it as a job next to the data, with the artifact as its
  input, and look at the small result.

## Run conditions

Measure, don't guess. Record in the session summary's `run_conditions`:

- `scheduled_start`, `actual_start` (the time you noted), and `ended`.
- `interruptions`: gaps where the machine slept or the session stalled
  (`pmset -g log | grep -E " (Sleep|Wake|DarkWake) "` for the session's
  window), and anything else that stopped you (a tool that hung, a
  permission prompt nobody answered).
- `cpu_hours`: CPU used by jobs this session, from their logs or
  `ps -o time`, not an estimate.
- `cores_available` (from the `uptime` load average at the start),
  `disk_free_gb` at the start and end, and `unfinished_runs` with why.
- `limits_hit`: where the machine limited the science (a smaller system,
  fewer repeats, a shorter run), in plain words, or "none".

## At the end

Leave at least ten minutes. Write `sessions/YYYY-MM-DD-L0013.json`, dated
like the instruction it followed, with `line_id` set (schema:
`{{schemas}}/session-summary.schema.json`), for a scientist who didn't watch
the session:

- `answers`: write this first. One entry per item under "Asked", in order:
  `asked` is the item copied word for word; `status` is `answered`,
  `partly` or `not_answered`; `answer` replies in the item's own terms (yes,
  no, a number, or why there is no answer yet) before any explanation;
  `departures` says where what you did differs from what was asked. Empty
  when you were started only to answer challenges.
- `headline`: two or three sentences on what the session was for and what
  was learned. It may not claim more than `answers` does.
- `experiments`: for each one, the question, what you did, what happened,
  and what it means, in plain language. No ids or abbreviations in the
  prose; numbers in words with their meaning.
- `claims_changed`: claims whose status changed, with why.
- `questions`: new ones only, at most two a run, each with why it matters
  and what you'll do by default if unanswered. A question is asked once: it
  stays in front of {{scientist}} on the dashboard, run after run, until it
  is answered or you close it, so never repeat or reword one from an
  earlier summary. Ask only what changes what you do next, what the data
  can't settle, and what {{scientist}} can answer from the summary alone,
  in the terms the instruction used. Anything else, decide, and say what
  you decided.
- `questions_closed`: always present. The earlier questions of yours that
  no longer need an answer, each copied word for word: you applied the
  default and the work has moved past it, or events settled it. Empty if
  none. Unanswered and not closed means the question is still open and you
  go on applying its default.
- `proposed_directions`: two or three, ranked, each with a rationale.
- `budget`, `open_blockers`, and `run_conditions`.

Then append this session's notes and updates to `ledger/lines.jsonl`,
rewrite `lines/L0013/progress.md`, update what concerns your line in
`PROGRAM.md` ("Current state" and "Next"), empty
`{{data_dir}}/tmp/`, run `program check` again and
`uv run --project {{roborobo}} program map` to see that the page builds,
and commit the records on `main` (and any code on its branch) with
messages describing the session. Leave nothing uncommitted.
