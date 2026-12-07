#!/usr/bin/env python3
"""
v3 讲义脚本化验证器（基础 12 项门禁 + 可选 --config 驱动的仓内上下文对账 / 紧凑逻辑链 / 字数预算 / 禁跳步 4 项强约束）

用法：
  # 1. 基础 12 项检验（兼容既有全册与单章成品）
  python3 checks/validators/validate_v3_lecture.py archive/experiments/pde-ch1-demo.html --browser

  # 2. 启用配置文件中的 constraints 强约束（共 16 项：接入仓内概念图、基线源稿对账、逻辑链拓扑与首屏字数上限）
  python3 checks/validators/validate_v3_lecture.py archive/experiments/pde-ch1-v3-next.html \
      --config pipeline/configs/偏微v3-ch1-next.json \
      --browser --report checks/reports/v3-ch1-next-check.json
"""
import argparse
import functools
import http.server
import json
import os
import re
import socketserver
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from bs4 import BeautifulSoup, NavigableString, Tag

META_BANNED_RE = re.compile(
    r"(STAGE\s*0?\d|L[123]\s*(?:直觉|标准|严谨)|认知负荷|孤立要素|脚手架消退|专长反转|元教学|对比原版|"
    r"\bSweller\b|\bMayer\b|\bLamport\b|\bCatrambone\b|\bRenkl\b|\bScholarPhi\b|"
    r"\bMatuschak\b|Bret\s+Victor|\bReigeluth\b|\bDunlosky\b|\bOzcelik\b|\bKalyuga\b)",
    re.I,
)

# 强约束模式下额外封禁的“提示词八股标签”
CHAIN_CHECKLIST_META_RE = re.compile(
    r"(来龙去脉|核心动机\s*[：:（(]|设计动机\s*[：:（(]|符号过渡\s*[：:（(]|符号搭桥\s*[：:（(]|"
    r"先具体后抽象|先动机后指令|抽象统一到高维|五环逻辑|逻辑链条)"
)

# 推导与解析禁用的跳步套话
SKIP_BANNED_RE = re.compile(
    r"(只需设法使|只需令|显然|易知|易得|易证|不难验证|不难看出|不难得到|读者自证|留作读者|留给读者|同理易得)"
)

# 通用脱敏模式（不硬编码个人明文；本地可通过环境变量 LECTURE_PRIVACY_PATTERNS 追加竖线分隔正则）
_BASE_PRIVACY = r"(/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|C:\\Users\\|\b3[12]\d{8}\b)"
_EXTRA_PRIVACY = os.environ.get("LECTURE_PRIVACY_PATTERNS", "").strip()
PRIVACY_RE = re.compile(f"({_BASE_PRIVACY}|{_EXTRA_PRIVACY})" if _EXTRA_PRIVACY else _BASE_PRIVACY)
RAW_SUB_RE = re.compile(r"[A-Za-zξζηφ]_[A-Za-zξζη0-9]+")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def cjk_count(text: str) -> int:
    return len(CJK_RE.findall(text or ""))


def clean_visible_text(node: Tag) -> str:
    clone = BeautifulSoup(str(node), "html.parser")
    for t in clone.find_all(["script", "style", "annotation"]):
        t.decompose()
    return clone.get_text(" ", strip=True)


def extract_tex(math_el: Tag) -> str:
    ann = math_el.find("annotation", attrs={"encoding": "application/x-tex"})
    return (ann.get_text() if ann else "").strip()


def norm_tex(s: str) -> str:
    s = (s or "").replace(r"\dfrac", r"\frac").replace(r"\tfrac", r"\frac")
    s = s.replace(r"\left", "").replace(r"\right", "")
    s = re.sub(r"\\(?:,|;|!|quad|qquad|\s)+", "", s)
    s = re.sub(r"\s+", "", s)
    return s


def find_root(path: Path) -> Path:
    for p in [path.parent, *path.parent.parents]:
        if (p / "project.json").exists() or (p / "资源").exists():
            return p
    return path.parent


def parse_concept_map(cm_path: Path) -> dict[str, list[dict]]:
    """解析仓内 content/reader-data/concept-maps/*.txt 为按 @group 分组的概念节点表。"""
    groups: dict[str, list[dict]] = {}
    cur_group = None
    for raw_line in cm_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("@"):
            cur_group = line[1:].strip()
            groups.setdefault(cur_group, [])
            continue
        if cur_group and "|" in line:
            parts = [x.strip() for x in line.split("|")]
            name = parts[0]
            anchor_kw = parts[2] if len(parts) >= 3 and parts[2] else name
            groups[cur_group].append({"name": name, "anchor": anchor_kw})
    return groups


def constraint_checks(soup: BeautifulSoup, html_path: Path, cfg: dict, cfg_path: Path) -> list[dict]:
    """由构建配置 JSON 中的 constraints 字段驱动的 4 项强约束门禁（代码库即上下文）。"""
    cons = cfg.get("constraints") or {}
    if not cons:
        return []

    root = find_root(cfg_path)
    main = soup.find("main") or soup
    dom_index = {id(el): idx for idx, el in enumerate(main.descendants) if isinstance(el, Tag)}
    visible_main = clean_visible_text(main)
    extra = []

    def add(name: str, passed: bool, detail):
        extra.append({"name": name, "pass": bool(passed), "detail": detail})

    # -------------------------------------------------------------------------
    # 10. 仓内上下文对齐（概念关系图覆盖 + 基线源稿图/例/题/交互零丢失）
    # -------------------------------------------------------------------------
    ctx_errors = []
    checked_concepts = 0
    if cons.get("concept_map") and cons.get("concept_groups"):
        cm_file = (root / cons["concept_map"]).resolve()
        if not cm_file.exists():
            ctx_errors.append(f"找不到概念关系文件: {cons['concept_map']}")
        else:
            cm_groups = parse_concept_map(cm_file)
            for sec_id, grp_name in cons["concept_groups"].items():
                sec = main.find(id=sec_id)
                if not sec:
                    ctx_errors.append(f"缺少章节容器 #{sec_id}")
                    continue
                sec_txt = clean_visible_text(sec)
                for node in cm_groups.get(grp_name, []):
                    checked_concepts += 1
                    # 匹配概念名、定位词或核心词根（如“弦的横振动方程”兼容“弦横振动方程”）
                    candidates = {node["name"], node["anchor"], node["anchor"].replace("的", "")}
                    for part in re.split(r"[与和及/、\s]+", node["name"]):
                        if len(part) >= 2:
                            candidates.add(part)
                    if not any(c and c in sec_txt for c in candidates):
                        ctx_errors.append(
                            f"#{sec_id} 未覆盖仓内概念图 @{grp_name} 的节点「{node['name']}」（定位词：{node['anchor']}）"
                        )

    baseline_stats = {}
    if cons.get("baseline_source"):
        base_file = (root / cons["baseline_source"]).resolve()
        if not base_file.exists():
            ctx_errors.append(f"找不到基线源稿: {cons['baseline_source']}")
        else:
            bsoup = BeautifulSoup(base_file.read_text(encoding="utf-8"), "html.parser")
            base_imgs = sorted({Path(img.get("src", "")).name for img in bsoup.find_all("img") if img.get("src")})
            cur_imgs = {Path(img.get("src", "")).name for img in main.find_all("img") if img.get("src")}
            miss_imgs = [x for x in base_imgs if x not in cur_imgs]

            base_ex_ids = sorted({el.get("id") for el in bsoup.select(".ex[id], [id^='ex']") if el.get("id") and re.fullmatch(r"ex\d+", el.get("id"))})
            cur_ids = {el.get("id") for el in main.find_all(id=True)}
            miss_ex = [x for x in base_ex_ids if x not in cur_ids]

            base_pr_ids = sorted({el.get("id") for el in bsoup.select(".practice[id]") if el.get("id")})
            miss_pr = [x for x in base_pr_ids if x not in cur_ids]

            base_canvas = sorted({el.get("id") for el in bsoup.find_all("canvas") if el.get("id")})
            miss_cv = [x for x in base_canvas if x not in cur_ids]

            if miss_imgs:
                ctx_errors.append(f"相比基线源稿丢失原图: {miss_imgs}")
            if miss_ex:
                ctx_errors.append(f"相比基线源稿丢失例题 ID: {miss_ex}")
            if miss_pr:
                ctx_errors.append(f"相比基线源稿丢失练习 ID: {miss_pr}")
            if miss_cv:
                ctx_errors.append(f"相比基线源稿丢失交互画布: {miss_cv}")
            baseline_stats = {
                "baseline_images": len(base_imgs),
                "baseline_examples": len(base_ex_ids),
                "baseline_practices": len(base_pr_ids),
                "baseline_canvases": len(base_canvas),
            }

    add(
        "codebase_context_alignment",
        len(ctx_errors) == 0,
        {"concepts_verified": checked_concepts, "baseline": baseline_stats, "errors": ctx_errors},
    )

    # -------------------------------------------------------------------------
    # 11. 紧凑箭头逻辑链门禁（拓扑位置 + 步骤序列 + 单步字数区间 + 必含符号桥）
    # -------------------------------------------------------------------------
    budget = cons.get("budget") or {}
    min_step = budget.get("min_chain_step_cjk", 16)
    max_step = budget.get("max_chain_step_cjk", 85)
    chain_errors = []
    chain_summaries = []

    if budget.get("ban_legacy_logic_box") and len(main.select(".logic-box")) > 0:
        chain_errors.append(f"已启用紧凑 .logic-chain，禁止继续使用冗长的 .logic-box（当前残留 {len(main.select('.logic-box'))} 处）")

    checklist_hits = sorted(set(m.group(0) for m in CHAIN_CHECKLIST_META_RE.finditer(visible_main)))
    if checklist_hits:
        chain_errors.append(f"正文出现提示词填表标签（请自然写出因果，删去标签字样）: {checklist_hits}")

    for spec in cons.get("logic_chains", []):
        cid = spec["id"]
        sec_id = spec["section"]
        sec = main.find(id=sec_id)
        if not sec:
            chain_errors.append(f"逻辑链 {cid} 所在章节 #{sec_id} 不存在")
            continue
        cnode = sec.find(class_="logic-chain", id=cid)
        if not cnode:
            chain_errors.append(f"#{sec_id} 缺少 <div class='logic-chain' id='{cid}'>")
            continue
        if cnode.find_parent(class_="fold") or cnode.find_parent("details"):
            chain_errors.append(f"逻辑链 #{cid} 必须在默认考场速通视图直接可见，不可放入 .fold 或 details")

        if spec.get("before_selector"):
            anchor_el = sec.select_one(spec["before_selector"])
            if anchor_el and dom_index.get(id(cnode), 10**9) > dom_index.get(id(anchor_el), -1):
                chain_errors.append(f"逻辑链 #{cid} 必须排在 #{sec_id} 的 '{spec['before_selector']}' 之前（先搭逻辑链，再给汇总表/步骤卡）")

        step_els = cnode.select(".lc-step")
        actual_steps = [s.get("data-step") for s in step_els]
        expected_steps = spec.get("steps", [])
        if actual_steps != expected_steps:
            chain_errors.append(f"逻辑链 #{cid} 的 .lc-step[data-step] 序列应为 {expected_steps}，实际为 {actual_steps}")

        step_counts = []
        adhd_mode = bool(budget.get("adhd_scannable"))
        max_clause = budget.get("max_lc_clause_cjk", 56)
        if adhd_mode and len(cnode.select(".eq-pill")) < 2:
            chain_errors.append(
                f"逻辑链 #{cid} 中 .eq-pill 公式防断胶囊不足（当前 {len(cnode.select('.eq-pill'))} 处 < 2 处），关键等式须包 <span class='eq-pill'> 防跨行折断"
            )
        for s_el in step_els:
            sname = s_el.get("data-step") or "?"
            tag_el = s_el.find(class_="lc-tag", recursive=False)
            body_el = s_el.find(class_="lc-body", recursive=False)
            if adhd_mode:
                if not tag_el or not body_el:
                    chain_errors.append(
                        f"逻辑链 #{cid} 步骤 '{sname}' 必须采用双栏微块结构：<span class='lc-tag'>3-6字路标</span> + <div class='lc-body'>…</div>"
                    )
                else:
                    tag_len = len(re.sub(r"\s+", "", tag_el.get_text()))
                    if tag_len < 2 or tag_len > 9:
                        chain_errors.append(f"逻辑链 #{cid} 步骤 '{sname}' 的 .lc-tag 过长或为空（'{tag_el.get_text(strip=True)}'，建议 2–7 字）")
                    cjk_strongs = [st for st in body_el.find_all("strong") if cjk_count(st.get_text()) >= 2]
                    if len(cjk_strongs) < 1:
                        chain_errors.append(f"逻辑链 #{cid} 步骤 '{sname}' 缺少 <strong> 骨架锚词（ADHD 扫读需 1–3 个加粗落脚点）")
                    # 检查单分句长度：主行（除去 .lc-sub）与每个 .lc-sub 各自不得超过 max_clause 汉字
                    body_main = BeautifulSoup(str(body_el), "html.parser")
                    for sub in body_main.select(".lc-sub"):
                        sub_c = cjk_count(clean_visible_text(sub))
                        if sub_c > max_clause:
                            chain_errors.append(f"逻辑链 #{cid} 步骤 '{sname}' 的 .lc-sub 单行过长（{sub_c} 字 > {max_clause} 字）")
                        sub.decompose()
                    main_c = cjk_count(clean_visible_text(body_main))
                    if main_c > max_clause:
                        chain_errors.append(
                            f"逻辑链 #{cid} 步骤 '{sname}' 主行堆砌过长（{main_c} 字 > {max_clause} 字），请将后半句拆入 <div class='lc-sub'>"
                        )
            measure_target = body_el if body_el else s_el
            sc = cjk_count(clean_visible_text(measure_target))
            step_counts.append(f"{sname}:{sc}")
            if sc < min_step or sc > max_step:
                chain_errors.append(
                    f"逻辑链 #{cid} 步骤 '{sname}' 正文汉字数为 {sc}，超出区间 [{min_step}, {max_step}]"
                )

        chain_txt = clean_visible_text(cnode)
        chain_tex_norm = norm_tex(" ".join(extract_tex(m) for m in cnode.find_all("math")))
        # 同样兼容无 <math> 的轻量 HTML 上下标公式文本
        chain_combined_norm = chain_tex_norm + " " + re.sub(r"\s+", "", chain_txt)

        for req_t in spec.get("must_contain_text", []):
            if req_t.lower() not in chain_txt.lower():
                chain_errors.append(f"逻辑链 #{cid} 缺少关键概念/桥接词: '{req_t}'")
        for req_x in spec.get("must_contain_tex", []):
            nx = norm_tex(req_x)
            if nx not in chain_combined_norm:
                chain_errors.append(f"逻辑链 #{cid} 缺少关键数学过渡式: '{req_x}'")

        chain_summaries.append({"id": cid, "steps": step_counts})

    add("compact_logic_chains", len(chain_errors) == 0, {"chains": chain_summaries, "errors": chain_errors})

    # -------------------------------------------------------------------------
    # 12. 字数上限与段落精简度门禁（彻底拦截“字太多”）
    # -------------------------------------------------------------------------
    budget_errors = []
    total_cjk = cjk_count(visible_main)

    exam_clone = BeautifulSoup(str(main), "html.parser")
    for t in exam_clone.find_all(["script", "style", "annotation"]):
        t.decompose()
    for hidden in exam_clone.select(".fold, details, .step-gate, .hint, .fb"):
        hidden.decompose()
    default_screen_cjk = cjk_count(exam_clone.get_text(" ", strip=True))

    # 检查默认视图下过长的单个自然段 / 列表项（不含例题、练习、表格、逻辑链）
    max_para = budget.get("max_exam_para_cjk", 135)
    long_paras = []
    for p_el in exam_clone.find_all(["p", "li"]):
        if p_el.find_parent(class_=["ex", "practice", "logic-chain"]) or p_el.find_parent("table"):
            continue
        pc = cjk_count(p_el.get_text(" ", strip=True))
        if pc > max_para:
            long_paras.append(f"{pc}字({p_el.name}): {p_el.get_text(' ', strip=True)[:34]}…")
    if long_paras:
        budget_errors.append(f"默认视图存在超过 {max_para} 汉字的冗长段落/列表项（请精炼或折入 std/deep）: {long_paras[:5]}")

    # 检查 .eg-box 数量与单块字数上限
    eg_boxes = exam_clone.select(".eg-box")
    max_eg_cnt = budget.get("max_eg_boxes", 3)
    max_eg_cjk = budget.get("max_eg_box_cjk", 125)
    if len(eg_boxes) > max_eg_cnt:
        budget_errors.append(f".eg-box 数量过多（{len(eg_boxes)} > {max_eg_cnt}），请合并或删除冗余举例框")
    for idx, eg in enumerate(eg_boxes, 1):
        ec = cjk_count(eg.get_text(" ", strip=True))
        if ec > max_eg_cjk:
            budget_errors.append(f"第 {idx} 个 .eg-box 字数过多（{ec} > {max_eg_cjk}）: {eg.get_text(' ', strip=True)[:28]}…")

    for ex_or_pr in exam_clone.select(".ex, .practice"):
        ex_or_pr.decompose()
    default_theory_cjk = cjk_count(exam_clone.get_text(" ", strip=True))

    max_theory = budget.get("max_default_theory_cjk", 2200)
    max_screen = budget.get("max_default_screen_cjk", 2950)
    max_tot = budget.get("max_total_cjk", 5500)
    if default_theory_cjk > max_theory:
        budget_errors.append(f"默认视图理论字数超标（{default_theory_cjk} > 上限 {max_theory}），请精简措辞")
    if default_screen_cjk > max_screen:
        budget_errors.append(f"默认视图总字数超标（{default_screen_cjk} > 上限 {max_screen}），请精简措辞")
    if total_cjk > max_tot:
        budget_errors.append(f"全章总字数超标（{total_cjk} > 上限 {max_tot}）")

    add(
        "word_budget_and_brevity",
        len(budget_errors) == 0,
        {
            "default_theory_cjk": f"{default_theory_cjk}/{max_theory}",
            "default_screen_cjk": f"{default_screen_cjk}/{max_screen}",
            "total_cjk": f"{total_cjk}/{max_tot}",
            "eg_box_count": len(eg_boxes),
            "errors": budget_errors,
        },
    )

    # -------------------------------------------------------------------------
    # 13. 禁跳步套话与静默符号字典复用度
    # -------------------------------------------------------------------------
    hygiene_errors = []
    for m in SKIP_BANNED_RE.finditer(visible_main):
        s = max(0, m.start() - 10)
        e = min(len(visible_main), m.end() + 14)
        hygiene_errors.append(f"禁用跳步词「{m.group(0)}」: …{visible_main[s:e]}…")

    sym_usages = main.select(".sym[data-s]")
    if len(sym_usages) < 6:
        hygiene_errors.append(f"静默符号提示 .sym[data-s] 复用不足（当前 {len(sym_usages)} 处 < 6 处），应把符号释义下沉至悬停字典以减少正文字数")

    add(
        "no_skip_and_symbol_hygiene",
        len(hygiene_errors) == 0,
        {"sym_tooltip_usages": len(sym_usages), "errors": hygiene_errors[:10]},
    )

    # -------------------------------------------------------------------------
    # 14. 类 ADHD 视觉防串行门禁（全篇含折叠/解析单段字数上限 + 骨架锚词密度）
    # -------------------------------------------------------------------------
    if budget.get("adhd_scannable"):
        adhd_errors = []
        max_any_para = budget.get("max_any_para_cjk", 115)
        anchor_min_para = budget.get("anchor_min_para_cjk", 38)
        max_strong = budget.get("max_strong_cjk", 18)

        overlong_any = []
        unanchored = []
        overbold = []

        for el in main.find_all(["p", "li"]):
            if el.find_parent(["table", "figcaption"]):
                continue
            cls = set(el.get("class") or [])
            if "score-note" in cls:
                continue
            # 若 li 内含子列表，仅取子列表前的本层文本
            probe = BeautifulSoup(str(el), "html.parser")
            for nested in probe.find_all(["ul", "ol"]):
                nested.decompose()
            txt = clean_visible_text(probe)
            pc = cjk_count(txt)
            if pc > max_any_para:
                overlong_any.append(f"{pc}字({el.name}): {txt[:32]}…")
            if pc >= anchor_min_para:
                cjk_strongs = [st for st in probe.find_all("strong") if cjk_count(st.get_text()) >= 2]
                if len(cjk_strongs) == 0:
                    unanchored.append(f"{pc}字无锚词({el.name}): {txt[:32]}…")
                elif len(cjk_strongs) > 5:
                    overbold.append(f"单段锚词过密({len(cjk_strongs)}处): {txt[:28]}…")

        for st in main.find_all("strong"):
            if st.find_parent(["table", "h1", "h2", "h3", "h4"]) or st.find_parent(class_=["score-note", "p-title", "ex-title", "rule-title", "eg-title", "drill-head"]):
                continue
            stc = cjk_count(st.get_text())
            if stc > max_strong:
                overbold.append(f"<strong>过长({stc}字>{max_strong}字): {st.get_text(' ', strip=True)[:26]}…")

        if overlong_any:
            adhd_errors.append(f"全篇（含折叠推导与解析）存在超过 {max_any_para} 字的大段文字墙，须拆分为短段或分点: {overlong_any[:6]}")
        if unanchored:
            adhd_errors.append(f"存在 ≥{anchor_min_para} 字却无任何 <strong> 骨架锚词的灰字段落: {unanchored[:6]}")
        if overbold:
            adhd_errors.append(f"存在整句涂黑或单段加粗过密（锚词应精炼在 2–{max_strong} 字）: {overbold[:6]}")

        add(
            "adhd_scannability",
            len(adhd_errors) == 0,
            {
                "overlong_paragraphs": len(overlong_any),
                "unanchored_paragraphs": len(unanchored),
                "overbold_issues": len(overbold),
                "errors": adhd_errors,
            },
        )

    return extra


def static_checks(html_path: Path, cfg: dict | None = None, cfg_path: Path | None = None) -> dict:
    raw = html_path.read_text(encoding="utf-8")
    soup = BeautifulSoup(raw, "html.parser")
    checks = []

    def add(name: str, passed: bool, detail):
        checks.append({"name": name, "pass": bool(passed), "detail": detail})

    # 1. MathML 与公式洁净度
    maths = soup.find_all("math")
    merrors = soup.find_all("merror")
    text_soup = BeautifulSoup(raw, "html.parser")
    for tag in text_soup.find_all(["script", "style", "annotation"]):
        tag.decompose()
    visible_text = text_soup.get_text(" ", strip=True)
    raw_dollars = re.findall(r"\$", visible_text)
    raw_subs = RAW_SUB_RE.findall(visible_text)
    add(
        "mathml_clean",
        len(maths) > 0 and len(merrors) == 0 and len(raw_dollars) == 0 and len(raw_subs) == 0,
        {
            "math_count": len(maths),
            "merror_count": len(merrors),
            "raw_dollar_count": len(raw_dollars),
            "raw_underscores": raw_subs[:10],
        },
    )

    # 2. mathglue 安全性与覆盖率
    mgs = soup.select("span.mg")
    bad_mgs = [
        mg.get_text(" ", strip=True)[:40]
        for mg in mgs
        if len(mg.find_all("math")) != 1
    ]
    unglued = []
    puncts = set("，。；：、）")
    for m in soup.find_all("math"):
        if m.get("display") == "block":
            continue
        if m.parent and "mg" in (m.parent.get("class") or []):
            continue
        nxt = m.next_sibling
        if isinstance(nxt, NavigableString) and len(nxt) > 0 and nxt[0] in puncts:
            unglued.append(m.get_text("", strip=True)[:20] + nxt[0])
    add(
        "mathglue_safe",
        len(bad_mgs) == 0 and len(unglued) == 0,
        {"mg_count": len(mgs), "bad_multi_math": bad_mgs[:5], "unglued": unglued[:5]},
    )

    # 3. 练习题零剧透与标签规范
    practices = soup.select(".practice")
    bad_practices = []
    spoiler_summaries = []
    bad_answer_label = []
    for s in soup.find_all("summary"):
        t = s.get_text(" ", strip=True)
        if "提示" in t and t != "提示":
            spoiler_summaries.append(t)
        if t == "解答":
            bad_answer_label.append(t)
    for idx, pr in enumerate(practices, 1):
        sums = [s.get_text(" ", strip=True) for s in pr.find_all("summary")]
        if "提示" not in sums or "解析" not in sums:
            bad_practices.append({"index": idx, "id": pr.get("id"), "summaries": sums})
    add(
        "no_spoiler_hints",
        len(spoiler_summaries) == 0 and len(bad_answer_label) == 0 and len(bad_practices) == 0,
        {
            "practice_count": len(practices),
            "spoiler_summaries": spoiler_summaries,
            "bad_answer_labels": bad_answer_label,
            "incomplete_practices": bad_practices,
        },
    )

    # 4. 视觉去噪与反元教学措辞
    kw2_cnt = len(soup.select("mark.kw2"))
    hl_cnt = len(soup.select("mark.hl"))
    cmap_cnt = len(soup.select("#cmap"))
    meta_hits = sorted(set(m.group(0) for m in META_BANNED_RE.finditer(visible_text)))
    add(
        "anti_bloat_and_meta",
        kw2_cnt == 0 and hl_cnt == 0 and cmap_cnt == 0 and len(meta_hits) == 0,
        {
            "mark_kw2": kw2_cnt,
            "mark_hl": hl_cnt,
            "legacy_cmap": cmap_cnt,
            "meta_jargon_hits": meta_hits,
        },
    )

    # 5. 渐进式披露三档与折叠结构
    html_el = soup.find("html")
    default_mode = html_el.get("data-mode") if html_el else None
    mode_btns = [b.get("data-m") for b in soup.select(".mode-seg .mode-btn")]
    folds = soup.select(".fold")
    bad_folds = []
    fold_dist = {"std": 0, "deep": 0}
    for f in folds:
        dm = f.get("data-min")
        if dm not in ("std", "deep"):
            bad_folds.append({"reason": "invalid data-min", "value": dm})
        else:
            fold_dist[dm] += 1
        if not f.find(class_="fold-btn") or not f.find(class_="fold-body"):
            bad_folds.append({"reason": "missing fold-btn or fold-body", "data_min": dm})
    add(
        "progressive_disclosure",
        default_mode == "exam"
        and set(mode_btns) == {"exam", "std", "deep"}
        and len(folds) > 0
        and len(bad_folds) == 0,
        {
            "default_mode": default_mode,
            "mode_buttons": mode_btns,
            "fold_counts": fold_dist,
            "bad_folds": bad_folds,
        },
    )

    # 6. 交互接线完整性（符号字典、快测、例题分步、目录锚点）
    all_ids = {el.get("id") for el in soup.find_all(id=True)}
    sym_node = soup.find("script", id="v3-symbols")
    sym_dict = {}
    sym_parse_err = None
    if sym_node:
        try:
            sym_dict = json.loads(sym_node.string or "{}")
        except Exception as e:
            sym_parse_err = str(e)
    missing_syms = sorted(
        {el.get("data-s") for el in soup.select(".sym[data-s]") if el.get("data-s") not in sym_dict}
    )

    q_groups: dict[str, list[str]] = {}
    missing_fb = []
    for opt in soup.select(".opt[data-q]"):
        q = opt.get("data-q")
        q_groups.setdefault(q, []).append(opt.get("data-ok", "0"))
        if f"{q}-fb" not in all_ids:
            missing_fb.append(f"{q}-fb")
    no_correct_q = [q for q, oks in q_groups.items() if "1" not in oks]

    bad_ex_refs = []
    for btn in soup.select("[data-em], [data-open]"):
        attr = btn.get("data-em") or btn.get("data-open")
        ex_id = attr.split(":")[0]
        if ex_id not in all_ids:
            bad_ex_refs.append(attr)

    missing_hints = [b.get("data-h") for b in soup.select("[data-h]") if b.get("data-h") not in all_ids]
    allow_ext_anchors = bool(((cfg or {}).get("constraints") or {}).get("allow_external_anchors"))
    bad_anchors = (
        []
        if allow_ext_anchors
        else [
            a.get("href")
            for a in soup.select('a[href^="#"]')
            if a.get("href") and a.get("href") != "#" and a.get("href")[1:] not in all_ids
        ]
    )

    add(
        "interactive_wiring",
        sym_parse_err is None
        and len(missing_syms) == 0
        and len(missing_fb) == 0
        and len(no_correct_q) == 0
        and len(bad_ex_refs) == 0
        and len(missing_hints) == 0
        and len(bad_anchors) == 0,
        {
            "symbol_parse_error": sym_parse_err,
            "missing_symbols": missing_syms,
            "missing_feedback_ids": sorted(set(missing_fb)),
            "questions_without_correct_opt": no_correct_q,
            "bad_example_refs": bad_ex_refs,
            "missing_hint_ids": missing_hints,
            "bad_anchors": bad_anchors,
        },
    )

    # 7. 原图与样式安全（无 vh 高度陷阱）
    imgs = [img.get("src") for img in soup.find_all("img") if img.get("src")]
    missing_imgs = []
    for src in imgs:
        if src.startswith(("http://", "https://", "data:")):
            continue
        resolved = (html_path.parent / src).resolve()
        if not resolved.exists() or resolved.stat().st_size == 0:
            missing_imgs.append(src)
    css_text = "\n".join(st.string or "" for st in soup.find_all("style"))
    vh_hits = re.findall(r"\b\d+(?:\.\d+)?(?:d|l|s)?vh\b", css_text)
    add(
        "assets_and_layout",
        len(missing_imgs) == 0 and len(vh_hits) == 0,
        {"image_count": len(imgs), "missing_images": missing_imgs, "vh_units": vh_hits},
    )

    # 8. 内联 JS 语法校验（node --check）
    js_blocks = [
        sc.string or ""
        for sc in soup.find_all("script")
        if (sc.get("type") or "").lower() != "application/json"
    ]
    js_ok = True
    js_err = ""
    if js_blocks:
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
            tf.write("\n;\n".join(js_blocks))
            tf_path = tf.name
        try:
            proc = subprocess.run(["node", "--check", tf_path], capture_output=True, text=True)
            js_ok = proc.returncode == 0
            js_err = proc.stderr.strip()
        finally:
            os.unlink(tf_path)
    add("js_syntax", js_ok, {"script_blocks": len(js_blocks), "stderr": js_err})

    # 9. 隐私脱敏检查
    privacy_hits = sorted(set(m.group(0) for m in PRIVACY_RE.finditer(raw)))
    add("privacy_clean", len(privacy_hits) == 0, {"hits": privacy_hits})

    # 10–13. 可选配置驱动的仓内上下文对账、紧凑逻辑链与字数上限门禁
    if cfg and cfg_path:
        checks.extend(constraint_checks(soup, html_path, cfg, cfg_path))

    return {"checks": checks}


def browser_checks(html_path: Path, cfg: dict | None = None) -> list[dict]:
    from playwright.sync_api import sync_playwright

    root = find_root(html_path)
    rel_url = os.path.relpath(html_path.resolve(), root.resolve()).replace(os.sep, "/")

    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

    handler = functools.partial(QuietHandler, directory=str(root.resolve()))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()

    results = []
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(channel="chrome")
            except Exception:
                browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page_errors = []
            console_errors = []
            failed_urls = []
            page.on("pageerror", lambda e: page_errors.append(str(e)))
            page.on(
                "response",
                lambda resp: failed_urls.append(f"{resp.status} {resp.url}")
                if resp.status >= 400 and "Anthropic" not in resp.url
                else None,
            )
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text)
                if msg.type == "error" and "status of 404" not in msg.text
                else None,
            )

            page.goto(f"http://127.0.0.1:{port}/{rel_url}", wait_until="networkidle")

            mode_stats = {}
            for m in ("exam", "std", "deep"):
                page.click(f'.mode-btn[data-m="{m}"]')
                page.wait_for_timeout(120)
                st = page.evaluate(
                    """() => ({
                        mode: document.documentElement.getAttribute('data-mode'),
                        openFolds: document.querySelectorAll('.fold.open').length,
                        totalFolds: document.querySelectorAll('.fold').length,
                        overflowX: document.documentElement.scrollWidth - window.innerWidth
                    })"""
                )
                mode_stats[m] = st

            # 在 deep 档下检查所有原图加载情况与行内公式父容器排版安全（防止 flex/grid 直接包裹图文混排导致重叠）
            img_status = page.evaluate(
                """() => Array.from(document.querySelectorAll('figure.pic img')).map(img => ({
                    src: img.getAttribute('src'),
                    complete: img.complete,
                    naturalWidth: img.naturalWidth
                }))"""
            )
            broken_imgs = [x for x in img_status if not x["complete"] or x["naturalWidth"] <= 0]

            inline_math_grid_bugs = page.evaluate(
                """() => {
                    const bad = [];
                    for (const m of document.querySelectorAll('main math')) {
                        if (m.getAttribute('display') === 'block') continue;
                        const p = m.parentElement;
                        if (!p || p.classList.contains('eq-display')) continue;
                        const disp = getComputedStyle(p).display;
                        if ((disp === 'grid' || disp === 'inline-grid') && p.childNodes.length > 1) {
                            bad.push(p.className || p.tagName);
                        }
                    }
                    return Array.from(new Set(bad));
                }"""
            )

            # 交互验证：回到 exam 档，测试符号浮窗、随堂快测、分步例题
            page.click('.mode-btn[data-m="exam"]')
            page.wait_for_timeout(80)

            sym_ok = True
            if page.locator(".sym").count() > 0:
                page.locator(".sym").first.click()
                sym_ok = page.locator("#tip.show").count() == 1

            drill_ok = True
            if page.locator(".opt[data-ok='1']").count() > 0:
                q = page.locator(".opt[data-ok='1']").first.get_attribute("data-q")
                page.locator(".opt[data-ok='1']").first.click()
                drill_ok = page.locator(f"#{q}-fb.show").count() == 1

            step_ok = True
            if page.locator(".ex.stepwise .btn-go").count() > 0:
                ex_id = page.locator(".ex.stepwise").first.get_attribute("id")
                page.locator(f"#{ex_id} .step.wait .btn-go").first.click()
                step_ok = page.locator(f"#{ex_id} .step.wait").count() == 1

            anchor_ok = True
            if page.locator("#anchorBtn").count() == 1:
                a0 = page.evaluate("() => document.documentElement.getAttribute('data-anchor')")
                page.click("#anchorBtn")
                a1 = page.evaluate("() => document.documentElement.getAttribute('data-anchor')")
                page.click("#anchorBtn")
                a2 = page.evaluate("() => document.documentElement.getAttribute('data-anchor')")
                page.click("#anchorBtn")
                a3 = page.evaluate("() => document.documentElement.getAttribute('data-anchor')")
                anchor_ok = (a0, a1, a2, a3) == ("tint", "contrast", "plain", "tint")

            spot_ok = True
            if page.locator("#spotBtn").count() == 1:
                page.click("#spotBtn")
                page.wait_for_timeout(220)
                st1 = page.evaluate(
                    """() => {
                        const cur = document.querySelector('.spot-unit.spot-cur');
                        const near = Array.from(document.querySelectorAll('.spot-unit.spot-near'));
                        const far = Array.from(document.querySelectorAll('.spot-unit:not(.spot-cur):not(.spot-near)'));
                        return {
                            on: document.documentElement.getAttribute('data-spot') === '1',
                            hasCur: !!cur,
                            curIdx: cur ? cur.dataset.spotIdx : null,
                            curOpacity: cur ? Number(getComputedStyle(cur).opacity) : 0,
                            nearOk: near.length === 0 || (Number(getComputedStyle(near[0]).opacity) >= 0.44 && Number(getComputedStyle(near[0]).opacity) <= 0.65),
                            dimmed: far.length > 0 && Number(getComputedStyle(far[0]).opacity) < 0.35
                        };
                    }"""
                )
                page.keyboard.press("ArrowDown")
                page.wait_for_timeout(50)
                next_idx = page.evaluate("() => document.querySelector('.spot-unit.spot-cur')?.dataset.spotIdx")
                page.click("#spotExit")
                off_ok = page.evaluate("() => document.documentElement.getAttribute('data-spot') === '0'")
                spot_ok = (
                    st1["on"]
                    and st1["hasCur"]
                    and st1["curOpacity"] >= 0.99
                    and st1["nearOk"]
                    and st1["dimmed"]
                    and next_idx != st1["curIdx"]
                    and off_ok
                )

            has_ipad_shell = page.locator("#tocBtn").count() == 1
            require_ipad = bool(((cfg or {}).get("constraints") or {}).get("budget", {}).get("adhd_scannable"))
            ipad_detail = None
            if has_ipad_shell or require_ipad:
                ipad_engine = "webkit"
                w_browser = None
                try:
                    w_browser = p.webkit.launch()
                    host_browser = w_browser
                except Exception:
                    ipad_engine = "chromium-touch"
                    host_browser = browser

                # 禁用 is_mobile=True 的自动缩页伪装（防止 Chromium 将 innerWidth 放大至 917 掩盖真实竖屏横向溢出）
                ipad_ctx = host_browser.new_context(
                    viewport={"width": 756, "height": 1158},
                    device_scale_factor=2,
                    has_touch=True,
                    user_agent=(
                        "Mozilla/5.0 (iPad; CPU OS 18_2 like Mac OS X) "
                        "AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/143.0.7499.40 Mobile/15E148 Safari/604.1"
                    ),
                )
                ipage = ipad_ctx.new_page()
                ipage.goto(f"http://127.0.0.1:{port}/{rel_url}", wait_until="networkidle")
                ipage.wait_for_timeout(120)

                # 1) iPad mini 8 竖屏 (756 x 1158, Chrome CriOS & Safari WKWebView)：真实 innerWidth=756 零溢出、竖屏组件重排、单行恒高顶栏、抽屉目录、符号联动、画布触控
                portrait_meta = ipage.evaluate(
                    """() => {
                        const pg = document.querySelector('.page').getBoundingClientRect();
                        const topbar = document.querySelector('.topbar');
                        const tbarR = topbar ? topbar.getBoundingClientRect() : { height: 0 };
                        const tb = document.getElementById('tocBtn');
                        const tbr = tb ? tb.getBoundingClientRect() : { width: 0, height: 0 };
                        const ab = document.getElementById('anchorBtn')?.getBoundingClientRect() || { height: 0 };
                        const mb = document.querySelector('.mode-btn')?.getBoundingClientRect() || { height: 0 };
                        const bodyFs = parseFloat(getComputedStyle(document.body).fontSize);
                        const sampleMathParent = document.querySelector('main math')?.parentElement;
                        const texCopySample = (window.v3NodeToTex && sampleMathParent) ? window.v3NodeToTex(sampleMathParent) : '';
                        const bareTables = Array.from(document.querySelectorAll('main table.clean')).filter(
                            t => !t.parentElement || !t.parentElement.classList.contains('tbl-wrap')
                        ).length;
                        return {
                            innerWidth: window.innerWidth,
                            criosDetected: document.documentElement.getAttribute('data-crios') === '1',
                            texCopyOk: texCopySample.includes('$'),
                            overflowExam: document.documentElement.scrollWidth - window.innerWidth,
                            bodyFontPx: Math.round(bodyFs * 10) / 10,
                            topbarHeight: Math.round(tbarR.height),
                            bareTables,
                            leftMargin: Math.round(pg.left),
                            rightMargin: Math.round(window.innerWidth - pg.right),
                            tocBtnVisible: !!tb && getComputedStyle(tb).display !== 'none',
                            minBtnHeight: Math.round(Math.min(tbr.height, ab.height, mb.height))
                        };
                    }"""
                )

                drawer_ok = False
                if portrait_meta["tocBtnVisible"]:
                    ipage.tap("#tocBtn")
                    ipage.wait_for_timeout(260)
                    d_open = ipage.evaluate(
                        """() => {
                            const r = document.querySelector('.toc').getBoundingClientRect();
                            return document.body.classList.contains('toc-open') && r.left >= -2 && r.width >= 200;
                        }"""
                    )
                    if ipage.locator(".toc a[href^='#']").count() > 0:
                        ipage.locator(".toc a[href^='#']").first.tap()
                        ipage.wait_for_timeout(120)
                    d_closed = ipage.evaluate("() => !document.body.classList.contains('toc-open')")
                    drawer_ok = bool(d_open and d_closed)

                typo_ok = False
                if ipage.locator("#typoBtn").count() == 1:
                    lh0 = ipage.evaluate("() => parseFloat(getComputedStyle(document.body).lineHeight)")
                    fs0 = ipage.evaluate("() => parseFloat(getComputedStyle(document.body).fontSize)")
                    ipage.tap("#typoBtn")
                    ipage.wait_for_timeout(80)
                    ipage.tap('[data-crowd-opt="wide"]')
                    ipage.tap('[data-fsize-opt="lg"]')
                    ipage.wait_for_timeout(80)
                    lh1 = ipage.evaluate("() => parseFloat(getComputedStyle(document.body).lineHeight)")
                    fs1 = ipage.evaluate("() => parseFloat(getComputedStyle(document.body).fontSize)")
                    ipage.tap('[data-crowd-opt="normal"]')
                    ipage.tap('[data-fsize-opt="md"]')
                    ipage.tap("main")
                    typo_ok = lh1 > lh0 + 1.5 and fs1 > fs0 + 1.0

                sym_ipad_ok = True
                if ipage.locator(".sym").count() > 0:
                    first_sym = ipage.locator(".sym").first
                    first_sym.scroll_into_view_if_needed()
                    ipage.wait_for_timeout(60)
                    first_sym.tap()
                    ipage.wait_for_timeout(80)
                    sym_ipad_ok = ipage.evaluate(
                        """() => {
                            const t = document.getElementById('tip');
                            const r = t.getBoundingClientRect();
                            const linked = document.querySelectorAll('.sym.sym-linked').length;
                            return t.classList.contains('show') && r.left >= 8 && r.right <= window.innerWidth - 8 && linked >= 1;
                        }"""
                    )
                    ipage.tap("h1")

                # 全展开 deep 档下：扫描全页每一个子元素是否超出 .page 右边界，同时核查竖屏响应式列数（.flow 2列、.fig-grid 1列、.lc-step 1列）
                ipage.tap('.mode-btn[data-m="deep"]')
                ipage.wait_for_timeout(160)
                portrait_deep = ipage.evaluate(
                    """() => {
                        const pr = document.querySelector('.page').getBoundingClientRect();
                        const uncontained = [];
                        for (const el of document.querySelectorAll('main math, main img, main canvas, main .eq-pill')) {
                            if (el.offsetParent === null) continue;
                            if (el.closest('.eq-display, .eq-box, .tbl-wrap')) continue;
                            const r = el.getBoundingClientRect();
                            if (r.right > pr.right + 2) {
                                uncontained.push({
                                    tag: el.tagName,
                                    cls: el.className,
                                    right: Math.round(r.right),
                                    pageRight: Math.round(pr.right),
                                    txt: (el.textContent || '').trim().slice(0, 32)
                                });
                            }
                        }
                        const colCount = sel => {
                            const els = Array.from(document.querySelectorAll(sel)).filter(x => x.offsetParent !== null);
                            if (!els.length) return null;
                            return els.map(x => getComputedStyle(x).gridTemplateColumns.trim().split(/\\s+/).length);
                        };
                        const flowCols = colCount('main .flow');
                        const figCols = colCount('main .fig-grid');
                        const lcCols = colCount('main .lc-step:has(> .lc-tag)');
                        return {
                            overflowDeep: document.documentElement.scrollWidth - window.innerWidth,
                            uncontainedCount: uncontained.length,
                            uncontainedSample: uncontained.slice(0, 5),
                            flowTwoColOk: !flowCols || flowCols.every(n => n === 2),
                            figOneColOk: !figCols || figCols.every(n => n === 1),
                            lcStackedOk: !lcCols || lcCols.every(n => n === 1)
                        };
                    }"""
                )

                # 1b) 缩放纵向防滚动稳定性门禁（全链路真视口压测）：
                #   (a) 顶栏跨章恒高不折行；
                #   (b) Aa 字号/行距缩放阅读锚点位移 <= 3px；
                #   (c) 浏览器页面缩放跨断点（756→605→504→756）与文本缩放（ResizeObserver）保持同一阅读行不跳回节首；
                #   (d) 横竖屏翻转（756×1158 ↔ 1158×756）保持同一阅读行；
                #   (e) 目录点击不残留粘性 #hash；双指捏合根样式零污染
                zoom_stability = ipage.evaluate(
                    """() => {
                        const topbar = document.querySelector('.topbar');
                        const h0 = topbar ? Math.round(topbar.getBoundingClientRect().height) : 0;
                        const maxS = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
                        const midY = Math.min(2400, Math.floor(maxS * 0.45));
                        window.scrollTo(0, midY);
                        if (typeof syncToc === 'function') syncToc();
                        const hMid = topbar ? Math.round(topbar.getBoundingClientRect().height) : 0;

                        const hb = Math.round(topbar ? topbar.getBoundingClientRect().bottom : 52);
                        const pr = document.querySelector('main.page').getBoundingClientRect();
                        const probeTop = () => {
                            if (typeof captureReadingAnchor === 'function') {
                                const a = captureReadingAnchor();
                                if (a && a.kind === 'caret' && typeof getCaretRect === 'function') {
                                    const cr = getCaretRect(a.caret);
                                    if (cr) return { kind: 'caret', caret: a.caret, top: cr.top };
                                }
                                if (a && a.blockEl) return { kind: 'block', el: a.blockEl, top: a.blockEl.getBoundingClientRect().top };
                            }
                            const el = document.elementFromPoint(pr.left + pr.width * 0.35, hb + 18);
                            const blk = el ? (el.closest('h1,h2,h3,p,li,.lc-step,tr,.pitfall,.eq-display,.eq-box,figure,.fig-wrap') || el) : null;
                            return blk ? { kind: 'block', el: blk, top: blk.getBoundingClientRect().top } : null;
                        };
                        const ref = probeTop();
                        const readRefTop = () => {
                            if (!ref) return null;
                            if (ref.kind === 'caret' && typeof getCaretRect === 'function') {
                                const cr = getCaretRect(ref.caret);
                                return cr ? cr.top : null;
                            }
                            return ref.el ? ref.el.getBoundingClientRect().top : null;
                        };
                        let maxAnchorDrift = 0;
                        if (ref) {
                            const t0 = ref.top;
                            document.querySelector('[data-fsize-opt="xl"]')?.click();
                            const tXl = readRefTop();
                            document.querySelector('[data-crowd-opt="wide"]')?.click();
                            const tWide = readRefTop();
                            document.querySelector('[data-crowd-opt="normal"]')?.click();
                            document.querySelector('[data-fsize-opt="md"]')?.click();
                            const tBack = readRefTop();
                            maxAnchorDrift = Math.round(
                                Math.max(Math.abs(tXl - t0), Math.abs(tWide - t0), Math.abs(tBack - t0)) * 10
                            ) / 10;
                        }

                        if (window.visualViewport) {
                            window.visualViewport.dispatchEvent(new Event('resize'));
                        }
                        const scrollBehavior = getComputedStyle(document.documentElement).scrollBehavior;
                        const topbarTransform = topbar ? getComputedStyle(topbar).transform : 'none';
                        const vvBottomVar = document.documentElement.style.getPropertyValue('--vv-bottom');
                        const cv = document.querySelector('main .fig-canvas');
                        const canvasTouchAction = cv ? getComputedStyle(cv).touchAction : 'pan-y pinch-zoom';
                        return {
                            topbarHeightDelta: Math.abs(hMid - h0),
                            maxAnchorDriftPx: maxAnchorDrift,
                            noStickyHashAfterToc: !location.hash,
                            scrollBehaviorAuto: scrollBehavior === 'auto',
                            topbarNoTransform: topbarTransform === 'none',
                            noVvRootMutation: !vvBottomVar,
                            canvasPinchFriendly: canvasTouchAction !== 'none'
                        };
                    }"""
                )

                # 1b-2) 浏览器页面缩放跨断点（756→605→504→756）与横竖屏旋转（756↔1158）真实阅读行零漂移压测
                ipage.evaluate("""() => {
                    const maxS = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
                    window.scrollTo(0, Math.min(9600, Math.floor(maxS * 0.35)));
                }""")
                ipage.wait_for_timeout(120)
                zoom_anchor_probe = """() => {
                    const topbar = document.querySelector('.topbar');
                    const hb = Math.round(topbar ? topbar.getBoundingClientRect().bottom : 52);
                    const pr = document.querySelector('main.page').getBoundingClientRect();
                    const el = document.elementFromPoint(pr.left + pr.width * 0.35, hb + 36);
                    const blk = el ? (el.closest('h1,h2,h3,p,li,.lc-step,tr,.pitfall,.eq-display,.eq-box,figure,.fig-wrap') || el) : null;
                    return {
                        txt: blk ? (blk.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 28) : '',
                        top: blk ? Math.round(blk.getBoundingClientRect().top) : null,
                        hb
                    };
                }"""
                ref_probe = ipage.evaluate(zoom_anchor_probe)
                ipage.set_viewport_size({"width": 605, "height": 926})
                ipage.wait_for_timeout(120)
                z125_probe = ipage.evaluate(zoom_anchor_probe)
                ipage.set_viewport_size({"width": 504, "height": 772})
                ipage.wait_for_timeout(120)
                z150_probe = ipage.evaluate(zoom_anchor_probe)
                ipage.set_viewport_size({"width": 1158, "height": 756})
                ipage.wait_for_timeout(120)
                rot_probe = ipage.evaluate(zoom_anchor_probe)
                ipage.set_viewport_size({"width": 756, "height": 1158})
                ipage.wait_for_timeout(120)
                back_probe = ipage.evaluate(zoom_anchor_probe)
                zoom_stability["pageZoomCrossBreakpointKeptLine"] = bool(
                    ref_probe["txt"]
                    and z125_probe["txt"] == ref_probe["txt"]
                    and z150_probe["txt"] == ref_probe["txt"]
                    and rot_probe["txt"] == ref_probe["txt"]
                    and back_probe["txt"] == ref_probe["txt"]
                )
                zoom_stability["pageZoomReturnDriftPx"] = (
                    abs((back_probe["top"] or 0) - (ref_probe["top"] or 0))
                    if (ref_probe["top"] is not None and back_probe["top"] is not None)
                    else 999
                )
                ipage.evaluate("() => window.scrollTo(0, 0)")

                canvas_touch_ok = True
                if ipage.locator("#charCanvas").count() == 1:
                    cv_loc = ipage.locator("#charCanvas")
                    cv_loc.scroll_into_view_if_needed()
                    ipage.wait_for_timeout(100)
                    cbox = cv_loc.bounding_box()
                    if cbox:
                        ipage.touchscreen.tap(cbox["x"] + cbox["width"] * 0.62, cbox["y"] + cbox["height"] * 0.42)
                        ipage.wait_for_timeout(80)
                        hud_txt = ipage.evaluate("() => document.getElementById('figHud')?.textContent || ''")
                        canvas_touch_ok = "Δ=" in hud_txt

                # 1c) iPad mini 7 竖屏 (744 x 1133) 全展开窄视口核验
                ipage.set_viewport_size({"width": 744, "height": 1133})
                ipage.wait_for_timeout(120)
                portrait_744_overflow = ipage.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")

                # 2) iPad mini 8 横屏 (1158 x 756)：全幅对称利用屏幕宽度（左右仅留 ~14px 窄框，消除右侧空间浪费）+ 大字号免缩放直读
                ipage.set_viewport_size({"width": 1158, "height": 756})
                ipage.wait_for_timeout(140)
                landscape_meta = ipage.evaluate(
                    """() => {
                        const pr = document.querySelector('.page').getBoundingClientRect();
                        const bodyFs = parseFloat(getComputedStyle(document.body).fontSize);
                        const rb = document.querySelector('.rule-box');
                        const rbFs = rb ? parseFloat(getComputedStyle(rb).fontSize) : bodyFs;
                        const tbl = document.querySelector('table.clean');
                        const tblFs = tbl ? parseFloat(getComputedStyle(tbl).fontSize) : bodyFs * 0.83;
                        return {
                            innerWidth: window.innerWidth,
                            overflow: document.documentElement.scrollWidth - window.innerWidth,
                            pageLeft: Math.round(pr.left),
                            pageRightMargin: Math.round(window.innerWidth - pr.right),
                            pageWidth: Math.round(pr.width),
                            widthUtilizationPct: Math.round((pr.width / window.innerWidth) * 1000) / 10,
                            bodyFontPx: Math.round(bodyFs * 10) / 10,
                            ruleBoxFontPx: Math.round(rbFs * 10) / 10,
                            tableFontPx: Math.round(tblFs * 10) / 10
                        };
                    }"""
                )

                # 3) iPad mini 8 Split View 分屏 (507 x 1158)：真实 innerWidth=507 全展开下依然零横向溢出
                ipage.set_viewport_size({"width": 507, "height": 1158})
                ipage.wait_for_timeout(140)
                split_overflow = ipage.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")

                ipad_ctx.close()
                if w_browser:
                    w_browser.close()

                # 4) 外接妙控键盘 / Apple Pencil 精细指针竖屏 (756 x 1158, pointer: fine) 字号不退化核验
                page.set_viewport_size({"width": 756, "height": 1158})
                page.wait_for_timeout(80)
                fine_portrait_fs = page.evaluate("() => Math.round(parseFloat(getComputedStyle(document.body).fontSize) * 10) / 10")
                page.set_viewport_size({"width": 1280, "height": 900})

                zoom_ok = (
                    zoom_stability["topbarHeightDelta"] <= 1
                    and zoom_stability["maxAnchorDriftPx"] <= 3.0
                    and zoom_stability["noStickyHashAfterToc"]
                    and zoom_stability["pageZoomCrossBreakpointKeptLine"]
                    and zoom_stability["pageZoomReturnDriftPx"] <= 4
                    and zoom_stability["scrollBehaviorAuto"]
                    and zoom_stability["topbarNoTransform"]
                    and zoom_stability["noVvRootMutation"]
                    and zoom_stability["canvasPinchFriendly"]
                )

                ipad_pass = (
                    portrait_meta["innerWidth"] == 756
                    and portrait_meta["criosDetected"]
                    and portrait_meta["texCopyOk"]
                    and portrait_meta["overflowExam"] <= 1
                    and portrait_meta["bodyFontPx"] >= 21.5
                    and portrait_meta["topbarHeight"] <= 58
                    and portrait_meta["bareTables"] == 0
                    and portrait_deep["overflowDeep"] <= 1
                    and portrait_deep["uncontainedCount"] == 0
                    and portrait_deep["flowTwoColOk"]
                    and portrait_deep["figOneColOk"]
                    and portrait_deep["lcStackedOk"]
                    and portrait_744_overflow <= 1
                    and fine_portrait_fs >= 21.5
                    and 8 <= portrait_meta["leftMargin"] <= 22
                    and 8 <= portrait_meta["rightMargin"] <= 22
                    and portrait_meta["minBtnHeight"] >= 34
                    and drawer_ok
                    and typo_ok
                    and sym_ipad_ok
                    and canvas_touch_ok
                    and zoom_ok
                    and landscape_meta["innerWidth"] == 1158
                    and landscape_meta["overflow"] <= 1
                    and 10 <= landscape_meta["pageLeft"] <= 22
                    and 10 <= landscape_meta["pageRightMargin"] <= 22
                    and landscape_meta["pageWidth"] >= 1110
                    and landscape_meta["bodyFontPx"] >= 22.0
                    and landscape_meta["ruleBoxFontPx"] >= 21.0
                    and landscape_meta["tableFontPx"] >= 18.0
                    and split_overflow <= 1
                )
                ipad_detail = {
                    "engine": ipad_engine,
                    "portrait_756x1158": {
                        **portrait_meta,
                        **portrait_deep,
                        "portrait_744_overflow": portrait_744_overflow,
                        "fine_pointer_portrait_font_px": fine_portrait_fs,
                        "toc_drawer": drawer_ok,
                        "typo_panel": typo_ok,
                        "sym_linked_and_clamped": sym_ipad_ok,
                        "canvas_touch": canvas_touch_ok,
                    },
                    "zoom_scroll_stability": zoom_stability,
                    "landscape_1158x756": landscape_meta,
                    "split_view_507x1158_overflow": split_overflow,
                }

            browser.close()

        monotonic = (
            mode_stats["exam"]["openFolds"] == 0
            and mode_stats["exam"]["openFolds"] <= mode_stats["std"]["openFolds"] <= mode_stats["deep"]["openFolds"]
            and mode_stats["deep"]["openFolds"] == mode_stats["deep"]["totalFolds"]
        )
        no_overflow = all(mode_stats[m]["overflowX"] <= 1 for m in ("exam", "std", "deep"))

        results.append(
            {
                "name": "browser_runtime",
                "pass": len(page_errors) == 0 and len(console_errors) == 0 and len(failed_urls) == 0 and len(broken_imgs) == 0,
                "detail": {
                    "page_errors": page_errors,
                    "console_errors": console_errors,
                    "failed_urls": failed_urls,
                    "broken_images": broken_imgs,
                    "images_checked": len(img_status),
                },
            }
        )
        results.append(
            {
                "name": "browser_modes_and_layout",
                "pass": monotonic and no_overflow and len(inline_math_grid_bugs) == 0,
                "detail": {
                    "monotonic_folds": monotonic,
                    "no_overflow": no_overflow,
                    "inline_math_grid_bugs": inline_math_grid_bugs,
                    "modes": mode_stats,
                },
            }
        )
        results.append(
            {
                "name": "browser_interactions",
                "pass": sym_ok and drill_ok and step_ok and anchor_ok and spot_ok,
                "detail": {
                    "symbol_tooltip": sym_ok,
                    "drill_feedback": drill_ok,
                    "stepwise_example": step_ok,
                    "anchor_contrast_cycle": anchor_ok,
                    "spotlight_pacer": spot_ok,
                },
            }
        )
        if ipad_detail is not None:
            results.append(
                {
                    "name": "ipad_mini_safari",
                    "pass": ipad_pass,
                    "detail": ipad_detail,
                }
            )
    finally:
        httpd.shutdown()
        httpd.server_close()

    return results


def main():
    ap = argparse.ArgumentParser(description="v3 讲义自动化验证器")
    ap.add_argument("files", nargs="+", help="待检 HTML 成品路径")
    ap.add_argument("--config", help="可选：传入构建配置 JSON，启用 constraints 仓内对账、逻辑链与字数预算强约束")
    ap.add_argument("--browser", action="store_true", help="启用 Playwright 无头浏览器三档与交互实测")
    ap.add_argument("--report", help="可选：写入 JSON 核验报告路径")
    ap.add_argument("--json", action="store_true", help="以 JSON 格式打印标准输出")
    args = ap.parse_args()

    cfg = None
    cfg_path = None
    if args.config:
        cfg_path = Path(args.config).resolve()
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

    all_reports = []
    overall_pass = True

    for f in args.files:
        p = Path(f).resolve()
        if not p.exists():
            print(f"[FAIL] 文件不存在: {p}", file=sys.stderr)
            sys.exit(2)
        res = static_checks(p, cfg=cfg, cfg_path=cfg_path)
        if args.browser:
            res["checks"].extend(browser_checks(p, cfg=cfg))
        file_pass = all(c["pass"] for c in res["checks"])
        overall_pass = overall_pass and file_pass
        report = {"file": str(p), "pass": file_pass, "checks": res["checks"]}
        all_reports.append(report)

    out_payload = all_reports[0] if len(all_reports) == 1 else {"pass": overall_pass, "files": all_reports}
    if args.report:
        rp = Path(args.report)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(out_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(out_payload, ensure_ascii=False, indent=2))
    else:
        for rep in all_reports:
            status = "PASS" if rep["pass"] else "FAIL"
            print(f"=== [{status}] {Path(rep['file']).name} ===")
            for c in rep["checks"]:
                mark = "PASS" if c["pass"] else "FAIL"
                print(f"  [{mark}] {c['name']}: {json.dumps(c['detail'], ensure_ascii=False)}")
        print(f"\nOVERALL: {'PASS' if overall_pass else 'FAIL'}")

    sys.exit(0 if overall_pass else 1)


if __name__ == "__main__":
    main()
