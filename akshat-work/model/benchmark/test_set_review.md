# Held-out benchmark review

Updated `expected_tree_xml` and `expected_steps` in 34 of 91 rows. Every updated tree passes `BehaviorTreeValidator` and `gen_tools.robustness`.

The Google Sheet is the source of truth. Akshat needs to apply the same edits there.

| Structural check | Before | After |
|---|---:|---:|
| `find-first` | 11 | 3 |
| `find-first-home/isat` | 1 | 0 |
| `failure-path` | 52 | 13 |

The counts are individual diagnostics. All remaining diagnostics are on the rows listed under Needs Akshat.

## Updated rows

| ID | Change |
|---|---|
| `req_001` | Add a failure Say. |
| `req_003` | Find user before use. Add a failure Say. |
| `req_004` | Add a failure Say. |
| `req_005` | Find user before use. Add a failure Say. |
| `req_007` | Add a failure Say. |
| `req_008` | Add a failure Say. |
| `req_009` | Add a failure Say. |
| `req_010` | Add a failure Say. |
| `req_011` | Add a failure Say. |
| `req_012` | Add a failure Say. |
| `req_013` | Add a failure Say. |
| `req_014` | Add a failure Say. |
| `req_015` | Add a failure Say. |
| `req_016` | Add a failure Say. |
| `req_017` | Find user before use. Add a failure Say. |
| `req_018` | Add a failure Say. |
| `req_020` | Add a failure Say. |
| `req_021` | Add a failure Say. |
| `req_022` | Add a failure Say. |
| `req_023` | Add a failure Say. |
| `req_024` | Find user before use. Add a failure Say. |
| `req_025` | Add a failure Say. |
| `req_026` | Add a failure Say. |
| `req_027` | Find user before use. Add a failure Say. |
| `req_030` | Add a failure Say. |
| `req_031` | Add a failure Say. |
| `req_033` | Add a failure Say. |
| `req_035` | Find table, door, user before use. Add a failure Say. |
| `req_036` | Add a failure Say. |
| `req_040` | Add a failure Say. |
| `req_042` | Add a failure Say. |
| `req_044` | Find door before use. |
| `req_046` | Add a failure Say. |
| `req_049` | Add a failure Say. |

## Needs Akshat

| ID | Proposal |
|---|---|
| `req_002` | Add Grab(ball) after navigation and drop the unrequested table hint, or put the hint in the request. |
| `req_006` | Use a detectable landmark as the destination or mark named-room navigation as unsupported. |
| `req_019` | Specify how the can gets from the user’s hand to Wall-E before choosing the crush sequence. |
| `req_028` | Define an object-pointing arm action or mark the gesture as unsupported. The lamp is an object, and the current port expects a named pose. |
| `req_029` | Ask for an empty aluminum drink can explicitly or mark generic trash crushing as unsupported. |
| `req_032` | Name a detectable drop-off landmark or mark kitchen delivery as unsupported. |
| `req_034` | Use an empty aluminum drink can in the request or treat bottle crushing as unsupported. |
| `req_037` | Choose a supported gesture for showing the held remote. The current user pose is undefined. |
| `req_047` | Define how the original location is stored and retrieved, or ask a clarifying question. |
| `req_048` | Define a high-five pose or classify the row as cannot_do. |

## Runtime assumptions

- `req_009` assumes Wall-E already holds something.
- `req_046` assumes SearchFor stops finding a can after it has been crushed. The loop still uses SearchFor directly and treats its terminal failure as completion.
- `req_049` keeps the reference’s Express gesture for the requested nod.
