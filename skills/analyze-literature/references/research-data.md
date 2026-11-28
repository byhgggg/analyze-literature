# 如何从整理包取数

单篇从 `package.json` 的 `resources` 按用途找相对路径，新合集从 `research/resources.json` 找 `catalog`、`comparisons` 和 `database`；旧合集清单在 `data/resources.json`。路径相对于对应包的根目录。人读 `reading.md`；程序无需解析 Markdown，也无需猜目录名。

## 一个读本的五类数据

| 资源名 | 一次读取的内容 |
|---|---|
| `metadata` | 一份 JSON 对象，`paper.key` 与 `paper.version` 确定读本，`access`、`coverage` 写明使用材料的范围。 |
| `claims` | 每行一个节点。按 `kind` 选结果、方法、图表或读者评估；保留作者报告、读者重建和未决的归属。 |
| `evidence` | 每行一处来源，含证据 ID、类型、原文定位、核对笔记，以及已有的本地摘录锚点。 |
| `relations` | 每行一项节点间的论证关系，带理由及证据 ID。 |
| `measurements` | 每行一个人工核对的标量、单位和误差分量。文件为空表示尚无此类摘录。 |

后四项均为 UTF-8 JSONL，一行一个 JSON 对象。局部 `M1`、`N1`、`E1` 可在不同论文里重复；跨包标识应包含研究键和版本。合集保留自己的读本代号、数据复用判断和双方的证据链接。[合集布局](collection.md)

下面用标准库逐行读取 v2 单篇的数值。处理第一次取得或搬移后的包时，可先运行 `paper_package.py verify 包目录` 校验原件和数据指纹。

```python
import json
from pathlib import Path

root = Path("outputs/oxygen-24")
manifest = json.loads((root / "package.json").read_text(encoding="utf-8"))
with (root / manifest["resources"]["measurements"]).open(encoding="utf-8") as stream:
    for line in stream:
        measurement = json.loads(line)
        if measurement["observable"] == "resonance_width":
            print(measurement["kind"], measurement["value"], measurement["unit"], measurement["evidence"])
```

## 录入一个数值

给 `paper_package.py author` 传 `--measurements 文件名.json`。外层的研究键与版本将和工作记录核对，内层的数组保存数值。例如下面的自拟行记录一次用模型提取的半径。旧格式的裸数组也能读入，归属需要人工核对。保持同一项目内的对象名和可观测量名一致，跨单位比较前核实定义与换算。

```json
{"paper":{"key":"sample-radius","version":"v1"},"measurements":[{"id":"M1","subject":"sample A","observable":"radius","kind":"extracted","value":2.8,"unit":"mm","uncertainties":[{"label":"reported","minus":0.2,"plus":0.3}],"evidence":["E1"]}]}
```

`kind` 可选 `measured`、`extracted`、`predicted`、`derived`。转引他人实验结果时，除数值所在位置外，保留本文说明实验出处的证据。误差的 `minus`、`plus` 分别是从中心值向下和向上的**非负幅度**；实验、模型、统计等分量各占一项。未知误差留空数组，保留原文报告的置信水平和其他条件在证据里。只有上限、互相关矩阵或整条曲线时，可在证据和图表中保存其原来形式；不要强行转换为中心值和对称误差。旧 v1 包可校验和导入，缺少数值表时只登记题录和已有证据。

## 在原版 PDF 验证位置

PDF 的文件页从首页算作第 1 页。抽取稿的行号适合定位摘录，图表的页码需要回到同版 PDF 核实。先在原文件中找**包含结果或能辨认具体行列的短原文**，再看整页及表注。若结果来自另一研究，在证据笔记中写明是本文采用的输入还是列作对照，并记引用编号。表中另一行有相同数字时，要能辨明实验对象或计算条件。

```text
python "<SKILL_DIR>/scripts/pdf_evidence.py" find paper.pdf "a short phrase from the results"
python "<SKILL_DIR>/scripts/pdf_evidence.py" page paper.pdf 3
python "<SKILL_DIR>/scripts/pdf_evidence.py" check outputs/my-paper work/page-proofs.json --publication
```

如果另一种 PDF 工具的空格或连字符不同，`page` 会输出本核查器的文本。可以从公式前后或对应的表行选原句，随后目视核实数值本身。把找到的物理页写入证据的 `at`，如“PDF 第 3 页，表 I，第 2 行，误差列”。每个单篇各建一份核查清单。例如，`[{"measurement":"M1","evidence":"E2","page":3,"quote":"a short phrase from the results"}]` 中的英文示意文字要换成原页短引，优先含对应读数及限定词。相同裸数字可能出现在摘要、正文、参考文献等多页，需要用上下文消歧。单独登记正文中声明了物理页的其他证据，使用 `evidence`、`page`、`quote` 即可。给测量核对过摘要后，仍要核对同一结果引用的表格、方法和结论页。多个数值共用一个证据编号时，逐条填写各自的 M 编号和对应短引。原文短句的命中只证明位置；仍须核清主语、数值、单位和误差的具体含义。括号误差的来源往往只在表注中出现；如果几个计算结果共用标定量，请写清共享的输入，并说明作者是否给出协方差。

遇到扫描页、公式断字或纯图估读，实际打开渲染页，以同样的 `measurement`、`evidence`、`page` 字段和 `visual` 代替 `quote`。在 `visual` 写明实际看过哪个图表、哪一行或哪个标记、如何读出该量及误差。只要该页有可检索文字，还要填 `context`，用图注、表头或邻近的独特原句在该物理页复核。没有文字层的扫描页可保留人工核验路径，工作记录中保存原页或裁件。工具将人工判断与可自动验证的位置分别列出。新建带数值的 PDF 包时，传入 `--page-proofs work/page-proofs.json`；普通 `verify` 仍可验证旧包。交付后按需用 `check` 重跑原页核查。

## 从交付库核对对象与条件

`python "<SKILL_DIR>/scripts/review_measurements.py" 合集/research/measurements.sqlite` 以只读方式列出共用证据的数值和由拟合、公式等提取或派生的数值。每行 JSON 带读本、测量编号、对象、误差和出处。同一读本与同一证据的 `same_evidence_count` 是引用这处证据的数值总数。加 `--all` 可看其他直接测量。每个读本至少选一项支撑结论的结果；同一句给出多个分组或方法时把相邻两项一起核。

先遮住转录稿，顺着 PDF 上同一行的表头、图例或正文的“分别”还原“条件 → 观测量 → 数值和误差”。例如原文分别为短、长曝光给出 A、B 时，核对 A 对短曝光和 B 对长曝光的两条记录，再看单读与合集有没有在一句话中把短曝光套给两个数。若结果是函数、拟合或差分，代入这一行的具体参数，标明哪几项输入来自本文、哪几项来自外部。分清逐个样本使用的校正与合并样本后得到的估计。关键条件在证据笔记中可查，能区分 SQL 行的条件也应写进 `subject` 或 `observable`。若一行改动，核对它在两个读者入口的表述后重新出包。

## 跨包 SQL

研究需要批量筛选时，用下列命令从指定包重建一个新数据库。不使用 SQLite 的项目只需保留整理包。数据库记录每篇的清单路径和 SHA-256；同一读本重复传入可去重，内容冲突的同键同版本会报错。

```powershell
python "<SKILL_DIR>/scripts/measurement_db.py" "outputs/research/new.sqlite" "outputs/oxygen-24/package.json" "outputs/neutron-skins/collection.json"
```

`papers` 保存题录和阅读范围，`measurements` 保存数值，`uncertainties` 保存每个误差分量，`measurement_evidence` 将数值连到 `evidence` 中的原段。一条结果可以有多个误差、多个证据。统计结果数应从 `measurements` 计数；按证据或分量展开后，一条观测可能占多行。数据是否独立仍须参阅合集中的 `independence` 与 `provenance`。

```sql
SELECT p.paper_key, p.version, m.subject, m.value, m.unit,
       u.label, u.minus, u.plus
FROM measurements AS m
JOIN papers AS p USING (paper_id)
LEFT JOIN uncertainties AS u USING (paper_id, measurement_id)
WHERE m.observable = 'neutron_skin_thickness'
ORDER BY p.paper_key, u.position;
```

同一磁盘中的 `package_path` 相对于数据库所在目录。可把整个输出树移走；单独移动数据库后应重建索引以恢复本地路径。原始 PDF、专题页、数值和证据以对应的版本包为准。
