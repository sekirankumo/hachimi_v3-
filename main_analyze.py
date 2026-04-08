# ================================================================
# main_analyze.py — 【分析阶段】入口
# 运行: python main_analyze.py
# 前提: 已完成爬取阶段 + 人工筛选（保存了 {prefix}_selected.csv）
# 执行步骤3（深度分析）+ 步骤4（XGBoost重排）→ 最终 CSV
# ================================================================

import sys
import os

from modules.api_checker import run_checks
from modules.progress import log_info, log_warn, log_error, phase_banner
from config import (
    ANALYZE_START_STEP, get_output_path,
    SELECTED_FILENAME, STEP3_FILENAME, STEP4_FILENAME
)


def _check_prerequisites():
    """检查分析阶段前置条件（人工筛选文件是否存在）"""
    selected_path = get_output_path(SELECTED_FILENAME)
    if ANALYZE_START_STEP <= 3 and not os.path.exists(selected_path):
        log_warn(f"人工筛选文件不存在: {selected_path}")
        print(f"\n⚠️  请先完成以下步骤：")
        print(f"  1. 运行爬取阶段: python main_crawl.py")
        print(f"  2. 打开粗排CSV并人工筛选，另存为: {selected_path}")
        return False
    return True


def main():
    phase_banner("分析阶段（步骤3+4）")

    # ── 检查前置条件 ─────────────────────────────────────────────
    if not _check_prerequisites():
        sys.exit(1)

    # ── API 可用性检测（检测分析相关 API）──────────────────────
    if not run_checks(phase="analyze", auto_continue=False):
        log_error("API检测失败，退出")
        sys.exit(1)

    start = ANALYZE_START_STEP
    log_info(f"分析阶段从步骤 {start} 开始")

    # ── 步骤3：深度分析（评论/弹幕/LLM/Embedding）───────────────
    if start <= 3:
        log_info("执行步骤3：深度分析")
        try:
            from steps.step3_enrich import run as run_step3
            run_step3()
        except Exception as e:
            log_error(f"步骤3失败: {e}", exc_info=True)
            sys.exit(1)
    else:
        log_info(f"跳过步骤3（ANALYZE_START_STEP={start}）")

    # ── 步骤4：XGBoost 重排 ──────────────────────────────────────
    if start <= 4:
        log_info("执行步骤4：XGBoost重排")
        try:
            from steps.step4_rerank import run as run_step4
            run_step4()
        except Exception as e:
            log_error(f"步骤4失败: {e}", exc_info=True)
            sys.exit(1)
    else:
        log_info(f"跳过步骤4（ANALYZE_START_STEP={start}）")

    # ── 完成提示 ─────────────────────────────────────────────────
    final_path = get_output_path(STEP4_FILENAME)

    print("\n" + "=" * 70)
    print("  【分析阶段完成】")
    print("=" * 70)
    print(f"  最终结果: {final_path}")
    print()
    print("  ✅ 输出内容：")
    print("     - 粗排名 / 重排名")
    print("     - 视频元数据（标题/UP主/播放/弹幕/点赞/投币/收藏）")
    print("     - 补正因子（新鲜度/哈气/推荐/补档）")
    print("     - LLM 五维评分（技术力/创新度/搞笑/猎奇/治愈）")
    print("     - 精选评论 / 总体评价 / 核心观点")
    print()
    print("  💡 提示：")
    print("     - 如需更新 XGBoost 模型，运行: python train_manager.py")
    print("     - 如需从头重跑某步骤，修改 config.py 中的 ANALYZE_START_STEP")
    print("=" * 70 + "\n")

    log_info("分析阶段完成")


if __name__ == "__main__":
    main()
