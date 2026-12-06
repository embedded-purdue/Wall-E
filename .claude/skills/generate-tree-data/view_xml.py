#!/usr/bin/env python3
"""Write one example's tree_xml to <id>.xml for easy viewing.

  view_xml.py <person> <id> [-o out_dir]
  person: name of the json file in training/walle/generated (e.g. akshat, adwaiy)
  id:     the example id, e.g. akshat-042 (a bare number like 42 also works)
  default out_dir: training/walle/generated/xml/<person>/
"""
import argparse, json, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
GEN = REPO / "training/walle/generated"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("person", help="json file stem, e.g. akshat or adwaiy")
    ap.add_argument("id", help="example id, e.g. akshat-042 or just 42")
    ap.add_argument("-o", "--out-dir", default=None)
    args = ap.parse_args()

    src = GEN / f"{args.person}.json"
    if not src.exists():
        sys.exit(f"no such file: {src}")

    tree_id = args.id
    if tree_id.isdigit():
        tree_id = f"{args.person}-{int(tree_id):03d}"

    items = json.loads(src.read_text())
    item = next((x for x in items if x.get("id") == tree_id), None)
    if item is None:
        sys.exit(f"id {tree_id} not found in {src.name}")
    xml = item.get("tree_xml")
    if not xml:
        sys.exit(f"{tree_id} has no tree_xml")

    out = Path(args.out_dir) if args.out_dir else GEN / "xml" / args.person
    out.mkdir(parents=True, exist_ok=True)
    dest = out / f"{tree_id}.xml"
    dest.write_text(xml.rstrip() + "\n")
    print(f"wrote {dest}")


if __name__ == "__main__":
    main()
