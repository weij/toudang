/* 投档指南 · 前端逻辑 */
(function () {
  var D = window.SITE_DATA;
  var schoolByCode = {};
  D.schools.forEach(function (s) { schoolByCode[s.c] = s; });

  var majorsByGroup = {};
  D.majors.forEach(function (m) {
    var k = m.s + "|" + m.g;
    (majorsByGroup[k] = majorsByGroup[k] || []).push(m);
  });
  // 搜索索引：专业名称串 / 专业备注串（小写化，供快速匹配）
  var namesTextByGroup = {}, notesTextByGroup = {};
  D.majors.forEach(function (m) {
    var k = m.s + "|" + m.g;
    namesTextByGroup[k] = (namesTextByGroup[k] || "") + " " + m.n.toLowerCase();
    notesTextByGroup[k] = (notesTextByGroup[k] || "") + " " + (m.note || "").toLowerCase();
  });

  // ---------- 筛选定义 ----------
  var SCHOOL_TAGS = ["985", "211", "双一流", "中外合作"];
  var REVIEW_TAGS = ["电子信息性价比", "强势电气", "211高性价比"];
  var GTAG_MAP = {}; // 组类型标签计数
  D.groups.forEach(function (g) {
    if (g.tags) {
      g.tags.split(/[,，、]/).forEach(function (t) {
        t = t.trim();
        if (t && t !== "-") GTAG_MAP[t] = (GTAG_MAP[t] || 0) + 1;
      });
    }
  });
  var topGtags = Object.keys(GTAG_MAP).sort(function (a, b) { return GTAG_MAP[b] - GTAG_MAP[a]; }).slice(0, 8);
  var PLAIN_GTAG = "普通"; // 「普通（无特殊计划）」筛选项：只看 group_type_tags 为空的组
  function isPlainGroup(g) {
    var t = (g.tags || "").trim();
    if (!t || t === "-") return true;
    // 无任何有效标签（按 GTAG_MAP 同样规则拆分后全为空/"-"）也算普通
    var toks = t.split(/[,，、]/).filter(function (x) { x = x.trim(); return x && x !== "-"; });
    return toks.length === 0;
  }
  var SUBJ_TAGS = ["不限", "化学", "生物学", "思想政治", "地理", "化学和生物学", "化学和地理", "生物学和思想政治"];
  var provSet = {};
  D.schools.forEach(function (s) { if (s.p) provSet[s.p] = 1; });
  var PROVS = Object.keys(provSet).sort(function (a, b) { return b.length - a.length || a.localeCompare(b, "zh"); });

  var state = {
    q: "", school: {}, gtag: {}, subj: {}, prov: {}, rev: {},
    smin: "", smax: "", rmin: "", rmax: "", fmin: "", fmax: "",
    sort: "score-", open: {}, page: 1
  };

  // 从 URL 预填搜索词（行业观察文章文末跳转：index.html?q=关键词#tool）
  try {
    if (typeof location !== "undefined" && location.search) {
      var pre = new URLSearchParams(location.search).get("q");
      if (pre) {
        pre = pre.trim();
        var qEl = document.getElementById("q");
        if (pre && qEl) { qEl.value = pre; state.q = pre; }
      }
    }
  } catch (e) { }

  // ---------- 渲染筛选区 ----------
  function checkbox(container, list, key, labelFn) {
    var box = document.getElementById(container);
    box.innerHTML = "";
    list.forEach(function (v) {
      var lab = document.createElement("label");
      var cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = !!state[key][v];
      cb.setAttribute("data-key", key);
      cb.setAttribute("data-val", v);
      cb.onchange = function () {
        if (cb.checked) state[key][v] = 1; else delete state[key][v];
        render();
      };
      lab.appendChild(cb);
      lab.appendChild(document.createTextNode(" " + (labelFn ? labelFn(v) : v)));
      box.appendChild(lab);
    });
  }

  // 程序化改 state（重置/分组清空）后把复选框视觉同步回 state，
  // 否则勾选标记残留，用户看到的筛选状态与实际过滤结果不一致
  function syncFilters() {
    Array.prototype.forEach.call(
      document.querySelectorAll('.filters input[type=checkbox][data-key]'),
      function (cb) {
        cb.checked = !!state[cb.getAttribute("data-key")][cb.getAttribute("data-val")];
      }
    );
  }

  checkbox("f-school", SCHOOL_TAGS, "school");
  checkbox("f-rev", REVIEW_TAGS, "rev");
  checkbox("f-gtag", [PLAIN_GTAG].concat(topGtags), "gtag", function (v) {
    if (v === PLAIN_GTAG) return "普通（无特殊计划）";
    return v + "(" + GTAG_MAP[v] + ")";
  });
  checkbox("f-subj", SUBJ_TAGS, "subj");
  checkbox("f-prov", PROVS, "prov");

  // 清空 / 重置
  document.querySelectorAll(".clearbtn[data-clear]").forEach(function (el) {
    el.onclick = function () {
      state[el.getAttribute("data-clear")] = {};
      render();
    };
  });
  document.getElementById("reset").onclick = function () {
    state = { q: "", school: {}, gtag: {}, subj: {}, prov: {}, rev: {}, smin: "", smax: "", rmin: "", rmax: "", fmin: "", fmax: "", sort: state.sort, open: {}, page: 1 };
    ["smin", "smax", "rmin", "rmax", "fmin", "fmax"].forEach(function (id) { document.getElementById(id).value = ""; });
    document.getElementById("q").value = "";
    render();
    scrollResults();
  };

  // ---------- 移动端筛选抽屉 ----------
  var filtersEl = document.querySelector(".filters");
  var backdropEl = document.getElementById("backdrop");
  var bodyEl = document.body;
  var drawerHome = null; // 抽屉原位置占位节点，关闭时放回
  // 抽屉打开时把 .filters 移到 body 层级，与 #backdrop 同处根层叠上下文。
  // 只改祖先 z-index 不够：kit 的 .wrap(z-index:1)、动效 transform 等都会在部分手机内核里
  // 把抽屉困在祖先的层叠上下文中，导致遮罩盖住抽屉（看不清、点击落到遮罩上）。
  function openDrawer() {
    var parent = filtersEl.parentNode;
    if (parent && parent.insertBefore && bodyEl && bodyEl.appendChild) {
      if (!drawerHome) drawerHome = document.createComment ? document.createComment("filters-home") : null;
      if (drawerHome) {
        parent.insertBefore(drawerHome, filtersEl);
        bodyEl.appendChild(filtersEl);
      }
    }
    filtersEl.classList.add("drawer-open");
    backdropEl.classList.add("show");
    if (bodyEl && bodyEl.classList) bodyEl.classList.add("has-drawer");
  }
  function closeDrawer() {
    filtersEl.classList.remove("drawer-open");
    backdropEl.classList.remove("show");
    if (bodyEl && bodyEl.classList) bodyEl.classList.remove("has-drawer");
    var home = drawerHome && drawerHome.parentNode;
    if (home && home.insertBefore) home.insertBefore(filtersEl, drawerHome);
  }
  document.getElementById("filterToggle").onclick = openDrawer;
  document.getElementById("drawerClose").onclick = closeDrawer;
  backdropEl.onclick = closeDrawer;

  ["rmin", "rmax", "fmin", "fmax"].forEach(function (id) {
    document.getElementById(id).onchange = function () { state[id] = document.getElementById(id).value.trim(); render(); };
  });
  document.getElementById("sort").onchange = function () { state.sort = this.value; render(); };

  ["smin", "smax", "rmin", "rmax", "fmin", "fmax"].forEach(function (id) {
    document.getElementById(id).onchange = function () { state[id] = document.getElementById(id).value.trim(); render(); };
  });
  document.getElementById("sort").onchange = function () { state.sort = this.value; render(); };

  var searchTimer = null;
  document.getElementById("q").oninput = function () {
    var v = this.value;
    clearTimeout(searchTimer);
    searchTimer = setTimeout(function () { state.q = v.trim(); state.page = 1; render(); }, 200);
  };
  document.getElementById("go").onclick = function () { state.q = document.getElementById("q").value.trim(); state.page = 1; render(); scrollResults(); };

  // 搜索/翻页后把结果表滚到视口顶部（固定导航+表头之下，首行完整可见）
  // 手动计算偏移：部分手机浏览器（如华为）不支持 scroll-margin-top
  function scrollResults() {
    var tw = document.getElementById("tableWrap");
    if (!tw) return;
    var header = document.querySelector("header");
    var navH = header && header.offsetHeight ? header.offsetHeight : 72;
    var th = tw.querySelector("thead");
    var y = tw.getBoundingClientRect().top + window.pageYOffset - navH - (th ? th.offsetHeight : 0);
    try { window.scrollTo({ top: y, behavior: "smooth" }); } catch (e) { window.scrollTo(0, y); }
  }
  document.getElementById("prevPage").onclick = function () { state.page--; render(); scrollResults(); };
  document.getElementById("nextPage").onclick = function () { state.page++; render(); scrollResults(); };

  // ---------- 过滤 ----------
  function num(v) { return v === "" || v == null ? null : Number(v); }
  function inRange(v, lo, hi) {
    if (v == null) return false;
    if (lo != null && v < lo) return false;
    if (hi != null && v > hi) return false;
    return true;
  }

  function filtered() {
    var q = state.q.toLowerCase();
    var schoolSel = Object.keys(state.school);
    var gtagSel = Object.keys(state.gtag);
    var subjSel = Object.keys(state.subj);
    var provSel = Object.keys(state.prov);
    var revSel = Object.keys(state.rev);
    var smin = num(state.smin), smax = num(state.smax);
    var rmin = num(state.rmin), rmax = num(state.rmax);
    var fmin = num(state.fmin), fmax = num(state.fmax);

    var list = D.groups.filter(function (g) {
      var s = schoolByCode[g.s] || {};
      // 搜索：院校名 / 专业名 / 专业组代码；专业备注命中单独标记（组行显示"备注含关键词"）
      var hitSchool = q && (s.n || "").toLowerCase().indexOf(q) >= 0;
      var hitMajor = q && (namesTextByGroup[g.s + "|" + g.g] || "").indexOf(q) >= 0;
      var hitNote = q && (notesTextByGroup[g.s + "|" + g.g] || "").indexOf(q) >= 0;
      var hitCode = q && (g.g.indexOf(q) === 0);
      if (q && !hitSchool && !hitMajor && !hitCode && !hitNote) return false;

      if (schoolSel.length) {
        var nameCn = s.n || "";
        var ok = schoolSel.some(function (t) {
          if (t === "985") return (s.t || []).indexOf("985") >= 0;
          if (t === "211") return (s.t || []).indexOf("211") >= 0;
          if (t === "双一流") return (s.t || []).indexOf("双一流") >= 0;
          if (t === "中外合作") return (s.t || []).indexOf("中外合作") >= 0 || nameCn.indexOf("(中外合作办学)") >= 0 || (g.tags || "").indexOf("中外合作") >= 0;
          return false;
        });
        if (!ok) return false;
      }
      if (gtagSel.length && !gtagSel.some(function (t) {
        if (t === PLAIN_GTAG) return isPlainGroup(g);
        return (g.tags || "").indexOf(t) >= 0;
      })) return false;
      if (revSel.length && !revSel.some(function (t) { return (s.rt || []).indexOf(t) >= 0; })) return false;
      if (subjSel.length && !subjSel.some(function (t) { return g.subj === t; })) return false;
      if (provSel.length && !provSel.some(function (p) { return s.p === p; })) return false;

      if (smin != null || smax != null || rmin != null || rmax != null) {
        if (!inRange(g.score, smin, smax)) return false;
        if (rmin != null || rmax != null) { if (!inRange(g.rank, rmin, rmax)) return false; }
      }
      if (fmin != null || fmax != null) {
        if (!inRange(g.fee, fmin, fmax)) return false;
      }
      return true;
    });

    var sm = /^([a-z]+)([+-]?)$/.exec(state.sort);
    var key = sm ? sm[1] : "score";
    var desc = !(sm && sm[2] === "+");
    list.sort(function (a, b) {
      var x = a[key], y = b[key];
      if (key === "plan") { x = Number(a.plan) || 0; y = Number(b.plan) || 0; }
      if (key === "baoyan") {
        var sa = schoolByCode[a.s], sb = schoolByCode[b.s];
        x = sa && sa.by ? sa.by.p : null;
        y = sb && sb.by ? sb.by.p : null;
      }
      if (typeof x === "string") {
        var cmp = desc ? (y || "").localeCompare(x || "", "zh") : (x || "").localeCompare(y || "", "zh");
        return cmp !== 0 ? cmp : rankCmp(a, b);
      }
      if (x == null && y == null) return rankCmp(a, b);
      if (x == null) return 1;
      if (y == null) return -1;
      var cmp2 = desc ? y - x : x - y;
      return cmp2 !== 0 ? cmp2 : rankCmp(a, b);
    });
    return list;
  }

  // 二级排序：位次，数字小在前（1 = 省排位第 1 名）；无位次的排最后
  function rankCmp(a, b) {
    var x = a.rank, y = b.rank;
    if (x == null && y == null) return 0;
    if (x == null) return 1;
    if (y == null) return -1;
    return x - y;
  }

  // ---------- 渲染表格 ----------
  var rowsEl = document.getElementById("rows");
  function esc(s) { return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }
  function mark(text) {
    var t = esc(text);
    if (state.q) {
      try {
        t = t.replace(new RegExp("(" + state.q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "gi"), "<span class='hl'>$1</span>");
      } catch (e) { }
    }
    return t;
  }
  function schoolBadges(s) {
    var h = "";
    (s.t || []).forEach(function (t) { h += "<span class='badge'>" + t + "</span>"; });
    if (s.by) h += "<span class='badge by'>保研 " + esc(s.by.d) + "</span>";
    (s.rt || []).forEach(function (t) { h += "<span class='badge rec'>🎓" + t + "</span>"; });
    return h;
  }
  function fmtFee(v) { return v == null ? "—" : v.toLocaleString() + "元"; }
  function baoyanBlock(s) {
    if (!s || !s.by) return "";
    var b = s.by;
    return "<div class='by-block'><div class='by-head'><b>保研率</b><span class='badge by'>档位 " + esc(b.d) + "</span></div>" +
      "<div class='by-row'><span>" + esc(b.y) + " · " + esc(b.r) + "</span>" +
      (b.n ? "<span>备注：" + esc(b.n) + "</span>" : "") + "</div>" +
      "<div class='by-src'>定义：推荐免试研究生（推免）指标 ÷ 本届本科毕业生人数 · 数据来源：鲸鱼数据库</div></div>";
  }

  var PER_PAGE = 100;

  function render() {
    syncFilters();
    var list = filtered();
    var pages = Math.max(1, Math.ceil(list.length / PER_PAGE));
    if (state.page > pages) state.page = pages;
    if (state.page < 1) state.page = 1;
    var shown = list.slice((state.page - 1) * PER_PAGE, state.page * PER_PAGE);
    document.getElementById("count").textContent = "共 " + list.length.toLocaleString() + " 个专业组 · 涉及 " +
      (function () { var set = {}; list.forEach(function (g) { set[g.s] = 1; }); return Object.keys(set).length; })() + " 所院校";
    document.getElementById("empty").style.display = list.length ? "none" : "block";
    document.getElementById("tableWrap").style.display = list.length ? "block" : "none";
    var q = state.q;

    var html = [];
    shown.forEach(function (g) {
      var s = schoolByCode[g.s] || { n: g.s, t: [] };
      var key = g.s + "|" + g.g;
      var open = state.open[key];
      // 搜索命中标识：优先专业名称匹配数量，否则标注备注命中
      var hitHtml = "";
      if (q) {
        var ql = q.toLowerCase();
        var ms0 = majorsByGroup[key] || [];
        var nm0 = 0, nt0 = false;
        for (var i0 = 0; i0 < ms0.length; i0++) {
          if (ms0[i0].n.toLowerCase().indexOf(ql) >= 0) nm0++;
          if ((ms0[i0].note || "").toLowerCase().indexOf(ql) >= 0) nt0 = true;
        }
        if (nm0 > 0) hitHtml = "<span class='badge tag'>匹配" + nm0 + "个专业</span>";
        else if (nt0) hitHtml = "<span class='badge warn'>备注含关键词</span>";
      }
      html.push("<tr class='grow' data-k='" + key + "'>" +
        "<td class='sname'>" + mark(s.n) + schoolBadges(s) + (s.p ? " <span class='badge'>" + esc(s.p) + "</span>" : "") + "</td>" +
        "<td>第" + esc(g.g) + "组" + hitHtml +
        (g.tags ? g.tags.split(/[,，、]/).filter(Boolean).map(function (t) { return "<span class='badge tag'>" + esc(t) + "</span>"; }).join("") : "") +
        "</td>" +
        "<td>" + esc(g.subj || "—") + "</td>" +
        "<td>" + esc(g.plan) + (g.check === "组计划≠投档计划" ? " <span class='badge warn'>≠投档</span>" : "") + "</td>" +
        "<td class='score'>" + (g.score == null ? "—" : g.score) + "</td>" +
        "<td>" + (g.rank == null ? "—" : g.rank.toLocaleString()) + "</td>" +
        "<td>" + fmtFee(g.fee) + "</td>" +
        "<td><span class='exp" + (open ? " open" : "") + "'>▶</span></td></tr>");
      if (open) {
        var ms = majorsByGroup[key] || [];
        var rows = ms.map(function (m) {
          var nm = mark(m.n);
          // 非标学制徽章：≠4 年且有值才显示（1年预科/5年临床/8年9年本博连读），4 年为默认值不占位
          var yrBadge = (m.yr && m.yr !== "4年") ? " <span class='badge'>" + esc(m.yr) + "</span>" : "";
          return "<tr><td>" + esc(m.mc) + "</td><td>" + nm + yrBadge + "</td><td>" + esc(m.plan) + "</td><td>" + (m.fee == null ? "—" : m.fee.toLocaleString() + "元") + "</td><td class='note' style='margin:0'>" + mark(m.note || "") + "</td></tr>";
        }).join("");
        var notes = [];
        if (g.note) notes.push(g.note);
        if (g.campus && g.note.indexOf(g.campus.replace("办学地点：", "")) < 0) notes.push(g.campus);
        if (g.lang) notes.push(g.lang);
        if (g.elig) notes.push(g.elig);
        if (g.scoreReq) notes.push(g.scoreReq);
        if (g.dorm) notes.push(g.dorm);
        var revHtml = "";
        if (s.reviews) {
          var parts = [];
          Object.keys(s.reviews).forEach(function (tk) {
            parts.push("<div class='rev-item'><span class='badge rec'>🎓" + esc(tk) + "</span> " + s.reviews[tk] + "</div>");
          });
          if (parts.length) revHtml = "<div class='reviews'><b>小金点评</b>" + parts.join("") + "</div>";
        }
        html.push("<tr class='subrow'><td colspan='8'><div class='majors'>" +
          revHtml +
          baoyanBlock(s) +
          "<table><thead><tr><th>代码</th><th>专业</th><th>计划</th><th>学费</th><th>专业说明</th></tr></thead><tbody>" +
          (rows || "<tr><td colspan='5'>无专业明细</td></tr>") +
          "</tbody></table>" +
          (notes.length ? "<div class='note'>📌 " + esc(notes.join("；")) + "</div>" : "") +
          "<div style='margin-top:6px'><a href='javascript:void(0)' class='detail-link' data-c='" + g.s + "'>查看「" + esc(s.n) + "」院校详情 ›</a></div>" +
          "</div></td></tr>");
      }
    });
    rowsEl.innerHTML = html.join("");

    var pageInfo = document.getElementById("pageInfo");
    if (pageInfo) pageInfo.textContent = "第 " + state.page + " / " + pages + " 页 · 本页 " + shown.length.toLocaleString() + " 个";
    var prevBtn = document.getElementById("prevPage");
    if (prevBtn) prevBtn.disabled = state.page <= 1;
    var nextBtn = document.getElementById("nextPage");
    if (nextBtn) nextBtn.disabled = state.page >= pages;

    Array.prototype.forEach.call(rowsEl.querySelectorAll("tr.grow"), function (tr) {
      tr.onclick = function () {
        var k = tr.getAttribute("data-k");
        state.open[k] = !state.open[k];
        render();
      };
    });
    Array.prototype.forEach.call(rowsEl.querySelectorAll(".detail-link"), function (a) {
      a.onclick = function (ev) {
        ev.stopPropagation();
        openDetail(a.getAttribute("data-c"));
      };
    });
  }

  // ---------- 院校详情弹窗 ----------
  var mask = document.getElementById("mask");
  document.getElementById("mclose").onclick = function () { mask.className = "modal-mask"; };
  mask.onclick = function (e) { if (e.target === mask) mask.className = "modal-mask"; };

  function loadChunk(i) {
    return new Promise(function (res, rej) {
      if (window.SITE_DETAILS && window.SITE_DETAILS[i]) return res();
      var s = document.createElement("script");
      s.src = "details_" + i + ".js";
      s.onload = function () { res(); };
      s.onerror = rej;
      document.head.appendChild(s);
    });
  }

  function openDetail(code) {
    var s = schoolByCode[code] || {};
    var html = "<div class='modal-head'>" +
      (s.logo ? "<img src='" + esc(s.logo) + "' onerror=\"this.style.display='none'\">" : "") +
      "<div><h2>" + esc(s.n || "") + "</h2><div class='meta'>" +
      (s.p ? "所在地：" + esc(s.p) + " · " : "") + esc(s.auth || "主管部门未知") +
      ((s.t || []).length ? "　" + s.t.map(function (t) { return "<span class='badge'>" + t + "</span>"; }).join("") : "") +
      ((s.rt || []).length ? "　" + s.rt.map(function (t) { return "<span class='badge rec'>🎓" + t + "</span>"; }).join("") : "") +
      "<br>" + (s.addr ? "地址：" + esc(s.addr) + "<br>" : "") +
      (s.tel ? "招办电话：" + esc(s.tel) : "") +
      "</div></div></div>";

    var btns = [];
    if (s.chsi) btns.push("<a class='btn primary' target='_blank' rel='noopener' href='" + esc(s.chsi) + "'>阳光高考平台院校详情</a>");
    else btns.push("<a class='btn primary' target='_blank' rel='noopener' href='https://gaokao.chsi.com.cn/sch/'>在阳光高考平台搜索该校</a>");
    if (s.web) btns.push("<a class='btn' target='_blank' rel='noopener' href='" + esc(s.web) + "'>学校官网</a>");
    if (s.zsw) btns.push("<a class='btn' target='_blank' rel='noopener' href='" + esc(s.zsw) + "'>本科招生网</a>");
    if (s.zc) btns.push("<a class='btn' target='_blank' rel='noopener' href='" + esc(s.zc) + "'>招生章程</a>");
    if (s.xk) btns.push("<a class='btn' target='_blank' rel='noopener' href='" + esc(s.xk) + "'>选科要求</a>");
    html += "<div class='modal-actions'>" + btns.join("") + "</div><div class='modal-body' id='mbody'><p style='color:#666'>详情加载中…</p></div>";

    document.getElementById("modal").innerHTML = html;
    mask.className = "modal-mask show";

    var idx = D.detailIndex[code];
    var body = document.getElementById("mbody");
    if (idx == null) {
      body.innerHTML = "<p style='color:#666;padding:10px 0'>暂未收录该校的详细介绍，请点击上方「阳光高考平台」按钮查看官方信息。</p>";
      return;
    }
    loadChunk(idx).then(function () {
      var det = window.SITE_DETAILS[idx][code];
      if (!det) { body.innerHTML = "<p>未找到详情数据。</p>"; return; }
      var h = "";
      Object.keys(det.secs).forEach(function (t) {
        h += "<details" + (t === "学校简介" ? " open" : "") + "><summary>" + esc(t) + "</summary><div class='sec'>" + det.secs[t] + "</div></details>";
      });
      body.innerHTML = h || "<p>暂无章节内容。</p>";
    }).catch(function () {
      body.innerHTML = "<p>详情加载失败，请重试。</p>";
    });
  }

  render();
  if (state.q) scrollResults();

  // 工具区补齐到整屏：让后面的 section 从整屏行开始（结果表高度随数据变化）
  function alignTool() {
    var tool = document.getElementById("tool");
    if (!tool || !tool.getBoundingClientRect) return;
    var vh = window.innerHeight || 800;
    tool.style.minHeight = "0";
    var h = tool.scrollHeight;
    if (h > 0) tool.style.minHeight = Math.ceil(h / vh) * vh + "px";
  }
  if (typeof window.addEventListener === "function") {
    window.addEventListener("resize", alignTool);
  }
  alignTool();

  // 供自动化验证使用（仅当测试脚本显式开启时暴露）
  if (typeof window !== "undefined" && window.__EXPORT_TEST__) {
    window.__TEST__ = {
      filtered: filtered,
      rankCmp: rankCmp,
      getState: function () { return state; },
      setState: function (s) { state = s; }
    };
  }
})();
