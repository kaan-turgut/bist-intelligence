"""Nominal versus IAS 29 detection, using wording taken from KAP filings."""

import zipfile
from datetime import date

import pandas as pd
import pytest

from bist.financials.services import financial_report_context as report_context
from bist.financials.services import repair_financials
from bist.financials.services.financial_report_context import (
    infer_context,
    read_report_context,
    reassess_retained_context,
    reports_monetary_position,
    settle_from_adjacent_filings,
    store_context,
)

JUNE = date(2024, 6, 30)
PLAIN = "30 Haziran 2024\n(Tutarlar aksi belirtilmedikçe Türk Lirası (“TL”) olarak ifade edilmiştir.)"
# Both IAS 29 reporters and exempt issuers quote this mandate in their notes.
MANDATE = (
    "SPK’nın 28 Aralık 2023 tarih ve 81/1820 sayılı kararı uyarınca ihraççıların TMS 29 hükümlerini "
    "uygulamak suretiyle enflasyon muhasebesi uygulamasına karar verilmiştir. TMS 29, geçerli para birimi "
    "yüksek enflasyonlu bir ekonominin para birimi olan işletmelerin finansal tablolarında uygulanır ve "
    "bu tablolar bilanço tarihindeki satın alma gücünde hazırlanır."
)
BELOW_HEADER = "\n" * 12  # only a page's first lines count as its header


def basis(*pages, monetary_position=False, end=JUNE):
    return infer_context(list(pages), end, monetary_position=monetary_position)["measurement_basis"]


@pytest.mark.parametrize(
    "unit",
    [
        "olarak Türk Lirasının 30 Haziran 2024 tarihindeki alım gücü ile ifade edilmiştir",  # SAHOL
        "olarak TL'nin 30 Haziran 2024 tarihindeki alım gücüyle ifade edilmiştir",  # VESTL
        "olarak 30 Haziran 2024 alım gücü ile gösterilmiştir",  # BASGZ
        "olarak 30 Haziran 2024 tarihindeki satınalma gücü cinsinden ifade edilmiştir",  # AKFGY
        "’nin 30.06.2024 tarihindeki satın alım gücü ile ifade edilmiştir",  # ASGYO
        "30 Haziran 2024 tarihi itibariyle satın alma esasına göre TL olarak ifade edilmiştir",  # KLSER
    ],
)
def test_header_purchasing_power_wordings_are_inflation_adjusted(unit):
    header = f"30 Haziran 2024\n(Tutarlar aksi belirtilmedikçe Türk Lirası (“TL”) {unit}.)"
    context = infer_context([header], JUNE)
    assert context["measurement_basis"] == "inflation_adjusted"
    assert context["purchasing_power_date"] == JUNE


def test_header_wording_stated_at_another_date_is_still_quarantined():
    header = "30 Haziran 2024\n(Tutarlar Türk Lirasının 31 Mart 2024 tarihindeki alım gücü ile ifade edilmiştir.)"
    assert basis(header) == "unknown"


def test_impossible_date_in_a_header_does_not_contradict_the_real_one():
    # EMNIS 2024 Q2 prints "31 Haziran" on its note pages.
    pages = [
        f"(Tutarlar Türk Lirasının {day} Haziran 2024 tarihindeki satınalma gücü cinsinden ifade edilmiştir.)"
        for day in (30, 31)
    ]
    assert basis(*pages) == "inflation_adjusted"


def test_policy_text_about_pre_2005_assets_is_not_a_presentation_header():
    # BURVA and MARBL carry this accounting policy near the top of a note page.
    page = PLAIN + " " + "Haklar ve bilgisayar yazılımları maliyet bedeli üzerinden izlenir. " * 5 + (
        "1 Ocak 2005 tarihinden önce iktisap edilen kalemler için TL’nin 31 Aralık 2004 "
        "tarihindeki satın alım gücüyle ifade edilen maliyetler esas alınır."
    )
    assert basis(page) == "nominal"


def test_plain_header_with_restatement_in_the_notes_is_inflation_adjusted():
    notes = BELOW_HEADER + MANDATE + (
        " Tüm tutarlar TMS 29 uyarınca düzeltilmiş ve nihayetinde Türk Lirası’nın 30 Haziran 2024 "
        "tarihindeki satın alma gücü cinsinden ifade edilmiştir."
    )
    context = infer_context([PLAIN, notes], JUNE)
    assert context["measurement_basis"] == "inflation_adjusted"
    assert context["evidence"]["basis_rule"] == "notes_state_period_end_purchasing_power"
    assert "satin alma gucu" in context["evidence"]["notes_excerpt"]


def test_plain_header_with_a_net_monetary_position_is_inflation_adjusted():
    assert basis(PLAIN, monetary_position=True) == "inflation_adjusted"
    assert basis(PLAIN, monetary_position=False) == "nominal"


def test_quoting_the_mandate_alone_does_not_prove_restatement():
    assert basis(PLAIN, MANDATE) == "nominal"


@pytest.mark.parametrize(
    "currency",
    [
        "Grup, konsolide finansal tablolarını Şirket’in fonksiyonel para birimi olan ABD Doları şeklinde sunmaktadır.",  # THYAO
        "Şirket’in fonksiyonel para biriminin ABD Doları olması sebebiyle TMS 29 kapsamında düzeltme gerekmemektedir.",  # ISDMR
        "Şirket’in fonksiyonel para birimi Avro olup, özet tablolar Türk Lirası kullanılarak sunulmuştur.",  # CLEBI
        "Grup, işlevsel para birimi olarak ABD Doları’nı kullandığı için TMS 29 uygulanmamıştır.",  # PENTA
        "Şirket, fonksiyonel para birimini, alışların ABD Doları bazlı olması nedeniyle, ABD Doları olarak belirlemiştir.",  # ARENA
    ],
)
def test_foreign_currency_parents_stay_nominal_despite_lira_subsidiaries(currency):
    # Their lira subsidiaries put a monetary position in the group accounts.
    context = infer_context([PLAIN, MANDATE + " " + currency], JUNE, monetary_position=True)
    assert context["measurement_basis"] == "nominal"
    assert context["evidence"]["basis_rule"] == "parent_functional_currency_is_foreign"


@pytest.mark.parametrize(
    "currency",
    [
        "Grup’un Hollanda’da faaliyet gösteren bağlı ortaklığının fonksiyonel para birimi Euro’dur.",  # ATATP
        "Grup’un fonksiyonel para birimi ABD Doları olan ortaklıklarının tabloları çevrilmiştir.",  # PETKM
        "Grup’un fonksiyonel para birimi 30 Haziran 2013 tarihine kadar ABD Doları idi.",  # INDES
        "Grup’un, fonksiyonel para birimi ABD Doları olmayan şirketler için riski aşağıdadır.",  # ECILC
    ],
)
def test_foreign_subsidiaries_do_not_make_a_lira_parent_nominal(currency):
    assert basis(PLAIN, currency, monetary_position=True) == "inflation_adjusted"


def test_monetary_position_requires_a_non_zero_matching_item():
    rows = pd.DataFrame(
        {"item": ["hasılat", "net parasal pozisyon kazançları (kayıpları)"], "value": [10.0, -5.0]}
    )
    assert reports_monetary_position(rows)
    assert not reports_monetary_position(rows.assign(value=[10.0, 0.0]))
    assert not reports_monetary_position(rows.head(1))


@pytest.fixture
def archive(tmp_path, monkeypatch):
    """Store the archive only under the current download folder, not its old path."""
    monkeypatch.setattr(report_context, "FINANCIAL_STATEMENTS_DIR", tmp_path / "current")
    monkeypatch.setattr(report_context, "pdf_pages", lambda data: data.decode().split("\f"))

    def store(attachments):
        folder = tmp_path / "current" / "TEST"
        folder.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(folder / "TEST_2024.zip", "w") as zipped:
            for name, text in attachments.items():
                zipped.writestr(f"Dönem2Ekler/{name}", text)
        return tmp_path / "removed" / "TEST" / "TEST_2024.zip" / "TEST_1_2024_2.xls"

    return store


def test_notes_in_a_separate_attachment_are_read_after_the_archive_moved(archive):
    path = archive({
        "(1) Tablolar.pdf": PLAIN,
        "(2) Dipnotlar.pdf": BELOW_HEADER + "Tutarlar Türk Lirası’nın 30 Haziran 2024 tarihindeki satın alma gücü ile sunulmuştur.",
    })
    context = read_report_context(str(path), 2, JUNE)
    assert context["measurement_basis"] == "inflation_adjusted"
    assert context["evidence"]["basis_rule"] == "notes_state_period_end_purchasing_power"
    assert "/current/TEST/TEST_2024.zip/" in context["source_path"]


def test_foreign_currency_notes_in_a_separate_attachment_keep_nominal(archive):
    path = archive({
        "(1) Tablolar.pdf": PLAIN,
        "(2) Dipnotlar.pdf": "Şirket’in geçerli para birimi ABD Doları’dır.",
    })
    context = read_report_context(str(path), 2, JUNE, monetary_position=True)
    assert context["measurement_basis"] == "nominal"


def retained(header, basis="nominal"):
    return {
        "filing_key": 1, "processing_run_id": 1,
        "measurement_basis": basis, "purchasing_power_date": None,
        "source_path": "old.zip/report.pdf", "source_sha256": "abc",
        "evidence": {"presentation_header": header},
    }


def test_retained_header_is_reread_when_the_archive_is_gone():
    header = "(Tutarlar Türk Lirasının 30 Haziran 2024 tarihindeki alım gücü ile ifade edilmiştir.)"
    context = reassess_retained_context(retained(header), JUNE)
    assert context["measurement_basis"] == "inflation_adjusted"
    assert context["purchasing_power_date"] == JUNE
    assert context["source_sha256"] == "abc"


def test_undecidable_retained_context_keeps_its_basis_and_is_marked():
    context = reassess_retained_context(retained(PLAIN), JUNE, monetary_position=True)
    assert context["measurement_basis"] == "nominal"
    assert context["evidence"]["review"]
    assert "review" not in reassess_retained_context(retained(PLAIN), JUNE)["evidence"]


def filing(end, basis, *, monetary_position=True, **evidence):
    power_date = end if basis == "inflation_adjusted" else None
    return end, monetary_position, {
        "measurement_basis": basis, "purchasing_power_date": power_date, "evidence": evidence,
    }


def settled(*neighbours):
    marked = filing(JUNE, "nominal", review="archive_unavailable", presentation_header=PLAIN)
    return settle_from_adjacent_filings([marked, *neighbours])[0]


def test_undecidable_filing_follows_restated_adjacent_filings():
    context = settled(
        filing(date(2024, 3, 31), "inflation_adjusted"),
        filing(date(2024, 9, 30), "inflation_adjusted"),
        # Before IAS 29 applied: nominal, and without a monetary position.
        filing(date(2023, 9, 30), "nominal", monetary_position=False),
    )
    assert context["measurement_basis"] == "inflation_adjusted"
    assert context["purchasing_power_date"] == JUNE
    assert context["evidence"]["adjacent_period_ends"] == ["2024-03-31", "2024-09-30"]
    assert context["evidence"]["presentation_header"] == PLAIN
    assert "review" not in context["evidence"]


@pytest.mark.parametrize(
    "neighbours",
    [
        [],
        # A foreign-currency parent whose lira subsidiaries report the position.
        [filing(date(2024, 3, 31), "nominal")],
        [filing(date(2024, 3, 31), "inflation_adjusted"), filing(date(2024, 9, 30), "nominal")],
        [filing(date(2025, 9, 30), "inflation_adjusted")],  # more than a year away
        [filing(date(2024, 3, 31), "unknown")],
        # An inferred basis must not support further inference.
        [filing(date(2024, 3, 31), "inflation_adjusted", basis_rule=report_context.ADJACENT_RULE)],
    ],
)
def test_undecidable_filing_stays_marked_without_unanimous_adjacent_evidence(neighbours):
    context = settled(*neighbours)
    assert context["measurement_basis"] == "nominal"
    assert context["evidence"]["review"]


def test_repair_keeps_stored_basis_when_the_archive_is_missing(database, monkeypatch, tmp_path):
    monkeypatch.setattr(report_context, "FINANCIAL_STATEMENTS_DIR", tmp_path)
    conn, company, run = database
    headers = {
        2: "(Tutarlar Türk Lirasının 30 Haziran 2024 tarihindeki alım gücü ile ifade edilmiştir.)",
        3: "(Tutarlar Türk Lirası olarak ifade edilmiştir.)",
    }
    for quarter, end in ((2, "30.06.2024"), (3, "30.09.2024")):
        filing = conn.execute(
            """INSERT INTO bronze.statement_filings
            (company_id,fiscal_year,fiscal_quarter,statement_type,source_filename,source_path,source_sha256)
            VALUES (%s,2024,%s,'income_statement','t.xls',%s,%s) RETURNING filing_key""",
            (company, quarter, f"/removed/TEST/TEST_2024.zip/t{quarter}.xls", f"sha{quarter}"),
        ).fetchone()["filing_key"]
        conn.execute(
            """INSERT INTO bronze.statement_rows
            (filing_key,source_row_number,source_row_id,source_date,section,line_item_path,item,raw_value,reporting_unit)
            VALUES (%s,0,'sales:1',%s,'profit or loss','profit or loss > hasılat','hasılat',100,1)""",
            (filing, f"01.01.2024 - {end}"),
        )
        conn.execute(
            "INSERT INTO ops.active_filing_versions VALUES (%s,'income_statement',2024,%s,%s,%s,now())",
            (company, quarter, filing, run),
        )
        store_context(conn, filing, run, retained(headers[quarter]))
    # A later import corrected this row's hierarchy in Silver; Bronze keeps the old path.
    imported = conn.execute(
        """INSERT INTO ops.pipeline_runs(pipeline_name,status)
        VALUES ('financial_statement_ingestion','succeeded') RETURNING run_id"""
    ).fetchone()["run_id"]
    conn.execute(
        """INSERT INTO silver.financial_observations
        (company_id,filing_key,processing_run_id,statement_type,fiscal_year,fiscal_quarter,
         line_item_path,item,amount,source_row_id)
        VALUES (%s,%s,%s,'income_statement',2024,3,'profit or loss > corrected > hasılat','hasılat',100,'sales:1')""",
        (company, filing, imported),
    )
    conn.commit()

    result = repair_financials.repair_financials_postgres(rebuild_gold=False)

    assert result["retained_contexts"] == 2
    assert result["unknown_bases"] == 0
    active = conn.execute(
        """SELECT a.fiscal_quarter,x.measurement_basis FROM ops.active_filing_versions a
        JOIN silver.financial_report_context x USING(filing_key,processing_run_id) ORDER BY 1"""
    ).fetchall()
    assert [r["measurement_basis"] for r in active] == ["inflation_adjusted", "nominal"]
    paths = conn.execute(
        "SELECT line_item_path FROM silver.financial_observations WHERE processing_run_id=%s ORDER BY fiscal_quarter",
        (result["run_id"],),
    ).fetchall()
    assert [r["line_item_path"] for r in paths] == [
        "profit or loss > hasılat", "profit or loss > corrected > hasılat",
    ]
    # The replaced label stays available under its original run.
    assert conn.execute(
        "SELECT COUNT(*) AS n FROM silver.financial_report_context WHERE processing_run_id=%s", (run,)
    ).fetchone()["n"] == 2
