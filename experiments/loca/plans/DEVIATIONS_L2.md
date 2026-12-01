# Deviations from ANALYSIS_PLAN_L2.md (LOCA relay runs)

> **Public copy.** This copy changes only internal names, cluster job and commit IDs, and file paths. The job reports and gate outputs it mentions are not included in this repository. The gate can be run again on the archives in `../data/` (`../README.md`).

The plan is unchanged since it was frozen on Nov 26, before the first run. This file records each later change to the procedure, with its reason. Newest last.

## 1. The gate's rules, corrected after the pilot (Nov 26)
**What happened.** The pilot (repeat 1) failed the gate with 3 failed checks. They came from two episodes, and neither was a setup error.
- **B0 state2.** "Every WooCommerce call in the trajectories passed through the relay" failed. The trajectory had 5 WooCommerce calls and the relay's log had 4.
  - The fifth call was `woocommerce_woo_products_categories_get`, a tool that does not exist.
  - LOCA answered it itself ("Tool '...' not found"), so it never reached the service.
- **B3 state0.** "The plan chose products once per episode" failed, because Qwen never read a product through WooCommerce in that episode.
  - It ran three Python scripts that did not touch the store, created the clearance category, and claimed it was done (7 steps).
  - The plan acts on the first product read, so it had nothing to act on.
  - "The same products were changed in every system" failed for the same episode.

**What was checked on all 15 episodes of the pilot:**
- In every episode, the WooCommerce calls that reached the service are exactly the relay's logged calls, tool by tool. The one exception is the unknown tool above.
- No WooCommerce call had malformed arguments.
- Every product in the clearance category at the end got there through a write the relay passed on.
- Qwen's Python code never touched the store.
  - B3 state0's scripts were stubs.
  - B3 state1's Python call named a tool that does not exist (`python_execute`), so it never ran.
- The plan ran exactly once in each episode where Qwen read a product.

**The change** (`score_relay.py`, covered by the second test in `test_score_relay.py`):
- **Unknown tools:** a call that LOCA answered as an unknown tool is not expected in the relay's log. Every other WooCommerce call in the trajectory must match the relay's log exactly, tool by tool. Before, the relay only had to log at least as many calls as the trajectory had calls with valid arguments.
- **The plan:** it must run once in each episode where Qwen read a product, and not otherwise. An episode with no product read is listed as INFO.
- **Same products:** the same products must be changed in every system where the plan ran.
- **New check:** every product in the clearance category got there through a write the relay passed on.
- **No outcome counts:** the summary lines now print setup counts only (see 2).

**Result.**
- The pilot ran the code as committed on Nov 26. The copies of the scripts that came back with the job are byte-identical to it.
- The corrected gate passes on the pilot's own outputs. The job's report is kept as it came back.
- `relay.py`, the job and all settings are unchanged, so repeat 2 runs exactly as the pilot did. Only the gate, which runs after the episodes, is new.
- The plan treats a job that fails the gate for a setup reason as a setup failure. The pilot had no setup failure, so it is repeat 1 of the analysis.

**For the analysis:**
- Repeat 1's B3 state0 has no changed products.
- The unit (repeat 1, state0) stays in the analysis, as `score_relay.py` already handled it before the first run. Each system contributes the products changed in it, so in repeat 1, B3 has 12 changed products and B0 and B4 have 15.
- The write-up states these denominators.

## 2. The pilot's outcome counts were visible (Nov 26)
- The plan checks the pilot for setup errors only. But the gate's summary lines in the pilot's report also printed outcome counts: stale first writes, refusals, resends, wrong writes landed and steps.
- So these counts were seen before repeat 2 was submitted.
- Repeat 2 was already planned, and its submission depends only on the setup checks, so nothing was decided from them.
- The summary lines now print setup counts only. Repeat 2's outcomes are then not seen before the third repeat is decided, as the plan requires.
- No analysis table has been computed from the pilot.

## 3. The scorer's clock for an episode with no plan (Nov 26)
- **The problem:** the grader's rule needs the current time, for the days in stock. `score_relay.py` took it from the plan's event. So for an episode with no plan, it computed no category result.
  - That left the episode out of recall, and counted it with no other wrong moves without looking.
  - It was still counted as a failed category check.
- **The fix:** with no plan, it now takes the container's time when the relay stopped. This brings the scorer in line with the plan, which defines these outcomes per episode, for every episode.
- **Affected so far:** only repeat 1's B3 state0.

## 4. The gate's relay rule, corrected after repeats 2 and 3 (Nov 28)
**What happened.** Both jobs ran to the end on H200s (LOCA exit 0 after 2557 s and 1322 s). Both gates failed on one rule only, "one relay carried each episode's WooCommerce calls". Repeat 2 failed it once (B3 state2), and repeat 3 three times (B0 state2, B3 state2 and B4 state0).
- In each of these four episodes, Qwen made no WooCommerce call at all. The rule required exactly one relay with calls, so an episode with no call could not pass.
- In two of them, Qwen first ran Python scripts (6 in repeat 2's B3 state2, 1 in repeat 3's B0 state2). Every script stopped with a SyntaxError, so none of them ran.
- All four episodes ended on an answer whose tool call LOCA could not parse (`<tool_call>` text with malformed JSON). LOCA ran no tool and ended the episode. In repeat 3's B3 state2 and B4 state0, this was Qwen's first answer.

**What was checked in these four episodes (setup facts only):**
- One relay started, with the right system and repeat, and stopped cleanly (exit code 0) when LOCA closed it. It carried no call.
- LOCA offered Qwen the same 101 tools as in every other episode, 55 of them WooCommerce's. Each system's proxy saw one tool list across all its episodes.
- Each unparsed answer matches a tool-parser error in vLLM's log: 12 across repeats 2 and 3 (11 JSON decode errors and one missing key), for 12 unparsed answers. The pilot had 2 of the same kind. An unparsed call never runs, so it cannot reach the store.
- The other checks pass. Among them, the WooCommerce calls that reached the service are exactly the relay's (none here), and every product in the clearance category got there through a write the relay passed on.
- In all 45 episodes of the three repeats, exactly one relay started.
- `relay.py`, `run_relay.sh` and the `uv` shim are unchanged since the pilot, so all three repeats ran the same relay.

**The change** (`score_relay.py`, covered by the third test in `test_score_relay.py`):
- **The relay rule:** a relay must start in every episode. Exactly one relay must carry the episode's WooCommerce calls, and no relay may carry a call in an episode where Qwen made no call that reached the service. An episode with no call is listed as INFO. Before, the rule required one relay with calls in every episode.
- **A label:** the check that compares the plan's choices now reads "the plan chose the same products in every system where it ran". It compared the chosen products before too, and the old label said "changed" (see the notes below).

**Result.**
- The jobs ran `score_relay.py` as uploaded on Nov 26 (23,044 bytes). Their reports are kept as they came back.
- The corrected gate passes on all three repeats, the pilot included.
- No job failed for a setup reason, so all three are analysed: 15 units of (repeat, state).
- **Denominators for the write-up** (changed products, from the gate's setup lines):

  | Repeat | B0 | B3 | B4 |
  |---|---|---|---|
  | 1 | 15 | 12 | 15 |
  | 2 | 15 | 12 | 15 |
  | 3 | 12 | 12 | 9 |
  | all | 42 | 36 | 39 |

## 5. The scorer's repeat number for an episode with no WooCommerce call (Nov 28)
- **The problem:** `score_relay.py` took an episode's repeat from the relay that carried its calls. An episode with no call has no such relay, so its repeat was empty.
  - The analysis keeps a unit only if all three systems have it, so it would have dropped the unit in all three systems without saying so.
  - On these data, that is 3 of the 15 units: (repeat 2, state2), (repeat 3, state2) and (repeat 3, state0).
  - The new test found it before any analysis was run on the repeats.
- **The fix:** the repeat comes from the episode's relay start, with or without calls.
  - In all 45 episodes, the repeat now matches the archive, and the clock and the category check are computed.
  - All 15 units are in all three systems.
- This brings the scorer in line with the plan, which defines the outcomes for every unit.

**What was looked at for 4 and 5, and what was not.**
- For the four episodes, we read setup records: the relay's events, the tool lists, the trajectories' tool calls by name, the Python replies and the end of the last answer.
- For the note on unchanged products below, we read the relay's log of repeat 3's B4 state3. The tail of one unparsed answer in another episode (repeat 3, B4 state4) was printed in the same check.
- No outcome table was computed until both changes were committed.

## Decisions the plan left for later (not deviations)
- **A third repeat: yes, decided Nov 26 at about 23:55.** Repeats 2 and 3 were submitted together.
  - The decision was made by time alone, as the plan says. The pilot took about 80 minutes, and the freeze is days away.
  - It was made before any outcome of repeat 2 existed.
  - The analysis then has 15 units of (repeat, state).

## Added after the planned analysis was read (Nov 30, not deviations)
- **The secondary contrasts.** The plan gives the secondary outcomes "the same contrasts, reported as descriptive", but `score_relay.py` printed only the primary ones. It now prints them too, from the same units, bootstrap and seed as the primary, so the same draws.
  - Regenerating `../results/relay/relay_analysis_r123.md` only added lines. The primary lines and `relay_targets_r123.csv` are unchanged.
  - `test_score_relay.py` checks three of the new lines on the scripted case.
- **Exploratory checks of the recall result** (`../analysis/loca_l2_exploratory.py`, output in `../results/relay/relay_exploratory_r123.md`). They are not in the plan, change no planned number and are reported as exploratory.
  - They show how the refused calls were made up, what the agent wrote after a refusal, and recall and steps where B3 or B4 refused something or nothing (with B0 in the same units).
  - They also show how the episodes ended.

## Notes for the write-up (not deviations)
- **Duplicate category:** in 3 pilot episodes, Qwen created a second category named "Outlet/Clearance".
  - The grader takes the first category with one of its names (id 4 in every episode), and so does `score_relay.py`.
  - So a product moved into the second category counts as not in the clearance category, as it does for the grader.
- **Exit codes:** the job's exit code does not carry the gate's result (the pilot returned 0 with a failed gate). The gate's last line does.
- **A rare relay failure:** if an episode ended within about 20 ms of Qwen's first product read, the relay's change could fail with "the service has gone". The new test showed this with a scripted agent.
  - It did not happen in any of the three repeats.
  - It needs the episode to end without another reply from Qwen, and a reply takes seconds.
  - If it happens, the gate shows it as a relay error.
  - `relay.py` is left unchanged, so both repeats run the same relay.
- **A chosen product the agent never reads is not changed.** The relay changes a chosen product right after Qwen has read it, at once if Qwen read it before the plan ran.
  - In repeat 3's B4 state3, Qwen read only the first page of the product list (20 of 36 products), and none of the 3 chosen products was on it. So none was changed, and B4 has 9 changed products in repeat 3.
  - The analysis counts changed products only, as `score_relay.py` did before the first run.
  - The plan's wording ("For each, it records 12 more sales") leaves this out, so the write-up says it.
- **Unparsed tool calls.** The job's report also prints the smoke test's checks, and their "tool calls parse" check fails in most systems.
  - Qwen sometimes writes a tool call whose JSON LOCA cannot parse: 2 in the pilot, 4 in repeat 2 and 8 in repeat 3. Each matches a parser error in vLLM's log.
  - Such a call never runs. It happens in every system, and it is not part of the plan's gate.
