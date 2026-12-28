"""
# h2agent 主目录/运行时服务组合 / h2agent home/runtime service composition

由 LayoutMixin、WorkspacesMixin、RuntimeMixin、ProfileMixin 组合出 Home（单例），不新增状态；
原 admin/home.py 的全部方法与行为保持不变。
Composes Home (singleton) from LayoutMixin, WorkspacesMixin, RuntimeMixin and ProfileMixin with
no new state; every original admin/home.py method and behavior is preserved.

Author: Schear.kai
Email: schear.kai@gmail.com
"""

from __future__ import annotations

from .layout import LayoutMixin
from .profile import ProfileMixin
from .runtime import RuntimeMixin
from .workspaces import WorkspacesMixin


class Home(LayoutMixin, WorkspacesMixin, RuntimeMixin, ProfileMixin):
    """# h2agent 主目录/运行时服务（单例）。h2agent home/runtime service (singleton)."""
