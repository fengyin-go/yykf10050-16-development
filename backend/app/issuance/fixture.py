"""S11 签发证据核验场景的确定性图谱。

场景合同 ``HT-2026-S11-001`` 是一份专门用于离线核对签发依据的样例合同，
其本轮签发范围同时覆盖任务叙述中的全部情形：

* ``ADOPT-S11-DOWN`` 第九条评估经人工复核 ``REVI-S11-DOWN`` 确认，由高风险
  降级为中风险 —— 等级、置信程度、确认意见同属一份复核依据；
* 打包顺序的下一项 ``RISK-S11-RECOMP`` 因迟到原文补件 ``SRC-DOC-SUPP-S11-01``
  正在重算，本轮只登记为“重算中”，不被签发引用；
* ``ADOPT-S11-HIGH`` 第十二条为一条高风险判定；
* ``ADOPT-S11-UNKNOWN`` 第十四条为一条未知风险（原文在、分类不确定）；
* ``ADOPT-S11-MISS`` 第十六条归档缺页，为一条缺原文记录，与未知风险分账；
* 打包按条目逐条落检查点，第一条（复核降级项）打包后即可模拟中断并续包。

本模块只保存“场景基线事实”，运行期产生的签发单、评估新版本、迟到判断等
写入 :mod:`app.issuance.repository` 的独立表，不修改本文件。
"""
from __future__ import annotations

from typing import Any

CONTRACT_NO = "HT-2026-S11-001"
CONTRACT_SLUG = "HT2026S11001"
SCENARIO_NAME = "签发证据离线核对场景"

CONTRACT: dict[str, str] = {
    "合同编号": CONTRACT_NO,
    "合同名称": "云杉智算平台数据服务采购合同",
    "签约主体": "云杉智算科技（上海）有限公司与北岭数据服务有限公司",
    "签订日期": "2026-11-18",
    "负责人": "审计员·林澈",
    "归档位置": "合同档案库/2026/HT-2026-S11-001/",
    "备注": "含高风险、未知风险、缺原文各一条，并含复核降级与迟到补件重算动态",
}

# 原文文档（位置锚点的根）。
SOURCE_DOCUMENTS: dict[str, dict[str, Any]] = {
    "SRC-DOC-HT-S11-01": {
        "来源标识": "SRC-DOC-HT-S11-01",
        "文档编号": "DOC-HT-S11-01",
        "文档名称": "云杉智算平台数据服务采购合同（签署版）",
        "版本": "2026-11-18 签署版",
        "页数": 24,
        "存档位置": "合同档案库/2026/HT-2026-S11-001/正文签署版.pdf",
        "内容指纹": "sha256:7d2f1c9a4b6e0f8a3c5d7e9b1a2f4c6d8e0b3a5f7c9d1e2b4a6f8c0d3e5b7a91",
        "来源类型": "合同原文",
    },
    "SRC-DOC-SUPP-S11-01": {
        "来源标识": "SRC-DOC-SUPP-S11-01",
        "文档编号": "DOC-SUPP-S11-01",
        "文档名称": "第十条附件二《数据处理附录》（迟到原文补件）",
        "版本": "2026-12-04 补件版",
        "页数": 6,
        "存档位置": "合同档案库/2026/HT-2026-S11-001/补件/数据处理附录_20261204.pdf",
        "收件时间": "2026-12-04T18:05:00+08:00",
        "内容指纹": "sha256:b41e77a0d2c94f6b8e1a3d5c7f092b4e6a8d1c3f5b7e9a0d2c4f6b8e1a3d5c7f",
        "摘要": "附录载明乙方将客户日志数据传输至境外关联云节点，未约定跨境安全评估与最小化范围。",
        "来源类型": "迟到原文补件",
    },
    "SRC-REVI-S11-DOWN": {
        "来源标识": "SRC-REVI-S11-DOWN",
        "文档编号": "REVI-S11-DOWN",
        "文档名称": "人工复核记录 REVI-S11-DOWN（第九条降级确认）",
        "来源类型": "人工复核确认",
        "复核人": "法务复核·周衡",
        "确认时间": "2026-12-04T16:20:00+08:00",
    },
    "SRC-GAP-S11-ORIG": {
        "来源标识": "SRC-GAP-S11-ORIG",
        "文档编号": "GAP-S11-ORIG",
        "文档名称": "缺失条款/原文登记 GAP-S11-ORIG（第十六条缺页）",
        "来源类型": "缺失原文登记",
        "登记人": "档案管理·沈括",
        "登记时间": "2026-12-04T09:05:00+08:00",
    },
}

# 条款原文与稳定位置。char_start/char_end 由 build_location() 按摘录在正文中的
# 实际偏移计算，保证离线核对时可以切片复核。
CLAUSES: list[dict[str, Any]] = [
    {
        "条款编号": "CLAU-S11-09",
        "合同条款号": "第九条",
        "条款标题": "验收与质量保证",
        "文档来源": "SRC-DOC-HT-S11-01",
        "页码": "P11",
        "段落序号": 3,
        "正文": (
            "9.1 乙方应按甲方确认的技术规格交付算力与数据服务。\n"
            "9.2 甲方应在交付后及时组织验收。\n"
            "9.3 乙方交付的算力服务应在上线后十五个工作日内完成验收；"
            "验收不合格的，乙方应在十个工作日内无偿整改，"
            "整改期间视为逾期交付，每逾期一日按合同总额的0.3%支付违约金。\n"
            "9.4 本条项下违约金累计不超过合同总额的10%。"
        ),
        "原文摘录": (
            "9.3 乙方交付的算力服务应在上线后十五个工作日内完成验收；"
            "验收不合格的，乙方应在十个工作日内无偿整改，"
            "整改期间视为逾期交付，每逾期一日按合同总额的0.3%支付违约金。"
        ),
        "原文可核对": True,
    },
    {
        "条款编号": "CLAU-S11-10",
        "合同条款号": "第十条",
        "条款标题": "数据安全与跨境传输",
        "文档来源": "SRC-DOC-HT-S11-01",
        "页码": "P12",
        "段落序号": 1,
        "正文": (
            "10.1 乙方应采取符合《中华人民共和国数据安全法》《中华人民共和国个人信息保护法》"
            "要求的技术与管理措施保护甲方数据；涉及数据出境的，按附件二《数据处理附录》执行。\n"
            "10.2 乙方发生数据安全事件的，应在二十四小时内通知甲方并配合处置。"
        ),
        "原文摘录": (
            "10.1 乙方应采取符合《中华人民共和国数据安全法》《中华人民共和国个人信息保护法》"
            "要求的技术与管理措施保护甲方数据；涉及数据出境的，按附件二《数据处理附录》执行。"
        ),
        "原文可核对": True,
        "备注": "附件二《数据处理附录》签署时未随卷，2026-12-04 以补件形式迟到。",
    },
    {
        "条款编号": "CLAU-S11-12",
        "合同条款号": "第十二条",
        "条款标题": "保密义务与违约责任",
        "文档来源": "SRC-DOC-HT-S11-01",
        "页码": "P13",
        "段落序号": 1,
        "正文": (
            "12.1 乙方违反保密义务的，应向甲方支付合同总额50%的违约金；"
            "违约金不足以弥补甲方损失的，乙方还应赔偿全部差额损失，且本款违约金不设上限。\n"
            "12.2 逾期付款的，每逾期一日按应付未付金额的万分之五支付违约金。"
        ),
        "原文摘录": (
            "12.1 乙方违反保密义务的，应向甲方支付合同总额50%的违约金；"
            "违约金不足以弥补甲方损失的，乙方还应赔偿全部差额损失，且本款违约金不设上限。"
        ),
        "原文可核对": True,
    },
    {
        "条款编号": "CLAU-S11-14",
        "合同条款号": "第十四条",
        "条款标题": "数据成果与知识产权",
        "文档来源": "SRC-DOC-HT-S11-01",
        "页码": "P16",
        "段落序号": 3,
        "正文": (
            "14.1 双方对各自原有知识产权保留权利。\n"
            "14.2 合作过程中产生的成果归属由双方另行书面约定。\n"
            "14.3 双方应在合作过程中妥善处理相关数据及成果，"
            "具体权利义务按照行业惯例及届时另行协商的安排执行。"
        ),
        "原文摘录": (
            "14.3 双方应在合作过程中妥善处理相关数据及成果，"
            "具体权利义务按照行业惯例及届时另行协商的安排执行。"
        ),
        "原文可核对": True,
    },
    {
        "条款编号": "CLAU-S11-16",
        "合同条款号": "第十六条",
        "条款标题": "不可抗力",
        "文档来源": "SRC-DOC-HT-S11-01",
        "页码": "P18",
        "段落序号": 1,
        "正文": "",
        "原文摘录": "",
        "原文可核对": False,
        "缺失说明": "签署版 PDF 归档扫描件第18页缺失，第十六条（不可抗力）正文与签署页均不在卷内。",
    },
]

CLAUSE_BY_NO: dict[str, dict[str, Any]] = {c["条款编号"]: c for c in CLAUSES}

# 评估编号 -> 条款编号。
EVAL_CLAUSE: dict[str, str] = {
    "RISK-S11-DOWN": "CLAU-S11-09",
    "RISK-S11-RECOMP": "CLAU-S11-10",
    "RISK-S11-HIGH": "CLAU-S11-12",
    "RISK-S11-UNKNOWN": "CLAU-S11-14",
    "RISK-S11-MISS": "CLAU-S11-16",
}

MODEL_VERSION = "risk-model-3.2.0（模型版本 RM-2026.09-v3）"

# 评估版本的追加式基线。每条记录本身就是一份“有效依据”：
# 等级、置信程度、确认意见、依据标识、原文位置锚点共同冻结在同一版本行上。
BASELINE_VERSIONS: list[dict[str, Any]] = [
    {
        "version_id": "EVV-S11-DOWN-1",
        "eval_no": "RISK-S11-DOWN",
        "version": "v1",
        "seq": 1,
        "model_version": MODEL_VERSION,
        "grade": "高风险",
        "confidence": 0.88,
        "basis_id": "BASIS-S11-DOWN-V1",
        "source_id": "SRC-DOC-HT-S11-01",
        "review_no": None,
        "opinion": "",
        "status": "model_initial",
        "parent_version_id": None,
        "change_note": "模型初判：第九条9.3按合同总额0.3%/日计违约金，命中高风险特征。",
        "reason": (
            "第九条9.3约定整改期间视为逾期交付、每逾期一日按合同总额0.3%支付违约金，"
            "模型命中“按合同总额比例按日计罚”高风险特征，初判高风险（置信0.88）。"
        ),
        "created_at": "2026-12-03T21:10:00+08:00",
    },
    {
        "version_id": "EVV-S11-DOWN-2",
        "eval_no": "RISK-S11-DOWN",
        "version": "v2",
        "seq": 2,
        "model_version": MODEL_VERSION,
        "grade": "中风险",
        "confidence": 0.86,
        "basis_id": "BASIS-S11-DOWN-R2",
        "source_id": "SRC-REVI-S11-DOWN",
        "review_no": "REVI-S11-DOWN",
        "opinion": (
            "经核对第九条第3款原文并结合第9.4款“违约金累计不超过合同总额10%”的封顶约定，"
            "模型将整改期间的按日违约金单句按无上限高风险条款判定，依据不足。"
            "同意将 RISK-S11-DOWN 由高风险降级为中风险，置信程度确认为0.86；"
            "本复核结论与所引原文位置共同构成本轮签发的有效依据。"
        ),
        "status": "review_confirmed",
        "parent_version_id": "EVV-S11-DOWN-1",
        "change_note": "人工复核 REVI-S11-DOWN 确认降级：存在9.4累计封顶10%，不构成无上限违约金。",
        "reason": "复核确认降级后的结论版本，是本轮签发引用的唯一有效依据。",
        "created_at": "2026-12-04T16:20:00+08:00",
    },
    {
        "version_id": "EVV-S11-RECOMP-1",
        "eval_no": "RISK-S11-RECOMP",
        "version": "v1",
        "seq": 1,
        "model_version": MODEL_VERSION,
        "grade": "中风险",
        "confidence": 0.62,
        "basis_id": "BASIS-S11-RECOMP-V1-PARTIAL",
        "source_id": "SRC-DOC-HT-S11-01",
        "review_no": None,
        "opinion": "",
        "status": "partial_initial",
        "parent_version_id": None,
        "change_note": "仅依据第十条10.1正文初评；附件二《数据处理附录》未随卷。",
        "reason": "第十条正文要求数据安全措施并指向未到卷的附件二，信息不完整，初评中风险（0.62）。",
        "created_at": "2026-12-03T21:14:00+08:00",
    },
    {
        "version_id": "EVV-S11-HIGH-1",
        "eval_no": "RISK-S11-HIGH",
        "version": "v1",
        "seq": 1,
        "model_version": MODEL_VERSION,
        "grade": "高风险",
        "confidence": 0.94,
        "basis_id": "BASIS-S11-HIGH-V1",
        "source_id": "SRC-DOC-HT-S11-01",
        "review_no": None,
        "opinion": "",
        "status": "model_final",
        "parent_version_id": None,
        "change_note": "模型分类定稿，无复核覆盖。",
        "reason": (
            "第十二条12.1约定违反保密义务支付合同总额50%违约金、不设上限并可叠加全部差额损失，"
            "同时命中“高额比例违约金（权重0.92）”“不设上限”“损失叠加赔偿”三项高风险特征，"
            "判定高风险，置信0.94。"
        ),
        "created_at": "2026-12-03T21:12:00+08:00",
    },
    {
        "version_id": "EVV-S11-UNKNOWN-1",
        "eval_no": "RISK-S11-UNKNOWN",
        "version": "v1",
        "seq": 1,
        "model_version": MODEL_VERSION,
        "grade": "未知",
        "confidence": 0.31,
        "basis_id": "BASIS-S11-UNKNOWN-V1",
        "source_id": "SRC-DOC-HT-S11-01",
        "review_no": None,
        "opinion": "",
        "status": "model_uncertain",
        "parent_version_id": None,
        "change_note": "模型置信低于采纳阈值，输出未知并转人工复核。",
        "reason": (
            "第十四条14.3仅约定“按行业惯例及届时另行协商”，授权范围与成果归属无明确表述；"
            "模型各类概率熵过高，置信0.31低于采纳阈值0.60，按规则输出未知风险，不臆断等级。"
        ),
        "created_at": "2026-12-03T21:15:00+08:00",
    },
    {
        "version_id": "EVV-S11-MISS-1",
        "eval_no": "RISK-S11-MISS",
        "version": "v1",
        "seq": 1,
        "model_version": MODEL_VERSION,
        "grade": "缺原文",
        "confidence": None,
        "basis_id": "BASIS-S11-MISS-ORIG",
        "source_id": "SRC-GAP-S11-ORIG",
        "review_no": None,
        "opinion": "",
        "status": "blocked_missing_source",
        "parent_version_id": None,
        "change_note": "原文缺页，评估无法定位依据，阻断定级。",
        "reason": (
            "第十六条位于签署版PDF第18页，归档扫描件该页缺失，无法提供原文位置与摘录，"
            "本轮不出具风险等级；缺失事实已登记 GAP-S11-ORIG，按缺原文单独记录。"
        ),
        "created_at": "2026-12-04T09:05:00+08:00",
    },
]

# 打包顺序：逐条生成证据/范围记录并落检查点。
# 第 1 项即复核降级项，fault_after=1 可在“打包完第一项之后”模拟中断；
# 第 2 项是正在重算的迟到补件项，只形成范围中的“重算中”记录，不产生采用标识。
PACK_STEPS: list[dict[str, Any]] = [
    {
        "key": "down",
        "kind": "evidence",
        "adoption_id": "ADOPT-S11-DOWN",
        "version_id": "EVV-S11-DOWN-2",
        "category": "复核降级",
        "adoption_reason": (
            "该评估 v2 已经人工复核 REVI-S11-DOWN 确认（复核状态=已确认）；"
            "文件所列等级（中风险）、置信程度（0.86）与确认意见同源于依据 BASIS-S11-DOWN-R2，"
            "且原文位置指向第九条9.3/9.4。本轮签发引用复核确认结论，模型 v1 高风险仅保留谱系。"
        ),
    },
    {
        "key": "recomp",
        "kind": "pending",
        "eval_no": "RISK-S11-RECOMP",
        "pending_status": "重算中",
        "reason": (
            "第十条附件二《数据处理附录》为 2026-12-04 18:05 迟到的原文补件（SRC-DOC-SUPP-S11-01），"
            "风险评估正在按补件重算 v2，截至签发依据截止时间尚无定稿有效依据；"
            "本轮签发不引用任何重算结论，仅在签发范围中登记该待决项。"
        ),
    },
    {
        "key": "high",
        "kind": "evidence",
        "adoption_id": "ADOPT-S11-HIGH",
        "version_id": "EVV-S11-HIGH-1",
        "category": "高风险",
        "adoption_reason": (
            "RISK-S11-HIGH@v1 是当前定稿的模型评估版本，无已确认复核覆盖；"
            "第十二条12.1原文可按页码与字符区间离线复核，高风险等级与置信0.94同属依据 "
            "BASIS-S11-HIGH-V1，满足本轮签发引用条件。"
        ),
    },
    {
        "key": "unknown",
        "kind": "evidence",
        "adoption_id": "ADOPT-S11-UNKNOWN",
        "version_id": "EVV-S11-UNKNOWN-1",
        "category": "未知风险",
        "adoption_reason": (
            "RISK-S11-UNKNOWN@v1 的有效结论就是“未知”（置信0.31低于采纳阈值），"
            "第十四条14.3原文位置完整可核对；按规则不得替模型臆断等级，"
            "本轮以采用标识 ADOPT-S11-UNKNOWN 将其作为未知风险单独入账，并保留人工复核入口。"
        ),
    },
    {
        "key": "miss",
        "kind": "evidence",
        "adoption_id": "ADOPT-S11-MISS",
        "version_id": "EVV-S11-MISS-1",
        "category": "缺原文",
        "adoption_reason": (
            "第十六条归档扫描缺第18页（GAP-S11-ORIG），RISK-S11-MISS 没有可核对原文与定级依据；"
            "本轮采用“缺原文登记”处置而非风险等级，采用标识 ADOPT-S11-MISS 与未知风险记录分账，"
            "待补件到位后另行评估与签发。"
        ),
    },
]

# 审核人后续触发“风险评估重跑分类”时的确定性脚本化新版本。
RERUN_SPECS: dict[str, dict[str, Any]] = {
    "RISK-S11-HIGH": {
        "model_version": "risk-model-4.0.0-rc1（模型版本 RM-2026.12-v4）",
        "grade": "中风险",
        "confidence": 0.69,
        "basis_id": "BASIS-S11-HIGH-V2-RERUN",
        "status": "model_rerun",
        "change_note": (
            "分类重跑（2026-12-05）：新版模型加入违约金合理性与条款上下文特征后，"
            "第十二条12.1虽含50%固定比例与不设上限表述，但被识别为谈判地位对等的保密违约条款，"
            "分类由高风险调整为中风险，置信0.69。旧版 v1 结论仍由签发证据文件冻结引用。"
        ),
        "reason": "新版分类结果，与 v1 构成版本谱系；不覆盖任何历史版本。",
    },
    "RISK-S11-DOWN": {
        "model_version": "risk-model-4.0.0-rc1（模型版本 RM-2026.12-v4）",
        "grade": "中风险",
        "confidence": 0.90,
        "basis_id": "BASIS-S11-DOWN-V3-RERUN",
        "status": "model_rerun",
        "change_note": "新模型重跑与复核确认结论一致（中风险），置信提升至0.90。",
        "reason": "重跑结果与既有复核降级结论一致。",
    },
    "RISK-S11-UNKNOWN": {
        "model_version": "risk-model-4.0.0-rc1（模型版本 RM-2026.12-v4）",
        "grade": "低风险",
        "confidence": 0.72,
        "basis_id": "BASIS-S11-UNKNOWN-V2-RERUN",
        "status": "model_rerun",
        "change_note": "新模型结合条款模板库将第十四条14.3识别为常见的成果归属兜底表述，重判低风险。",
        "reason": "重跑分类结果。",
    },
}

# 迟到补件重算完成后新增的判断（有独立来源）。
LATE_RECOMPLETION: dict[str, Any] = {
    "eval_no": "RISK-S11-RECOMP",
    "version": "v2",
    "model_version": MODEL_VERSION,
    "grade": "高风险",
    "confidence": 0.89,
    "basis_id": "BASIS-S11-RECOMP-V2-SUPP",
    "source_id": "SRC-DOC-SUPP-S11-01",
    "status": "finalized_after_late_supplement",
    "change_note": "迟到补件《数据处理附录》到位后完成重算：附录载明向境外关联云节点传输客户日志且无安全评估。",
    "reason": (
        "依据迟到原文补件 DOC-SUPP-S11-01（来源标识 SRC-DOC-SUPP-S11-01，独立于合同正文来源）"
        "重算，跨境传输细节使第十条风险升高为高风险（置信0.89）；该判断形成于首轮签发之后，"
        "不回溯改写已签发证据，应由后续签发轮次引用。"
    ),
}

# 镜像到通用业务模块（合同/条款/风险评估/人工复核/缺失条款）的当前态行，
# 让审计人也能经既有 /api/{module} 资源接口回到风险评估。
MIRROR_CONTRACT_FIELDS = {
    "合同编号": CONTRACT_NO,
    "合同名称": CONTRACT["合同名称"],
    "签约主体": CONTRACT["签约主体"],
    "签订日期": CONTRACT["签订日期"],
    "负责人": CONTRACT["负责人"],
    "附注": "S11 签发证据核验场景合同；签发结果见 /api/issuance",
}

MIRROR_REVIEW = {
    "复核编号": "REVI-S11-DOWN",
    "原评估结果": "RISK-S11-DOWN@v1：高风险（置信0.88）",
    "复核意见": BASELINE_VERSIONS[1]["opinion"],
    "最终结论": "中风险（复核确认降级，置信0.86，依据 BASIS-S11-DOWN-R2）",
    "负责人": "法务复核·周衡",
    "附注": "对应签发采用标识 ADOPT-S11-DOWN；原文位置 CLAU-S11-09 第九条9.3/9.4",
}

MIRROR_GAP = {
    "合同编号": CONTRACT_NO,
    "缺失类型": "原文缺失：第十六条不可抗力签署页（归档PDF第18页）缺失",
    "影响程度": "高",
    "补救建议": "向签约方调取第十六条签署页原件并补扫归档；补件到位前不对 RISK-S11-MISS 定级",
    "负责人": "档案管理·沈括",
    "附注": "缺失登记 GAP-S11-ORIG；签发证据采用标识 ADOPT-S11-MISS",
}
