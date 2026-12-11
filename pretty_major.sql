-- 让 majors_json 以格式化（缩进）后的 JSON 字符串展示
SELECT
    school_code,
    school_name,
    group_code,
    plan_cnt,
    admit_cnt,
    min_score,
    min_rank,
    json_pretty(majors_json::JSON) AS majors_json,
    group_note
FROM admission
ORDER BY min_score DESC NULLS LAST
LIMIT 5;
