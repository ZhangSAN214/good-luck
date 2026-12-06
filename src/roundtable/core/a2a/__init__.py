"""和别家 agent 互通（A2A 协议，docs/A2A.md）。现在只有名片；默认关。"""

from .card import WELL_KNOWN, build_card

__all__ = ["WELL_KNOWN", "build_card"]
