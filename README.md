# hachimi_v3 — 哈基米音乐视频排行榜系统

基于 B站数据爬取、LLM 舆情分析与 XGBoost 机器学习重排的视频排名流水线。

---

## 项目简介

本项目将视频排名分为两个独立阶段：

- **爬取阶段**：按关键词爬取视频元数据，通过多维加权公式计算粗排分数，输出全量 CSV 供人工筛选
- **分析阶段**：对人工筛选后的视频进行深度分析（评论/弹幕爬取 → LLM 舆情分析 → 特征向量化 → XGBoost 重排），输出带有完整元数据和 LLM 评分的最终排名 CSV

两阶段之间有**人工筛选**环节，确保进入深度分析的视频质量。

---

## 项目结构

```
hachimi_v3/
├── config.py              # 统一配置文件（所有可调参数集中于此）
├── main_crawl.py          # 爬取阶段入口（步骤 1+2）
├── main_analyze.py        # 分析阶段入口（步骤 3+4）
├── train_manager.py       # XGBoost 训练数据增量管理与模型重训练
├── requirements.txt       # Python 依赖列表
│
├── modules/               # 功能模块（可独立导入使用）
│   ├── progress.py        # 统一进度条与日志工具
│   ├── freshness.py       # 新鲜度表生成与查找
│   ├── cookie_gen.py      # B站 Cookie 场景化生成
│   ├── bilibili_api.py    # B站 API 封装（搜索/详情/补正因子）
│   ├── score_calc.py      # 粗排分数计算（还原 SQL 评分流水线）
│   ├── comment_crawl.py   # 评论异步爬取（含 WBI 签名）
│   ├── danmaku_crawl.py   # 弹幕 XML 爬取与解析
│   ├── llm_analyze.py     # Gemini LLM 舆情分析（含熔断机制）
│   ├── embedding.py       # 特征向量提取（14 维元数据 + 768 维文本）
│   ├── xgb_ranker.py      # XGBoost 排名模型（训练/预测）
│   └── api_checker.py     # 启动前 API 可用性自检
│
├── steps/                 # 各步骤独立脚本（可单独运行）
│   ├── step1_crawl.py     # 步骤 1：视频元数据爬取
│   ├── step2_coarse_rank.py  # 步骤 2：粗排计算
│   ├── step3_enrich.py    # 步骤 3：深度分析（评论/弹幕/LLM/Embedding）
│   └── step4_rerank.py    # 步骤 4：XGBoost 重排，输出最终 CSV
│
├── data/
│   ├── freshness_table.json   # 新鲜度预计算表（首次运行自动生成）
│   └── recommend_bvids.txt    # 推荐视频 BV 号名单（每行一个，可选）
│
├── models/
│   └── xgb_ranker.joblib      # XGBoost 模型文件（由 train_manager.py 生成）
│
└── output/                # 各步骤输出目录（按月份前缀区分）
    ├── {prefix}_step1_metadata.json
    ├── {prefix}_step2_coarse_rank.csv
    ├── {prefix}_selected.csv        # ← 人工筛选后保存于此
    ├── {prefix}_step3_enriched.json
    ├── {prefix}_step4_final.csv
    └── {prefix}_run.log
```

---

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

> 若使用 GPU 加速 XGBoost，需额外安装 CUDA 版本的 PyTorch 与 XGBoost。

### 2. 配置参数

打开 `config.py`，每月运行前**至少修改以下参数**：

```python
FILE_PREFIX   = "202604"               # 当月前缀，用于区分输出文件
FRESHNESS_REFERENCE_TIME = "2026-05-01 00:00:00"  # 固定为下月1日（粗排基准时间）

KEYWORDS  = ["哈基米", "哈基米音乐"]   # 搜索关键词列表
TIME_BEGIN = "2026-04-01"              # 搜索时间范围起始
TIME_END   = "2026-05-01"             # 搜索时间范围结束

LLM_API_KEY = "your_gemini_api_key"   # Gemini API Key（或写入 .env 文件）
```

其余参数（并发数、权重、模型路径等）按需调整，详见 `config.py` 内注释。

### 3. 配置 API Key（推荐方式）

在项目根目录创建 `.env` 文件：

```
GEMINI_API_KEY=your_gemini_api_key_here
```

`config.py` 中 `LLM_API_KEY` 留空时会自动读取此文件。

### 4. 运行爬取阶段

```bash
python main_crawl.py
```

完成后在 `output/` 目录生成 `{prefix}_step2_coarse_rank.csv`。

### 5. 人工筛选

1. 打开粗排 CSV，将目标视频排到最前面（或删除不需要的行）
2. 将文件另存为 `output/{prefix}_selected.csv`
3. 步骤 3 只读取前 **35 行**有效数据，多余行自动忽略

### 6. 运行分析阶段

```bash
python main_analyze.py
```

完成后生成 `output/{prefix}_step4_final.csv`，包含完整排名信息。

---

## 完整工作流程

```
python main_crawl.py
        │
        ▼
output/{prefix}_step2_coarse_rank.csv   ← 全量粗排结果
        │
   [人工筛选]  将目标视频排到前35行，另存为 selected.csv
        │
        ▼
python main_analyze.py
        │
        ├── 步骤3：爬取评论+弹幕 → LLM分析 → 生成782维向量
        │
        └── 步骤4：XGBoost重排 → 输出最终CSV
```

---

## 粗排评分公式

粗排评分完整还原自 SQL 分析脚本，公式如下：

```
热度  = 310 × MinMax( (归一化评论数 + 归一化转发数 + 归一化弹幕密度) / 3 × log(播放量+1) )
质量  = 160 × (归一化点赞数 + 2×归一化投币数 + 3×归一化收藏数) / 6
新鲜度 = 查预计算表（基于发布时间距月末的小时差，使用指数衰减积分模型）

最终分数 = (热度 + 质量) × 新鲜度 × 哈气补正 × 推荐补正 × 补档补正
```

**三种补正因子：**

| 补正 | 触发条件 | 系数 |
|------|----------|------|
| 哈气补正 | 弹幕中出现"？"或"神作" | ×1.1 |
| 补档补正 | 标题包含"补档" | ×1.2 |
| 推荐补正 | BV号在 `recommend_bvids.txt` 中 | ×1.1 |

---

## 最终输出字段说明

`{prefix}_step4_final.csv` 包含以下字段：

| 字段 | 说明 |
|------|------|
| 重排名 / 粗排名 | XGBoost 重排序名次 / 粗排名次 |
| 重排分数 / 粗排分数 | 对应评分 |
| bvid / 标题 / UP主 / 发布时间 | 基础元数据 |
| 播放量 / 弹幕数 / 点赞数 / 投币数 / 收藏数 | 互动数据 |
| 新鲜度 / 哈气补正 / 推荐补正 / 补档补正 | 粗排补正因子 |
| 是否有效目标 | LLM 熔断机制判定（非鬼畜视频标记为"否"） |
| 技术力 / 创新度 / 搞笑程度 / 猎奇程度 / 治愈度 | LLM 五维评分（0-10） |
| LLM五维均分 | 五维均值 |
| 核心观点 / 情绪走向 / 用户关注点 / 关键词 | LLM 文本分析 |
| 精选评论 | LLM 选出的最具代表性评论或弹幕 |
| 总体评价 | LLM 对视频的一句话总结 |

---

## 从任意步骤开始/停止

修改 `config.py` 中的起始步骤后，直接运行对应入口或单步脚本：

```python
# 爬取阶段从步骤2开始（跳过爬取，直接重算粗排）
CRAWL_START_STEP = 2

# 分析阶段从步骤4开始（跳过LLM分析，直接重排）
ANALYZE_START_STEP = 4
```

各步骤脚本也可**独立运行**（自动处理路径）：

```bash
python steps/step1_crawl.py
python steps/step2_coarse_rank.py
python steps/step3_enrich.py
python steps/step4_rerank.py
```

步骤 3 支持**断点续传**：已处理的 BV 号会跳过，中断后重新运行会继续处理未完成的视频。

---

## XGBoost 模型管理

模型训练数据由外部 CSV 文件维护（路径配置在 `config.py` 的 `TRAIN_DATA_META_PATH`）。

**当训练数据有新增条目时**，运行：

```bash
python train_manager.py
```

- 自动检测新增 BV 号（已训练的部分**不会重复爬取**）
- 只对新增视频进行评论/弹幕/LLM/Embedding 处理
- 合并新旧数据后重新训练并保存模型

强制重训练（即使数据无变化）：

```bash
python train_manager.py --force
```

**特征模式**（在 `config.py` 中配置）：

```python
XGB_FEATURE_MODE = "meta14"   # 只使用14维元数据特征（快速，推荐）
XGB_FEATURE_MODE = "full782"  # 使用完整782维（14维元数据 + 768维文本向量）
```

---

## 推荐名单配置

在 `data/recommend_bvids.txt` 中每行填写一个 BV 号，命中的视频在粗排时获得推荐补正加成：

```
BV1xxxxxxxxx
BV1yyyyyyyyy
```

---

## 注意事项

- **`config.py` 中 `FRESHNESS_REFERENCE_TIME`** 每月必须手动更新为下月1日，否则新鲜度计算基准错误
- `data/freshness_table.json` 首次运行自动生成，之后无需重新生成
- LLM 并发数建议不超过 5，避免触发 Gemini API 频率限制
- 步骤 3 读取人工筛选 CSV 时只取前 35 行，无需删除后面的行
- 若 XGBoost 模型文件不存在，步骤 4 会自动降级为按粗排分数排序输出

---

## 依赖环境

- Python 3.10+
- 主要依赖：`requests` / `aiohttp` / `beautifulsoup4` / `pandas` / `scipy` / `google-genai` / `sentence-transformers` / `torch` / `xgboost` / `scikit-learn`

详见 `requirements.txt`。
