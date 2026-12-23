"""SQL behind the dashboard, taken from the Power BI model's native queries.

Keep these in step with `BIST Dashboard.pbix`: the same query must feed both versions.
Power BI's `Price Quote` query is computed from `PRICE_HISTORY` in `metrics.price_quote`.
"""

STATEMENT_COVERAGE = """
SELECT company_id, fiscal_year, fiscal_quarter,
    lower(trim(statement_type)) AS statement_type,
    count(*) AS observation_count,
    max(created_at) AS last_observed_at,
    fiscal_year::text || 'Q' || fiscal_quarter::text AS period_key
FROM silver.current_financial_observations
GROUP BY company_id, fiscal_year, fiscal_quarter, lower(trim(statement_type))
"""

INVESTOR_SNAPSHOT = """
WITH ratios AS (
    SELECT company_id, fiscal_year, fiscal_quarter,
        max(value_ttm) FILTER (WHERE ratio_code='eps') AS eps_ttm,
        max(value_quarter) FILTER (WHERE ratio_code='operating_margin') AS operating_margin_q,
        max(value_quarter) FILTER (WHERE ratio_code='return_on_equity') AS roe_q,
        max(value_ttm) FILTER (WHERE ratio_code='return_on_equity') AS roe_ttm,
        max(value_ttm) FILTER (WHERE ratio_code='operating_margin') AS operating_margin_ttm,
        max(value_quarter) FILTER (WHERE ratio_code='debt_ratio') AS liabilities_assets,
        max(value_quarter) FILTER (WHERE ratio_code='current_ratio') AS current_ratio,
        max(calculated_at) AS calculated_at
    FROM gold.current_financial_ratios
    GROUP BY company_id, fiscal_year, fiscal_quarter
), sales AS (
    SELECT company_id, fiscal_year, fiscal_quarter,
        sum(value_real) AS real_sales,
        min(inflation_base_year*100+inflation_base_month) AS base_min,
        max(inflation_base_year*100+inflation_base_month) AS base_max
    FROM gold.current_financial_values
    WHERE statement_type='income_statement' AND starts_with(line_item_path, 'profit or loss >')
        AND item='hasılat'
    GROUP BY company_id, fiscal_year, fiscal_quarter
), prices AS (
    SELECT DISTINCT ON (i.company_id) i.company_id, p.price_date, p.close AS close_nominal
    FROM metadata.instruments i
    JOIN metadata.companies c ON c.company_id=i.company_id AND c.symbol=i.symbol
    JOIN silver.daily_prices p ON p.instrument_id=i.instrument_id
    WHERE i.is_primary AND i.currency='TRY' AND i.exchange='BIST'
        AND p.price_date<=CURRENT_DATE AND p.close>0
        AND (i.valid_from IS NULL OR p.price_date>=i.valid_from)
        AND (i.valid_to IS NULL OR p.price_date<=i.valid_to)
    ORDER BY i.company_id, p.price_date DESC, i.instrument_id
)
SELECT r.company_id, r.fiscal_year::text || 'Q' || r.fiscal_quarter::text AS period_key,
    (make_date(r.fiscal_year,r.fiscal_quarter*3,1) + interval '1 month - 1 day')::date AS period_end,
    r.eps_ttm, r.operating_margin_q, r.roe_q, r.roe_ttm, r.operating_margin_ttm, r.liabilities_assets, r.current_ratio,
    CASE WHEN s.real_sales>0 AND prior.real_sales>0 AND s.base_min=s.base_max
        AND prior.base_min=prior.base_max AND s.base_min=prior.base_min
        THEN s.real_sales/prior.real_sales-1 END AS real_sales_yoy,
    p.close_nominal AS price_try, p.price_date,
    CASE WHEN r.eps_ttm>0 THEN p.close_nominal/r.eps_ttm END AS pe_ttm,
    CASE WHEN r.eps_ttm>0 THEN r.eps_ttm/nullif(p.close_nominal,0) END AS earnings_yield,
    r.calculated_at
FROM ratios r
LEFT JOIN sales s USING (company_id,fiscal_year,fiscal_quarter)
LEFT JOIN sales prior ON prior.company_id=r.company_id
    AND prior.fiscal_year=r.fiscal_year-1 AND prior.fiscal_quarter=r.fiscal_quarter
LEFT JOIN prices p ON p.company_id=r.company_id
"""

PIPELINE_HEALTH = """
SELECT r.run_id, r.pipeline_name, r.status, r.started_at, r.finished_at,
    (EXTRACT(EPOCH FROM (r.finished_at - r.started_at)) / 60.0)::double precision AS duration_min,
    left(r.error_text, 160) AS error_text,
    COALESCE(q.warnings, 0)::bigint AS dq_warnings, COALESCE(q.errors, 0)::bigint AS dq_errors
FROM ops.pipeline_runs r
LEFT JOIN (
    SELECT run_id,
        count(*) FILTER (WHERE severity='warning' AND affected_rows>0) AS warnings,
        count(*) FILTER (WHERE severity='error' AND affected_rows>0) AS errors
    FROM ops.data_quality_results GROUP BY run_id
) q USING (run_id)
WHERE r.started_at >= now() - interval '30 days'
"""

VALUATION_SNAPSHOT = """
SELECT company_id, fiscal_year::text || 'Q' || fiscal_quarter::text AS period_key,
    period_end, price_date AS pe_price_date, basic_eps_ttm, estimated_eps_ttm,
    pe_ratio, estimated_pe_ratio, best_available_pe_ratio AS pe_best, pe_quality
FROM gold.current_price_earnings
"""

PRICE_HISTORY = """
WITH px AS (
    SELECT i.company_id, i.instrument_id, p.price_date, p.close, p.volume
    FROM metadata.instruments i
    JOIN metadata.companies c ON c.company_id=i.company_id AND c.symbol=i.symbol
    JOIN silver.daily_prices p ON p.instrument_id=i.instrument_id
    WHERE i.is_primary AND i.currency='TRY' AND i.exchange='BIST'
        AND p.price_date<=CURRENT_DATE AND p.price_date>=CURRENT_DATE-730 AND p.close>0
        AND (i.valid_from IS NULL OR p.price_date>=i.valid_from)
        AND (i.valid_to IS NULL OR p.price_date<=i.valid_to)
)
SELECT px.company_id, px.price_date, px.close, px.volume, g.close_real,
    g.inflation_base_year * 100 + g.inflation_base_month AS real_base_ym
FROM px
LEFT JOIN gold.current_price_series g ON g.instrument_id = px.instrument_id AND g.price_date = px.price_date
"""

REAL_NOMINAL = """
WITH rev AS (
    SELECT company_id, fiscal_year, fiscal_quarter,
        sum(value_quarter) AS nom, sum(value_real) AS real_val, sum(value_usd) AS usd_val,
        min(inflation_base_year * 100 + inflation_base_month) AS base_min,
        max(inflation_base_year * 100 + inflation_base_month) AS base_max
    FROM gold.current_financial_values
    WHERE statement_type = 'income_statement' AND starts_with(line_item_path, 'profit or loss >')
        AND item = 'hasılat'
    GROUP BY company_id, fiscal_year, fiscal_quarter
)
SELECT r.company_id, r.fiscal_year::text || 'Q' || r.fiscal_quarter::text AS period_key,
    r.nom AS revenue_nominal, r.real_val AS revenue_real, r.usd_val AS revenue_usd,
    CASE WHEN r.nom > 0 AND p.nom > 0 THEN r.nom / p.nom - 1 END AS nominal_yoy,
    CASE WHEN r.real_val > 0 AND p.real_val > 0 AND r.base_min = r.base_max
        AND p.base_min = p.base_max AND r.base_min = p.base_min
        THEN r.real_val / p.real_val - 1 END AS real_yoy,
    CASE WHEN r.usd_val > 0 AND p.usd_val > 0 THEN r.usd_val / p.usd_val - 1 END AS usd_yoy
FROM rev r
LEFT JOIN rev p ON p.company_id = r.company_id AND p.fiscal_year = r.fiscal_year - 1
    AND p.fiscal_quarter = r.fiscal_quarter
"""

QUALITY_SNAPSHOT = """
WITH cf AS (
    SELECT company_id, fiscal_year, fiscal_quarter, line_item_path, item,
        COALESCE(value_real, value_quarter) AS v
    FROM gold.current_financial_values
    WHERE statement_type IN ('cash_flow', 'cash_flow_statement', 'statement_of_cash_flows')
), cfo AS (
    SELECT DISTINCT ON (company_id, fiscal_year, fiscal_quarter)
        company_id, fiscal_year, fiscal_quarter, v AS cfo
    FROM cf
    WHERE item ~* 'şletme faaliyetlerinden' AND item ~* '(nakit|akış)' AND v IS NOT NULL
    ORDER BY company_id, fiscal_year, fiscal_quarter, length(line_item_path), length(item)
), capex AS (
    SELECT company_id, fiscal_year, fiscal_quarter, sum(v) AS capex
    FROM cf
    WHERE item ~* 'duran varlık' AND item ~* '(alım|edinim)' AND v < 0
    GROUP BY company_id, fiscal_year, fiscal_quarter
), ni AS (
    SELECT DISTINCT ON (company_id, fiscal_year, fiscal_quarter)
        company_id, fiscal_year, fiscal_quarter, COALESCE(value_real, value_quarter) AS ni
    FROM gold.current_financial_values
    WHERE statement_type IN ('income_statement', 'profit_loss', 'profit_loss_statement')
        AND item ~* 'dönem' AND item ~* '(karı|kârı|zararı)'
        AND item !~* '(ana ortaklık|kontrol gücü|vergi öncesi|sürdürülen|durdurulan|kapsamlı)'
        AND COALESCE(value_real, value_quarter) IS NOT NULL
    ORDER BY company_id, fiscal_year, fiscal_quarter, length(line_item_path), length(item)
), rev AS (
    SELECT company_id, fiscal_year, fiscal_quarter, sum(value_real) AS revenue
    FROM gold.current_financial_values
    WHERE statement_type = 'income_statement' AND starts_with(line_item_path, 'profit or loss >')
        AND item = 'hasılat'
    GROUP BY company_id, fiscal_year, fiscal_quarter
), base AS (
    SELECT c.company_id, c.fiscal_year, c.fiscal_quarter, c.fiscal_year * 4 + c.fiscal_quarter AS idx,
        c.cfo, k.capex, n.ni, r.revenue
    FROM cfo c
    LEFT JOIN capex k USING (company_id, fiscal_year, fiscal_quarter)
    LEFT JOIN ni n USING (company_id, fiscal_year, fiscal_quarter)
    LEFT JOIN rev r USING (company_id, fiscal_year, fiscal_quarter)
), ttm AS (
    SELECT *,
        count(*) OVER w AS n4, sum(cfo) OVER w AS cfo_s, sum(COALESCE(capex, 0)) OVER w AS capex_s,
        count(ni) OVER w AS ni_n, sum(ni) OVER w AS ni_s,
        count(revenue) OVER w AS rev_n, sum(revenue) OVER w AS rev_s
    FROM base
    WINDOW w AS (PARTITION BY company_id ORDER BY idx RANGE BETWEEN 3 PRECEDING AND CURRENT ROW)
)
SELECT company_id, fiscal_year::text || 'Q' || fiscal_quarter::text AS period_key,
    cfo AS cfo_q,
    CASE WHEN n4 = 4 THEN cfo_s END AS cfo_ttm,
    CASE WHEN n4 = 4 THEN capex_s END AS capex_ttm,
    CASE WHEN n4 = 4 THEN cfo_s + capex_s END AS fcf_ttm,
    CASE WHEN n4 = 4 AND ni_n = 4 THEN ni_s END AS ni_ttm,
    CASE WHEN n4 = 4 AND rev_n = 4 THEN rev_s END AS revenue_ttm,
    CASE WHEN n4 = 4 AND ni_n = 4 AND ni_s > 0 THEN cfo_s / ni_s END AS cash_conversion,
    CASE WHEN n4 = 4 AND rev_n = 4 AND rev_s > 0 THEN (cfo_s + capex_s) / rev_s END AS fcf_margin
FROM ttm
"""

ACTIVITY_COVERAGE = """
SELECT d.disclosure_index, d.company_id,
    d.fiscal_year::text || 'Q' || d.fiscal_quarter::text AS period_key,
    (dl.status = 'downloaded')::int AS downloaded,
    (f.disclosure_index IS NOT NULL)::int AS extracted
FROM metadata.activity_report_disclosures d
LEFT JOIN ops.activity_report_downloads dl ON dl.disclosure_index = d.disclosure_index
LEFT JOIN (SELECT DISTINCT disclosure_index FROM gold.current_activity_report_facts) f ON f.disclosure_index = d.disclosure_index
WHERE d.fiscal_year >= 2025 AND d.fiscal_quarter IS NOT NULL AND d.company_id IS NOT NULL
"""

ACTIVITY_METRICS = """
WITH norm AS (
    SELECT m.company_id, m.fiscal_year * 10 + m.fiscal_quarter AS ord,
        m.fiscal_year::text || 'Q' || m.fiscal_quarter::text AS period_key,
        CASE m.metric_name WHEN 'employee_count' THEN 'employees' WHEN 'capacity_utilization' THEN 'utilization'
            WHEN 'net_zero_target_year' THEN 'net_zero_year' END AS metric,
        m.value
    FROM gold.current_activity_report_metrics m
    WHERE m.company_id IS NOT NULL AND m.metric_name IN ('employee_count', 'capacity_utilization', 'net_zero_target_year')
), ok AS (
    SELECT * FROM norm
    WHERE (metric = 'employees' AND value BETWEEN 1 AND 1000000)
       OR (metric = 'utilization' AND value BETWEEN 1 AND 100)
       OR (metric = 'net_zero_year' AND value BETWEEN 2025 AND 2100)
), latest AS (
    SELECT company_id, metric, max(ord) AS ord FROM ok GROUP BY 1, 2
)
SELECT o.company_id, o.metric, max(o.period_key) AS period_key,
    CASE o.metric WHEN 'utilization' THEN avg(o.value) WHEN 'net_zero_year' THEN min(o.value) ELSE max(o.value) END AS value
FROM ok o JOIN latest l ON l.company_id = o.company_id AND l.metric = o.metric AND l.ord = o.ord
GROUP BY o.company_id, o.metric
"""

ACTIVITY_THEMES = """
SELECT f.id AS fact_id, initcap(replace(t.theme, '_', ' ')) AS theme
FROM gold.current_activity_report_facts f
CROSS JOIN LATERAL jsonb_array_elements_text(COALESCE(f.themes, '[]'::jsonb)) AS t(theme)
WHERE f.duplicate_of IS NULL AND f.company_id IS NOT NULL
"""

# Keeps duplicates, flagged: the company page lists every fact, the reports page only unique ones.
ACTIVITY_FACTS = """
SELECT f.id AS fact_id, f.company_id, f.symbol, f.document_id,
    f.fiscal_year::text || 'Q' || f.fiscal_quarter::text AS period_key,
    f.category, f.event_type, f.sentiment, f.magnitude, f.time_relevance,
    COALESCE(f.novelty, 'unclassified') AS novelty,
    CASE WHEN f.quote_in_chunk IS TRUE THEN 'Verified' WHEN f.quote_in_chunk IS FALSE THEN 'Unverified' ELSE 'Not checked' END AS quote_check,
    f.fiscal_year, f.fiscal_quarter, f.duplicate_of IS NOT NULL AS is_duplicate,
    f.page, left(f.info, 700) AS info, left(f.source_quote, 500) AS source_quote
FROM gold.current_activity_report_facts f
WHERE f.company_id IS NOT NULL
"""

ACTIVITY_FILING = """
SELECT d.company_id,
    d.fiscal_year::text || 'Q' || d.fiscal_quarter::text AS period_key,
    count(*) AS filings,
    count(*) FILTER (WHERE dl.status = 'downloaded') AS downloaded,
    count(f.disclosure_index) AS extracted
FROM metadata.activity_report_disclosures d
LEFT JOIN ops.activity_report_downloads dl ON dl.disclosure_index = d.disclosure_index
LEFT JOIN (SELECT DISTINCT disclosure_index FROM gold.current_activity_report_facts) f ON f.disclosure_index = d.disclosure_index
WHERE d.company_id IS NOT NULL AND d.fiscal_year IS NOT NULL AND d.fiscal_quarter IS NOT NULL
GROUP BY d.company_id, d.fiscal_year, d.fiscal_quarter
"""

COMPANY_LISTING = """
WITH px AS (
    SELECT i.company_id, min(p.price_date) AS first_px
    FROM metadata.instruments i
    JOIN silver.daily_prices p ON p.instrument_id = i.instrument_id
    WHERE i.is_primary
    GROUP BY i.company_id
), data_start AS (
    SELECT min(price_date) AS d FROM silver.daily_prices
)
SELECT c.company_id,
    CASE WHEN COALESCE(c.instrument_listing_date, px.first_px) > data_start.d + 10
        THEN COALESCE(c.instrument_listing_date, px.first_px) END AS listing_date
FROM metadata.companies c
LEFT JOIN px ON px.company_id = c.company_id
CROSS JOIN data_start
"""

PROFIT_SNAPSHOT = """
WITH iv AS (
    SELECT company_id, fiscal_year, fiscal_quarter, line_item_path, item,
        COALESCE(value_real, value_quarter) AS v,
        inflation_base_year, inflation_base_month
    FROM gold.current_financial_values
    WHERE statement_type IN ('income_statement', 'profit_loss', 'profit_loss_statement')
), ni AS (
    SELECT DISTINCT ON (company_id, fiscal_year, fiscal_quarter)
        company_id, fiscal_year, fiscal_quarter, v AS ni, inflation_base_year AS by, inflation_base_month AS bm
    FROM iv
    WHERE v IS NOT NULL AND item ~* 'dönem' AND item ~* '(karı|kârı|zararı)'
        AND item !~* '(ana ortaklık|kontrol gücü|vergi öncesi|sürdürülen|durdurulan|kapsamlı|vergi)'
    ORDER BY company_id, fiscal_year, fiscal_quarter,
        (line_item_path = 'profit or loss > dönem karı (zararı)') DESC, length(line_item_path), length(item)
), op AS (
    SELECT company_id, fiscal_year, fiscal_quarter, max(v) AS op
    FROM iv WHERE line_item_path = 'profit or loss > esas faaliyet karı (zararı)'
    GROUP BY 1, 2, 3
), rev AS (
    SELECT company_id, fiscal_year, fiscal_quarter, sum(v) AS rev
    FROM iv WHERE line_item_path = 'profit or loss > hasılat'
    GROUP BY 1, 2, 3
), eq AS (
    SELECT company_id, fiscal_year, fiscal_quarter, max(value_quarter) AS equity
    FROM gold.current_financial_values
    WHERE statement_type = 'balance_sheet' AND item = 'toplam özkaynaklar'
    GROUP BY 1, 2, 3
), base AS (
    SELECT n.company_id, n.fiscal_year, n.fiscal_quarter, n.fiscal_year * 4 + n.fiscal_quarter AS idx,
        n.ni, o.op, r.rev, e.equity, n.by, n.bm
    FROM ni n
    LEFT JOIN op o USING (company_id, fiscal_year, fiscal_quarter)
    LEFT JOIN rev r USING (company_id, fiscal_year, fiscal_quarter)
    LEFT JOIN eq e USING (company_id, fiscal_year, fiscal_quarter)
), w AS (
    SELECT *,
        count(*) OVER t AS n4, sum(ni) OVER t AS ni_s, count(*) FILTER (WHERE ni > 0) OVER t AS pos4,
        count(op) OVER t AS op_n, sum(op) OVER t AS op_s,
        count(rev) OVER t AS rev_n, sum(rev) OVER t AS rev_s
    FROM base
    WINDOW t AS (PARTITION BY company_id ORDER BY idx RANGE BETWEEN 3 PRECEDING AND CURRENT ROW)
)
SELECT w.company_id, w.fiscal_year::text || 'Q' || w.fiscal_quarter::text AS period_key,
    w.ni AS net_profit_q, w.op AS op_profit_q, w.rev AS revenue_q,
    p.ni AS net_profit_q_ly,
    CASE WHEN w.n4 = 4 THEN w.ni_s END AS net_profit_ttm,
    CASE WHEN w.n4 = 4 AND w.op_n = 4 THEN w.op_s END AS op_profit_ttm,
    CASE WHEN w.n4 = 4 AND w.rev_n = 4 THEN w.rev_s END AS revenue_ttm,
    CASE WHEN w.n4 = 4 AND w.rev_n = 4 AND w.rev_s > 0 THEN w.ni_s / w.rev_s END AS net_margin_ttm,
    w.equity, w.pos4 AS profitable_quarters, w.n4 AS quarters_seen,
    CASE WHEN w.by IS NOT NULL THEN w.by::text || '-' || lpad(w.bm::text, 2, '0') END AS price_base
FROM w
LEFT JOIN base p ON p.company_id = w.company_id AND p.idx = w.idx - 4
"""

COMPANIES = """
SELECT company_id, symbol, kap_member_title, financial_type, instrument_listing_date
FROM metadata.companies
"""

COMPANY_SECTORS = "SELECT DISTINCT company_id, sector_name FROM metadata.company_sectors"

COMPANY_INDEXES = "SELECT company_id, index_name FROM metadata.company_indexes"

SHARE_INFO = "SELECT company_id, total_shares, free_float_ratio FROM metadata.share_info"

ACTIVE_FILINGS = """
SELECT DISTINCT company_id, fiscal_year::text || 'Q' || fiscal_quarter::text AS period_key
FROM ops.active_filing_versions
"""

DISCLOSURES = """
SELECT company_id, published_at, subject
FROM metadata.activity_report_disclosures
WHERE company_id IS NOT NULL
"""
