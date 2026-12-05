# 合同审查台

本地NLP模型根据合同条款段落判断风险级别与缺失条款，展示判断依据并将模糊条款交给人工复核。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 合同登记 | `contract` | 合同 | 合同编号、合同名称、签约主体 |
| 条款抽取 | `clause` | 条款 | 条款编号、条款内容、条款分类 |
| 风险模型 | `risk_model` | 风险模型 | 模型版本、训练样本、准确率值 |
| 风险评估 | `risk_result` | 风险评估 | 评估编号、条款编号、风险等级 |
| 人工复核 | `review` | 人工复核 | 复核编号、原评估结果、复核意见 |
| 条款模板 | `template` | 条款模板 | 模板名称、条款分类、标准表述 |
| 缺失条款 | `gap` | 缺失条款 | 合同编号、缺失类型、影响程度 |
| 签约主体 | `party` | 签约主体 | 主体名称、信用等级、历史纠纷 |
| 期限管理 | `deadline` | 期限 | 期限编号、起算日期、截止日期 |
| 修订记录 | `amendment` | 修订记录 | 修订编号、修订内容、修订原因 |
| 关键词库 | `keyword` | 关键词 | 关键词、风险权重、匹配模式 |
| 训练样本 | `train_data` | 训练样本 | 样本编号、条款原文、标注结果 |
| 版本比对 | `compare` | 版本比对 | 比对编号、源版本号、目标版本 |
| 法规库 | `statute` | 法规 | 法规编号、法规名称、发布单位 |
| 纠错反馈 | `feedback` | 纠错 | 纠错编号、原预测项、正确结果 |
| 义务矩阵 | `obligation` | 义务矩阵 | 义务编号、责任主体、义务内容 |
| 违约金条款 | `penalty` | 违约金 | 条款编号、触发条件、计算方式 |
| 历史合同 | `history` | 历史合同 | 合同编号、合同摘要、履行状态 |
| 批量审核 | `batch` | 批量审核 | 批次编号、合同数量、审核进度 |
| 审核报告 | `report` | 审核报告 | 报告编号、合同编号、风险汇总 |

## 签发证据（离线核对导出）

审核报告新增“签发证据文件”导出：把一轮合同签发所引用的每条风险判断冻结为可离线核对的证据，
每条都带**原文位置**（文档编号、条款号、页码、段落、字符区间与原文摘录，可切片复核）、
**评估版本**（版本标识、模型版本、追加式版本链）和**确认意见**（人工复核编号与意见），
并给出稳定的**结果标识**（`EV-...`）与**签发标识**（`ISS-...`）。

内置核验场景合同 `HT-2026-S11-001`，恰好覆盖任务叙述的全部情形：

| 采用标识 | 情形 | 结论 | 依据 |
| --- | --- | --- | --- |
| `ADOPT-S11-DOWN` | 第九条评估经 `REVI-S11-DOWN` 复核确认而降级（打包第 1 项） | 高风险 0.88 → **中风险 0.86** | `BASIS-S11-DOWN-R2`（等级/置信/意见同一份依据） |
| `ADOPT-S11-HIGH` | 第十二条保密违约金 | **高风险 0.94** | `BASIS-S11-HIGH-V1`（`EVV-S11-HIGH-1`） |
| `ADOPT-S11-UNKNOWN` | 第十四条表述模糊、模型低置信 | **未知 0.31**（原文可核对，单独入账） | `BASIS-S11-UNKNOWN-V1` |
| `ADOPT-S11-MISS` | 第十六条归档缺页 | **缺原文**（位置标记不可核对，与未知风险分账） | `GAP-S11-ORIG` |
| —（范围待决） | 第十条迟到原文补件 `SRC-DOC-SUPP-S11-01` 到达后重算 | 签发时“重算中”，不被本轮引用 | 补件来源独立登记 |

关键保证：

- **可复查的签发范围**：一次签发对应一个范围标识与明确的采用清单、分类计数和未纳入项；
  缺失原文与未知风险在文件中分别成段（`未知风险记录` / `缺失原文记录`）。
- **打包可中断、可续包**：按 5 个打包步骤逐条持久化检查点；`POST /api/issuance`
  传 `simulate_interrupt_after=1` 可在第一项打包后模拟中断（状态 `interrupted`），
  再 `POST /api/issuance/{id}/pack` 续包封存，产物与一次打包一致。
- **下载重试领取同一份结果**：证据文件封存后不可变，按签发标识或结果标识重复领取得到
  逐字节相同的文件（`ETag` 为整文件 SHA-256，支持 `If-None-Match` → 304）；
  中断后重试同一 URL 即可，两个下载件引用的评估编号集合与哈希完全一致。
- **同依据复核**：`POST /api/issuance/{id}/verify` 逐条回查版本链，确认文件所列等级、
  置信程度、确认意见与同一 `basis_id` 版本行一致，并切片复核原文位置。
- **版本谱系不被重跑覆盖**：`POST /api/issuance/risk-evaluations/{eval_no}/rerun`
  只追加新版本（如 `RISK-S11-HIGH` v1 高风险 → v2 中风险）；旧证据文件仍冻结
  `EVV-S11-HIGH-1`，可凭版本标识回到风险评估定位当时结论并看到新旧双向链接。
- **后来新增判断各有单独来源**：`POST /api/issuance/contracts/{contract_no}/late-judgments`
  把迟到补件重算结果登记为带独立 `source_id` 的新版本，不回写已封存签发。
- 场景数据同时镜像到通用模块（合同/条款/风险评估/人工复核/缺失条款），
  审计人也可用既有 `/api/risk_result?keyword=RISK-S11` 等接口回到风险评估。

主要接口（均在后端 8000 端口）：

```text
GET  /api/issuance/scenario                          场景图谱与打包顺序
POST /api/issuance                                    创建并打包签发（可模拟中断）
GET  /api/issuance                                    签发单列表
GET  /api/issuance/{issuance_id}                      签发元数据（含完整证据文档）
POST /api/issuance/{issuance_id}/pack                 从检查点续包
GET  /api/issuance/{issuance_id}/evidence             下载签发证据文件（JSON）
GET  /api/issuance/results/{result_id}/evidence       凭结果标识下载
POST /api/issuance/{issuance_id}/verify                逐条依据核对
GET  /api/issuance/risk-evaluations/{eval_no}         风险评估结论 + 版本链
GET  /api/issuance/risk-evaluations/{eval_no}/versions
POST /api/issuance/risk-evaluations/{eval_no}/rerun   重跑分类（追加新版本）
POST /api/issuance/contracts/{no}/late-judgments      迟到补件新增判断（独立来源）
GET  /api/report/issuance-evidence                    审核报告导出别名（无参取最近封存，没有则当场签发）
POST /api/report/issuance                            审核报告页创建签发别名
```

前端在侧边栏“签发证据”（`/issuance`）提供生成、下载、核对、版本追溯/重跑和迟到判断界面；
审核报告工作台右上角也有“签发证据（离线核对）”入口。

### 一键端到端核对

后端启动后（`cd backend && ./run.sh`），运行仅用标准库的核对脚本，
它会真实走一遍“中断打包 → 续包 → 中断下载 → 两次下载对照 → 逐条核对 →
同依据复核 → 重跑谱系 → 迟到判断”的完整流程，并把两个下载件、中断片段、
`checks.json` 和 Markdown 报告写到 `/workspace/verify-output/`：

```bash
cd backend
.venv/bin/python scripts/verify_issuance_scenario.py \
  --base-url http://127.0.0.1:8000 --out /workspace/verify-output
```

后端验收测试：`cd backend && .venv/bin/python -m pytest tests/ -q`
（`tests/test_issuance_evidence.py` 覆盖中断续包、两次下载一致性、同依据核对、
重跑谱系、迟到独立来源、幂等与路由注册，共 19 个用例）。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
