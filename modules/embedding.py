# ================================================================
# modules/embedding.py — 视频特征向量提取（14维元数据 + 768维文本 = 782维）
# 用法: from modules.embedding import build_embeddings
# 直接移植自 hachimi_v2/embedding.py，适配 v3 数据格式
# ================================================================

import calendar
import datetime
from typing import Dict, List, Optional

import numpy as np
import torch
import torch.nn as nn
from sentence_transformers import SentenceTransformer

from modules.progress import log_info, log_warn, get_pbar
from config import EMBEDDING_MODEL, EMBEDDING_FIELD_WEIGHTS

# 模型懒加载缓存
_MODEL_CACHE: Optional[SentenceTransformer] = None


def _get_model() -> SentenceTransformer:
    """懒加载 SentenceTransformer 模型（首次调用时加载）"""
    global _MODEL_CACHE
    if _MODEL_CACHE is None:
        log_info(f"加载 Embedding 模型: {EMBEDDING_MODEL}")
        _MODEL_CACHE = SentenceTransformer(EMBEDDING_MODEL)
        log_info("Embedding 模型加载完成")
    return _MODEL_CACHE


def _embed_text(model: SentenceTransformer, texts) -> torch.Tensor:
    """
    将文本或文本列表编码为 768 维向量
    若输入多条，取平均后返回 (768,) 一维向量
    """
    if isinstance(texts, list):
        texts = [str(t) for t in texts if t] or [""]
        text_input = " ".join(texts)  # 合并为单字符串再编码
    else:
        text_input = str(texts) if texts else ""

    emb = model.encode(text_input, convert_to_tensor=True)
    return emb.flatten()  # 确保一维 (768,)


def build_metadata_vector(video_data: Dict, llm_result: Dict) -> torch.Tensor:
    """
    构建 14 维元数据特征向量

    组成：
        前8维: log1p 归一化的数值特征（播放/时长/弹幕/点赞/投币/收藏/评论/分享）
        中5维: LLM 5维评分 / 10（归一化到0~1）
        后1维: 投稿时间编码（距月末时长占比）

    参数:
        video_data: 视频元数据字典（含 view_count/duration/danmaku_count 等）
        llm_result: LLM 分析结果字典（含 video_ratings）
    """
    # 1. 数值特征（8维）
    num_features = np.array([
        np.log1p(video_data.get("view_count",    0)),
        np.log1p(video_data.get("duration",      0)),
        np.log1p(video_data.get("danmaku_count", 0)),
        np.log1p(video_data.get("like_count",    0)),
        np.log1p(video_data.get("coin_count",    0)),
        np.log1p(video_data.get("favorite_count",0)),
        np.log1p(video_data.get("reply_count",   0)),
        np.log1p(video_data.get("share_count",   0)),
    ])

    # 2. LLM 评分特征（5维，归一化到 0~1）
    ratings = llm_result.get("video_ratings", {})
    rating_vec = np.array([
        ratings.get("technical_skill",  0),
        ratings.get("creativity",       0),
        ratings.get("humor",            0),
        ratings.get("curiosity",        0),
        ratings.get("healing_cuteness", 0),
    ]) / 10.0

    # 3. 投稿时间编码（1维）：距当月月末秒数 / 当月总秒数
    upload_time_str = video_data.get("pubdate", "") or video_data.get("upload_time", "")
    seconds_norm = 0.0
    try:
        if upload_time_str:
            dt = datetime.datetime.strptime(str(upload_time_str)[:19], "%Y-%m-%d %H:%M:%S")
            last_day = calendar.monthrange(dt.year, dt.month)[1]
            month_end = datetime.datetime(dt.year, dt.month, last_day, 23, 59, 59)
            seconds_norm = (month_end - dt).total_seconds() / (last_day * 24 * 3600)
    except Exception:
        pass

    time_features = np.array([seconds_norm])

    # 4. 拼接为 14 维向量
    meta_vec = np.concatenate([num_features, rating_vec, time_features])
    return torch.tensor(meta_vec, dtype=torch.float32)


def build_text_vector(model: SentenceTransformer, llm_result: Dict,
                      title: str = "") -> torch.Tensor:
    """
    构建 768 维文本向量（多字段加权融合）

    权重配置来自 config.EMBEDDING_FIELD_WEIGHTS，各字段按权重加权后归一化
    """
    w = EMBEDDING_FIELD_WEIGHTS

    title_emb    = _embed_text(model, title)
    core_emb     = _embed_text(model, llm_result.get("core_viewpoints", []))
    overall_emb  = _embed_text(model, llm_result.get("overall_evaluation", ""))
    focus_emb    = _embed_text(model, llm_result.get("user_focus", ""))
    sentiment_emb= _embed_text(model, llm_result.get("sentiment_analysis", ""))
    quote_emb    = _embed_text(model, llm_result.get("representative_quote", ""))
    kws          = llm_result.get("keywords", [])
    kw_emb       = _embed_text(model, " ".join(kws) if kws else "")

    combined = (
        w["title"]               * title_emb +
        w["core_viewpoints"]     * core_emb +
        w["overall_evaluation"]  * overall_emb +
        w["user_focus"]          * focus_emb +
        w["sentiment_analysis"]  * sentiment_emb +
        w["representative_quote"]* quote_emb +
        w["keywords"]            * kw_emb
    )

    # L2 归一化
    norm = combined.norm() + 1e-8
    return (combined / norm).clone().detach().to(dtype=torch.float32).flatten()


def build_combined_vector(video_data: Dict, llm_result: Dict) -> torch.Tensor:
    """
    构建完整 782 维特征向量 = cat([14维元数据, 768维文本])

    参数:
        video_data: 视频元数据字典
        llm_result: LLM 分析结果字典

    返回:
        (782,) float32 Tensor
    """
    model  = _get_model()
    meta_t = build_metadata_vector(video_data, llm_result)
    text_t = build_text_vector(model, llm_result, title=video_data.get("title", ""))
    return torch.cat([meta_t, text_t], dim=0).flatten()


def build_embeddings(enriched_list: List[Dict]) -> List[Dict]:
    """
    批量为已完成 LLM 分析的视频生成特征向量

    输入每项格式：
        {
            "video": {...},
            "comment_summarize": {...},  # LLM输出
            ...
        }

    输出：每项追加 "embedding" 字段：
        {
            "metadata_vector":  [14个float],
            "text_vector":      [768个float],
            "combined_vector":  [782个float],
        }
    """
    model = _get_model()
    pbar  = get_pbar(total=len(enriched_list), desc="生成Embedding向量", step=3, unit="个")
    results = []

    for item in enriched_list:
        video_data = item.get("video", {})
        llm_result = item.get("comment_summarize", {})

        try:
            meta_t = build_metadata_vector(video_data, llm_result)
            text_t = build_text_vector(model, llm_result, title=video_data.get("title", ""))
            comb_t = torch.cat([meta_t, text_t], dim=0).flatten()

            item_copy = dict(item)
            item_copy["embedding"] = {
                "metadata_vector": meta_t.tolist(),
                "text_vector":     text_t.tolist(),
                "combined_vector": comb_t.tolist(),
            }
            results.append(item_copy)

        except Exception as e:
            bvid = video_data.get("bvid", "未知")
            log_warn(f"{bvid} Embedding生成失败: {e}")
            item_copy = dict(item)
            item_copy["embedding"] = None
            results.append(item_copy)

        pbar.update(1)

    pbar.close()

    success = sum(1 for r in results if r.get("embedding") is not None)
    log_info(f"Embedding生成完成: {success}/{len(results)} 个成功")
    return results


# ── 独立测试 ──────────────────────────────────────────────────────
if __name__ == "__main__":
    test_item = {
        "video": {
            "bvid": "BV_test", "title": "哈基米音乐测试",
            "view_count": 100000, "duration": 120, "danmaku_count": 500,
            "like_count": 5000, "coin_count": 1000, "favorite_count": 2000,
            "reply_count": 800, "share_count": 300, "pubdate": "2026-03-15 12:00:00",
        },
        "comment_summarize": {
            "is_valid_target": True,
            "core_viewpoints": ["调音技术精湛，踩点完美"],
            "sentiment_analysis": "开口跪，单曲循环",
            "keywords": ["哈基米", "调音", "kksk"],
            "user_focus": "空耳和踩点",
            "video_ratings": {
                "technical_skill": 9, "creativity": 8, "humor": 7,
                "curiosity": 6, "healing_cuteness": 5
            },
            "representative_quote": "kksk！注入灵魂！",
            "overall_evaluation": "鬼畜圈高水准作品",
        }
    }
    result = build_embeddings([test_item])
    emb = result[0]["embedding"]
    print(f"元数据向量维度: {len(emb['metadata_vector'])}")
    print(f"文本向量维度:   {len(emb['text_vector'])}")
    print(f"组合向量维度:   {len(emb['combined_vector'])}")
    print(f"前14维: {emb['metadata_vector']}")
