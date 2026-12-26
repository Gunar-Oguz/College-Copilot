-- Federal additions (data team round 2). The loaders create these tables with
-- source_data.replace_table (drop + recreate on each load, column comments stored in Postgres);
-- this file mirrors their column lists for reference. Regenerate from backend/ with:
--   python federal_schema.py > ../data/federal_schema.sql

-- pseo_earnings (loaded by backend/load_pseo.py)
--   school_id: IPEDS UNITID, joins to schools.id (NULL when the PSEO institution has no IPEDS match)
--   opeid: 8-digit OPEID used by PSEO for the institution
--   institution_name: Institution name in PSEO
--   degree_level: Degree level: Certificate < 1 year, Certificate 1-2 years, Associate's, Certificate 2-4 years, Bachelor's, Post-baccalaureate certificate, Master's, Post-master's certificate, Doctoral - research/scholarship, Doctoral - professional practice
--   field_level: 'all' = all fields of study combined, '2' = 2-digit CIP family, '4' = 4-digit CIP (same format as programs.cip_code, e.g. '52.02')
--   cip_code: CIP code: '00' for all fields, 'NN' for a 2-digit family, 'NN.NN' for 4 digits (joins to programs.cip_code)
--   field_name: Field of study name (CIP 2020 title)
--   y1_cohort: Graduation years of the cohort behind the 1 year figures, e.g. '2016-2018' (most recent cohort with published data)
--   y1_earnings_p25: 25th percentile annual earnings 1 year after graduation, 2023 dollars
--   y1_earnings_median: Median annual earnings 1 year after graduation, 2023 dollars
--   y1_earnings_p75: 75th percentile annual earnings 1 year after graduation, 2023 dollars
--   y1_graduates_employed: Graduates with earnings counted 1 year after graduation (the sample size)
--   y5_cohort: Graduation years of the cohort behind the 5 years figures, e.g. '2016-2018' (most recent cohort with published data)
--   y5_earnings_p25: 25th percentile annual earnings 5 years after graduation, 2023 dollars
--   y5_earnings_median: Median annual earnings 5 years after graduation, 2023 dollars
--   y5_earnings_p75: 75th percentile annual earnings 5 years after graduation, 2023 dollars
--   y5_graduates_employed: Graduates with earnings counted 5 years after graduation (the sample size)
--   y10_cohort: Graduation years of the cohort behind the 10 years figures, e.g. '2016-2018' (most recent cohort with published data)
--   y10_earnings_p25: 25th percentile annual earnings 10 years after graduation, 2023 dollars
--   y10_earnings_median: Median annual earnings 10 years after graduation, 2023 dollars
--   y10_earnings_p75: 75th percentile annual earnings 10 years after graduation, 2023 dollars
--   y10_graduates_employed: Graduates with earnings counted 10 years after graduation (the sample size)
CREATE TABLE IF NOT EXISTS pseo_earnings (
    school_id INTEGER,
    opeid TEXT,
    institution_name TEXT,
    degree_level TEXT,
    field_level TEXT,
    cip_code TEXT,
    field_name TEXT,
    y1_cohort TEXT,
    y1_earnings_p25 INTEGER,
    y1_earnings_median INTEGER,
    y1_earnings_p75 INTEGER,
    y1_graduates_employed INTEGER,
    y5_cohort TEXT,
    y5_earnings_p25 INTEGER,
    y5_earnings_median INTEGER,
    y5_earnings_p75 INTEGER,
    y5_graduates_employed INTEGER,
    y10_cohort TEXT,
    y10_earnings_p25 INTEGER,
    y10_earnings_median INTEGER,
    y10_earnings_p75 INTEGER,
    y10_graduates_employed INTEGER
);

-- heightened_cash_monitoring (loaded by backend/load_fsa_oversight.py)
--   school_id: IPEDS UNITID, joins to schools.id. A school absent from this table was not on the list on as_of_date
--   opeid: 8-digit OPEID on the FSA list
--   fsa_institution_name: Institution name on the FSA list
--   shared_with_main_campus: True for a branch campus: the status belongs to the whole institution (all campuses sharing the 6-digit OPEID)
--   monitoring_level: 'HCM1' (heightened cash monitoring 1), 'HCM2' (stricter: school pays students before drawing federal aid) or 'Reimbursement'
--   reason: FSA's reason, e.g. 'Financial Responsibility', 'Compliance Audit Late or Missing', 'Audit, Severe Findings', 'Administrative Capability', 'Accreditation Issues'
--   institution_type: Control per FSA: 'Public', 'Private Non-Profit', 'Proprietary' (for-profit), or foreign
--   as_of_date: Date the list describes (FSA publishes it quarterly)
CREATE TABLE IF NOT EXISTS heightened_cash_monitoring (
    school_id INTEGER PRIMARY KEY,
    opeid TEXT,
    fsa_institution_name TEXT,
    shared_with_main_campus BOOLEAN,
    monitoring_level TEXT,
    reason TEXT,
    institution_type TEXT,
    as_of_date DATE
);

-- financial_responsibility_scores (loaded by backend/load_fsa_oversight.py)
--   school_id: IPEDS UNITID, joins to schools.id
--   opeid: 8-digit OPEID on the FSA list
--   fsa_institution_name: Institution name on the FSA list
--   shared_with_main_campus: True for a branch campus: the score belongs to the whole institution (all campuses sharing the 6-digit OPEID)
--   institution_type: 'Non Profit' or 'Proprietary' (for-profit); public institutions are not scored
--   composite_score: Most recent composite score (-1.0 to 3.0), award year 2022-23 = fiscal year ending 7/1/2022-6/30/2023. NULL when the school was not in that year's list
--   fiscal_year_end: End of the institution's fiscal year behind composite_score
--   financial_responsibility: From composite_score: 'Financially responsible' (1.5-3.0), 'Zone' (1.0-1.4, responsible with extra oversight), 'Not financially responsible' (below 1.0)
--   composite_score_2021_22: Composite score for fiscal years ending 7/1/2021-6/30/2022
--   composite_score_2020_21: Composite score for fiscal years ending 7/1/2020-6/30/2021
CREATE TABLE IF NOT EXISTS financial_responsibility_scores (
    school_id INTEGER PRIMARY KEY,
    opeid TEXT,
    fsa_institution_name TEXT,
    shared_with_main_campus BOOLEAN,
    institution_type TEXT,
    composite_score NUMERIC,
    fiscal_year_end DATE,
    financial_responsibility TEXT,
    composite_score_2021_22 NUMERIC,
    composite_score_2020_21 NUMERIC
);

-- closed_schools (loaded by backend/load_closed_schools.py)
--   school_id: IPEDS UNITID when the closed location's 8-digit OPEID matches one exactly (joins to schools.id); NULL for most rows
--   opeid: 8-digit OPEID of the closed location (last 2 digits: 00 = main campus, others = additional locations)
--   is_main_campus: True when the OPEID ends in 00 (the institution's main location closed); false for a branch or additional location
--   closed_date: Date FSA records for the closure
--   school_name: School name on the FSA list
--   location_name: Location name on the FSA list
--   address: Street address of the closed location
--   city: City
--   state: Two-letter state (blank for foreign schools)
--   zip: ZIP code
--   country: Country for foreign schools; NULL for U.S. schools
--   still_listed_in_schools: True when school_id is in the latest year of the schools table: FSA lists the location as closed but the school directory (College Scorecard) still lists it, so search, lists and scores should flag or hide it. NULL when the schools table was not loaded
CREATE TABLE IF NOT EXISTS closed_schools (
    school_id INTEGER,
    opeid TEXT,
    is_main_campus BOOLEAN,
    closed_date DATE,
    school_name TEXT,
    location_name TEXT,
    address TEXT,
    city TEXT,
    state TEXT,
    zip TEXT,
    country TEXT,
    still_listed_in_schools BOOLEAN
);
