"""Rebuild the A to Z index in recipe-index.html.

Run from any folder:  python build_index.py
Reads the chapter pages and index-categories.txt. Needs Python 3.8+ and
nothing else. If it finds a mistake in the categories file, it explains the
problem and leaves recipe-index.html unchanged.
"""
import difflib
import html
import re
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
PAGE = HERE / "recipe-index.html"
CATEGORIES = HERE / "index-categories.txt"
START, END = "<!-- index:start -->", "<!-- index:end -->"
KEEP_TOGETHER = 6  # lists this short never split across columns

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def read(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return f.read()


def plain(text):
    """Lower-case letters and digits only, accents removed, for sorting."""
    text = unicodedata.normalize("NFKD", text.replace("đ", "d").replace("Đ", "D"))
    text = text.encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]", "", text)


def esc(text):
    return html.escape(text, quote=False)


def anchor(heading):
    return "i-" + plain(heading).replace(" ", "-")


def load_recipes():
    """Map each recipe name (link without its number) to number, title, link."""
    recipes, problems = {}, []
    for page in sorted(HERE.glob("[0-9]*.html")):
        for rid, inner in re.findall(r'<h2 id="([^"]+)"[^>]*>(.*?)</h2>', read(page), re.S):
            heading = " ".join(html.unescape(re.sub(r"<[^>]+>", "", inner)).split())
            m_id = re.match(r"(\d+\.\d+)-(.+)", rid)
            m_title = re.match(r"(\d+\.\d+)\s+(.+)", heading)
            if not m_id or not m_title:
                problems.append(f'{page.name}: cannot read a number from "{rid}"')
                continue
            if m_id[1] != m_title[1]:
                problems.append(f"{page.name}: link says {m_id[1]} but title says {m_title[1]} ({m_title[2]})")
            if m_id[2] in recipes:
                problems.append(f'{page.name}: two recipes share the name "{m_id[2]}"')
            title = re.sub(r"^(The) (.+)$", r"\2, \1", m_title[2])
            recipes[m_id[2]] = (m_title[1], title, f"{page.name}#{rid}")
    return recipes, problems


def load_categories(recipes):
    headings, also, dishes, refs, problems = {}, {}, [], [], []
    current = None

    def known(name, line_no):
        if name in recipes:
            return True
        close = difflib.get_close_matches(name, recipes, 1)
        hint = f' Did you mean "{close[0]}"?' if close else ""
        problems.append(f'{CATEGORIES.name} line {line_no}: no recipe named "{name}".{hint}')
        return False

    for line_no, raw in enumerate(read(CATEGORIES).splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1].strip()
            if current not in ("DISH NAMES", "CROSS-REFERENCES"):
                if current in headings:
                    problems.append(f"{CATEGORIES.name} line {line_no}: [{current}] appears twice")
                headings.setdefault(current, [])
        elif current is None:
            problems.append(f"{CATEGORIES.name} line {line_no}: text before the first [heading]")
        elif current in ("DISH NAMES", "CROSS-REFERENCES"):
            left, sep, right = (part.strip() for part in line.partition("="))
            if not sep or not left or not right:
                problems.append(f'{CATEGORIES.name} line {line_no}: expected "name = target"')
            elif current == "CROSS-REFERENCES":
                refs.append((left, [t.strip() for t in right.split(";")], line_no))
            elif known(right, line_no):
                dishes.append((left, right))
        elif line.lower().startswith("see also:"):
            also[current] = ([t.strip() for t in line[9:].split(";")], line_no)
        else:
            name, _, note = line.partition(" ")
            if known(name, line_no):
                headings[current].append((name, note.strip()))

    targets = [(t, n) for _, ts, n in refs for t in ts] + [(t, n) for ts, n in also.values() for t in ts]
    for target, line_no in targets:
        if target not in headings:
            problems.append(f"{CATEGORIES.name} line {line_no}: no heading [{target}]")
    for heading, members in headings.items():
        if not members:
            problems.append(f"{CATEGORIES.name}: [{heading}] has no recipes")
    return headings, {h: ts for h, (ts, _) in also.items()}, dishes, refs, problems


def build(recipes, headings, also, dishes, refs):
    def entry(name, label=None, note=""):
        number, title, link = recipes[name]
        note = f' <em class="index-note">{esc(note)}</em>' if note else ""
        return f'<a href="{link}">{esc(label or title)}</a>&nbsp;<span class="index-num">{number}</span>{note}'

    def links(names):
        return "; ".join(f'<a href="#{anchor(n)}">{esc(n)}</a>' for n in names)

    rows = []
    for heading, members in headings.items():
        members = sorted(members, key=lambda m: plain(recipes[m[0]][1]))
        see = f"<em>see also</em> {links(also[heading])}" if heading in also else ""
        if len(members) == 1:
            name, note = members[0]
            stem = plain(heading).split()[0].rstrip("s")
            # "Irish: Irish Beef Stew" would repeat itself, so print the title alone
            label = "" if plain(recipes[name][1]).startswith(stem) else f"<strong>{esc(heading)}:</strong> "
            row = f'      <li id="{anchor(heading)}">{label}{entry(name, note=note)}{"; " + see if see else ""}</li>'
        else:
            items = [entry(n, note=t) for n, t in members] + ([see] if see else [])
            keep = " index-keep" if len(items) <= KEEP_TOGETHER else ""
            inner = "\n".join(f"          <li>{i}</li>" for i in items)
            row = (f'      <li class="index-group{keep}" id="{anchor(heading)}"><strong>{esc(heading)}</strong>\n'
                   f"        <ul>\n{inner}\n        </ul>\n      </li>")
        rows.append((plain(heading), row))
    rows += [(plain(label), f"      <li>{entry(name, label)}</li>") for label, name in dishes]
    rows += [(plain(word), f"      <li>{esc(word)}, <em>see</em> {links(ts)}</li>") for word, ts, _ in refs]
    rows.sort(key=lambda r: r[0])

    letters = {}
    for key, row in rows:
        letters.setdefault(key[0].upper(), []).append(row)
    out = ['  <nav class="index-letters" aria-label="Jump to letter">']
    for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        out.append(f'    <a href="#letter-{c}">{c}</a>' if c in letters else f"    <span>{c}</span>")
    out += ["  </nav>", "", '  <div class="az-index">']
    for c, group in letters.items():
        out += [f'    <h2 class="index-letter" id="letter-{c}">{c}</h2>', "    <ul>", *group, "    </ul>"]
    out.append("  </div>")
    return "\n".join(out), len(rows)


def broken_links():
    pages = {p.name: read(p) for p in HERE.glob("*.html")}
    ids = {name: set(re.findall(r'id="([^"]+)"', text)) for name, text in pages.items()}
    found = []
    for name, text in sorted(pages.items()):
        for page, target in re.findall(r'href="([\w-]+\.html)?#([^"]+)"', text):
            if target not in ids.get(page or name, ()):
                found.append(f"{name} links to {page or name}#{target}")
    return found


def main():
    recipes, problems = load_recipes()
    headings, also, dishes, refs, more = load_categories(recipes)
    problems += more
    page = read(PAGE)
    if page.count(START) != 1 or page.count(END) != 1:
        problems.append(f"{PAGE.name} must contain {START} and {END} once each")
    if problems:
        print("Index NOT updated. Please fix:")
        print("\n".join("  - " + p for p in problems))
        return 1

    body, count = build(recipes, headings, also, dishes, refs)
    newline = "\r\n" if "\r\n" in page else "\n"
    before, rest = page.split(START)
    after = rest.split(END)[1]
    new = before + START + newline + body.replace("\n", newline) + newline + "  " + END + after
    with open(PAGE, "w", encoding="utf-8", newline="") as f:
        f.write(new)
    print(f"Index updated: {len(recipes)} recipes, {count} entries.")

    filed = {n for members in headings.values() for n, _ in members}
    missing = [f"{num} {title}" for name, (num, title, _) in recipes.items() if name not in filed]
    if missing:
        print("Not under any heading yet:")
        print("\n".join("  - " + m for m in missing))
    broken = broken_links()
    if broken:
        print("Broken links on the site (the script does not change these):")
        print("\n".join("  - " + b for b in broken))
    return 0


if __name__ == "__main__":
    sys.exit(main())
