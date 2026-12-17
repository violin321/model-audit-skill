---
name: model-audit
description: 在 macOS 用同题测试和本地记录比较模型表现、渠道与推理档位。支持离线出题、判分、数字指纹、分词器、身份问答、长上下文、历史对照与本地训练。实测使用已登录的 Codex（Magpie）或 Antigravity CLI。
---

# 模型抽测

先查看历史或预览计划，向用户说明配置和请求上限。只有明确要求实测才移除 `--plan`。每题使用独立临时空目录和客户端新会话，排除工具事件、异常和不完整回复。只走客户端已有登录。禁止直连模型 API、配置或传递密钥、代理测试、上传和自动排程。依赖、费用和授权说明见 [README](README.md)。

```sh
audit=~/.agents/skills/model-audit/scripts/run.py
python3 -B "$audit" check
python3 -B "$audit" history
python3 -B "$audit" run --client 'agy' --count 0 --plan
python3 -B "$audit" models --client 'codex'
python3 -B "$audit" run --client 'codex' --model 'example/demo' --effort 'high' --against 'example/demo@low' --seed 42 --plan
```

- 默认 `run` 两端各 3 组数字和 1 张 quick 中文卷，合计最多 8 次。默认种子 42、单并发、单轮、每次 225 秒、零追加。`--timeout` 接受 30 至 900 秒。
- 使用本机目录替换示例中的虚构 ID 和档位。通过命令行参数或 `MODEL_AUDIT_CODEX_MODEL` 和 `MODEL_AUDIT_CODEX_EFFORT` 显式选择 Codex 模型和档位。省略时只接受唯一匹配，遇到缺失或歧义就停下。agy 默认沿用客户端选择。
- Codex 从 `~/.codex/magpie-models.json` 选择完整 ID，最后一个斜杠以前为渠道。多匹配时列出候选让用户选择。`--against` 限 Codex，省略 @档位沿用首组。`models --client agy` 和 agy 显式选型会运行 `agy models`，计划也可能查客户端目录。`--effort` 传递请求档位，实际生效程度未知。
- `--batch` 读取 1 至 32 个配置的 JSON 数组，例如 `[{"client":"codex","model":"example/demo","effort":"high"},{"client":"agy"}]`。每项只允许 client、model、channel、effort。配置间顺序执行。`--rounds` 1 至 30，`--parallel` 每轮 1 至 4，`--retries` 每道常规题最多追加 0 至 3 次。先看 `总上限`。

## 按问题选探针

```sh
python3 -B "$audit" run --client 'codex' --count 0 --level 'standard' --context 32000 --long-output --plan
python3 -B "$audit" run --client 'codex' --count 0 --level 'full' --individual --effort 'high' --effort-check --plan
python3 -B "$audit" run --client 'agy' --count 0 --no-iq --identity 'quick' --canary 1 --plan
python3 -B "$audit" run --client 'codex' --no-iq --fixed 1 2 3 --strict --image --png --plan
python3 -B "$audit" run --client 'codex' --count 0 --no-iq --tokenizer 12 --plan
```

- `--count 0` 关闭数字题，`--no-iq` 关闭 IQ。quick、standard、full 分别 12、23、46 题。默认整卷一次，`--individual` 每题独立一次，可核对逐题推理与输出 token。`--lang en` 切换 IQ 及身份题语言。seed 固定 IQ、长文和短指令。`--context` 最高估算 100000 token，核对首中尾三处。`--long-output` 检查 1 至 1500 顺序完整性。`--effort-check` 将 high、xhigh 或 max 和 low 同题对照。
- `--identity quick|full` 分别 17、36 次，核对自述、知识和能力。`--canary` 0 至 10 次短指令。`--tokenizer` 自适应选择 4 至 60 道上限，默认上限 20，另加两次空载基线。单独串行执行，缺输入计数即停止。
- 数字题默认随机，`--fixed 1 2 3` 从 36 道内置题中复用指定编号，数量等于 `--count`。`--strict` 需三组且每组数字数目精确。`--redraw` 在随机挑战判定 not_model 后最多换题一次。`--image` 仅用于 Codex 数字挑战。仅明确需要离线重算数字时使用 `--save-numbers`，另存私有 `numbers.json`。

## 离线与历史

```sh
python3 -B "$audit" sheet --level 'standard' --seed '42'
python3 -B "$audit" grade answers.txt --level 'standard' --seed '42'
python3 -B "$audit" identity-sheet --level 'full'
python3 -B "$audit" verify answers.json --level 'full' --min-confidence 75
python3 -B "$audit" challenges --fixed 1 2 3
python3 -B "$audit" detect numbers.json
python3 -B "$audit" tokenizer observations.json
python3 -B "$audit" models --client 'reference'
python3 -B "$audit" models --client 'identity'
python3 -B "$audit" models --resolve 'demo'
python3 -B "$audit" watch --min-score 90 --fail-on-change --fail-on-error
```

- grade 接受每行 `1: 答案` 的完整编号答案，可带 ANSWERS 首行。verify 接受 `{"answers":{"model_id":"…"}}` 形式，按 identity-sheet 的全部 ID 填齐。detect 接受 1 至 3 项 `[{"expected":218,"values":[…]}]`，也可用 text 字段。replay 复核旧版含 samples 和 score 的三组数字基线。tokenizer 接受含 observations 的对象或单行摘要数组，首尾 probe 为 null，中间填写探针 ID，每条含 tokens。
- `history` 列运行目录名，`history --html` 输出离线网页。`compare 目录名A 目录名B` 按参数顺序对比，`export 目录名` 输出摘要 JSONL。多配置可加 `--route 'magpie/example/demo high'`。`watch` 检查所选线路最新一批，也可指定目录名。`run` 和 `watch` 支持分数、身份分、变化及错误阈值，触发时退出 2。监测只执行一次。
- `baseline pin 名称 目录名` 固定有效同条件记录，`baseline check 名称 新目录名` 累计新样本，`baseline show 名称` 查看各版本，重录用 `pin … --replace`。锚点建议使用 `run --client codex --count 0 --rounds 6 --plan` 这样的单线路计划。少于六轮仅给 inconclusive。相同摘要拒绝重复统计。

## 本地训练

采样计划会查询客户端版本。以下入库、重训命令以已有完整批次和相应授权为前提。

```sh
python3 -B "$audit" sample groupA --client 'codex' --limit 3 --plan
python3 -B "$audit" sample groupA --client 'codex' --resume --plan
python3 -B "$audit" enroll groupA labelA --dry-run
python3 -B "$audit" enroll groupA labelA
python3 -B "$audit" retrain demoBank labelA labelB
python3 -B "$audit" run --client 'codex' --bank 'demoBank' --no-iq --plan
```

采样会逐题存储整数。续采需同客户端、版本、线路和锁版。36 题齐全后才能入库，至少两个不同批次分别入库为 labelA、labelB 才能训练。仅在明确要求采样、入库或重训时执行对应动作。留出校准通过才原子写入私库，使用 `detect 文件 --bank 'demoBank'` 离线评分。

## 报告

每次 `run` 实测在 `~/.local/share/model-audit/` 下创建独立目录，默认只生成 `report.md` 和 `summary.json`。直接用 Markdown 汇报，默认不生成、不发布也不发送 HTML。仅当用户明确要求网页版或可视化报告时，才给 `run` 加 `--html`，额外生成本地 `report.html`。`--png` 另存每行摘要图。

报告注明有效数、失败、分数、错题、候选及概率可用性、路由证据和历史可比性。闭集相似度和自述无法证明身份。无可比证据时保留未知。
