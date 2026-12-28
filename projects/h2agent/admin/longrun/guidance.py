"""
# h2agent 长任务运行指引 / h2agent long-run agent guidance

生成注入到所有代理系统提示中的长任务协议说明（CLI 绝对路径、等待/检查点/加时/确认/完成），
与 h2agent-subagent-guidance 同一条 host-scoped system prompt 通道；不依赖具体模型。

Builds the long-run protocol guidance injected into every agent's host-scoped system prompt.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import shlex


def build_guidance(h2_dir: str, project_dir: str, python: str = "python3") -> str:
    """# 生成注入系统的长任务指引。Build injected long-run guidance."""
    cli = str(project_dir).rstrip("/") + "/bin/h2longrun"
    cmd = shlex.quote(python) + " " + shlex.quote(cli)
    lines = [
        "Long-running tasks (h2agent Long-Run runtime; applies to every session and subagent):",
        "- For work that takes hours/days, or when you must wait for a background job, subagent, "
        "file, external event, CI, or a human confirmation, do NOT busy-poll or sleep in bash. "
        "Register a durable wait with the h2agent CLI, then end your turn; the scheduler "
        "suspends the session (no model calls) and wakes you with a new turn when the condition "
        "fires or times out.",
        "  CLI: " + cmd,
        "  Wait: " + cmd + " wait --seconds 3600 --reason 'waiting for render'  (or --until ISO; "
        "or --job <id>; or --subagent <id|all>; or --file <path> [--file-mode changed]; "
        "or --event <key>; or --confirm; add --timeout <seconds> for condition waits).",
        "  After writing a wait request, stop the turn. Only one active wait per agent; a new wait "
        "supersedes the previous one. Wait limits: time max 7 days by default; condition waits "
        "default timeout 24h (set --timeout explicitly).",
        "  Checkpoint: " + cmd + " checkpoint --name 'step' --text 'done / next / blockers' "
        "(required before waiting; write one at every milestone; kept as durable recovery state).",
        "  Done: " + cmd + " done --summary '...' when the task is complete. "
        "Human sign-off: "
        + cmd
        + " wait --confirm --reason '...' and end the turn; approve in UI/API.",
        "- Tool timeouts/background jobs: when a tool times out or moves to a background job, "
        "do not treat the task as failed. Keep the job id, use job_output(wait:true) or register "
        "wait --job <id>, check artifacts/processes, and continue. The runtime extends time "
        "budgets while work is active and can send a continuation if background work remains.",
        "  Need more budget: "
        + cmd
        + " extend --seconds 600 --reason '...'. Normal long-run tasks have "
        "no wall-clock budget unless one is configured; at a configured budget cap the task "
        "pauses for human approval (UI/API). Automation sessions route extend to the automation "
        "extension protocol.",
        "  Status: "
        + cmd
        + " status (JSON of task/waits/checkpoints). Keep the task objective clear with "
        + cmd
        + " wait --objective '...' or checkpoint; "
        + cmd
        + " cancel cancels waits; "
        + cmd
        + " signal --key KEY lets an external process satisfy an --event wait.",
        "- Approvals: with danger-full-access (完全权限), ordinary/non-core actions are auto-approved "
        "without human clicks; modifying h2code or h2agent core paths (and actions outside full "
        "permission) raises a normal approval request and pauses until a human approves. Do not "
        "bypass approvals or edit core files by tricks. wait --confirm and budget approve are "
        "explicit human sign-off gates; omit them unless intended.",
        "- Do not edit h2agent core files or bypass the runtime; use the CLI/UI/API only. "
        "Full protocol: docs/LONG_RUN.md.",
    ]
    return "\n".join(lines)
