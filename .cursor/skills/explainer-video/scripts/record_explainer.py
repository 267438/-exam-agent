# -*- coding: utf-8 -*-
"""录学习小助手讲解视频：本机 Chrome + edge-tts + FFmpeg。

由 .cursor/skills/explainer-video/SKILL.md 调用。不要在此脚本里提交会调用模型的操作。
"""

import asyncio
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

import edge_tts
from playwright.sync_api import sync_playwright
from PIL import Image, ImageDraw, ImageFont

BASE = "http://localhost:3000"
VOICE = "zh-CN-XiaoxiaoNeural"
OUT = Path(os.environ.get("TEMP", ".")) / "exam-agent-explainer"
USERNAME = f"explain{random.randint(1000, 9999)}"
PASSWORD = f"Explain{random.randint(100000, 999999)}a"
DISPLAY = "讲解"

SCENES = [
    {
        "id": "home",
        "text": "这是学习小助手，一个按天推进的个人学习工作台。打开首页，今天该学的那一讲、到期的错题，还有该复习的知识点，都会列在这里。新账号还没开始学，所以它先请你去选一门公开课，或者用一个主题开一门自建课。",
    },
    {
        "id": "catalog",
        "text": "公开课是已经写好的课，打开就能学。现在有两门：大模型 Agent，既定天数之后还可以继续生成；以及 Java 基础，一共十二天，内容是固定的。",
    },
    {
        "id": "lesson",
        "text": "点进大模型 Agent 学习。左边可以随时向教练提问，右边是当天讲义。这门课先学既定的四天，之后可以继续生成。公开课要当天小测三题全对，才会进入下一天；没满分就留在今天。",
    },
    {
        "id": "scroll",
        "text": "讲义按小节往下读。需要先读完，并滑到末尾，下面的小测才会打开，避免只做题、不看内容。",
    },
    {
        "id": "quiz",
        "text": "小测就排在讲义下面。答错的题会记进错题本，到期后再回到首页提醒你复习。",
    },
    {
        "id": "courses",
        "text": "自建课走另一条路。你给出一个主题，助手按天生成大纲、讲义和练习。这门课答对两题，就可以进入下一天。",
    },
    {
        "id": "form",
        "text": "新建时先写学习主题。天数、每天分钟和补充资料可以再展开。点生成大纲之后，才会真正开课。这一步会调用模型，所以演示停在填写，不提交。",
    },
    {
        "id": "review",
        "text": "错题本集中放答错过的题。从首页点进去只是复习，不会顺便改掉掌握状态。",
    },
    {
        "id": "chat",
        "text": "智能对话用来就正在学的内容提问，也可以做行测和申论练习。它是旁边的入口，每天的主线仍然是首页上的那一讲。",
    },
    {
        "id": "back",
        "text": "所以日常用法很简单：打开首页，学完计划里的那一讲。",
    },
    {
        "id": "showcase",
        "text": "另外还有一个免登录的大屏。它用两门公开课里的题轮播，先提问，再揭晓讲解，适合投在教室或展位上。",
    },
]

INIT = r"""
(() => {
  const boot = () => {
    if (!document.getElementById("demo-cursor")) {
      const c = document.createElement("div");
      c.id = "demo-cursor";
      c.style.cssText = [
        "position:fixed", "z-index:2147483647", "width:22px", "height:22px",
        "margin-left:-11px", "margin-top:-11px", "border-radius:50%",
        "border:3px solid #111827", "background:rgba(255,255,255,.85)",
        "box-shadow:0 2px 8px rgba(0,0,0,.35)", "pointer-events:none",
        "left:80px", "top:80px"
      ].join(";");
      document.body.appendChild(c);
    }
    if (!document.getElementById("demo-caption")) {
      const cap = document.createElement("div");
      cap.id = "demo-caption";
      cap.style.cssText = [
        "position:fixed", "left:48px", "right:48px", "bottom:28px",
        "z-index:2147483646", "background:rgba(15,23,42,.88)", "color:#f8fafc",
        "padding:16px 22px", "border-radius:14px", "font-size:22px",
        "line-height:1.55", "font-family:'Microsoft YaHei','Segoe UI',sans-serif",
        "pointer-events:none", "box-shadow:0 8px 24px rgba(0,0,0,.28)"
      ].join(";");
      document.body.appendChild(cap);
    }
  };
  if (document.body) boot();
  else document.addEventListener("DOMContentLoaded", boot);
  window.addEventListener("mousemove", (e) => {
    const c = document.getElementById("demo-cursor");
    if (!c) return;
    c.style.left = e.clientX + "px";
    c.style.top = e.clientY + "px";
  }, true);
  window.__setCaption = (text) => {
    const cap = document.getElementById("demo-caption");
    if (cap) cap.textContent = text || "";
  };
})();
"""


def require_servers():
    import urllib.request

    for url in (BASE, "http://127.0.0.1:8000/docs"):
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                if resp.status != 200:
                    raise SystemExit(f"{url} 返回 {resp.status}，请先运行 start.bat")
        except SystemExit:
            raise
        except Exception as exc:
            raise SystemExit(f"无法访问 {url}：{exc}。请先运行 start.bat") from exc


async def synth_all():
    durations = {}
    for scene in SCENES:
        path = OUT / f"{scene['id']}.mp3"
        comm = edge_tts.Communicate(scene["text"], VOICE, rate="-6%")
        last_end = 0
        with path.open("wb") as f:
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    last_end = max(last_end, int(chunk["offset"]) + int(chunk["duration"]))
        seconds = (last_end / 10_000_000) if last_end else max(4.0, len(scene["text"]) / 4.5)
        durations[scene["id"]] = seconds + 0.45
        print(f"tts {scene['id']}: {durations[scene['id']]:.2f}s", flush=True)
    return durations


def set_caption(page, text):
    page.evaluate(
        """(text) => {
          if (typeof window.__setCaption === 'function') window.__setCaption(text);
        }""",
        text,
    )


def nav(page, name, exact=False):
    return page.locator("header nav").get_by_role("link", name=name, exact=exact)


def move_click(page, locator):
    locator.first.wait_for(state="visible", timeout=20000)
    box = locator.first.bounding_box()
    if box:
        page.mouse.move(
            box["x"] + min(box["width"] / 2, 180),
            box["y"] + box["height"] / 2,
            steps=20,
        )
        time.sleep(0.12)
    locator.first.click()


def run_scene(page, scene, durations, marks, t0, action):
    set_caption(page, scene["text"])
    marks.append({"id": scene["id"], "at": time.monotonic() - t0})
    started = time.monotonic()
    action()
    remain = durations[scene["id"]] - (time.monotonic() - started)
    if remain > 0:
        time.sleep(remain)


def install_ffmpeg_from_error(exc):
    match = re.search(r"([A-Za-z]:\\.*?ffmpeg-win64\.exe)", str(exc))
    if not match:
        return False
    dest = Path(match.group(1))
    dest.parent.mkdir(parents=True, exist_ok=True)
    import imageio_ffmpeg

    shutil.copyfile(imageio_ffmpeg.get_ffmpeg_exe(), dest)
    print(f"copied ffmpeg to {dest}", flush=True)
    return True


def register(browser):
    context = browser.new_context(viewport={"width": 1440, "height": 900}, locale="zh-CN")
    page = context.new_page()
    page.goto(f"{BASE}/register", wait_until="domcontentloaded")
    page.fill("#username", USERNAME)
    page.fill("#displayName", DISPLAY)
    page.fill("#password", PASSWORD)
    page.fill("#confirm", PASSWORD)
    page.click("button[type=submit]")
    page.wait_for_url(f"{BASE}/", timeout=20000)
    page.get_by_text("今日功课").first.wait_for(timeout=20000)
    state = OUT / "state.json"
    context.storage_state(path=str(state))
    context.close()
    print(f"registered {USERNAME}", flush=True)
    return state


def record(browser, state, durations):
    context = browser.new_context(
        viewport={"width": 1440, "height": 900},
        locale="zh-CN",
        storage_state=str(state),
        record_video_dir=str(OUT / "raw"),
        record_video_size={"width": 1440, "height": 900},
    )
    try:
        page = context.new_page()
    except Exception as exc:
        context.close()
        if install_ffmpeg_from_error(exc):
            context = browser.new_context(
                viewport={"width": 1440, "height": 900},
                locale="zh-CN",
                storage_state=str(state),
                record_video_dir=str(OUT / "raw"),
                record_video_size={"width": 1440, "height": 900},
            )
            page = context.new_page()
        else:
            raise
    page.add_init_script(INIT)
    t0 = time.monotonic()
    marks = []

    def home():
        page.goto(f"{BASE}/", wait_until="domcontentloaded")
        page.get_by_text("今日功课").first.wait_for(timeout=20000)
        set_caption(page, SCENES[0]["text"])
        page.mouse.move(720, 420, steps=15)

    def catalog():
        move_click(page, nav(page, "公开课"))
        page.locator('a[href="/public-courses/java-basics"]').wait_for(timeout=20000)
        set_caption(page, SCENES[1]["text"])
        page.mouse.move(480, 320, steps=18)

    def lesson():
        move_click(page, page.locator('a[href="/public-courses/agent-learning"]'))
        page.wait_for_function(
            """() => {
              const t = document.body.innerText || "";
              return t.includes("个知识点") && !t.includes("0 个知识点");
            }""",
            timeout=20000,
        )
        expand = page.get_by_role("button", name="全部展开")
        if expand.count():
            move_click(page, expand)
        set_caption(page, SCENES[2]["text"])
        page.mouse.move(900, 420, steps=20)

    def scroll():
        main = page.locator("main").last
        for _ in range(5):
            main.evaluate("el => el.scrollBy(0, 520)")
            time.sleep(0.35)
        set_caption(page, SCENES[3]["text"])
        page.mouse.move(900, 480, steps=12)

    def quiz():
        target = page.get_by_text("解锁小测").first
        target.wait_for(timeout=10000)
        target.scroll_into_view_if_needed(timeout=10000)
        box = target.bounding_box()
        if box:
            page.mouse.move(box["x"] + 80, min(box["y"] + 40, 760), steps=16)
        set_caption(page, SCENES[4]["text"])

    def courses():
        move_click(page, nav(page, "自建课"))
        page.get_by_text("还没有自定义课程").wait_for(timeout=20000)
        set_caption(page, SCENES[5]["text"])

    def form():
        move_click(page, page.get_by_role("link", name="创建第一门课程"))
        page.locator("#course-topic").wait_for(timeout=20000)
        page.locator("#course-topic").click()
        page.locator("#course-topic").press_sequentially("用一张图看懂 HTTP", delay=70)
        set_caption(page, SCENES[6]["text"])

    def review():
        move_click(page, nav(page, "错题本"))
        page.get_by_text("错题本").first.wait_for(timeout=20000)
        set_caption(page, SCENES[7]["text"])

    def chat():
        move_click(page, nav(page, "智能对话"))
        page.get_by_placeholder("输入问题、粘贴题目或学习需求").wait_for(timeout=20000)
        set_caption(page, SCENES[8]["text"])
        page.mouse.move(720, 640, steps=16)

    def back():
        move_click(page, nav(page, "首页", exact=True))
        page.get_by_text("今日功课").first.wait_for(timeout=20000)
        set_caption(page, SCENES[9]["text"])

    def showcase():
        page.goto(f"{BASE}/showcase", wait_until="domcontentloaded")
        page.wait_for_timeout(800)
        set_caption(page, SCENES[10]["text"])

    actions = [home, catalog, lesson, scroll, quiz, courses, form, review, chat, back, showcase]
    try:
        for scene, action in zip(SCENES, actions):
            print(f"scene {scene['id']}", flush=True)
            run_scene(page, scene, durations, marks, t0, action)
        time.sleep(0.6)
    except Exception:
        page.screenshot(path=str(OUT / "error.png"), full_page=False)
        raise
    finally:
        video = page.video
        context.close()
        webm = Path(video.path()) if video else None
    (OUT / "marks.json").write_text(
        json.dumps({"marks": marks, "webm": str(webm)}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"webm {webm}", flush=True)
    return webm, marks


def ffmpeg_exe():
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def write_showcase_caption():
    lines = [
        "另外还有一个免登录的大屏。它用两门公开课里的题轮播，",
        "先提问，再揭晓讲解，适合投在教室或展位上。",
    ]
    font_img = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 28)
    pad_x, pad_y, gap = 22, 16, 8
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    widths = [probe.textbbox((0, 0), line, font=font_img)[2] for line in lines]
    line_h = probe.textbbox((0, 0), "测", font=font_img)[3]
    box_w = max(widths) + pad_x * 2
    box_h = pad_y * 2 + line_h * len(lines) + gap
    banner = Image.new("RGBA", (1440, 900), (0, 0, 0, 0))
    draw = ImageDraw.Draw(banner)
    x0 = (1440 - box_w) // 2
    y0 = 900 - box_h - 28
    draw.rounded_rectangle((x0, y0, x0 + box_w, y0 + box_h), radius=14, fill=(15, 23, 42, 225))
    ty = y0 + pad_y
    for line, width in zip(lines, widths):
        draw.text((x0 + (box_w - width) / 2, ty), line, font=font_img, fill=(248, 250, 252, 255))
        ty += line_h + gap
    path = OUT / "showcase_cap.png"
    banner.save(path)
    return path


def mux(webm, marks):
    cap = write_showcase_caption()
    ff = ffmpeg_exe()
    cmd = [ff, "-y", "-i", str(webm), "-i", str(cap)]
    parts = []
    labels = []
    for i, mark in enumerate(marks, start=1):
        cmd += ["-i", str(OUT / f"{mark['id']}.mp3")]
        ms = max(0, int(round(mark["at"] * 1000)))
        parts.append(
            f"[{i + 1}:a]adelay={ms}|{ms},aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[a{i}]"
        )
        labels.append(f"[a{i}]")
    parts.append(
        "".join(labels) + f"amix=inputs={len(labels)}:duration=longest:dropout_transition=0:normalize=0[aout]"
    )
    start = marks[-1]["at"]
    parts.append(f"[0:v][1:v]overlay=0:0:enable=between(t\\,{start:.3f}\\,999)[vout]")
    dest = Path(os.environ["USERPROFILE"]) / "Desktop" / "学习小助手讲解.mp4"
    cmd += [
        "-filter_complex", ";".join(parts),
        "-map", "[vout]", "-map", "[aout]",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
        str(dest),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        print("\n".join(proc.stderr.splitlines()[-20:]))
        raise SystemExit(proc.returncode)
    print(f"mp4 {dest}", flush=True)
    return dest


def main():
    require_servers()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "raw").mkdir(exist_ok=True)
    (OUT / "account.txt").write_text(f"{USERNAME}\n", encoding="utf-8")
    durations = asyncio.run(synth_all())
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            state = register(browser)
            webm, marks = record(browser, state, durations)
        finally:
            browser.close()
    mux(webm, marks)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
