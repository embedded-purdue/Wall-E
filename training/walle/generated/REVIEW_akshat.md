# Review: `training/walle/generated/akshat.json`

## Summary & Rule Counts (Before vs After)

- **Total items**: 300 (270/300 task trees + 30 refusals; missing 30 task trees to reach 300/300 quota: search 27/35, navigate 31/35, grab 40/45, release 36/40, arm 28/30, crush 21/25, look 29/30, say 20/20, express 23/25, query 15/15).
- **Items modified (`tree_xml` only)**: 231
- **Items left unchanged**: 69 (30 refusals + 39 task trees that already passed all structural rules).

| Rule | Before | After |
|---|---:|---:|
| `find-first` | 41 | 0 |
| `find-first-home/isat` | 23 | 0 |
| `failure-path` (top-level Fallback) | 224 | 0 |
| `failure-path` (single-leaf tree) | 31 | 0 |
| `say-repeat` (>5 identical Say texts) | 0 | 0 |
| `missing` `emotion` (refusal items) | 4 | 4 |
| Near-duplicate requests | 6 | 6 |
| **Total checker problems** | **329** | **10** |

## Needs the author

- **Location questions** (`report_if_at`): `akshat-017`, `akshat-026`, `akshat-064`, `akshat-103`, `akshat-161`, `akshat-198`, `akshat-215`, and benchmark row `req_044` now run `SearchFor` before `IsAt` when the target is out of view. `Sequence(IsVisible x, IsAt x)` keeps the request a pure question and still passes the structural rules. The author can choose whether to search.
- **Missing report** (`akshat-022`): the request asks Wall-E to “tell me,” and the tree has no `Say`.
- **Refusal items missing `emotion` (left unchanged per spec)**: `akshat-277`, `akshat-280`, `akshat-283`, `akshat-290` have `primary: "refuse"` with empty `emotion`.

## Other problems seen (left unchanged per spec)

- **Missing quota**: 270/300 non-refusal trees (30 remaining across search -8, navigate -4, grab -5, release -4, arm -2, crush -4, look -1, express -2).
- **Near-duplicates (6 items, token Jaccard >= 0.6 with `adwaiy.json`)**:
  - `akshat-189`: `'stick the claw out front then grin'` ~ `adwaiy-160` `'yo stick that claw out in front'`
  - `akshat-190`: `'Arm to rest.'` ~ `adwaiy-066` `'Arm down. Rest.'`
  - `akshat-196`: `'um can you see a sock anywhere right now'` ~ `adwaiy-278` `'Is the calculator anywhere you can see right now?'`
  - `akshat-256`: `'um wave and then say hi to the cat'` ~ `adwaiy-239` `'Can you wave at the cat and say hi to her?'`
  - `akshat-263`: `'Would you look my way, please?'` ~ `adwaiy-292` `'Look this way, toward me.'`
  - `akshat-265`: `'Sad face.'` ~ `adwaiy-053` `'uh show me your sad face'`
- **Named room mentioned in request**: `akshat-135` mentions `'living room'` in the request (`'Nobody knows how a spoon ended up in the living room...'`); tree itself only targets `spoon`.

- Combined distribution warning: `find_go_grab_then_express` occurs 31 times across both lanes (fair share 20.7).

## Changed Items

| ID | Rule(s) Broken | Change |
|---|---|---|
| `akshat-000` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E fumbled with the beanie!') |
| `akshat-001` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't reach that spot.") |
| `akshat-002` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E got lost on the way!') |
| `akshat-003` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Expression failed for Wall-E!') |
| `akshat-004` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's claw isn't cooperating!") |
| `akshat-005` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't do that pose!") |
| `akshat-006` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Where's the computer mouse? Wall-E has no idea!") |
| `akshat-007` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E tried but the arm got stuck!') |
| `akshat-009` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "Looking over there didn't work for Wall-E!") |
| `akshat-010` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The path is blocked for Wall-E!') |
| `akshat-011` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't get there!") |
| `akshat-013` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't navigate there.") |
| `akshat-015` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E got lost on the way!') |
| `akshat-016` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Crushing the crumpled soda can didn't work out!") |
| `akshat-017` | find-first-home/isat | added Fallback(IsVisible, SearchFor) before IsAt 'user' |
| `akshat-018` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Grabbing the crayon didn't work out!") |
| `akshat-019` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't reach that spot.") |
| `akshat-021` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's arm won't move right!") |
| `akshat-022` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't look that way!") |
| `akshat-023` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't get there!") |
| `akshat-024` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's claw missed the phone!") |
| `akshat-025` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's eyes aren't cooperating!") |
| `akshat-026` | find-first-home/isat | added Fallback(IsVisible, SearchFor) before IsAt 'home' |
| `akshat-027` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't show that emotion!") |
| `akshat-028` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't grab the water bottle!") |
| `akshat-029` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't grab the toothbrush!") |
| `akshat-030` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't turn to look right now.") |
| `akshat-032` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Grabbing the charger didn't work out!") |
| `akshat-033` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't get a hold of the spoon.") |
| `akshat-034` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The path is blocked for Wall-E!') |
| `akshat-035` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Grabbing the whistle didn't work out!") |
| `akshat-036` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E tried to look but couldn't!") |
| `akshat-037` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say 'That arm position is tricky for Wall-E!') |
| `akshat-038` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's arm won't move right!") |
| `akshat-039` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't get a hold of the toy dinosaur.") |
| `akshat-040` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E can't let go of the beanie!") |
| `akshat-041` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't grab the marker!") |
| `akshat-042` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't navigate there.") |
| `akshat-043` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "Looking over there didn't work for Wall-E!") |
| `akshat-044` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't crush the empty aluminum can!") |
| `akshat-045` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't find the toy car!") |
| `akshat-046` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's claw missed the computer mouse!") |
| `akshat-047` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's feelings got jumbled!") |
| `akshat-049` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E tried to crush but couldn't!") |
| `akshat-050` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E can't let go of the phone!") |
| `akshat-051` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "Wall-E's eyes aren't cooperating!") |
| `akshat-053` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'The computer mouse slipped away from Wall-E!') |
| `akshat-054` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't find the calculator!") |
| `akshat-055` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's crush failed on the empty lemonade can!") |
| `akshat-056` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't reach the toothbrush to speak!") |
| `akshat-057` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's face isn't cooperating!") |
| `akshat-059` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't look that way!") |
| `akshat-062` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E tried to look but couldn't!") |
| `akshat-064` | find-first-home/isat | added Fallback(IsVisible, SearchFor) before IsAt 'home' |
| `akshat-067` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The empty aluminum can is too tough for Wall-E!') |
| `akshat-068` | failure-path (top-level) | wrapped tree in Fallback(..., Say "The toy dinosaur won't come loose from Wall-E!") |
| `akshat-069` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't drop off the charger!") |
| `akshat-070` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E can't let go of the empty lemonade can!") |
| `akshat-071` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The beanie slipped away from Wall-E!') |
| `akshat-072` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't navigate there.") |
| `akshat-073` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't find you to say hi!") |
| `akshat-074` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E tried to emote but froze!') |
| `akshat-076` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The spoon slipped away from Wall-E!') |
| `akshat-078` | failure-path (top-level) | added failure Say "Wall-E looked but can't spot the charger." as the last Fallback child |
| `akshat-079` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't drop off the action figure!") |
| `akshat-080` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's claw missed the toy dinosaur!") |
| `akshat-081` | failure-path (top-level) | added failure Say "Wall-E can't find the keys!" as the last Fallback child |
| `akshat-082` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Releasing the beanie didn't work!") |
| `akshat-083` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The paper airplane slipped away from Wall-E!') |
| `akshat-084` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't get a hold of the glasses.") |
| `akshat-085` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't get over to the phone!") |
| `akshat-086` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say 'Wall-E fumbled with the toothbrush!') |
| `akshat-087` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't turn to look right now.") |
| `akshat-088` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Looking over there didn't work for Wall-E!") |
| `akshat-089` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E can't find you!") |
| `akshat-090` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't let go of the computer mouse!") |
| `akshat-091` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's eyes aren't cooperating!") |
| `akshat-093` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't look that way!") |
| `akshat-094` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't get there!") |
| `akshat-095` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's feelings got jumbled!") |
| `akshat-096` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't drop off the water bottle!") |
| `akshat-099` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The calculator is hiding from Wall-E!') |
| `akshat-100` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "Wall-E can't turn to look right now.") |
| `akshat-101` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's claw missed the beanie!") |
| `akshat-102` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Where did you go? Wall-E can't spot you!") |
| `akshat-103` | find-first-home/isat | added Fallback(IsVisible, SearchFor) before IsAt 'user' |
| `akshat-104` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's crush failed on the crumpled soda can!") |
| `akshat-105` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't grab the phone!") |
| `akshat-106` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The keys slipped away from Wall-E!') |
| `akshat-107` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Expression failed for Wall-E!') |
| `akshat-108` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't show that emotion!") |
| `akshat-110` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's claw missed the toothbrush!") |
| `akshat-111` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Releasing the toy car didn't work!") |
| `akshat-112` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't make it over to you to relay that!") |
| `akshat-113` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't grab the glasses!") |
| `akshat-114` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't reach that spot.") |
| `akshat-115` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't crush the empty lemonade can!") |
| `akshat-117` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't do that pose!") |
| `akshat-118` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't reach you to share the news!") |
| `akshat-119` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'That arm position is tricky for Wall-E!') |
| `akshat-120` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "Wall-E tried to look but couldn't!") |
| `akshat-121` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Grabbing the water bottle didn't work out!") |
| `akshat-122` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's claw isn't cooperating!") |
| `akshat-123` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E tried but the arm got stuck!') |
| `akshat-124` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Releasing the toy dinosaur didn't work!") |
| `akshat-125` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The path is blocked for Wall-E!') |
| `akshat-126` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't grab the glue stick!") |
| `akshat-127` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'That arm position is tricky for Wall-E!') |
| `akshat-128` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's face isn't cooperating!") |
| `akshat-129` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't get to the marker to report!") |
| `akshat-130` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The charger slipped away from Wall-E!') |
| `akshat-132` | failure-path (top-level) | added failure Say 'The paper airplane is hiding from Wall-E!' as the last Fallback child |
| `akshat-133` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E tried to emote but froze!') |
| `akshat-134` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Grabbing the pepsi can didn't work out!") |
| `akshat-135` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E got lost on the way!') |
| `akshat-136` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E can't let go of the water bottle!") |
| `akshat-137` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'The toothbrush slipped away from Wall-E!') |
| `akshat-138` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't drop off the apple!") |
| `akshat-139` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't drop off the beanie!") |
| `akshat-140` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The crumpled soda can is too tough for Wall-E!') |
| `akshat-141` | failure-path (top-level) | added failure Say "Wall-E can't find the action figure!" as the last Fallback child |
| `akshat-142` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't reach the whistle to announce it!") |
| `akshat-143` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't get a hold of the calculator.") |
| `akshat-144` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E can't get a hold of the charger.") |
| `akshat-145` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E lost the phone on the way over!') |
| `akshat-146` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't do that pose!") |
| `akshat-147` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E tried to look but couldn't!") |
| `akshat-148` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E can't get a hold of the toy car.") |
| `akshat-150` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E fumbled with the marker!') |
| `akshat-151` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "Looking over there didn't work for Wall-E!") |
| `akshat-152` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't navigate there.") |
| `akshat-154` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Crushing the empty aluminum can didn't work out!") |
| `akshat-155` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's crush failed on the empty aluminum can!") |
| `akshat-156` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't reach that spot.") |
| `akshat-157` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'No sign of the keys anywhere!') |
| `akshat-158` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Releasing the crayon didn't work!") |
| `akshat-160` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't turn to look right now.") |
| `akshat-161` | find-first-home/isat | added Fallback(IsVisible, SearchFor) before IsAt 'home' |
| `akshat-164` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't grab the computer mouse!") |
| `akshat-165` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'The action figure slipped away from Wall-E!') |
| `akshat-166` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "The toy car won't come loose from Wall-E!") |
| `akshat-167` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E got stuck before reaching you!') |
| `akshat-168` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't show that emotion!") |
| `akshat-169` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's claw isn't cooperating!") |
| `akshat-170` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E fumbled with the water bottle!') |
| `akshat-174` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Crushing the empty lemonade can didn't work out!") |
| `akshat-175` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't crush the crumpled soda can!") |
| `akshat-176` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The crayon slipped away from Wall-E!') |
| `akshat-180` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E can't let go of the glasses!") |
| `akshat-181` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't find the whistle to speak there!") |
| `akshat-182` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't reach the charger to say that!") |
| `akshat-183` | find-first-home/isat, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E can't locate home!") |
| `akshat-184` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't make it over to you!") |
| `akshat-185` | find-first-home/isat, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say 'Home base is nowhere in sight!') |
| `akshat-186` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's arm won't move right!") |
| `akshat-187` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E tried but the arm got stuck!') |
| `akshat-188` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's claw isn't cooperating!") |
| `akshat-189` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say 'That arm position is tricky for Wall-E!') |
| `akshat-190` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't do that pose!") |
| `akshat-193` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's feelings got jumbled!") |
| `akshat-194` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E tried to emote but froze!') |
| `akshat-195` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't locate the phone to report back!") |
| `akshat-198` | find-first-home/isat | added Fallback(IsVisible, SearchFor) before IsAt 'home' |
| `akshat-199` | failure-path (top-level) | wrapped tree in Fallback(..., Say "The glue stick won't come loose from Wall-E!") |
| `akshat-200` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't drop off the toothbrush!") |
| `akshat-201` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E fumbled with the toy dinosaur!') |
| `akshat-203` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's crush failed on the empty aluminum can!") |
| `akshat-210` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't get a hold of the crayon.") |
| `akshat-211` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The empty lemonade can is too tough for Wall-E!') |
| `akshat-212` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't let go of the toy car!") |
| `akshat-213` | failure-path (top-level) | added failure Say "Where's the water bottle? Wall-E has no idea!" as the last Fallback child |
| `akshat-214` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E can't get there!") |
| `akshat-215` | find-first-home/isat | added Fallback(IsVisible, SearchFor) before IsAt 'home' |
| `akshat-216` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't drop off the keys!") |
| `akshat-217` | find-first-home/isat, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E can't locate home!") |
| `akshat-218` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's arm won't move right!") |
| `akshat-219` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't drop off the phone!") |
| `akshat-220` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't grab the calculator!") |
| `akshat-222` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't grab the paper airplane!") |
| `akshat-224` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E tried but the arm got stuck!') |
| `akshat-225` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't find you to tell you!") |
| `akshat-226` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Releasing the apple didn't work!") |
| `akshat-227` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E got lost on the way!') |
| `akshat-228` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'That arm position is tricky for Wall-E!') |
| `akshat-229` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E tried to crush but couldn't!") |
| `akshat-230` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's claw isn't cooperating!") |
| `akshat-231` | failure-path (top-level) | added failure Say "Where's the keys? Wall-E has no idea!" as the last Fallback child |
| `akshat-233` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E lost track of where you are!') |
| `akshat-235` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say 'Expression failed for Wall-E!') |
| `akshat-240` | failure-path (top-level) | added failure Say 'The spoon is hiding from Wall-E!' as the last Fallback child |
| `akshat-241` | failure-path (top-level) | added failure Say 'The computer mouse is hiding from Wall-E!' as the last Fallback child |
| `akshat-242` | failure-path (top-level) | added failure Say "Wall-E looked but can't spot the toy car." as the last Fallback child |
| `akshat-243` | failure-path (top-level) | added failure Say 'No sign of the apple anywhere!' as the last Fallback child |
| `akshat-245` | failure-path (top-level) | added failure Say 'No sign of the beanie anywhere!' as the last Fallback child |
| `akshat-246` | failure-path (top-level) | added failure Say "Wall-E can't find the toothbrush!" as the last Fallback child |
| `akshat-247` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The path is blocked for Wall-E!') |
| `akshat-248` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't navigate there.") |
| `akshat-249` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E tried to roll to you, but got stuck!') |
| `akshat-250` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's claw missed the charger!") |
| `akshat-251` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The glasses slipped away from Wall-E!') |
| `akshat-252` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E fumbled with the spoon!') |
| `akshat-253` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Releasing the marker didn't work!") |
| `akshat-254` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "Wall-E couldn't drop off the whistle!") |
| `akshat-255` | failure-path (top-level) | wrapped tree in Fallback(..., Say "The computer mouse won't come loose from Wall-E!") |
| `akshat-256` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E couldn't do that pose!") |
| `akshat-257` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's arm won't move right!") |
| `akshat-258` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'Wall-E tried but the arm got stuck!') |
| `akshat-263` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "Wall-E's eyes aren't cooperating!") |
| `akshat-264` | find-first, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before LookAt 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't look that way!") |
| `akshat-265` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's face isn't cooperating!") |
| `akshat-270` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Crushing the empty aluminum can didn't work out!") |
| `akshat-271` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The empty lemonade can is too tough for Wall-E!') |
| `akshat-272` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The crumpled soda can is too tough for Wall-E!') |
| `akshat-273` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The empty aluminum can is too tough for Wall-E!') |
| `akshat-274` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Crushing the empty lemonade can didn't work out!") |
| `akshat-275` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's crush failed on the crumpled soda can!") |
| `akshat-276` | failure-path (top-level) | added failure Say 'No sign of the action figure anywhere!' as the last Fallback child |
| `akshat-278` | failure-path (top-level) | added failure Say 'The marker is hiding from Wall-E!' as the last Fallback child |
| `akshat-279` | failure-path (top-level) | added failure Say "Wall-E can't find the phone!" as the last Fallback child |
| `akshat-281` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's claw missed the action figure!") |
| `akshat-282` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Grabbing the beanie didn't work out!") |
| `akshat-284` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E's claw missed the paper airplane!") |
| `akshat-285` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say 'Wall-E fumbled with the charger!') |
| `akshat-286` | find-first, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'user'; wrapped tree in Fallback(..., Say "Wall-E couldn't drop off the glasses!") |
| `akshat-287` | failure-path (top-level) | wrapped tree in Fallback(..., Say "The marker won't come loose from Wall-E!") |
| `akshat-288` | find-first-home/isat, failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say "The paper airplane won't come loose from Wall-E!") |
| `akshat-289` | find-first-home/isat, failure-path (single-leaf), failure-path (top-level) | added Fallback(IsVisible, SearchFor) before NavigateTo 'home'; wrapped tree in Fallback(..., Say 'Hmm, Wall-E lost track of home.') |
| `akshat-291` | failure-path (top-level) | wrapped tree in Fallback(..., Say 'The path is blocked for Wall-E!') |
| `akshat-292` | failure-path (single-leaf), failure-path (top-level) | wrapped tree in Fallback(..., Say "Oops, Wall-E's servo jammed!") |
| `akshat-293` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Wall-E's arm feels stiff right now.") |
| `akshat-294` | failure-path (top-level) | wrapped tree in Fallback(..., Say "Hmm, Wall-E couldn't move that arm.") |
