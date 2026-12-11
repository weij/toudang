#!/bin/bash
# 站点质量闸门：每次部署前必跑。用法: bash site/check.sh [--build]
set -uo pipefail
cd "$(dirname "$0")"
fail=0

echo "== 1/3 app.js 语法检查 =="
node --check public/app.js || fail=1

echo "== 2/3 排序/筛选测试 =="
node test_sort.js || fail=1

echo "== 3/3 build.py 语法检查 =="
python3 -m py_compile build.py || fail=1

if [ "${1:-}" = "--build" ]; then
    echo "== 附加: 运行 build.py 重新生成数据 =="
    python3 build.py || fail=1
fi

if [ "$fail" -ne 0 ]; then
    echo "CHECK FAILED"
    exit 1
fi
echo "CHECK PASSED"
