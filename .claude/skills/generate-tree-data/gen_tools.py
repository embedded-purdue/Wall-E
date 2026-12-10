#!/usr/bin/env python3
"""plan: emit diverse generation cells for one person. check: validate, run on mocks, dedupe, coverage, split.

  gen_tools.py plan  <person> [-n 30]      # person in PEOPLE
  gen_tools.py check [--only <person>] [files...]  # default: training/walle/generated/*.json
Needs pyyaml (the BT validator imports it).
"""
import argparse, csv, hashlib, json, random, re, sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
GEN = REPO / "training/walle/generated"
sys.path[:0] = [str(REPO / "akshat-work/model"), str(REPO / "skills")]

PEOPLE = ["monish", "akshat", "adwaiy"]  # object pools are split by this order -> lanes never overlap
TARGET = 300
# primary action = the skill the request is *about*; the rest of the tree is supporting steps.
QUOTA = {"search": 35, "navigate": 35, "grab": 55, "release": 50,
         "crush": 25, "look": 40, "express": 45, "query": 15}  # sums to 300
# There is no Say skill and no arm-pose skill (Dec 6 vocabulary). A "say/tell me" step inside a task is
# <Express emotion="confused">, so the old say archetypes live under express; arm-pose requests are refusals.
# Pure chat ("tell me a joke", "goodnight") is type=conversation in the test set: no tree.
# Shapes the mocks can actually run from an empty-handed start (grab needs NavigateTo first,
# Release/Crush need something held).
ARCH = {
    "search": ["find_only", "find_with_hint", "find_then_say_result"],
    "navigate": ["find_then_go", "go_to_user_or_home", "find_go_then_express"],
    "grab": ["find_go_grab", "find_go_grab_then_express", "grab_bring_to_user"],
    "release": ["grab_deliver_to_user", "grab_place_at_object", "grab_drop_at_home"],
    "crush": ["find_go_grab_crush", "crush_then_express"],
    "look": ["look_at_user", "find_then_look", "look_only_if_visible"],
    "express": ["express_only", "express_if_visible", "express_then_say",
                "say_if_visible", "find_go_then_say", "come_to_user_then_say"],
    "query": ["report_if_visible", "report_if_at"],
    # Out-of-scope / unsafe requests (like test-set type=cannot_do): NO tree, just an in-character
    # `reply` + `emotion`. Extra to QUOTA, so `plan` never emits these; write them by hand.
    "refuse": ["cannot_do"],
}
NO_OBJECT = {"go_to_user_or_home", "look_at_user", "come_to_user_then_say", "express_only", "express_then_say"}
REGISTERS = ["terse command", "polite/please", "casual slang", "question form (can you...)",
             "indirect, with a reason or context", "speech-to-text style: lowercase, no punctuation, a filler word"]
# Ground truth for emotions is the skills team's mocks, not a hand-copied list.
from skills.mock_skills import EMOTIONS  # noqa: E402
EMOTIONS = [e for e in EMOTIONS if e != "neutral"]  # neutral = no reaction
# Small, safe-to-grab household items only (no scissors/candles/furniture).
OBJECTS = ("ball,toy car,sock,book,marker,pen,remote,keys,shoe,teddy bear,water bottle,stapler,red mug,crayon,"
           "lunchbox,slipper,charger,hat,tape measure,spoon,cup,dog toy,phone,headphones,wallet,glasses,notebook,"
           "banana,apple,towel,hairbrush,toothbrush,frisbee,puzzle piece,paper airplane,coaster,flashlight,"
           "computer mouse,deck of cards,sponge,calculator,blue folder,tennis ball,action figure,juice bottle,"
           "napkin,toy dinosaur,bowl,plastic fork,whistle,rubber duck,yo-yo,glue stick,eraser,mitten,beanie").split(",")
PLACES = ["table", "low shelf", "toy bin", "laundry basket", "desk", "cardboard box", "recycling bin", "doormat"]  # release destinations
# Crush is only for empty aluminum drink cans (BT contract); variants split per person like OBJECTS.
CRUSHABLE = ["empty soda can", "empty aluminum can", "empty energy drink can", "empty sparkling water can",
             "crumpled soda can", "empty iced tea can", "empty root beer can", "empty lemonade can", "empty ginger ale can"]
MESSAGES = ["dinner is ready", "the door is open", "it found the object", "it is done", "hello to the object or pet",
            "the floor is clean", "it is heading out", "it is back", "it needs help", "the battery is low"]  # things to relay, not chat
STOP = set("a an the to and or of in on at is it me my you your please can could would go over up for with then if so "
           "wall-e walle hey just that this um uh like".split())
SEQ = {"Sequence", "ReactiveSequence", "PipelineSequence"}
FALLBACK = {"Fallback", "ReactiveFallback"}
HINT_PRIMARY = {"search", "grab", "release"}
PASSTHROUGH = {"RetryUntilSuccessful", "Timeout", "Delay", "RateController", "Repeat"}
# yes/no checks: the "no" answer is a valid result, so their root Fallback ends in a plain Express.
REPORT = {"report_if_visible", "report_if_at"}
# mocks are named after the pre-Dec-6 skills and take no timeout/location ports.
MOCK_SKILL = {"GetObject": "grab", "PutObject": "release"}
MOCK_DROP = ("ID", "name", "timeout_s", "location", "stop_distance")
REQUIRED = ("id", "request", "description", "tree_xml", "primary", "archetype", "object", "register",
            "source", "review_status")


def toks(s):
    return {t for t in re.findall(r"[a-z']+", s.lower()) if t not in STOP}


def jac(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def family(it):
    return f"{it['primary']}|{it['archetype']}|{it['object']}"


def split_of(it):  # whole family stays in one split -> no leakage between variants
    return "validation" if int(hashlib.sha1(family(it).encode()).hexdigest(), 16) % 10 == 0 else "train"


def load(path):
    return json.loads(Path(path).read_text()) if Path(path).exists() else []


def node_kind(node):
    return node.get("ID") if node.tag in ("Action", "Condition") else node.tag


def robustness(root, archetype=None):
    errors = []

    def walk(node, found):
        kind = node_kind(node)
        if kind in SEQ:
            for child in node:
                found = walk(child, found)
            return found
        if kind in FALLBACK:
            return set.intersection(*(walk(child, found) for child in node))
        if kind in PASSTHROUGH:
            return walk(node[0], found)
        if kind in ("SearchFor", "IsVisible"):
            return found | {node.get("object", "")}
        if kind in ("NavigateTo", "LookAt", "GetObject", "PutObject", "IsAt"):
            target = node.get("object" if kind == "GetObject" else "target", "")
            if target not in found:
                rule = "find-first-home/isat" if target == "home" or kind == "IsAt" else "find-first"
                errors.append(f"{rule}: {kind} {target!r} has no earlier IsVisible/SearchFor")
        # ponytail: other controls export no finds, add success rules if simulate supports them.
        for child in node:
            walk(child, found)
        return found

    top = root[0][0]
    walk(top, set())
    yield from errors
    if sum(not len(node) for node in root.iter()) == 1:
        yield "failure-path: single-leaf tree"
    last = top[-1] if top.tag in FALLBACK and len(top) >= 2 else None
    plain = last is not None and not len(last) and node_kind(last) == "Express"
    if archetype is None and plain:  # xml with no json: report_if_* can't be told apart, accept both forms
        pass
    elif archetype in REPORT:
        if not plain:
            yield "failure-path: report_if_* root Fallback/ReactiveFallback must end in a plain Express"
    elif (last is None or node_kind(last) != "ForceFailure" or len(last) != 1 or len(last[0])
          or node_kind(last[0]) != "Express"):
        yield "failure-path: root Fallback/ReactiveFallback must end in ForceFailure wrapping an Express"


def has_hint(item):
    try:
        return any(node_kind(node) == "SearchFor" and node.get("hint")
                   for node in ET.fromstring(item.get("tree_xml") or "").iter())
    except (ET.ParseError, TypeError):
        return False


def simulate(node, world, trace):
    """Tick the tree once against skills.mock_skills.MockWorld (same rules as mock_skills_node)."""
    tag = node_kind(node)
    kids = list(node)
    if tag in ("root", "BehaviorTree"):
        return simulate(kids[0], world, trace)
    if tag in SEQ:
        return all(simulate(k, world, trace) for k in kids)
    if tag in FALLBACK:
        return any(simulate(k, world, trace) for k in kids)
    if tag == "Inverter":
        return not simulate(kids[0], world, trace)
    if tag in ("ForceSuccess", "ForceFailure"):
        simulate(kids[0], world, trace)
        return tag == "ForceSuccess"
    if tag in PASSTHROUGH:
        return simulate(kids[0], world, trace)
    if kids:
        raise ValueError(f"{tag} is not simulated")
    goal = {k: v for k, v in node.attrib.items() if k not in MOCK_DROP}
    skill = re.sub(r"(?<!^)(?=[A-Z])", "_", tag).lower()
    # ponytail: the mock uses normalized visibility, while robustness checks literal blackboard keys.
    if skill in ("navigate_to", "look_at", "get_object", "put_object", "is_at"):
        goal["has_location"] = (goal.get("target") or goal.get("object", "")).strip().lower() in world.visible
    if tag == "PutObject":  # release() has no object port: check what is put down is what is held
        held = goal.pop("object", "").strip().lower()
        if world.holding is not None and held != world.holding:
            trace.append(f"{tag}!wrong_object")
            return False
    out = world.run(MOCK_SKILL.get(tag, skill), **goal)
    trace.append(f"{tag}{'' if out.success else '!' + (out.reason or 'false')}")
    return out.success


def run_on_mocks(root, MockWorld):
    """Run once from an empty world. Trees gated on "if X is in view" fail there by design (FAILURE is the
    correct no-op), so those are run again with every IsVisible object already in view."""
    trace = []
    if simulate(root, MockWorld(), trace):
        return True, trace
    in_view = tuple(n.get("object", "") for n in root.iter() if node_kind(n) == "IsVisible")
    trace = []
    return simulate(root, MockWorld(visible=in_view), trace), trace


def tree_problems(v, tree_xml, archetype, MockWorld):
    """Validate one tree against the vocabulary, the robustness rules and the mocks."""
    errs = []
    root = v.validate(tree_xml)
    for nd in root.iter():
        a = nd.attrib
        kind = node_kind(nd)
        if any(c in x for x in a.values() for c in "{}"):
            errs.append("unbound placeholder")
        if "emotion" in a and a["emotion"] not in EMOTIONS:
            errs.append(f"bad emotion {a['emotion']}")
        # the mock crushes anything held; the BT contract is empty aluminum cans only
        if kind == "Crush" and a.get("object") not in CRUSHABLE:
            errs.append(f"Crush only takes empty aluminum cans, not '{a.get('object')}'")
    errs.extend(robustness(root, archetype))
    succeeded, trace = run_on_mocks(root, MockWorld)
    if not succeeded or any("!" in step and step.split("!", 1)[0] not in ("IsVisible", "IsAt") for step in trace):
        errs.append(f"fails on mocks: {' > '.join(trace)}")
    return errs


def check_xml_dirs(v, MockWorld, data):
    """xml/<stem>/*.xml must match <stem>.json; folders with no json (e.g. extra/) are validated directly."""
    errs = []
    by_stem = {path.stem: {it.get("id"): it for it in items} for path, items in data.items()}
    for folder in sorted(p for p in (GEN / "xml").iterdir() if p.is_dir()):
        items = by_stem.get(folder.stem)
        for f in sorted(folder.glob("*.xml")):
            tag = f"xml/{folder.name}/{f.name}"
            text = re.sub(r"<!--.*?-->", "", f.read_text(), flags=re.DOTALL)
            if items is not None:
                it = items.get(f.stem)
                if not it or not it.get("tree_xml"):
                    errs.append(f"{tag}: no tree with this id in {folder.stem}.json (delete it or rerun view_xml.py --clean)")
                elif re.sub(r"\s+", "", text) != re.sub(r"\s+", "", it["tree_xml"]):
                    errs.append(f"{tag}: differs from {folder.stem}.json (rerun view_xml.py or write_correct_xml.py)")
                continue
            try:
                errs.extend(f"{tag}: {e}" for e in tree_problems(v, text, None, MockWorld))
            except Exception as e:
                errs.append(f"{tag}: invalid tree: {e}")
    return errs


def plan(person, n):
    assert person in PEOPLE, f"person must be one of {PEOPLE}"
    mine = load(GEN / f"{person}.json")
    have = Counter(i.get("primary") for i in mine)
    used = Counter(i.get("object") for i in mine)
    batch = len(mine)  # new seed each time you have more data -> no repeated cells
    rng = random.Random(f"{person}-{batch}")
    pool = OBJECTS[PEOPLE.index(person)::len(PEOPLE)]
    all_items = [item for path in GEN.glob("*.json") for item in load(path)]
    primary = Counter(item.get("primary") for item in all_items)
    archetypes = Counter(item.get("archetype") for item in all_items)
    registers = Counter(item.get("register") for item in all_items)
    hints = Counter(has_hint(item) for item in all_items
                    if item.get("primary") in HINT_PRIMARY or item.get("archetype") == "find_with_hint")
    # ponytail: history can shift a batch by at most one hint at the 1:3 target.
    hint_gap = max(-3, min(3, hints[False] - 3 * hints[True]))
    remaining = max(TARGET - (batch - have["refuse"]), 0)
    deficits = {k: max(len(PEOPLE) * QUOTA[k] - primary[k], 0) for k in QUOTA}
    if not any(deficits.values()):
        deficits = QUOTA
    total = sum(deficits.values())
    need = {k: remaining * deficit // total for k, deficit in deficits.items()}
    by_remainder = sorted(deficits, key=lambda k: remaining * deficits[k] % total, reverse=True)
    for k in by_remainder[:remaining - sum(need.values())]:
        need[k] += 1

    def least_used(options, counts):
        lowest = min(counts[option] for option in options)
        choice = rng.choice([option for option in options if counts[option] == lowest])
        counts[choice] += 1
        return choice

    cells = []
    for i in range(n):
        left = {k: v for k, v in need.items() if v > 0}
        if not left:
            break
        p = rng.choices(list(left), weights=list(left.values()))[0]
        need[p] -= 1
        arch = least_used(ARCH[p], archetypes)
        if arch in NO_OBJECT:
            obj = rng.choice(["user", "home"]) if arch == "go_to_user_or_home" else "none"
        else:  # least-used objects first so a person's pool is spread evenly
            opts = CRUSHABLE[PEOPLE.index(person)::len(PEOPLE)] if p == "crush" else pool
            obj = least_used(opts, used)
        c = {"cell": f"{person}-{batch + i:03d}", "primary": p, "archetype": arch,
             "object": obj, "register": least_used(REGISTERS, registers)}
        if p in HINT_PRIMARY or arch == "find_with_hint":
            hinted = arch == "find_with_hint" or hint_gap > 0
            hint_gap += -3 if hinted else 1
            if hinted:
                c["hint"] = "add a location hint (under/behind/next to/on something) and pass it to SearchFor"
        if "express" in arch or "emotion" in arch:
            c["emotion"] = rng.choice(EMOTIONS)
        if arch == "grab_place_at_object":
            c["place"] = rng.choice(PLACES)  # must be searched for before NavigateTo, like the object
        if arch in ("come_to_user_then_say", "express_then_say"):
            c["message"] = rng.choice(MESSAGES)
        cells.append(c)
    print(json.dumps({"person": person, "have": dict(have), "remaining_after": need, "cells": cells}, indent=1))


def check(files, only=None):
    from bt_validator import BehaviorTreeValidator
    from skills.mock_skills import MockWorld
    v = BehaviorTreeValidator.from_yaml(REPO / "akshat-work/model/wall_e.yaml")
    with open(REPO / "akshat-work/model/benchmark/test_set.csv", newline="") as f:
        ref = [(r["request"], "test set " + r["id"]) for r in csv.DictReader(f)]
    ref += [(s["request"], "example " + s["id"]) for s in load(REPO / "akshat-work/model/benchmark/example_library.json")]
    paths = [Path(f).resolve() for f in files]
    if only or not paths:
        paths = sorted(set(paths).union(GEN.glob("*.json")))
    data = {path: load(path) for path in paths}
    errs, seen, ids, shapes = [], [], set(), Counter()
    for path in sorted(data, key=lambda path: path.stem == only):
        items = data[path]
        before = json.dumps(items, indent=2) + "\n"
        for it in items:
            tag = f"{path.stem}/{it.get('id')}"
            refuse = it.get("primary") == "refuse"
            need = [k for k in REQUIRED if k != "tree_xml"] + ["reply", "emotion"] if refuse else REQUIRED
            missing = [k for k in need if not it.get(k)]
            if missing:
                errs.append(f"{tag}: missing {missing}")
                continue
            if it["id"] in ids:
                errs.append(f"{tag}: duplicate id")
            ids.add(it["id"])
            if refuse:
                if it.get("tree_xml"):
                    errs.append(f"{tag}: refusals must have an empty tree_xml")
                if it["emotion"] not in EMOTIONS:
                    errs.append(f"{tag}: bad emotion {it['emotion']}")
            else:
              try:
                  errs.extend(f"{tag}: {e}" for e in tree_problems(v, it["tree_xml"], it["archetype"], MockWorld))
                  canon = ET.fromstring(it["tree_xml"])  # one whitespace layout for every target, same as the seeds
                  ET.indent(canon, "    ")
                  it["tree_xml"] = ET.tostring(canon, encoding="unicode")
                  shapes[re.sub(r'="[^"]*"', "", re.sub(r"\s+", "", it["tree_xml"]))] += 1
              except Exception as e:
                  errs.append(f"{tag}: invalid tree: {e}")
            if it["primary"] not in ARCH or it["archetype"] not in ARCH[it["primary"]]:
                errs.append(f"{tag}: primary/archetype not in plan vocabulary")
            t = toks(it["request"])
            for r, src in ref + seen:
                if jac(t, toks(r)) >= .6:
                    errs.append(f"{tag}: near-duplicate of [{src}] '{r}' ~ '{it['request']}'")
                    break
            seen.append((it["request"], tag))
            it["split"] = split_of(it)
        after = json.dumps(items, indent=2) + "\n"
        if after != before and (not only or path.stem == only):
            path.write_text(after)
    print(f"{'person':8}" + "".join(f"{k[:6]:>8}" for k in QUOTA) + "   total")
    for path, items in data.items():
        c = Counter(i.get("primary") for i in items)
        print(f"{path.stem:8}" + "".join(f"{c[k]:>4}/{QUOTA[k]:<3}" for k in QUOTA)
              + f"  {len(items) - c['refuse']}/{TARGET}" + (f"  +{c['refuse']} refusals" if c["refuse"] else ""))
    tot = sum(map(len, data.values()))
    if only:
        errs = [error for error in errs if error.startswith(f"{only}/")]
    else:
        errs.extend(check_xml_dirs(v, MockWorld, data))
    for s, n in shapes.most_common(5):
        if tot >= 20 and n / tot > .15:
            errs.append(f"tree shape is {n}/{tot} of data (>15%): {s[:80]}")
    print(f"\n{len(errs)} problem(s)")
    print("\n".join(errs))
    items = [item for rows in data.values() for item in rows]
    primary = Counter(item.get("primary") for item in items)
    print("\nCombined distribution")
    print("primary:", {kind: primary[kind] for kind in QUOTA})
    for field, options in (("archetype", [arch for opts in ARCH.values() for arch in opts]),
                           ("register", REGISTERS)):
        counts = Counter(item.get(field) for item in items)
        fair_share = tot / len(options)
        print(f"{field}:", {option: counts[option] for option in options})
        for option, count in counts.most_common():
            if count > 1.5 * fair_share:
                print(f"overrepresented {field}: {option!r} ({count}, fair share {fair_share:.1f})")
    trees = [item for item in items if item.get("primary") != "refuse"]
    hinted = sum(map(has_hint, trees))
    print(f"hint rate: {hinted}/{len(trees)} ({hinted / (len(trees) or 1):.1%})")
    print(f"refusals: {primary['refuse']}")
    return 1 if errs else 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["plan"]:
        plan(a[1], int(a[a.index("-n") + 1]) if "-n" in a else 30)
    elif a[:1] == ["check"]:
        parser = argparse.ArgumentParser(prog="gen_tools.py check")
        parser.add_argument("--only", choices=PEOPLE)
        parser.add_argument("files", nargs="*")
        args = parser.parse_intermixed_args(a[1:])
        sys.exit(check(args.files, args.only))
    else:
        print(__doc__)
