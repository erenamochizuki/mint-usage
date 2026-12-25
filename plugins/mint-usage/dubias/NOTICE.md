# Dubias 指纹组件

薄荷用量仅调用 [Dubias](https://github.com/Ikaleio/dubias) 的本机出题和评分接口。运行时使用固定版本的本地文件，无需在线下载指纹库。三个数字样本不会送到 Dubias 网站。

- `sdk.mjs` 是 npm 包 `lmfpd-sdk@0.4.0` 的原始 `index.js`，同包文档见 [SDK.md](SDK.md)。SDK 中的 fzstd 0.1.1 许可见 [LICENSE.fzstd](LICENSE.fzstd)。
- `unified_bank.json` 是 npm 包 `lmfpd-data@0.0.1797940686959` 的 `bundle.json`。按清单中的顺序连接两个压缩片段并使用 Zstandard 解压，即得到 `shared_detector.bin`。加载前校验解压文件的 SHA-256。
- SDK 和数据的 MIT 许可见 [LICENSE.lmfpd](LICENSE.lmfpd)。SDK 中的在线请求功能未接入本插件。
- 三组有效样本和首选领先幅度的判读方法参考 [Astra Take Me Away](https://github.com/zhaotingding/Astra_Take_me_away/blob/c328667557df1a4bbd6ba8ebad7e22b633fb1d65/hud/auto_probe.py)。本插件采用独立的手动抽测实现。
