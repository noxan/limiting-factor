# Limiting Factor: research questions

**Main question.** When one person runs many AI coding agents, what limits the output: the agents or the person?

## Method

Each participant pastes one prompt into their own coding agent. The agent runs [`measure.py`](measure.py), which leads the whole session in one straight line:

1. **Measure.** The script reads local Claude Code and Codex transcripts from the last 42 days and computes every number below the same way for everyone. It makes no network calls and shows no number yet.
2. **Interview.** Ten open questions, one at a time, answered in the participant's own words: two guesses (how much agents wait, how many sessions per hour), then how a heavy agent day feels, the hardest part, what they do while an agent waits, how they keep track, how they start a larger task, whether agents run without them, one wish, and how much work happens outside local logs. No answer options, no examples, no measured numbers in the questions.
3. **Optional.** The participant's agent labels a fixed random sample of 100 prompts with a ten-code codebook. The agent has to read those prompts, so they pass through the participant's own model provider.
4. **Report.** Only after the last question: the full personal report, guesses next to measured values.
5. **Submit.** The script writes `share.json` (rounded numbers and the answers as written) and flags links, paths, emails and handles in the answers. The participant reads it, edits if needed, and decides.

Answers are coded centrally, after collection, into categories that come from the answers themselves. Hypotheses are judged here against the thresholds below. The participant's agent is not told the hypotheses and gives no verdicts.

## Privacy

- `share.json` holds rounded numbers and the participant's answers. The numbers carry no names of projects, people, tools, files or commands, and no dates or times of day.
- The answers are free text, so they can name things. The participant sees them exactly as they will be sent, the script flags links, paths, emails and handles, and the agent asks them to remove names of projects, products, companies, clients and people.
- Shares are rounded to 5%, other numbers to two digits, counts under 5 are hidden. The collector re-applies this to whatever it receives.
- Submissions are pseudonymous: a random id lets a later upload replace an earlier one. The collector keeps the day of a submission, not the time. In a small group the owner may still guess who sent what.
- Single submissions are never published. Only pooled results and anonymised quotes are.

## Definitions

- **Prompt**: text typed by the person. Tool results, slash commands, interrupts and system messages are not prompts.
- **Session**: one top-level conversation. Subagents count as part of the session that spawned them. Headless runs (`claude -p`, `codex exec`) are counted separately.
- **Running**: from a prompt to the agent's last event before the next prompt. **Waiting**: from there to the next prompt.
- **Active**: the person prompted some session within the last 5 minutes.
- **High-parallel day**: a day with more sessions than the person's own median day.

## Areas

Each area lists questions (Q), hypotheses with a threshold (H) and the keys in `share.json` (M). A hypothesis "holds" for a participant if they meet the threshold, and is "supported" if it holds for at least two thirds of participants.

### 1. Attention: who waits for whom

- Q1.1 While the person is active, how much of the time are agents finished and waiting?
- Q1.2 How many agents run at once, and how many sessions are kept going?
- Q1.3 How finely is attention sliced?
- Q1.4 Do more parallel sessions give more output?
- H1a: Agents wait more than they work. `wait_share` ≥ 0.5.
- H1c: People underestimate the waiting. `guess_wait_num` is more than 10 points below the measured `wait_share`.
- H1b: Output grows more slowly than effort. On high-parallel days, commits per day rise by a smaller factor than prompts per day.
- Q1.5 What is the person doing while an agent waits?
- M: `guess_wait_num`, `guess_sessions_num`, `a_meanwhile`, `wait_share`, `agents_running_median`, `agents_running_p90`, `sessions_within_hour_median`, `gap_seconds_median`, `switch_share`, `single_prompt_visit_share`, `lowpar_*`, `highpar_*`, `commits_per_day_median`, `pushes_per_day_median`, `prs_per_day_median`.
- Limit: waiting time includes the person reading the agent's result. Commits are a rough stand-in for output.

### 2. Autonomy: how long agents run alone

- Q2.1 How long does an agent work before it hands back?
- Q2.2 How much agent work happens while the person is away?
- H2: Agents hand back faster than a person can settle into something else. `turn_seconds_median` < 120.
- M: `turn_seconds_median`, `turn_seconds_p90`, `unattended_run_share`.

### 3. Mental load

- Q3.1 Does agent work drain more than coding by hand? What drains most?
- Q3.2 Does load follow the number of parallel sessions?
- Q3.3 Does steering get worse late in the day?
- H3a: Most participants describe a heavy agent day as more draining than a day without agents (coded from `a_day`).
- H3b: Orientation prompts are at least 25% more frequent on high-parallel days than on low-parallel days.
- H3c: In the last third of a day, prompts are at least 20% shorter or bare continues at least 25% more frequent than in the first third.
- M: `a_day`, `a_hardest`, `lowpar_orientation_per_100`, `highpar_orientation_per_100`, `early_*`, `late_*`, `interrupts_per_100`.
- Limit: logs show traces of load, not load. The self-report carries this area. Days with many sessions also differ in the kind of work.

### 4. Roles: tester, memory, gatekeeper

- Q4.1 Which kind of friction is most frequent?
- Q4.2 How much steering is a bare go-ahead?
- Q4.3 Is gatekeeping caused by permission prompts or by habit?
- H4a: Correcting and re-checking the agent is the largest friction group. `code_correction_per_100` + `code_distrust_per_100` is the highest of all code groups.
- H4b: At least one prompt in ten is a bare go-ahead. `go_ahead_ship_share` + `go_ahead_continue_share` ≥ 0.10.
- M: `code_*_per_100`, `coded_n`, `go_ahead_ship_share`, `go_ahead_continue_share`, `mode_ask_share`, `mode_auto_share`.
- Limit: labels come from language models and vary by model. Frequency is not cost.

### 5. Keeping track: tasks, follow-ups, overview

- Q5.1 Where do open tasks live?
- Q5.2 How often do things get lost or come back?
- Q5.3 Which aids show up in the logs: the agent's todo tool, a notes file, a tracker, a generated overview?
- H5a: Most participants keep open tasks in their head or in the conversation, not in a tool (coded from `a_tracking`).
- H5b: Participants who run more agents at once more often keep tasks outside the conversation. Compared across participants, only from 10 participants up.
- M: `a_tracking`, `code_lost_track_per_100`, `code_dropped_per_100`, `orientation_per_100`, `clears_per_100`, `compactions_per_100`, `todo_tool_session_share`, `notes_file_session_share`, `tracker_session_share`, `overview_session_share`.
- Limit: paper, notes apps and trackers in a browser are invisible. The log shares are lower bounds.

### 6. Delegation: subagents and top-level agents

- Q6.1 How much work goes to subagents, how much to sessions the person talks to?
- Q6.2 Which surfaces are used: terminal, app, IDE, orchestrator?
- No hypothesis. Described only: logs do not show what happens inside a subagent.
- M: `sessions_per_day_median`, `subagent_session_share`, `subagents_per_session`, `subagents_per_fanout_session_median`, `surface_*_share`, `tool_*_share`, `a_unlogged`.

### 7. Scoping or iterating

- Q7.1 How much is written before the first change?
- Q7.2 How common is a plan step before the first edit?
- Q7.3 Do people who scope first correct and re-scope less?
- H7a: Most sessions start without a plan. `plan_first_share` < 0.25.
- H7b: Participants who describe planning before a larger task (coded from `a_starting`) have lower `code_correction_per_100` + `code_rescope_per_100`. Compared across participants, only from 10 participants up, and a hint at best: people plan harder tasks.
- M: `a_starting`, `first_prompt_chars_median`, `first_prompt_chars_p90`, `plan_first_share`, `prompts_before_first_edit_median`, `code_rescope_per_100`.
- Not answered here: which approach suits which kind of task. That needs interviews.

### 8. Loops and schedules

- Q8.1 Do people run agents without typing each prompt? How much?
- H8: Most participants do not run agents on a loop, schedule or trigger (coded from `a_unattended`).
- M: `a_unattended`, `headless_session_share`, `loop_session_share`.
- Limit: agents started by CI or a cloud scheduler leave no local log.

### 9. Collisions and outside limits

- Q9.1 How often is a prompt sent while another agent runs in the same checkout?
- Q9.2 How often do limits and failures force a detour?
- No hypothesis. Described only.
- M: `same_checkout_share`, `worktree_session_share`, `code_collision_per_100`, `code_outside_per_100`.

## Known weaknesses

- Participants are self-selected friends who are developers. Results describe them, not developers in general.
- This page and the teaser name what the first case found. Participants are primed before they answer.
- Free answers are coded by one person after the fact. Categories and counts are a judgement, not a measurement.
- Only local logs are covered. Web and cloud agents are missing; `a_unlogged` says roughly how much.
- Orientation and go-ahead detection uses fixed English and German word lists.
- The collector takes anonymous posts. A wrong or fake submission can only be spotted by implausible numbers.
