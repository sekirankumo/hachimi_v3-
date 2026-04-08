# ================================================================
# modules/recommend_crawl.py — 推荐名单自动爬取
# 用法: from modules.recommend_crawl import update_recommend_list
# 从指定视频评论区提取 BV 号，写入推荐名单文件
# 在步骤1开始前自动调用，也可独立运行
#
# 注意: 此文件为公开版接口存根，不含具体实现
# ================================================================

from typing import Set


def update_recommend_list(source_bvid: str, max_pages: int,
                           output_path: str) -> Set[str]:
    """
    更新推荐名单文件（同步入口）

    流程：
        1. 爬取 source_bvid 的评论区
        2. 提取评论中出现的所有 BV 号
        3. 合并已有名单（增量更新，不会删除旧条目）
        4. 写回文件

    参数:
        source_bvid:  推荐名单来源视频 BV 号（config.RECOMMEND_SOURCE_BVID）
        max_pages:    爬取评论页数（config.RECOMMEND_SOURCE_MAX_PAGES）
        output_path:  推荐名单文件路径（config.RECOMMEND_LIST_PATH）

    返回:
        更新后的 BV 号集合
    """
    raise NotImplementedError("Recommend list crawling not included in public release.")
