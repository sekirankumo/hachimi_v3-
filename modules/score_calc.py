# ================================================================
# modules/score_calc.py — 粗排分数计算（SQL逻辑Python化）
# 用法: from modules.score_calc import calc_scores
# 完整还原 数据分析_2(新鲜度优化版）.sql 中的评分流水线
# ================================================================

import numpy as np
import pandas as pd
from typing import List, Dict
from modules.progress import log_info, log_warn
from config import FRESHNESS_REFERENCE_TIME, FRESHNESS_TABLE_PATH


def _log_minmax(series: pd.Series) -> pd.Series:
    """
    对列执行 log(x+1) 变换后 min-max 归一化，返回 [0,1] 区间值
    对应 SQL: (log(x+1) - min) / (max - min)
    若 max == min，返回全0（避免除零）
    """
    logged = np.log1p(series.clip(lower=0))
    lo, hi = logged.min(), logged.max()
    if hi - lo < 1e-9:
        return pd.Series(np.zeros(len(series)), index=series.index)
    return (logged - lo) / (hi - lo)


def _minmax(series: pd.Series) -> pd.Series:
    """对列执行 min-max 归一化，返回 [0,1] 区间值"""
    lo, hi = series.min(), series.max()
    if hi - lo < 1e-9:
        return pd.Series(np.zeros(len(series)), index=series.index)
    return (series - lo) / (hi - lo)


def calc_scores(videos: List[Dict]) -> pd.DataFrame:
    """
    对全量视频列表进行粗排评分，完整复现 SQL 流水线

    评分公式：
        热度 = 310 × MinMax( (gf_评论数 + gf_转发数 + gf_弹幕密度) / 3 × log(播放量+1) )
        质量 = 160 × (gf_点赞数 + 2×gf_投币数 + 3×gf_收藏数) / 6
        最终点数 = (热度 + 质量) × 新鲜度 × 哈气补正 × 推荐补正 × 补档补正

    注意：
        - 热度和质量中的 gf_ 变量是基于当批全量数据的归一化值
        - 必须所有视频一起计算，不能逐条

    参数:
        videos: 各元素至少包含以下字段：
                bvid, title, pubdate, duration, view_count, danmaku_count,
                reply_count, share_count, like_count, coin_count, favorite_count,
                danmaku_judge, backup_judge, recommend_judge

    返回:
        DataFrame，包含所有原始字段 + 新鲜度/热度/质量/最终点数/粗排名
    """
    from modules.freshness import get_freshness

    if not videos:
        return pd.DataFrame()

    df = pd.DataFrame(videos)
    log_info(f"开始粗排计算，共 {len(df)} 个视频")

    # ── 过滤播放量不足的视频 ─────────────────────────────────────
    from config import MIN_VIEW_COUNT
    before = len(df)
    df = df[df["view_count"] >= MIN_VIEW_COUNT].copy()
    log_info(f"过滤播放量 < {MIN_VIEW_COUNT}：剩余 {len(df)}/{before} 个")

    if df.empty:
        log_warn("过滤后视频列表为空，请检查爬取结果或 MIN_VIEW_COUNT 设置")
        return df

    # ── 确保数值列类型正确 ───────────────────────────────────────
    num_cols = ["view_count", "danmaku_count", "reply_count", "share_count",
                "like_count", "coin_count", "favorite_count", "duration"]
    for col in num_cols:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(float)
        else:
            df[col] = 0.0

    # ── 计算新鲜度 ───────────────────────────────────────────────
    # 通过查表获取每个视频的新鲜度值
    def _get_freshness(row):
        pub = str(row.get("pubdate", "")).strip()
        if not pub:
            return 1.0
        return get_freshness(pub, FRESHNESS_REFERENCE_TIME, FRESHNESS_TABLE_PATH)

    log_info("计算新鲜度...")
    df["新鲜度"] = df.apply(_get_freshness, axis=1)

    # ── 计算弹幕密度（弹幕数/时长，时长为0时置0） ───────────────
    df["弹幕密度"] = df.apply(
        lambda r: r["danmaku_count"] / r["duration"] if r["duration"] > 0 else 0.0,
        axis=1
    )

    # ── 热度计算（对应 SQL rd → rd2 流程） ──────────────────────
    # 第一步：log归一化三个字段
    gf_reply   = _log_minmax(df["reply_count"])    # gf评论数
    gf_share   = _log_minmax(df["share_count"])    # gf转发数
    gf_danmaku = _log_minmax(df["弹幕密度"])        # gf弹幕密度

    # 第二步：组合 × log(播放量+1)，再整体归一化
    raw_heat = (gf_reply + gf_share + gf_danmaku) / 3.0 * np.log1p(df["view_count"])
    df["热度"] = (310 * _minmax(raw_heat)).round(3)

    # ── 质量计算（对应 SQL zl → zl2 流程） ──────────────────────
    gf_like = _log_minmax(df["like_count"])     # gf点赞数
    gf_coin = _log_minmax(df["coin_count"])     # gf投币数
    gf_fav  = _log_minmax(df["favorite_count"]) # gf收藏数

    df["质量"] = (160 * (gf_like + 2 * gf_coin + 3 * gf_fav) / 6).round(3)

    # ── 确保补正因子存在 ─────────────────────────────────────────
    for col, default in [("danmaku_judge", 1.0), ("backup_judge", 1.0), ("recommend_judge", 1.0)]:
        if col not in df.columns:
            df[col] = default

    # ── 最终点数 ─────────────────────────────────────────────────
    df["最终点数"] = (
        (df["热度"] + df["质量"])
        * df["新鲜度"]
        * df["danmaku_judge"]
        * df["backup_judge"]
        * df["recommend_judge"]
    ).round(3)

    # ── 排名 ─────────────────────────────────────────────────────
    df = df.sort_values("最终点数", ascending=False).reset_index(drop=True)
    df["粗排名"] = df.index + 1

    log_info(f"粗排完成，最高分: {df['最终点数'].max():.3f}，最低分: {df['最终点数'].min():.3f}")
    return df


# ── 独立测试 ──────────────────────────────────────────────────────
if __name__ == "__main__":
    import json
    from config import STEP1_FILENAME, get_output_path

    path = get_output_path(STEP1_FILENAME)
    with open(path, "r", encoding="utf-8") as f:
        videos = json.load(f)

    df = calc_scores(videos)
    print(df[["粗排名", "bvid", "title", "最终点数", "新鲜度", "热度", "质量"]].head(10).to_string())
