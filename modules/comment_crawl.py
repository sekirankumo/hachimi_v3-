# ================================================================
# modules/comment_crawl.py — B站评论异步爬取（含 WBI 签名）
# 用法: from modules.comment_crawl import crawl_comments_batch
#
# 注意: 此文件为公开版接口存根，不含具体实现
# ================================================================

from typing import Dict, List


async def crawl_comments_batch(video_list: List[Dict],
                                concurrency: int = 5,
                                max_page: int = 5) -> Dict[str, Dict]:
    """
    并发批量爬取评论

    参数:
        video_list:   视频信息列表，每项需包含 bvid 和 aid 字段
        concurrency:  并发数（信号量控制，避免风控）
        max_page:     每个视频最多爬取页数

    返回:
        {bvid: {"count": N, "comments": [{"rpid":..., "content":..., "like":..., ...}, ...]}, ...}
    """
    raise NotImplementedError("Comment crawling not included in public release.")
