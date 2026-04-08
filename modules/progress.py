# ================================================================
# modules/progress.py — 统一进度条与日志工具
# 用法: from modules.progress import get_pbar, log_info, log_error
# 提供全流程统一格式的 tqdm 进度条和带时间戳的日志记录
# ================================================================

import sys
import logging
import os
from datetime import datetime
from tqdm import tqdm
from config import TQDM_BAR_FORMAT, OUTPUT_DIR, LOG_FILENAME, FILE_PREFIX


def _ensure_log_dir():
    """确保日志输出目录存在"""
    os.makedirs(OUTPUT_DIR, exist_ok=True)


def _get_log_path() -> str:
    """获取本次运行的日志文件路径"""
    filename = LOG_FILENAME.replace("{prefix}", FILE_PREFIX)
    return os.path.join(OUTPUT_DIR, filename)


def setup_logger() -> logging.Logger:
    """
    初始化全局日志记录器
    同时输出到控制台和日志文件，格式：[LEVEL][时间][模块] 消息
    """
    _ensure_log_dir()
    logger = logging.getLogger("hachimi_v3")

    if logger.handlers:
        return logger  # 避免重复初始化

    logger.setLevel(logging.DEBUG)
    fmt = logging.Formatter(
        fmt="[%(levelname)s][%(asctime)s][%(module)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # 控制台 Handler（INFO 级别及以上）
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)

    # 文件 Handler（DEBUG 级别及以上，记录所有细节）
    fh = logging.FileHandler(_get_log_path(), encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(fmt)

    logger.addHandler(ch)
    logger.addHandler(fh)
    return logger


# 全局 logger 实例（各模块直接导入使用）
logger = setup_logger()


def log_info(msg: str):
    """记录普通信息"""
    logger.info(msg)


def log_warn(msg: str):
    """记录警告信息"""
    logger.warning(msg)


def log_error(msg: str, exc_info: bool = False):
    """记录错误信息，exc_info=True 时附带完整堆栈"""
    logger.error(msg, exc_info=exc_info)


def log_debug(msg: str):
    """记录调试信息（仅写入文件）"""
    logger.debug(msg)


def get_pbar(iterable=None, total: int = None, desc: str = "", step: int = 0,
             total_steps: int = 4, unit: str = "it", leave: bool = True) -> tqdm:
    """
    创建统一格式的 tqdm 进度条

    参数:
        iterable: 可迭代对象（若为 None 则需手动 update）
        total:    总数量
        desc:     当前操作描述（如 "获取视频详情"）
        step:     当前步骤编号（0=无步骤标识）
        total_steps: 总步骤数，配合 step 显示"[步骤X/Y]"前缀
        unit:     进度单位（如 "个", "条"）
        leave:    完成后是否保留进度条

    返回:
        tqdm 进度条对象
    """
    # 构造描述前缀：[步骤X/Y] 描述
    if step > 0:
        full_desc = f"[步骤{step}/{total_steps}] {desc}"
    else:
        full_desc = desc

    return tqdm(
        iterable=iterable,
        total=total,
        desc=full_desc,
        bar_format=TQDM_BAR_FORMAT,
        unit=unit,
        leave=leave,
        file=sys.stdout,
        dynamic_ncols=True,
    )


def step_banner(step: int, total_steps: int, title: str):
    """在控制台打印步骤分隔横幅，方便视觉定位"""
    line = "=" * 60
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"\n{line}")
    print(f"  [步骤 {step}/{total_steps}] {title}  ({ts})")
    print(f"{line}\n")
    log_info(f"==== 步骤 {step}/{total_steps} 开始: {title} ====")


def phase_banner(phase: str):
    """在控制台打印阶段分隔横幅（爬取/分析）"""
    line = "*" * 60
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"\n{line}")
    print(f"  【{phase}】  ({ts})")
    print(f"{line}\n")
    log_info(f"==== 阶段: {phase} ====")
