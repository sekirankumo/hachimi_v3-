# ================================================================
# steps/step1_crawl.py — 步骤1：视频元数据爬取
# 独立运行: python steps/step1_crawl.py
# 输出: {prefix}_step1_metadata.json
# 包含：搜索→详情→三种补正因子计算
#
# 注意: 此文件为公开版接口存根，不含具体实现
# ================================================================

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def run(output_path: str = None) -> list:
    """
    执行步骤1：视频元数据爬取

    流程：
        1. 按关键词搜索视频（支持 OR/AND 模式，通过 config.KEYWORD_MODE 控制）
        2. 并发获取每个视频的完整详情（播放/弹幕/评论/收藏等）
        3. 计算三种补正因子（弹幕/补档/推荐）
        4. 保存结果到 JSON

    参数:
        output_path: 自定义输出路径，None 则使用 config 中的默认路径

    返回:
        视频元数据列表，每项字段包括：
        bvid, aid, title, owner_name, pubdate, duration, view_count,
        danmaku_count, reply_count, favorite_count, coin_count,
        share_count, like_count, honors, cid,
        danmaku_judge, backup_judge, recommend_judge
    """
    raise NotImplementedError("Video crawling not included in public release.")


if __name__ == "__main__":
    data = run()
    print(f"\n步骤1完成，共 {len(data)} 个视频")
