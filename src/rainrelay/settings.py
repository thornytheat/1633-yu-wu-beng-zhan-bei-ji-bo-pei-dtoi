PROJECT_NAME = "雨污泵站备机拨配"
ROLE = "排水泵站调配员"
MODEL_LABEL = "主子空间残差"
TARGET = "anomaly"
UNIT = "残差"
ACTION_LABEL = "建立备机拨配候选"
RESERVE_LABEL = "兼容备机运输窗口"
DEFAULT_DAY = 144
DEFAULT_BUDGET = 12
REPORT_LAG = 1
GROUPS = ("沿江低位站", "旧城区合流", "新区中继站", "郊区边界站")
SIGNAL_NAMES = ("power_density", "hydraulic_work", "shock", "rain_memory")
WATCH_FEATURE = "power_density"
METRIC_LABEL = "与事后报警对照的 Brier 分数"
FIELD_LABELS = {
    "inflow": "入站流量 m³/h",
    "kw": "运行功率 kW",
    "head": "泵扬程 m",
    "vibration": "振动幅度 mm/s",
    "rain": "前六小时降雨 mm",
    "transit": "运输窗口 min",
    "mate": "具备兼容备机",
}
FIELD_BOUNDS = {
    "inflow": (50, 950),
    "kw": (8, 118),
    "head": (2.5, 24),
    "vibration": (0.2, 8.6),
    "rain": (0, 79),
    "transit": (0, 100),
    "mate": (0, 1),
}
CRITICAL_FIELDS = frozenset(("inflow", "mate", "transit"))
