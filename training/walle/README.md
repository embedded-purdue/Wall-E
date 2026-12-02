# Wall-E tree training data

About 900 hand-reviewed pairs of a spoken request and a **behavior tree** (a small XML program listing the
robot's steps and what to do if one fails), used to fine-tune the small model that writes trees for Wall-E.
Each of three people writes 300. The trees may only use Wall-E's 11 skills.
The AI-instructions for writing them are in
[`.claude/skills/generate-tree-data/SKILL.md`](../../.claude/skills/generate-tree-data/SKILL.md); this section
explains the data, the rules and how they changed. Everything is still marked `needs_human_review`.

## Where the data is

`generated/<person>.json`, one file per person. Refusals (requests Wall-E should decline) have no tree.

| File | On this branch | After the fix branch |
|---|---|---|
| `monish.json` | 300 trees + 30 refusals, passes all checks | same |
| `akshat.json` | 270 trees + 30 refusals, **original version, fails the current rules** | rewritten to pass |
| `adwaiy.json` | 299 trees, **original version, fails the current rules** | rewritten to pass |

The teammates' fixes are on branch `monishramj/fix-teammate-trees` (one commit, for the authors to accept or redo).
With them applied there are 869 trees and 60 refusals, 31 trees short of 900 (Akshat 30, Adwaiy 1).

## How to use it

From the repository root (needs `pyyaml`: `pip install pyyaml`):

```bash
T=.claude/skills/generate-tree-data/gen_tools.py
python3 $T plan monish -n 30        # which examples to write next (balanced across everyone's data)
python3 $T check --only monish      # validate one person's file; must print "0 problem(s)"
python3 $T check                    # full audit of all files (on this branch, reports the teammates' old files)
```

`check` only writes to the `--only` person's file (it stamps a train/validation `split`).

## The rules, and why

| Rule | Why |
|---|---|
| **Find before acting.** Every `NavigateTo`, `LookAt`, `Grab` and `IsAt` target, `user` and `home` included, needs an earlier `IsVisible`/`SearchFor` for the same exact name. | The real robot only learns a location after a search writes it to the blackboard (the shared memory the skills read). The mock robot used to treat `user` and `home` as always known, which hid this. |
| **Exact names.** The find and the step that uses it must use the identical text, including case. | The blackboard key is the exact string. |
| **Failure path.** More than one step, and the top node is a `Fallback` ending in a `Say` or `Express` that describes the unfinished task. | A tree with no plan for failure leaves the robot silent or stuck. |
| **Approved cans only for `Crush`.** | The BT contract allows only empty aluminum cans. |
| **A `Say` line is used at most 5 times.** | A small model learns repeated lines as canned phrases. |
| **Runs on the mock robot, and a failed step counts as an error** even if the failure line then succeeds. | Otherwise the outer failure line would hide real failures. |
| **Near-duplicates and the test set.** Requests too close to the held-out test set or to anyone's data are rejected. | The test set must stay unseen for fair scoring. |

## Changelog

**The original problem (Nov 19-20).** Akshat found that many trees passed the mock robot but would fail on the
real one: targets such as `user` were navigated to without a search, and many trees were a single action with no
failure handling. Under the new rules 710 of the existing items failed.

1. **Checker and planner** (`53a8937`; originally `a43f17e`, `7eb5236`, `68db0b4`, `02683a7`). Added the find-first
   and failure-path rules, `check --only`, a planner that balances the whole team's data, and the repeat cap.
   Independent review found and fixed three bugs in the first version (the outer failure line made every tree pass the
   mock test; the hint balancer gave every cell a hint; `--only` could hide the selected person's problems). A later
   pass made find-first compare exact names and restricted `Crush` to approved cans. A last pass (`529c549`)
   simplified the checker and planner: find-first reads the tree top to bottom (a stricter version that followed what
   can actually run gave the same results on all 869 trees, so it was removed), hints are chosen at random at 25%, and
   one command-line style is used.
2. **Monish's data** (`e791171`; originally 14 commits). 300 trees and 30 refusals, reviewed by two independent
   reviewers. Review fixes: more location hints, task-level failure lines instead of lines that blame one step,
   "are you at X?" questions that check without searching, and more varied phrasing.
3. **Teammates' data** (`f4500cb` on `monishramj/fix-teammate-trees`). Rewrote only the tree of 231 Akshat and
   259 Adwaiy items (ids, requests and all other fields unchanged), made the mock robot treat `user` and `home` as
   known only after a find, and updated 34 expected trees in the test set. Review notes for each author are in
   `REVIEW_akshat.md` and `REVIEW_adwaiy.md`.
4. **Branch cleanup.** `generation-skill` was merged into this branch (`dd2a30e`). The earlier Claude scaffolding
   (draft BT schema, seed data and exporter, baseline report, five test-set row edits) is not part of this branch.
   It remains on `origin/monish/nlp-baseline` and at `c5aad46`.

## Recovering earlier states

Original commits from before the regrouping are kept as tags: `backup/gen-skill-before-squash`,
`backup/fix-trees-before-regroup`, `backup/checker-hardening` and `backup/bt-training-data-before-merge`.
To undo the whole integration: `git revert -m 1 dd2a30e`. The pipeline and data commits can also be reverted on
their own.

## Open issues

- **"Are you at X?" questions.** Under find-first they start a search before answering. Monish's 8 are fixed to check
  visibility only; 14 of Akshat's and Adwaiy's, and test row `req_044`, are left for their authors to decide.
- **Test set and Google Sheet.** The sheet needs the same edits as `test_set.csv`. Ten rows are left for Akshat.
- **Runner.** The BT runner supports 5 of the 11 skills, and every tree uses `Say`, so none load yet. The data is
  validated against the schema and the mock robot, not the real one.
- **Not done:** 31 missing trees, 6 near-duplicate requests and 4 refusals without an emotion (Akshat), human review
  of the data, and the step that converts the trees to the fine-tuning format (not built yet).
