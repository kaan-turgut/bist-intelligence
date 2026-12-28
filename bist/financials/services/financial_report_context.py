"""Read a KAP filing's measurement basis from its own evidence, never by year."""

import calendar
import hashlib
import json
import re
import unicodedata
import zipfile
from pathlib import Path

import pandas as pd
from unidecode import unidecode

from bist.financials.parsing.eps import DATE, MONTHS, pdf_pages
from bist.paths import FINANCIAL_STATEMENTS_DIR

# Issuers write "satın alma gücü", "satınalma gücü", "satın alım gücü", "alım
# gücü(yle)" or, without the noun, "satın alma esasına göre" in the same header.
PURCHASING_POWER = re.compile(
    r"\b(?:satin\s*)?al(?:ma|im)\s*gucu|\bsatin\s*al(?:ma|im)\s+esasi"
)
# The phrase closes the header's "(Tutarlar ... )" sentence. Further down the page
# it belongs to policy text, such as pre-2005 assets at 31 December 2004 prices.
_HEADER_SENTENCE = 250
NUMERIC_DATE = re.compile(r"\b(\d{1,2})[./](\d{1,2})[./](\d{4})\b")
# IAS 29 reporters show this gain or loss in profit or loss and remove it from
# operating cash flow; nominal accounts have neither line.
MONETARY_POSITION_ITEMS = frozenset(
    {
        "net parasal pozisyon kazanclari (kayiplari)",
        "net parasal pozisyon kari (zarari)",
        "parasal pozisyon kazanc ve kayiplariyla ilgili duzeltmeler",
    }
)
ADJACENT_RULE = "monetary_position_and_adjacent_filings_restated"
_ADJACENT_DAYS = 370  # four fiscal quarters, allowing for month lengths
_CURRENCY = r"(?:fonksiyonel|gecerli|islevsel) para birimi"
_FOREIGN = r"(?:abd dolari|amerikan dolari|us dolari|usd|avro|euro|eur)\b"
_PARENT = r"\b(?:sirket|grup|ortaklik|topluluk|holding)\b"
# The parent's own currency: no subsidiary, branch or associate may stand
# between the parent and the phrase, and the currency must be its predicate.
_NOT_PARENT = r"(?:(?!bagli|istirak|sube|musterek|sirketler|dahil|tarihine kadar)[^.;:]){0,90}?"
FOREIGN_PARENT = re.compile(
    _PARENT + _NOT_PARENT + _CURRENCY
    + r"(?:nin|ni)?,?(?: olan| olarak)?,? [\"'(]*" + _FOREIGN
    # "... USD olan bağlı ortaklığı" and "USD olmayan" describe someone else.
    + r"(?!\W*(?:\w+\W+){0,2}?(?:olan|olmayan|disinda)\b)"
    + r"|" + _PARENT + _NOT_PARENT + _CURRENCY + r"ni\b"
    + r"(?:(?!tarihine kadar)[^.;]){0,220}?" + _FOREIGN + r"\S* olarak (?:belirle|kabul)"
)


def normalize_text(text):
    text = re.sub(r"\s+", " ", unidecode(text)).lower()
    for pattern, replacement in (
        (r"\bt l\b", "tl"),
        (r"\bt urk\b", "turk"),
        (r"\bt utarlar\b", "tutarlar"),
    ):
        text = re.sub(pattern, replacement, text)
    return text


def _dates(text):
    """Every real, complete date in normalized text as ``(position, date tuple)``.

    Impossible dates are typing errors in the source ("31 Haziran 2024") and
    must not contradict the correct date printed on the other pages.
    """
    found = [
        (m.start(), (int(m[3]), MONTHS[m[2]], int(m[1])))
        for m in DATE.finditer(text)
        if m[3]
    ]
    found += [
        (m.start(), (int(m[3]), int(m[2]), int(m[1])))
        for m in NUMERIC_DATE.finditer(text)
    ]
    return sorted(
        (position, (year, month, day))
        for position, (year, month, day) in found
        if year >= 1
        and 1 <= month <= 12
        and 1 <= day <= calendar.monthrange(year, month)[1]
    )


def _purchasing_power_header(text):
    """Return ``(states purchasing power, date it is stated at)`` for one header."""
    phrase = PURCHASING_POWER.search(text[:_HEADER_SENTENCE])
    if not phrase:
        return False, None
    # Later paragraphs may name future effective dates for standards. Only the
    # date preceding the header's purchasing-power phrase describes the unit.
    stated = _dates(text[: phrase.start()])
    return True, stated[-1][1] if stated else None


def _context(basis, period_end, **evidence):
    return {
        "measurement_basis": basis,
        "purchasing_power_date": period_end if basis == "inflation_adjusted" else None,
        "evidence": evidence,
    }


def _excerpt(text, match, margin=80):
    return text[max(0, match.start() - margin) : match.end() + margin]


def _header_context(pages, period_end):
    """Basis stated by the statement headers alone; ``None`` when they are silent.

    A header reading only "Türk Lirası" is silent: IAS 29 reporters use it too.
    """
    headers = [" ".join(page.splitlines()[:12]) for page in pages[:20]]
    normalized = [normalize_text(h) for h in headers]
    expected = (period_end.year, period_end.month, period_end.day)
    presentation = [
        (h, n[n.index("tutarlar") :])
        for h, n in zip(headers, normalized)
        if "tutarlar" in n and ("turk lirasi" in n or re.search(r"\btl\b", n))
    ]
    if not presentation or not any(
        found == expected for text in normalized for _, found in _dates(text)
    ):
        return _context(
            "unknown", period_end, reason="no_matching_period_and_try_presentation_header"
        ), None
    adjusted = [
        (h, stated)
        for h, n in presentation
        for states_power, stated in [_purchasing_power_header(n)]
        if states_power
    ]
    if not adjusted:
        return None, presentation[0][0]
    stated_dates = {stated for _, stated in adjusted if stated}
    if stated_dates and max(stated_dates) != expected:
        return _context(
            "unknown",
            period_end,
            reason="purchasing_power_date_does_not_match_report_period",
        ), None
    return _context(
        "inflation_adjusted", period_end, presentation_header=adjusted[0][0]
    ), None


def _restated_at(notes, period_end):
    """Find the notes stating amounts in the period end's purchasing power."""
    expected = (period_end.year, period_end.month, period_end.day)
    dates = [position for position, found in _dates(notes) if found == expected]
    for phrase in PURCHASING_POWER.finditer(notes):
        if any(0 < phrase.start() - position <= 60 for position in dates):
            return phrase
    return None


def _notes_context(notes, period_end, header, monetary_position):
    """Decide the basis when the statement header names only Turkish lira.

    Quoting the IAS 29 mandate proves nothing: issuers whose own functional
    currency is foreign quote it to explain why they are exempt. They can still
    report a monetary position from lira subsidiaries, so the parent's currency
    is read first.
    """
    foreign = FOREIGN_PARENT.search(notes)
    if foreign:
        return _context(
            "nominal",
            period_end,
            presentation_header=header,
            basis_rule="parent_functional_currency_is_foreign",
            notes_excerpt=_excerpt(notes, foreign),
        )
    restated = _restated_at(notes, period_end)
    if restated:
        return _context(
            "inflation_adjusted",
            period_end,
            presentation_header=header,
            basis_rule="notes_state_period_end_purchasing_power",
            notes_excerpt=_excerpt(notes, restated),
        )
    if monetary_position:
        return _context(
            "inflation_adjusted",
            period_end,
            presentation_header=header,
            basis_rule="net_monetary_position_in_profit_or_loss",
        )
    return _context(
        "nominal",
        period_end,
        presentation_header=header,
        basis_rule="no_restatement_evidence",
    )


def infer_context(pages, period_end, *, monetary_position=False):
    """Infer one document's basis; ``monetary_position`` comes from its KAP tables."""
    context, header = _header_context(pages, period_end)
    if context is not None:
        return context
    return _notes_context(
        normalize_text("\n".join(pages)), period_end, header, monetary_position
    )


def reports_monetary_position(statement_rows):
    """Whether cleaned current-period KAP rows carry a non-zero IAS 29 gain or loss."""
    items = statement_rows["item"].map(lambda item: normalize_text(str(item)).strip())
    values = pd.to_numeric(statement_rows["value"], errors="coerce").fillna(0)
    return bool((items.isin(MONETARY_POSITION_ITEMS) & (values != 0)).any())


def locate_archive(path):
    """Resolve a stored member path to its archive, following a moved download folder.

    Bronze keeps the path used at ingestion. When that folder is gone, the same
    ``<SYMBOL>/<SYMBOL>_<YEAR>.zip`` is looked up under the current one.
    """
    archive = Path(str(path).split(".zip/", 1)[0] + ".zip")
    if archive.exists():
        return archive
    return FINANCIAL_STATEMENTS_DIR / archive.parent.name / archive.name


def read_report_context(path, quarter, period_end, *, monetary_position=False):
    archive = locate_archive(path)
    decided, silent = [], []
    try:
        with zipfile.ZipFile(archive) as zipped:
            members = [
                m
                for m in zipped.namelist()
                if m.lower().endswith(".pdf")
                and f"Dönem{quarter}Ekler/" in unicodedata.normalize("NFC", m)
            ]
            for member in members:
                name = unidecode(member).lower()
                if re.search(r"\b(?:ing|eng|english|ingilizce)\b", name):
                    continue
                data = zipped.read(member)
                pages = pdf_pages(data)
                context, header = _header_context(pages, period_end)
                source = {
                    "source_path": f"{archive}/{member}",
                    "source_sha256": hashlib.sha256(data).hexdigest(),
                }
                if context is None:
                    silent.append((source, header, pages))
                elif context["measurement_basis"] != "unknown":
                    decided.append(context | source)
                else:
                    # Statements and notes can be separate attachments.
                    silent.append((source, None, pages))
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        return _context("unknown", period_end, reason=str(exc))
    if decided:
        return decided[0]
    presented = [(source, header) for source, header, _ in silent if header is not None]
    if not presented:
        return _context(
            "unknown", period_end, reason="missing_or_conflicting_presentation_headers"
        )
    source, header = presented[0]
    notes = normalize_text("\n".join(page for *_, pages in silent for page in pages))
    return _notes_context(notes, period_end, header, monetary_position) | source


def reassess_retained_context(retained, period_end, *, monetary_position=False):
    """Re-read a stored context whose archive is no longer available locally.

    The stored header settles wording that older code did not recognize. Without
    the notes a monetary position cannot be attributed to the parent rather than
    to a lira subsidiary, so that case keeps its basis and is marked for review.
    """
    context = {
        key: retained[key]
        for key in (
            "measurement_basis",
            "purchasing_power_date",
            "source_path",
            "source_sha256",
            "evidence",
        )
    }
    if context["measurement_basis"] != "nominal":
        return context
    text = normalize_text(context["evidence"].get("presentation_header") or "")
    if "tutarlar" in text:
        text = text[text.index("tutarlar") :]
        states_power, stated = _purchasing_power_header(text)
        expected = (period_end.year, period_end.month, period_end.day)
        if states_power and stated in (None, expected):
            return context | {
                "measurement_basis": "inflation_adjusted",
                "purchasing_power_date": period_end,
                "evidence": context["evidence"]
                | {"basis_rule": "retained_presentation_header"},
            }
    if monetary_position:
        context["evidence"] = context["evidence"] | {
            "review": "monetary_position_reported_but_source_archive_unavailable"
        }
    return context


def settle_from_adjacent_filings(filings):
    """Decide review-marked contexts from the company's own neighbouring filings.

    ``filings`` holds ``(period_end, monetary_position, context)`` per filing. The
    open question for a marked filing is whether its monetary position belongs to a
    lira parent or only to lira subsidiaries of a foreign-currency parent. Filings
    within a year that report the same line and state restatement themselves answer
    it. Any nominal one among them, or none at all, leaves the context marked.
    """
    decided = [
        (end, context["measurement_basis"])
        for end, monetary_position, context in filings
        if monetary_position
        and context["measurement_basis"] != "unknown"
        and "review" not in context["evidence"]
        and context["evidence"].get("basis_rule") != ADJACENT_RULE
    ]
    settled = []
    for end, _, context in filings:
        if "review" in context["evidence"]:
            near = {(e, basis) for e, basis in decided if abs((e - end).days) <= _ADJACENT_DAYS}
            if {basis for _, basis in near} == {"inflation_adjusted"}:
                evidence = {k: v for k, v in context["evidence"].items() if k != "review"}
                context = context | {
                    "measurement_basis": "inflation_adjusted",
                    "purchasing_power_date": end,
                    "evidence": evidence
                    | {
                        "basis_rule": ADJACENT_RULE,
                        "adjacent_period_ends": sorted(e.isoformat() for e, _ in near),
                    },
                }
        settled.append(context)
    return settled


def store_context(conn, filing_key, run_id, context):
    conn.execute(
        """INSERT INTO silver.financial_report_context
        (filing_key,processing_run_id,measurement_basis,purchasing_power_date,source_path,source_sha256,evidence)
        VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT DO NOTHING""",
        (
            filing_key,
            run_id,
            context["measurement_basis"],
            context["purchasing_power_date"],
            context.get("source_path"),
            context.get("source_sha256"),
            json.dumps(context["evidence"], default=str),
        ),
    )
