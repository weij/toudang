// 排序/筛选自动化验证:node site/test_sort.js
"use strict";
const fs = require("fs");

// ---- mock DOM/window ----
function el() {
  return {
    style: {}, textContent: "", innerHTML: "", className: "", value: "",
    min: "", max: "", dataset: {},
    classList: { add() {}, remove() {}, contains() { return false; } },
    addEventListener() {}, onclick: null, onchange: null,
    appendChild() {}, setAttribute() {}, querySelectorAll() { return []; }
  };
}
const elements = {};
global.window = { __EXPORT_TEST__: true };
global.document = {
  getElementById(id) { return (elements[id] = elements[id] || el()); },
  querySelector() { return el(); },
  querySelectorAll() { return []; },
  createElement() { return el(); },
  createTextNode() { return {}; },
  body: { appendChild() {} }
};

require("./public/data.js");
const D = window.SITE_DATA;
require("./public/app.js");
const T = window.__TEST__;
if (!T) { console.error("FATAL: __TEST__ hook missing"); process.exit(1); }

let pass = 0, fail = 0;
function ok(cond, msg) {
  if (cond) { pass++; }
  else { fail++; console.error("  FAIL:", msg); }
}
function fresh(extra) {
  return Object.assign({ q: "", school: {}, gtag: {}, subj: {}, prov: {}, rev: {},
    smin: "", smax: "", rmin: "", rmax: "", fmin: "", fmax: "", sort: "score-", open: {} }, extra);
}
function run(st) { T.setState(st); return T.filtered(); }

const num = v => (v == null ? null : Number(v));

// ---- T1: 分数 600-630 + 投档线低->高 ----
console.log("T1: score range 600-630 + sort score+");
{
  const list = run(fresh({ smin: "600", smax: "630", sort: "score+" }));
  ok(list.length > 0, "T1 result should not be empty");
  ok(list.every(g => g.score >= 600 && g.score <= 630), "T1 all scores within [600,630]");
  let sorted = true;
  for (let i = 1; i < list.length; i++) {
    if (list[i].score < list[i - 1].score) { sorted = false; break; }
  }
  ok(sorted, "T1 scores ascending, got first few: " + list.slice(0, 5).map(g => g.score).join(","));
  const groupFail = [];
  for (let i = 1; i < list.length; i++) {
    if (list[i].score !== list[i - 1].score) continue;
    const a = list[i - 1].rank, b = list[i].rank;
    if (a != null && b != null && b < a) groupFail.push(`${list[i].s}|${list[i].g}`);
  }
  ok(groupFail.length === 0, "T1 same-score groups ranked ascending " + groupFail.slice(0, 3));
}

// ---- T2: 各排序项独立验证 ----
console.log("T2: each sort option standalone");
const schoolByCode0 = {};
D.schools.forEach(s => { schoolByCode0[s.c] = s; });
const KEYFN = {
  score: g => num(g.score),
  rank: g => num(g.rank),
  plan: g => num(g.plan) || 0,
  fee: g => num(g.fee),
  baoyan: g => { const s = schoolByCode0[g.s]; return s && s.by ? s.by.p : null; }
};
for (const sort of ["score+", "score-", "rank+", "rank-", "plan-", "fee+", "fee-", "baoyan+", "baoyan-"]) {
  const m = /^([a-z]+)([+-]?)$/.exec(sort);
  const key = m[1], asc = m[2] === "+";
  const f = KEYFN[key];
  const list = run(fresh({ sort }));
  ok(list.length > 0, `T2 ${sort} non-empty`);
  // null 必须全部在末尾
  let nullSeen = false, nullOrderOk = true;
  for (const g of list) {
    const v = f(g);
    if (v == null) nullSeen = true;
    else if (nullSeen) { nullOrderOk = false; }
  }
  ok(nullOrderOk, `T2 ${sort} null values last`);
  // 有值部分方向正确;相同值内 rank 升序
  let dirOk = true, rankOk = true, prev = null;
  for (const g of list) {
    const v = f(g);
    if (v == null) continue;
    if (prev && v !== prev.v) {
      if (asc ? v < prev.v : v > prev.v) { dirOk = false; break; }
    }
    if (prev && v === prev.v && prev.rank != null && g.rank != null && g.rank < prev.rank) {
      rankOk = false;
    }
    prev = { v, rank: g.rank };
  }
  ok(dirOk, `T2 ${sort} value direction (${asc ? "asc" : "desc"})`);
  ok(rankOk, `T2 ${sort} secondary rank ascending on ties`);
}

// ---- T3: 复合条件(211 + 实际subj值 + 实际省 + 分数区间)下升序 ----
console.log("T3: composite filters + ascending sorts");
{
  const subjVals = {};
  D.groups.forEach(g => { if (g.subj) subjVals[g.subj] = 1; });
  const subjPick = Object.keys(subjVals).find(s => s.indexOf("物理") >= 0) || Object.keys(subjVals)[0];
  const provs = {};
  D.schools.forEach(s => { if (s.p) provs[s.p] = 1; });
  const provPick = Object.keys(provs).find(p => p.indexOf("广东") >= 0) || Object.keys(provs)[0];
  const schoolByCode = {};
  D.schools.forEach(s => { schoolByCode[s.c] = s; });

  const base = { school: { "211": 1 }, subj: {}, prov: {}, smin: "560", smax: "650", sort: "score+" };
  base.subj[subjPick] = 1;
  base.prov[provPick] = 1;
  const list = run(fresh(base));
  ok(list.length > 0, `T3 composite non-empty (subj=${subjPick}, prov=${provPick})`);
  ok(list.every(g => {
    const s = schoolByCode[g.s] || {};
    return (s.t || []).indexOf("211") >= 0 && g.subj === subjPick && s.p === provPick &&
      g.score >= 560 && g.score <= 650;
  }), "T3 all rows satisfy composite conditions");
  let asc = true;
  for (let i = 1; i < list.length; i++) if (list[i].score < list[i - 1].score) { asc = false; break; }
  ok(asc, "T3 score ascending under composite filters");

  base.sort = "rank+";
  const list2 = run(fresh(base));
  let rankAsc = true;
  for (let i = 1; i < list2.length; i++) {
    const a = list2[i - 1].rank, b = list2[i].rank;
    if (a != null && b != null && b < a) { rankAsc = false; break; }
  }
  ok(rankAsc, "T3 rank ascending under composite filters");
}

// ---- T4: 降序回归 ----
console.log("T4: score- regression");
{
  const list = run(fresh({ sort: "score-" }));
  ok(list.length > 0, "T4 non-empty");
  let desc = true, prev = null;
  for (const g of list) {
    if (g.score == null) continue;
    if (prev != null && g.score > prev) { desc = false; break; }
    prev = g.score;
  }
  ok(desc, "T4 score descending");
}

// ---- T5: 「普通（无特殊计划）」组类型筛选 ----
console.log("T5: plain-group (no special plan) gtag filter");
{
  const schoolByCode5 = {};
  D.schools.forEach(s => { schoolByCode5[s.c] = s; });
  const isPlain = g => {
    const t = (g.tags || "").trim();
    if (!t || t === "-") return true;
    return t.split(/[,，、]/).filter(x => { x = x.trim(); return x && x !== "-"; }).length === 0;
  };
  const zxx = D.groups.find(g => (g.tags || "").indexOf("高校专项计划") >= 0);
  ok(!!zxx, "T5 fixture: a 高校专项计划 group exists in data");
  ok(D.groups.some(isPlain), "T5 fixture: plain groups exist in data");

  // 985 + 普通：专项组被剔除，且结果全部为普通组
  const list985Plain = run(fresh({ school: { "985": 1 }, gtag: { "普通": 1 }, sort: "score-" }));
  ok(list985Plain.length > 0, "T5 985+plain non-empty");
  ok(list985Plain.every(isPlain), "T5 985+plain: every row has empty effective tags");
  if (zxx) {
    const zxxSchool = zxx.s;
    const zxxIs985 = ((schoolByCode5[zxxSchool] || {}).t || []).indexOf("985") >= 0;
    if (zxxIs985) ok(!list985Plain.some(g => g.s === zxx.s && g.g === zxx.g),
      "T5 985+plain excludes the specific 高校专项计划 group");
  }

  // 普通 + 中外合作办学 组合：两类都应出现，其他特殊类型不出现
  const combo = run(fresh({ gtag: { "普通": 1, "中外合作办学": 1 }, sort: "score-" }));
  ok(combo.length > 0, "T5 plain+中外 combo non-empty");
  ok(combo.every(g => isPlain(g) || (g.tags || "").indexOf("中外合作") >= 0),
    "T5 plain+中外: rows are plain or 中外合作 only");
  ok(combo.some(isPlain), "T5 plain+中外 includes plain groups");

  // 只勾高校专项计划：结果全部含该标签（现有包含语义不回归）
  const onlyZxx = run(fresh({ gtag: { "高校专项计划": 1 } }));
  ok(onlyZxx.length > 0, "T5 高校专项计划-only non-empty");
  ok(onlyZxx.every(g => (g.tags || "").indexOf("高校专项计划") >= 0),
    "T5 高校专项计划-only: every row tagged 高校专项计划");
}

// ---- T6: 保研率徽章数据与排序 ----
console.log("T6: baoyan rate data + sort");
{
  const withBy = D.schools.filter(s => s.by);
  ok(withBy.length > 0, "T6 fixture: schools with baoyan data exist");
  ok(withBy.every(s => s.by.y && s.by.d && s.by.r && typeof s.by.p === "number"),
    "T6 every by record has y/p/r/d");
  const list = run(fresh({ sort: "baoyan-" }));
  let prev = null, descOk = true, nullSeen = false, nullOk = true;
  for (const g of list) {
    const s = schoolByCode0[g.s];
    const v = s && s.by ? s.by.p : null;
    if (v == null) { nullSeen = true; continue; }
    if (nullSeen) nullOk = false;
    if (prev != null && v > prev) descOk = false;
    prev = v;
  }
  ok(descOk, "T6 baoyan- descending");
  ok(nullOk, "T6 schools without baoyan data sort last");
}

console.log(`\n${fail === 0 ? "ALL PASS" : "FAILED"}: ${pass} assertions passed, ${fail} failed`);
process.exitCode = fail === 0 ? 0 : 1;
