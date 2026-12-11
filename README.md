# checklist-workshop（清单工坊）

把需求文档、实施方案、会议记录、Excel、聊天记录等材料，变成一张**能照着做的执行清单**（单文件 HTML），并支持在这张清单上持续增量修改。

每项待办写清七件事：**需求来源、业务场景、表单名称、触发时机、调整方案、操作方式、完成标准**。判断标准只有一条：一个没参与过沟通、不懂这套系统的人，打开清单能知道这条需求是谁提的、为什么提、去哪里做、改成什么、怎么做、做到什么程度算完。

## 功能

| 场景 | 输入 | 输出 |
|---|---|---|
| 新建清单 | 需求材料 + 客户系统现状 | `<材料名>_执行待办清单.html` |
| 新建清单（有未明确事项） | 同上 | HTML + `<材料名>_待明确事项决策表.xlsx` |
| 更新清单 | 已有 HTML + 本次改动要求 | 就地修改的 HTML（保留原有勾选） |

- 按「应用/模块 → 表单/对象」两层分组，同表单内按 P0 → P1 → P2 排序
- 支持搜索、状态筛选、负责人筛选、勾选保存、复制未完成、导出 Markdown、打印、重置
- 未明确事项在左侧单独列出，并同步导出成决策 Excel 供客户逐条拍板
- 单文件 HTML，CSS/JS 全部内联，双击即可离线打开

## 目录结构

```
SKILL.md                        技能说明：触发时机、开工前信息收集、六条底线、9 步工作流程
README.md                       本文件
AGENTS.md                       项目级指令：技能文件与客户信息隔离、提交前隐私检查清单
assets/
  checklist.template.html       清单模板，只替换 /*__DATA__*/ 占位符
  example-data.js               可直接替换的示例数据（含待明确事项）
references/
  writing-guide.md              七要素写法、正反例、反问话术、交付前自检
scripts/
  build_decisions_xlsx.py       由 PENDING JSON 生成决策 Excel
  verify_checklist.py           交付前必跑的自动复核脚本
.github/
  workflows/release.yml         推送 v* 标签后自动打包 ZIP 并创建 Release
```

## 快速开始

1. 复制 `assets/checklist.template.html` 到你保存清单的目录。
2. 把模板中的 `/*__DATA__*/` 替换成数据脚本（字段见 `assets/example-data.js`）。
3. 填写 `<head>` 中三个 meta：`checklist-id`、`checklist-title`、`checklist-version`。
4. 运行复核脚本，退出码为 `0` 或 `2` 才能交付：

```powershell
python scripts/verify_checklist.py "<材料名>_执行待办清单.html" --new
python scripts/verify_checklist.py "<清单>.html" --update "<原清单>.html"   # 更新场景
```

5. 有未明确事项时，导出 `PENDING` 为临时 JSON 并生成决策表，生成后删除临时 JSON：

```powershell
python scripts/build_decisions_xlsx.py pending.json "<材料名>_待明确事项决策表.xlsx" --title "<材料名>待明确事项决策表"
```

## 复核脚本

`scripts/verify_checklist.py` 只做机器能判断的结构性检查：

| 类别 | 检查内容 |
|---|---|
| 清单身份 | 三个 meta 齐全，且不是模板占位值 |
| 身份格式 | `checklist-id` 符合「项目简写-清单主题」 |
| 条目结构 | 每条有 id、title，编号不重复 |
| 七要素 | 每条七个字段齐全 |
| 多清单隔离 | 缓存键按 `checklist-id` 区分，未退回全局旧键 |
| 离线可用 | 无外部 CDN/字体/图片引用 |
| 更新一致性 | 身份未改、保留条目标题未改、版本号已递增 |

退出码：`0` 全部通过；`1` 有错误，**必须修完重跑，不得交付**；`2` 仅警告，可交付但需向用户说明。

脚本查不了内容质量，交付前仍需按 `SKILL.md` 6.3 节和 `references/writing-guide.md` 第十一节逐条人工自检。

## 清单身份与进度

清单会被反复修改，也可能同时存在多份，因此依赖 `<meta name="checklist-id">` 识别身份：

- 生成规则：全小写，只用字母、数字、短横线，「项目-主题」两段式，例如 `demo-contract-commission`
- 新建后**永不更改**；更改等于新清单，之前的勾选全部看不到
- 本机勾选按 `checklist_progress_v2:<checklist-id>` 分开保存，多份清单互不覆盖
- **示例与文档中一律使用 `demo` 等中性占位，不得出现真实客户名或其拼音**

更新清单时只做增量修改：保留原有 `id`、`title` 和 `checklist-id`，删条目不重排编号，版本号递增。

## 环境依赖

- Python 3.8+
- `openpyxl`（仅 `build_decisions_xlsx.py` 需要）

```powershell
pip install openpyxl
```

`verify_checklist.py` 只使用 Python 标准库。

## 数据格式

待办项字段：`id`、`title`、`priority`、`owner`、`origin`、`background`、`form`、`trigger`、`plan`、`steps`、`standard`、`source`（可选）、`preset`（可选）。

未明确事项字段：`id`、`app`、`form`、`title`、`origin`、`background`、`question`、`proposal`、`impact`。

完整说明见 `SKILL.md`「数据字段说明」一节，写法要求见 `references/writing-guide.md`。

## 发布与打包

推送以 `v` 开头的 Tag 后，GitHub Actions（`.github/workflows/release.yml`）会自动：

1. 下载该 Tag 的源码归档。仓库使用 SHA-256 对象格式，`actions/checkout` 按 SHA 取 ref 会报 `couldn't find remote ref`，所以改用 `codeload` 下载；
2. 校验 `SKILL.md` 的 frontmatter `name` 为 `checklist-workshop`，并检查它引用的 `assets/`、`references/`、`scripts/` 文件全部存在；
3. 打包 `checklist-workshop-<版本>.zip`，ZIP 顶层为同名技能目录，解压即符合 Agent Skills 规范；
4. 创建 GitHub Release 并上传 ZIP，Release 已存在时覆盖上传。

首次发布：

```powershell
git tag v1.0.0
git push origin v1.0.0
```

说明：

- Tag 必须指向已推送到 `master` 的提交，workflow 才能取到完整源码；
- `GITHUB_TOKEN` 由仓库自动提供，workflow 已声明 `permissions: contents: write`；
- 仓库 Settings → Actions → General 的 Workflow permissions 需允许读写；
- 本地产物 `checklist-workshop-*.zip` 已被 `.gitignore` 中的 `*.zip` 覆盖，不会被误提交。

## 版本管理约定

- 生成的清单 HTML 和决策 Excel 是**交付物，不进版本库**，已在 `.gitignore` 中按 `*_执行待办清单.html`、`*_待明确事项决策表.xlsx` 忽略
- 中间文件（`pending.json`、`data.json`、草稿、截图、日志）同样忽略
- 提交前确认没有把真实客户名、客户系统表单名、内网地址等敏感信息写进示例数据、注释或文档

## 边界

- 不负责写方案文档、写代码、做汇报 PPT
- 不编造背景、数据、客户名、负责人、需求来源
- 客户还没定的口径不替客户决定，放进「待明确事项」和决策 Excel
- 材料互相矛盾时列出来问用户，不自行选一个
