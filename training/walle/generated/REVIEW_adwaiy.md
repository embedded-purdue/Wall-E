# Review: `training/walle/generated/adwaiy.json`

## Summary & Rule Counts (Before vs After)

- **Total items**: 299 (299/300 task trees + 0 refusals; missing 1 grab item to reach 300/300 quota: grab 44/45).
- **Items modified (`tree_xml` only)**: 259
- **Items left unchanged**: 40 (task trees that already passed all structural rules: `find_then_say_result`, `look_only_if_visible`, `say_if_visible`, `report_if_visible`, `express_if_visible`).

| Rule | Before | After |
|---|---:|---:|
| `find-first` | 53 | 0 |
| `find-first-home/isat` | 29 | 0 |
| `failure-path` (top-level Fallback) | 252 | 0 |
| `failure-path` (single-leaf tree) | 47 | 0 |
| `say-repeat` (>5 identical Say texts) | 0 | 0 |
| Near-duplicate requests | 6 | 6 |
| **Total checker problems** | **387** | **6** |

## Needs the author

- **Location questions** (`report_if_at`): `adwaiy-033`, `adwaiy-042`, `adwaiy-082`, `adwaiy-091`, `adwaiy-115`, `adwaiy-231`, and `adwaiy-286` now run `SearchFor` before `IsAt` when the target is out of view. `Sequence(IsVisible x, IsAt x)` keeps the request a pure question and still passes the structural rules. The author can choose whether to search.

## Other problems seen (left unchanged per spec)

- **Missing quota**: 299/300 non-refusal trees (`grab` is 44/45; 1 grab item missing) and 0 refusal items.
- **Near-duplicates (6 items, token Jaccard >= 0.6 with `akshat.json`)**:
  - `adwaiy-053`: `'uh show me your sad face'` ~ `akshat-265` `'Sad face.'`
  - `adwaiy-066`: `'Arm down. Rest.'` ~ `akshat-190` `'Arm to rest.'`
  - `adwaiy-160`: `'yo stick that claw out in front'` ~ `akshat-189` `'stick the claw out front then grin'`
  - `adwaiy-239`: `'Can you wave at the cat and say hi to her?'` ~ `akshat-256` `'um wave and then say hi to the cat'`
  - `adwaiy-278`: `'Is the calculator anywhere you can see right now?'` ~ `akshat-196` `'um can you see a sock anywhere right now'`
  - `adwaiy-292`: `'Look this way, toward me.'` ~ `akshat-263` `'Would you look my way, please?'`

- Combined distribution warning: `find_go_grab_then_express` occurs 31 times across both lanes (fair share 20.7).

## Changed Items

| ID | Rule(s) Broken | Change |
|---|---|---|
| `adwaiy-000` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E searched everywhere, no coaster!') |
| `adwaiy-001` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't bring the cup over to you!") |
| `adwaiy-002` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't drop the lunchbox off at home!") |
| `adwaiy-003` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't pick up the deck of cards!") |
| `adwaiy-004` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't crush the empty energy drink can!") |
| `adwaiy-005` | failure-path (top-level) | wrapped tree in Fallback(..., Say "That empty iced tea can gave Wall-E's compactor trouble!") |
| `adwaiy-006` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't spot the juice bottle.") |
| `adwaiy-007` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say 'No luck taking the frisbee back to the dock!') |
| `adwaiy-008` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't make it to the hat!") |
| `adwaiy-009` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't put the towel at the cardboard box!") |
| `adwaiy-010` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's gripper missed the notebook!") |
| `adwaiy-012` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't turn to see you!") |
| `adwaiy-013` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck finding the bowl!') |
| `adwaiy-015` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Where did that stapler go? Wall-E can't see it.") |
| `adwaiy-016` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's eyes froze up!") |
| `adwaiy-018` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E scanned around, but no pen in sight.') |
| `adwaiy-019` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't hand over the headphones!") |
| `adwaiy-021` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck grabbing the stapler for Wall-E.') |
| `adwaiy-022` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't make that face right now!") |
| `adwaiy-024` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'No luck delivering the notebook to you!') |
| `adwaiy-025` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck squashing the empty ginger ale can!') |
| `adwaiy-026` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck dropping the lunchbox on the toy bin!') |
| `adwaiy-028` | failure-path (top-level) | wrapped tree in Fallback(..., Say "The blue folder was out of Wall-E's reach!") |
| `adwaiy-029` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No clear path to the sock for Wall-E.') |
| `adwaiy-030` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E had trouble bringing you the bowl!') |
| `adwaiy-031` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't get eyes on the eraser!") |
| `adwaiy-032` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E searched everywhere, no juice bottle!') |
| `adwaiy-033` | find-first-home/isat | added Fallback(IsVisible, SearchFor) before IsAt 'home' |
| `adwaiy-034` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's expression display glitched!") |
| `adwaiy-035` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't pick up the coaster!") |
| `adwaiy-036` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's gripper missed the sock!") |
| `adwaiy-038` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck grabbing the rubber duck for Wall-E.') |
| `adwaiy-039` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't spot the cup.") |
| `adwaiy-040` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't leave the headphones at home base!") |
| `adwaiy-041` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't reach the hat to announce it!") |
| `adwaiy-042` | find-first-home/isat | added Fallback(IsVisible, SearchFor) before IsAt 'user' |
| `adwaiy-043` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's arm refused to budge!") |
| `adwaiy-044` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't crush the empty ginger ale can!") |
| `adwaiy-045` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Oops, Wall-E's arm got stuck mid-move!") |
| `adwaiy-046` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck showing that mood for Wall-E!') |
| `adwaiy-047` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck finding the cup!') |
| `adwaiy-048` | failure-path (top-level) | wrapped tree in Fallback(..., Say "That empty iced tea can gave Wall-E's compactor trouble!") |
| `adwaiy-049` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E tried looking at the deck of cards, but couldn't!") |
| `adwaiy-050` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E tried placing the pen by the recycling bin, but failed!') |
| `adwaiy-051` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't drop the shoe off at home!") |
| `adwaiy-052` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "Where are you? Wall-E can't look your way!") |
| `adwaiy-053` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E tried to show that feeling, but couldn't!") |
| `adwaiy-054` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't put the towel at the doormat!") |
| `adwaiy-055` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E tried rolling to the lunchbox, but couldn't get there!") |
| `adwaiy-056` | failure-path (top-level) | wrapped tree in Fallback(..., Say "The eraser was out of Wall-E's reach!") |
| `adwaiy-057` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck squashing the empty energy drink can!') |
| `adwaiy-058` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't pull off that arm move!") |
| `adwaiy-059` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't spot you to roll over!") |
| `adwaiy-060` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Where did that headphones go? Wall-E can't see it.") |
| `adwaiy-061` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E tried fetching the blue folder, but got stuck!') |
| `adwaiy-062` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E scanned around, but no frisbee in sight.') |
| `adwaiy-063` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't roll over to tell you!") |
| `adwaiy-065` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's visor stayed blank!") |
| `adwaiy-066` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "That arm pose didn't work out for Wall-E!") |
| `adwaiy-067` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't crush the empty ginger ale can!") |
| `adwaiy-068` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't pick up the coaster!") |
| `adwaiy-069` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E searched everywhere, no stapler!') |
| `adwaiy-070` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "Wall-E's neck wouldn't turn toward you!") |
| `adwaiy-071` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's eyes froze up!") |
| `adwaiy-072` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't make that face right now!") |
| `adwaiy-073` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'No luck getting the hat into your hands!') |
| `adwaiy-074` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't spot the juice bottle.") |
| `adwaiy-075` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's gripper missed the bowl!") |
| `adwaiy-076` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's expression display glitched!") |
| `adwaiy-077` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck finding the sock!') |
| `adwaiy-078` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck grabbing the notebook for Wall-E.') |
| `adwaiy-079` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E lost track of you before speaking!') |
| `adwaiy-080` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's servo squeaked and stopped!") |
| `adwaiy-081` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't hand over the sock!") |
| `adwaiy-082` | find-first-home/isat | added Fallback(IsVisible, SearchFor) before IsAt 'home' |
| `adwaiy-083` | failure-path (top-level) | wrapped tree in Fallback(..., Say "The pen was out of Wall-E's reach!") |
| `adwaiy-084` | failure-path (top-level) | wrapped tree in Fallback(..., Say "No luck moving Wall-E's arm like that!") |
| `adwaiy-085` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Where did that rubber duck go? Wall-E can't see it.") |
| `adwaiy-086` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck dropping the cup on the low shelf!') |
| `adwaiy-087` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't bring the eraser over to you!") |
| `adwaiy-088` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E had trouble bringing you the towel!') |
| `adwaiy-089` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E got stuck trying to reach the hat.') |
| `adwaiy-090` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E scanned around, but no notebook in sight.') |
| `adwaiy-091` | find-first-home/isat | added Fallback(IsVisible, SearchFor) before IsAt 'user' |
| `adwaiy-092` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'No luck getting the bowl into your hands!') |
| `adwaiy-093` | failure-path (top-level) | wrapped tree in Fallback(..., Say "That empty energy drink can gave Wall-E's compactor trouble!") |
| `adwaiy-095` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't make it to the deck of cards!") |
| `adwaiy-096` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E tried placing the headphones by the desk, but failed!') |
| `adwaiy-097` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say 'No luck taking the juice bottle back to the dock!') |
| `adwaiy-098` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't make it over to share that!") |
| `adwaiy-099` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E tried moving the claw, no dice!') |
| `adwaiy-100` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't hand over the blue folder!") |
| `adwaiy-101` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck squashing the empty iced tea can!') |
| `adwaiy-102` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck showing that mood for Wall-E!') |
| `adwaiy-103` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't crush the empty ginger ale can!") |
| `adwaiy-104` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say 'Wall-E looked around, but missed you!') |
| `adwaiy-105` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's arm joints need oil for that pose!") |
| `adwaiy-106` | failure-path (top-level) | wrapped tree in Fallback(..., Say "That empty iced tea can gave Wall-E's compactor trouble!") |
| `adwaiy-107` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't leave the shoe at home base!") |
| `adwaiy-108` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't pick up the stapler!") |
| `adwaiy-109` | find-first-home/isat, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't find the way back to the dock!") |
| `adwaiy-110` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No clear path to the shoe for Wall-E.') |
| `adwaiy-111` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's gripper missed the blue folder!") |
| `adwaiy-112` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't drop the lunchbox off at home!") |
| `adwaiy-113` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's arm refused to budge!") |
| `adwaiy-114` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck grabbing the notebook for Wall-E.') |
| `adwaiy-115` | find-first-home/isat | added Fallback(IsVisible, SearchFor) before IsAt 'home' |
| `adwaiy-116` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "No luck lining up Wall-E's eyes on you!") |
| `adwaiy-117` | failure-path (top-level) | wrapped tree in Fallback(..., Say "The rubber duck was out of Wall-E's reach!") |
| `adwaiy-118` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't turn to see you!") |
| `adwaiy-119` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say 'No luck taking the towel back to the dock!') |
| `adwaiy-120` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck getting to the stapler to speak!') |
| `adwaiy-122` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E tried rolling to the headphones, but couldn't get there!") |
| `adwaiy-123` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E got stuck trying to reach the hat.') |
| `adwaiy-125` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Oops, Wall-E's arm got stuck mid-move!") |
| `adwaiy-127` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't reach the frisbee to announce it!") |
| `adwaiy-128` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't pull off that arm move!") |
| `adwaiy-129` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't leave the coaster at home base!") |
| `adwaiy-130` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't put the eraser at the laundry basket!") |
| `adwaiy-131` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'No luck delivering the cup to you!') |
| `adwaiy-132` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't make it to the deck of cards!") |
| `adwaiy-133` | failure-path (top-level) | wrapped tree in Fallback(..., Say "That arm pose didn't work out for Wall-E!") |
| `adwaiy-134` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E searched everywhere, no hat!') |
| `adwaiy-135` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck squashing the empty energy drink can!') |
| `adwaiy-136` | find-first-home/isat, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E's charging dock is nowhere in sight!") |
| `adwaiy-137` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's servo squeaked and stopped!") |
| `adwaiy-138` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't pick up the pen!") |
| `adwaiy-139` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's gripper missed the stapler!") |
| `adwaiy-140` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "Where are you? Wall-E can't look your way!") |
| `adwaiy-141` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No clear path to the deck of cards for Wall-E.') |
| `adwaiy-142` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E tried to come to you, but the way's blocked.") |
| `adwaiy-143` | failure-path (top-level) | wrapped tree in Fallback(..., Say "No luck moving Wall-E's arm like that!") |
| `adwaiy-144` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E had trouble bringing you the shoe!') |
| `adwaiy-146` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E tried rolling to the headphones, but couldn't get there!") |
| `adwaiy-148` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E got stuck trying to reach the cup.') |
| `adwaiy-149` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E tried to show that feeling, but couldn't!") |
| `adwaiy-150` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck dropping the juice bottle on the low shelf!') |
| `adwaiy-152` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't spot the bowl.") |
| `adwaiy-153` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't crush the empty energy drink can!") |
| `adwaiy-154` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E tried moving the claw, no dice!') |
| `adwaiy-155` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's arm joints need oil for that pose!") |
| `adwaiy-156` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck grabbing the blue folder for Wall-E.') |
| `adwaiy-157` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't roll over to tell you!") |
| `adwaiy-158` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's visor stayed blank!") |
| `adwaiy-159` | failure-path (top-level) | wrapped tree in Fallback(..., Say "That empty iced tea can gave Wall-E's compactor trouble!") |
| `adwaiy-160` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's arm refused to budge!") |
| `adwaiy-163` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Oops, Wall-E's arm got stuck mid-move!") |
| `adwaiy-164` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't make it to the sock!") |
| `adwaiy-167` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck squashing the empty ginger ale can!') |
| `adwaiy-168` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's eyes froze up!") |
| `adwaiy-169` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't pull off that arm move!") |
| `adwaiy-170` | failure-path (top-level) | wrapped tree in Fallback(..., Say "The rubber duck was out of Wall-E's reach!") |
| `adwaiy-171` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't make that face right now!") |
| `adwaiy-172` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck finding the shoe!') |
| `adwaiy-173` | failure-path (top-level) | wrapped tree in Fallback(..., Say "That arm pose didn't work out for Wall-E!") |
| `adwaiy-174` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's expression display glitched!") |
| `adwaiy-175` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "Wall-E's neck wouldn't turn toward you!") |
| `adwaiy-176` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck showing that mood for Wall-E!') |
| `adwaiy-177` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E lost track of you before speaking!') |
| `adwaiy-178` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E tried fetching the towel, but got stuck!') |
| `adwaiy-179` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No clear path to the coaster for Wall-E.') |
| `adwaiy-180` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Where did that headphones go? Wall-E can't see it.") |
| `adwaiy-181` | find-first-home/isat, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't make it home right now.") |
| `adwaiy-183` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't drop the eraser off at home!") |
| `adwaiy-185` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't pick up the hat!") |
| `adwaiy-186` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'No luck getting the cup into your hands!') |
| `adwaiy-187` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't bring the frisbee over to you!") |
| `adwaiy-188` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E scanned around, but no juice bottle in sight.') |
| `adwaiy-191` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't crush the empty ginger ale can!") |
| `adwaiy-192` | failure-path (top-level) | wrapped tree in Fallback(..., Say "That empty energy drink can gave Wall-E's compactor trouble!") |
| `adwaiy-193` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's gripper missed the notebook!") |
| `adwaiy-194` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'No luck delivering the deck of cards to you!') |
| `adwaiy-195` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't hand over the stapler!") |
| `adwaiy-196` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck squashing the empty iced tea can!') |
| `adwaiy-198` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't get eyes on the headphones!") |
| `adwaiy-200` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E tried fetching the coaster, but got stuck!') |
| `adwaiy-201` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E tried to show that feeling, but couldn't!") |
| `adwaiy-202` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck grabbing the frisbee for Wall-E.') |
| `adwaiy-203` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck getting to the eraser to speak!') |
| `adwaiy-204` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's servo squeaked and stopped!") |
| `adwaiy-206` | failure-path (top-level) | wrapped tree in Fallback(..., Say "No luck moving Wall-E's arm like that!") |
| `adwaiy-209` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E tried moving the claw, no dice!') |
| `adwaiy-210` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E tried rolling to the deck of cards, but couldn't get there!") |
| `adwaiy-211` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's arm joints need oil for that pose!") |
| `adwaiy-212` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say 'Wall-E looked around, but missed you!') |
| `adwaiy-213` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say 'No luck taking the cup back to the dock!') |
| `adwaiy-214` | failure-path (top-level) | wrapped tree in Fallback(..., Say "The juice bottle was out of Wall-E's reach!") |
| `adwaiy-215` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't bring the stapler over to you!") |
| `adwaiy-216` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't make it over to share that!") |
| `adwaiy-217` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E searched everywhere, no towel!') |
| `adwaiy-218` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E got stuck trying to reach the notebook.') |
| `adwaiy-219` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't pick up the bowl!") |
| `adwaiy-220` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's visor stayed blank!") |
| `adwaiy-221` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's arm refused to budge!") |
| `adwaiy-222` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "No luck lining up Wall-E's eyes on you!") |
| `adwaiy-223` | find-first-home/isat, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say 'No luck rolling back to home base!') |
| `adwaiy-224` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't make it to the hat!") |
| `adwaiy-225` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's gripper missed the blue folder!") |
| `adwaiy-226` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E tried placing the rubber duck by the toy bin, but failed!') |
| `adwaiy-228` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No clear path to the coaster for Wall-E.') |
| `adwaiy-229` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Where are you? Wall-E couldn't reach you!") |
| `adwaiy-230` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't spot the stapler.") |
| `adwaiy-231` | find-first-home/isat | added Fallback(IsVisible, SearchFor) before IsAt 'user' |
| `adwaiy-232` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't leave the rubber duck at home base!") |
| `adwaiy-233` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't turn to see you!") |
| `adwaiy-234` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "Where are you? Wall-E can't look your way!") |
| `adwaiy-235` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E had trouble bringing you the sock!') |
| `adwaiy-236` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E tried rolling to the shoe, but couldn't get there!") |
| `adwaiy-237` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck grabbing the hat for Wall-E.') |
| `adwaiy-238` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't roll over to tell you!") |
| `adwaiy-239` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Oops, Wall-E's arm got stuck mid-move!") |
| `adwaiy-240` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E tried looking at the deck of cards, but couldn't!") |
| `adwaiy-241` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't crush the empty energy drink can!") |
| `adwaiy-242` | failure-path (top-level) | wrapped tree in Fallback(..., Say "The pen was out of Wall-E's reach!") |
| `adwaiy-243` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't get eyes on the notebook!") |
| `adwaiy-244` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't pull off that arm move!") |
| `adwaiy-245` | failure-path (top-level) | wrapped tree in Fallback(..., Say "That empty ginger ale can gave Wall-E's compactor trouble!") |
| `adwaiy-247` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'No luck getting the lunchbox into your hands!') |
| `adwaiy-248` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E tried looking at the eraser, but couldn't!") |
| `adwaiy-249` | find-first-home/isat, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't find the way back to the dock!") |
| `adwaiy-250` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck squashing the empty iced tea can!') |
| `adwaiy-251` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'No luck delivering the blue folder to you!') |
| `adwaiy-253` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't hand over the cup!") |
| `adwaiy-255` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't crush the empty energy drink can!") |
| `adwaiy-257` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't pick up the frisbee!") |
| `adwaiy-258` | failure-path (top-level) | wrapped tree in Fallback(..., Say "That arm pose didn't work out for Wall-E!") |
| `adwaiy-259` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E got stuck trying to reach the rubber duck.') |
| `adwaiy-260` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "Wall-E's neck wouldn't turn toward you!") |
| `adwaiy-261` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't make it to the towel!") |
| `adwaiy-262` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't put the shoe at the cardboard box!") |
| `adwaiy-263` | find-first-home/isat, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E's charging dock is nowhere in sight!") |
| `adwaiy-264` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's eyes froze up!") |
| `adwaiy-266` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck dropping the lunchbox on the cardboard box!') |
| `adwaiy-268` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck finding the hat!') |
| `adwaiy-269` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's gripper missed the blue folder!") |
| `adwaiy-270` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't get eyes on the headphones!") |
| `adwaiy-272` | failure-path (top-level) | wrapped tree in Fallback(..., Say "That empty ginger ale can gave Wall-E's compactor trouble!") |
| `adwaiy-274` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Where did that deck of cards go? Wall-E can't see it.") |
| `adwaiy-275` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck squashing the empty iced tea can!') |
| `adwaiy-276` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E tried looking at the stapler, but couldn't!") |
| `adwaiy-277` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E had trouble bringing you the juice bottle!') |
| `adwaiy-279` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't drop the pen off at home!") |
| `adwaiy-280` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E lost sight of you on the way!') |
| `adwaiy-281` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's servo squeaked and stopped!") |
| `adwaiy-282` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No luck grabbing the stapler for Wall-E.') |
| `adwaiy-283` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't make that face right now!") |
| `adwaiy-284` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't crush the empty ginger ale can!") |
| `adwaiy-286` | find-first-home/isat | added Fallback(IsVisible, SearchFor) before IsAt 'home' |
| `adwaiy-287` | find-first-home/isat, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't make it home right now.") |
| `adwaiy-288` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No clear path to the sock for Wall-E.') |
| `adwaiy-289` | failure-path (top-level) | wrapped tree in Fallback(..., Say "The rubber duck was out of Wall-E's reach!") |
| `adwaiy-290` | failure-path (top-level) | wrapped tree in Fallback(..., Say "No luck moving Wall-E's arm like that!") |
| `adwaiy-291` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't spot you to roll over!") |
| `adwaiy-292` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say 'Wall-E looked around, but missed you!') |
| `adwaiy-293` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E tried fetching the blue folder, but got stuck!') |
| `adwaiy-294` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say 'No luck taking the eraser back to the dock!') |
| `adwaiy-295` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't reach the towel to announce it!") |
| `adwaiy-296` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E tried to come to you, but the way's blocked.") |
| `adwaiy-297` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't leave the hat at home base!") |
