#!/usr/bin/env python3
"""本仓讲义统一 CLI 薄封装：零记忆路径，直接转发至 Skill 的 scripts/lecture.py。

常用命令（在仓库根目录执行）：
  python3 pipeline/scripts/lecture.py ref --domain math
  python3 pipeline/scripts/lecture.py init 09 课程名 简称 --domain math --mainline 真题驱动 --input 课堂转写
  python3 pipeline/scripts/lecture.py build 偏微 --browser
  python3 pipeline/scripts/lecture.py audit 偏微 --browser
  python3 pipeline/scripts/lecture.py status
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILL_CLI = Path(os.environ.get("LECTURE_SKILL_SCRIPTS", "~/.claude/skills/learn-everything-in-html/scripts")).expanduser() / "lecture.py"

if not SKILL_CLI.is_file():
    sys.stderr.write(f"未找到 Skill CLI：{SKILL_CLI}\n请确认已安装 learn-everything-in-html Skill 或设置 LECTURE_SKILL_SCRIPTS。\n")
    sys.exit(1)

env = {**os.environ, "LECTURE_ROOT": str(ROOT)}
raise SystemExit(subprocess.call([sys.executable, str(SKILL_CLI), *sys.argv[1:]], cwd=str(ROOT), env=env))
