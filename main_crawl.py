# ================================================================
# main_crawl.py — 【爬取阶段】入口
# 运行: python main_crawl.py
# 执行步骤1（视频元数据爬取）+ 步骤2（粗排计算）
# 完成后输出全量 CSV，等待人工筛选后再运行 main_analyze.py
# ================================================================

import sys
import os

from modules.api_checker import run_checks
from modules.progress import log_info, log_warn, log_error, phase_banner
from config import CRAWL_START_STEP, get_output_path, STEP1_FILENAME, STEP2_FILENAME, SELECTED_FILENAME


def main():
    phase_banner("爬取阶段（步骤1+2）")

    # ── API 可用性检测（仅检测爬取相关 API）────────────────────
    if not run_checks(phase="crawl", auto_continue=False):
        log_error("API检测失败，退出")
        sys.exit(1)

    start = CRAWL_START_STEP
    log_info(f"爬取阶段从步骤 {start} 开始")

    # ── 步骤1：视频元数据爬取 ────────────────────────────────────
    if start <= 1:
        log_info("执行步骤1：视频元数据爬取")
        try:
            from steps.step1_crawl import run as run_step1
            run_step1()
        except Exception as e:
            log_error(f"步骤1失败: {e}", exc_info=True)
            sys.exit(1)
    else:
        log_info(f"跳过步骤1（CRAWL_START_STEP={start}）")

    # ── 步骤2：粗排计算 ──────────────────────────────────────────
    if start <= 2:
        log_info("执行步骤2：粗排计算")
        try:
            from steps.step2_coarse_rank import run as run_step2
            run_step2()
        except Exception as e:
            log_error(f"步骤2失败: {e}", exc_info=True)
            sys.exit(1)
    else:
        log_info(f"跳过步骤2（CRAWL_START_STEP={start}）")

    # ── 完成提示 ─────────────────────────────────────────────────
    coarse_path   = get_output_path(STEP2_FILENAME)
    selected_path = get_output_path(SELECTED_FILENAME)

    print("\n" + "=" * 70)
    print("  【爬取阶段完成】")
    print("=" * 70)
    print(f"  粗排结果: {coarse_path}")
    print()
    print("  ⚠️  下一步：人工筛选")
    print(f"  1. 打开粗排 CSV: {coarse_path}")
    print(f"  2. 将目标视频排到文件最前面（或删除不需要的行）")
    print(f"  3. 另存为: {selected_path}")
    print(f"  4. 运行分析阶段: python main_analyze.py")
    print("=" * 70 + "\n")

    log_info("爬取阶段完成，等待人工筛选")


if __name__ == "__main__":
    main()
