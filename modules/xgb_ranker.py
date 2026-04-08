# ================================================================
# modules/xgb_ranker.py — XGBoost 排名模型（训练与预测）
# 用法: from modules.xgb_ranker import train_model, predict_scores
# 支持 meta14（14维）和 full782（782维）两种特征模式
# ================================================================

import json
import os
from typing import List, Dict, Optional, Tuple

import joblib
import numpy as np
from sklearn.model_selection import GridSearchCV
from sklearn.metrics import ndcg_score
from sklearn.pipeline import Pipeline
import xgboost as xgb

from modules.progress import log_info, log_warn, log_error
from config import (
    XGB_MODEL_PATH, XGB_FEATURE_MODE, XGB_DEVICE,
    XGB_GRID_PARAMS, XGB_TRAINED_BV_PATH
)


class GlobalXGBRanker(xgb.XGBRanker):
    """全局 XGBoost 排序器：将所有样本视为同一个 query 组"""
    def fit(self, X, y, **kwargs):
        qid = np.ones(len(y), dtype=np.int32)
        return super().fit(X, y, qid=qid, **kwargs)


def _ndcg_scorer(estimator, X, y_true):
    """自定义 NDCG 评分函数（用于 GridSearchCV）"""
    y_pred = estimator.predict(X)
    return ndcg_score([y_true], [y_pred])


def _extract_features(embedding: Dict, mode: str = XGB_FEATURE_MODE) -> Optional[np.ndarray]:
    """
    从 embedding 字典中提取指定维度的特征向量

    参数:
        embedding: {"metadata_vector": [...14...], "combined_vector": [...782...]}
        mode:      "meta14" 使用前14维，"full782" 使用完整782维

    返回:
        np.ndarray 或 None（数据无效时）
    """
    if embedding is None:
        return None

    try:
        if mode == "meta14":
            vec = np.array(embedding["metadata_vector"], dtype=np.float32)
            if len(vec) != 14:
                return None
            return vec
        else:  # full782
            vec = np.array(embedding["combined_vector"], dtype=np.float32)
            if len(vec) != 782:
                return None
            return vec
    except (KeyError, TypeError, ValueError):
        return None


def train_model(train_items: List[Dict], mode: str = XGB_FEATURE_MODE,
                save_path: str = XGB_MODEL_PATH) -> Optional[object]:
    """
    训练 XGBoost 排名模型

    参数:
        train_items: 训练数据列表，每项需含 embedding 和 score 字段
                     {"embedding": {...}, "score": float}
        mode:        特征模式："meta14" 或 "full782"
        save_path:   模型保存路径

    返回:
        训练好的 Pipeline 对象，训练失败返回 None
    """
    log_info(f"开始训练 XGBoost 模型（特征模式: {mode}）")

    x_clean, y_clean = [], []
    for item in train_items:
        score = item.get("score")
        emb   = item.get("embedding")
        if score is None or emb is None:
            continue
        try:
            s_val = float(score)
            if not np.isfinite(s_val):
                continue
            feat = _extract_features(emb, mode)
            if feat is None:
                continue
            x_clean.append(feat)
            y_clean.append(s_val)
        except (ValueError, TypeError):
            continue

    if len(x_clean) < 5:
        log_error(f"有效训练样本不足（{len(x_clean)}条），至少需要5条")
        return None

    X_train = np.array(x_clean)
    y_train = np.array(y_clean)
    log_info(f"有效训练样本: {len(y_train)}，特征维度: {X_train.shape[1]}")

    # 构建训练 Pipeline
    pipeline = Pipeline([
        ("ranker", GlobalXGBRanker(
            tree_method="hist",
            device=XGB_DEVICE,
            objective="rank:pairwise",
        ))
    ])

    # GridSearchCV 超参搜索
    grid = GridSearchCV(
        estimator=pipeline,
        param_grid=XGB_GRID_PARAMS,
        cv=min(5, len(y_train)),
        n_jobs=1,
        scoring=_ndcg_scorer,
        verbose=1,
    )

    log_info("开始 GridSearchCV 超参搜索...")
    grid.fit(X_train, y_train)

    best_model = grid.best_estimator_
    log_info(f"最佳参数: {grid.best_params_}  NDCG: {grid.best_score_:.4f}")

    # 保存模型
    os.makedirs(os.path.dirname(save_path), exist_ok=True)
    joblib.dump(best_model, save_path)
    log_info(f"模型已保存: {save_path}")

    return best_model


def load_model(model_path: str = XGB_MODEL_PATH) -> Optional[object]:
    """
    加载已有 XGBoost 模型，文件不存在返回 None

    兼容性处理：旧模型（hachimi_v2）保存时 GlobalXGBRanker 注册在 __main__ 下，
    加载前临时将类注入 sys.modules['__main__'] 避免 pickle 反序列化失败
    """
    if not os.path.exists(model_path):
        log_warn(f"模型文件不存在: {model_path}")
        return None
    try:
        import sys
        # 兼容旧版模型：确保 __main__ 能找到 GlobalXGBRanker
        sys.modules["__main__"].GlobalXGBRanker = GlobalXGBRanker
        model = joblib.load(model_path)
        log_info(f"模型已加载: {model_path}")
        return model
    except Exception as e:
        log_warn(f"模型加载失败: {e}")
        log_warn("旧模型与当前代码不兼容，请运行 train_manager.py 重新训练")
        return None


def predict_scores(model, items: List[Dict],
                   mode: str = XGB_FEATURE_MODE) -> List[float]:
    """
    使用模型预测排名分数（含后处理规则：低评分视频强惩罚）

    参数:
        model:  已加载的 Pipeline 对象
        items:  待预测列表，每项需含 embedding 字段
        mode:   特征模式

    返回:
        每项对应的预测分数列表（与 items 等长，失败项为 -9999）
    """
    features, valid_idx = [], []
    for i, item in enumerate(items):
        feat = _extract_features(item.get("embedding"), mode)
        if feat is not None:
            features.append(feat)
            valid_idx.append(i)

    scores = [-9999.0] * len(items)
    if not features:
        log_warn("无有效特征，跳过预测")
        return scores

    X = np.array(features)
    raw_scores = model.predict(X)

    # 后处理：LLM五维平均分 ≤ 1.5分（0~10制）时强惩罚
    score_range  = np.max(raw_scores) - np.min(raw_scores)
    strong_penalty = max(score_range * 2, 1000.0)

    for local_i, global_i in enumerate(valid_idx):
        s = raw_scores[local_i]
        # 提取14维元数据中的后5维（LLM评分，已归一化到0~1）
        meta14 = _extract_features(items[global_i].get("embedding"), "meta14")
        if meta14 is not None:
            ratings_5 = meta14[-6:-1]  # 索引8~12（5维评分）
            if np.mean(ratings_5) <= 0.15:  # 平均分 ≤ 1.5/10
                s -= strong_penalty
        scores[global_i] = float(s)

    return scores


def load_trained_bvids(path: str = XGB_TRAINED_BV_PATH) -> set:
    """加载已参与过训练的 BV 号集合"""
    if not os.path.exists(path):
        return set()
    with open(path, "r", encoding="utf-8") as f:
        return set(json.load(f))


def save_trained_bvids(bvids: set, path: str = XGB_TRAINED_BV_PATH):
    """保存已训练的 BV 号集合"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(list(bvids), f, ensure_ascii=False)
    log_info(f"已保存 {len(bvids)} 个已训练BV号")


# ── 独立测试 ──────────────────────────────────────────────────────
if __name__ == "__main__":
    # 测试：用随机数据训练并预测
    np.random.seed(42)
    fake_items = []
    for i in range(20):
        meta14 = np.random.rand(14).tolist()
        text768 = np.random.rand(768).tolist()
        fake_items.append({
            "embedding": {
                "metadata_vector": meta14,
                "text_vector":     text768,
                "combined_vector": meta14 + text768,
            },
            "score": float(np.random.randint(1, 10))
        })

    model = train_model(fake_items, mode="meta14", save_path=XGB_MODEL_PATH)
    if model:
        test_items = [{"embedding": fake_items[i]["embedding"]} for i in range(5)]
        scores = predict_scores(model, test_items, mode="meta14")
        for i, s in enumerate(scores):
            print(f"视频{i+1}: 预测分数 = {s:.4f}")
