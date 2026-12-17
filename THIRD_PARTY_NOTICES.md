# 第三方组件与许可说明

感谢以下项目和作者。路径均相对于本技能根目录。各组件许可全文随对应文件保留。

## HoneyMeta / ccfingerprint

[上游固定提交](https://github.com/HoneyMeta/ccfingerprint/tree/a8913cf9ddd09b0b4cb8cc55c0c2fbef3c9b3249)，版本为 2.10.0。Copyright (c) 2026 HoneyMeta。[MIT 全文](scripts/vendor/cc/LICENSE)

`scripts/vendor/cc/src/` 选取 `iq.js`、`stats.js`、`verify.js`、`dataset.json`。使用出题、判卷、身份验证、统计与基线扫描逻辑。入口、客户端适配和报告由本地脚本提供。

## Dubias / lm.ikale.io

[Ikaleio / Dubias](https://github.com/Ikaleio/dubias) 的三个 npm 发行包均声明 MIT 许可，版权声明为 Copyright (c) 2026 xqy2006。

- [lmfpd-sdk 0.2.2](https://lm.ikale.io/docs/sdk) 的 `scripts/vendor/sdk/core.mjs` 选取挑战生成、检测器解码和数字评分导出。[MIT 全文](scripts/vendor/sdk/LICENSE)
- [lmfpd-data 0.0.1797250107772](https://lm.ikale.io/docs/sdk/data) 的 `scripts/vendor/data/` 保留 `unified_bank.json` 及解码所需的 `shared_detector.bin`。索引中的分片为上游归档信息。本地直接读取完整检测器文件。[MIT 全文](scripts/vendor/data/LICENSE)
- [lmfpd 0.0.1797262339407](https://lm.ikale.io/docs/cli) 的 `scripts/vendor/lmfpd/` 保留采样题集、分词器统计与探针库、训练和校准模块，以及相关 `fpd-*.js` 代码块。保留离线导出，省略上游 CLI 入口和联网流程。[MIT 全文](scripts/vendor/lmfpd/LICENSE)

## ml-matrix

`scripts/vendor/lmfpd/fpd-tzjpngqj.js` 的打包注释标明内嵌 ml-matrix 6.15.0，提供矩阵运算与分解。Copyright (c) 2014 Michaël Zasso。[MIT 全文](scripts/vendor/lmfpd/matrix.LICENSE)

## 来源范围

[锁定清单](scripts/lock.json) 记录上游归档摘要及随附文件摘要。Commander 14.0.3 仅有版本和归档摘要，在随附模块中未发现其实现或导入。Python 命令行使用标准库 `argparse`。`scripts/vendor/package.json` 指定 ES 模块加载方式。

第三方文件沿用各自许可。使用或再分发相应软件或其实质部分时，请保留对应版权与许可全文。自编脚本、封装与文档采用根目录的 [MIT 许可](LICENSE)。

## 归档与裁剪说明

- ccfingerprint 的 `src/dataset.json`、`src/stats.js` 与固定提交一致。`iq.js`、`verify.js` 选取离线逻辑，去除上游客户端、持久化及网页流程，补充长输出题面导出。
- lmfpd-sdk 的 `index.js` 提取为 `core.mjs`。lmfpd-data 的 `bundle.json` 以 `unified_bank.json` 保存，按索引拼接并解压两个 Zstandard 分片即可还原检测器。其 SHA-256 和内容分别与索引及 lmfpd 包内的检测器一致。保留数据包 MIT 许可及其原有署名。
- lmfpd 的 `bin/fpd-mb45wd24.js`、`bin/collection-command-j2f4107f.js`、`bin/retrain-worker.js` 分别提取为 `tokenizer.mjs`、`suite.mjs`、`train.mjs`。`fpd-gdzsdrdm.js` 仅保留需要的文件和摘要工具并调整导出。其余五个随附的 `fpd-*.js` 与分词器数据文件均与 npm 包一致。
- [ml-matrix 6.15.0](https://www.npmjs.com/package/ml-matrix/v/6.15.0) 的 `matrix.js.map` 含以下四个依赖的源码。已与相应版本的 npm 发行包逐项核对，以下保留版权和许可全文。

## 内嵌依赖许可

### is-any-array 3.0.0

~~~text
The MIT License (MIT)

Copyright (c) 2018 cheminfo

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
~~~

### ml-array-max 2.0.0

~~~text
MIT License

Copyright (c) 2017 ml.js

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
~~~

### ml-array-min 2.0.0

~~~text
MIT License

Copyright (c) 2017 mljs

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
~~~

### ml-array-rescale 2.0.0

~~~text
MIT License

Copyright (c) 2017 mljs

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
~~~
