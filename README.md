# 薄荷用量

[**在线玩雪**](https://erenamochizuki.github.io/mint-usage/)　·　[下载免安装版](https://github.com/erenamochizuki/mint-usage/releases/download/christmas/MintUsage-christmas-offline.zip)　·　[下载 Windows 插件](https://github.com/erenamochizuki/mint-usage/releases/download/v1.3.0/MintUsage-1.3.0.zip)

![滚一大一小两颗球，叠出属于你的小雪人](docs/snowmen.png)

薄荷用量是一个 Codex 侧面板。你可以查看本次对话、今日汇总和最近一笔请求的 Token 用量，以及 CC Switch 记录的费用估算。

## 模型体检

打开 Codex 侧面板的「本次对话 → 模型体检」，可核对近期请求的模型名称，查看指纹最相似的候选和每组样本数量。圣诞版的摸头、积雪和用量展示都保留了。在线玩雪与离线网页保持独立，不连接你的 Codex。

- **看记录**　默认只在本机核对最近 12 笔成功请求，刷新不消耗额外额度。
- **粘贴比对**　将已有的三组数字粘贴到面板，在本地评分。需要 Node.js 22+，参考库已随包提供。
- **指纹抽测**　只有点击「确认抽测 3 组」后，才会通过本机 CLI 发起独立采样。**会消耗额度或产生费用**，可中途停止。需要 Python 3.11+ 和支持隔离抽测的新版 Codex CLI。

参考 [Astra Take Me Away](https://github.com/zhaotingding/Astra_Take_me_away) 的检测思路，使用 [Dubias](https://github.com/Ikaleio/dubias) 的本地 SDK 和参考库。指纹偏离只说明这批样本更像另一个库内候选，无法确认某次回复的真实身份、推理档位或能力变化。[如何解读](使用说明.md#模型体检) · [第三方组件](plugins/mint-usage/dubias/NOTICE.md)

## christmas 🎄

这次的圣诞版里，雪会落在卡片的边沿。网页打开就能玩，无需安装或登录。想离线玩，可以下载免安装版，解压后双击 `index.html`。

- **滚雪球**　按住雪层左右滚动，松手把雪球放好。把第二颗球叠上去，先放下的球是身体，上面那颗是脑袋。试试把大小顺序反过来！
- **打雪仗**　拎起雪球甩出去。砸中龙娘两次，记得接住她扔回来的那一颗。
- **摸摸头**　轻点帽子或按住左右揉揉。连摸三下会响起特别的提示音。点击爱心旁的次数可查看今天和累计的摸头次数。

## 装进 Codex

Windows 插件需要支持本地插件和互动面板的 Codex 客户端、可用的 `codex.exe` 和 Python 3.10 或更高版本。费用估算依赖本机的 CC Switch 记录。

1. 从 [1.3.0 发布页](https://github.com/erenamochizuki/mint-usage/releases/tag/v1.3.0) 下载 `MintUsage-1.3.0.zip`，完整解压至固定目录。
2. 打开 `MintPanel` 文件夹，双击 `安装薄荷用量.cmd`。安装完成后请保留该目录。安装程序还会添加 GPT 娘桌宠，已有的同名宠物会保留。
3. 重启 Codex，从聊天的侧面板中选择「薄荷用量」。要卸载，请在原目录双击 `卸载薄荷用量.cmd`。

已有旧版请先备份，再将新包的内容覆盖到原安装目录，重新运行安装脚本。更多细节见 [使用说明](使用说明.md)。[原版 christmas 下载](https://github.com/erenamochizuki/mint-usage/releases/tag/christmas)

## 数据与素材

网页版仅在当前浏览器保存摸头计数和偏好，不连接 Codex，也不读取聊天或用量。插件版只读查询本机用量，单独保存摸头计数。「上下文」页在你选择读取快照后才读取对应会话日志末尾的用量事件。

圣诞插图由项目制作人提供，原作者保留作品权益。请仅作非商业分享，勿拆分或单独分发立绘。原生桌宠详见[角色素材说明](pet/gpt-niang/CHARACTER-NOTICE.txt)。触摸音效来自 Antigravity Observer 1.4.0，版权和 MIT 许可声明保留在网页及面板文件中。
