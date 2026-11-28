# 文献记录的保存与更新

一篇、一个读本、一个目录。生成完整整理包前先取得真实的同版本全文。用户上传的文件保留原始字节；从公开来源下载时核对题名、首页版次和正文，记录实际下载地址。有 PDF 优先保留 PDF，只有网页全文时保留可在本地阅读的完整文件。URL、摘要摘录、OCR 转写和图件可辅助定位。全文尚未取得时，把候选和已有分析保存在待补工作目录，并向读者说明所缺原件。

## 整理包里有什么

| 入口 | 读取用途 |
|---|---|
| `reading.md` | 从研究问题读到核心证据与解释边界的独立文章。首次接触论文时从这里开始。 |
| `index.md` | 连续解读、原文和各专题的阅读入口。 |
| `original/` | 可独立打开的原文。其来源、版本、字节数及 SHA-256 登记在 `package.json`。 |
| `analysis/findings.md`、`analysis/evidence.md` | 先单读结论和边界，按证据编号回查原段、公式、图号或表格行列。 |
| `analysis/methods.md`、`analysis/figures.md`、`analysis/argument.md` | 按已有内容分别展开关键方法、图表与论证关系。缺少可支撑的内容时，在阅读范围中说明。 |
| `data/`、`figures/`、`sources/` | 由 `package.json` 的 `resources` 指向机器可读的数据文件；图件和原文短摘录随包保留。见[数据布局和取数示例](research-data.md)。 |

## 生成与交付

从文献工作区根目录运行下列命令。若技能安装在别处，将脚本名换成该技能脚本的绝对路径，输入与输出仍指向文献工作区。写作阶段可用下文的 schema 1 工作记录，脚本把它拆成可独立阅读的文件。

```text
python "<SKILL_DIR>/scripts/paper_package.py" author "inputs/paper.json" "outputs/paper-v1" --original "inputs/paper-v1.pdf" --source "作者提供的 paper-v1.pdf" --reading "inputs/reading.json"
python "<SKILL_DIR>/scripts/paper_package.py" verify "outputs/paper-v1"
```

`--source` 填原件的实际取得地址或用户提供的文件名，`paper.version` 填已核实的读本，`paper.access` 和 `paper.coverage` 只描述实际读过的材料。更新时先生成到新目录，核对后合并手写批注。需要一个附件时，将整个包目录压缩到其外部，例如 `python -m zipfile -c "outputs/paper-v1.zip" "outputs/paper-v1"`。解压后从 `reading.md` 开始，单篇的 `index.md` 可查专题页。多篇打包见[集合记录](collection.md)。

`--reading` 接收 UTF-8 JSON。例如工作记录的 E1 记载步长减半、误差约降到四分之一时，可写成下面两段。每个实质判断应引向支持它的原文位置；纯粹的开篇问题可以没有引文。检查器核对编号，写作者另需检查段落里的主语、限定词和数值是否与原段一致。

```json
{"paper":{"key":"toy-step","version":"摘录 A"},"reading":{"title":"步长与末时刻的误差","paragraphs":[
  {"text":"把步长减半，末时刻的计算误差会降到多少？","evidence":[]},
  {"text":"作者把步长减半后，末时刻的误差约降至原来的四分之一。这给出了这一次细化的收益；要判定更小的步长下仍保持同样的下降速度，还需要更多计算点。","evidence":["E1"]}
]}}
```

新归档由整理者写好解读再出包。`paper.key` 与 `paper.version` 必须与工作记录一致，批量处理时可以及时发现选错文稿或读本。兼容的旧输入可直接提供内层 `reading` 对象，整理者需自行核对所属版本。要在一段解读后展示原图或表格裁件，可在该段加 `"figure":"N3"`，填同篇中带本地 `asset` 且 `view` 为 `inspected` 的图或表节点，并引用相应证据。迁移未附文稿的历史记录仍可用 `build` 先生成待编草稿。量化 PDF 在命令末尾同时传入 `--measurements 数值摘录.json --page-proofs 原页核查.json`。按[原页核查示例](research-data.md#在原版-pdf-验证位置)把每项数值绑定到一处可复核的来源。定性材料可省略这两个参数。

中英文的章节标签内置。其他语种默认采用英文导航，正文保留目标语言；需要翻译界面时使用 `author … --labels labels.json`，标签表采用单篇渲染器的英文键，另提供 `Original document` 的译文。原文为 HTML 或 Markdown 时，优先用可离线阅读、图像已嵌入的单文件版本；同时检查公式、图例和正文在本地可见。

**先查重。** 用已核对的 DOI、arXiv 主编号与版本、题名/作者交叉匹配，来源不明时用稳定的本地引用键。项目目录可采用“首位作者-年份-短题名/版本”。同一工作的新版本分别保留证据位置；跨版本沿用研究键，同版增量更新沿用仍指同一对象的节点和证据 ID。新版本的变更要比较原文。用户的手写批注单独保留，避免重新渲染时覆盖。批量归档额外写一份索引（研究键、版本、研究问题、主要结论、笔记路径），同一证据的多个引文只计一次。

## 记录字段

| 对象 | 约定 |
|---|---|
| 顶层 | `schema` 固定为数字 1。`paper`、`evidence`、`nodes`、`edges` 必填；后三项是数组，可按材料情况留空。`lead` 可选，填写最能回答问题的少量节点 ID。`inventory` 可选，列出每幅图表的编号、简要用途、页码/位置及详解状态。 |
| paper | `key, title, citation, source, version, access, coverage`。新建记录填写 `paper.original_language`（如 en、zh-CN、fr），从论文正文确认。仅在用户指定成品语言时填写顶层 `output_language`。旧 `paper.language` 作为显式成品语言继续生效。两者皆无且原文语种未知时回退到 en。除 access 外均为文字；citation 给可核实的题录，source 给可打开的版本化来源或用户文件名，version 写实际读本。access 取 full、partial、abstract、metadata。coverage 写实际读到的部分、缺失材料和有意聚焦的范围。题名等不能核实时如实填写“题名未提供”等。 |
| evidence | 每条含 `id`（E1、E2……）、`kind`（text、visual、caption、table、equation、abstract、metadata）、`at`（版本内精确定位）、`note`（该位置承载的具体事实或必要短引）。visual 表示实际看过图像；table 表示看过含表头、脚注的原表。推导或读者评论另写节点。 |
| nodes | 每条含 `id`（N1、N2……）、`kind`（question、premise、figure、table、method、result、claim、assessment）、`text`（可单独读懂的一项命题或对象）、`status`、`evidence`（证据 ID 数组）。可选 `details` 为“按交付语言撰写的字段名 → 文字”的对象。列方法的输入、运算、输出、验证等，或图表的读图观察、图注、作者解释、解释边界，并在各条文字后标明相应证据 ID；不同归属的实质判断可另建节点。 |
| 图、表节点 | 另填 `view`，取 inspected、text-only、unavailable；inspected 必须挂直接图像或原表的证据。可选 `asset` 是真实存在的相对文件名，例如 `figures/fig-2a.png`。有稳定在线分图时也可在 details 给“原图入口”。 |
| edges | 每条含 `from, to`（节点 ID）、`relation`（简短关系，如提出、据此选择、检验、支持、削弱、依赖）、`why`（解释为什么，包含必要条件）、`status, evidence`。同一论断依赖多处证据时填多个 E 编号；前提组合才能推出结论时把共同前提写进 why，避免误读为每条单独充分。 |
| status | reported＝作者明示；reconstructed＝据文重建或读者判断，证据指向重建所依的原文；open＝证据不足，写明具体缺口。前两者需要至少一个可定位证据。不要用主观置信度代替归属判定。 |

只看摘要时，evidence 只能使用 abstract 或 metadata。全文包含的图、公式或程序，仅凭摘要提到时可登记文字描述和待补项。仅有书目信息时优先留待阅读，避免用标题推导具体结果。

## 最小示例

以下自拟摘录只示范文件格式：“步长减半后，末时刻误差约为原来的四分之一。”该记录保留了这项比较和它对阶数的有限提示。

```json
{
  "schema": 1,
  "paper": {"key":"toy-step","title":"步长检验（示例）","citation":"自拟示例，无 DOI","source":"题给摘要","version":"摘录 A","original_language":"zh-CN","access":"abstract","coverage":"仅一句摘要。"},
  "lead": ["N1"],
  "evidence": [
    {"id":"E1","kind":"abstract","at":"摘录 A，第 1 句","note":"步长减半时，误差约降至四分之一。"}
  ],
  "nodes": [
    {"id":"N1","kind":"result","text":"一次步长减半对应约四倍误差下降。","status":"reported","evidence":["E1"]},
    {"id":"N2","kind":"assessment","text":"此次比较与二阶收敛相容。","status":"reconstructed","evidence":["E1"]},
    {"id":"N3","kind":"question","text":"更小步长下是否仍呈二阶收敛？","status":"open","evidence":[]}
  ],
  "edges": [
    {"from":"N1","to":"N2","relation":"支持","why":"若已进入渐近区间，二阶误差在步长减半时约降为四分之一；一次比较还不足以确认已进入该区间。","status":"reconstructed","evidence":["E1"]}
  ]
}
```

## 兼容已有的单文件笔记

在研究工作目录运行。检查器只读输入，`--markdown` 按解析后的成品语言将笔记写到标准输出。内置英文和中文标签；其他语言可通过 --labels 传入译好的标签 JSON（键沿用 scripts/paper_record.py 的英文标签，值为译文），或按相同结构直接生成目标语言笔记。旧记录可兼容读取；重新整理时核对并补填 original_language。先校验工作副本，再生成到临时文件，验证成功后才替换该版的自动生成笔记。若手写内容与旧笔记混合，先合并或另存新版。用其他语言或指定格式时，以校验过的记录为依据输出。

```bash
python3 "<SKILL_DIR>/scripts/paper_record.py" /path/to/paper.json
python3 "<SKILL_DIR>/scripts/paper_record.py" /path/to/paper.json --markdown
```

在 Windows、macOS 或 Linux 上可用以下命令直接写入 UTF-8 文件，示例在研究工作目录运行。新文件须与记录同目录，这样图件和来源链接可以随目录搬移。已有笔记会得到明确报错；更新时输出到同目录的新文件，核对手写内容后再合并。

```text
python "<SKILL_DIR>/scripts/paper_record.py" "papers/A/paper.json" --markdown "papers/A/note.md"
```

### 可回查的文本摘录

如果归档中已有可信的 UTF-8 原文转写，或要让关键数字能在本地重复核查，可在相应 evidence 条目中加可选的 `anchor`。把原始短摘录按版本放在 `sources/`，记下取得它的版本、位置及提取方式。在 `at` 保留论文中的定位；行号用于定位这一份本地文本。用从来源直接取得的文字，自己转述的笔记另存。仅有图片时使用可复查图号及原图，不必为此制造转写。

```json
{"id":"E1","kind":"text","at":"摘录 A，结果段末句","note":"误差随步长减半而下降。","anchor":{"file":"sources/result.txt","lines":[1,1],"quote":"步长减半后，末时刻误差约为原来的四分之一。"}}
```

`lines` 是从 1 开始的闭区间。校验器在指定文件及行区间中查找短引，匹配时仅折叠空白。数字、负号、大小写均保留。引文命中后仍须复核该句是否支持整理者的转述，表头、脚注和单位是否对应。为已有旧记录补引文时可逐条添加。

### 运行记录

用户要求本地记录时，沿用用户指定路径。本项目的测试与调试记录进入 `tests/runs/<运行标识>/`；实际交付的文献包进入 `outputs/`，另一个项目可用自己的同类目录。写入实际任务与范围、执行时间、可确认的模型/工具、技能版本或文件指纹、实际访问的版本链接、访问层级、产物相对路径、核对结论和未解问题；检索附查询，失败附原因与恢复方式。模型标识不明就标明未知。优先保留原始答案和检查器输出，新的尝试另建一条记录并指向前一次。若做能力评估，另存题面、判据、判分者和逐项理由。

保存后打开交付物，抽检证据定位、图注与原图配对、相对路径及对比索引。可下载文件的归档完成状态以实际保存成功为准。
