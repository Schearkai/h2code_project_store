"""
# h2agent 每用户 DSH profile 初始化 / h2agent per-user DSH profile setup

ProfileMixin：守卫共享链接刷新、donor profile 快速播种（node_modules clone + package.json 修正）、
profile 就绪标记与无 donor 时的 dsh/pnpm 安装回退。
ProfileMixin: guard copy refresh, fast donor-profile seeding (node_modules clone + package.json
fixups), readiness marker, and dsh fallback install when no donor exists.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from .common import _pkg

# profile 初始化 / 插件安装共享维护锁；ensure_profile 和后台插件任务互斥，避免 pnpm 并发写 profile。
# Shared maintenance lock: serializes ensure_profile with background plugin installs.
_MAINTENANCE_LOCK = threading.RLock()


def _provider_installed(profile_dir: Path) -> bool:
    """# 是否已装 dsh-sdk 子代理 provider。Is the DSH SDK subagent provider installed."""
    target = profile_dir / "node_modules" / "@deepseek-ai" / "dsh-subagent-dsh-sdk"
    return (target / "package.json").is_file()


def _sdk_client_installed(profile_dir: Path) -> bool:
    """# profile 是否装有带 H2agent runtime 启动补丁的 sdk-client。Is the patched SDK client installed."""
    target = profile_dir / "node_modules" / "@deepseek-ai" / "dsh-sdk-client"
    try:
        package = (target / "package.json").is_file()
        source = (target / "lib" / "index.js").read_text(encoding="utf-8")
    except OSError:
        return False
    return package and "H2AGENT_DSH_RUNTIME_LAUNCH" in source


def _guidance_installed(profile_dir: Path) -> bool:
    """# profile 是否装有子代理路由指引宿主插件。Is the routing guidance host plugin installed."""
    target = profile_dir / "node_modules" / "h2agent-subagent-guidance"
    try:
        package = (target / "package.json").is_file()
        source = (target / "lib" / "index.js").read_text(encoding="utf-8")
    except OSError:
        return False
    return package and "h2agent:subagent-routing" in source


def _sync_vendor_package(source: Path, target: Path, marker: str) -> bool:
    """# 把内置 JS 包复制进 profile node_modules（按内容校验）。Sync a vendored JS package."""
    required = ("package.json", "lib/index.js")
    if any(not (source / item).is_file() for item in required):
        return False
    try:
        unchanged = all(
            (target / item).read_bytes() == (source / item).read_bytes() for item in required
        )
    except OSError:
        unchanged = False
    if not unchanged:
        try:
            if target.is_symlink() or target.is_file():
                target.unlink()
            elif target.exists():
                shutil.rmtree(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(
                source,
                target,
                copy_function=shutil.copyfile,
                ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"),
            )
        except OSError:
            return False
    if not marker:
        return True
    try:
        return marker in (target / "lib" / "index.js").read_text(encoding="utf-8")
    except OSError:
        return False


class ProfileMixin:
    """# 每用户 DSH profile 初始化。Per-user DSH profile setup."""

    # ---------- DSH profile ----------
    def _ensure_bundled_plugins(self, ctx: Any) -> None:
        """# 确保 zip 插件已解压到 .h2/plugins（直接调用 ensure_profile 时也安全）。Ensure bundled plugins."""
        try:
            ctx.module.load_module("h2agent/admin/plugin_packages").ensure_bundled(
                self.project_dir(ctx), self.h2(ctx)
            )
        except Exception:  # noqa: BLE001 - startup will surface errors
            pass

    def _refresh_profile_guard(self, ctx: Any, profile_dir: Path) -> None:
        """# 把 profile 内 node_modules/h2agent-guard 链接到共享插件（不复制、不跑 pnpm）。Link guard."""
        self._ensure_bundled_plugins(ctx)
        src = self.plugins_dir(ctx) / _pkg().PROFILE_GUARD
        dst = profile_dir / "node_modules" / _pkg().PROFILE_GUARD
        if not src.is_dir():
            return
        link_mod = ctx.module.load_module("h2agent/admin/shared_plugin")
        link_mod.link_shared_plugin(src, dst)

    def subagent_provider_ready(self, ctx: Any, user: str) -> bool:
        """# profile 是否已安装 dsh-sdk 子代理 provider。Is the provider installed."""
        profile_dir = self.user_home(ctx, user) / "profiles" / "sdk-preset"
        return (
            _provider_installed(profile_dir)
            and _sdk_client_installed(profile_dir)
            and _guidance_installed(profile_dir)
        )

    def _ensure_sdk_client(self, ctx: Any, profile_dir: Path) -> bool:
        """# 同步内置 sdk-client（含 runtime 启动补丁）到 profile。Sync vendored SDK client."""
        source = self.project_dir(ctx) / "vendor" / "dsh-sdk-client"
        target = profile_dir / "node_modules" / "@deepseek-ai" / "dsh-sdk-client"
        return _sync_vendor_package(source, target, "H2AGENT_DSH_RUNTIME_LAUNCH")

    def _ensure_guidance(self, ctx: Any, profile_dir: Path) -> bool:
        """# 同步子代理路由指引宿主插件到 profile。Sync vendored guidance plugin."""
        source = self.project_dir(ctx) / "vendor" / "h2agent-subagent-guidance"
        target = profile_dir / "node_modules" / "h2agent-subagent-guidance"
        return _sync_vendor_package(source, target, "h2agent:subagent-routing")

    def _ensure_subagent_provider(self, ctx: Any, user: str, profile_dir: Path) -> bool:
        """# 按需安装 dsh-sdk 子代理 provider（失败不阻塞会话）。Install provider on demand."""
        if _provider_installed(profile_dir):
            return self._ensure_sdk_client(ctx, profile_dir) and self._ensure_guidance(
                ctx, profile_dir
            )
        try:
            if not (profile_dir / "package.json").is_file():
                return False
            fake = os.environ.get("H2AGENT_FAKE_ENGINE", "").strip().lower()
            if fake in {"1", "true", "yes", "on"}:
                return False
            marker_path = self.profile_marker_path(ctx, user)
            marker = _pkg()._read_json(marker_path, {})
            now = time.time()
            try:
                last = float(marker.get("subagent_sdk_attempt") or 0.0)
            except TypeError, ValueError:
                last = 0.0
            if last and now - last < 600:
                return (
                    bool(marker.get("subagent_sdk"))
                    and self._ensure_sdk_client(ctx, profile_dir)
                    and self._ensure_guidance(ctx, profile_dir)
                )
            marker["subagent_sdk_attempt"] = now
            _pkg()._write_json(marker_path, marker, 0o600)
            dsh = _pkg()._dsh_bin()
            env = os.environ.copy()
            env["DSH_HOME"] = str(self.user_home(ctx, user).resolve())
            install_home = os.environ.get("H2AGENT_INSTALL_HOME", "").strip()
            home_dir = (
                Path(install_home).expanduser() if install_home else self.user_os_home(ctx, user)
            )
            _pkg()._set_home_env(env, home_dir.resolve())
            proc = subprocess.run(
                [
                    dsh,
                    "plugin",
                    "--profile",
                    "sdk-preset",
                    "add",
                    _pkg().SUBAGENT_DSH_SDK_SPEC,
                ],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=180,
                check=False,
            )
            ok = proc.returncode == 0 and _provider_installed(profile_dir)
            if ok:
                ok = self._ensure_sdk_client(ctx, profile_dir)
            if ok:
                ok = self._ensure_guidance(ctx, profile_dir)
            marker["subagent_sdk"] = ok
            if ok:
                marker["subagent_sdk_error"] = ""
                marker["subagent_sdk_version"] = _pkg()._spec_version(_pkg().SUBAGENT_DSH_SDK_SPEC)
            else:
                marker["subagent_sdk_error"] = _pkg()._one_line(
                    proc.stderr or proc.stdout or "plugin command failed"
                )
            _pkg()._write_json(marker_path, marker, 0o600)
            return ok
        except Exception:  # noqa: BLE001 - provider is optional; sessions must still start
            return False

    def _clone_node_modules(self, src: Path, dst: Path) -> None:
        """# 快速复制 node_modules（macOS APFS clone / Linux reflink，回退 copytree）。Clone node_modules."""
        if not src.is_dir():
            raise RuntimeError("donor node_modules missing")
        if dst.is_symlink() or dst.is_file():
            dst.unlink()
        elif dst.exists():
            shutil.rmtree(dst, ignore_errors=True)
        commands: list[list[str]] = []
        if sys.platform == "darwin":
            commands.append(["cp", "-cR", str(src), str(dst)])
        elif os.name == "posix":
            commands.append(["cp", "-a", "--reflink=auto", str(src), str(dst)])
        for cmd in commands:
            try:
                proc = subprocess.run(cmd, capture_output=True, timeout=240, check=False)
                if proc.returncode == 0 and dst.is_dir():
                    return
            except Exception:  # noqa: BLE001 - fall back to shutil copy
                pass
            if dst.exists():
                shutil.rmtree(dst, ignore_errors=True)
        try:
            # Windows 的 pnpm node_modules 多为 junction/符号链接，保留链接可能因权限失败；复制展开。
            shutil.copytree(src, dst, symlinks=(os.name != "nt"))
        except OSError:
            if dst.exists():
                shutil.rmtree(dst, ignore_errors=True)
            shutil.copytree(src, dst, symlinks=False, ignore_dangling_symlinks=True)

    def _profile_donors(self, ctx: Any, user: str) -> list[tuple[str, Path]]:
        """# 已初始化可复用的 donor profile（优先 admin/system）。Initialized donor profiles."""
        users = self.h2(ctx) / "users"
        if not users.is_dir():
            return []
        found: list[tuple[str, Path]] = []
        for child in users.iterdir():
            if child.name == user or not child.is_dir():
                continue
            prof = child / "profiles" / "sdk-preset"
            if prof.is_dir() and _pkg()._profile_ready(prof):
                found.append((child.name, prof))
        found.sort(key=lambda item: (0 if item[0] in {"admin", "system"} else 1, item[0]))
        return found

    def _seed_profile_from_donor(self, ctx: Any, user: str) -> bool:
        """# 从已初始化 donor profile 秒级克隆（APFS clone），避免新用户首次 pnpm/corepack 卡住。
        Seed a fresh profile from an initialized donor (fast clone; no per-user pnpm download)."""
        donors = self._profile_donors(ctx, user)
        if not donors:
            return False
        guard_src = self.plugins_dir(ctx) / _pkg().PROFILE_GUARD
        target = self.user_home(ctx, user) / "profiles" / "sdk-preset"
        for _name, donor in donors:
            try:
                pkg = _pkg()._read_json(donor / "package.json", {})
                if not isinstance(pkg, dict):
                    pkg = {}
                deps = pkg.get("dependencies") if isinstance(pkg.get("dependencies"), dict) else {}
                deps = dict(deps)
                if guard_src.is_dir():
                    deps[_pkg().PROFILE_GUARD] = "file:" + str(guard_src)
                deps.setdefault(
                    _pkg().PROFILE_AUTO_REVIEW, _pkg()._spec_version(_pkg().AUTO_REVIEW_SPEC)
                )
                pkg["dependencies"] = deps
                pkg.setdefault("name", "dsh-profile-sdk-preset")
                pkg.setdefault("private", True)
                dsh = pkg.get("dsh") if isinstance(pkg.get("dsh"), dict) else {}
                pkg["dsh"] = dsh
                prof = dsh.get("profile") if isinstance(dsh.get("profile"), dict) else {}
                dsh["profile"] = prof
                bundles = list(prof.get("bundles") or [])
                wanted = [_pkg().PROFILE_GUARD, _pkg().PROFILE_AUTO_REVIEW]
                for name in wanted:
                    if name not in bundles:
                        bundles.append(name)
                prof["bundles"] = bundles
                target.mkdir(parents=True, exist_ok=True)
                for fname in (
                    "pnpm-workspace.yaml",
                    "pnpm-lock.yaml",
                    "cordis.yml",
                    "cordis.patch.yml",
                ):
                    src_file = donor / fname
                    if src_file.is_file():
                        shutil.copy2(src_file, target / fname)
                (target / "package.json").write_text(
                    json.dumps(pkg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
                )
                self._clone_node_modules(donor / "node_modules", target / "node_modules")
                self._refresh_profile_guard(ctx, target)
                if _pkg()._profile_ready(target):
                    return True
            except Exception:  # noqa: BLE001 - try the next donor / fall back to install
                continue
        return False

    def maintenance_lock(self) -> threading.RLock:
        """# ensure_profile 与后台插件任务的共享维护锁。Shared maintenance lock."""
        return _MAINTENANCE_LOCK

    def ensure_profile(self, ctx: Any, user: str, role: str) -> dict[str, Any]:
        """# 初始化每用户 DSH profile（串行维护，供会话线程等待）。Ensure per-user profile."""
        with _MAINTENANCE_LOCK:
            return self._ensure_profile_locked(ctx, user, role)

    def _ensure_profile_locked(self, ctx: Any, user: str, role: str) -> dict[str, Any]:
        """# ensure_profile 的实现（调用方需持维护锁）。Locked profile implementation."""
        user_home = self.user_home(ctx, user)
        marker_path = self.profile_marker_path(ctx, user)
        profile_dir = user_home / "profiles" / "sdk-preset"
        marker = _pkg()._read_json(marker_path, {})
        profile_ok = _pkg()._profile_ready(profile_dir)
        if (
            profile_dir.is_dir()
            and profile_ok
            and marker.get("profile_version") == _pkg().PROFILE_VERSION
            and marker.get("guard_version") == _pkg().GUARD_VERSION
            and marker.get("auto_review")
            and marker.get("guard")
        ):
            # 守卫插件源码可能随版本更新（含子代理回环通道）；快速路径也同步并刷新副本。
            try:
                self._sync_guard_plugin(ctx)
                self._refresh_profile_guard(ctx, profile_dir)
            except Exception:  # noqa: BLE001 - refresh is best effort
                pass
            self._ensure_subagent_provider(ctx, user, profile_dir)
            return _pkg()._read_json(marker_path, marker)
        self._sync_guard_plugin(ctx)
        self._sync_rm_shim(ctx)
        if profile_ok or self._seed_profile_from_donor(ctx, user):
            self._refresh_profile_guard(ctx, profile_dir)
            marker = {
                "profile_version": _pkg().PROFILE_VERSION,
                "guard_version": _pkg().GUARD_VERSION,
                "sdk": _pkg().SDK_VERSION,
                "auto_review": True,
                "guard": (self.plugins_dir(ctx) / "h2agent-guard" / "package.json").is_file(),
                "errors": [],
                "updated_at": _pkg()._store(ctx).now(),
            }
            _pkg()._write_json(marker_path, marker, 0o600)
            self._ensure_subagent_provider(ctx, user, profile_dir)
            return _pkg()._read_json(marker_path, marker)
        dsh = _pkg()._dsh_bin()
        env = os.environ.copy()
        env["DSH_HOME"] = str(user_home)
        install_home = os.environ.get("H2AGENT_INSTALL_HOME", "").strip()
        home_dir = Path(install_home).expanduser() if install_home else self.user_os_home(ctx, user)
        _pkg()._set_home_env(env, home_dir)
        errors: list[str] = []

        def run(args: list[str], timeout: int) -> None:
            proc = subprocess.run(
                args,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
            if proc.returncode != 0:
                detail = _pkg()._one_line(proc.stderr or proc.stdout or "plugin command failed")
                raise RuntimeError(f"{' '.join(args[-2:])}: {detail}")

        try:
            if not (profile_dir / "package.json").is_file():
                run([dsh, "--profile", "sdk-preset", "--dump-default-config"], 120)
            guard_src = self.plugins_dir(ctx) / "h2agent-guard"
            if guard_src.is_dir():
                run([dsh, "plugin", "--profile", "sdk-preset", "add", f"file:{guard_src}"], 180)
            else:
                errors.append("guard plugin source missing")
            run(
                [dsh, "plugin", "--profile", "sdk-preset", "add", _pkg().AUTO_REVIEW_SPEC],
                180,
            )
        except Exception as exc:  # noqa: BLE001 - report actionable profile error
            raise RuntimeError(f"h2agent DSH profile 初始化失败: {_pkg()._one_line(exc)}") from exc
        marker = {
            "profile_version": _pkg().PROFILE_VERSION,
            "guard_version": _pkg().GUARD_VERSION,
            "sdk": _pkg().SDK_VERSION,
            "auto_review": True,
            "guard": (self.plugins_dir(ctx) / "h2agent-guard" / "package.json").is_file(),
            "errors": errors,
            "updated_at": _pkg()._store(ctx).now(),
        }
        _pkg()._write_json(marker_path, marker, 0o600)
        self._ensure_subagent_provider(ctx, user, profile_dir)
        return _pkg()._read_json(marker_path, marker)
