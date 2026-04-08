# ================================================================
# steps/step2_coarse_rank.py — 步骤2：粗排计算
# 独立运行: python steps/step2_coarse_rank.py
# 输入: {prefix}_step1_metadata.json
# 输出: {prefix}_step2_coarse_rank.csv（全量排名，供人工筛选）
# ================================================================

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
from modules.score_calc import calc_scores
from modules.progress import log_info, log_warn, step_banner
from config import (
    get_output_path, STEP1_FILENAME, STEP2_FILENAME, OUTPUT_DIR
)

# 最终CSV输出字段及顺序（人工筛选时的可读列）
_OUTPUT_COLUMNS = [
    "粗排名", "bvid", "title", "owner_name",
    "pubdate", "duration",
    "view_count", "danmaku_count", "reply_count",
    "share_count", "like_count", "coin_count", "favorite_count",
    "新鲜度", "热度", "质量", "最终点数",
    "danmaku_judge", "backup_judge", "recommend_judge",
    "cover_url", "keywords", "tname",
]


def run(input_path: str = None, output_path: str = None) -> pd.DataFrame:
    """
    执行步骤2：粗排计算

    流程：
        1. 读取步骤1的元数据 JSON
        2. 调用 score_calc.calc_scores() 完整执行 SQL 流水线
        3. 输出全量排名 CSV（供人工筛选，保留所有视频，不限 Top N）

    人工筛选说明：
        打开 CSV 后，将想进入深度分析的视频排到最前面（或直接删除不要的行）
        步骤3 只读取前 TOP_N_SELECTED 行，多余的自动忽略

    参数:
        input_path:  步骤1输出 JSON 路径，None 则使用 config 默认
        output_path: 粗排 CSV 输出路径，None 则使用 config 默认

    返回:
        pandas DataFrame（完整粗排结果）
    """
    step_banner(2, 4, "粗排评分计算")

    if input_path is None:
        input_path = get_output_path(STEP1_FILENAME)
    if output_path is None:
        output_path = get_output_path(STEP2_FILENAME)
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # ── 读取步骤1数据 ────────────────────────────────────────────
    if not os.path.exists(input_path):
        log_warn(f"步骤1输出文件不存在: {input_path}，请先运行步骤1")
        return pd.DataFrame()

    with open(input_path, "r", encoding="utf-8") as f:
        videos = json.load(f)
    log_info(f"读取到 {len(videos)} 个视频（来自 {input_path}）")

    # ── 粗排计算 ─────────────────────────────────────────────────
    df = calc_scores(videos)
    if df.empty:
        log_warn("粗排计算结果为空")
        return df

    # ── 整理输出列 ───────────────────────────────────────────────
    # 只保留已存在的列，避免 KeyError
    available_cols = [c for c in _OUTPUT_COLUMNS if c in df.columns]
    # 其余列也保留（可能有额外的元数据字段）
    extra_cols = [c for c in df.columns if c not in available_cols]
    final_cols = available_cols + extra_cols
    df_out = df[final_cols]

    # ── 保存 CSV ─────────────────────────────────────────────────
    df_out.to_csv(output_path, index=False, encoding="utf-8-sig")
    log_info(f"步骤2完成：{len(df_out)} 个视频 → {output_path}")

    # 打印 Top10 预览
    preview_cols = ["粗排名", "bvid", "title", "最终点数", "新鲜度", "热度", "质量",
                    "danmaku_judge", "backup_judge", "recommend_judge"]
    preview_cols = [c for c in preview_cols if c in df_out.columns]
    print("\n" + "=" * 60)
    print("  粗排 Top10 预览")
    print("=" * 60)
    print(df_out[preview_cols].head(10).to_string(index=False))
    print(f"\n{'='*60}")
    print(f"  ⚠️  请打开 CSV 进行人工筛选：")
    print(f"  {output_path}")
    print(f"  将目标视频排到前 {_get_top_n()} 行后保存为：")
    print(f"  {get_output_path(_get_selected_filename())}")
    print("=" * 60 + "\n")

    return df_out


def _get_top_n() -> int:
    from config import TOP_N_SELECTED
    return TOP_N_SELECTED


def _get_selected_filename() -> str:
    from config import SELECTED_FILENAME
    return SELECTED_FILENAME


# ── 独立运行入口 ──────────────────────────────────────────────────
if __name__ == "__main__":
    df = run()
    if not df.empty:
        print(f"\n步骤2完成，共 {len(df)} 个视频已排名")
