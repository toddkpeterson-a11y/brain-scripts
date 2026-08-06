#!/usr/bin/env python3
"""
Vault-optimization assistant: merge superseded note pairs.

Reads <VAULT>/00_CORE/superseded_pairs.csv. For each unique pair (older -> newer):
  1. Merge missing information (frontmatter keys + body sections) from older into newer.
  2. Append "Merged from <older filename> on <date>." to the newer note's body.
  3. Move the older note into C:/Users/toddk/merged_backup_YYYY-MM-DD/.
  4. Rewrite internal links that point to the older note to point to its final
     successor (follows supersession chains, e.g. A->B, B->C => links to A go to C).

Usage:
  python merge_superseded.py           # dry run: print the full plan, change nothing
  python merge_superseded.py --apply   # execute
"""

import csv
import datetime
import json
import os
import re
import shutil
import sys
from urllib.parse import unquote

VAULT = r"C:/Users/toddk/Documents/Brain"
CSV_PATH = os.path.join(VAULT, "00_CORE", "superseded_pairs.csv")
TODAY = datetime.date.today().isoformat()
BACKUP_DIR = f"C:/Users/toddk/merged_backup_{TODAY}"
APPLY = "--apply" in sys.argv

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

FM_START_RE = re.compile(r"^---[ \t]*\r?\n(.*?)\r?\n---[ \t]*\r?\n?", re.S)
KEY_RE = re.compile(r"^([^:\s-][^:]*):(?:\s+(.*))?$")
BLOCK_ITEM_RE = re.compile(r"^[ \t]*-[ \t]+")
HEADING_RE = re.compile(r"^#{1,6}\s")
LINK_RE = re.compile(
    r"\[\[([^\]|#]+)(#[^\]|]*)?(\|[^\]|]*)?\]\]|\[([^\]]*)\]\(\s*([^)\s]+)\s*\)"
)


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------
def basename_noext(name):
    b = name.strip().replace("\\", "/").split("/")[-1]
    if b.lower().endswith(".md"):
        b = b[:-3]
    return b


def norm(s):
    return re.sub(r"\s+", " ", s).strip().lower()


def parse_scalar(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1]
    return s


def split_flow(inner):
    parts, cur, q = [], [], None
    for ch in inner:
        if q:
            cur.append(ch)
            if ch == q:
                q = None
        elif ch in "\"'":
            q = ch
            cur.append(ch)
        elif ch == ",":
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    return [p.strip() for p in parts if p.strip()]


def split_frontmatter(text):
    m = FM_START_RE.match(text)
    if m:
        return m.group(1), text[m.end(0):], (text[:m.start(1)], text[m.end(1):m.end(0)])
    return None, text, None


def parse_fm_lines(fm_text):
    """Tolerant frontmatter parser for the vault's dialect (flow lists with
    #tags, block lists, quirky scalars). Returns (data, style, raw_lines)."""
    lines = fm_text.split("\n")
    data, style, raw = {}, {}, {}
    i, n = 0, len(lines)
    while i < n:
        ln = lines[i].rstrip("\r")
        m = KEY_RE.match(ln)
        if not m:
            i += 1
            continue
        key = m.group(1).strip()
        rest = (m.group(2) or "").strip()
        if rest.startswith("[") and rest.endswith("]"):
            inner = rest[1:-1]
            data[key] = split_flow(inner) if inner.strip() else []
            style[key] = "inline"
            raw[key] = [lines[i]]
            i += 1
        elif rest == "":
            items, j = [], i + 1
            keylines = [lines[i]]
            while j < n and BLOCK_ITEM_RE.match(lines[j].rstrip("\r")):
                keylines.append(lines[j])
                items.append(
                    parse_scalar(BLOCK_ITEM_RE.sub("", lines[j].rstrip("\r")).strip())
                )
                j += 1
            data[key], style[key], raw[key] = items, "block", keylines
            i = j
        else:
            data[key], style[key], raw[key] = parse_scalar(rest), "scalar", [lines[i]]
            i += 1
    return data, style, raw


def fmt_inline_list(items):
    parts = []
    for it in items:
        s = str(it)
        if '"' in s or "," in s or s.startswith("[") or "]]" in s or s.strip() != s:
            parts.append('"' + s.replace('"', '\\"') + '"')
        else:
            parts.append(s)
    return "[" + ", ".join(parts) + "]"


def unpack_embedded_fm(text):
    """Some auto-generated notes carry a duplicate frontmatter block inside an
    unclosed ```yaml fence at the top of the body (e.g. Local SEO workflow).
    Extract that embedded frontmatter (its keys get merged separately) and
    drop the malformed fence block so the real body content stays readable.
    Returns (clean_text, embedded_fm) where embedded_fm is
    (data, style, raw) or None."""
    _, body, sep = split_frontmatter(text)
    lines = body.split("\n")
    j = 0
    while j < len(lines) and not lines[j].strip():
        j += 1
    if j >= len(lines):
        return text, None
    if not re.match(r"^```\w*$\s*$", lines[j]):
        return text, None
    k = j + 1
    if k >= len(lines) or lines[k].strip() != "---":
        return text, None
    k += 1
    fm_lines = []
    while k < len(lines) and lines[k].strip() != "---":
        fm_lines.append(lines[k])
        k += 1
    if k >= len(lines):
        return text, None  # no closing ---: not a clean embedded frontmatter
    data, style, raw = parse_fm_lines("\n".join(fm_lines))
    if not data:
        return text, None
    del lines[j:k + 1]  # fence line, opening ---, fm lines, closing ---
    nfm, _, sep = split_frontmatter(text)
    new_text = sep[0] + (nfm if nfm is not None else "") + sep[1] + "\n".join(lines)
    return new_text, (data, style, raw)


def strip_trailing_notes(body):
    """Pull any trailing '---\nMerged from X on date.' blocks off the body;
    returns (body_without_notes, list of bare note strings)."""
    notes = []
    pat = re.compile(r"\n*---\n(Merged from .+? on \d{4}-\d{2}-\d{2}\.)\n*$")
    while True:
        m = pat.search(body)
        if not m:
            break
        notes.insert(0, m.group(1))
        body = body[:m.start()].rstrip()
    return body, notes


def join_notes(notes):
    return "\n\n".join(f"---\n{n}" for n in notes)


def sanitize_fences(body):
    """Fix unbalanced code fences: if the fence lines don't pair up, drop the
    last (unclosed) fence line. Balanced blocks are left intact."""
    lines = body.split("\n")
    inside = False
    last_open = None
    for i, ln in enumerate(lines):
        if re.match(r"^(```+|~~~+)\s*\w*$", ln):
            if inside:
                inside = False
            else:
                inside = True
                last_open = i
    if inside and last_open is not None:
        del lines[last_open]
    return "\n".join(lines)


def sanitize_body_fences(text):
    nfm, body, sep = split_frontmatter(text)
    if nfm is None:
        return text
    return sep[0] + nfm + sep[1] + sanitize_fences(body)


def split_sections(body):
    lines = body.split("\n")
    sections = []
    cur_head, cur = None, []
    for ln in lines:
        if HEADING_RE.match(ln):
            sections.append((cur_head, cur))
            cur_head, cur = ln, []
        else:
            cur.append(ln)
    sections.append((cur_head, cur))
    return sections


def read_text(path):
    with open(path, "r", encoding="utf-8", newline="") as fh:
        text = fh.read()
    crlf = "\r\n" in text
    if crlf:
        text = text.replace("\r\n", "\n")
    return text, crlf


def write_text(path, text, crlf):
    if crlf:
        text = text.replace("\n", "\r\n")
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


# --------------------------------------------------------------------------
# merge logic
# --------------------------------------------------------------------------
def merge_frontmatter(older_text, newer_text, older_filename, newer_filename,
                      extra_fm=None):
    """Return (new_newer_text, changes-dict). extra_fm = (data, style, raw)
    of an embedded frontmatter block found in the older note's body."""
    ofm, _, _ = split_frontmatter(older_text)
    nfm, nbody, nsep = split_frontmatter(newer_text)
    changes = {"added": [], "unioned": []}
    if ofm is None or nfm is None:
        return newer_text, changes
    odata, ostyle, oraw = parse_fm_lines(ofm)
    if extra_fm:
        edata, estyle, eraw = extra_fm
        for key in edata:
            if key not in odata:
                odata[key] = edata[key]
                ostyle[key] = estyle[key]
                oraw[key] = eraw[key]
            elif isinstance(odata[key], list) and isinstance(edata[key], list):
                for it in edata[key]:
                    if it not in odata[key]:
                        odata[key].append(it)
    ndata, nstyle, nraw = parse_fm_lines(nfm)

    lines = nfm.split("\n")

    def self_ref(item, older, newer):
        s = item.strip().strip("[]").strip("\"'").casefold()
        return s == basename_noext(older).casefold() or s == basename_noext(newer).casefold()

    # ---- union list keys present in both ----
    for key in list(ndata.keys()):
        if key not in odata:
            continue
        if not isinstance(ndata[key], list) or not isinstance(odata[key], list):
            continue
        merged = list(ndata[key])
        for it in odata[key]:
            if it in merged or self_ref(it, older_filename, newer_filename):
                continue
            merged.append(it)
        if merged == ndata[key]:
            continue
        if nstyle[key] == "inline":
            for idx, ln in enumerate(lines):
                if ln.rstrip("\r").split(":", 1)[0].strip() == key:
                    lines[idx] = f"{key}: {fmt_inline_list(merged)}"
                    break
        else:
            start = None
            for idx, ln in enumerate(lines):
                if ln.rstrip("\r").split(":", 1)[0].strip() == key:
                    start = idx
                    break
            end = start + 1
            while end < len(lines) and BLOCK_ITEM_RE.match(lines[end].rstrip("\r")):
                end += 1
            new_lines = [f"{key}:"] + [f"  - {it}" for it in merged]
            lines[start:end] = new_lines
        changes["unioned"].append(key)

    # ---- add missing keys (drop self-references to older/newer note) ----
    for key in odata:
        if key in ndata:
            continue
        if key.startswith("-"):
            continue
        val = odata[key]
        if isinstance(val, list):
            items = [it for it in val if not self_ref(it, older_filename, newer_filename)]
            if not items:
                continue
            if len(items) == len(val):
                lines.extend(oraw[key])
            elif ostyle[key] == "inline":
                lines.append(f"{key}: {fmt_inline_list(items)}")
            else:
                lines.append(f"{key}:")
                lines.extend(f"  - {it}" for it in items)
            changes["added"].append(key)
        elif isinstance(val, str):
            if not val.strip():
                continue
            if self_ref(val, older_filename, newer_filename):
                continue
            lines.extend(oraw[key])
            changes["added"].append(key)

    new_fm = "\n".join(lines)
    new_text = nsep[0] + new_fm + nsep[1] + nbody
    return new_text, changes


def merge_body(newer_text, older_body, newer_filename, older_filename):
    """Return (new_newer_text, appended_sections). Existing 'Merged from...'
    notes are kept at the very end, after any newly appended sections."""
    nfm, nbody, nsep = split_frontmatter(newer_text)
    body, notes = strip_trailing_notes(nbody)
    newer_norm = norm(body)
    # the older note's own trailing "Merged from..." notes are provenance of
    # its history, not content to merge (the newer records its own notes)
    older_body, _ = strip_trailing_notes(older_body)
    additions = []
    for head, content in split_sections(older_body):
        # drop a leading H1 that just repeats the older note's own name
        if head and re.match(r"^#\s", head) and norm(head[2:].strip()) == norm(
            basename_noext(older_filename)
        ):
            head = None
        text = "\n".join(([head] if head else []) + content).strip()
        if not text:
            continue
        if norm(text) in newer_norm:
            continue
        # list-only section: drop items already present in the newer note
        if content and all(re.match(r"^\s*[-*+]\s", c) or not c.strip() for c in content):
            keep = [c for c in content if not c.strip() or norm(c) not in newer_norm]
            if not any(c.strip() for c in keep):
                continue
            block = "\n".join(([head] if head else []) + keep).rstrip()
        else:
            block = text
        additions.append(block)
    if not additions and not notes:
        return newer_text, []
    body = body.rstrip("\n")
    if additions:
        body = body + "\n\n" + "\n\n".join(additions)
    if notes:
        body = body + "\n\n" + join_notes(notes) + "\n"
    head = nsep[0] + (nfm if nfm is not None else "") + nsep[1]
    new_text = head + body
    return new_text, additions


def add_merge_note(newer_text, older_filename):
    nfm, nbody, nsep = split_frontmatter(newer_text)
    body, notes = strip_trailing_notes(nbody)
    note = f"Merged from {older_filename} on {TODAY}."
    if note in notes:
        return newer_text, False
    notes.append(note)
    body = body.rstrip("\n") + "\n\n" + join_notes(notes) + "\n"
    head = nsep[0] + (nfm if nfm is not None else "") + nsep[1]
    return head + body, True


# --------------------------------------------------------------------------
# link rewriting
# --------------------------------------------------------------------------
def rewrite_links(text, old_base, new_base, new_with_ext):
    def fix(m):
        if m.group(1) is not None:  # wiki link [[target#anchor|alias]]
            t = m.group(1).strip()
            if basename_noext(unquote(t)).casefold() == old_base.casefold():
                had_ext = t.rstrip().endswith(".md")
                target = new_with_ext if had_ext else new_base
                return f"[[{target}{m.group(2) or ''}{m.group(3) or ''}]]"
            return m.group(0)
        # markdown link [text](target)
        t = m.group(5).strip()
        anchor = ""
        if "#" in t:
            t, anchor = t.split("#", 1)
            anchor = "#" + anchor
        if basename_noext(unquote(t)).casefold() == old_base.casefold():
            return f"[{m.group(4)}]({new_with_ext}{anchor})"
        return m.group(0)

    return LINK_RE.sub(fix, text)


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------
def main():
    rows = list(csv.DictReader(open(CSV_PATH, encoding="utf-8-sig")))
    pairs, seen = [], set()
    for r in rows:
        key = (r["older"], r["newer"])
        if key not in seen:
            seen.add(key)
            pairs.append(key)

    groups = {}
    for older, newer in pairs:
        groups.setdefault(older, [])
        if newer not in groups[older]:
            groups[older].append(newer)

    depth_memo = {}

    def chain_depth(f):
        if f not in groups:
            return 0
        if f in depth_memo:
            return depth_memo[f]
        depth_memo[f] = 1 + max(chain_depth(n) for n in groups[f])
        return depth_memo[f]

    succ_memo = {}

    def final_successor(f):
        if f not in groups or f in succ_memo:
            return succ_memo.get(f, f)
        best = max(groups[f], key=lambda n: (chain_depth(n), -groups[f].index(n)))
        succ_memo[f] = final_successor(best)
        return succ_memo[f]

    order = sorted(groups.keys(), key=lambda f: -chain_depth(f))

    report = {"date": TODAY, "pairs": [], "skipped": [], "moves": [], "links": []}
    report_path = os.path.join(BACKUP_DIR if APPLY else ".", "merge_report.json")

    if APPLY:
        if os.path.exists(BACKUP_DIR):
            sys.exit(f"Abort: backup dir already exists: {BACKUP_DIR}")
        os.makedirs(BACKUP_DIR)
        snap = os.path.join(BACKUP_DIR, "premerge_snapshots")
        os.makedirs(snap)
        print(f"Backup dir: {BACKUP_DIR}")

    # ---- Phase 1: merge into newers ----
    for older in order:
        older_path = os.path.join(VAULT, older)
        if not os.path.exists(older_path):
            report["skipped"].append(older)
            continue
        older_text, older_crlf = read_text(older_path)
        older_text, embedded_fm = unpack_embedded_fm(older_text)
        older_text = sanitize_body_fences(older_text)
        pair_rec = {
            "older": older,
            "newers": [],
            "link_target": final_successor(older),
        }
        for newer in groups[older]:
            newer_path = os.path.join(VAULT, newer)
            if not os.path.exists(newer_path):
                pair_rec["newers"].append(
                    {"newer": newer, "error": "newer missing"}
                )
                continue
            newer_text, newer_crlf = read_text(newer_path)
            # newer notes may carry the same embedded-frontmatter quirk as
            # olders; unpack it and fold its keys into the real frontmatter
            newer_text, newer_embedded = unpack_embedded_fm(newer_text)
            newer_text = sanitize_body_fences(newer_text)
            if newer_embedded:
                newer_text, _ = merge_frontmatter(
                    newer_text, newer_text, newer, newer, extra_fm=newer_embedded
                )
            rec = {"newer": newer, "fm": {}, "body_sections": []}

            t1, fm_ch = merge_frontmatter(older_text, newer_text, older, newer,
                                          extra_fm=embedded_fm)
            rec["fm"] = fm_ch

            _, older_body, _ = split_frontmatter(older_text)
            t2, added = merge_body(t1, older_body, newer, older)
            rec["body_sections"] = [s.split("\n", 1)[0][:80] for s in added]

            t3, noted = add_merge_note(t2, older)
            rec["merge_note"] = noted
            rec["words_appended"] = sum(len(s.split()) for s in added)

            if APPLY:
                snap_path = os.path.join(snap, newer)
                if not os.path.exists(snap_path):
                    shutil.copy2(newer_path, snap_path)
                write_text(newer_path, t3, newer_crlf)
            pair_rec["newers"].append(rec)
        report["pairs"].append(pair_rec)

    # ---- Phase 2: move olders to backup ----
    for older in order:
        older_path = os.path.join(VAULT, older)
        if not os.path.exists(older_path):
            continue
        dest = os.path.join(BACKUP_DIR, older)
        if APPLY:
            shutil.move(older_path, dest)
        report["moves"].append({"older": older, "to": dest})

    # ---- Phase 3: rewrite links across the vault ----
    vault_files = []
    for root, dirs, files in os.walk(VAULT):
        dirs[:] = [
            d for d in dirs
            if d not in (".obsidian", ".tmp.drivedownload", ".tmp.driveupload", ".git")
        ]
        for f in files:
            if f.endswith(".md"):
                vault_files.append(os.path.join(root, f))

    cache = {}
    for older in order:
        target = final_successor(older)
        old_base = basename_noext(older)
        new_base = basename_noext(target)
        per_file = []
        total = 0
        for path in vault_files:
            if path not in cache:
                cache[path] = read_text(path)
            text, crlf = cache[path]
            new_text = rewrite_links(text, old_base, new_base, target)
            if new_text != text:
                total += 1
                per_file.append(os.path.relpath(path, VAULT))
                if APPLY:
                    cache[path] = (new_text, crlf)
        report["links"].append(
            {"older": older, "to": target, "files_changed": len(per_file),
             "files": sorted(per_file)}
        )

    if APPLY:
        for path, (text, crlf) in cache.items():
            orig, _ = read_text(path)
            if text != orig:
                write_text(path, text, crlf)
        with open(report_path, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, ensure_ascii=False)
        print(f"Manifest written: {report_path}")

    # ---- summary ----
    print("=" * 78)
    print(f"SUPERSEDED-PAIR MERGE REPORT — {TODAY}  ({'DRY RUN' if not APPLY else 'APPLIED'})")
    print("=" * 78)
    for p in report["pairs"]:
        print(f"\n• {p['older']}")
        print(f"    → link target: {p['link_target']}")
        for n in p["newers"]:
            fm = n["fm"]
            fm_s = []
            if fm.get("added"):
                fm_s.append(f"+fm keys: {', '.join(fm['added'])}")
            if fm.get("unioned"):
                fm_s.append(f"∪fm lists: {', '.join(fm['unioned'])}")
            fm_txt = "; ".join(fm_s) if fm_s else "no fm change"
            secs = n["body_sections"]
            w = n.get("words_appended", 0)
            note = "note added" if n.get("merge_note") else "note present"
            print(f"    → {n['newer']}")
            print(f"        {fm_txt}")
            print(f"        +{len(secs)} section(s) ({w} words) appended; {note}")
            for s in secs:
                print(f"            - {s}")
    print("\nMOVES:")
    for m in report["moves"]:
        print(f"    {m['older']}  →  {m['to']}")
    if report["skipped"]:
        print("\nSKIPPED (older missing):", report["skipped"])
    print("\nLINK REWRITES:")
    for l in report["links"]:
        print(f"    {l['older']} → {l['to']}: {l['files_changed']} file(s)")
    total_moved = len(report["moves"])
    total_links = sum(l["files_changed"] for l in report["links"])
    print("\n" + "-" * 78)
    print(f"Pairs: {len(report['pairs'])} | Olders archived: {total_moved} | "
          f"Link rewrites: {total_links} file-rewrites")
    if not APPLY:
        print("DRY RUN — nothing was changed. Re-run with --apply to execute.")


if __name__ == "__main__":
    main()
