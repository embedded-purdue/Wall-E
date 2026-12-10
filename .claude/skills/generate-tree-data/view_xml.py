#!/usr/bin/env python3
"""Write each example's tree_xml to its own <id>.xml for easy viewing/editing.

  view_xml.py <person|all> [id ...] [-o out_dir] [--clean]
  person: json file stem in training/walle/generated (e.g. akshat, adwaiy, extra),
          or "all" for every *.json there
  id:     example ids, e.g. akshat-042 (a bare number like 42 also works).
          Omit to write every example in the file.
  --clean delete <id>.xml files in the output folder whose id is no longer in
          the json (or has no tree), so write_correct_xml.py can't resurrect them
  default out_dir: training/walle/generated/xml/<person>/

Each file starts with an XML comment holding the example's request; comments are
ignored by write_correct_xml.py and the checker.
Refusals (tree_xml == "") have no tree and are skipped.
Edit the files, then run write_correct_xml.py <person> to copy them back.
"""
import argparse, json, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
GEN = REPO / "training/walle/generated"


def request_comment(request: str) -> str:
    # "--" is not allowed inside an XML comment
    text = " ".join(request.split()).replace("--", "- -")
    return f"<!-- request: {text} -->\n"


def dump(person: str, ids: list[str], out_dir: Path | None, clean: bool) -> None:
    src = GEN / f"{person}.json"
    if not src.exists():
        sys.exit(f"no such file: {src}")
    items = json.loads(src.read_text())
    by_id = {x["id"]: x for x in items if "id" in x}

    wanted = []
    for raw in ids:
        tree_id = f"{person}-{int(raw):03d}" if raw.isdigit() else raw
        if tree_id not in by_id:
            sys.exit(f"id {tree_id} not found in {src.name}")
        wanted.append(by_id[tree_id])
    if not ids:
        wanted = list(by_id.values())

    out = out_dir or GEN / "xml" / person
    out.mkdir(parents=True, exist_ok=True)
    written = skipped = 0
    for item in wanted:
        xml = item.get("tree_xml")
        if not xml:
            skipped += 1
            if ids:
                print(f"skip {item['id']}: no tree_xml (refusal)")
            continue
        (out / f"{item['id']}.xml").write_text(request_comment(item.get("request", "")) + xml.rstrip() + "\n")
        written += 1

    removed = 0
    if clean:
        live = {i for i, x in by_id.items() if x.get("tree_xml")}
        for f in out.glob("*.xml"):
            if f.stem not in live:
                f.unlink()
                removed += 1
    msg = f"{person}: wrote {written} xml file(s) to {out}"
    if skipped:
        msg += f", skipped {skipped} without a tree"
    if clean:
        msg += f", removed {removed} stale"
    print(msg)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("person", help='json file stem (akshat, adwaiy, extra) or "all"')
    ap.add_argument("ids", nargs="*", help="example ids, e.g. akshat-042 or 42; default: all")
    ap.add_argument("-o", "--out-dir", default=None)
    ap.add_argument("--clean", action="store_true", help="delete xml files with no matching tree")
    args = ap.parse_args()

    if args.person == "all":
        if args.ids or args.out_dir:
            sys.exit('"all" takes no ids or -o; each person goes to xml/<person>/')
        for src in sorted(GEN.glob("*.json")):
            dump(src.stem, [], None, args.clean)
    else:
        dump(args.person, args.ids, Path(args.out_dir) if args.out_dir else None, args.clean)


if __name__ == "__main__":
    main()
