from dataclasses import dataclass

from .schemas import Operator as Op, COLLECTIVE_OPERATORS, VALUELESS, INTERVAL, TEXT

AREA_BASIS = "主判矿物扫描表面分类面积占比，以岩心像元（含未定类、排除岩心范围外）为分母；缺失统计为未知，零检出须有统计行。"
DEPTH_BASIS = "已扫描深度区间，使用记录的深度基准，不代表钻孔总深度。"

NUMERIC = (Op.GT, Op.GTE, Op.LT, Op.LTE, Op.EQ)
RELATIVE = (Op.HIGH, Op.LOW)


@dataclass(frozen=True)
class FieldSpec:
    meaning: str
    data_type: str
    unit: str | None
    source: str
    statistical_basis: str
    operators: tuple[Op, ...]
    executable: tuple[Op, ...]
    fuzzy_rules: tuple[str, ...] = ()

    def argument_shape(self, op):
        if op in VALUELESS:
            return "none"
        if op in INTERVAL:
            return "interval"
        if op in TEXT:
            return "string"
        if op == Op.COMPOSITION:
            return "reference"
        return "integer" if self.data_type == "integer" else "number"


FIELDS = {
    "analysis_id": FieldSpec("解译 ID", "integer", None, "hyperspectral_analysis", "本地记录 ID", NUMERIC, NUMERIC),
    "borehole_code": FieldSpec("钻孔编号", "string", None, "borehole_index", "来源内孔号",
                                (Op.EXACT,), (Op.EXACT,)),
    "borehole_name": FieldSpec("钻孔名称", "string", None, "borehole_index", "来源内名称",
                              (Op.EXACT,), (Op.EXACT,)),
    "borehole_id": FieldSpec("本地钻孔 ID", "integer", None, "borehole_index", "本地 ID", NUMERIC, NUMERIC),
    "box_code": FieldSpec("箱号", "string", None, "hyperspectral_analysis", "原始字符串",
                          (Op.EXACT,), (Op.EXACT,)),
    "source_scope": FieldSpec("来源项目或批次", "string", None, "borehole_index", "原始业务来源",
                              (Op.EXACT,), (Op.EXACT,)),
    "analysis_version": FieldSpec("解译版本", "string", None, "hyperspectral_analysis", "记录版本",
                                  (Op.EXACT,), (Op.EXACT,)),
    "depth_reference": FieldSpec("深度基准", "string", None, "hyperspectral_analysis", DEPTH_BASIS,
                                  (Op.EXACT,), (Op.EXACT,)),
    "mineral_count": FieldSpec("检出矿物种类数", "integer", "种", "mineral_statistics",
                              AREA_BASIS, NUMERIC + RELATIVE, NUMERIC, ("relative_high", "relative_low")),
    "depth": FieldSpec("扫描深度区间", "interval", "m", "hyperspectral_analysis", DEPTH_BASIS,
                       (Op.OVERLAPS, Op.WITHIN, Op.NEAR, Op.RANGE), (Op.OVERLAPS, Op.WITHIN),
                       ("distance_near", "distance_range")),
    "depth_from": FieldSpec("起始深度", "number", "m", "hyperspectral_analysis", DEPTH_BASIS,
                            NUMERIC + RELATIVE, NUMERIC, ("relative_high", "relative_low")),
    "depth_to": FieldSpec("终止深度", "number", "m", "hyperspectral_analysis", DEPTH_BASIS,
                          NUMERIC + RELATIVE, NUMERIC, ("relative_high", "relative_low")),
    "mineral_area_pct": FieldSpec("目标矿物主判面积占比", "number", "%", "mineral_statistics",
                                  AREA_BASIS, NUMERIC + RELATIVE + (Op.NEAR, Op.RANGE), NUMERIC,
                                  ("relative_high", "relative_low", "distance_near", "distance_range")),
    "description": FieldSpec("岩心语义描述", "string", None, "semantic_index", AREA_BASIS,
                             (Op.SEMANTIC,), ()),
    "composition": FieldSpec("矿物组成", "composition", "%", "mineral_statistics", AREA_BASIS,
                             (Op.COMPOSITION, *COLLECTIVE_OPERATORS), ()),
}


@dataclass(frozen=True)
class AnalysisCapability:
    name: str
    meaning: str
    suitable: str
    inputs: str
    data: str
    limitation: str
    metric: str
    unit: str
    higher_first: bool


# 仅在这里维护集合分析的业务语义，字段注册、RAG、解释和展示共同使用。
ANALYSIS_CAPABILITIES = {
    Op.OUTLIER: AnalysisCapability("矿物组成差异程度", "与同一可比检测集合中其他有效岩心的平均 Bray-Curtis 差异",
        "发现独特、差异较大的矿物组成", "候选岩心范围", "有效矿物组成、检测集合一致",
        "每组至少三条有效岩心才可形成有意义的相对排序；组间检测项目不同，不直接跨组计算距离；相对差异不代表地质异常。",
        "平均组成差异程度", "%", True),
    Op.RARE: AnalysisCapability("数据集低频矿物分析", "按目标矿物实际有统计行的岩心计算检出频率，取每条岩心中最低的有效检出频率",
        "发现含有目前扫描集合中较少检出矿物的岩心", "候选岩心范围", "规范矿物 ID、像元数、有效统计",
        "各矿物至少两条有效检测记录；缺失统计不计入分母；仅表示所选数据集的检出频率，不代表自然界稀有程度。",
        "最低检出频率", "%", False),
    Op.DIVERSITY: AnalysisCapability("检出矿物种类多样性", "统计有正像元数的规范矿物种类数",
        "比较岩心中检出矿物种类的丰富程度", "候选岩心范围", "有效分类统计及规范矿物 ID",
        "使用检出种类数而非单种面积比例；不同检测项目可能影响种类数，不能推断未检测矿物。",
        "检出矿物种数", "种", True),
    Op.ADJACENT: AnalysisCapability("纵向相邻岩心组成差异", "在同孔、记录深度精确相接、解译版本及深度基准一致的记录之间计算 Bray-Curtis 差异",
        "识别已有扫描区间之间较明显的矿物组成变化", "候选钻孔和深度范围", "真实扫描区间、解译版本、可比组成",
        "只计算有可靠记录邻接的区间，不跨扫描缺口或重叠冲突；深度基准均未登记时仅按同孔已记录深度相接比较。",
        "与前一区间组成差异", "%", True),
    Op.TYPICAL: AnalysisCapability("矿物组成典型程度", "与同一可比检测集合中其他有效岩心的平均 Bray-Curtis 差异，差异越小越接近该组典型组成",
        "选取当前候选集合中相对具有代表性的岩心", "候选岩心范围", "有效矿物组成、检测集合一致",
        "每组至少三条有效岩心，组间检测项目不同，不直接跨组计算距离；只代表当前可比集合，不代表区域总体地质特征。",
        "平均组成差异程度", "%", False),
}
