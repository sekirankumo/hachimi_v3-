# ================================================================
# train_manager.py — XGBoost 训练数据增量管理与模型重训练
# 独立运行: python train_manager.py
# 功能：检测 train_data_meta.csv 新增条目 → 只爬取新增视频的评论/弹幕
#       → LLM分析 → Embedding → 重训练 XGBoost
# 注意：训练数据只会增加不会减少，已训练的部分不重复爬取
# ================================================================

import asyncio
import json
import os
import sys

import pandas as pd

from modules.bilibili_api import BilibiliAPI
from modules.comment_crawl import crawl_comments_batch
from modules.danmaku_crawl import crawl_danmaku_batch
from modules.llm_analyze import analyze_batch
from modules.embedding import build_embeddings
from modules.xgb_ranker import (
    train_model, load_trained_bvids, save_trained_bvids,
    load_model, XGB_MODEL_PATH
)
from modules.progress import log_info, log_warn, log_error, phase_banner
from config import (
    TRAIN_DATA_META_PATH, XGB_TRAINED_BV_PATH, XGB_FEATURE_MODE,
    COMMENT_CONCURRENCY, DANMAKU_CONCURRENCY, LLM_CONCURRENCY,
    FRESHNESS_REFERENCE_TIME, FRESHNESS_TABLE_PATH,
)

# 增量训练数据缓存文件（存储所有历史 embedding + score）
TRAIN_EMBEDDINGS_PATH = os.path.join(
    os.path.dirname(XGB_MODEL_PATH), "train_embeddings.json"
)


def load_train_meta() -> pd.DataFrame:
    """
    加载 train_data_meta.csv
    字段：bv, title, uploader, view, duration, danmaku_count,
          upload_time, like, coin, favorite, comment_count, share, freshness, score
    """
    if not os.path.exists(TRAIN_DATA_META_PATH):
        log_warn(f"训练数据文件不存在: {TRAIN_DATA_META_PATH}")
        return pd.DataFrame()
    df = pd.read_csv(TRAIN_DATA_META_PATH, encoding="utf-8-sig")
    log_info(f"训练数据加载: {len(df)} 条记录")
    return df


def _meta_row_to_video(row: pd.Series) -> dict:
    """将训练数据 CSV 行转换为视频信息字典（供评论/弹幕爬取使用）"""
    return {
        "bvid":          str(row.get("bv", "")),
        "title":         str(row.get("title", "")),
        "owner_name":    str(row.get("uploader", "")),
        "pubdate":       str(row.get("upload_time", "")),
        "duration":      int(float(row.get("duration", 0) or 0)),
        "view_count":    int(float(row.get("view", 0) or 0)),
        "danmaku_count": int(float(row.get("danmaku_count", 0) or 0)),
        "like_count":    int(float(row.get("like", 0) or 0)),
        "coin_count":    int(float(row.get("coin", 0) or 0)),
        "favorite_count":int(float(row.get("favorite", 0) or 0)),
        "reply_count":   int(float(row.get("comment_count", 0) or 0)),
        "share_count":   int(float(row.get("share", 0) or 0)),
        # freshness 直接使用 CSV 中的值（已预计算）
        "freshness":     float(row.get("freshness", 1.0) or 1.0),
        "aid":           0,   # 训练数据无 aid，评论爬取时需要
        "cid":           0,
    }


def load_train_embeddings() -> list:
    """加载已生成的训练 embedding 数据"""
    if not os.path.exists(TRAIN_EMBEDDINGS_PATH):
        return []
    with open(TRAIN_EMBEDDINGS_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    log_info(f"已有训练 embedding: {len(data)} 条")
    return data


def save_train_embeddings(data: list):
    """保存训练 embedding 数据"""
    os.makedirs(os.path.dirname(TRAIN_EMBEDDINGS_PATH), exist_ok=True)
    with open(TRAIN_EMBEDDINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    log_info(f"训练 embedding 已保存: {len(data)} 条 → {TRAIN_EMBEDDINGS_PATH}")


async def _enrich_new_videos(new_videos: list) -> list:
    """
    对新增视频进行完整的深度分析（评论+弹幕+LLM+Embedding）

    注意：train_data_meta.csv 中没有 aid，评论爬取需要先通过 BV 获取 aid
    若获取失败则跳过评论爬取（弹幕通过 bvid 直接获取，不受影响）
    """
    log_info(f"开始对 {len(new_videos)} 个新增视频进行深度分析...")

    # 尝试通过 BV 获取 aid（B站详情页包含 aid）
    api = BilibiliAPI()
    log_info("获取新增视频 aid（用于评论爬取）...")
    for v in new_videos:
        bvid = v.get("bvid", "")
        if bvid and not v.get("aid"):
            detail = api.get_video_detail(bvid)
            if detail:
                v["aid"] = detail.get("aid", 0)
                if not v.get("cid"):
                    v["cid"] = detail.get("cid", 0)

    # 爬取评论
    comment_map = await crawl_comments_batch(new_videos, concurrency=COMMENT_CONCURRENCY)
    # 爬取弹幕
    danmaku_map = await crawl_danmaku_batch(new_videos, concurrency=DANMAKU_CONCURRENCY)

    # 组装
    enriched = []
    for v in new_videos:
        bvid = v.get("bvid", "")
        enriched.append({
            "video":   v,
            "comment": comment_map.get(bvid, {"count": 0, "comments": []}),
            "danmaku": danmaku_map.get(bvid, {"danmaku": []}),
        })

    # LLM 分析
    llm_results = await analyze_batch(enriched, concurrency=LLM_CONCURRENCY)

    # Embedding
    final = build_embeddings(llm_results)
    return final


async def run_async(force_retrain: bool = False):
    """
    增量训练主流程（异步）

    参数:
        force_retrain: True=无论数据是否变化都重新训练
    """
    phase_banner("XGBoost 训练数据管理与增量训练")

    # ── 1. 加载训练元数据 ────────────────────────────────────────
    meta_df = load_train_meta()
    if meta_df.empty:
        log_warn("训练数据为空，退出")
        return

    all_bvids = set(meta_df["bv"].dropna().astype(str).tolist())

    # ── 2. 检测新增 BV 号 ────────────────────────────────────────
    trained_bvids = load_trained_bvids(XGB_TRAINED_BV_PATH)
    new_bvids     = all_bvids - trained_bvids

    if not new_bvids and not force_retrain:
        log_info(f"训练数据无变化（共{len(all_bvids)}条，已训练{len(trained_bvids)}条），模型无需更新")
        return

    log_info(f"检测到 {len(new_bvids)} 个新增BV号，开始增量处理...")

    # ── 3. 对新增视频进行深度分析 ────────────────────────────────
    existing_embeddings = load_train_embeddings()

    if new_bvids:
        new_rows = meta_df[meta_df["bv"].astype(str).isin(new_bvids)]
        new_videos = [_meta_row_to_video(row) for _, row in new_rows.iterrows()]

        new_enriched = await _enrich_new_videos(new_videos)

        # 将新增数据转为训练格式（embedding + score）
        bv_to_score = dict(zip(meta_df["bv"].astype(str), meta_df["score"]))
        for item in new_enriched:
            bvid  = item.get("video", {}).get("bvid", "")
            score = bv_to_score.get(bvid, None)
            if score is not None and item.get("embedding"):
                existing_embeddings.append({
                    "bvid":      bvid,
                    "embedding": item["embedding"],
                    "score":     float(score),
                })

        # 更新已训练记录
        trained_bvids.update(new_bvids)
        save_trained_bvids(trained_bvids, XGB_TRAINED_BV_PATH)
        save_train_embeddings(existing_embeddings)

    # ── 4. 重新训练模型 ──────────────────────────────────────────
    log_info(f"开始训练 XGBoost 模型（共 {len(existing_embeddings)} 条训练样本）...")

    # 将 embedding dict 转为训练格式
    train_items = [
        {"embedding": item["embedding"], "score": item["score"]}
        for item in existing_embeddings
        if item.get("embedding") and item.get("score") is not None
    ]

    if len(train_items) < 5:
        log_warn(f"有效训练样本不足（{len(train_items)}条），至少需要5条，跳过训练")
        return

    model = train_model(train_items, mode=XGB_FEATURE_MODE, save_path=XGB_MODEL_PATH)
    if model:
        log_info("XGBoost 模型训练完成")
    else:
        log_error("模型训练失败")


def run(force_retrain: bool = False):
    """同步入口"""
    asyncio.run(run_async(force_retrain=force_retrain))


# ── 独立运行入口 ──────────────────────────────────────────────────
if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="XGBoost 训练数据管理")
    parser.add_argument("--force", action="store_true", help="强制重新训练（即使数据无变化）")
    args = parser.parse_args()
    run(force_retrain=args.force)
