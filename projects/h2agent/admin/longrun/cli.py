"""
# h2agent 长任务 CLI / h2agent long-run CLI

供任何代理/子代理自助登记等待、检查点、预算加时、人工确认与完成；也支持外部进程 signal。
CLI 只写请求文件（原子写入 .h2/longrun/requests/<DSH_SESSION_ID>/），由 h2agent 调度器消费，
不直接修改数据库；status 子命令只读数据库快照。DSH_SESSION_ID 由 DSH 注入到 bash 环境，因此
代理无需知道 session id。

Writes durable request files consumed by the scheduler; never mutates the DB directly. The DSH
runtime exports DSH_SESSION_ID to bash, so agents do not need to know their session id.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from . import constants as C


def _h2_dir(override: str = "") -> Path:
    """# 解析 .h2 目录（--home/H2AGENT_HOME/脚本项目目录）。Resolve the .h2 dir."""
    raw = str(override or os.environ.get("H2AGENT_HOME") or "").strip()
    if raw:
        p = Path(raw).expanduser()
        return p if p.name == ".h2" else p / ".h2"
    root = Path(__file__).resolve().parents[2]
    return root / ".h2"


def _session_id(arg: str = "") -> str:
    """# 解析当前 DSH 会话 id。Resolve the current DSH session id."""
    sid = str(arg or os.environ.get("DSH_SESSION_ID") or "").strip()
    if not sid:
        raise ValueError(
            "未找到 DSH_SESSION_ID；请在 h2agent 会话的 bash 工具中运行，或传 --session-id"
        )
    if "/" in sid or sid in {".", ".."} or len(sid) > 160:
        raise ValueError("非法 session id")
    return sid


def _request_dir(h2: Path, session_id: str) -> Path:
    """# 请求目录。Request directory."""
    safe = "".join(ch for ch in session_id if ch.isalnum() or ch in "-_.")[:128] or "_unknown"
    return h2 / "longrun" / "requests" / safe


def _write_request(
    h2: Path, session_id: str, action: str, payload: dict[str, Any]
) -> dict[str, Any]:
    """# 原子写入请求文件。Atomically write a request file."""
    folder = _request_dir(h2, session_id)
    folder.mkdir(parents=True, exist_ok=True)
    rid = "lr-" + uuid.uuid4().hex[:16]
    req = {
        "id": rid,
        "session_id": session_id,
        "agent_id": session_id,
        "action": action,
        "payload": payload,
        "created_at": time.time(),
        "source": "cli",
    }
    tmp = folder / ("." + rid + ".tmp")
    dst = folder / (rid + ".json")
    tmp.write_text(json.dumps(req, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, dst)
    return {
        "ok": True,
        "request_id": rid,
        "action": action,
        "session_id": session_id,
        "queued": True,
    }


def _read_text(value: str | None) -> str:
    """# 读取文本参数或 stdin（-）。Read text arg or stdin."""
    if value == "-":
        return sys.stdin.read()
    return str(value or "")


def _parse_until(raw: str) -> float:
    """# 解析 ISO 时间或 epoch。Parse an ISO timestamp or epoch seconds."""
    text = str(raw or "").strip()
    if not text:
        raise ValueError("--until 不能为空")
    try:
        return float(text)
    except ValueError:
        pass
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(
            "--until 需为 ISO 时间（如 2026-12-28T09:00:00+08:00）或 epoch 秒"
        ) from exc
    if dt.tzinfo is None:
        dt = dt.astimezone()
    return dt.timestamp()


def _wait_payload(args: argparse.Namespace) -> dict[str, Any]:
    """# 构造 wait 请求 payload。Build wait request payload."""
    selectors: list[str] = []
    if args.seconds is not None or args.until:
        selectors.append("time")
    if args.job:
        selectors.append("job")
    if args.subagent:
        selectors.append("subagent")
    if args.file:
        selectors.append("file")
    if args.event:
        selectors.append("event")
    if args.confirm:
        selectors.append("confirm")
    if not selectors:
        raise ValueError(
            "wait 需要 --seconds/--until/--job/--subagent/--file/--event/--confirm 之一"
        )
    if len(selectors) > 1:
        raise ValueError("一次只能选择一个等待条件：" + "/".join(selectors))
    if args.seconds is not None and args.until:
        raise ValueError("--seconds 与 --until 不能同时使用")
    payload: dict[str, Any] = {
        "reason": str(args.reason or "").strip()[: C.MAX_REASON],
        "objective": str(args.objective or "").strip()[: C.MAX_TEXT],
        "timeout_seconds": args.timeout,
        "source": "cli",
    }
    if args.seconds is not None:
        payload["seconds"] = args.seconds
    elif args.until:
        payload["until"] = _parse_until(args.until)
    elif args.job:
        payload["job"] = str(args.job)
    elif args.subagent:
        raw = str(args.subagent).strip()
        payload["subagent"] = "all" if raw.lower() in {"all", "*"} else raw
    elif args.file:
        payload["file"] = str(args.file)
        payload["file_mode"] = str(args.file_mode or "changed")
    elif args.event:
        payload["event"] = str(args.event)
    elif args.confirm:
        payload["confirm"] = True
    if not payload["reason"]:
        raise ValueError("wait 需要 --reason 说明等待原因")
    return payload


def _cmd_status(h2: Path, session_id: str) -> dict[str, Any]:
    """# 只读查看长任务状态。Read-only task status."""
    db = h2 / "h2agent.sqlite3"
    out: dict[str, Any] = {
        "ok": True,
        "session_id": session_id,
        "task": None,
        "waits": [],
        "checkpoints": [],
        "server_now": time.time(),
    }
    if not db.is_file():
        return out
    try:
        conn = sqlite3.connect("file:" + str(db) + "?mode=ro", uri=True, timeout=5)
        conn.row_factory = sqlite3.Row
    except sqlite3.Error:
        return out
    try:
        tables = {
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "longrun_tasks" in tables:
            row = conn.execute(
                "SELECT * FROM longrun_tasks WHERE session_id = ?", (session_id,)
            ).fetchone()
            if row:
                out["task"] = dict(row)
        if "longrun_waits" in tables:
            out["waits"] = [
                dict(row)
                for row in conn.execute(
                    "SELECT * FROM longrun_waits WHERE session_id = ? "
                    "ORDER BY created_at DESC LIMIT 30",
                    (session_id,),
                )
            ]
        if "longrun_checkpoints" in tables:
            out["checkpoints"] = [
                dict(row)
                for row in conn.execute(
                    "SELECT * FROM longrun_checkpoints WHERE session_id = ? "
                    "ORDER BY created_at DESC LIMIT 20",
                    (session_id,),
                )
            ]
    except sqlite3.Error as exc:
        out["error"] = str(exc)[:300]
    finally:
        conn.close()
    return out


def build_parser() -> argparse.ArgumentParser:
    """# 构建 CLI 解析器。Build the CLI parser."""
    parser = argparse.ArgumentParser(
        prog="h2longrun",
        description="h2agent 长任务：持久等待/检查点/预算加时/确认/完成（DSH_SESSION_ID 自动识别）",
    )
    parser.add_argument("--home", default="", help="h2agent 项目或 .h2 路径（默认脚本所在项目）")
    parser.add_argument("--session-id", default="", help="显式指定 DSH session id（默认环境变量）")
    sub = parser.add_subparsers(dest="command", required=True)

    wait = sub.add_parser("wait", help="登记持久等待并结束本轮，等条件满足再唤醒")
    wait.add_argument("--seconds", type=float, default=None, help="等待秒数（1 秒–7 天）")
    wait.add_argument("--until", default="", help="等待到 ISO 时间或 epoch 秒")
    wait.add_argument("--job", default="", help="等待后台 job id 结算")
    wait.add_argument("--subagent", default="", help="等待子代理完成（agentSessionId 或 all）")
    wait.add_argument("--file", default="", help="等待文件存在/变化（工作区相对或绝对路径）")
    wait.add_argument(
        "--file-mode", default="changed", choices=["changed", "exists", "created", "deleted"]
    )
    wait.add_argument("--event", default="", help="等待外部 signal key")
    wait.add_argument("--confirm", action="store_true", help="等待人工确认（UI/API 点继续）")
    wait.add_argument("--timeout", type=float, default=None, help="条件等待的超时秒数（兜底唤醒）")
    wait.add_argument("--reason", default="", help="等待原因（必填，会展示在 UI/唤醒消息中）")
    wait.add_argument("--objective", default="", help="设置/更新长任务目标")
    wait.add_argument("--dry-run", action="store_true", help="只打印请求内容，不写文件")

    cp = sub.add_parser("checkpoint", help="记录检查点（等待前/里程碑必须写）")
    cp.add_argument("--name", default="", help="检查点名称")
    cp.add_argument("--text", default="", help="检查点正文；- 表示 stdin")
    cp.add_argument("--file", default="", help="从文件读取检查点正文")
    cp.add_argument("--data", default="", help="附加 JSON 数据")
    cp.add_argument("--dry-run", action="store_true")

    done = sub.add_parser("done", help="标记长任务完成并取消未完成等待")
    done.add_argument("--summary", default="", help="完成摘要")
    done.add_argument("--dry-run", action="store_true")

    ext = sub.add_parser("extend", help="申请加时（普通长任务/自动化按会话自动路由）")
    ext.add_argument("--seconds", type=float, default=C.DEFAULT_EXTEND_SECONDS, help="申请加时秒数")
    ext.add_argument("--reason", default="", help="加时原因")
    ext.add_argument("--dry-run", action="store_true")

    cancel = sub.add_parser("cancel", help="取消当前等待（不结束任务）")
    cancel.add_argument("--wait-id", default="", help="只取消指定等待 id")
    cancel.add_argument("--dry-run", action="store_true")

    signal = sub.add_parser("signal", help="写入外部信号，满足 --event 等待")
    signal.add_argument("--key", required=True, help="信号 key")
    signal.add_argument("--payload", default="", help="可选 JSON payload")
    signal.add_argument("--dry-run", action="store_true")

    pause = sub.add_parser("pause", help="暂停长任务唤醒")
    pause.add_argument("--reason", default="")
    pause.add_argument("--dry-run", action="store_true")

    resume = sub.add_parser("resume", help="恢复长任务唤醒")
    resume.add_argument("--reason", default="")
    resume.add_argument("--dry-run", action="store_true")

    status = sub.add_parser("status", help="只读查看当前会话长任务状态")
    status.add_argument("--json", action="store_true", help="JSON 输出（默认即 JSON）")
    return parser


def main(argv: list[str] | None = None) -> int:
    """# CLI 入口。CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)
    h2 = _h2_dir(args.home)
    try:
        sid = _session_id(args.session_id)
        action = args.command
        payload: dict[str, Any] = {}
        if action == "wait":
            payload = _wait_payload(args)
        elif action == "checkpoint":
            content = _read_text(args.text)
            if args.file:
                content = Path(args.file).expanduser().read_text(encoding="utf-8")
            if not str(content or "").strip() and not args.name:
                raise ValueError("checkpoint 需要 --text/--file 或 --name")
            data: Any = {}
            if args.data:
                try:
                    data = json.loads(args.data)
                except ValueError as exc:
                    raise ValueError("--data 必须是 JSON") from exc
            payload = {
                "name": str(args.name or "")[:200],
                "text": str(content or "")[: C.MAX_CHECKPOINT_CHARS],
                "data": data if isinstance(data, (dict, list)) else {},
            }
        elif action == "done":
            payload = {"summary": str(args.summary or "")[: C.MAX_TEXT]}
        elif action == "extend":
            seconds = float(args.seconds or 0)
            if seconds <= 0:
                raise ValueError("--seconds 必须大于 0")
            payload = {"seconds": seconds, "reason": str(args.reason or "")[: C.MAX_REASON]}
        elif action == "cancel":
            payload = {"wait_id": str(args.wait_id or "")}
        elif action == "signal":
            raw = str(args.payload or "").strip()
            try:
                parsed = json.loads(raw) if raw else {}
            except ValueError as exc:
                raise ValueError("--payload 必须是 JSON") from exc
            payload = {"key": str(args.key), "payload": parsed}
        elif action in {"pause", "resume"}:
            payload = {"reason": str(args.reason or "")[: C.MAX_REASON]}
        if action == "status":
            print(json.dumps(_cmd_status(h2, sid), ensure_ascii=False, indent=2))
            return 0
        if args.dry_run:
            print(
                json.dumps(
                    {
                        "ok": True,
                        "dry_run": True,
                        "action": action,
                        "session_id": sid,
                        "payload": payload,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        result = _write_request(h2, sid, action, payload)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (ValueError, OSError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
