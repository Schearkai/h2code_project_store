#!/usr/bin/env python3
"""
# h2agent 原生插件重打包入口 / h2agent native plugin repackage launcher

把 .h2/plugins/<id> 中修改后的 h2agent 格式插件重新打包回 project/h2agent/plugins/<id>-<version>.zip
并更新 plugins/index.json（旧版本 zip 移除）。实现位于 admin/plugin_packages.py 的 main()，本脚本
仅做轻量转发（应用模块不直接互相 import，保持热加载/单测约束）。

流程：先在 .h2/plugins/<id>/package.json 提升 version，再运行本工具；默认会询问是否重新打包。
该流程只针对 h2agent 插件格式（DSH 格式请走 DSH 标准发布/上传流程；内置 DSH 维护可加 --allow-dsh）。

Usage:
  python3 project/h2agent/tools/repackage_plugin.py --list
  python3 project/h2agent/tools/repackage_plugin.py h2agent-whale
  python3 project/h2agent/tools/repackage_plugin.py h2agent-whale --yes

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    """# 转发到 admin/plugin_packages.py CLI。Forward to plugin_packages CLI."""
    root = Path(__file__).resolve().parents[1]
    target = root / "admin" / "plugin_packages.py"
    args = sys.argv[1:] if argv is None else list(argv)
    proc = subprocess.run([sys.executable, str(target), *args], check=False)
    return int(proc.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
