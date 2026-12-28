"""
# h2agent Bridge 泳道 patch 构建 / h2agent Bridge lane patch builder

PatchesMixin._build_patches 为每条泳道生成 DSH profile patch（权限预设、会话持久化、预设注册表、
运行时配置、沙箱/回收站写权限、action-cards、团队、模型 provider 与 MCP 挂载），
并落盘为 JSON/YAML 文件供 DeepSeekHarnessConfig.patches 使用。
PatchesMixin._build_patches renders the DSH profile patches for a lane (permission presets, session
persistence, preset registry, runtime config, sandbox/trash writable roots, action-cards, team,
model provider and MCP mounts) and writes them as JSON/YAML files consumed by
DeepSeekHarnessConfig.patches.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from .config import (
    _deepseek_model_patches,
    _model_entries,
    _openai_model_patches,
    _retry_policy_patch,
    _runtime_config_patches,
)

SUBAGENT_ROUTING_GUIDANCE = (
    "Delegation routing: Use the `subagent` tool for reusable team teammates "
    "that need follow-up messages or shared team state. Use `subagent_fork` "
    "when the child must inherit the completed turns of this conversation. "
    "Use `subagent_process` for complex, independent, one-shot tasks that "
    "should run in a separate OS process without this conversation's history; "
    "it cannot receive follow-up messages, so include the full task and "
    "required context in one prompt. Delegations run asynchronously: continue "
    "useful work, and when only their results remain, end your turn. The "
    "runtime will start a new turn when a delegation finishes."
)


class PatchesMixin:
    """# 泳道 patch 构建 mixin。Lane patch builder mixin."""

    def _build_patches(
        self,
        ctx: Any,
        user: str,
        role: str,
        row: dict[str, Any],
        cfg: dict[str, Any],
        marker: dict[str, Any],
        home: Any,
    ) -> list[Path]:
        """# 生成该泳道的 DSH profile patch（JSON/YAML）。Build lane patches."""
        folder = home.user_home(ctx, user) / "h2agent"
        folder.mkdir(parents=True, exist_ok=True)
        patch: list[dict[str, Any]] = [
            {
                "id": "permission",
                "config": {
                    "presets": {
                        "read-only": {
                            "sandbox": "read-only",
                            "approval": "ask",
                            "name": "read-only",
                            "description": "仅可观看：禁止写入/删除文件。",
                        },
                        "workspace-write": {
                            "sandbox": "workspace-write",
                            "approval": "ask",
                            "name": "workspace-write",
                            "description": "工作区内修改：工作区内增删改免审批，越界需审批。",
                        },
                        "danger-full-access": {
                            "sandbox": "danger-full-access",
                            "approval": "ask",
                            "name": "danger-full-access",
                            "description": "完全权限：沙箱放行；普通审批自动同意，h2code/核心保护写入仍需人工审批（一次或本会话）。",
                        },
                    },
                    "defaultPreset": "workspace-write",
                },
            },
            {
                "id": "session-persistence-jsonl",
                "config": {"root": str(home.session_root(ctx, user))},
            },
            {
                "id": "agent-preset-registry",
                "config": {"default": str(row["preset"])},
            },
        ]
        # 每用户运行时配置：覆盖 DSH 默认值；home 负责默认值/范围白名单校验。
        patch.extend(_runtime_config_patches(home.runtime_config(ctx, user)))
        # 关闭 sdk-app 默认插入的 action-cards/推荐块（h2agent 不渲染，避免多余 skills/token）。
        # rm 回收站位于工作区外（.h2/trash/<user>），需允许 DSH 沙箱写入；guard 仍只允许
        # agent 写工作区，rm shim 内部移动由沙箱放行该目录，避免删文件时触发越界升级审批。
        patch.append(
            {
                "id": "sandbox-policy",
                "config": {
                    "additionalWritableRoots": [str(home.trash_root(ctx, user))],
                },
            }
        )
        patch.append({"id": "action-cards", "config": {"enabled": False}})
        if row["team"]:
            patch.append({"id": "agent-team", "config": {"defaultEnabled": True}})
        provider_type = str(cfg.get("provider_type") or "deepseek")
        entries = _model_entries(cfg, provider_type)
        retry = _retry_policy_patch(cfg)
        if provider_type == "openai":
            provider_cfg: dict[str, Any] = {
                "displayName": "H2Agent OpenAI Compatible",
                "api": "openai-completions",
                "apiKeyEnv": "H2AGENT_LLM_KEY",
                "baseURL": cfg["base_url"],
                "models": _openai_model_patches(entries),
            }
            if retry is not None:
                provider_cfg["retryPolicy"] = retry
            patch.append(
                {"id": "llm-pi-ai", "config": {"providers": {"h2agent-openai": provider_cfg}}}
            )
        else:
            deepseek_cfg: dict[str, Any] = {"models": _deepseek_model_patches(entries)}
            if retry is not None:
                deepseek_cfg["retryPolicy"] = retry
            patch.append({"id": "llm-deepseek", "config": deepseek_cfg})
        plugins_mod = None
        try:
            plugins_mod = ctx.module.load_module("h2agent/admin/plugins")
        except Exception:  # noqa: BLE001 - fake ctx in unit tests / early bootstrap
            plugins_mod = None
        try:
            lane_mcp_servers = (
                plugins_mod.mcp_servers_for_user(ctx, user, role)
                if plugins_mod is not None
                else []
            )
        except Exception:  # noqa: BLE001 - fall back to legacy per-user settings
            lane_mcp_servers = []
        if not lane_mcp_servers:
            lane_mcp_servers = [
                dict(item)
                for item in (home.user_settings(ctx, user).get("mcp_servers") or [])
                if isinstance(item, dict) and item.get("enabled", True)
            ]
        for srv in lane_mcp_servers:
            if not isinstance(srv, dict) or not srv.get("enabled", True):
                continue
            sname = str(srv.get("server_name") or "").strip()
            transport = str(srv.get("transport") or "stdio")
            if not sname:
                continue
            if transport == "streamable-http":
                scfg = {
                    "serverName": sname,
                    "transport": "streamable-http",
                    "url": str(srv.get("url") or ""),
                    "failOnStartupError": False,
                    "startupTimeoutMs": 15000,
                }
            else:
                scfg = {
                    "serverName": sname,
                    "transport": "stdio",
                    "command": str(srv.get("command") or ""),
                    "args": [str(item) for item in (srv.get("args") or [])],
                    "failOnStartupError": False,
                    "startupTimeoutMs": 15000,
                }
                srv_env = srv.get("env") if isinstance(srv.get("env"), dict) else {}
                if srv_env:
                    scfg["env"] = {str(key): str(value) for key, value in srv_env.items()}
                for src_key, dst_key in (
                    ("startup_timeout_ms", "startupTimeoutMs"),
                    ("tool_call_timeout_ms", "toolCallTimeoutMs"),
                ):
                    value = srv.get(src_key)
                    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                        scfg[dst_key] = value
                if srv.get("tool_loading") in {"eager", "on-demand"}:
                    scfg["toolLoading"] = srv["tool_loading"]
            patch.append(
                {
                    "insert": [
                        {
                            "id": "mcp-custom-" + sname,
                            "name": "@deepseek-ai/dsh-mcp-client",
                            "config": scfg,
                        }
                    ]
                }
            )
        patch_path = folder / f"patch-{uuid.uuid4().hex[:10]}.json"
        patch_path.write_text(
            json.dumps(patch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        paths: list[Path] = []
        try:
            sessions_mod = ctx.module.load_module("h2agent/admin/sessions")
            patch_fn = getattr(sessions_mod, "preset_patch_path", None)
            preset_patch = (
                patch_fn(ctx, user, str(row["preset"])) if callable(patch_fn) else ""
            )
        except Exception:  # noqa: BLE001 - plugin preset patch is optional
            preset_patch = ""
        if preset_patch and Path(preset_patch).is_file():
            dst = folder / (str(row["preset"]) + ".patch.yml")
            try:
                dst.write_text(Path(preset_patch).read_text(encoding="utf-8"), encoding="utf-8")
                paths.append(dst)
            except OSError:
                pass
        paths.append(patch_path)
        if self._subagent_provider_ready(home, ctx, user):
            provider_patch = self._subagent_provider_patch(
                ctx, user, folder, paths, row, cfg, home
            )
            if provider_patch is not None:
                paths.append(provider_patch)
        return paths

    def _subagent_provider_ready(self, home: Any, ctx: Any, user: str) -> bool:
        """# profile 是否装有 dsh-sdk 子代理 provider。Check provider presence."""
        try:
            checker = getattr(home, "subagent_provider_ready", None)
            return bool(checker(ctx, user)) if callable(checker) else False
        except Exception:  # noqa: BLE001 - optional feature must not break lanes
            return False

    def _subagent_provider_patch(
        self,
        ctx: Any,
        user: str,
        folder: Path,
        child_patches: list[Path],
        row: dict[str, Any],
        cfg: dict[str, Any],
        home: Any,
    ) -> Path | None:
        """# 生成 dsh-sdk provider/工具与自动路由说明的 lane patch。Write provider patch."""
        try:
            provider_id = str(cfg.get("provider_id") or "")
            model = str(row.get("model") or cfg.get("model") or "")
            if not provider_id or not model:
                return None
            provider_type = str(cfg.get("provider_type") or "deepseek")
            dsh_home = str(home.user_home(ctx, user).resolve())
            guard_config = str(home.guard_config_path(ctx, user).resolve())
            guidance_text = SUBAGENT_ROUTING_GUIDANCE
            try:
                longrun_guidance = ctx.module.load_module(
                    "h2agent/admin/longrun"
                ).guidance.build_guidance(
                    str(home.h2(ctx)), str(home.project_dir(ctx))
                )
                if longrun_guidance:
                    guidance_text = SUBAGENT_ROUTING_GUIDANCE + "\n\n" + longrun_guidance
            except Exception:  # noqa: BLE001 - long-run guidance is optional
                guidance_text = SUBAGENT_ROUTING_GUIDANCE
            children = [str(item.resolve()) for item in child_patches]
            env_lines = [
                "          H2AGENT_DSH_RUNTIME_LAUNCH: !!js process.env.H2AGENT_DSH_RUNTIME_LAUNCH",
                "          H2AGENT_GUARD_CONFIG: " + json.dumps(guard_config, ensure_ascii=False),
                '          H2AGENT_AGENT_PORT: "0"',
                '          H2AGENT_AGENT_TOKEN: ""',
            ]
            if provider_type == "deepseek":
                env_lines.append("          DEEPSEEK_API_KEY: !!js process.env.DEEPSEEK_API_KEY")
                base_url = str(cfg.get("base_url") or "")
                if base_url:
                    env_lines.append(
                        "          DEEPSEEK_BASE_URL: " + json.dumps(base_url, ensure_ascii=False)
                    )
            else:
                env_lines.append("          H2AGENT_LLM_KEY: !!js process.env.H2AGENT_LLM_KEY")
            lines = [
                "- insert:",
                "    - id: " + json.dumps("h2agent-subagent-dsh-sdk"),
                "      name: " + json.dumps("@deepseek-ai/dsh-subagent-dsh-sdk"),
                "      config:",
                "        providerName: " + json.dumps("dsh-sdk"),
                "        profile: " + json.dumps("sdk-preset"),
                "        dshHome: " + json.dumps(dsh_home, ensure_ascii=False),
                "        provider: " + json.dumps(provider_id, ensure_ascii=False),
                "        model: " + json.dumps(model, ensure_ascii=False),
                "        patches:",
                *["          - " + json.dumps(item, ensure_ascii=False) for item in children],
                "        env:",
                *env_lines,
                "    - id: " + json.dumps("h2agent-tool-subagent-process"),
                "      name: " + json.dumps("@deepseek-ai/dsh-tool-subagent"),
                "      config:",
                "        provider: " + json.dumps("dsh-sdk"),
                "        toolName: " + json.dumps("subagent_process"),
                '        maxDepth: "provider-managed"',
                "    - id: " + json.dumps("h2agent-subagent-guidance"),
                "      name: " + json.dumps("h2agent-subagent-guidance"),
                "      config:",
                "        text: "
                + json.dumps(guidance_text, ensure_ascii=False),
            ]
            target = folder / f"subagent-{uuid.uuid4().hex[:10]}.patch.yml"
            target.write_text(chr(10).join(lines) + chr(10), encoding="utf-8")
            return target
        except Exception:  # noqa: BLE001 - optional feature must not break lanes
            return None
