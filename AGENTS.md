# toudang（广东省投档查询站）

面向广东家长的纯静态投档查询站。无登录、无支付、无后端。

## 目录

- `site/` — 主站源码。`public/` 是部署产物（index.html、app.js、data.js、details_N.js）
- `site/build.py` — 构建脚本：把招生 CSV + 院校详情 Markdown 打包成 `public/data.js` 等静态资源。数据更新只需重跑它
- `sources/` — 数据源 CSV（招生数据、院校、专业组、点评标签）
- `data/chsi_schools/` — 院校详情 Markdown，经 schId 与招生数据映射
- `douyin/` — 抖音口播流水线，**暂时搁置，勿主动修改或投入工作**

## 部署前闸门

每次部署前必跑 `bash site/check.sh`（含 app.js 语法检查、38 项排序/筛选断言、build.py 编译检查）。改了数据需重新生成时用 `bash site/check.sh --build`。部署走 deployment 插件，部署后用浏览器实际过一遍核心交互（搜索、筛选、排序、展开）再交付。

## 关键事实

- `app.js` 顶部有 `__TEST__` 钩子，`site/test_sort.js` 在 Node 下 mock DOM 跑断言，线上代码不含测试路径
- 排序参数编码：字段+方向后缀（如 `score+` 升序、`fee-` 降序），解析必须同时识别两种后缀
- build.py 的输入路径硬编码在文件头（attachments 上传目录与 sources/），替换 CSV 数据时先核对这些路径
- 已知数据缺口：约 10 所特殊院校未收录（缺省市信息已于 2026-12-11 由 schools.csv 全量补齐 897 所）
- 搜索索引分名称/备注两部分，匹配结果用绿/橙徽章区分
