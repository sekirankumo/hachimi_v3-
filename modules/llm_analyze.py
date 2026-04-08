# ================================================================
# modules/llm_analyze.py — Gemini LLM 评论弹幕分析
# 用法: from modules.llm_analyze import analyze_batch
# 对输入的评论+弹幕数据调用 Gemini API，输出结构化舆情分析
# 包含熔断机制，非鬼畜视频自动标记 is_valid_target=False
# ================================================================

import asyncio
import json
import os
import time
from typing import Dict, List, Optional

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from modules.progress import log_info, log_warn, log_error, get_pbar
from config import LLM_MODEL, LLM_API_KEY, LLM_CONCURRENCY, LLM_MAX_RETRIES, LLM_PROMPT

load_dotenv()


def _get_client() -> genai.Client:
    """初始化 Gemini 客户端（优先使用 config 中的 Key，否则读取 .env）"""
    key = LLM_API_KEY or os.getenv("GEMINI_API_KEY", "")
    if not key:
        raise ValueError("未找到 GEMINI_API_KEY，请在 config.py 或 .env 文件中配置")
    return genai.Client(api_key=key)


# ── Pydantic 输出结构定义 ─────────────────────────────────────────

class VideoScores(BaseModel):
    technical_skill:  int = Field(ge=0, le=10, description="技术力(0-10)")
    creativity:       int = Field(ge=0, le=10, description="创新度(0-10)")
    humor:            int = Field(ge=0, le=10, description="搞笑程度(0-10)")
    curiosity:        int = Field(ge=0, le=10, description="猎奇程度(0-10)")
    healing_cuteness: int = Field(ge=0, le=10, description="治愈度(0-10)")


class AnalysisResult(BaseModel):
    is_valid_target:      bool        = Field(description="是否为目标鬼畜视频")
    core_viewpoints:      List[str]   = Field(description="核心观点列表")
    sentiment_analysis:   str         = Field(description="情绪分析描述")
    keywords:             List[str]   = Field(description="关键词列表")
    user_focus:           str         = Field(description="用户关注点")
    video_ratings:        VideoScores = Field(description="视频多维度打分")
    representative_quote: str         = Field(description="最有代表性的评论或弹幕")
    overall_evaluation:   str         = Field(description="总体评价")


# 熔断时的默认输出（非鬼畜视频）
_INVALID_RESULT = {
    "is_valid_target":      False,
    "core_viewpoints":      ["熔断：非目标视频"],
    "sentiment_analysis":   "无效目标",
    "keywords":             [],
    "user_focus":           "非鬼畜视频",
    "video_ratings": {
        "technical_skill": 0, "creativity": 0, "humor": 0,
        "curiosity": 0, "healing_cuteness": 0
    },
    "representative_quote": "",
    "overall_evaluation":   "非目标视频，已熔断",
}


def _build_prompt(video_data: Dict, comments: List[Dict], danmaku: List[Dict]) -> str:
    """构建 LLM 分析 Prompt（注入评论/弹幕/元数据）"""
    # 格式化评论（点赞数 | 内容）
    info_comment = "\n".join(
        f"点赞数: {c.get('like', 0)} | 评论: {c.get('content', '')}"
        for c in comments[:200]  # 限制最多200条避免超出 context
    )

    # 格式化弹幕
    info_danmaku = "\n".join(
        f"弹幕: {d.get('content', '')}"
        for d in danmaku[:300]  # 限制300条
    )

    # 视频元数据（精简版，减少 token 用量）
    info_video = {
        "bvid":        video_data.get("bvid", ""),
        "title":       video_data.get("title", ""),
        "tname":       video_data.get("tname", ""),
        "keywords":    video_data.get("keywords", ""),
        "view_count":  video_data.get("view_count", 0),
        "like_count":  video_data.get("like_count", 0),
        "duration":    video_data.get("duration", 0),
    }

    info_honors = video_data.get("honors", [])

    return LLM_PROMPT.format(
        info_video=json.dumps(info_video, ensure_ascii=False),
        info_honors=json.dumps(info_honors, ensure_ascii=False),
        info_comment=info_comment if info_comment else "（无评论数据）",
        info_danmaku=info_danmaku if info_danmaku else "（无弹幕数据）",
    )


def analyze_single(client: genai.Client, video_data: Dict,
                   comments: List[Dict], danmaku: List[Dict]) -> Optional[Dict]:
    """
    对单个视频调用 LLM 进行分析（同步，内含重试）

    参数:
        client:     Gemini 客户端
        video_data: 视频元数据字典
        comments:   评论列表
        danmaku:    弹幕列表

    返回:
        分析结果字典，失败返回 None
    """
    bvid = video_data.get("bvid", "未知")

    # 若既无评论又无弹幕，直接返回熔断结果
    if not comments and not danmaku:
        log_warn(f"{bvid}: 无评论和弹幕，跳过LLM分析")
        return dict(_INVALID_RESULT)

    prompt = _build_prompt(video_data, comments, danmaku)

    for attempt in range(LLM_MAX_RETRIES):
        try:
            response = client.models.generate_content(
                model=LLM_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=AnalysisResult.model_json_schema(),
                ),
            )
            result = json.loads(response.text)
            is_valid = result.get("is_valid_target", False)
            log_info(f"{bvid} LLM分析完成: valid={is_valid} | keywords={result.get('keywords', [])[:3]}")
            return result

        except Exception as e:
            log_warn(f"{bvid} LLM第{attempt+1}次失败: {e}")
            if attempt < LLM_MAX_RETRIES - 1:
                time.sleep(2 ** attempt)  # 指数退避

    log_error(f"{bvid}: LLM所有重试均失败")
    return None


async def analyze_batch(enriched_list: List[Dict],
                         concurrency: int = LLM_CONCURRENCY) -> List[Dict]:
    """
    并发批量 LLM 分析

    输入格式（enriched_list 每项）：
        {
            "video":   {...},   # 视频元数据
            "comment": {"comments": [...]},
            "danmaku": {"danmaku": [...]},
        }

    参数:
        enriched_list: 包含视频/评论/弹幕数据的列表
        concurrency:   LLM 并发数（建议≤5，避免 rate limit）

    返回:
        每项追加 "comment_summarize" 字段的列表
    """
    client = _get_client()
    sem    = asyncio.Semaphore(concurrency)
    results = [None] * len(enriched_list)

    async def analyze_one(idx: int, item: Dict):
        async with sem:
            video_data = item.get("video", {})
            comments   = item.get("comment", {}).get("comments", [])
            danmaku    = item.get("danmaku", {}).get("danmaku", [])

            loop   = asyncio.get_event_loop()
            result = await loop.run_in_executor(
                None, analyze_single, client, video_data, comments, danmaku
            )

            item_copy = dict(item)
            item_copy["comment_summarize"] = result or dict(_INVALID_RESULT)
            # 删除原始评论弹幕数据（节省存储，分析结果已包含关键信息）
            item_copy.pop("comment", None)
            item_copy.pop("danmaku", None)
            results[idx] = item_copy

            await asyncio.sleep(0.5)  # 轻微限速

    pbar  = get_pbar(total=len(enriched_list), desc="LLM分析", step=3, unit="个")
    tasks = [analyze_one(i, item) for i, item in enumerate(enriched_list)]

    for coro in asyncio.as_completed(tasks):
        await coro
        pbar.update(1)

    pbar.close()

    valid_count = sum(1 for r in results if r and r.get("comment_summarize", {}).get("is_valid_target", False))
    log_info(f"LLM分析完成: {len(results)} 个，有效目标: {valid_count} 个")
    return [r for r in results if r is not None]


# ── 独立测试 ──────────────────────────────────────────────────────
if __name__ == "__main__":
    client = _get_client()
    test_item = {
        "video": {
            "bvid": "BV_test", "title": "测试哈基米音乐",
            "tname": "鬼畜调教", "keywords": "哈基米,鬼畜",
            "view_count": 100000, "like_count": 5000, "duration": 120,
            "honors": [],
        },
        "comment": {"comments": [
            {"content": "调音超棒！kksk", "like": 500},
            {"content": "开口跪！神仙填词", "like": 300},
        ]},
        "danmaku": {"danmaku": [
            {"time_stamp": 10.5, "content": "？？？"},
            {"time_stamp": 20.0, "content": "神作"},
        ]},
    }
    result = analyze_single(client, test_item["video"],
                            test_item["comment"]["comments"],
                            test_item["danmaku"]["danmaku"])
    print(json.dumps(result, ensure_ascii=False, indent=2))
