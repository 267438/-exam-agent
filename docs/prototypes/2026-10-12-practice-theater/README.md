# 实战剧场 · 页面原型

日期：2026-10-12。状态：设计评审稿，未接入正式应用。

设计方案：[实战剧场设计](../../specs/2026-10-12-practice-theater-design.md)。

## 如何体验

打开本目录 `index.html`，或在此目录运行 `python -m http.server 8766 --bind 127.0.0.1` 后访问 `http://127.0.0.1:8766/`。原型不依赖前后端服务、账号、数据库、外部字体或实时模型；山水背景是现有项目素材的副本。

1. 在大厅点击“进入案件”。
2. 第一幕选一个行动，可填写理由或展开提示；提交后查看固定模拟后果，新证据加入右侧证据夹。
3. 点击“进入下一幕”，完成修复选择、回归范围与交接。
4. 查看三幕复盘，或“再试一条路线”。暂离再进入、刷新都会恢复本机演示。

顶部浅绿条是原型预览工具：可直达大厅、第一幕、示例复盘，暂停/开启动效。切到“调查现场”会重置演示；“案件复盘”会载入明确的示例记录。这些预览按钮不属于正式产品。

## 视觉与交互

- 延续雾青纸面主题、山水短卷首、楷体题目与青绿主按钮。
- 大厅用纸质档案、胶带、叠纸、引用便笺呈现案件感；封面轻浮动。
- 调查现场使用三幕路线、同事消息、证据夹、可选择行动和理由输入；新证据入场、幕切换淡入。
- 复盘使用归档印记、选择轨迹和交接便笺。没有虚构掌握分数。
- 手机采用单列、横向幕进度与可折叠证据区；动效支持系统减少动态、页面暂停和后台暂停。

## 图片索引

| 文件 | 内容 |
|---|---|
| `screenshots/01-lobby-desktop.png` | 大厅与案件档案 |
| `screenshots/02-investigation-desktop.png` | 第一幕、行动选择与证据夹 |
| `screenshots/03-consequence-desktop.png` | 非理想行动的后果与新证据 |
| `screenshots/04-recap-desktop.png` | 完整选择轨迹与交接便笺 |
| `screenshots/05-lobby-mobile.png` | 手机大厅 |
| `screenshots/06-scene-mobile.png` | 手机调查现场 |
| `screenshots/07-recap-mobile.png` | 手机复盘 |

截图由实际 HTML 浏览器渲染，不是生成式图片；以可交互原型为动效和状态切换的依据。

## 与正式方案的差异

- 所有内容、选项和后果直接放在静态文件中；这不能作为正式版的隐藏答案机制。正式 API 只返回已解锁内容。
- 仅使用专属 localStorage 键保存一条演示记录，重玩覆盖本机演示；正式版须多用户隔离、服务端持久化并保留每次尝试。
- 案例前置在原型中视为已满足，未模拟真实课程鉴权、发布流程、网络失败或多标签页版本冲突。
- 全局导航是现有外壳示意，不跳转到真实业务；筹备案例不可启动。
- 没有实际模型调用、代码执行或生产系统验证；选择结果为文案明确的固定模拟。没有修改现有课程进度和掌握状态。

## 验证

在本机仓库根目录执行：

```powershell
& 'C:\Users\DEVTLOP05\.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe' docs/prototypes/2026-10-12-practice-theater/verify.cjs 'C:/Users/DEVTLOP05/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'
```

其他环境可执行 `node verify.cjs`，前提是能解析 `playwright` 且已安装 Chrome。脚本会覆盖本目录原型截图和 `verification.json`，不访问应用 API 或真实数据。

退出码 **0**：27 条剧情路径、刷新/暂离续做、提示记录、键盘选择提交、动态开关/系统减少动态与 5 档宽度 × 3 页布局检查通过，无浏览器脚本错误；生成 7 张截图。

本次仅新增设计与原型，不改变当前线上行为，因此未追加 CHANGELOG。正式落地仍需设计文档列出的服务端、数据隔离、内容发布和回归验收。
