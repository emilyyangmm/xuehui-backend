import subprocess, uuid, os, threading, asyncio, json, re, hashlib, socket
import edge_tts
from fastapi import FastAPI, UploadFile, File, Form, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from datetime import datetime

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"]
)

OUTPUT_DIR = "/root/autodl-tmp/output"
BACKEND_URL = "https://u946450-h9rw-ea065a70.westd.seetacloud.com:8443"
LICENSE_FILE = "/root/licenses.json"
os.makedirs(OUTPUT_DIR, exist_ok=True)
tasks = {}

VOICES = {
    "xiaoxiao": "zh-CN-XiaoxiaoNeural",
    "xiaoyi":   "zh-CN-XiaoyiNeural",
    "yunjian":  "zh-CN-YunjianNeural",
    "yunxi":    "zh-CN-YunxiNeural",
    "yunxia":   "zh-CN-YunxiaNeural",
    "yunyang":  "zh-CN-YunyangNeural",
}

# ===================================================
# 机器码和激活码管理
# ===================================================
def get_machine_code() -> str:
    """生成唯一的机器码，基于 MAC 地址和主机名"""
    try:
        mac = uuid.getnode()
        hostname = socket.gethostname()
        machine_hash = hashlib.sha256(f"{mac}:{hostname}".encode()).hexdigest()[:16].upper()
        return f"MACHINE-{machine_hash}"
    except Exception:
        return "MACHINE-UNKNOWN"

def load_licenses() -> dict:
    """加载激活码列表"""
    if os.path.exists(LICENSE_FILE):
        try:
            with open(LICENSE_FILE, 'r') as f:
                return json.load(f)
        except:
            pass
    return {
        "codes": [
            {"code": "LICENSE-DEMO-2026", "machine_code": "*", "status": "active"},
            {"code": "LICENSE-TEST", "machine_code": "*", "status": "active"}
        ]
    }

def save_licenses(licenses: dict):
    """保存激活码列表"""
    with open(LICENSE_FILE, 'w') as f:
        json.dump(licenses, f, indent=2)

# ===================================================
# 配置（从请求头或环境变量读取，支持多用户）
# ===================================================
def get_qwen_key(request: Request = None) -> str:
    if request:
        key = request.headers.get("X-Qwen-Key", "")
        if key:
            return key
    return os.environ.get("QWEN_API_KEY", "sk-eb43ef8bc7094e8e8d4f4b762adfd9f9")

def get_douyin_cookie(request: Request = None) -> str:
    if request:
        cookie = request.headers.get("X-Douyin-Cookie", "")
        if cookie:
            return cookie
    return os.environ.get("DOUYIN_COOKIE", "")

# ===================================================
# 薛老师营销话术 Prompt
# ===================================================
XUE_SYSTEM_PROMPT = """你是一位精通抖音爆款内容的营销文案专家，擅长薛老师的营销体系话术。

核心改写原则：
1. 【痛点开场】前3秒必须戳中用户痛点，用"你有没有过..."或"为什么你的..."开头
2. 【共情共鸣】用第一人称讲真实故事，让观众感同身受
3. 【价值呈现】清晰说出"学了之后能得到什么"，要具体不要虚
4. 【社会认同】加入数据、案例、对比，增强可信度
5. 【行动引导】结尾必须有明确的行动号召（点赞/收藏/评论/关注）

爆款结构（严格遵循）：
- 开场（带小委屈和困惑的语气，引发共鸣）
- 转折（我发现了一个方法/我也曾经...）
- 干货（3个以内的核心要点，简洁有力）
- 结尾（行动号召 + 情感共鸣）

语言风格：
- 口语化、有节奏感，适合TTS朗读
- 多用短句，每句不超过20字
- 禁止用书面语和专业术语
- 加入语气词：哎、哦、嗯、对吧、你说是不是

输出要求：
- 直接输出改写后的文案，不要加任何说明
- 控制在300-500字之间"""

XUE_TITLE_PROMPT = """你是抖音爆款标题专家，精通薛老师的标题公式。

标题公式（任选其一）：
1. 数字型：「X个方法/技巧/秘诀」让你...
2. 对比型：「为什么别人...而你却...」
3. 痛点型：「还在...？难怪你...」
4. 悬念型：「没想到...居然是因为...」
5. 身份型：「月入X万的人，都在用这个...」

输出格式（只输出JSON，不要其他内容）：
{"titles":["标题1（带emoji）","标题2（带emoji）","标题3（带emoji）"],"tags":["#话题1","#话题2","#话题3","#话题4","#话题5"]}"""

# ===================================================
# 调用 Qwen API
# ===================================================
def call_qwen(system_prompt: str, user_content: str, api_key: str) -> str:
    try:
        import urllib.request as ur
        payload = json.dumps({
            "model": "qwen-turbo",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user",   "content": user_content}
            ]
        }).encode("utf-8")
        req = ur.Request(
            "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}"
            },
            method="POST"
        )
        with ur.urlopen(req, timeout=60) as r:
            result = json.loads(r.read().decode())
            return result["choices"][0]["message"]["content"].strip()
    except Exception as e:
        return f"LLM调用失败: {str(e)}"

# ===================================================
# /machine-code  生成机器码
# ===================================================
@app.get("/machine-code")
def machine_code():
    code = get_machine_code()
    return JSONResponse({
        "machine_code": code,
        "timestamp": datetime.now().isoformat()
    })

# ===================================================
# /verify-license  验证激活码
# ===================================================
@app.post("/verify-license")
async def verify_license(request: Request):
    try:
        body = await request.json()
        activation_code = body.get("activation_code", "").strip()

        if not activation_code:
            return JSONResponse({"success": False, "message": "激活码不能为空"}, status_code=400)

        licenses = load_licenses()
        machine_code = get_machine_code()

        # 查找激活码
        for lic in licenses.get("codes", []):
            if lic.get("code") == activation_code:
                # 检查激活码是否有效
                if lic.get("status") != "active":
                    return JSONResponse({"success": False, "message": "激活码已过期或被禁用"})

                # 检查机器码是否匹配（* 表示通用）
                if lic.get("machine_code") != "*" and lic.get("machine_code") != machine_code:
                    return JSONResponse({"success": False, "message": "激活码与当前机器不匹配"})

                return JSONResponse({
                    "success": True,
                    "message": "激活成功",
                    "machine_code": machine_code,
                    "activation_time": datetime.now().isoformat()
                })

        return JSONResponse({"success": False, "message": "激活码无效"})
    except Exception as e:
        return JSONResponse({"success": False, "message": f"验证失败: {str(e)}"}, status_code=500)

# ===================================================
# /rewrite  文案改写
# ===================================================
@app.post("/rewrite")
async def rewrite(request: Request, text: str = Form(None), system: str = Form(default="")):
    if text is None:
        body = await request.body()
        try:
            data = json.loads(body)
            text = data.get("text", "")
            system = data.get("system", "")
        except Exception:
            return JSONResponse({"error": "缺少text参数"}, status_code=400)
    api_key = get_qwen_key(request)
    style_prompt = system if system else XUE_SYSTEM_PROMPT
    result = call_qwen(style_prompt, f"请按照营销话术改写以下文案：\n\n{text}", api_key)
    return JSONResponse({"result": result})

# ===================================================
# /generate-title  爆款标题+话题
# ===================================================
@app.post("/generate-title")
async def generate_title(request: Request, text: str = Form(None)):
    if text is None:
        body = await request.body()
        try:
            data = json.loads(body)
            text = data.get("text", "")
        except Exception:
            return JSONResponse({"error": "缺少text参数"}, status_code=400)
    api_key = get_qwen_key(request)
    raw = call_qwen(XUE_TITLE_PROMPT, f"根据以下文案生成爆款标题和话题标签：\n\n{text}", api_key)
    try:
        match = re.search(r'\{.*\}', raw, re.DOTALL)
        if match:
            data = json.loads(match.group())
            return JSONResponse({"result": data})
    except Exception:
        pass
    return JSONResponse({"result": {"titles": [raw], "tags": []}})

# ===================================================
# 抖音工具函数
# ===================================================
def extract_sec_uid(url: str) -> str:
    m = re.search(r'sec_uid=([\w-]+)', url)
    if m:
        return m.group(1)
    m = re.search(r'/user/([\w-]+)', url)
    if m:
        return m.group(1)
    return ""

def make_douyin_headers(cookie: str) -> dict:
    """增强的抖音请求头，防止被识别为爬虫"""
    return {
        "Cookie": cookie,
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
        "Referer": "https://www.douyin.com/",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "gzip, deflate, br",
        "X-Requested-With": "XMLHttpRequest",
        "Sec-Fetch-Dest": "empty",
        "Sec-Fetch-Mode": "cors",
        "Sec-Fetch-Site": "same-origin",
    }

# ===================================================
# /user-videos  拉取博主视频列表
# ===================================================
@app.post("/user-videos")
async def user_videos(request: Request):
    body = await request.json()
    url = body.get("url", "")
    max_count = body.get("count", 12)
    sort_by = body.get("sort_by", "play")
    cookie = get_douyin_cookie(request)

    sec_uid = extract_sec_uid(url)
    if not sec_uid:
        return JSONResponse({"error": "无法解析博主ID，请粘贴博主主页链接"}, status_code=400)

    try:
        import urllib.request as ur
        api_url = (
            f"https://www.douyin.com/aweme/v1/web/aweme/post/"
            f"?device_platform=webapp&aid=6383"
            f"&sec_user_id={sec_uid}&count={max_count}&max_cursor=0"
        )
        req = ur.Request(api_url, headers=make_douyin_headers(cookie))
        with ur.urlopen(req, timeout=15) as r:
            data = json.loads(r.read().decode())

        videos = []
        for v in data.get("aweme_list", []):
            cover_list = v.get("video", {}).get("cover", {}).get("url_list", [])
            stats = v.get("statistics", {})
            videos.append({
                "aweme_id": v.get("aweme_id", ""),
                "title": v.get("desc", "")[:80],
                "cover": cover_list[0] if cover_list else "",
                "likes": stats.get("digg_count", 0),
                "comments": stats.get("comment_count", 0),
                "shares": stats.get("share_count", 0),
                "plays": stats.get("play_count", 0),
                "video_url": f"https://www.douyin.com/video/{v.get('aweme_id', '')}",
            })

        # 按指定字段排序
        if sort_by == "likes":
            videos.sort(key=lambda x: x["likes"], reverse=True)
        else:
            videos.sort(key=lambda x: x["plays"], reverse=True)

        return JSONResponse({"success": True, "count": len(videos), "videos": videos})
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

# ===================================================
# /fetch-video  下载视频+whisper提取文字
# ===================================================
def run_fetch_video(task_id: str, url: str, out_path: str, cookie: str):
    tasks[task_id] = {"status": "running", "step": "下载视频"}
    try:
        video_path = f"{out_path}/source.mp4"

        cookie_file = f"{out_path}/cookies.txt"
        with open(cookie_file, "w") as cf:
            cf.write("# Netscape HTTP Cookie File\n")
            for kv in cookie.split("; "):
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    cf.write(f".douyin.com\tTRUE\t/\tFALSE\t0\t{k.strip()}\t{v.strip()}\n")

        dl_result = subprocess.run([
            "yt-dlp",
            "--cookies", cookie_file,
            "--add-header", "Referer:https://www.douyin.com/",
            "--no-playlist",
            "-f", "mp4/best[ext=mp4]/best",
            "-o", video_path,
            "--no-warnings",
            url
        ], capture_output=True, text=True, timeout=120)

        if dl_result.returncode != 0 or not os.path.exists(video_path):
            tasks[task_id] = {"status": "failed", "error": f"下载失败: {dl_result.stderr[-300:]}"}
            return

        tasks[task_id]["step"] = "提取音频"
        audio_path = f"{out_path}/audio.wav"
        subprocess.run([
            "ffmpeg", "-y", "-i", video_path,
            "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", audio_path
        ], capture_output=True, timeout=60)

        tasks[task_id]["step"] = "语音转文字"
        transcript = ""
        if os.path.exists(audio_path):
            whisper_result = subprocess.run([
                "python", "-c",
                f'import whisper; model=whisper.load_model("base"); r=model.transcribe("{audio_path}",language="zh"); print(r["text"])'
            ], capture_output=True, text=True, timeout=180)
            if whisper_result.returncode == 0:
                transcript = whisper_result.stdout.strip()

        tasks[task_id] = {
            "status": "done",
            "video_url": f"{BACKEND_URL}/file/{task_id}/source.mp4",
            "transcript": transcript,
        }
    except Exception as e:
        tasks[task_id] = {"status": "failed", "error": str(e)}

@app.post("/fetch-video")
async def fetch_video(request: Request, url: str = Form(None)):
    cookie = get_douyin_cookie(request)
    if url is None:
        body = await request.body()
        try:
            data = json.loads(body)
            url = data.get("url", "")
        except Exception:
            return JSONResponse({"error": "缺少url"}, status_code=400)
    task_id = str(uuid.uuid4())[:8]
    out_path = f"{OUTPUT_DIR}/{task_id}"
    os.makedirs(out_path, exist_ok=True)
    tasks[task_id] = {"status": "pending"}
    threading.Thread(target=run_fetch_video, args=(task_id, url, out_path, cookie), daemon=True).start()
    return JSONResponse({"success": True, "task_id": task_id})

# ===================================================
# TTS 生成音频
# ===================================================
def run_tts(task_id, text, voice, out_path):
    tasks[task_id] = {"status": "running", "step": "生成音频"}
    try:
        audio_file = f"{out_path}/audio.mp3"
        voice_name = VOICES.get(voice, "zh-CN-XiaoxiaoNeural")
        async def _gen():
            tts = edge_tts.Communicate(text, voice_name)
            await tts.save(audio_file)
        asyncio.run(_gen())
        tasks[task_id] = {
            "status": "done", "type": "audio",
            "audio_url": f"{BACKEND_URL}/file/{task_id}/audio.mp3"
        }
    except Exception as e:
        tasks[task_id] = {"status": "failed", "error": str(e)}

@app.post("/generate-audio")
async def generate_audio(text: str = Form(...), voice: str = Form(default="xiaoxiao")):
    task_id = str(uuid.uuid4())[:8]
    out_path = f"{OUTPUT_DIR}/{task_id}"
    os.makedirs(out_path, exist_ok=True)
    tasks[task_id] = {"status": "pending"}
    threading.Thread(target=run_tts, args=(task_id, text, voice, out_path), daemon=True).start()
    return JSONResponse({"success": True, "task_id": task_id})

# ===================================================
# 数字人 LivePortrait
# ===================================================
def run_liveportrait(task_id, img_path, vid_path, out_path):
    tasks[task_id] = {"status": "running", "step": "生成数字人视频"}
    result = subprocess.run([
        "python", "inference.py",
        "-s", img_path, "-d", vid_path, "--output-dir", out_path
    ], capture_output=True, text=True, cwd="/root/autodl-tmp/LivePortrait")
    if result.returncode != 0:
        tasks[task_id] = {"status": "failed", "error": result.stderr[-300:]}
        return
    for f in os.listdir(out_path):
        if f.endswith(".mp4") and "concat" not in f:
            tasks[task_id] = {"status": "done", "type": "video", "video_url": f"{BACKEND_URL}/file/{task_id}/{f}"}
            return
    tasks[task_id] = {"status": "failed", "error": "未生成视频"}

@app.post("/generate-video")
async def generate_video(source_image: UploadFile = File(...), driving_video: UploadFile = File(...)):
    task_id = str(uuid.uuid4())[:8]
    img_path = f"/tmp/{task_id}_source.jpg"
    vid_path = f"/tmp/{task_id}_driving.mp4"
    out_path = f"{OUTPUT_DIR}/{task_id}"
    os.makedirs(out_path, exist_ok=True)
    with open(img_path, "wb") as f: f.write(await source_image.read())
    with open(vid_path, "wb") as f: f.write(await driving_video.read())
    tasks[task_id] = {"status": "pending"}
    threading.Thread(target=run_liveportrait, args=(task_id, img_path, vid_path, out_path), daemon=True).start()
    return JSONResponse({"success": True, "task_id": task_id})

# ===================================================
# 合并视频+音频+字幕+BGM
# ===================================================
def run_merge(task_id, video_path, audio_path, subtitle_text, bgm_type, out_path):
    tasks[task_id] = {"status": "running", "step": "合并视频音频字幕"}
    try:
        srt_path = f"{out_path}/subtitle.srt"
        sentences = [s.strip() for s in re.split(r'[，。！？,!?]', subtitle_text) if s.strip()]
        duration_per = 3
        with open(srt_path, "w") as f:
            for i, w in enumerate(sentences):
                start = i * duration_per
                end = start + duration_per
                f.write(f"{i+1}\n00:00:{start:02d},000 --> 00:00:{end:02d},000\n{w}\n\n")

        output_file = f"{out_path}/final.mp4"
        bgm_map = {
            "轻快": "/root/autodl-tmp/assets/bgm_happy.mp3",
            "舒缓": "/root/autodl-tmp/assets/bgm_calm.mp3",
            "活力": "/root/autodl-tmp/assets/bgm_energy.mp3",
        }
        bgm_path = bgm_map.get(bgm_type, "")
        subtitle_style = "FontSize=22,PrimaryColour=&HFFFFFF,OutlineColour=&H000000,Outline=2,Bold=1"

        if bgm_path and os.path.exists(bgm_path):
            cmd = [
                "ffmpeg", "-y", "-i", video_path, "-i", audio_path, "-i", bgm_path,
                "-filter_complex", "[1:a]volume=1.0[voice];[2:a]volume=0.15[bgm];[voice][bgm]amix=inputs=2:duration=first[aout]",
                "-vf", f"subtitles={srt_path}:force_style='{subtitle_style}'",
                "-map", "0:v", "-map", "[aout]", "-c:v", "libx264", "-c:a", "aac", "-shortest", output_file
            ]
        else:
            cmd = [
                "ffmpeg", "-y", "-i", video_path, "-i", audio_path,
                "-vf", f"subtitles={srt_path}:force_style='{subtitle_style}'",
                "-c:v", "libx264", "-c:a", "aac", "-shortest", output_file
            ]

        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            tasks[task_id] = {"status": "failed", "error": result.stderr[-300:]}
            return
        tasks[task_id] = {"status": "done", "type": "final", "video_url": f"{BACKEND_URL}/file/{task_id}/final.mp4"}
    except Exception as e:
        tasks[task_id] = {"status": "failed", "error": str(e)}

@app.post("/merge")
async def merge(video_url: str = Form(...), audio_url: str = Form(...),
                subtitle_text: str = Form(...), bgm_type: str = Form(default="无BGM")):
    import requests as req_lib
    task_id = str(uuid.uuid4())[:8]
    out_path = f"{OUTPUT_DIR}/{task_id}"
    os.makedirs(out_path, exist_ok=True)
    video_path = f"{out_path}/input.mp4"
    audio_path = f"{out_path}/input.mp3"
    with open(video_path, "wb") as f: f.write(req_lib.get(video_url).content)
    with open(audio_path, "wb") as f: f.write(req_lib.get(audio_url).content)
    tasks[task_id] = {"status": "pending"}
    threading.Thread(target=run_merge, args=(task_id, video_path, audio_path, subtitle_text, bgm_type, out_path), daemon=True).start()
    return JSONResponse({"success": True, "task_id": task_id})

# ===================================================
# 通用接口
# ===================================================
@app.get("/status/{task_id}")
def get_status(task_id: str):
    return JSONResponse(tasks.get(task_id, {"status": "not_found"}))

@app.get("/file/{task_id}/{filename}")
def get_file(task_id: str, filename: str):
    path = f"{OUTPUT_DIR}/{task_id}/{filename}"
    if not os.path.exists(path):
        return JSONResponse({"error": "文件不存在"}, status_code=404)
    return FileResponse(path)

@app.get("/voices")
def get_voices():
    return JSONResponse({"voices": [
        {"id": "xiaoxiao", "name": "晓晓", "desc": "温柔女声"},
        {"id": "xiaoyi",   "name": "晓伊", "desc": "活泼女声"},
        {"id": "yunjian",  "name": "云健", "desc": "成熟男声"},
        {"id": "yunxi",    "name": "云希", "desc": "阳光男声"},
        {"id": "yunxia",   "name": "云夏", "desc": "自然男声"},
        {"id": "yunyang",  "name": "云扬", "desc": "播音男声"},
    ]})

@app.get("/health")
def health():
    return {"status": "ok", "services": ["liveportrait","tts","merge","rewrite","fetch-video","generate-title","user-videos","machine-code","verify-license"]}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=6006)
