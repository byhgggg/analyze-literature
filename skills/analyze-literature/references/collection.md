# 保存可复查的跨篇比较

## 从两篇到完整合集

先把各篇记录、阅读稿、数值与原页证明放在工作目录，在新的输出位置创建单篇包及合集的 `collection.json`。以下 `<SKILL_DIR>` 指宿主加载的技能目录。

```text
python "<SKILL_DIR>/scripts/paper_package.py" author work/a/record.json result/papers/a --original papers/a.pdf --source "a.pdf" --reading work/a/reading.json --measurements work/a/numbers.json --page-proofs work/a/proofs.json
python "<SKILL_DIR>/scripts/paper_package.py" author work/b/record.json result/papers/b --original papers/b.pdf --source "b.pdf" --reading work/b/reading.json --measurements work/b/numbers.json --page-proofs work/b/proofs.json
python "<SKILL_DIR>/scripts/collection_record.py" result/collection.json --publish --reading work/collection-reading.json
python "<SKILL_DIR>/scripts/collection_record.py" result/collection.json --verify-publication --require-measurements --database result/research/measurements.sqlite
```

这个例子要求两篇都有数值。收录纯定性工作时省去 `--require-measurements`，无需制造数字。正式验收会将实际数据库与读本重建结果比较。出现错误时修订工作稿再构建，不要用删掉原有测量、手写目录或迁移草稿代替缺失成果。

用户要求保存多篇文献的比较、维护集合或交付机器可读的综合记录时，在同一成果目录中保留各篇的完整论文包，并用 `collection.json` 记录各版本之间的比较。每份集合围绕一个研究问题，每条比较只陈述一项有证据可追溯的判断。

写完比较后，只读 `claim` 和 `independence`，再与 `provenance` 对读。若枚举只适用于其中一层，可把“各自新采集的量”和“加入外部输入得到的推断”拆成两条，分别判断各自是否复用。不同测量方法影响 `comparability`；`independence` 要回到该条命题实际使用的采集、校准或拟合输入。单篇正文与合集也采用相同口径。

## 合集目录

```text
review/
  reading.md                 导读，开头可直达研究数据、各篇解读与原文
  comparisons.md             可单独阅读的跨篇比较，逐项链接证据
  collection.json            问题、读本和比较的编辑入口
  research/
    measurements.sqlite      可查询的全库
    resources.json           资源角色、路径、版本和派生关系
    catalog.jsonl            每个读本一行，含版本、范围和本地路径
    comparisons.jsonl        每个比较一行，含双方观察及带读本代号的证据链接
  papers/
    timing-v1/
      package.json           论文包清单
      index.md               本版读者入口
      analysis/evidence.md   本版证据，保留 e1 等显式锚点
    timing-v2/
      ...                    第二份完整论文包
```

上图只展示比较涉及的入口。交付时保留每篇完整目录，包括原文、分项分析、结构化记录和实际使用的图表。按单篇归档流程直接将各份论文包生成到 `review/papers/` 的不同子目录中，再编辑集合记录。移动或压缩时选中整个 `review/`。

## 集合格式

下面的示例比较同一计时实验的两个版本，文件名和数值均为示意。两个原件均为英文，合集未指定翻译。

```json
{
  "schema": 1,
  "question": "Does the revised timing estimate represent an independent experiment?",
  "papers": [
    {"id": "timing-v1", "record": "papers/timing-v1/package.json"},
    {"id": "timing-v2", "record": "papers/timing-v2/package.json"}
  ],
  "comparisons": [
    {
      "claim": "Both versions use the same timing records. A change in trial selection shifts the mean.",
      "comparability": "conditional",
      "basis": "Both report the arithmetic mean in milliseconds. The revised estimate excludes warm-up trials.",
      "independence": "shared",
      "provenance": "The revised methods identify the same records from dataset T.",
      "sides": [
        {"paper": "timing-v1", "observation": "The mean including warm-up trials is 4 ms.", "evidence": ["E1"]},
        {"paper": "timing-v2", "observation": "The mean excluding warm-up trials is 3 ms.", "evidence": ["E2", "E3"]}
      ]
    }
  ]
}
```

| 字段 | 填法 |
|---|---|
| `schema`、`question`、`output_language` | `schema` 为整数 `1`。`question` 写读者想解决的问题，默认沿用成员的共同原文语种，原文语种混合时用英文。用户明确要求翻译时填 `output_language`（旧记录的 `language` 仍有效）。 |
| `papers` | 至少一个读本。`id` 用唯一、易辨识的版本代号，以英文字母或数字开头，可含 `. _ -`。`record` 使用从 `collection.json` 所在目录向下到该读本 `package.json` 的相对路径，推荐用 `/`。 |
| 版本 | 单篇记录保留既有 `paper.key` 和 `paper.version`。同一研究的不同版本用不同的集合 `id`；同一路径和同一 `(key, version)` 只能收录一次。各版 `E1` 等编号仅在本版内有效。 |
| `comparisons` | 顺序即阅读顺序。仅做索引或只有一份读本时可填 `[]`。每项含一句具体 `claim`，以及恰好两个不同读本的 `sides`。三篇以上可以用同一问题下的多项成对比较表示，也可以在文字综合中明确叙述其他关系。 |
| `sides` | `paper` 指向该版集合 `id`；`observation` 说明本版实际观察、作者限定和材料范围；`evidence` 含至少一个该版中存在的证据 ID。把用于判断口径与数据来源的证据也列入对应一侧。 |
| `comparability`、`basis` | 依命题填 `direct`（可直接比较）、`conditional`（有限条件下可比）、`not-comparable`（量或口径不可比）或 `unknown`（材料尚不足）。`basis` 解释依据与适用条件，必要时说明需要补查哪张表、哪项定义或哪个版本。 |
| `independence`、`provenance` | 针对支撑本命题的数据或推导，填 `independent`（来源独立）、`shared`（复用）、`overlapping`（部分重叠）或 `unknown`（独立性待核）。`provenance` 写原文能确定的出处、复用关系或缺口。作者、仪器或题名相似均不足以单独确认复用与否。 |

## 校验与读取

新合集用上方的 `--publish --reading …` 一次生成导读、逐项比较、研究清单和 SQLite。在 `--verify-publication` 中，程序会将实际数据库与成员读本重新对照。与单篇一同移动或完整解压后，可再次运行该检查。

旧工作流仍可用 `--package-index INDEX.md` 保留独立导航和 `data/resources.json`；当时生成的合集继续使用原名和相对路径。在新的输出目录中重建改稿，避免覆盖读者的工作。

导读围绕共同问题，说明每篇增加了什么、哪些证据重叠、还缺什么。若同批数据被重分析，在导读正文点明复用的对象，把说明数据来源的原文证据挂到这一句。若判断采集相互独立，给支持该判断的采集说明。原文未交代时，说明缺少什么才可判定。将这篇导读作为 UTF-8 JSON 用 `--reading "inputs/review-reading.json"` 传入发布命令。段落的 `evidence` 列出对应读本及证据，纯过渡句可使用空数组。仅做资料索引时可使用从记录生成的默认导读。

```json
{
  "title": "Why does the revised mean fall?",
  "paragraphs": [
    {
      "text": "The original mean of 4 ms included warm-up trials. Removing them from the same records gives 3 ms in the revision. The change reflects selection within one experiment.",
      "evidence": ["timing-v1:E1", "timing-v2:E2", "timing-v2:E3"]
    }
  ]
}
```

兼容旧记录时，可继续在 `papers[].record` 中填写 `paper.json` 的相对路径，含既有的 `..` 引用。常规校验会读取每一份旧记录。生成单独的综合前，为旧记录备好同目录的 `note.md` 和被引证据锚点。下列命令对旧记录和新论文包均适用，也支持混合集合。它按输出所在目录生成链接，保留现有同名文档。

```powershell
python -X utf8 "<SKILL_DIR>/scripts/collection_record.py" "outputs/review/collection.json" --markdown "outputs/review/comparison.md"
```

正文使用作者选定的成品语言；内置导航支持英文与中文，其他语言可沿用英文导航。交付前至少打开一项关键比较的两边链接，核对读本、原文位置、可比条件和独立性依据。通过结构校验只说明引用可以追踪，证据能否支持论断仍需阅读原文。

## 从合集筛选有条件可比的结果

新版 `research/resources.json` 使用整数 `schema: 1`，声明 `canonical_collection`、按读本代号索引的 `paper_packages`，以及各资源的路径。所有文件路径都相对于合集根目录。两份 JSONL 按 `collection.json` 的声明顺序派生，各行可独立解析。编辑论文元数据、证据或比较后应重新生成这些视图。

以下 Python 示例从资源清单打开目录和比较表，筛出有条件可比的命题，逐侧输出版本、材料范围、观察和可点击的证据位置。把 `root` 指向任一已发布合集即可运行。

```python
import json
from pathlib import Path

root = Path("outputs/review")
manifest = root / "research/resources.json"
if not manifest.is_file():
    manifest = root / "data/resources.json"  # Earlier collection layout
resources = json.loads(manifest.read_text(encoding="utf-8"))["resources"]

def rows(role):
    with (root / resources[role]).open(encoding="utf-8") as stream:
        for line in stream:
            yield json.loads(line)

papers = {p["id"]: p for p in rows("catalog")}
for comparison in rows("comparisons"):
    if comparison["comparability"] == "conditional":
        print(comparison["claim"], comparison["basis"], comparison["provenance"])
        links = {ref["id"]: ref["href"] for ref in comparison["evidence_links"]}
        for side in comparison["sides"]:
            paper = papers[side["paper"]]
            print(paper["key"], paper["version"], paper["access"], paper["coverage"])
            print(side["observation"], [links[f"{side['paper']}:{eid}"] for eid in side["evidence"]])
```

每个读本的 `package` 指向可独立校验的 `package.json`，`original` 对应本版原文，`source` 与 `original_source` 分别取自单篇研究记录与原文来源登记。`reading` 指向单篇导读，旧版包回退到 `index.md`。`evidence_data` 指向证据表，第 1 版为 JSON 数组，第 2 版为 JSONL。`evidence_links[].href` 使用 URL 编码，直接作为合集根目录页面中的链接即可使用。跨版本连接使用 `读本代号:证据号`，同名 `E1` 在不同论文中可以各自出现。
