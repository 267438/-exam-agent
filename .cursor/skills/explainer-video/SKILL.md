---
name: explainer-video
description: >-
  Record a narrated Chinese walkthrough of the running 学习小助手 app and write
  an mp4 to the Desktop. Use when the user asks for an explainer video,
  讲解视频, product tour, 介绍视频, or to re-record the walkthrough.
---

# 讲解视频

录正在运行的本机应用，配中文旁白和底部字幕，输出 mp4。用本机 Chrome 与 FFmpeg，不要用浏览器 MCP 录屏。

## 先决条件

前端 `http://localhost:3000` 与后端 `http://127.0.0.1:8000` 都要返回 HTTP 200。任一不通就停，请用户先运行仓库根目录的 `start.bat`。不要自己另起一套服务。

## 执行

在仓库根目录运行：

```bash
python .cursor/skills/explainer-video/scripts/record_explainer.py
```

缺包时只安装：`edge-tts`、`playwright`、`imageio-ffmpeg`、`pillow`。使用本机 Chrome（`channel="chrome"`）。不要下载 Playwright 自带的 Chromium。录屏若报缺少 `ffmpeg-win64.exe`，把 `imageio_ffmpeg.get_ffmpeg_exe()` 复制到报错里的那个路径后再跑一次。脚本已包含这次重试。

成功后桌面文件是 `学习小助手讲解.mp4`。把完整路径和临时账号用户名告诉用户。

## 不许做的事

- 不要点击「生成大纲」，不要在智能对话里发送消息，不要触发任何会调用模型的操作。
- 新建自建课只填写主题，停在提交前。
- 讲义出现「0 个知识点」时，这一条作废。脚本默认进入 `agent-learning`。若该课没有正文，改走进有正文的公开课并改对应旁白，不要为了画面去生成内容。

## 旁白

默认旁白在脚本的 `SCENES` 里，和上次成片一致。界面文案变了就先改 `SCENES` 再录，让旁白和画面说的是同一件事。大屏是整页跳转，页内字幕挂不住，脚本会在合成时用图片补上最后一句。

## 核对

成片写完后，从 mp4 抽出讲义段和大屏段各一帧并查看：

- 讲义段能看到正文，且不是「0 个知识点」
- 底部有中文字幕
- 新建课程页的主题已填上，生成按钮未被点击

帧不对就改脚本重录，不要把空讲义或没有旁白的文件交给用户。
