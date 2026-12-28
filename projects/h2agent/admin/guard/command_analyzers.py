"""
# 单类命令分析器 / Individual command analyzers

rm/cp/mv/install/ln、sed/awk、读命令、PowerShell、cd/pushd/popd、包装器与重定向等单类命令分析；
find/xargs 与命令总入口位于 command_analysis。
Per-command analyzers for rm/cp/mv/install/ln, sed/awk, read commands, PowerShell, cd/pushd/popd,
wrappers and redirects; find/xargs and the command entrypoints live in command_analysis.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence
from typing import Any

from .command_parser import (
    _add_bypass_delete,
    _add_read,
    _add_unparseable,
    _add_write,
)
from .paths import _expand_vars, _resolve_lenient


def _parse_rm(args: Sequence[str]) -> dict[str, Any]:
    """# 解析 rm 参数。Parse rm flags."""
    targets: list[str] = []
    bad = False
    help_flag = False
    end = False
    for arg in args:
        if end or not arg.startswith("-") or arg == "-":
            targets.append(arg)
            continue
        if arg == "--":
            end = True
            continue
        if arg.startswith("--"):
            name = arg.split("=", 1)[0]
            if name in {
                "--recursive",
                "--force",
                "--verbose",
                "--dir",
                "--preserve-root",
                "--no-preserve-root",
                "--one-file-system",
            }:
                continue
            if name in {"--help", "--version"}:
                help_flag = True
            else:
                bad = True
            continue
        for char in arg[1:]:
            if char not in {"r", "R", "f", "v", "d"}:
                bad = True
    return {"targets": targets, "bad": bad, "help": help_flag}


def _parse_cmv(args: Sequence[str]) -> dict[str, Any]:
    """# 解析 cp/mv 风格参数。Parse copy/move flags."""
    operands: list[str] = []
    target_dir: str | None = None
    bad = False
    end = False
    index = 0
    value_long = {
        "--suffix",
        "--backup",
        "--target-directory",
        "--mode",
        "--owner",
        "--group",
        "--context",
    }
    bool_long = {
        "--force",
        "--interactive",
        "--no-clobber",
        "--verbose",
        "--recursive",
        "--archive",
        "--preserve",
        "--no-target-directory",
        "--update",
        "--backup",
        "--parents",
        "--strip-trailing-slashes",
        "--dereference",
        "--no-dereference",
        "--one-file-system",
        "--remove-destination",
        "--link",
        "--symbolic-link",
        "--no-preserve",
        "--copy-contents",
        "--attributes-only",
    }
    while index < len(args):
        item = args[index]
        if end or not item.startswith("-") or item == "-":
            operands.append(item)
            index += 1
            continue
        if item == "--":
            end = True
            index += 1
            continue
        if item.startswith("--"):
            name, _, inline_value = item.partition("=")
            if name == "--target-directory":
                if inline_value:
                    target_dir = inline_value
                elif index + 1 < len(args):
                    target_dir = args[index + 1]
                    index += 1
                else:
                    bad = True
                index += 1
                continue
            if name in value_long:
                index += 2 if not inline_value and name != "--backup" else 1
                continue
            if name in bool_long:
                index += 1
                continue
            bad = True
            index += 1
            continue
        cluster = item[1:]
        cursor = 0
        while cursor < len(cluster):
            char = cluster[cursor]
            if char in {"t", "S", "m", "o", "g"}:
                if cursor + 1 < len(cluster):
                    if char == "t":
                        target_dir = cluster[cursor + 1 :]
                    cursor = len(cluster)
                    break
                if index + 1 < len(args):
                    if char == "t":
                        target_dir = args[index + 1]
                    index += 1
                cursor = len(cluster)
                break
            if char not in {
                "f",
                "i",
                "n",
                "v",
                "r",
                "R",
                "a",
                "p",
                "u",
                "d",
                "L",
                "P",
                "H",
                "T",
                "b",
                "l",
                "s",
                "x",
                "c",
            }:
                bad = True
            cursor += 1
        index += 1
    return {"operands": operands, "targetDir": target_dir, "bad": bad}


def _analyze_copy_move(
    base: str,
    args: Sequence[str],
    checks: list[dict[str, Any]],
    config: Mapping[str, Any],
    cwd: str | None,
) -> None:
    """# 分析 cp/mv/install/ln 的写/读目标。Analyze copy/move-like commands."""
    parsed = _parse_cmv(args)
    if parsed["bad"]:
        _add_unparseable(checks, config, base)
        return
    operands: list[str] = parsed["operands"]
    target_dir: str | None = parsed["targetDir"]
    if not operands:
        return
    if target_dir is not None:
        sources = operands
        destinations = [
            os.path.join(target_dir, os.path.basename(item.rstrip("/")) or "x") for item in operands
        ]
    else:
        if len(operands) < 2:
            return
        sources = operands[:-1]
        destinations = [operands[-1]]
    for source in sources:
        _add_read(checks, source, config, cwd, via=base)
        if base == "mv":
            _add_write(checks, source, config, cwd, via="mv source", kind="delete")
    for destination in destinations:
        _add_write(checks, destination, config, cwd, via=base)


def _inline_danger(script: str) -> bool:
    """# 内联脚本是否含写入/删除 API。Detect inline write/delete APIs."""
    low = script.lower()
    tokens = (
        "os.remove",
        "os.unlink",
        "os.rmdir",
        "os.removedirs",
        "shutil.rmtree",
        "shutil.move",
        ".write_text(",
        ".write_bytes(",
        "fs.rm",
        "fs.unlink",
        "fs.rmdir",
        "fs.writefile",
        "fs.appendfile",
        "fs.rename",
        "fs.copyfile",
        "fs.truncate",
        "fs.mkdir",
        "rmsync",
        "unlinksync",
        "writefilesync",
        "removesync",
        "file.delete",
        "file.write",
        "fileutils.rm",
        "fileutils.mv",
        "file_put_contents",
        "subprocess",
        "child_process",
        "os.system",
        "unlink(",
        "system(",
        "popen",
    )
    if any(token in low for token in tokens):
        return True
    if "open(" in low and any(mode in low for mode in ("'w'", '"w"', "'a'", '"a"', "'x'", '"x"')):
        return True
    return bool(re.search(r"(?<![a-z0-9_])(unlink|system|exec|eval)\s*\(", low))


def _inline_private(script: str) -> bool:
    """# 内联脚本是否含私有路径线索。Detect private-path hints."""
    low = script.lower()
    markers = (
        ".h2/users",
        ".h2\\users",
        ".h2/sessions",
        ".h2\\sessions",
        ".h2/workspace",
        ".h2\\workspace",
        ".h2/uploads",
        ".h2/trash",
        ".h2/automations",
        "h2agent.sqlite3",
        ".env",
    )
    return any(marker in low for marker in markers)


def _analyze_inline(
    base: str,
    args: Sequence[str],
    checks: list[dict[str, Any]],
    config: Mapping[str, Any],
    cwd: str | None,
) -> None:
    """# 分析内联脚本解释器（python -c/node -e/perl -e 等）。Analyze inline scripts."""
    script = ""
    inline = False
    if re.fullmatch(r"python[0-9.]*|pypy3?", base):
        for index, arg in enumerate(args):
            if arg == "-c" and index + 1 < len(args):
                script = args[index + 1]
                inline = True
                break
            if arg in {"-m", "-"}:
                break
    elif base in {"node", "nodejs", "bun"}:
        for index, arg in enumerate(args):
            if arg in {"-e", "--eval", "-p", "--print"} and index + 1 < len(args):
                script = args[index + 1]
                inline = True
                break
    elif base == "perl":
        inplace = False
        files: list[str] = []
        index = 0
        while index < len(args):
            arg = args[index]
            if arg in {"-e", "-E"} and index + 1 < len(args):
                script = args[index + 1]
                inline = True
                index += 2
                continue
            if arg.startswith("-") and not arg.startswith("--") and "i" in arg[1:]:
                inplace = True
            elif not arg.startswith("-"):
                files.append(arg)
            index += 1
        if not inline:
            for file in files:
                if inplace:
                    _add_write(checks, file, config, cwd, via="perl -i")
                else:
                    _add_read(checks, file, config, cwd, via="perl")
            return
        if _inline_danger(script):
            _add_unparseable(checks, config, "perl inline")
        elif str(config.get("role")) != "system" and _inline_private(script):
            _add_read(checks, "$H2AGENT_UNRESOLVED_TARGET", config, cwd, via="perl inline")
        if inplace:
            for file in files:
                _add_write(checks, file, config, cwd, via="perl -i")
        return
    elif base in {"ruby", "php", "lua"}:
        flags = {"-r"} if base == "php" else {"-e"}
        for index, arg in enumerate(args):
            if arg in flags and index + 1 < len(args):
                script = args[index + 1]
                inline = True
                break
    elif base == "deno" and len(args) >= 2 and args[0] == "eval":
        script = args[1]
        inline = True
    if not inline:
        return
    if _inline_danger(script):
        _add_unparseable(checks, config, base + " inline")
    elif str(config.get("role")) != "system" and _inline_private(script):
        _add_read(checks, "$H2AGENT_UNRESOLVED_TARGET", config, cwd, via=base + " inline")


def _analyze_sed(
    args: Sequence[str], checks: list[dict[str, Any]], config: Mapping[str, Any], cwd: str | None
) -> None:
    """# sed -i 写文件，否则读文件。Analyze sed."""
    inplace = False
    have_script = False
    files: list[str] = []
    end = False
    index = 0
    while index < len(args):
        arg = args[index]
        if not end and arg == "--":
            end = True
            index += 1
            continue
        if not end and (arg == "-i" or arg.startswith("-i") or arg.startswith("--in-place")):
            inplace = True
            if arg == "-i" and index + 1 < len(args) and args[index + 1] == "":
                index += 1
            index += 1
            continue
        if not end and arg in {"-e", "--expression", "-f", "--file"}:
            have_script = True
            index += 2
            continue
        if not end and (arg.startswith("--expression=") or arg.startswith("--file=")):
            have_script = True
            index += 1
            continue
        if not end and arg.startswith("-") and arg != "-":
            index += 2 if arg == "-l" else 1
            continue
        if not have_script:
            have_script = True
            index += 1
            continue
        files.append(arg)
        index += 1
    for file in files:
        if inplace:
            _add_write(checks, file, config, cwd, via="sed -i")
        else:
            _add_read(checks, file, config, cwd, via="sed")


def _analyze_awk(
    args: Sequence[str], checks: list[dict[str, Any]], config: Mapping[str, Any], cwd: str | None
) -> None:
    """# awk -i inplace 写文件，否则读文件。Analyze awk."""
    inplace = False
    have_program = False
    files: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "-i":
            if index + 1 < len(args) and args[index + 1] == "inplace":
                inplace = True
            index += 2
            continue
        if arg in {"-F", "-v", "-f", "-E", "-W"}:
            have_program = have_program or arg == "-f"
            index += 2
            continue
        if arg.startswith("-"):
            index += 1
            continue
        if not have_program:
            have_program = True
            index += 1
            continue
        files.append(arg)
        index += 1
    for file in files:
        if inplace:
            _add_write(checks, file, config, cwd, via="awk -i inplace")
        else:
            _add_read(checks, file, config, cwd, via="awk")


def _analyze_read_cmd(
    base: str,
    args: Sequence[str],
    checks: list[dict[str, Any]],
    config: Mapping[str, Any],
    cwd: str | None,
) -> None:
    """# 提取读命令路径并检查隐私/搜索根。Analyze read commands."""
    if base in {"grep", "egrep", "fgrep", "rg"}:
        recursive = base == "rg"
        have_pattern = False
        paths: list[str] = []
        end = False
        index = 0
        while index < len(args):
            arg = args[index]
            if not end and arg == "--":
                end = True
                index += 1
                continue
            if not end and arg.startswith("-") and arg != "-":
                if arg in {"-r", "-R", "--recursive", "--dereference-recursive"}:
                    recursive = True
                if arg in {
                    "-e",
                    "-f",
                    "-g",
                    "-t",
                    "-T",
                    "-m",
                    "-A",
                    "-B",
                    "-C",
                    "--regexp",
                    "--file",
                    "--glob",
                    "--type",
                    "--max-count",
                    "--after-context",
                    "--before-context",
                    "--context",
                    "--max-depth",
                }:
                    if arg in {"-e", "-f"}:
                        have_pattern = True
                    index += 2
                    continue
                if arg.startswith("--regexp=") or arg.startswith("--file="):
                    have_pattern = True
                index += 1
                continue
            if not have_pattern:
                have_pattern = True
                index += 1
                continue
            paths.append(arg)
            index += 1
        if not paths:
            paths = ["."] if recursive else []
        for target in paths:
            _add_read(checks, target, config, cwd, via=base, recursive=recursive)
        return
    if base in {"ls", "tree", "du"}:
        recursive = base in {"tree", "du"}
        paths = []
        end = False
        index = 0
        while index < len(args):
            arg = args[index]
            if not end and arg == "--":
                end = True
                index += 1
                continue
            if not end and arg.startswith("-") and arg != "-":
                if arg in {"-R", "--recursive"}:
                    recursive = True
                if base == "ls" and arg in {"-w", "--width", "-T", "--tabsize", "-I", "--ignore"}:
                    index += 2
                    continue
                if base == "du" and arg in {"-d", "--max-depth", "-B", "--block-size"}:
                    index += 2
                    continue
                index += 1
                continue
            paths.append(arg)
            index += 1
        if not paths:
            paths = ["."]
        for target in paths:
            _add_read(checks, target, config, cwd, via=base, recursive=recursive)
        return
    if base == "sort":
        paths = []
        output: str | None = None
        end = False
        index = 0
        while index < len(args):
            arg = args[index]
            if not end and arg == "--":
                end = True
                index += 1
                continue
            if not end and arg.startswith("-") and arg != "-":
                if arg in {"-o", "--output"} and index + 1 < len(args):
                    output = args[index + 1]
                    index += 2
                    continue
                if arg.startswith("--output="):
                    output = arg[len("--output=") :]
                index += (
                    2
                    if arg in {"-k", "-t", "-S", "--key", "--field-separator", "--buffer-size"}
                    else 1
                )
                continue
            paths.append(arg)
            index += 1
        for target in paths:
            _add_read(checks, target, config, cwd, via=base)
        if output:
            _add_write(checks, output, config, cwd, via="sort -o")
        return
    value_opts = {
        "-n",
        "-c",
        "-m",
        "-A",
        "-B",
        "-C",
        "--lines",
        "--bytes",
        "--max-count",
        "--after-context",
        "--before-context",
        "--context",
        "-e",
        "-f",
        "-g",
        "-t",
        "-T",
        "-w",
        "--width",
        "--include",
        "--glob",
        "-F",
        "-v",
        "-d",
        "--max-depth",
        "-I",
        "-P",
        "-L",
        "-s",
        "--exclude",
        "--exclude-dir",
    }
    paths = []
    end = False
    index = 0
    while index < len(args):
        arg = args[index]
        if not end and arg == "--":
            end = True
            index += 1
            continue
        if not end and arg.startswith("-") and arg != "-":
            index += 2 if arg in value_opts else 1
            continue
        paths.append(arg)
        index += 1
    for target in paths:
        _add_read(checks, target, config, cwd, via=base)


def _parse_ps_args(args: Sequence[str]) -> dict[str, Any]:
    """# 解析 PowerShell 路径参数。Parse PowerShell path arguments."""
    path_opts = {"-path", "-literalpath", "-destination", "-filepath", "-newname", "-name"}
    skip_value = {
        "-value",
        "-encoding",
        "-filter",
        "-include",
        "-exclude",
        "-itemtype",
        "-type",
        "-credential",
        "-stream",
        "-erroraction",
        "-warningaction",
        "-informationaction",
        "-progressaction",
        "-errorvariable",
        "-outvariable",
        "-pipelinevariable",
        "-argumentlist",
        "-compressionlevel",
        "-width",
        "-delimiter",
        "-newerthan",
        "-olderthan",
        "-pathtype",
        "-depth",
        "-inputobject",
        "-property",
    }
    paths: list[str] = []
    destination: str | None = None
    index = 0
    while index < len(args):
        arg = args[index]
        if arg.startswith("-"):
            cut = max(arg.find(":"), arg.find("="))
            raw_name = (arg[:cut] if cut > 0 else arg).lower()
            inline_value = arg[cut + 1 :] if cut > 0 else ""
            if raw_name == "-destination":
                if inline_value:
                    destination = inline_value
                elif index + 1 < len(args):
                    destination = args[index + 1]
                    index += 1
                index += 1
                continue
            if raw_name in path_opts:
                value = inline_value
                if not value and index + 1 < len(args):
                    value = args[index + 1]
                    index += 1
                if value:
                    paths.append(value)
                index += 1
                continue
            if raw_name in skip_value and not inline_value and index + 1 < len(args):
                index += 1
            index += 1
            continue
        paths.append(arg)
        index += 1
    return {"paths": paths, "destination": destination}


def _analyze_ps(
    base: str,
    args: Sequence[str],
    cwd_state: dict[str, Any],
    checks: list[dict[str, Any]],
    config: Mapping[str, Any],
) -> None:
    """# 分析 PowerShell cmdlet/别名（Remove-Item 等）。Analyze PowerShell."""
    lowered = base.lower()
    cwd = cwd_state.get("cwd") if cwd_state.get("known") else ""
    if lowered in {"remove-item", "rm", "del", "erase", "rd", "ri", "rmdir"}:
        parsed = _parse_ps_args(args)
        if not parsed["paths"] and not args:
            return
        _add_bypass_delete(checks, parsed["paths"], config, cwd, base, unknown=not parsed["paths"])
        return
    if lowered in {"move-item", "mv", "move", "mi"}:
        parsed = _parse_ps_args(args)
        paths = parsed["paths"]
        if parsed["destination"]:
            for source in paths:
                _add_read(checks, source, config, cwd, via=base)
            _add_write(checks, parsed["destination"], config, cwd, via=base)
        elif len(paths) >= 2:
            for source in paths[:-1]:
                _add_read(checks, source, config, cwd, via=base)
                _add_write(checks, source, config, cwd, via=base + " source", kind="delete")
            _add_write(checks, paths[-1], config, cwd, via=base)
        elif paths:
            _add_write(checks, paths[0], config, cwd, via=base, kind="delete")
        return
    if lowered in {"copy-item", "cp", "copy", "cpi"}:
        parsed = _parse_ps_args(args)
        paths = parsed["paths"]
        if parsed["destination"]:
            for source in paths:
                _add_read(checks, source, config, cwd, via=base)
            _add_write(checks, parsed["destination"], config, cwd, via=base)
        elif len(paths) >= 2:
            for source in paths[:-1]:
                _add_read(checks, source, config, cwd, via=base)
            _add_write(checks, paths[-1], config, cwd, via=base)
        return
    write_cmds = {
        "set-content",
        "sc",
        "add-content",
        "ac",
        "out-file",
        "set-item",
        "si",
        "new-item",
        "ni",
        "mkdir",
        "md",
        "clear-content",
        "clc",
        "clear-item",
        "cli",
        "tee-object",
        "tee",
        "rename-item",
        "ren",
        "rni",
        "remove-itemproperty",
        "set-itemproperty",
        "expand-archive",
        "compress-archive",
        "export-csv",
        "epcsv",
        "export-clixml",
    }
    if lowered in write_cmds:
        parsed = _parse_ps_args(args)
        if not parsed["paths"]:
            if lowered in {"new-item", "ni", "mkdir", "md"} or not args:
                return
            _add_unparseable(checks, config, base)
            return
        for target in parsed["paths"]:
            _add_write(checks, target, config, cwd, via=base)
        return
    if lowered in {
        "invoke-expression",
        "iex",
        "invoke-command",
        "icm",
        "start-process",
        "saps",
        "start",
        "start-job",
        "sajb",
    }:
        _add_unparseable(checks, config, base)
        return
    read_cmds = {
        "get-content",
        "gc",
        "cat",
        "type",
        "get-childitem",
        "gci",
        "ls",
        "dir",
        "select-string",
        "sls",
        "get-item",
        "gi",
        "test-path",
        "resolve-path",
        "get-filehash",
        "get-itemproperty",
        "gp",
    }
    if lowered in read_cmds:
        parsed = _parse_ps_args(args)
        recursive = lowered in {"get-childitem", "gci", "ls", "dir"}
        for target in parsed["paths"]:
            _add_read(checks, target, config, cwd, via=base, recursive=recursive)
        return
    if lowered in {"set-location", "sl", "chdir"}:
        parsed = _parse_ps_args(args)
        if parsed["paths"]:
            _apply_cd("cd", parsed["paths"], cwd_state, config)


def _apply_cd(
    base: str, args: Sequence[str], cwd_state: dict[str, Any], config: Mapping[str, Any]
) -> bool:
    """# 跟踪 cd/pushd/popd 对后续路径的影响。Track cwd changes."""
    if base == "popd":
        cwd_state["known"] = False
        return True
    if base not in {"cd", "pushd"}:
        return False
    index = 0
    while index < len(args) and args[index].startswith("-") and args[index] != "-":
        if args[index] == "--":
            index += 1
            break
        index += 1
    target = args[index] if index < len(args) else ""
    target = target or str(config.get("osHome") or "")
    if not target or target == "-":
        cwd_state["known"] = False
        return True
    expanded, unresolved = _expand_vars(target, config, cwd_state.get("cwd"))
    if unresolved or not expanded:
        cwd_state["known"] = False
        return True
    if not os.path.isabs(expanded):
        if not cwd_state.get("known") or not cwd_state.get("cwd"):
            cwd_state["known"] = False
            return True
        expanded = os.path.join(str(cwd_state["cwd"]), expanded)
    cwd_state["cwd"] = _resolve_lenient(os.path.normpath(expanded))
    cwd_state["known"] = True
    return True


def _power_shell_cmdlet(base: str) -> bool:
    """# 是否 PowerShell cmdlet/别名。Whether base is a PS cmdlet."""
    return base.lower() in {
        "remove-item",
        "move-item",
        "copy-item",
        "set-content",
        "add-content",
        "out-file",
        "new-item",
        "get-content",
        "get-childitem",
        "clear-content",
        "rename-item",
        "invoke-expression",
        "start-process",
        "tee-object",
        "set-item",
        "clear-item",
        "expand-archive",
        "compress-archive",
        "select-string",
        "get-item",
        "test-path",
    }


def _add_redirect_check(
    checks: list[dict[str, Any]],
    op: str,
    target: str | None,
    config: Mapping[str, Any],
    cwd: str | None,
) -> None:
    """# 检查单条重定向目标。Check one redirection target."""
    if op in {"<<", "<<<"}:
        return
    if op in {"<", "<&", "<>"}:
        if (
            target is None
            or (op == "<&" and (target.isdigit() or target == "-"))
            or target == "/dev/null"
        ):
            return
        _add_read(checks, target, config, cwd, via="redirect")
        return
    if op == ">&":
        if target is None or target.isdigit() or target == "-":
            return
        _add_write(checks, target, config, cwd, via="redirect")
        return
    if target is None:
        _add_write(checks, None, config, cwd, via="redirect")
        return
    if target in {"/dev/null", "/dev/zero", "/dev/stdout", "/dev/stderr", "/dev/tty"}:
        return
    if target.startswith("/dev/fd/") or target in {"&1", "&2"}:
        return
    _add_write(checks, target, config, cwd, via="redirect")
