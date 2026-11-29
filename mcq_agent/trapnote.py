"""The trap reel's notes (queue/DATE/pyq_note.pdf): a printable worked solution for students who
comment NOTES. The question with its options (trap and answer marked), the steps, the statement for
tax computations, the shortcut and the your-turn question with its answer. Drawn from the checked reel
script, so it says exactly what the reel says.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

from .batch import batch_dir
from .config import ROOT

W, H, M = 1240, 1754, 90                 # A4 at 150 dpi, margin
FONTS = ROOT / "assets" / "fonts"
NAVY, YELLOW, RED, GREEN, INK, MUTED, PAPER = (16, 27, 58), (255, 205, 0), (200, 40, 50), (20, 130, 70), (25, 30, 45), (100, 108, 125), (252, 250, 244)


def _f(name: str, size: int):
    from PIL import ImageFont
    return ImageFont.truetype(str(FONTS / name), size)


def _plain(s) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"\1", str(s or "")).replace("{", "").replace("}", "")


def _spoken_out(say: str) -> str:
    return re.sub(r"\{([^|}]+)\|[^}]+\}", r"\1", say or "")


class _Doc:
    def __init__(self, header: str, footer: str):
        self.pages, self.header, self.footer = [], header, footer
        self._new()

    def _new(self):
        from PIL import Image, ImageDraw
        self.im = Image.new("RGB", (W, H), PAPER)
        self.d = ImageDraw.Draw(self.im)
        self.d.rectangle((0, 0, W, 96), fill=NAVY)
        self.d.text((M, 28), self.header, font=_f("Poppins-Bold.ttf", 30), fill=YELLOW)
        self.d.text((M, H - 70), self.footer, font=_f("Inter-Medium.otf", 24), fill=MUTED)
        self.d.text((W - M - 80, H - 70), f"{len(self.pages) + 1}", font=_f("Inter-Medium.otf", 24), fill=MUTED)
        self.pages.append(self.im)
        self.y = 140

    def need(self, h: int):
        if self.y + h > H - 110:
            self._new()

    def wrap(self, text: str, font, width: int) -> list[str]:
        out = []
        for para in str(text).split("\n"):
            line = ""
            for w in para.split(" "):
                t = (line + " " + w).strip()
                if self.d.textlength(t, font=font) <= width:
                    line = t
                else:
                    if line:
                        out.append(line)
                    line = w
            out.append(line)
        return out

    def text(self, text: str, size=30, name="Inter-Regular.otf", fill=INK, indent=0, gap=10):
        font = _f(name, size)
        for ln in self.wrap(text, font, W - 2 * M - indent):
            self.need(size + gap)
            self.d.text((M + indent, self.y), ln, font=font, fill=fill)
            self.y += int(size * 1.35)
        self.y += gap

    def heading(self, text: str, color=NAVY):
        self.need(90)
        self.y += 14
        self.d.rectangle((M, self.y + 6, M + 10, self.y + 46), fill=color)
        self.d.text((M + 26, self.y), text, font=_f("Poppins-Bold.ttf", 36), fill=color)
        self.y += 64

    def save(self, path: Path):
        self.pages[0].save(path, "PDF", save_all=True, append_images=self.pages[1:], resolution=150)


def make(item: dict, date: dt.date, handle: str = "@cacmagyan") -> Path | None:
    """Writes queue/DATE/pyq_note.pdf from the day's trap reel. None when there is no script."""
    s = item.get("script") or {}
    lines = s.get("lines") or []
    if not lines or item.get("error"):
        return None
    tax = item.get("subject") == "tax"
    header = "Tax computation notes" if tax else f"{s.get('series', 'QT TRAP')} notes"
    doc = _Doc(f"CA CMA GYAN · {header}", f"Notes by Rahul KP · {handle} · free for personal study")

    doc.text(item.get("topic", ""), size=48, name="Poppins-ExtraBold.ttf", fill=NAVY, gap=4)
    meta = s.get("header") or ""
    if item.get("asked_in") and "pattern" not in item.get("asked_in", ""):
        meta = f"{meta} · asked in {item['asked_in']}" if meta else f"Asked in {item['asked_in']}"
    if meta:
        doc.text(meta, size=26, name="Inter-Medium.otf", fill=MUTED, gap=18)

    # the question
    if s.get("question"):
        doc.heading("The question")
        doc.text(_plain(s["question"]), size=30)
        ans = s.get("answer")
        for i, o in enumerate(s.get("options") or []):
            mark, col = "", INK
            if i == ans:
                mark, col = "   ✓ correct", GREEN
            elif str(o).strip() == str(item.get("trap", "")).strip():
                mark, col = "   ✗ the trap", RED
            doc.text(f"({'abcd'[i]}) {o}{mark}", size=30, name="Inter-SemiBold.otf", fill=col, indent=20, gap=2)
        doc.y += 10
    elif tax:
        facts = next((ln for ln in lines if (ln.get("card") or {}).get("title", "").lower().startswith("the facts")), None)
        if facts:
            doc.heading("The facts")
            for r in facts["card"].get("rows") or []:
                doc.text("• " + _plain(r), size=30, indent=10, gap=2)
            doc.y += 10

    # the trap
    trap = next((ln for ln in lines if (ln.get("card") or {}).get("kind") == "trap"), None)
    tempting = [ln for ln in lines if (ln.get("card") or {}).get("kind") == "hook"]
    has_trap_row = any(r.get("trap") for ln in lines if (ln.get("card") or {}).get("kind") == "stmt"
                       for r in ln["card"].get("rows") or [])
    if trap or item.get("trap") or has_trap_row:
        doc.heading("The trap", RED)
        if len(tempting) > 1:
            doc.text("Tempting working: " + _plain(_spoken_out(tempting[-1]["say"])), size=29, fill=INK)
        if item.get("trap"):
            doc.text(f"Most students answer {item['trap']}. That is wrong.", size=29, name="Inter-SemiBold.otf", fill=RED)
        for st_ in [ln["card"] for ln in lines if (ln.get("card") or {}).get("kind") == "stmt"][-1:]:
            for r in st_.get("rows") or []:
                if r.get("trap"):
                    doc.text(f"✗ {r.get('op', '')} {_plain(r.get('l', ''))} = {r.get('a', '')}  (the trap)".strip(),
                             size=29, name="Inter-SemiBold.otf", fill=RED)

    # the steps
    steps = [ln for ln in lines if (ln.get("card") or {}).get("kind") == "step"
             and not (tax and (ln["card"].get("title", "").lower().startswith("the facts")))]
    if steps:
        doc.heading("Step by step", GREEN)
        for ln in steps:
            c = ln["card"]
            if c.get("title"):
                doc.text(_plain(c["title"]), size=30, name="Inter-Bold.otf", fill=NAVY, gap=2)
            for r in c.get("rows") or []:
                doc.text(_plain(r), size=29, name="DejaVuSansMono-Bold.ttf" if re.search(r"[=×÷]", str(r)) else "Inter-Regular.otf",
                         indent=24, gap=2)
            doc.y += 8

    # the statement (tax computations): the last, fullest one
    stmts = [ln["card"] for ln in lines if (ln.get("card") or {}).get("kind") == "stmt"]
    if stmts:
        st = stmts[-1]
        doc.heading(_plain(st.get("title", "Computation")))
        if st.get("sub"):
            doc.text(_plain(st["sub"]), size=24, fill=MUTED)
        font, bold = _f("Inter-Regular.otf", 28), _f("Inter-Bold.otf", 28)
        for r in st.get("rows") or []:
            if r.get("struck") or r.get("trap"):            # the trap row: shown under "The trap" instead
                continue
            doc.need(46)
            label = (f"{r['op']} " if r.get("op") else "") + _plain(r.get("l", ""))
            if r.get("sec"):
                label += f"  [{r['sec']}]"
            f = bold if r.get("tot") or r.get("final") else font
            doc.d.text((M + 10, doc.y), label, font=f, fill=INK)
            a = str(r.get("a", ""))
            doc.d.text((W - M - doc.d.textlength(a, font=bold), doc.y), a, font=bold, fill=INK)
            doc.y += 44
        doc.y += 10

    # shortcut
    sc = next((ln for ln in lines if (ln.get("card") or {}).get("kind") == "shortcut"), None)
    if sc:
        doc.heading("The shortcut", NAVY)
        for r in sc["card"].get("rows") or []:
            doc.text(_plain(r), size=30, name="DejaVuSansMono-Bold.ttf", indent=24, gap=2)

    # your turn
    yt = next((ln for ln in lines if (ln.get("card") or {}).get("kind") == "your_turn"), None)
    if yt:
        doc.heading("Your turn", NAVY)
        doc.text(_plain(_spoken_out(yt["say"])).replace("Your turn.", "").strip(), size=29)
        if item.get("your_turn_answer"):
            doc.text(f"Answer: {item['your_turn_answer']}", size=29, name="Inter-Bold.otf", fill=GREEN)

    doc.y += 20
    doc.text("Save these notes for revision. A new trap every day on " + handle + ".", size=26, fill=MUTED)
    out = batch_dir(date) / "pyq_note.pdf"
    doc.save(out)
    return out
