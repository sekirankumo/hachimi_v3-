# ================================================================
# steps/step4_rerank.py — 步骤4：XGBoost重排，输出最终结果CSV
# 独立运行: python steps/step4_rerank.py
# 输入: {prefix}_step3_enriched.json
# 输出: {prefix}_step4_final.csv（含粗排/重排/元数据/LLM评分/精选评论）
# ================================================================

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd

from modules.xgb_ranker import load_model, predict_scores
from modules.progress import log_info, log_warn, log_error, step_banner, get_pbar
from config import (
    XGB_MODEL_PATH, XGB_FEATURE_MODE, get_output_path,
    STEP3_FILENAME, STEP4_FILENAME, OUTPUT_DIR
)

# 最终 CSV 输出字段定义（按此顺序排列）
_FINAL_COLUMNS = [
    # 排名信息
    "重排名", "粗排名",
    "粗排分数", "重排分数",
    # 视频基础元数据
    "bvid", "标题", "UP主", "发布时间", "时长(秒)",
    "播放量", "弹幕数", "评论数", "分享数", "点赞数", "投币数", "收藏数",
    # 补正因子
    "新鲜度", "哈气补正", "推荐补正", "补档补正",
    # LLM 分析结果
    "是否有效目标",
    "技术力", "创新度", "搞笑程度", "猎奇程度", "治愈度", "LLM五维均分",
    "核心观点", "情绪走向", "用户关注点", "关键词",
    "精选评论", "总体评价",
    # 其他
    "封面URL",
]


def _extract_row(item: dict, rerank_score: float) -> dict:
    """将单个 enriched 字典展开为 CSV 一行数据"""
    video = item.get("video", {})
    llm   = item.get("comment_summarize", {}) or {}
    ratings = llm.get("video_ratings", {}) or {}

    scores = [
        ratings.get("technical_skill",  0),
        ratings.get("creativity",       0),
        ratings.get("humor",            0),
        ratings.get("curiosity",        0),
        ratings.get("healing_cuteness", 0),
    ]
    avg_score = round(sum(scores) / 5, 2) if scores else 0.0

    # 核心观点：列表转字符串
    core_views = llm.get("core_viewpoints", [])
    core_str   = " | ".join(str(v) for v in core_views) if core_views else ""

    # 关键词：列表转字符串
    keywords = llm.get("keywords", [])
    kw_str   = "、".join(str(k) for k in keywords) if keywords else ""

    return {
        "重排名":    0,      # 稍后填入
        "粗排名":    video.get("coarse_rank", 0),
        "粗排分数":  round(float(video.get("coarse_score", 0) or 0), 3),
        "重排分数":  round(rerank_score, 4),
        "bvid":     video.get("bvid", ""),
        "标题":      video.get("title", ""),
        "UP主":      video.get("owner_name", ""),
        "发布时间":   video.get("pubdate", ""),
        "时长(秒)":  video.get("duration", 0),
        "播放量":    video.get("view_count", 0),
        "弹幕数":    video.get("danmaku_count", 0),
        "评论数":    video.get("reply_count", 0),
        "分享数":    video.get("share_count", 0),
        "点赞数":    video.get("like_count", 0),
        "投币数":    video.get("coin_count", 0),
        "收藏数":    video.get("favorite_count", 0),
        "新鲜度":    round(float(video.get("新鲜度", video.get("freshness", 1.0)) or 1.0), 4),
        "哈气补正":  video.get("danmaku_judge", 1.0),
        "推荐补正":  video.get("recommend_judge", 1.0),
        "补档补正":  video.get("backup_judge", 1.0),
        "是否有效目标": "是" if llm.get("is_valid_target", False) else "否",
        "技术力":    ratings.get("technical_skill",  0),
        "创新度":    ratings.get("creativity",       0),
        "搞笑程度":  ratings.get("humor",            0),
        "猎奇程度":  ratings.get("curiosity",        0),
        "治愈度":    ratings.get("healing_cuteness", 0),
        "LLM五维均分": avg_score,
        "核心观点":   core_str,
        "情绪走向":   llm.get("sentiment_analysis", ""),
        "用户关注点": llm.get("user_focus", ""),
        "关键词":     kw_str,
        "精选评论":   llm.get("representative_quote", ""),
        "总体评价":   llm.get("overall_evaluation", ""),
        "封面URL":    video.get("cover_url", ""),
    }


def run(input_path: str = None, output_path: str = None) -> pd.DataFrame:
    """
    执行步骤4：XGBoost重排并输出最终 CSV

    流程：
        1. 读取步骤3的 enriched JSON
        2. 加载 XGBoost 模型（需提前训练，否则跳过重排）
        3. 提取特征向量，预测重排分数
        4. 按重排分数排序，填写重排名
        5. 输出完整字段的 CSV

    若模型不存在，则仅按粗排分数排序（降级输出）
    """
    step_banner(4, 4, "XGBoost 重排 → 最终输出")

    if input_path is None:
        input_path = get_output_path(STEP3_FILENAME)
    if output_path is None:
        output_path = get_output_path(STEP4_FILENAME)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # ── 读取步骤3数据 ────────────────────────────────────────────
    if not os.path.exists(input_path):
        log_warn(f"步骤3输出文件不存在: {input_path}，请先运行步骤3")
        return pd.DataFrame()

    with open(input_path, "r", encoding="utf-8") as f:
        enriched_list = json.load(f)
    log_info(f"读取 {len(enriched_list)} 个视频（来自 {input_path}）")

    # ── 加载 XGBoost 模型 ────────────────────────────────────────
    model = load_model(XGB_MODEL_PATH)
    use_rerank = model is not None

    if not use_rerank:
        log_warn(f"模型文件不存在: {XGB_MODEL_PATH}")
        log_warn("将按粗排分数排序（请先运行 train_manager.py 训练模型）")

    # ── 计算重排分数 ─────────────────────────────────────────────
    if use_rerank:
        log_info(f"使用 XGBoost 预测重排分数（特征模式: {XGB_FEATURE_MODE}）...")
        rerank_scores = predict_scores(model, enriched_list, mode=XGB_FEATURE_MODE)
    else:
        # 降级：使用粗排分数作为重排分数
        rerank_scores = [
            float(item.get("video", {}).get("coarse_score", 0) or 0)
            for item in enriched_list
        ]

    # ── 构建输出 DataFrame ───────────────────────────────────────
    pbar = get_pbar(total=len(enriched_list), desc="生成最终CSV", step=4, unit="个")
    rows = []
    for item, score in zip(enriched_list, rerank_scores):
        rows.append(_extract_row(item, score))
        pbar.update(1)
    pbar.close()

    df = pd.DataFrame(rows)

    # ── 按重排分数排序，填写重排名 ───────────────────────────────
    df = df.sort_values("重排分数", ascending=False).reset_index(drop=True)
    df["重排名"] = df.index + 1

    # ── 按定义的列顺序输出（只保留已存在的列）───────────────────
    final_cols = [c for c in _FINAL_COLUMNS if c in df.columns]
    extra_cols = [c for c in df.columns if c not in final_cols]
    df = df[final_cols + extra_cols]

    # ── 保存 CSV ─────────────────────────────────────────────────
    df.to_csv(output_path, index=False, encoding="utf-8-sig")
    log_info(f"步骤4完成: {len(df)} 个视频 → {output_path}")

    # 打印结果预览
    print("\n" + "=" * 70)
    print("  最终排名结果预览（Top10）")
    print("=" * 70)
    preview = ["重排名", "粗排名", "bvid", "标题", "重排分数", "LLM五维均分", "是否有效目标"]
    preview = [c for c in preview if c in df.columns]
    print(df[preview].head(10).to_string(index=False))
    print("=" * 70 + "\n")

    return df


# ── 独立运行入口 ──────────────────────────────────────────────────
if __name__ == "__main__":
    df = run()
    if not df.empty:
        print(f"\n步骤4完成，最终结果: {len(df)} 个视频")
