"""Trend analysis data: OCR the scanned ICMAI papers, read the Syllabus 2022 module list of each paper,
and map every question of every attempt to its module/chapter, topic and marks (Claude, checked).
Writes data/icmai/trend.json. Run on the GitHub runner (tesseract, pdftoppm, Claude Code)."""
import concurrent.futures as cf, json, re, subprocess, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from mcq_agent.generator import _call_claude  # noqa: E402

D = Path(__file__).resolve().parent
TERMS = ["Dec23", "Jun24", "Dec24", "Jun25", "Dec25", "Jun26"]
PAPERS = {"5": "Business Laws and Ethics", "6": "Financial Accounting", "7": "Direct and Indirect Taxation",
          "8": "Cost Accounting", "9": "Operations Management and Strategic Management",
          "10": "Corporate Accounting and Auditing", "11": "Financial Management and Business Data Analytics",
          "12": "Management Accounting", "13": "Corporate and Economic Laws", "14": "Strategic Financial Management",
          "15": "Direct Tax Laws and International Taxation", "16": "Strategic Cost Management",
          "17": "Cost and Management Audit", "18": "Corporate Financial Reporting",
          "19": "Indirect Tax Laws and Practice", "20A": "Strategic Performance Management and Business Valuation"}
MODEL = "claude-opus-5-5"


def ocr(pdf: Path) -> str:
    out = pdf.with_suffix(".ocr.txt")
    if out.exists() and out.stat().st_size > 1500:
        return out.read_text()
    tmp = pdf.parent / (pdf.stem + "_pg")
    subprocess.run(["pdftoppm", "-r", "200", "-gray", "-png", str(pdf), str(tmp)], check=True)
    pages = sorted(pdf.parent.glob(pdf.stem + "_pg*.png"))
    text = []
    for i, p in enumerate(pages, 1):
        t = subprocess.run(["tesseract", str(p), "-", "--psm", "6"], capture_output=True, text=True).stdout
        text.append(f"\n===== page {i} =====\n{t}")
        p.unlink()
    out.write_text("".join(text))
    return out.read_text()


MOD_TOOL = {"name": "modules", "description": "The paper's syllabus structure.", "input_schema": {
    "type": "object", "properties": {"modules": {"type": "array", "items": {"type": "object", "properties": {
        "no": {"type": "string", "description": "module number as in the syllabus, e.g. '6'"},
        "name": {"type": "string"}, "section": {"type": "string", "description": "section letter/name if any"},
        "weight": {"type": "string", "description": "section weightage like '30%' if given"}},
        "required": ["no", "name"]}}}, "required": ["modules"]}}

Q_TOOL = {"name": "questions", "description": "Every question of the paper, in order.", "input_schema": {
    "type": "object", "properties": {"rows": {"type": "array", "items": {"type": "object", "properties": {
        "q": {"type": "string", "description": "question number as printed, e.g. '2(a)', '4(b)(ii)', '1' for the compulsory MCQ block"},
        "marks": {"type": "number"},
        "module": {"type": "string", "description": "module number from the given list"},
        "topic": {"type": "string", "description": "the specific topic in 2-5 words, e.g. 'Redemption of debentures', 'Cash flow statement', 'IND AS 33 EPS'"},
        "kind": {"type": "string", "enum": ["practical", "theory", "mcq", "case"]},
        "choice": {"type": "boolean", "description": "true if this is an 'or' alternative / internal choice"}},
        "required": ["q", "marks", "module", "topic", "kind"]}},
        "compulsory": {"type": "string", "description": "the compulsory question(s), e.g. 'Q1 (MCQs, 20 marks)'"},
        "total": {"type": "number"}}, "required": ["rows", "total"]}}


def modules(paper: str, syllabus: str = "") -> list:
    name = PAPERS[paper]
    chunk = json.loads((D / "syllabus_blocks.json").read_text())[paper]
    sysmsg = "You read the ICMAI CMA Syllabus 2022 and list a paper's modules exactly as printed."
    user = (f"Paper {paper}: {name}. From this 'Syllabus Structure' table, list every module: number, name, the "
            f"section it is in, and its weight. Where one weight covers several modules, give it to each.\n\n{chunk}")
    return _call_claude(MODEL, sysmsg, user, MOD_TOOL, max_tokens=3000)["modules"]


SYS_Q = ("You are a CMA (ICMAI) faculty member making a chapter-wise trend analysis of past papers. From the OCR "
         "text of one question paper, list EVERY question and sub-question in order with its marks, the syllabus "
         "module it belongs to (use only module numbers from the list), a precise topic, and whether it is "
         "practical, theory, mcq or case. Keep 'or' alternatives (mark choice=true). The OCR may have errors in "
         "numbers; use the question numbering and marks printed in brackets. Marks of all compulsory rows plus one "
         "option of each choice must add up to the paper total (100).")


def classify(term: str, paper: str, mods: list) -> dict:
    out = D / term / f"P{paper}.json"
    if out.exists():
        return json.loads(out.read_text())
    pdf = D / term / f"P{paper}.pdf"
    if not pdf.exists():
        return {"missing": True}
    text = ocr(pdf)
    mlist = "\n".join(f"Module {m['no']}: {m['name']}" + (f" (Section {m.get('section')})" if m.get("section") else "") for m in mods)
    user = f"Paper {paper}: {PAPERS[paper]}, {term} attempt.\n\nModules:\n{mlist}\n\nOCR text of the question paper:\n{text[:60000]}"
    res = _call_claude(MODEL, SYS_Q, user, Q_TOOL, max_tokens=8000)
    out.write_text(json.dumps(res, indent=1))
    return res


def one_paper(paper: str):
    """Matrix job: OCR the paper's six attempts (two at a time), read its modules, map every question."""
    import os
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")
    pdfs = [D / t / f"P{paper}.pdf" for t in TERMS if (D / t / f"P{paper}.pdf").exists()]
    with cf.ThreadPoolExecutor(3) as ex:
        list(ex.map(ocr, pdfs))
    mods = modules(paper)
    (D / f"modules_P{paper}.json").write_text(json.dumps(mods, indent=1))
    res = {}
    for t in TERMS:
        try:
            res[t] = classify(t, paper, mods)
        except Exception as exc:  # noqa: BLE001
            res[t] = {"error": str(exc)[:300]}
            print("classify failed", t, paper, exc)
    print("paper", paper, {t: len((r or {}).get("rows") or []) for t, r in res.items()})


def merge():
    mods, trend, errors = {}, {}, []
    for p in PAPERS:
        mp = D / f"modules_P{p}.json"
        if mp.exists():
            mods[p] = json.loads(mp.read_text())
        for t in TERMS:
            f = D / t / f"P{p}.json"
            if f.exists():
                trend.setdefault(p, {})[t] = json.loads(f.read_text())
            else:
                errors.append(f"{t} P{p} missing")
    (D / "trend.json").write_text(json.dumps({"papers": PAPERS, "modules": mods, "trend": trend, "errors": errors}, indent=1))
    print("merged", sum(len(v) for v in trend.values()), "missing", len(errors), errors[:8])


def main():
    syl_pdf = D / "syllabus.pdf"
    syl = subprocess.run(["pdftotext", "-layout", str(syl_pdf), "-"], capture_output=True, text=True).stdout
    if len(syl) < 5000:
        syl = ocr(syl_pdf)
    mods_path = D / "modules.json"
    mods = json.loads(mods_path.read_text()) if mods_path.exists() else {}
    for p in PAPERS:
        if p not in mods:
            try:
                mods[p] = modules(p, syl)
            except Exception as exc:  # noqa: BLE001
                print("modules failed", p, exc)
            mods_path.write_text(json.dumps(mods, indent=1))
    jobs = [(t, p) for p in PAPERS for t in TERMS if p in mods]
    # OCR first (CPU), then Claude calls in parallel
    with cf.ThreadPoolExecutor(4) as ex:
        list(ex.map(lambda tp: ocr(D / tp[0] / f"P{tp[1]}.pdf") if (D / tp[0] / f"P{tp[1]}.pdf").exists() else "", jobs))
    trend, errors = {}, []
    with cf.ThreadPoolExecutor(4) as ex:
        futs = {ex.submit(classify, t, p, mods[p]): (t, p) for t, p in jobs}
        for f in cf.as_completed(futs):
            t, p = futs[f]
            try:
                trend.setdefault(p, {})[t] = f.result()
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{t} P{p}: {str(exc)[:200]}")
    (D / "trend.json").write_text(json.dumps({"papers": PAPERS, "modules": mods, "trend": trend, "errors": errors}, indent=1))
    print("done", sum(len(v) for v in trend.values()), "errors", len(errors), errors[:5])


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "merge":
        merge()
    elif len(sys.argv) > 1:
        one_paper(sys.argv[1])
    else:
        main()
