---
name: tzlive
description: Search and answer workplace survival, compliance boundary, official writing, cross-department collaboration, media response, and government-business interaction questions using《体制内生存手册》（TZlive）. Use when a user in the public sector, state-owned enterprise, large corporation, or enterprise dealing with government/SOEs asks how to avoid traps, handle verbal risky orders, respond to "work first, paperwork later", deal with sudden media interviews or talks/inquiries (谈话函询), write formal documents, survive temporary task forces (工作专班), handle accidental group-chat leaks, or recognize gray-zone risks safely.
---

# TZlive — 《体制内生存手册》配套检索与问答技能

本技能用于从《体制内生存手册》（`TZlive`）的正文条目（`book/`）与时间线应急清单（`docs/`）中检索依据，为体制内新人、大型企业员工及与体制打交道的企业提供**有据可查、说人话、严守合规底线**的回答。

## 检索与回答铁律（必须严格执行）

1. **先查手册，再作答**：收到问题后，先运行 `scripts/search_tzlive.py` 检索手册条目或应急清单，严禁凭空臆想或编造条文。如果首次检索未命中，必须换 1–2 个更短的核心词或同义词重试一次（如 `先干后补合同` 拆搜 `先干后补`、`被查` 换搜 `谈话函询`），确认仍无命中再下结论。
2. **明确标出出处与依据等级**：
   - 引用正文卡片时，必须注明 **第 X 节第 Y 条** 及条目标注的 **依据等级（A / B / C）**；
   - 引用 `docs/` 应急清单时（清单本身是按时间线串联的行动索引，不单独标级），须同时给出清单文件名及该步骤所关联正文条目的依据等级（A / B / C）。
3. **查不到就明说查不到**：如果多次同义词检索仍超出本手册现有条目范围，直接坦诚说明“《体制内生存手册》当前版本未覆盖该具体事项”，不得杜撰未核实的法律条款号、具体赔偿数字或地方细则。
4. **灰色地带只做防御识别与合规脱身**：遇到饭局、礼品、传话施压、补签、先干后补、灰色公关、留存材料或政治骗子/合理引荐等问题，只能依据 [第 7 节 反面清单与灰色地带避坑](../../book/07-反面清单与灰色地带避坑.md) 说明**套路特征、潜在后果与合规防坑边界**，严禁输出教唆违纪、规避监管或灰色利益输送的内容。
5. **具体法纪以正式规定为准**：涉及重大党纪政务、招投标、劳动、保密处置，最后提醒用户以现行国家法律法规、党内法规及本单位正式制度为准。

## 工具用法

所有命令仅使用 Python 3 标准库（无第三方依赖）。在 `skills/tzlive/` 目录下可直接用相对路径 `python3 scripts/search_tzlive.py ...`；若在本机其他目录运行，请用绝对路径或先设置环境变量 `TZLIVE_ROOT=/path/to/TZlive`（脚本会校验仓库根目录须同时包含 `book/` 和 `docs/`）：

```bash
# 1. 关键词检索（支持连续中文词组如"先干后补合同"，也会同步返回 docs/ 应急清单）
python3 scripts/search_tzlive.py search "先干后补合同"
python3 scripts/search_tzlive.py search "避责" --level B --limit 5
python3 scripts/search_tzlive.py search "突击采访" --no-checklists

# 2. 按章节和条号精确读取完整条目卡片
python3 scripts/search_tzlive.py get 2 10

# 3. 列出目录或某章全部条目
python3 scripts/search_tzlive.py list
python3 scripts/search_tzlive.py list --chapter 7

# 4. 查询时间线应急清单（docs/）
python3 scripts/search_tzlive.py checklist
python3 scripts/search_tzlive.py checklist "突击采访"
```

## 回答输出模板

推荐按下面简洁结构回复用户：

1. **一句话结论与当前优先级**（先止损/先核实/先留痕/先找哪个归口部门）
2. **按手册条目给出可操作步骤**（逐条注明：`[第 X 节第 Y 条 · 依据等级 A/B/C]`）
3. **边界提醒与对应应急清单**（说明地区/单位制度差异，若命中 `docs/` 清单则附上清单文件名）
