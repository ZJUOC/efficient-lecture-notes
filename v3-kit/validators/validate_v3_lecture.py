#!/usr/bin/env python3
"""
v3 讲义脚本化验证器（静态门禁 + 可选 Playwright 浏览器实测）

用法：
  # 快速静态检验（秒级，每次改完必跑）
  python3 checks/validators/validate_v3_lecture.py archive/experiments/pde-ch1-demo.html

  # 全项检验（含无头 Chromium 三档切换 / 溢出 / 原图 / 交互实测 + 写 JSON 报告）
  python3 checks/validators/validate_v3_lecture.py archive/experiments/pde-ch1-demo.html \
      --browser --report checks/reports/v3-ch1-demo-check.json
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
from bs4 import BeautifulSoup, NavigableString

META_BANNED_RE = re.compile(
    r"(STAGE\s*0?\d|L[123]\s*(?:直觉|标准|严谨)|认知负荷|孤立要素|脚手架消退|专长反转|元教学|对比原版|"
    r"\bSweller\b|\bMayer\b|\bLamport\b|\bCatrambone\b|\bRenkl\b|\bScholarPhi\b|"
    r"\bMatuschak\b|Bret\s+Victor|\bReigeluth\b|\bDunlosky\b|\bOzcelik\b|\bKalyuga\b)",
    re.I,
)

# 通用脱敏模式（不硬编码个人明文；本地可通过环境变量 LECTURE_PRIVACY_PATTERNS 追加竖线分隔正则）
_BASE_PRIVACY = r"(/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|C:\\Users\\|\b3[12]\d{8}\b)"
_EXTRA_PRIVACY = os.environ.get("LECTURE_PRIVACY_PATTERNS", "").strip()
PRIVACY_RE = re.compile(f"({_BASE_PRIVACY}|{_EXTRA_PRIVACY})" if _EXTRA_PRIVACY else _BASE_PRIVACY)
RAW_SUB_RE = re.compile(r"[A-Za-zξζηφ]_[A-Za-zξζη0-9]+")


def find_root(path: Path) -> Path:
    for p in [path.parent, *path.parent.parents]:
        if (p / "project.json").exists() or (p / "资源").exists():
            return p
    return path.parent


def static_checks(html_path: Path) -> dict:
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
    bad_anchors = [
        a.get("href")
        for a in soup.select('a[href^="#"]')
        if a.get("href") and a.get("href") != "#" and a.get("href")[1:] not in all_ids
    ]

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

    return {"checks": checks}


def browser_checks(html_path: Path) -> list[dict]:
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

            # 在 deep 档下检查所有原图加载情况
            img_status = page.evaluate(
                """() => Array.from(document.querySelectorAll('figure.pic img')).map(img => ({
                    src: img.getAttribute('src'),
                    complete: img.complete,
                    naturalWidth: img.naturalWidth
                }))"""
            )
            broken_imgs = [x for x in img_status if not x["complete"] or x["naturalWidth"] <= 0]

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
                "pass": monotonic and no_overflow,
                "detail": {"monotonic_folds": monotonic, "no_overflow": no_overflow, "modes": mode_stats},
            }
        )
        results.append(
            {
                "name": "browser_interactions",
                "pass": sym_ok and drill_ok and step_ok,
                "detail": {"symbol_tooltip": sym_ok, "drill_feedback": drill_ok, "stepwise_example": step_ok},
            }
        )
    finally:
        httpd.shutdown()
        httpd.server_close()

    return results


def main():
    ap = argparse.ArgumentParser(description="v3 讲义自动化验证器")
    ap.add_argument("files", nargs="+", help="待检 HTML 成品路径")
    ap.add_argument("--browser", action="store_true", help="启用 Playwright 无头浏览器三档与交互实测")
    ap.add_argument("--report", help="可选：写入 JSON 核验报告路径")
    ap.add_argument("--json", action="store_true", help="以 JSON 格式打印标准输出")
    args = ap.parse_args()

    all_reports = []
    overall_pass = True

    for f in args.files:
        p = Path(f).resolve()
        if not p.exists():
            print(f"[FAIL] 文件不存在: {p}", file=sys.stderr)
            sys.exit(2)
        res = static_checks(p)
        if args.browser:
            res["checks"].extend(browser_checks(p))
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
