"""Check answer_key.yaml against the real PDFs. Run: uv run python sample/check_sources.py

It looks for every serial number, part number and value of the key in the PDF text, and it
calculates which notices apply to each test machine. This is a tool for us, not for the app.
"""

import re
import sys
from pathlib import Path

import pypdfium2 as pdfium
import yaml

ROOT = Path(__file__).parent


def plain(text: str) -> str:
    """Same dashes, no spaces and no line breaks, so a cut part number is still found."""
    text = re.sub(r"[\ufffe\x02\u00ad]", "", text)
    text = re.sub(r"[–—−]", "-", text)
    text = re.sub(r"\bl72S(?=\d)", "172S", text)  # typing mistake in two real notices
    return re.sub(r"\s+", "", text).lower()


def split_serial(serial: str) -> tuple[str, int]:
    """'172S9491' -> ('172S', 9491) and '17281450' -> ('', 17281450)"""
    match = re.fullmatch(r"(.*?[A-Z])?(\d+)", serial)
    if not match:
        raise ValueError(f"not a serial number: {serial}")
    return match[1] or "", int(match[2])


def covers(rule: dict, model: str, serial: str) -> bool:
    if model not in rule.get("models", [rule.get("model")]):
        return False
    if rule["serials"] == "all":
        return True
    prefix, number = split_serial(serial)
    for item in rule["serials"]:
        first, _, last = str(item).partition("-")
        (first_prefix, low), (_, high) = split_serial(first), split_serial(last or first)
        if prefix == first_prefix and low <= number <= high:
            return True
    return False


def check_notice(notice: dict) -> list[str]:
    problems = []
    path = ROOT / "pdfs" / f"AD-{notice['code']}.pdf"
    with pdfium.PdfDocument(path) as pdf:
        pages = [plain(page.get_textpage().get_text_bounded()) for page in pdf]
    whole = "".join(pages)

    wanted = [str(notice["code"]), f"{notice['effective_on']:%B} {notice['effective_on'].day}"]
    wanted += notice["replaces"]
    for rule in notice["applies_to"]:
        wanted += rule.get("models", [rule.get("model")])
        if rule["serials"] != "all":
            wanted += [part for item in rule["serials"] for part in str(item).split("-")]
    for value in wanted:
        found = plain(value) in whole
        # Hidden text behind a picture has reading mistakes: 'Fl 7201910' for F17201910.
        relaxed = plain(value).replace("1", "l") in whole.replace("1", "l")
        without_letters = re.sub(r"^[A-Z]+", "", value) in whole  # 'FR17200531 through 17200590'
        if not (found or relaxed or without_letters):
            problems.append(f"{notice['code']}: {value} is not in the PDF")

    for fact in notice["facts"]:
        if fact.get("from_picture"):
            continue  # a person checked these by eye
        text = pages[fact["page"] - 1]
        problems += [
            f"{notice['code']} {fact['id']}: '{value}' is not on page {fact['page']}"
            for value in fact["values"]
            if plain(value) not in text
        ]
    return problems


def main() -> int:
    key = yaml.safe_load((ROOT / "answer_key.yaml").read_text(encoding="utf-8"))
    problems = [p for notice in key["notices"] for p in check_notice(notice)]

    replaced = {code for notice in key["notices"] for code in notice["replaces"]}
    for machine in key["machines"]:
        result: dict[str, list[str]] = {"applies": [], "maybe": []}
        for notice in key["notices"]:
            if notice["code"] in replaced:
                continue
            for rule in notice["applies_to"]:
                if covers(rule, machine["model"], machine["serial"]):
                    result["maybe" if rule.get("only_if") else "applies"].append(notice["code"])
                    break
        for name, codes in result.items():
            if sorted(codes) != sorted(machine[name]):
                problems.append(f"{machine['serial']} {name}: {sorted(codes)} != {machine[name]}")

    files = {path.stem for path in (ROOT / "pdfs").glob("AD-*.pdf")}
    missing = files ^ {f"AD-{notice['code']}" for notice in key["notices"]}
    problems += [f"{name}: PDF or answer key is missing" for name in sorted(missing)]

    notices, machines = len(key["notices"]), len(key["machines"])
    print("\n".join(problems) or f"OK: {notices} notices, {machines} machines")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
