#!/usr/bin/env python3
"""Write hand-corrected <id>.xml files back into the JSON's tree_xml fields (inverse of view_xml.py).

Each <id>.xml in xml_dir is matched to the entry with that id; XML comments are
stripped and the remaining text replaces the entry's tree_xml. Files that are not
well-formed XML are reported and left out.

  write_correct_xml.py [person|all|json_file] [-i xml_dir] [--dry-run]
  person: json file stem in training/walle/generated (akshat, adwaiy, extra), or "all"
  default: akshat
  default xml_dir: training/walle/generated/xml/<json stem>/
"""
import argparse, json, re, sys
from pathlib import Path
from xml.etree import ElementTree as ET

REPO = Path(__file__).resolve().parents[3]
GEN = REPO / "training/walle/generated"
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


def strip_comments(text: str) -> str:
    text = COMMENT.sub("", text)
    # drop lines left empty by comment removal, keep the rest of the formatting as-is
    lines = [ln.rstrip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln.strip())


def resolve(arg: str) -> Path:
    p = Path(arg)
    if p.suffix == ".json":
        return p
    return GEN / f"{arg}.json"


def write_back(src: Path, xml_dir: Path, dry_run: bool) -> None:
    if not src.exists():
        sys.exit(f"no such file: {src}")
    if not xml_dir.is_dir():
        print(f"skip {src.name}: no xml folder at {xml_dir} (run view_xml.py {src.stem} first)")
        return
    items = json.loads(src.read_text())
    by_id = {item["id"]: item for item in items if "id" in item}

    changed = unchanged = bad = 0
    for f in sorted(xml_dir.glob("*.xml")):
        item = by_id.get(f.stem)
        if item is None:
            print(f"skip {f.name}: no entry with id {f.stem!r}")
            continue
        xml = strip_comments(f.read_text())
        try:
            ET.fromstring(xml)
        except ET.ParseError as e:
            print(f"skip {f.name}: not well-formed XML ({e})")
            bad += 1
            continue
        if item.get("tree_xml") == xml:
            unchanged += 1
            continue
        print(f"update {f.stem}")
        item["tree_xml"] = xml
        changed += 1

    if changed and not dry_run:
        src.write_text(json.dumps(items, indent=2, ensure_ascii=False) + "\n")
    verb = "would update" if dry_run else "updated"
    tail = f", {bad} malformed skipped" if bad else ""
    print(f"{verb} {changed} entries ({unchanged} unchanged{tail}) in {src}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", nargs="?", default="akshat", help='person, "all", or a json path')
    ap.add_argument("-i", "--xml-dir", default=None)
    ap.add_argument("--dry-run", action="store_true", help="report changes without writing the JSON")
    args = ap.parse_args()

    if args.target == "all":
        if args.xml_dir:
            sys.exit('"all" takes no -i; each person reads xml/<person>/')
        for src in sorted(GEN.glob("*.json")):
            write_back(src, GEN / "xml" / src.stem, args.dry_run)
    else:
        src = resolve(args.target)
        xml_dir = Path(args.xml_dir) if args.xml_dir else GEN / "xml" / src.stem
        write_back(src, xml_dir, args.dry_run)


if __name__ == "__main__":
    main()
