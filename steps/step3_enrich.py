# ================================================================
# steps/step3_enrich.py — 步骤3：深度分析（评论/弹幕/LLM/Embedding）
# 独立运行: python steps/step3_enrich.py
# 输入: {prefix}_selected.csv（人工筛选后，只读前 TOP_N_SELECTED 行）
# 输出: {prefix}_step3_enriched.json
# ================================================================

import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd

from modules.comment_crawl import crawl_comments_batch
from modules.danmaku_crawl import crawl_danmaku_batch
from modules.llm_analyze import analyze_batch
from modules.embedding import build_embeddings
from modules.progress import log_info, log_warn, log_error, step_banner
from config import (
    TOP_N_SELECTED, COMMENT_CONCURRENCY, DANMAKU_CONCURRENCY,
    LLM_CONCURRENCY, get_output_path, SELECTED_FILENAME, STEP3_FILENAME, OUTPUT_DIR
)

# 从 CSV 行映射到结构化视频字典的字段映射
_CSV_TO_VIDEO_FIELDS = {
    "bvid":           "bvid",
    "title":          "title",
    "owner_name":     "owner_name",
    "pubdate":        "pubdate",
    "duration":       "duration",
    "view_count":     "view_count",
    "danmaku_count":  "danmaku_count",
    "reply_count":    "reply_count",
    "share_count":    "share_count",
    "like_count":     "like_count",
    "coin_count":     "coin_count",
    "favorite_count": "favorite_count",
    "cover_url":      "cover_url",
    "keywords":       "keywords",
    "tname":          "tname",
    "aid":            "aid",
    "cid":            "cid",
    "danmaku_judge":  "danmaku_judge",
    "backup_judge":   "backup_judge",
    "recommend_judge":"recommend_judge",
    "最终点数":        "coarse_score",
    "粗排名":          "coarse_rank",
}


def _load_selected_csv(csv_path: str, top_n: int) -> list:
    """
    读取人工筛选后的 CSV，只取前 top_n 行有效数据

    参数:
        csv_path: 筛选后的 CSV 文件路径
        top_n:    最多读取的视频数量

    返回:
        视频信息字典列表
    """
    if not os.path.exists(csv_path):
        log_warn(f"筛选文件不存在: {csv_path}")
        return []

    df = pd.read_csv(csv_path, encoding="utf-8-sig")

    # 过滤掉 bvid 为空的行
    if "bvid" in df.columns:
        df = df[df["bvid"].notna() & (df["bvid"].str.strip() != "")]
    else:
        log_warn("CSV缺少 bvid 列")
        return []

    # 只取前 top_n 行
    df = df.head(top_n).reset_index(drop=True)
    log_info(f"从筛选文件读取 {len(df)} 个视频（限制 Top {top_n}）")

    videos = []
    for _, row in df.iterrows():
        v = {}
        for csv_col, video_key in _CSV_TO_VIDEO_FIELDS.items():
            if csv_col in row:
                val = row[csv_col]
                # 将 NaN 转为合适的默认值
                if pd.isna(val):
                    val = 0 if video_key in {"view_count", "duration", "danmaku_count",
                                              "reply_count", "share_count", "like_count",
                                              "coin_count", "favorite_count", "aid", "cid"} else ""
                v[video_key] = val
        # 确保 aid 是整数
        try:
            v["aid"] = int(float(str(v.get("aid", 0) or 0)))
        except (ValueError, TypeError):
            v["aid"] = 0
        videos.append(v)

    return videos


def _load_existing_results(output_path: str) -> dict:
    """加载已有的步骤3输出，用于断点续传（按 bvid 索引）"""
    if not os.path.exists(output_path):
        return {}
    try:
        with open(output_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        existing = {item["video"]["bvid"]: item for item in data if item.get("video", {}).get("bvid")}
        log_info(f"已有步骤3结果: {len(existing)} 个视频（断点续传）")
        return existing
    except Exception as e:
        log_warn(f"读取已有步骤3结果失败: {e}")
        return {}


async def run_async(input_path: str = None, output_path: str = None) -> list:
    """
    执行步骤3（异步版本）：深度分析

    流程：
        1. 读取人工筛选 CSV（前 TOP_N_SELECTED 行）
        2. 断点续传：跳过已处理的视频
        3. 并发爬取评论 + 弹幕
        4. 并发 LLM 分析（含熔断）
        5. 批量生成 Embedding 向量
        6. 保存结果 JSON
    """
    step_banner(3, 4, "深度分析（评论/弹幕/LLM/Embedding）")

    if input_path is None:
        input_path = get_output_path(SELECTED_FILENAME)
    if output_path is None:
        output_path = get_output_path(STEP3_FILENAME)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # ── 读取筛选列表 ─────────────────────────────────────────────
    video_list = _load_selected_csv(input_path, TOP_N_SELECTED)
    if not video_list:
        log_warn(f"筛选文件为空或不存在，请先运行步骤2并完成人工筛选: {input_path}")
        return []

    # ── 断点续传：跳过已处理的视频 ──────────────────────────────
    existing = _load_existing_results(output_path)
    todo = [v for v in video_list if v.get("bvid", "") not in existing]
    log_info(f"待处理: {len(todo)} 个（已有: {len(existing)} 个，跳过）")

    if not todo:
        log_info("所有视频已处理，直接使用已有结果")
        return list(existing.values())

    # ── 并发爬取评论 ─────────────────────────────────────────────
    log_info("开始爬取评论...")
    comment_map = await crawl_comments_batch(todo, concurrency=COMMENT_CONCURRENCY)

    # ── 并发爬取弹幕 ─────────────────────────────────────────────
    log_info("开始爬取弹幕...")
    danmaku_map = await crawl_danmaku_batch(todo, concurrency=DANMAKU_CONCURRENCY)

    # ── 组装评论+弹幕数据 ────────────────────────────────────────
    enriched = []
    for v in todo:
        bvid = v.get("bvid", "")
        enriched.append({
            "video":   v,
            "comment": comment_map.get(bvid, {"count": 0, "comments": []}),
            "danmaku": danmaku_map.get(bvid, {"danmaku": []}),
        })

    # ── LLM 分析 ─────────────────────────────────────────────────
    log_info("开始 LLM 舆情分析...")
    llm_results = await analyze_batch(enriched, concurrency=LLM_CONCURRENCY)

    # ── Embedding 向量生成 ───────────────────────────────────────
    log_info("开始生成 Embedding 向量...")
    final_new = build_embeddings(llm_results)

    # ── 合并新旧结果 ─────────────────────────────────────────────
    # 将新结果加入 existing
    for item in final_new:
        bvid = item.get("video", {}).get("bvid", "")
        if bvid:
            existing[bvid] = item

    # 按原始筛选顺序排列（保留粗排顺序）
    ordered_bvids = [v.get("bvid", "") for v in video_list]
    final_list = [existing[bv] for bv in ordered_bvids if bv in existing]

    # ── 保存结果 ─────────────────────────────────────────────────
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(final_list, f, ensure_ascii=False, indent=2)

    valid_count = sum(
        1 for item in final_list
        if item.get("comment_summarize", {}).get("is_valid_target", False)
    )
    log_info(f"步骤3完成：{len(final_list)} 个视频 | 有效目标: {valid_count} 个 → {output_path}")
    return final_list


def run(input_path: str = None, output_path: str = None) -> list:
    """步骤3同步入口（供 main_analyze.py 调用）"""
    return asyncio.run(run_async(input_path, output_path))


# ── 独立运行入口 ──────────────────────────────────────────────────
if __name__ == "__main__":
    results = run()
    print(f"\n步骤3完成，共 {len(results)} 个视频")
    if results:
        sample = results[0]
        bvid = sample.get("video", {}).get("bvid", "")
        is_valid = sample.get("comment_summarize", {}).get("is_valid_target", False)
        has_emb = sample.get("embedding") is not None
        print(f"示例: {bvid} | 有效目标={is_valid} | 有Embedding={has_emb}")
