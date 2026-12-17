# model-audit-skill

在 macOS 上用同一套题抽测模型，比较不同客户端、渠道、推理档位或日期的表现。技能名为 `model-audit`。可以先离线出题、判卷和复算，再决定是否调用已登录的客户端。

- **能力与稳定性**　中英文 IQ 题单、逐题判分、长上下文召回、长输出完整性和短指令检查。
- **身份与路由**　对照身份问答、数字序列指纹、分词器统计和客户端事件。Codex 可额外关联本地 Magpie 日志，查看实际返回的模型标识、重试、首字延迟和用量。
- **重复测量**　支持多轮、成组对照、历史比较、基线检查、单次阈值监测，以及用自己的样本训练本地参考库。

首次结果可以作为基线。判断性能变化时要检查题目、档位、有效样本量和路由是否可比。数字排名只覆盖参考库中的候选，自述与相似度都无法证明后端身份。

## 效果预览

以下终端摘要和截图使用同一组虚构模型与数据，种子为 42。

```text
codex magpie/example/model-a high quick seed 42 有效 4/4 答对 11/12 served example/model-a example/model-a 81.25%
codex magpie/example/model-b high quick seed 42 有效 4/4 答对 9/12 served example/model-b example/model-b 63.50%
```

用浏览器离线打开 `report.html`，按轮次比较各模型的答题、指纹与性能。展开「查看本轮详情」可核对错题、日志和样本摘要。

![虚构抽测报告，两个模型同轮答对 11 题和 9 题，首字延迟分别为 420 毫秒和 1.25 秒](docs/preview-report.png)

## 环境

| 用途 | 所需环境 |
| --- | --- |
| 离线自检、出题与复算 | macOS、`/usr/bin/sandbox-exec`、Python 3（建议 3.11 或更高）、支持全局 Web Crypto 的 Node.js（建议 22 或更高）。按顺序查找 `/opt/homebrew/bin/node`、`/usr/local/bin/node`。 |
| 实测 | 任选已登录的 Codex CLI（须已配置 `magpie` 提供方）或 Antigravity CLI（`agy`）。按顺序在 `~/.local/bin`、`/opt/homebrew/bin`、`/usr/local/bin` 查找相应程序。客户端需支持脚本使用的执行参数与 JSON 事件格式。 |
| 图片题与 PNG | macOS 的 `/usr/bin/osascript` 和 AppKit。图片题限 Codex。 |

Python 仅用标准库。Node.js 可通过 Homebrew 安装，需在上表所列路径之一提供可执行文件。离线 JavaScript 模块、题库和检测器随附，安装时无需运行 pip 或 npm。离线计算通过系统沙盒禁网。实测沿用客户端登录状态，无需向脚本提供 API 密钥。

## 安装

首次安装需要 Git 和空闲的目标路径。已有同名技能时先核对目录内容。

```sh
mkdir -p ~/.agents/skills
git clone 'https://github.com/violin321/model-audit-skill.git' ~/.agents/skills/model-audit
```

在终端设置脚本路径并自检。后面的命令沿用同一终端中的 `audit` 变量。

```sh
audit=~/.agents/skills/model-audit/scripts/run.py
python3 -B "$audit" check
```

成功时输出“通过锁版、三档题单、双重复算和工具事件排除”，退出码为 0。自检核对随附文件摘要、题数、判分一致性和异常输入处理。它可以在没有模型客户端或用户配置的环境中运行。使用支持该技能目录的助手时，重新加载技能或新开会话，入口为 [SKILL.md](SKILL.md)。

## 先离线试用

```sh
python3 -B "$audit" sheet --level 'quick' --seed 42
python3 -B "$audit" identity-sheet --level 'quick'
python3 -B "$audit" challenges --fixed 1 2 3
python3 -B "$audit" models --client 'reference'
python3 -B "$audit" history
python3 -B "$audit" run --help
```

`quick`、`standard`、`full` 分别有 12、23、46 题。把第一条命令对应的答案存成 UTF-8 文件 `answers.txt`，按顺序每行写一题，如 `1: 12`。在该文件所在目录执行下列命令，级别和种子应与出题时一致。

```sh
python3 -B "$audit" grade answers.txt --level 'quick' --seed 42
```

## 预览计划和控制费用

下列计划使用 Antigravity 默认选择，省略显式模型时可离线预览。第一条只发一张整卷，第二条含三组数字和一张整卷，调用上限分别为 1 次和 4 次。

```sh
python3 -B "$audit" run --client 'agy' --count 0 --plan
python3 -B "$audit" run --client 'agy' --plan
```

使用 Codex 时先列出本机 Magpie 目录，再用目录里的完整 ID 和支持的档位替换示例值。`example/demo` 是虚构的模型 ID。脚本读取 `~/.codex/magpie-models.json` 的 `models` 数组，使用可见且支持 API 的条目及其 `slug`、`supported_reasoning_levels`。完整 ID 最后一个斜杠前的部分为渠道。

```sh
python3 -B "$audit" models --client 'codex'
python3 -B "$audit" run --client 'codex' --model 'example/demo' --effort 'high' --count 0 --plan
python3 -B "$audit" run --client 'codex' --channel 'example' --model 'demo' --effort 'high' --against 'example/demo@low' --count 0 --plan
```

也可以仅为当前命令设置 Codex 默认值。下面预览双客户端各一轮的计划，共最多 8 次。命令行参数优先于同名环境设置。省略模型或档位时，只在相应候选唯一时自动选择。目录缺失、找不到匹配或存在歧义时停止。

```sh
MODEL_AUDIT_CODEX_MODEL='example/demo' MODEL_AUDIT_CODEX_EFFORT='high' python3 -B "$audit" run --plan
```

**确认配置、总上限和费用后，移除对应命令的 `--plan` 才会发送题目。** `run` 和 `sample` 实测会消耗订阅额度或产生按量费用。计划统计脚本发起的答题次数，客户端内部重试、实际 token 数和计费以服务方记录为准。逐题模式、多轮、重试、长上下文和采样都会影响用量。`models --client agy` 及显式指定 agy 模型的计划会执行 `agy models`，可能访问客户端服务。`sample --plan` 还会读取客户端版本。

默认单轮、单并发、每次超时 225 秒、零追加重试。`--rounds` 控制轮数，`--retries` 控制常规题重试次数。`--individual` 将整卷拆成逐题请求。`--no-iq` 关闭 IQ，`--count 0` 关闭数字题。更多组合见 [技能用法](SKILL.md)。

## 结果与隐私

- `run` 实测将结果放入 `~/.local/share/model-audit/` 下独立的运行目录。`report.md` 和 `report.html` 用于阅读，`summary.json` 用于复算统计和比较，`--png` 额外生成每行摘要图。
- 摘要可能包含渠道、模型 ID、档位、版本、用量、观测值和失败原因。Codex 尝试关联 `~/.config/magpie/usage.jsonl` 和 `routing/` 下当日新增的同会话记录。缺失或冲突时，路由证据可能不足。分享结果前请检查这些字段。
- `--save-numbers` 额外保存 `numbers.json`，可用于 `detect`。`sample` 会保存数字样本，`enroll` 和 `retrain` 会写入本机参考库及训练结果。请妥善保管这些文件。
- `history` 显示运行目录名。`compare 目录名A 目录名B` 比较两次运行，`export 目录名` 输出 JSONL，`watch` 对历史执行一次阈值检查。`run` 或 `watch` 触发阈值时返回 2，参数错误也可能返回 2，请结合输出判断。检查失败样本可加 `--fail-on-error`。

## 上游致谢与授权范围

感谢 HoneyMeta、Dubias 项目及相关作者。表中列出本地实际使用的部分和随附的版权声明。版本与摘要依据 [锁定清单](scripts/lock.json) 和随包源码标记。另见[第三方说明](THIRD_PARTY_NOTICES.md)和[功能覆盖表](references/coverage.md)。

| 来源 | 本技能实际复用 | 随附许可 |
| --- | --- | --- |
| [HoneyMeta / ccfingerprint 2.10.0](https://github.com/HoneyMeta/ccfingerprint/tree/a8913cf9ddd09b0b4cb8cc55c0c2fbef3c9b3249) | `cc/src` 下的 IQ 出题与评分、身份数据集和验证、统计及基线扫描 | [MIT © 2026 HoneyMeta](scripts/vendor/cc/LICENSE) |
| Dubias [lmfpd-sdk](https://lm.ikale.io/docs/sdk) 0.2.2 与 [lmfpd-data](https://lm.ikale.io/docs/sdk/data) 0.0.1797250107772 | SDK 的数字挑战、解码与评分逻辑，参考库索引和 `shared_detector.bin` 检测器 | [SDK 许可](scripts/vendor/sdk/LICENSE)、[数据包许可](scripts/vendor/data/LICENSE)，均为 MIT © 2026 xqy2006 |
| Dubias [lmfpd CLI](https://lm.ikale.io/docs/cli) 0.0.1797262339407 | 离线分词器探针与统计、36 题采样集、建库、训练和校准模块及依赖代码块 | [MIT © 2026 xqy2006](scripts/vendor/lmfpd/LICENSE) |
| ml-matrix 6.15.0 | `fpd-tzjpngqj.js` 内嵌的矩阵计算代码 | [MIT © 2014 Michaël Zasso](scripts/vendor/lmfpd/matrix.LICENSE) |

以上模块由 [离线入口](scripts/offline.mjs) 调用。随附文件包含从上游取用的模块及选取的导出。`commander` 仅见于归档锁定信息，本入口用 Python `argparse` 解析参数。第三方 MIT 文本均随文件保留，再分发相应代码或实质部分时应保留其版权与许可声明。

本项目自编的脚本、封装和文档采用 [MIT 许可](LICENSE)。第三方模块与数据适用各自随附的许可。检测器已与 lmfpd-data 归档解压结果及 lmfpd CLI 中的同名文件逐字节核对。组件来源、裁剪内容及矩阵库内嵌依赖的许可全文见[第三方说明](THIRD_PARTY_NOTICES.md)。
