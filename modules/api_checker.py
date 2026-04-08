# ================================================================
# modules/api_checker.py — 启动前 API 可用性检测
# 用法: from modules.api_checker import run_checks
# 检测所有关键 API，任一失败时打印警告并询问是否继续
# ================================================================

import os
import sys
import time
import random
import requests
from typing import List, Tuple

from modules.progress import log_info, log_warn, log_error
from config import (
    BILIBILI_SEARCH_URL, BILIBILI_COMMENT_URL,
    BILIBILI_PAGELIST_URL, BILIBILI_DANMAKU_URL,
    LLM_API_KEY, LLM_MODEL, EMBEDDING_MODEL, XGB_MODEL_PATH
)


def _check_bilibili_search() -> Tuple[bool, str]:
    """测试B站搜索API（搜索一条结果，检查能否正常解析）"""
    try:
        from modules.cookie_gen import get_cookies
        from urllib.parse import quote
        url = f"https://search.bilibili.com/video?keyword={quote('哈基米')}&page=1&search_source=3"
        headers = {
            "User-Agent": f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/{random.randint(120,135)}.0.0.0 Safari/537.36",
            "Referer": "https://www.bilibili.com/",
        }
        resp = requests.get(url, headers=headers, cookies=get_cookies("search"), timeout=10)
        if resp.status_code == 200 and "bvid" in resp.text:
            return True, f"HTTP {resp.status_code}，页面含有效数据"
        return False, f"HTTP {resp.status_code}，未找到bvid字段"
    except Exception as e:
        return False, str(e)


def _check_bilibili_pagelist() -> Tuple[bool, str]:
    """测试B站分P列表API（用一个已知BV号获取CID）"""
    try:
        test_bv = "BV1GvreBQERH"
        url = f"{BILIBILI_PAGELIST_URL}?bvid={test_bv}"
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/135.0.0.0 Safari/537.36"}
        resp = requests.get(url, headers=headers, timeout=10)
        data = resp.json()
        if data.get("code") == 0 and data.get("data"):
            cid = data["data"][0].get("cid", 0)
            return True, f"成功获取CID={cid}"
        return False, f"API返回 code={data.get('code')}"
    except Exception as e:
        return False, str(e)


def _check_bilibili_danmaku() -> Tuple[bool, str]:
    """测试B站弹幕API（尝试获取一个已知视频的弹幕XML）"""
    try:
        test_cid = 570917876  # 一个已知的CID，用于测试
        url = BILIBILI_DANMAKU_URL.format(cid=test_cid)
        from modules.cookie_gen import get_cookies
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/135.0.0.0 Safari/537.36",
            "Cookie": get_cookies("danmaku", as_string=True),
        }
        resp = requests.get(url, headers=headers, timeout=10)
        if resp.status_code == 200 and ("<?xml" in resp.text or "<i>" in resp.text):
            return True, f"HTTP 200，XML格式正常"
        return False, f"HTTP {resp.status_code}，内容不是有效XML"
    except Exception as e:
        return False, str(e)


def _check_gemini_api() -> Tuple[bool, str]:
    """测试 Gemini API（发送一条极短测试请求）"""
    try:
        from dotenv import load_dotenv
        load_dotenv()
        from google import genai
        key = LLM_API_KEY or os.getenv("GEMINI_API_KEY", "")
        if not key:
            return False, "未配置 GEMINI_API_KEY"
        client = genai.Client(api_key=key)
        resp = client.models.generate_content(
            model=LLM_MODEL,
            contents="回复'ok'即可",
        )
        text = resp.text.strip()[:20] if resp.text else ""
        return True, f"API响应: {text}"
    except Exception as e:
        return False, str(e)


def _check_embedding_model() -> Tuple[bool, str]:
    """测试 SentenceTransformer 模型是否可加载（离线环境可跳过）"""
    try:
        from sentence_transformers import SentenceTransformer
        model = SentenceTransformer(EMBEDDING_MODEL)
        emb = model.encode("测试文本", convert_to_tensor=True)
        return True, f"模型加载成功，向量维度={emb.shape}"
    except Exception as e:
        return False, str(e)


def _check_xgb_model() -> Tuple[bool, str]:
    """检测 XGBoost 模型文件是否存在"""
    if os.path.exists(XGB_MODEL_PATH):
        size_kb = os.path.getsize(XGB_MODEL_PATH) // 1024
        return True, f"模型文件存在（{size_kb}KB）"
    return False, f"模型文件不存在: {XGB_MODEL_PATH}（将在首次训练时生成）"


# ── 检测项注册表 ─────────────────────────────────────────────────
_CHECKS = [
    # (名称, 检测函数, 是否必须通过)
    ("B站搜索API",    _check_bilibili_search,    True),
    ("B站分P列表API", _check_bilibili_pagelist,  True),
    ("B站弹幕API",    _check_bilibili_danmaku,   True),
    ("Gemini API",    _check_gemini_api,         True),
    ("Embedding模型", _check_embedding_model,    False),  # 离线可跳过
    ("XGBoost模型",   _check_xgb_model,          False),  # 首次训练会生成
]


def run_checks(phase: str = "all", auto_continue: bool = False) -> bool:
    """
    运行 API 可用性检测

    参数:
        phase:         检测范围："crawl"=仅爬取相关，"analyze"=仅分析相关，"all"=全部
        auto_continue: True=检测失败时自动继续（不询问），False=询问用户

    返回:
        True=可以继续运行，False=用户选择退出
    """
    # 根据阶段筛选检测项
    if phase == "crawl":
        checks = [c for c in _CHECKS if "B站" in c[0]]
    elif phase == "analyze":
        checks = [c for c in _CHECKS if "B站" not in c[0] or "弹幕" in c[0]]
    else:
        checks = _CHECKS

    print("\n" + "=" * 50)
    print("  API 可用性检测")
    print("=" * 50)

    has_critical_failure = False
    failures = []

    for name, check_fn, is_critical in checks:
        print(f"  检测 {name}...", end=" ", flush=True)
        try:
            ok, msg = check_fn()
            status = "✓" if ok else "✗"
            print(f"{status}  {msg}")
            if not ok:
                if is_critical:
                    has_critical_failure = True
                failures.append((name, msg, is_critical))
                log_warn(f"API检测失败: {name} - {msg}")
            else:
                log_info(f"API检测通过: {name} - {msg}")
        except Exception as e:
            print(f"✗  检测异常: {e}")
            if is_critical:
                has_critical_failure = True
            failures.append((name, str(e), is_critical))

    print("=" * 50 + "\n")

    if not failures:
        log_info("所有API检测通过")
        return True

    if not has_critical_failure:
        log_warn(f"{len(failures)} 项非关键检测未通过（可继续运行）")
        return True

    # 有关键失败项
    print(f"⚠️  以下 {len(failures)} 项检测失败:")
    for name, msg, critical in failures:
        tag = "[关键]" if critical else "[可选]"
        print(f"    {tag} {name}: {msg}")

    if auto_continue:
        log_warn("auto_continue=True，忽略失败继续运行")
        return True

    ans = input("\n存在关键检测失败，是否仍然继续运行？(y/N): ").strip().lower()
    return ans == "y"


# ── 独立测试 ──────────────────────────────────────────────────────
if __name__ == "__main__":
    ok = run_checks(phase="all", auto_continue=False)
    sys.exit(0 if ok else 1)
