#!/usr/bin/env python3
"""将 v2 真题驱动讲义底稿（pipeline/.build/drafts/*.html）套入新版响应式前端壳子（v3-shell.html），
同时完整保留老版五大语义色块框（绿/紫/蓝/暖棕/玫瑰红）并强化标题徽标、步骤标签与折叠卡片醒目度。

用法：
  python3 pipeline/scripts/build_v2_in_v3shell.py \
    "pipeline/.build/drafts/06 偏微分方程.html" \
    "06 偏微分方程.html"
"""
import html
import re
import sys
from pathlib import Path
from bs4 import BeautifulSoup, NavigableString

ROOT = Path(__file__).resolve().parents[2]
SHELL_PATH = ROOT / "pipeline" / "templates" / "v3-shell.html"

HYBRID_EXTRA_CSS = r"""
/* =====================================================================
   v2 五大语义大色块框 + 醒目徽标 + 练习双栏卡片（融合新版响应式前端）
   ===================================================================== */
@font-face {
  font-family: "Lecture Song";
  src: url("资源/偏微字体/SourceHanSerifCN-Subset.woff2") format("woff2");
  font-weight: 200 900;
  font-display: swap;
}
:root {
  --serif: "Anthropic Serif", "Lecture Song", "Songti SC", "Noto Serif SC", Georgia, serif;
  --purple: #6e4a9c;
  --blue: #126d9b;
  --green: #17815a;
  --orange: #a85013;
  --rose: #b2324c;
  --amber: #b06d09;
}

/* 顶部醒目课程眉标与五色图例条 */
.kicker {
  font-family: var(--sans);
  font-size: 0.72em;
  color: var(--purple);
  letter-spacing: 0.14em;
  font-weight: 700;
  margin-bottom: 8px;
}
.course-lead-line {
  font-family: var(--sans);
  font-size: 0.92em;
  color: var(--ink-2);
  margin: 0 0 14px;
}
.legend {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 14px;
  margin: 18px 0 24px;
  padding: 12px 14px;
  background: var(--bg);
  border: 1px solid var(--line);
  border-radius: 9px;
  font-family: var(--sans);
  font-size: 0.78em;
  font-weight: 600;
  color: var(--ink-2);
}
.legend span {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px 3px 8px;
  border-radius: 6px;
  background: var(--wash);
  border: 1px solid var(--edge);
  color: var(--tone);
}
.legend span::before {
  content: "";
  display: inline-block;
  width: 5px;
  height: 13px;
  border-radius: 2px;
  background: var(--tone);
}

/* 五大语义大色块框（继承老版本高辨识度整块铺色 + 粗左彩条 + 清晰外框） */
.definition { --tone: var(--green);  --wash: #edf7f2; --edge: #bfe0cf; --tag-bg: #17815a; }
.theorem    { --tone: var(--purple); --wash: #f2eef9; --edge: #d3c2e9; --tag-bg: #6e4a9c; }
.result,
.question   { --tone: var(--blue);   --wash: #edf6fb; --edge: #bedced; --tag-bg: #126d9b; }
.example    { --tone: var(--orange); --wash: #fdf3ea; --edge: #ebd0b6; --tag-bg: #a85013; }
.warning    { --tone: var(--rose);   --wash: #fdf0f3; --edge: #ecc3ce; --tag-bg: #b2324c; }
.example.practice-card {
  --tone: var(--amber);
  --wash: #fef9ef;
  --edge: #e9d4ad;
  --tag-bg: #b06d09;
}

.block {
  margin: 22px 0;
  padding: 18px 22px 20px;
  background: var(--wash);
  border: 1.5px solid var(--edge);
  border-left: 5px solid var(--tone);
  border-radius: 0 10px 10px 0;
  box-shadow: 0 2px 8px rgba(24, 30, 42, 0.035);
  min-width: 0;
  max-width: 100%;
}
.block li, .block p, .det-inner, .det-inner li, .det-inner p {
  min-width: 0;
  max-width: 100%;
}
.block-title {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px;
  font-family: var(--sans);
  color: var(--tone);
  font-size: 0.94em;
  font-weight: 750;
  line-height: 1.48;
  margin-bottom: 12px;
  padding-bottom: 8px;
  border-bottom: 1px dashed var(--edge);
}
.blk-tag {
  display: inline-block;
  background: var(--tag-bg);
  color: #ffffff;
  font-size: 0.80em;
  font-weight: 700;
  letter-spacing: 0.02em;
  padding: 2px 9px;
  border-radius: 5px;
  line-height: 1.45;
  flex-shrink: 0;
}
.blk-name {
  color: var(--tone);
  flex: 1 1 200px;
}
.block > :last-child { margin-bottom: 0; }
.block p { margin: 0.68em 0; }
.block p:first-of-type { margin-top: 0; }
.block > p > em:only-child {
  display: inline-block;
  font-style: normal;
  font-family: var(--sans);
  font-size: 0.80em;
  color: var(--ink-2);
  background: rgba(255, 255, 255, 0.72);
  border: 1px solid var(--edge);
  border-radius: 5px;
  padding: 2px 9px;
  margin-bottom: 4px;
}

/* 例题与解析内部的醒目步骤胶囊（思路 / 解 / 证明 / 检验 / 得分步骤） */
.step-tag {
  display: inline-block;
  font-family: var(--sans);
  font-size: 0.80em;
  font-weight: 700;
  padding: 1px 8px;
  border-radius: 4px;
  margin-right: 6px;
  vertical-align: 0.04em;
  line-height: 1.5;
}
.step-tag.tag-idea  { background: #e1f1fb; color: #0f5c87; border: 1px solid #b6daf0; }
.step-tag.tag-sol   { background: #fbe8d6; color: #92400e; border: 1px solid #e7c29e; }
.step-tag.tag-proof { background: #ece4f8; color: #5b3a87; border: 1px solid #d1bee9; }
.step-tag.tag-chk   { background: #dcf3e7; color: #146c49; border: 1px solid #b0dec6; }
.step-tag.tag-score { background: #fce6ec; color: #9f2640; border: 1px solid #eab8c5; }

/* 锚点高亮与五大色块框和谐共存（柔光下突出关键概念，不盖掉步骤胶囊与易错红标） */
html[data-anchor="tint"] .page p strong:not(.step-tag),
html[data-anchor="tint"] .page li strong:not(.step-tag) {
  background: linear-gradient(transparent 56%, rgba(245, 193, 66, 0.36) 56%);
  padding: 0 2px;
  border-radius: 2px;
  -webkit-box-decoration-break: clone;
  box-decoration-break: clone;
}
html[data-anchor="tint"] .block.warning strong:not(.step-tag) {
  background: linear-gradient(transparent 58%, rgba(225, 100, 125, 0.22) 58%);
  color: #7c182f;
}
html[data-anchor="tint"] .block.definition strong:not(.step-tag) {
  background: linear-gradient(transparent 58%, rgba(23, 129, 90, 0.18) 58%);
  color: #0e4f37;
}
html[data-anchor="tint"] .block.theorem strong:not(.step-tag) {
  background: linear-gradient(transparent 58%, rgba(110, 74, 156, 0.18) 58%);
  color: #422668;
}
html[data-anchor="tint"] .block.result strong:not(.step-tag) {
  background: linear-gradient(transparent 58%, rgba(18, 109, 155, 0.18) 58%);
  color: #0b4a6c;
}
html[data-anchor="tint"] .page p.course-lead-line strong,
html[data-anchor="tint"] .page .block-title strong,
html[data-anchor="tint"] h1 strong,
html[data-anchor="tint"] h2 strong,
html[data-anchor="tint"] h3 strong,
html[data-anchor="tint"] h4 strong {
  background: none !important;
  padding: 0;
}

/* 书刊级三层排版标题体系（去 CSDN/公众号左竖条渐变底纹，靠留白、字重、无衬线编号与衬线标题反差建立层次） */
.page h2 {
  font-size: 1.46em;
  line-height: 1.34;
  margin: 0 0 20px;
  padding: 0 0 14px;
  border-top: 0;
  border-bottom: 1px solid var(--line);
  color: #111827;
  font-weight: 760;
  letter-spacing: -0.015em;
  position: relative;
}
.page article.chapter:first-of-type {
  margin-top: 34px;
}
.page h2::after {
  content: "";
  position: absolute;
  left: 0;
  bottom: -1px;
  width: 44px;
  height: 2.5px;
  background: #1e232b;
  border-radius: 2px;
}
.page h2 .u-kicker {
  display: block;
  font-family: var(--sans);
  font-size: 0.46em;
  font-weight: 700;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--purple);
  margin-bottom: 6px;
}
.page article.chapter:first-of-type h2 {
  margin-top: 28px;
}
.page h3 {
  display: flex;
  align-items: baseline;
  gap: 10px;
  font-size: 1.18em;
  line-height: 1.44;
  margin: 40px 0 16px;
  padding: 0 0 9px;
  border-bottom: 1px solid var(--line);
  color: #141a24;
  font-weight: 730;
  letter-spacing: -0.01em;
  position: relative;
}
.page h3::after {
  content: "";
  position: absolute;
  left: 0;
  bottom: -1px;
  width: 28px;
  height: 2px;
  background: var(--purple);
  border-radius: 2px;
}
.page h3 .sec-num {
  font-family: var(--sans);
  font-variant-numeric: tabular-nums;
  font-size: 0.84em;
  font-weight: 750;
  color: var(--purple);
  letter-spacing: 0.01em;
  flex-shrink: 0;
}
.page h3 .sec-txt {
  min-width: 0;
}
.page h4 {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px;
  font-size: 0.98em;
  line-height: 1.5;
  margin: 30px 0 10px;
  padding: 0;
  font-family: var(--sans);
  font-weight: 700;
  color: #1e232b;
}
.page h4 .ex-num {
  display: inline-block;
  font-family: var(--sans);
  font-variant-numeric: tabular-nums;
  font-size: 0.82em;
  font-weight: 700;
  color: #9a5314;
  background: #ffffff;
  border: 1.5px solid #dfbe95;
  padding: 1px 9px;
  border-radius: 999px;
  flex-shrink: 0;
}
.page h4 .ex-txt {
  color: #1e232b;
}
.page hr {
  border: 0;
  border-top: 1.5px dashed var(--line-2);
  margin: 28px 0;
}
.page blockquote {
  margin: 18px 0;
  padding: 10px 18px;
  background: var(--bg);
  border-left: 3.5px solid #9aa8bc;
  border-radius: 0 8px 8px 0;
  color: var(--ink-2);
  font-size: 0.94em;
}

/* 展示型公式与 MathML（自动矢量适配宽度防裁切，超长式保留触控横滑与右缘渐隐提示） */
.display.math {
  position: relative;
  display: block;
  max-width: 100%;
  overflow-x: auto;
  overflow-y: hidden;
  -webkit-overflow-scrolling: touch;
  overscroll-behavior-x: contain;
  margin: 16px 0;
  padding: 8px 6px;
  scrollbar-width: thin;
}
.block .display.math {
  margin: 12px 0;
  padding: 6px 4px;
}
.display.math.is-scrollable {
  -webkit-mask-image: linear-gradient(90deg, #000 0%, #000 calc(100% - 26px), transparent 100%);
  mask-image: linear-gradient(90deg, #000 0%, #000 calc(100% - 26px), transparent 100%);
}
.display.math.is-scrollable.scrolled-end {
  -webkit-mask-image: none;
  mask-image: none;
}
math[display="block"] {
  font-size: 1.07em;
  margin: 0 auto;
  width: max-content;
  min-width: 0;
  max-width: none;
}

/* 表格（包裹在 .tbl-wrap 内触控横滑，清晰底色表头） */
.tbl-wrap {
  width: 100%;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
  overscroll-behavior-x: contain;
  margin: 16px 0 20px;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: #ffffff;
}
.block .tbl-wrap {
  border-color: var(--edge);
}
table.clean {
  width: 100%;
  border-collapse: collapse;
  margin: 0;
  font-family: var(--sans);
  font-size: 0.84em;
}
table.clean th,
table.clean td {
  min-width: 3.4em;
  padding: 9px 11px;
}
table.clean th {
  background: #eef2f7;
  color: #1f2937;
  font-weight: 700;
  border-bottom: 1.5px solid var(--line-2);
}
.block.result table.clean th { background: #dfeff8; color: #0c4b6e; }
.block.definition table.clean th { background: #dff1e8; color: #11583d; }
.block.theorem table.clean th { background: #e8e0f4; color: #4c2d73; }
.block.example table.clean th { background: #f8e6d5; color: #7c3a0d; }
table.clean td:first-child { font-weight: 600; color: var(--ink); }
table.clean tr:last-child td { border-bottom: 0; }

/* 原图卡片与点击放大 */
.page figure {
  margin: 24px 0;
  padding: 18px 20px;
  background: #ffffff;
  border: 1.5px solid var(--line);
  border-radius: 10px;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 200px;
  align-items: center;
  gap: 20px;
}
.page .block figure {
  border-color: var(--edge);
}
.figure-open {
  display: block;
  padding: 0;
  border: 0;
  background: #ffffff;
  width: 100%;
  cursor: zoom-in;
  line-height: 0;
}
.figure-open img,
.page figure img {
  max-width: 100%;
  width: auto;
  max-height: 360px;
  height: auto;
  display: block;
  margin: auto;
  cursor: zoom-in;
}
.page figure figcaption {
  font-family: var(--sans);
  font-size: 0.80em;
  line-height: 1.72;
  color: var(--ink-2);
}
.page figure figcaption::after {
  content: "点击图片放大";
  display: block;
  margin-top: 10px;
  font-size: 0.86em;
  color: var(--muted);
}
@media (max-width: 760px) {
  .page figure {
    grid-template-columns: 1fr;
    gap: 12px;
    padding: 14px;
  }
}

/* 醒目折叠卡片（解析 / 解答 / 提示 / 核对 / 更多真题 / 更多课本习题） */
.page details {
  margin: 14px 0 18px;
  border: 1.5px solid #cfdbe9;
  border-radius: 9px;
  background: #f8fbfe;
  overflow: hidden;
}
.page details[data-kind="brief"] {
  border-color: #c5dff0;
  background: #f4faff;
}
.page details[data-kind="full"] {
  border-color: #d7cde9;
  background: #faf8fe;
}
.page details[data-kind="extra"] {
  border-color: #d6dcd3;
  background: #f8faf8;
}
.page details > summary {
  list-style: none;
  cursor: pointer;
  font-family: var(--sans);
  font-size: 0.86em;
  font-weight: 700;
  color: #155885;
  padding: 11px 16px;
  display: flex;
  align-items: center;
  gap: 8px;
  user-select: none;
  background: rgba(255, 255, 255, 0.55);
}
.page details[data-kind="full"] > summary { color: #593987; }
.page details[data-kind="extra"] > summary { color: #19694a; }
.page details > summary::-webkit-details-marker { display: none; }
.page details > summary::before {
  content: "▸";
  display: inline-block;
  font-size: 0.92em;
  transition: transform 0.15s ease;
}
.page details[open] > summary {
  border-bottom: 1px solid rgba(180, 195, 215, 0.55);
}
.page details[open] > summary::before {
  transform: rotate(90deg);
}
.page details > .det-inner {
  padding: 14px 18px 16px;
}
.page details > .det-inner > :first-child { margin-top: 0; }
.page details > .det-inner > :last-child { margin-bottom: 0; }

/* 页脚 */
.page footer {
  margin-top: 54px;
  padding-top: 18px;
  border-top: 1px solid var(--line);
  font-family: var(--sans);
  font-size: 0.76em;
  color: var(--muted);
  line-height: 1.75;
}

/* iPad mini 8 竖屏/分屏下的色块与触控适配 */
@media (any-pointer: coarse), (max-width: 1240px) {
  .page details > summary {
    min-height: 44px;
    padding: 11px 16px;
    font-size: 0.88em;
  }
}
@media (max-width: 900px) {
  .block {
    padding: 15px 16px 17px;
    margin: 18px 0;
  }
  .page details > .det-inner {
    padding: 12px 14px 14px;
  }
}
@media (max-width: 600px) {
  .block {
    padding: 13px 13px 15px;
    border-left-width: 4px;
  }
  .block-title { font-size: 0.90em; }
  table.clean th, table.clean td {
    padding: 8px 9px;
    min-width: 68px;
  }
}
@media print {
  .block, .legend span, .blk-tag, .step-tag, table.clean th {
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }
  .page details { break-inside: avoid; }
}
"""

STEP_TAG_PATTERNS = [
    (re.compile(r"^(思路[。：:]?)$"), "tag-idea"),
    (re.compile(r"^(解[。：:]?)$"), "tag-sol"),
    (re.compile(r"^(证明[。：:]?)$"), "tag-proof"),
    (re.compile(r"^(检验[。：:]?)$"), "tag-chk"),
    (re.compile(r"^(得分步骤.*)$"), "tag-score"),
]

BLOCK_TAG_RE = re.compile(r"^((?:例|变式|定义|定理|结论|习题|练习|易错)\s*\d*(?:\.\d+)?)\s*·\s*(.+)$")


def enhance_body(draft_html: str) -> tuple[str, str, str]:
    soup = BeautifulSoup(draft_html, "html.parser")
    main = soup.main
    if main is None:
        raise RuntimeError("底稿中未找到 <main>")

    # 1. 移除旧版 utility 顶栏
    for u in main.select(".utility"):
        u.decompose()

    # 2. 标题下的加粗来源行增加独立类，避免被柔光底线误刷
    h1 = main.find("h1")
    if h1:
        p_lead = h1.find_next_sibling("p")
        if p_lead and p_lead.strong:
            p_lead["class"] = (p_lead.get("class") or []) + ["course-lead-line"]

    # 3. 标记练习块（练习 · 先独立作答）并把每个 .block-title 拆成彩色徽标 + 标题
    for blk in main.select("div.block"):
        tt = blk.find(class_="block-title")
        if not tt:
            continue
        raw_txt = re.sub(r"\s+", " ", tt.get_text(" ")).strip()
        if raw_txt.startswith("练习"):
            blk["class"] = list(dict.fromkeys((blk.get("class") or []) + ["practice-card"]))
        # 先解开 Pandoc 留在 .block-title 里的外层 <p> 与 <strong>，便于精准抽离前缀徽标
        for tag in list(tt.find_all(["p", "strong"], recursive=False)):
            tag.unwrap()
        for tag in list(tt.find_all("strong", recursive=False)):
            tag.unwrap()
        first_node = tt.contents[0] if tt.contents else None
        if isinstance(first_node, NavigableString):
            m = re.match(r"^\s*((?:例|变式|定义|定理|结论|习题|练习|易错)\s*\d*(?:\.\d+)?)\s*·\s*(.*)$", str(first_node), re.S)
            if m:
                tag_txt, rest_txt = m.group(1).strip(), m.group(2)
                tag_span = soup.new_tag("span", attrs={"class": "blk-tag"})
                tag_span.string = tag_txt
                name_span = soup.new_tag("span", attrs={"class": "blk-name"})
                if rest_txt:
                    name_span.append(NavigableString(rest_txt))
                for sibling in list(tt.contents[1:]):
                    name_span.append(sibling.extract())
                tt.clear()
                tt.append(tag_span)
                tt.append(name_span)

    # 4. 为 思路。/ 解。/ 证明。/ 检验。/ 得分步骤 加上醒目步骤小胶囊
    for st in main.find_all("strong"):
        if st.find("math") or st.find_parent(class_="block-title") or st.find_parent("summary"):
            continue
        txt = re.sub(r"\s+", " ", st.get_text(" ")).strip()
        for pat, cls in STEP_TAG_PATTERNS:
            if pat.match(txt):
                st["class"] = list(dict.fromkeys((st.get("class") or []) + ["step-tag", cls]))
                break

    # 4b. 修复 Pandoc MathML 在 Chromium/WebKit MathML Core 下的拉伸括号失配：
    # 当 \big/\Big/\bigg/\Bigg 括号或求值竖线作为 <msubsup>/<msub>/<msup> 的裸底子元素时，
    # MathML Core 规范要求 <mo stretchy="true" minsize="..."> 必须位于 <mrow> 内才会按 minsize 拉伸。
    for script_tag in main.find_all(["msubsup", "msub", "msup"]):
        el_children = [c for c in script_tag.children if getattr(c, "name", None)]
        if not el_children:
            continue
        base = el_children[0]
        if base.name == "mo" and (base.has_attr("minsize") or base.has_attr("maxsize")):
            mrow = soup.new_tag("mrow")
            base.wrap(mrow)

    # 4c. 补齐所有裸露的 <math display="block">（如 <li> 或 <p> 内的展示型公式）的 .display.math 容器，
    # 确保全部 685 处展示型公式统一享有自适应字号缩放与触控横滑保护，绝不冲出卡片右边框。
    for m_el in list(main.find_all("math", attrs={"display": "block"})):
        if m_el.find_parent(class_="display"):
            continue
        wrap_span = soup.new_tag("span", attrs={"class": ["math", "display"]})
        m_el.wrap(wrap_span)

    # 4d. 修复 Pandoc 在 <mover> 中输出的组合变音符号（如 U+0303 导致 iPad/WebKit 下 \tilde f 的波浪线左偏飞出）：
    # 转为标准间距数学重音符并显式声明 accent="true"。
    COMBINING_ACCENT_MAP = {
        "\u0303": "\u02dc",  # combining tilde -> small tilde ˜
        "\u0302": "\u02c6",  # combining circumflex -> modifier circumflex ˆ
        "\u0307": "\u02d9",  # combining dot above -> dot above ˙
        "\u0308": "\u00a8",  # combining diaeresis -> diaeresis ¨
        "\u0304": "\u00af",  # combining macron -> macron ¯
    }
    for mv in main.find_all("mover"):
        el_children = [c for c in mv.children if getattr(c, "name", None)]
        if len(el_children) != 2:
            continue
        acc_el = el_children[1]
        if acc_el.name == "mo":
            acc_txt = acc_el.get_text()
            if acc_txt in COMBINING_ACCENT_MAP:
                acc_el.string = COMBINING_ACCENT_MAP[acc_txt]
                acc_el["stretchy"] = "false"
                mv["accent"] = "true"

    # 4e. 修复 Pandoc texmath 将下标导数撇号（如 P_n'、T_n''、J_\nu'）误解析为下标右上角
    # <msub><base><msup><sub><mo>′/″</mo></msup></msub> 的经典缺陷，还原为 <msubsup><base><sub><mo>′/″</mo></msubsup>。
    PRIME_CHARS = {"\u2032", "\u2033", "\u2034", "'"}
    for msub in list(main.find_all("msub")):
        ch = [c for c in msub.children if getattr(c, "name", None)]
        if len(ch) == 2 and ch[1].name == "msup":
            sup_ch = [c for c in ch[1].children if getattr(c, "name", None)]
            if (
                len(sup_ch) == 2
                and sup_ch[1].name == "mo"
                and sup_ch[1].get_text()
                and set(sup_ch[1].get_text()) <= PRIME_CHARS
            ):
                msubsup = soup.new_tag("msubsup")
                msubsup.append(ch[0].extract())
                msubsup.append(sup_ch[0].extract())
                msubsup.append(sup_ch[1].extract())
                msub.replace_with(msubsup)

    # 5. 所有 table 包裹 .tbl-wrap 并赋 class="clean"
    for tbl in list(main.find_all("table")):
        if tbl.parent and "tbl-wrap" in (tbl.parent.get("class") or []):
            continue
        tbl["class"] = list(dict.fromkeys((tbl.get("class") or []) + ["clean"]))
        wrap = soup.new_tag("div", attrs={"class": "tbl-wrap"})
        tbl.wrap(wrap)

    # 6. 所有 <details> 分类并包裹内容体 .det-inner，支持顶栏三档展开
    for det in main.find_all("details"):
        sm = det.find("summary")
        sm_txt = re.sub(r"\s+", " ", sm.get_text(" ")).strip() if sm else ""
        if sm_txt in ("解析", "核对") or sm_txt.startswith("提示"):
            det["data-kind"] = "brief"
        elif sm_txt == "解答":
            det["data-kind"] = "full"
        else:
            det["data-kind"] = "extra"
        if sm:
            inner = soup.new_tag("div", attrs={"class": "det-inner"})
            for sib in list(sm.find_next_siblings()):
                inner.append(sib.extract())
            det.append(inner)

    # 6b. 书刊级标题结构美化：把 h2 单元号升格为顶部小眉标，h3 节号与 h4 习题号转为独立无衬线编号
    for h2_el in main.find_all("h2"):
        full_t = re.sub(r"\s+", " ", h2_el.get_text(" ")).strip()
        m = re.match(r"^(\d+)\s+(.+)$", full_t)
        if m and not h2_el.find("math"):
            num, title_rest = m.group(1), m.group(2)
            h2_el.clear()
            kicker = soup.new_tag("span", attrs={"class": "u-kicker"})
            kicker.string = f"UNIT {int(num):02d} · 第 {num} 单元"
            h2_el.append(kicker)
            h2_el.append(NavigableString(title_rest))

    for h3_el in main.find_all("h3"):
        first_node = h3_el.contents[0] if h3_el.contents else None
        if isinstance(first_node, NavigableString):
            m = re.match(r"^\s*(\d+\.\d+|P\d+|C)\s+(.+)$", str(first_node), re.S)
            if m:
                num, rest = m.group(1), m.group(2)
                num_span = soup.new_tag("span", attrs={"class": "sec-num"})
                num_span.string = num
                txt_span = soup.new_tag("span", attrs={"class": "sec-txt"})
                txt_span.append(NavigableString(rest))
                for sib in list(h3_el.contents[1:]):
                    txt_span.append(sib.extract())
                h3_el.clear()
                h3_el.append(num_span)
                h3_el.append(txt_span)

    for h4_el in main.find_all("h4"):
        first_node = h4_el.contents[0] if h4_el.contents else None
        if isinstance(first_node, NavigableString):
            m = re.match(r"^\s*(习题\s*\d+)\s*·\s*(.+)$", str(first_node), re.S)
            if m:
                num, rest = m.group(1).strip(), m.group(2)
                num_span = soup.new_tag("span", attrs={"class": "ex-num"})
                num_span.string = num
                txt_span = soup.new_tag("span", attrs={"class": "ex-txt"})
                txt_span.append(NavigableString(rest))
                for sib in list(h4_el.contents[1:]):
                    txt_span.append(sib.extract())
                h4_el.clear()
                h4_el.append(num_span)
                h4_el.append(txt_span)

    # 7. 构建左侧可折叠 16 单元分组目录，并将每个 h2 单元包裹进 <article class="chapter">
    toc_parts = []
    # 将 main 的顶层节点按 h2 切分
    children = list(main.children)
    pre_nodes = []
    chapters = []  # list of (h2_el, [nodes])
    footer_nodes = []
    cur_ch = None
    for node in children:
        name = getattr(node, "name", None)
        if name == "footer":
            footer_nodes.append(node)
            continue
        if name == "h2":
            cur_ch = (node, [])
            chapters.append(cur_ch)
        elif cur_ch is None:
            pre_nodes.append(node)
        else:
            cur_ch[1].append(node)

    # 重组 main
    new_main_parts = []
    for n in pre_nodes:
        new_main_parts.append(str(n))

    first_crumb = "学习路线"
    for idx, (h2, body_nodes) in enumerate(chapters):
        h2_id = h2.get("id") or f"unit-{idx}"
        h2["id"] = h2_id
        # 从 h2 提取干净目录文本（去掉 UNIT XX 眉标前缀，还原 "6 Duhamel..."）
        kicker_el = h2.find(class_="u-kicker")
        if kicker_el:
            km = re.search(r"第\s*(\d+)\s*单元", kicker_el.get_text())
            rest_txt = "".join(
                str(c) if isinstance(c, NavigableString) else c.get_text(" ")
                for c in h2.contents if c is not kicker_el
            )
            h2_title = re.sub(r"\s+", " ", (f"{km.group(1)} " if km else "") + rest_txt).strip()
        else:
            h2_title = re.sub(r"\s+", " ", h2.get_text(" ")).strip()
        if idx == 0:
            first_crumb = h2_title

        # 收集该单元下的所有 h3 作为子目录
        h3s = [n for n in body_nodes if getattr(n, "name", None) == "h3" and n.get("id")]
        if h3s:
            sub_links = "\n".join(
                f'      <a class="sub" href="#{html.escape(h3["id"])}">{html.escape(re.sub(r"\\s+", " ", h3.get_text(" ")).strip())}</a>'
                for h3 in h3s
            )
            open_cls = " open" if idx <= 1 else ""
            toc_parts.append(
                f'  <div class="toc-group{open_cls}">\n'
                f'    <div class="toc-g-head">\n'
                f'      <a class="toc-ch" href="#{html.escape(h2_id)}">{html.escape(h2_title)}</a>\n'
                f'      <button class="toc-tgl" type="button" aria-label="展开或收起子节">▾</button>\n'
                f'    </div>\n'
                f'    <div class="toc-g-body">\n{sub_links}\n    </div>\n'
                f'  </div>'
            )
        else:
            toc_parts.append(f'  <a href="#{html.escape(h2_id)}">{html.escape(h2_title)}</a>')

        inner_html = str(h2) + "\n" + "".join(str(n) for n in body_nodes)
        new_main_parts.append(
            f'<article class="chapter" data-ch-title="{html.escape(h2_title)}">\n{inner_html}\n</article>'
        )

    for fn in footer_nodes:
        new_main_parts.append(str(fn))

    return "\n".join(new_main_parts), "\n".join(toc_parts), first_crumb


def build(draft_path: Path, out_path: Path):
    shell = SHELL_PATH.read_text(encoding="utf-8")
    draft_html = draft_path.read_text(encoding="utf-8")

    body_html, toc_html, first_crumb = enhance_body(draft_html)

    # 1. 替换模板占位符
    page = shell.replace("{{TITLE}}", "偏微分方程 · 方程分类、行波法与分离变量法（真题驱动版）")
    page = page.replace("{{ASSET_PREFIX}}", "资源")
    page = page.replace("{{CRUMB_COURSE}}", '<a class="crumb-home" href="开始阅读.html">← 课程讲义</a> · 偏微分方程')
    page = page.replace("{{CRUMB_CURRENT}}", html.escape(first_crumb))
    page = page.replace("{{TOC_HTML}}", toc_html)
    page = page.replace("{{BODY_HTML}}", body_html)
    page = page.replace("{{SYMBOLS_JSON}}", "{}")

    # 2. 注入融合 CSS（放在 </style> 前）
    page = page.replace("</style>", HYBRID_EXTRA_CSS + "\n</style>", 1)

    # 3. 调整顶栏三档按钮：练习收起 / 展开解析 / 全部展开（完美匹配本讲义 179 个折叠栏）
    old_mode_seg = """      <div class="mode-seg" role="tablist" aria-label="展开程度">
        <button class="mode-btn active" data-m="exam" type="button">考场速通</button>
        <button class="mode-btn" data-m="std" type="button">标准</button>
        <button class="mode-btn" data-m="deep" type="button">深入理解</button>
      </div>"""
    new_mode_seg = """      <div class="mode-seg" role="tablist" aria-label="折叠展开程度">
        <button class="mode-btn active" data-m="exam" type="button" title="收起全部习题解析与拓展">练习收起</button>
        <button class="mode-btn" data-m="std" type="button" title="展开全部解析与提示，保留详答折叠">展开解析</button>
        <button class="mode-btn" data-m="deep" type="button" title="展开全部解答、更多真题与课本习题">全部展开</button>
      </div>"""
    assert old_mode_seg in page, "未找到 mode-seg 片段"
    page = page.replace(old_mode_seg, new_mode_seg, 1)

    # 4. 扩充 ANCHOR_BLOCK_SEL 与 SPOT_SELECTOR，覆盖 v2 的 .block / details / h4 / figure / .display.math
    page = page.replace(
        "const ANCHOR_BLOCK_SEL = 'main h1, main h2, main h3, main p, main li, main .lc-step, main table.clean tr, main .pitfall, main .eq-display, main .eq-box, main figure.pic, main .fig-wrap';",
        "const ANCHOR_BLOCK_SEL = 'main h1, main h2, main h3, main h4, main .block-title, main p, main li, main table.clean tr, main .display.math, main figure, main details > summary';",
        1,
    )
    page = page.replace(
        """const SPOT_SELECTOR = [
  '.ch-intro', '.notation-bar', '.lc-step', '.flow', '.eq-box',
  'table.clean tbody tr', '.rule-box > p', '.eg-box li', '.eg-box > p',
  '.pitfall', '.drill', '.ex > p', '.ex .step', '.practice > p',
  '.det-body > p', '.det-body li', '.fold-body > p', '.fold-body li',
  'section > p', 'section > ul > li', 'section > ol > li'
].join(',');""",
        """const SPOT_SELECTOR = [
  '.block > p', '.block li', '.block .display.math',
  'table.clean tbody tr', 'details[open] .det-inner > p', 'details[open] .det-inner li',
  'article.chapter > p', 'article.chapter > ul > li', 'article.chapter > ol > li',
  'article.chapter > blockquote'
].join(',');""",
        1,
    )

    # 5. 让 setMode 控制本页 179 个 <details>（考场/练习收起 → 展开解析 → 全部展开）并同步阅读位置锁
    old_set_mode = """    document.querySelectorAll('.fold').forEach(f => {
      const need = rank[f.dataset.min || 'std'] || 2;
      f.classList.toggle('open', r >= need);
    });"""
    new_set_mode = """    document.querySelectorAll('.fold').forEach(f => {
      const need = rank[f.dataset.min || 'std'] || 2;
      f.classList.toggle('open', r >= need);
    });
    document.querySelectorAll('main details').forEach(d => {
      const k = d.dataset.kind || 'extra';
      if (m === 'exam') d.open = false;
      else if (m === 'std') d.open = (k === 'brief');
      else d.open = true;
    });"""
    assert old_set_mode in page, "未找到 setMode 片段"
    page = page.replace(old_set_mode, new_set_mode, 1)

    # 6. 让所有 figure img（包括 .figure-open img）都能触发 #zoomDlg 大图灯箱
    page = page.replace(
        "document.querySelectorAll('figure.pic img').forEach(img => {",
        "document.querySelectorAll('main figure img').forEach(img => {",
        1,
    )
    page = page.replace(
        "const cap = img.parentElement.querySelector('figcaption');",
        "const cap = img.closest('figure') ? img.closest('figure').querySelector('figcaption') : null;",
        1,
    )

    # 7. 暴露兼容旧版 .display.math 锚点跳转展开 details
    page = page.replace(
        "if (cur.classList && cur.classList.contains('fold')) cur.classList.add('open');",
        "if (cur.classList && cur.classList.contains('fold')) cur.classList.add('open');\n    if (cur.tagName === 'DETAILS') cur.open = true;",
        1,
    )

    extra_js = r"""<script>
// 10. 展示型公式自动矢量防裁切（超宽公式在 0.72x–1.0x 间柔和缩小字号保持完整可见；极宽公式在窄屏启用右缘渐隐提示与顺滑横滑）
(function() {
  const MIN_SCALE = 0.72;
  const BASE_EM = 1.07;
  function syncScrollHint(box) {
    if (!box.classList.contains('is-scrollable')) return;
    const atEnd = box.scrollLeft + box.clientWidth >= box.scrollWidth - 4;
    box.classList.toggle('scrolled-end', atEnd);
  }
  function fitScope(root) {
    const boxes = root
      ? root.querySelectorAll('.display.math')
      : document.querySelectorAll('main .display.math');
    for (const box of boxes) {
      if (box.offsetParent === null) continue;
      const m = box.querySelector('math[display="block"]');
      if (!m) continue;
      m.style.fontSize = '';
      box.classList.remove('is-scrollable', 'scrolled-end');
      const cw = box.clientWidth - 10;
      if (cw <= 40) continue;
      const mw = Math.max(m.getBoundingClientRect().width, m.scrollWidth || 0);
      if (mw > cw + 1) {
        const ratio = cw / mw;
        const scale = Math.max(MIN_SCALE, ratio * 0.98);
        m.style.fontSize = (BASE_EM * scale).toFixed(3) + 'em';
        const mw2 = Math.max(m.getBoundingClientRect().width, m.scrollWidth || 0);
        if (mw2 > cw + 2) {
          box.classList.add('is-scrollable');
          syncScrollHint(box);
        }
      }
    }
  }
  window.fitDisplayMath = fitScope;
  document.querySelectorAll('main .display.math').forEach(box => {
    box.addEventListener('scroll', () => syncScrollHint(box), { passive: true });
  });
  let fitTimer = 0;
  function scheduleFit(root) {
    if (fitTimer) cancelAnimationFrame(fitTimer);
    fitTimer = requestAnimationFrame(() => {
      fitTimer = 0;
      fitScope(root);
    });
  }
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(() => scheduleFit());
  }
  scheduleFit();
  window.addEventListener('resize', () => {
    if (typeof isPinching !== 'undefined' && isPinching) return;
    if (window.visualViewport && window.visualViewport.scale > 1.02) return;
    scheduleFit();
  }, { passive: true });
  document.querySelectorAll('main details').forEach(d => {
    d.addEventListener('toggle', () => { if (d.open) scheduleFit(d); });
  });
  if (window.v3Hooks && window.v3Hooks.onMode) {
    window.v3Hooks.onMode.push(() => scheduleFit());
  }
  document.querySelectorAll('[data-fsize-opt], [data-crowd-opt], #tocPin').forEach(btn => {
    btn.addEventListener('click', () => {
      withScrollLock(() => fitScope());
    });
  });
})();
</script>"""
    page = page.replace("{{EXTRA_SCRIPT}}", extra_js)

    out_path.write_text(page, encoding="utf-8")
    print(f"Built hybrid page: {out_path} ({len(page):,} bytes)")


if __name__ == "__main__":
    draft = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "pipeline/.build/drafts/06 偏微分方程.html"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "06 偏微分方程.html"
    build(draft, out)
