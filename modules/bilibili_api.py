# ================================================================
# modules/bilibili_api.py — B站 API 封装（搜索/详情/补正判断）
# 用法: from modules.bilibili_api import BilibiliAPI
#
# 注意: 此文件为公开版接口存根，不含具体实现
# ================================================================

import os
from typing import Dict, List, Optional, Set

from modules.progress import log_info


class BilibiliAPI:
    """
    B站 API 封装，提供：
    1. 关键词搜索 → 视频基础列表
    2. 批量获取视频详细信息（并发）
    3. 三种补正因子计算（弹幕/补档/推荐）
    """

    def __init__(self, recommend_bvids: set = None):
        """
        参数:
            recommend_bvids: 推荐名单 BV 号集合（从 config.RECOMMEND_LIST_PATH 读取）
        """
        self.recommend_bvids = recommend_bvids or set()

    def search_videos(self, keyword: str, time_begin: str = None, time_end: str = None,
                      num_pages: int = 5, tids: List[int] = None) -> List[Dict]:
        """
        按关键词搜索视频，返回基础信息列表

        参数:
            keyword:    搜索关键词
            time_begin: 时间范围起始 "YYYY-MM-DD"
            time_end:   时间范围结束 "YYYY-MM-DD"
            num_pages:  爬取页数
            tids:       分区ID过滤列表（空则不限）

        返回:
            [{"bvid":..., "title":..., "owner_name":..., "view_count":..., ...}, ...]
        """
        raise NotImplementedError("Video search not included in public release.")

    def get_video_detail(self, bvid: str) -> Optional[Dict]:
        """
        同步获取单个视频的详细信息，失败返回 None

        返回字段包括: bvid, aid, title, tid, tname, description, pubdate,
                      duration, keywords, owner_mid, owner_name, view_count,
                      danmaku_count, reply_count, favorite_count, coin_count,
                      share_count, like_count, honors, cid
        """
        raise NotImplementedError("Video detail not included in public release.")

    def get_videos_detail_batch(self, basic_list: List[Dict],
                                concurrency: int = 10) -> List[Dict]:
        """
        并发批量获取视频详情

        参数:
            basic_list:  基础信息列表（至少含 bvid 字段）
            concurrency: 并发数（信号量控制）

        返回:
            详情信息列表（失败项保留基础信息，添加 _error 标记）
        """
        raise NotImplementedError("Video detail batch not included in public release.")

    def get_danmaku_judge(self, bvid: str, cid: int = 0) -> float:
        """
        弹幕补正：拉取弹幕 XML，检测关键词
        出现 DANMAKU_JUDGE_KEYWORDS 中任一词 → 返回 DANMAKU_BOOST，否则 1.0
        """
        raise NotImplementedError("Danmaku judge not included in public release.")

    def get_backup_judge(self, title: str) -> float:
        """补档补正：标题包含"补档"关键词 → BACKUP_BOOST，否则 1.0"""
        raise NotImplementedError("Backup judge not included in public release.")

    def get_recommend_judge(self, bvid: str) -> float:
        """推荐补正：BV号在推荐名单中 → RECOMMEND_BOOST，否则 1.0"""
        raise NotImplementedError("Recommend judge not included in public release.")


def load_recommend_list(path: str) -> Set[str]:
    """从文件加载推荐 BV 号集合（每行一个 BV 号）"""
    if not path or not os.path.exists(path):
        return set()
    with open(path, "r", encoding="utf-8") as f:
        bvids = {line.strip() for line in f if line.strip().startswith("BV")}
    log_info(f"推荐名单已加载: {len(bvids)} 个BV号")
    return bvids
