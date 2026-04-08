# ================================================================
# hachimi_v3 统一配置文件
# 所有可调参数集中于此，无需修改其他文件
# 用法: 在其他模块中 from config import XXX 即可使用
# ================================================================

import os

# ── 流程控制 ─────────────────────────────────────────────────────
# 爬取阶段：运行 main_crawl.py，执行步骤1（爬取）+ 步骤2（粗排）
# 分析阶段：运行 main_analyze.py，执行步骤3（深度分析）+ 步骤4（重排）
# 每个步骤也可单独运行对应的 steps/stepX_xxx.py

CRAWL_START_STEP  = 1   # 爬取阶段起始步骤：1=从爬取开始，2=跳过爬取直接粗排
ANALYZE_START_STEP = 3  # 分析阶段起始步骤：3=从深度分析开始，4=跳过分析直接重排

# ── 输出目录与文件命名 ────────────────────────────────────────────
OUTPUT_DIR    = os.path.join(os.path.dirname(__file__), "output")
FILE_PREFIX   = "202604"  # ⚠️ 每月需修改，格式 YYYYMM

# 各步骤输出文件（{prefix} 会被 FILE_PREFIX 替换）
STEP1_FILENAME    = "{prefix}_step1_metadata.json"       # 步骤1：原始元数据
STEP2_FILENAME    = "{prefix}_step2_coarse_rank.csv"     # 步骤2：粗排全量结果（人工筛选用）
SELECTED_FILENAME = "{prefix}_selected.csv"              # 人工筛选后的文件（用户手动保存）
STEP3_FILENAME    = "{prefix}_step3_enriched.json"       # 步骤3：深度分析结果
STEP4_FILENAME    = "{prefix}_step4_final.csv"           # 步骤4：最终重排结果
LOG_FILENAME      = "{prefix}_run.log"                   # 运行日志

# 步骤3读取人工筛选CSV时，只取前N行有效数据（不需要删除后面的行）
TOP_N_SELECTED = 35

# ── 视频爬取参数 ──────────────────────────────────────────────────
# 关键词列表，支持 OR（去重合并）或 AND（笛卡尔积组合）模式
KEYWORDS      = ["哈基米", "哈基米音乐", "曼波"]
KEYWORD_MODE  = "OR"   # "OR"=各关键词独立搜索后去重合并；"AND"=关键词两两组合搜索

# 每个关键词搜索的页数（搜索页，每页约30个结果）
NUM_PAGES = 30

# 分区ID过滤（只爬取这些分区的视频），空列表=不过滤
# 常用分区：17=鬼畜调教, 21=音MAD, 22=人力VOCALOID, 26=纯音乐
TIDS: list = []  # 空列表表示不限分区

# 搜索时间范围（格式: "YYYY-MM-DD"）
TIME_BEGIN = "2026-03-01"
TIME_END   = "2026-04-01"
RECENT_DAYS = None  # 若设置（如 7），则按最近N天搜索，忽略 TIME_BEGIN/TIME_END

# 最低播放量过滤（对应SQL中 DELETE WHERE 播放量 < 1000）
MIN_VIEW_COUNT = 1000

# ── 粗排参数 ──────────────────────────────────────────────────────
# ⚠️ 每月必须修改：粗排新鲜度基准时间，固定为当月月末
FRESHNESS_REFERENCE_TIME = "2026-04-01 00:00:00"

# 新鲜度预计算表路径（首次运行自动生成，之后复用）
FRESHNESS_TABLE_PATH = os.path.join(os.path.dirname(__file__), "data", "freshness_table.json")

# 推荐名单文件路径（每行一个BV号，如 BV1xxxxx）
# 命中推荐名单的视频会获得 RECOMMEND_BOOST 的加成
RECOMMEND_LIST_PATH = os.path.join(os.path.dirname(__file__), "data", "recommend_bvids.txt")

# 推荐名单来源视频配置
# 步骤1开始前会自动爬取此视频的评论区，提取其中出现的BV号作为推荐名单
RECOMMEND_SOURCE_BVID       = "BV1q2Puz2EVa"  # ⚠️ 推荐名单来源视频的BV号，按需修改
RECOMMEND_SOURCE_MAX_PAGES  = 10               # 爬取来源视频评论区的最大页数（每页约10条）
RECOMMEND_AUTO_UPDATE       = True             # True=每次步骤1前自动更新名单；False=跳过，直接用已有文件

# 哈气补正：弹幕中出现以下关键词时，乘以 DANMAKU_BOOST
DANMAKU_JUDGE_KEYWORDS = ["？", "神作"]
DANMAKU_BOOST = 1.1

# 补档补正：标题中出现"补档"时，乘以 BACKUP_BOOST
BACKUP_KEYWORD = "补档"
BACKUP_BOOST   = 1.2

# 推荐补正：BV号在推荐名单中时，乘以 RECOMMEND_BOOST
RECOMMEND_BOOST = 1.1

# ── 评论爬取参数 ──────────────────────────────────────────────────
COMMENT_MAX_PAGES   = 5   # 每个视频最多爬取的评论页数（每页约10条）
FETCH_REPLY         = False  # 是否爬取二级评论（开启会大幅增加请求量）
COMMENT_CONCURRENCY = 5      # 评论爬取并发数（信号量控制）

# ── 弹幕爬取参数 ──────────────────────────────────────────────────
DANMAKU_CONCURRENCY = 5  # 弹幕爬取并发数

# ── LLM 参数 ──────────────────────────────────────────────────────
# API Key 优先从此处读取，若为空则从 .env 文件的 GEMINI_API_KEY 读取
LLM_API_KEY     = ""  # 留空则自动读取 .env 文件中的 GEMINI_API_KEY
LLM_MODEL       = "gemini-3.1-flash-lite-preview"  # Gemini 模型名
LLM_CONCURRENCY = 3    # LLM 并发数（避免触发 Gemini rate limit，建议≤5）
LLM_MAX_RETRIES = 3    # LLM 调用失败时的最大重试次数

# LLM 分析提示词（请根据你的使用场景自行填写）
# 输出须为 JSON，字段需与 modules/llm_analyze.py 中的 Pydantic schema 对应：
#   is_valid_target, core_viewpoints, sentiment_analysis, keywords,
#   user_focus, video_ratings (technical_skill/creativity/humor/curiosity/healing_cuteness),
#   representative_quote, overall_evaluation
# 模板变量：{info_video} {info_honors} {info_comment} {info_danmaku}
LLM_PROMPT = """
# 请在此填写你的 LLM 分析提示词
"""

# ── Embedding 参数 ────────────────────────────────────────────────
# 使用的中文文本向量化模型（首次使用会自动下载）
EMBEDDING_MODEL = "shibing624/text2vec-base-chinese"

# 各文本字段的加权融合权重（必须合计为1.0）
EMBEDDING_FIELD_WEIGHTS = {
    "title":               0.10,
    "core_viewpoints":     0.28,
    "overall_evaluation":  0.20,
    "user_focus":          0.16,
    "sentiment_analysis":  0.13,
    "representative_quote":0.07,
    "keywords":            0.06,
}

# ── XGBoost 参数 ──────────────────────────────────────────────────
# 模型文件路径
XGB_MODEL_PATH = os.path.join(os.path.dirname(__file__), "models", "xgb_ranker.joblib")

# 已训练过的BV号记录文件（用于增量训练，避免重复爬取）
XGB_TRAINED_BV_PATH = os.path.join(os.path.dirname(__file__), "models", "trained_bvids.json")

# XGBoost 训练数据源（只增不减，新增条目触发重训练）
TRAIN_DATA_META_PATH = os.path.join(os.path.dirname(__file__), "train_data_meta.csv")

# 特征维度选择：
# "meta14" = 只使用14维元数据特征（快速，推荐）
# "full782" = 使用完整782维（14维元数据 + 768维文本向量）
XGB_FEATURE_MODE = "meta14"

# XGBoost 运行设备："cuda"（GPU加速）或 "cpu"
XGB_DEVICE = "cuda"

# GridSearchCV 超参搜索空间
XGB_GRID_PARAMS = {
    "ranker__n_estimators":  [50, 100, 200],
    "ranker__max_depth":     [2, 3, 4],
    "ranker__learning_rate": [0.05, 0.1, 0.15],
    "ranker__subsample":     [0.8, 1.0],
}

# ── API URLs ──────────────────────────────────────────────────────
BILIBILI_SEARCH_URL   = "https://search.bilibili.com/video"
BILIBILI_DETAIL_BASE  = "https://www.bilibili.com/video/{bvid}"
BILIBILI_COMMENT_URL  = "https://api.bilibili.com/x/v2/reply/wbi/main"
BILIBILI_PAGELIST_URL = "https://api.bilibili.com/x/player/pagelist"
BILIBILI_DANMAKU_URL  = "http://comment.bilibili.com/{cid}.xml"
GEMINI_TEST_URL       = "https://generativelanguage.googleapis.com"  # API连通性测试用

# ── 请求控制参数 ──────────────────────────────────────────────────
REQUEST_TIMEOUT          = 15    # 单次请求超时时间（秒）
REQUEST_MAX_RETRIES      = 3     # 请求失败最大重试次数
REQUEST_DELAY_MIN        = 0.5   # 请求间随机延迟下限（秒）
REQUEST_DELAY_MAX        = 1.5   # 请求间随机延迟上限（秒）
VIDEO_DETAIL_CONCURRENCY = 10    # 视频详情页并发请求数

# ── 进度条格式（全流程统一） ─────────────────────────────────────
TQDM_BAR_FORMAT = "{desc}: {bar:30} {percentage:3.0f}% | {n_fmt}/{total_fmt} | {elapsed}<{remaining}"

# ── 辅助函数：获取各步骤实际文件路径 ────────────────────────────
def get_output_path(filename_template: str) -> str:
    """将文件名模板中的 {prefix} 替换为实际前缀，返回完整路径"""
    filename = filename_template.replace("{prefix}", FILE_PREFIX)
    return os.path.join(OUTPUT_DIR, filename)
