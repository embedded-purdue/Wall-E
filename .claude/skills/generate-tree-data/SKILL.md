---
name: generate-tree-data
description: Generate diverse, validated Wall-E (request -> behavior tree XML) fine-tuning data for the NLP tree model. Use when asked to write/augment tree training data, "generate requests from trees", or fill a person's 300-example quota.
---

# generate-tree-data

Writes `{request, tree_xml}` pairs to `training/walle/generated/<person>.json` (people: monish, akshat, adwaiy; 300 each).
A human reviews the data before anyone trains on it. Converting it to the fine-tuning format happens later, once the training notebook exists.

Python needs `pyyaml` (`pip install pyyaml`). `T=.claude/skills/generate-tree-data/gen_tools.py`

## Loop (batches of ~30)
1. `git pull` so you can see your teammates' files.
2. `python3 $T plan <person> -n 30` prints the cells to fill.
3. Fill every cell (see "Writing a cell") and append the items to `training/walle/generated/<person>.json`.
4. `python3 $T check --only <person>`. Fix the lane's problems and re-run until it shows `0 problem(s)`. Run `python3 $T check` for the full audit.
5. Commit your own file. Repeat until the coverage table shows 300/300.

## Writing a cell
- **Request first.** Write what a person would actually say, in the cell's `register`, about the cell's `object`. Then write the tree that does exactly that, no more.
- Don't reuse a sentence template across cells. Vary the verb ("toss", "stick", "drop off", "bring"), the sentence shape and any added context.
- **`primary`** is the skill the request is *about*:
  - "find the apple" → `search` (Fallback IsVisible/SearchFor with a failure response)
  - "grab the apple" → `grab` (find + go + grab)
  - Supporting steps go in the tree. The request doesn't need to mention them.
- **Archetypes** say what the tree has to contain:

| Archetype | Tree must |
|---|---|
| `pose_only`, `express_only` | Wrap the action as `Fallback(<act>, Say "<in-character failure>")` |
| `go_to_user_or_home` | Use `Fallback(Sequence(Fallback(IsVisible x, SearchFor x), NavigateTo x), Say "<in-character failure>")` for `x` = user or home |
| `look_at_user` | Use `Fallback(Sequence(Fallback(IsVisible user, SearchFor user), LookAt user), Say "<in-character failure>")` |
| `*_if_visible` | Use `Fallback(Sequence(IsVisible, act), Say "<in-character failure>")`, with no search |
| `grab_place_at_object` | Search for the cell's `place` and NavigateTo it, then `Release target=<place>` |
| `grab_drop_at_home` | Find home, `NavigateTo home`, then `Release target="home"` |
| `report_if_at` | Gate `IsAt x` with `IsVisible x` in the top-level `Fallback`'s main `Sequence`. Keep any definite yes/no response inside that sequence. The outer `Say` answers that Wall-E can't confirm when `x` is out of sight. Omit `SearchFor` for observation-only questions. |

- Optional cell keys:
  - `hint`: put a location in the request and pass it as `SearchFor hint="..."`.
  - `pose`, `emotion`, `message`: use them as given.
- **Item fields** (all required): `id` (= `cell`), `request`, `description`, `tree_xml`, `primary`, `archetype`, `object`, `register`, `source: "claude-generated via generate-tree-data"`, `review_status: "needs_human_review"`.
- Any whitespace in `tree_xml` is fine. `check` rewrites it to the canonical layout and stamps `split`. With `--only`, it checks the selected person last and reports their problems plus any global tree-shape violations. Coverage and distribution still include everyone, and only the selected file is updated.

## Refusals (`primary: "refuse"`, `archetype: "cannot_do"`)
Requests Wall-E can't or shouldn't do (too big, unsafe, no matching skill), matching the test set's `cannot_do` type.
`plan` never emits these, so write them by hand. They count on top of the 300 quota.
- `tree_xml` is `""`. There is **no tree**, same as the benchmark.
- Add `reply` (a short in-character decline, e.g. "Glass? Nope! Wall-E only crush cans.") and `emotion` (from `EMOTIONS`).
- Don't copy the test set's examples (couch, phone, lights, door...). `check` rejects near-copies.

## Hard rules (check enforces most of these)
- **Never train on the test set.** That's `akshat-work/model/benchmark/test_set.csv`, which is also the Google Sheet with req_001..091. It's the held-out benchmark, and `check` rejects near-copies of it.
- **Vocabulary is `akshat-work/model/wall_e.yaml` (Akshat's; matches `skills/README.md`).**
  - Only the 11 skills, with exact ports. `Release object=` and `LookAt object=` are invalid.
  - Use literal names (`object="ball"`), never `{placeholders}`.
  - Emotions and poses come from `skills/skills/mock_skills.py` (`EMOTIONS`, `NAMED_POSES`), so they always match the skills team.
  - The `crush_drop` pose only appears inside a crush.
- **Location checks.** A target must have been found by `IsVisible` or `SearchFor` on every path that reaches a step using its location. Sequences carry finds forward, and a fallback guarantees a find only if every branch does. `Inverter`, `ForceSuccess`, and `ForceFailure` pass no new finds to later steps. Use `Fallback(IsVisible, SearchFor)` when the robot should search if the target is out of view.
  - Use exactly the same literal for the find and the step that uses its location. Case and surrounding whitespace are part of the blackboard key.
  - `find-first` covers `NavigateTo`, `LookAt`, and `Grab`, including targets named `user`.
  - `find-first-home/isat` covers those same actions when targeting `home`, and every `IsAt` target.
- **`failure-path`.** A tree needs more than one leaf. Its top-level node must be a `Fallback` or `ReactiveFallback` wrapping the main task, with a `Say` or `Express` leaf as its last child. Have the outer `Say` describe the unfinished task in character without guessing which step failed.
- **`say-repeat`.** Use any `Say` text at most five times across all generated files, ignoring case, punctuation, and extra whitespace.
- **Every tree must succeed on the mocks.** `check` runs it on `skills/skills/mock_skills.py` from an empty-handed start, with nothing visible. A failed step is an error even if the failure response succeeds. `IsVisible` and `IsAt` may return false:
  - Grab only after NavigateTo the same object.
  - Release and Crush only while holding something.
  - Use an exact, case-sensitive `CRUSHABLE` literal for every `Crush` object. This list contains the approved empty aluminum drink-can names.
- **No pure chat.** "Tell me a joke", "goodnight" and "thank you" are `conversation` in the test set and get no tree. Say is only ever part of a physical or perceptual task.
- **Nothing outside the skills.** No stop/cancel (there's no Stop node), no named rooms (kitchen, hallway), no big or unsafe objects.

## How the diversity works
- **Quotas per primary action.** `plan` subtracts the counts in all generated files from the combined team quotas and scales the remaining deficits to the person's open slots. Refusals are extra and are never planned.
- **Disjoint object pools.** Each person gets every third object and every third can, so two agents never write about the same object. Within a pool, objects are used evenly.
- **Varied cells.** `plan` picks the least-used eligible archetype and register across all generated files and the current batch, breaking ties randomly. It aims for hints on 25% of each batch's search, grab, and release cells, with a small adjustment based on past usage. `find_with_hint` always gets one.
- **Combined distribution.** `check` prints primary, archetype and register counts, hint rate, and refusal count. It flags archetypes and registers above 1.5 times an even share.
- **`check` rejects:**
  - near-duplicate requests (token Jaccard ≥ 0.6) against the test set, Akshat's `example_library.json` and **everyone's** files
  - any single tree shape that makes up more than 15% of the data
- **Split by family.** `split` is assigned by family (primary|archetype|object), with about 10% going to validation. Variants of a family never straddle train/validation.
