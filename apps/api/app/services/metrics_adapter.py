"""Platform metrics adapters.

Compliance boundary (do not cross):
- No logged-in scraping, no simulated-login distribution tools, no cookie reuse.
- Account metrics come from: (1) manual entry / CSV import (works today),
  (2) official platform APIs once the account qualifies (adapter stubs below),
  (3) browser-assisted import: user opens the official creator center,
  exports/copies the numbers, and pastes CSV into the ops page.
- Public hot lists (trend radar) are fetched without any login state.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class AdapterStatus:
    platform: str
    mode: str  # manual | official_api | browser_assisted
    configured: bool
    note: str


class OfficialApiAdapter:
    """Stub for Douyin/Xiaohongshu official open-platform metrics.

    Ordinary creator accounts do not get general metrics/publishing APIs.
    When the account gains eligibility, implement fetch() with the official
    SDK/endpoints and store rows via ops.upsert_metric(source='adapter').
    """

    def __init__(self, platform: str, access_token: str = ""):
        self.platform = platform
        self.access_token = access_token

    def status(self) -> AdapterStatus:
        return AdapterStatus(
            platform=self.platform,
            mode="official_api",
            configured=bool(self.access_token),
            note="未配置官方接口令牌；普通创作者账号暂无通用数据接口，先用手动/CSV/浏览器辅助导入。",
        )

    def fetch(self) -> list[dict]:
        raise NotImplementedError(
            "official metrics API not configured for this account"
        )


def adapter_statuses() -> list[dict]:
    return [
        {"platform": "douyin", "mode": "manual", "configured": True,
         "note": "手动录入 / CSV 导入可用"},
        {"platform": "xiaohongshu", "mode": "manual", "configured": True,
         "note": "手动录入 / CSV 导入可用"},
        vars(OfficialApiAdapter("douyin").status()),
        vars(OfficialApiAdapter("xiaohongshu").status()),
        {"platform": "both", "mode": "browser_assisted", "configured": True,
         "note": "在官方创作者中心导出数据后粘贴 CSV 到运营驾驶舱导入"},
    ]
