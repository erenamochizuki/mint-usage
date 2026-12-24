# 薄荷用量

[**在线玩雪**](https://erenamochizuki.github.io/mint-usage/)　·　[下载免安装版](https://github.com/erenamochizuki/mint-usage/releases/download/christmas/MintUsage-christmas-offline.zip)　·　[下载 Windows 插件](https://github.com/erenamochizuki/mint-usage/releases/download/christmas/MintUsage-christmas.zip)

![滚一大一小两颗球，叠出属于你的小雪人](docs/snowmen.png)

薄荷用量是一个 Codex 侧面板。你可以查看本次对话、今日汇总和最近一笔请求的 Token 用量，以及 CC Switch 记录的费用估算。

## christmas 🎄

这次的圣诞版里，雪会落在卡片的边沿。网页打开就能玩，无需安装或登录。想离线玩，可以下载免安装版，解压后双击 `index.html`。

- **滚雪球**　按住雪层左右滚动，松手把雪球放好。把第二颗球叠上去，先放下的球是身体，上面那颗是脑袋。试试把大小顺序反过来！
- **打雪仗**　拎起雪球甩出去。砸中龙娘两次，记得接住她扔回来的那一颗。
- **摸摸头**　轻点帽子或按住左右揉揉。连摸三下会响起特别的提示音。点击爱心旁的次数可查看今天和累计的摸头次数。

## 装进 Codex

Windows 插件需要支持本地插件和互动面板的 Codex 客户端、可用的 `codex.exe` 和 Python 3.10 或更高版本。费用估算依赖本机的 CC Switch 记录。

1. 从 [christmas 发布页](https://github.com/erenamochizuki/mint-usage/releases/tag/christmas) 下载 `MintUsage-christmas.zip`，完整解压至固定目录。
2. 打开 `MintPanel` 文件夹，双击 `安装薄荷用量.cmd`。安装完成后请保留该目录。安装程序还会添加 GPT 娘桌宠，已有的同名宠物会保留。
3. 重启 Codex，从聊天的侧面板中选择「薄荷用量」。要卸载，请在原目录双击 `卸载薄荷用量.cmd`。

更多细节见 [使用说明](使用说明.md)。

## 数据与素材

网页版仅在当前浏览器保存摸头计数和偏好，不连接 Codex，也不读取聊天或用量。插件版只读查询本机用量，单独保存摸头计数。「上下文」页在你选择读取快照后才读取对应会话日志末尾的用量事件。

圣诞插图由项目制作人提供，原作者保留作品权益。请仅作非商业分享，勿拆分或单独分发立绘。原生桌宠详见[角色素材说明](pet/gpt-niang/CHARACTER-NOTICE.txt)。触摸音效来自 Antigravity Observer 1.4.0，版权和 MIT 许可声明保留在网页及面板文件中。
