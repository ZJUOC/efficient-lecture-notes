#!/usr/bin/env python3
"""
v3 讲义构建器（渐进式披露 + 应试优先）

用法：
  # 1. 配置模式（推荐）
  python3 pipeline/scripts/build_v3.py pipeline/configs/偏微v3-ch1.json

  # 2. 单文件直编模式
  python3 pipeline/scripts/build_v3.py content/lectures/06-pde-v3/ch01.html \
      -o archive/experiments/pde-ch1-demo.html \
      --title "第 1 章 方程导出、定解问题与分类 · 偏微分方程" \
      --course "偏微分方程" \
      --current "第 1 章 方程导出、定解问题与分类"
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from bs4 import BeautifulSoup, NavigableString

SCRIPT_DIR = Path(__file__).resolve().parent


def find_root(start: Path) -> Path:
    for p in [start, *start.parents]:
        if (p / "project.json").exists() or (p / "资源").exists():
            return p
    return start.parent.parent


def find_template(root: Path, custom_rel: str | None = None) -> Path:
    if custom_rel:
        for base in [root, SCRIPT_DIR.parent.parent]:
            cand = (base / custom_rel).resolve()
            if cand.exists():
                return cand
        raise FileNotFoundError(f"找不到指定模板: {custom_rel}")
    candidates = [
        root / "pipeline/templates/v3-shell.html",
        SCRIPT_DIR.parent / "templates/v3-shell.html",
    ]
    for c in candidates:
        if c.exists():
            return c
    raise FileNotFoundError("找不到 v3-shell.html 模板")


def compile_math_and_glue(html: str) -> tuple[str, int]:
    """用 Pandoc 批量编译 $...$ / $$...$$ 为原生 MathML，再用 DOM 安全粘合行内公式与紧随标点。"""
    protected: list[str] = []

    def hold(m):
        idx = len(protected)
        protected.append(m.group(0))
        return f"@@PROTECTED_{idx}@@"

    html = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", hold, html, flags=re.S)

    exprs: list[tuple[str, str]] = []

    def grab_display(m):
        idx = len(exprs)
        exprs.append(("display", m.group(1).strip()))
        return f"@@MATH_{idx}@@"

    def grab_inline(m):
        idx = len(exprs)
        exprs.append(("inline", m.group(1).strip()))
        return f"@@MATH_{idx}@@"

    html = re.sub(r"\$\$(.*?)\$\$", grab_display, html, flags=re.S)
    html = re.sub(r"(?<!\$)\$(?!\$)([^\n$]+?)\$(?!\$)", grab_inline, html)

    if exprs:
        md_lines = []
        for i, (kind, tex) in enumerate(exprs):
            if kind == "display":
                md_lines.append(f"MSTART_{i}\n\n$${tex}$$\n\nMEND_{i}\n")
            else:
                md_lines.append(f"MSTART_{i} ${tex}$ MEND_{i}\n")
        proc = subprocess.run(
            ["pandoc", "-f", "markdown-fancy_lists+tex_math_dollars", "-t", "html5", "--mathml"],
            input="\n".join(md_lines),
            text=True,
            capture_output=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Pandoc 编译失败：\n{proc.stderr}")

        rendered = proc.stdout
        rendered_map = {
            int(m.group(1)): m.group(2)
            for m in re.finditer(r"MSTART_(\d+)(.*?)MEND_\1", rendered, re.S)
        }
        replacements: list[str] = []
        for i, (kind, tex) in enumerate(exprs):
            seg = rendered_map.get(i)
            if seg is None:
                raise RuntimeError(f"无法提取公式 #{i}: {tex}")
            math_m = re.search(r"<math\b.*?</math>", seg, flags=re.S)
            if not math_m:
                raise RuntimeError(f"Pandoc 未生成 <math>（#{i}）: {tex}\n输出片段: {seg}")
            math_tag = math_m.group(0)
            if "<merror" in math_tag:
                raise RuntimeError(f"公式 #{i} 存在 MathML <merror>: {tex}\n{math_tag}")
            replacements.append(f'<div class="eq-display">{math_tag}</div>' if kind == "display" else math_tag)
        html = re.sub(r"@@MATH_(\d+)@@", lambda m: replacements[int(m.group(1))], html)

    if protected:
        html = re.sub(r"@@PROTECTED_(\d+)@@", lambda m: protected[int(m.group(1))], html)

    # DOM 安全 mathglue：只粘合单个行内 <math> 与紧随其后的单个中文标点，绝不跨标签
    soup = BeautifulSoup(html, "html.parser")
    puncts = set("，。；：、）")
    for m in list(soup.find_all("math")):
        if m.get("display") == "block":
            continue
        nxt = m.next_sibling
        if isinstance(nxt, NavigableString) and len(nxt) > 0 and nxt[0] in puncts:
            pchar = nxt[0]
            rest = str(nxt)[1:]
            span = soup.new_tag("span", **{"class": "mg"})
            m.insert_before(span)
            span.append(m.extract())
            span.append(NavigableString(pchar))
            if rest:
                nxt.replace_with(NavigableString(rest))
            else:
                nxt.extract()

    # 自动为裸露的 table.clean 包裹 .tbl-wrap 横向滚动容器，防止竖屏/分屏表格撑破视口
    for tbl in list(soup.find_all("table", class_="clean")):
        parent = tbl.parent
        parent_cls = (parent.get("class") or []) if parent and hasattr(parent, "get") else []
        if "tbl-wrap" not in parent_cls:
            wrap = soup.new_tag("div", **{"class": "tbl-wrap"})
            tbl.insert_before(wrap)
            wrap.append(tbl.extract())

    return str(soup), len(exprs)


def build_toc_html(body_html: str, explicit_toc: list[dict] | None) -> str:
    if explicit_toc:
        lines = []
        first_link = True
        for item in explicit_toc:
            if "children" in item:
                open_cls = " open" if first_link else ""
                a_cls = "toc-ch active" if first_link else "toc-ch"
                first_link = False
                lines.append(f'  <div class="toc-group{open_cls}" data-ch="{item["id"]}">')
                lines.append('    <div class="toc-g-head">')
                lines.append(f'      <a class="{a_cls}" href="#{item["id"]}">{item["label"]}</a>')
                lines.append('      <button class="toc-tgl" type="button" aria-label="展开或收起本章目录">▾</button>')
                lines.append('    </div>')
                lines.append('    <div class="toc-g-body">')
                for child in item["children"]:
                    lines.append(f'      <a class="sub" href="#{child["id"]}">{child["label"]}</a>')
                lines.append('    </div>')
                lines.append('  </div>')
            else:
                cls_parts = []
                if first_link:
                    cls_parts.append("active")
                    first_link = False
                if item.get("sub"):
                    cls_parts.append("sub")
                cls_attr = f' class="{" ".join(cls_parts)}"' if cls_parts else ""
                lines.append(f'  <a{cls_attr} href="#{item["id"]}">{item["label"]}</a>')
        return "\n".join(lines)

    # 自动从 <section id><h2> 与 <h3 id> 抽取目录
    soup = BeautifulSoup(body_html, "html.parser")
    lines = []
    first = True
    for el in soup.find_all(["section", "h2", "h3"]):
        if el.name == "section" and el.get("id"):
            h2 = el.find("h2", recursive=False)
            label = el.get("data-toc") or (h2.get_text(" ", strip=True) if h2 else el["id"])
            cls = ' class="active"' if first else ""
            lines.append(f'  <a{cls} href="#{el["id"]}">{label}</a>')
            first = False
        elif el.name == "h3" and el.get("id"):
            label = el.get("data-toc") or el.get_text(" ", strip=True)
            lines.append(f'  <a class="sub" href="#{el["id"]}">{label}</a>')
    return "\n".join(lines)


def rewrite_asset_paths(body_html: str, asset_prefix: str) -> str:
    """将源稿中统一书写的 src="资源/..." 改写为输出位置对应的相对路径。"""
    prefix = asset_prefix.rstrip("/")
    return re.sub(r'src="资源/', f'src="{prefix}/', body_html)


def resolve_asset_prefix(root: Path, out_path: Path, explicit: str | None) -> str:
    if explicit:
        return explicit.rstrip("/")
    rel = os.path.relpath(root / "资源", out_path.resolve().parent)
    return rel.replace(os.sep, "/")


def build_from_config(cfg_path: Path, out_override: Path | None = None) -> Path:
    cfg_path = cfg_path.resolve()
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    root = find_root(cfg_path.parent)
    base_dir = root if (root / "project.json").exists() else cfg_path.parent

    out_path = out_override.resolve() if out_override else (base_dir / cfg["output"]).resolve()
    asset_prefix = resolve_asset_prefix(root, out_path, cfg.get("asset_prefix"))

    parts = []
    multi = len(cfg["sources"]) > 1
    for src_item in cfg["sources"]:
        if isinstance(src_item, dict):
            src_rel = src_item["path"]
            ch_id = src_item.get("id", "")
            ch_title = src_item.get("title", "")
        else:
            src_rel = src_item
            ch_id = ""
            ch_title = ""
        src_p = (base_dir / src_rel).resolve()
        if not src_p.exists():
            # 回退按配置文件所在目录解析（支持开源仓独立目录）
            src_p = (cfg_path.parent / src_rel).resolve()
        frag = src_p.read_text(encoding="utf-8")
        if multi:
            id_attr = f' id="{ch_id}"' if ch_id else ""
            t_attr = f' data-ch-title="{ch_title}"' if ch_title else ""
            frag = f'<article class="chapter"{id_attr}{t_attr}>\n{frag}\n</article>'
        parts.append(frag)
    body_html = rewrite_asset_paths("\n\n".join(parts), asset_prefix)

    extra_scripts = []
    for js_rel in cfg.get("extra_scripts", []):
        js_p = (base_dir / js_rel).resolve()
        if not js_p.exists():
            js_p = (cfg_path.parent / js_rel).resolve()
        extra_scripts.append(f"<script>\n{js_p.read_text(encoding='utf-8').strip()}\n</script>")

    tpl = find_template(root, cfg.get("template")).read_text(encoding="utf-8")
    toc_html = build_toc_html(body_html, cfg.get("toc"))
    symbols_json = json.dumps(cfg.get("symbols", {}), ensure_ascii=False)
    crumb_course = cfg.get("course", "")
    if cfg.get("home_href"):
        crumb_course = f'<a class="crumb-home" href="{cfg["home_href"]}">首页</a> / {crumb_course}'
    footer_html = f'\n<footer class="book-footer">{cfg["footer"]}</footer>' if cfg.get("footer") else ""

    assembled = (
        tpl.replace("{{TITLE}}", cfg["title"])
        .replace("{{CRUMB_COURSE}}", crumb_course)
        .replace("{{CRUMB_CURRENT}}", cfg.get("current", cfg["title"]))
        .replace("{{ASSET_PREFIX}}", asset_prefix)
        .replace("{{TOC_HTML}}", toc_html)
        .replace("{{BODY_HTML}}", body_html + footer_html)
        .replace("{{SYMBOLS_JSON}}", symbols_json)
        .replace("{{EXTRA_SCRIPT}}", "\n".join(extra_scripts))
    )

    final_html, math_count = compile_math_and_glue(assembled)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(final_html, encoding="utf-8")
    print(f"[build_v3] OK -> {out_path} ({len(final_html):,} bytes, math={math_count}, asset_prefix={asset_prefix})")
    return out_path


def main():
    ap = argparse.ArgumentParser(description="构建 v3 渐进式披露 HTML 讲义")
    ap.add_argument("input", help="JSON 构建配置文件（.json）或单正文源稿（.html）")
    ap.add_argument("-o", "--output", help="覆盖输出 HTML 路径")
    ap.add_argument("--title", help="单文件模式：页面标题")
    ap.add_argument("--course", default="", help="单文件模式：课程名")
    ap.add_argument("--current", default="", help="单文件模式：当前章/节名")
    ap.add_argument("--template", help="可选：自定义 HTML 壳子模板相对路径")
    args = ap.parse_args()

    in_path = Path(args.input).resolve()
    if in_path.suffix == ".json":
        build_from_config(in_path, Path(args.output) if args.output else None)
        return

    if not args.output:
        sys.exit("单文件模式必须指定 -o/--output 输出路径")
    root = find_root(in_path.parent)
    out_path = Path(args.output).resolve()
    asset_prefix = resolve_asset_prefix(root, out_path, None)
    body_html = rewrite_asset_paths(in_path.read_text(encoding="utf-8"), asset_prefix)
    tpl = find_template(root, args.template).read_text(encoding="utf-8")
    title = args.title or in_path.stem
    assembled = (
        tpl.replace("{{TITLE}}", title)
        .replace("{{CRUMB_COURSE}}", args.course or title)
        .replace("{{CRUMB_CURRENT}}", args.current or title)
        .replace("{{ASSET_PREFIX}}", asset_prefix)
        .replace("{{TOC_HTML}}", build_toc_html(body_html, None))
        .replace("{{BODY_HTML}}", body_html)
        .replace("{{SYMBOLS_JSON}}", "{}")
        .replace("{{EXTRA_SCRIPT}}", "")
    )
    final_html, math_count = compile_math_and_glue(assembled)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(final_html, encoding="utf-8")
    print(f"[build_v3] OK -> {out_path} ({len(final_html):,} bytes, math={math_count})")


if __name__ == "__main__":
    main()
