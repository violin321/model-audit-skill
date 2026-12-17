# 功能覆盖与限制

[使用示例](../SKILL.md) · [安装与依赖](../README.md) · [第三方组件](../THIRD_PARTY_NOTICES.md)

| 任务 | 入口 | 可观察的结果 |
| --- | --- | --- |
| 同题比较 | `sheet`、`grade`、`run --individual`、`compare` | 固定种子与题单级别，记录有效数、分数、错题及可取得的用量。 |
| 上下文和输出 | `--context`、`--long-output`、`--canary` | 估算长度下的三处召回、序列完整性和短指令响应。 |
| 身份与档位 | `identity-sheet`、`verify`、`--identity`、`--effort-check` | 自述与题库一致性、高低档同题表现。远端推理预算无法直接观测。 |
| 客户端与路由 | `models`、`run`、`--against`、`--batch` | Codex 可关联 Magpie 的用量及路由日志。agy 依赖事件。缺失证据保留未知。 |
| 数字指纹 | `challenges`、`detect`、`replay`、`--fixed`、`--strict` | 可使用固定或随机挑战。候选与校准概率依赖本地参考库及有效样本。 |
| 分词器 | `--tokenizer`、`tokenizer` | 以输入 token 数做自适应探测。缺少计数时提前停止。 |
| 历史与基线 | `history`、`export`、`watch`、`baseline` | 单次阈值检查、同条件基线和去重。当前格式下严格基线需要 Codex 单次路由证据，锚点不足六轮时结论不确定。 |
| 独立参考库 | `sample`、`enroll`、`retrain` | 分批保存 36 题，至少两组独立完整采样入库后重训。校准通过后写入本机。 |

实测限定已登录的客户端。脚本通过本机沙盒运行离线模块，使用自带题库，不提供直连 API、远程更新、社区上传或定时任务。
