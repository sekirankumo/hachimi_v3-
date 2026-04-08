# ================================================================
# modules/freshness.py — 新鲜度表生成与查询
# 用法: from modules.freshness import get_freshness
# 新鲜度表只需生成一次，保存为 JSON 后直接查表使用
# 公式来源：新鲜度计算.py（scipy 积分 + 归一化）
# ================================================================

import os
import json
import datetime
import numpy as np
from scipy.integrate import quad
from modules.progress import log_info, log_warn

# 积分函数 f(x) = exp(8.01 - 1.73x + 0.13x²)，x 单位为周（小时/168）
def _freshness_func(x: float) -> float:
    return np.exp(8.01 - 1.73 * x + 0.13 * x ** 2)

# 归一化基准值（x∈[0,1000/168] 时的积分面积，固定常量）
_NORM_BASE = 1892.618848

# 查表缓存（全局，避免重复读文件）
_TABLE_CACHE: dict = {}


def generate_freshness_table(output_path: str, max_hours: int = 1000):
    """
    预计算 0~max_hours 小时对应的新鲜度值，保存为 JSON

    新鲜度公式：
        t = hour / 168  （小时 → 周）
        integral = ∫₀ᵗ f(x)dx
        freshness = 1.1 - 0.2 * (integral / 1892.618848)
        结果约在 [0.9, 1.1] 范围内，越新鲜值越大

    参数:
        output_path: JSON 文件保存路径
        max_hours:   计算到第几小时（默认1000小时≈6周）
    """
    log_info(f"开始生成新鲜度表（0~{max_hours}小时）...")
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    table = {}
    for hour in range(max_hours):
        t = hour / 168.0
        val, _ = quad(_freshness_func, 0, t)
        freshness = round(1.1 - 0.2 * (val / _NORM_BASE), 4)
        table[str(hour)] = freshness

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(table, f, ensure_ascii=False)

    log_info(f"新鲜度表已保存至: {output_path}")
    return table


def load_freshness_table(table_path: str) -> dict:
    """
    加载新鲜度表 JSON 文件到内存缓存
    若文件不存在则自动生成
    """
    global _TABLE_CACHE
    if _TABLE_CACHE:
        return _TABLE_CACHE  # 已缓存，直接返回

    if not os.path.exists(table_path):
        log_warn(f"新鲜度表不存在，自动生成: {table_path}")
        _TABLE_CACHE = generate_freshness_table(table_path)
    else:
        with open(table_path, "r", encoding="utf-8") as f:
            _TABLE_CACHE = json.load(f)
        log_info(f"新鲜度表已加载: {len(_TABLE_CACHE)} 条记录")

    return _TABLE_CACHE


def get_freshness(pubdate_str: str, reference_time_str: str, table_path: str) -> float:
    """
    根据视频发布时间计算新鲜度（查表法）

    参数:
        pubdate_str:       视频发布时间，格式 "YYYY-MM-DD HH:MM:SS"
        reference_time_str: 粗排基准时间（固定月末），格式 "YYYY-MM-DD HH:MM:SS"
        table_path:        新鲜度表 JSON 文件路径

    返回:
        float: 新鲜度值（约 0.9~1.1，越新越大）
    """
    table = load_freshness_table(table_path)

    try:
        pub_dt  = datetime.datetime.strptime(pubdate_str, "%Y-%m-%d %H:%M:%S")
        ref_dt  = datetime.datetime.strptime(reference_time_str, "%Y-%m-%d %H:%M:%S")
        hours   = int((ref_dt - pub_dt).total_seconds() // 3600)
        hours   = max(0, min(hours, 999))  # 超过1000小时按999处理
        return float(table.get(str(hours), 0.9))
    except Exception as e:
        log_warn(f"新鲜度计算失败 pubdate={pubdate_str}: {e}")
        return 1.0  # 默认中性值


# ── 独立测试 ──────────────────────────────────────────────────────
if __name__ == "__main__":
    from config import FRESHNESS_TABLE_PATH, FRESHNESS_REFERENCE_TIME

    # 测试生成与查询
    table = load_freshness_table(FRESHNESS_TABLE_PATH)
    test_cases = [
        "2026-04-01 00:00:00",   # 基准时间（0小时，最新）
        "2026-03-25 12:00:00",   # 约156小时
        "2026-03-01 00:00:00",   # 约720小时（1个月）
        "2025-12-01 00:00:00",   # 很旧（>1000小时）
    ]
    for pub in test_cases:
        f = get_freshness(pub, FRESHNESS_REFERENCE_TIME, FRESHNESS_TABLE_PATH)
        print(f"发布时间: {pub}  新鲜度: {f}")
