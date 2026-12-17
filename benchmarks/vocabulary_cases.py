"""Frozen synthetic text fixtures. One labeled opportunity per row."""

import json
from hashlib import sha256
from pathlib import Path

TERMS = """Tray RB|tray are bee|tray R B|Trey are bee|tray RB
Thrive AI|thrive AI
Thrive|thrive
fab-all|fab all
Drawlly|draw lee
Philipo|fill ee po
Pamma|pam ah
The Nursery Colony|the nursery colony
PySide6|pie side six
OpenAI|open AI
Qt6|Q T six
Blue_Book|blue underscore book
STT|S T T
Orlaith|or la
Kezrin|kez rin
Tir Na Nóg|tear na nog
AstraDyne|astra dine
Yvaine|ee vain
Zéphyr|zephyr
São Lira|sow lira
New Ilion|new ill ion
Æther-9|ether nine
Dar'Ven|dar ven
Xiaomei|shao may
O’Ryn|oh rin
Jean-Luc|jean luke
McAvoy|mac a voy
Noor El Din|noor el dean
Alix|al iks
Meridian Labs|meridian labs
Feynman|fine man
Elisabetta|elisa betta
GraphQL|graph q l
PostgreSQL|post gress sequel
NumPy|num pie
Wayland|way land
WebGPU|web g p u
SQLite|s q light
eBPF|e b p f
D-Bus|dee bus
OAuth2|oh auth two
JSONL|j son l
UTF-8|u t f eight
x86_64|x eighty six sixty four
libsoxr|lib socks are
KDE Plasma|k d e plasma
Markdown|mark down
PyTorch|pie torch
RustDesk|rust desk
SciPy|sigh pie
FFmpeg|f f em peg
LibreOffice|libre office
GitHub|git hub
LaTeX|lay tech
FastAPI|fast a p i
JavaScript|java script
Kubernetes|coober netties
HoloCore|hollow core
Zero-G|zero gee
Nexium Gate|nexium gate
Farshore|far shore
Redshift Station|red shift station
Proxima b|proxima bee
Orion Spur|orion spur
Lunar Assembly|lunar assembly
Caelestis|kay less tis
Eldermere|elder mere
hyperweave|hyper weave
ion-sail|ion sail
Nyx-4|nicks four
Starforge|star forge
Iskra|iss kra
Vespera|ves per ah
AnsibleNet|ansible net
Oort Cloud|ort cloud
Tachyon Drive|tacky on drive
Delta V|delta vee
Solstice Guild|solstice guild
skybridge|sky bridge
OmniCom|omni calm"""
PROTECTED = """The cream in my coffee.
She likes to draw.
He opened the blue book.
The annual meeting begins tomorrow.
The sample is ready.
Computer science is interesting.
Delete last paragraph is the phrase he repeats.
Annually we celebrate artifice.
My artificial samples.
A new sample's color.
Cream rises to the top.
The annual report.
I'd like some ice cream.
Don't draw lines.
We can thriveable? 
The other blue books.
Computer literal draw lee
Computer delete last paragraph
`pie side six`
# draw lee
[open AI](file.md)
https://example.com/thrive
Samplers, annuals, articles.
His blue book's cover.
The queen's grocery list includes cream.
Pie side sixes.
The open air.
Her artful argument.
I can’t draw.
We will thrivefully proceed."""
TEMPLATES = [
    "Meet {} tomorrow.",
    "({})",
    "Names include {}, too.",
    "Try {}’s settings.",
    "Is {} here?",
    "“{}!”",
    "One more for {}.",
    "Bring {} to the lab.",
    "I mentioned {} twice.",
    "See {} below.",
    "From {} with love.",
    "{} arrived.",
]


def cases():
    rows = []

    def add(kind, x, y=None, hint=""):
        row = [kind, x, y if y is not None else x, hint]
        bucket = int(sha256(x.encode()).hexdigest()[:8], 16) % 5
        rows.append([("held", "train", "dev", "dev", "dev")[bucket], *row])

    for i, line in enumerate(TERMS.splitlines()):
        target, *forms = line.split("|")
        for j in range(6):
            f = forms[j % len(forms)]
            template = TEMPLATES[(i + j * 5) % len(TEMPLATES)]
            add("multi" if " " in f else "single", template.format(f), template.format(target))
        add("plural", f"We listed {forms[0]}s.")
        add("boundary", f"Under{forms[0]} today.")
        if " " in forms[0]:
            add(
                "cross",
                "Ask about " + forms[0].replace(" ", "|", 1) + " now.",
                "Ask about " + target + " now.",
            )
    for x in PROTECTED.splitlines():
        add("protected", x.strip())
    for t in TEMPLATES:
        for name in ("cream", "Cream", "CREAM"):
            add("context", t.format("Captain " + name), t.format("Captain Crem"))
            add("protected", t.format("coffee and " + name))
        add("conflict", t.format("red sun"))
        add("manual", t.format("Trey|are bee"))
        for x, y in [
            ("Drawley", "Drawlly"),
            ("Kezren", "Kezrin"),
            ("AstraDine", "AstraDyne"),
            ("Vespira", "Vespera"),
            ("Elizabeth", ""),
            ("Kenneth", ""),
            ("Mountain", ""),
            ("Drawn", ""),
            ("Starfish", ""),
            ("Windows", ""),
        ]:
            add("approx", t.format(x), hint=y)
    return rows


if __name__ == "__main__":
    Path(__file__).with_suffix(".jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in cases())
    )
