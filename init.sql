-- 建议先启动：duckdb my_database.duckdb
-- 然后在 DuckDB 中执行以下 SQL

CREATE OR REPLACE TABLE toudang AS
SELECT
    school_code,
    school_name,
    group_code,
    plan_cnt,
    admit_cnt,
    min_score,
    min_rank,
    subject_req,
    catalog_group_plan,
    major_cnt,
    major_plan_sum,
    plan_check,
    majors_json,
    group_note,
    corrected,
    source,
    pdf_page
FROM read_csv(
    './sources/26toudang.csv',
    header = true,
    columns = {
        'school_code': 'INTEGER',
        'school_name': 'VARCHAR',
        'group_code': 'INTEGER',
        'plan_cnt': 'INTEGER',
        'admit_cnt': 'INTEGER',
        'min_score': 'INTEGER',
        'min_rank': 'INTEGER',
        'subject_req': 'VARCHAR',
        'catalog_group_plan': 'INTEGER',
        'major_cnt': 'INTEGER',
        'major_plan_sum': 'INTEGER',
        'plan_check': 'VARCHAR',
        'majors_json': 'VARCHAR',
        'group_note': 'VARCHAR',
        'corrected': 'VARCHAR',
        'source': 'VARCHAR',
        'pdf_page': 'INTEGER'
    },
    quote = '"',
    escape = '"',
    nullstr = '',
    sample_size = -1
);

-- 检查导入行数
SELECT COUNT(*) AS row_count
FROM toudang;

CREATE OR REPLACE VIEW admission AS
SELECT
    school_code,
    school_name,
    group_code,
    plan_cnt,
    admit_cnt,
    min_score,
    min_rank,
    majors_json,
    group_note
FROM toudang;

