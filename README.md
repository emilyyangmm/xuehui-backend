# 薛老师视频生成平台 - 后端服务

这是一个基于 FastAPI 的短视频生成平台后端，支持抖音博主视频拉取、文案改写、语音生成、数字人视频生成、视频合并等功能。

## 功能模块

- ✅ `/user-videos` - 拉取博主视频列表
- ✅ `/rewrite` - 薛老师营销话术文案改写（Qwen API）
- ✅ `/generate-title` - 爆款标题+话题生成
- ✅ `/generate-audio` - 语音合成（Edge TTS）
- ✅ `/generate-video` - 数字人视频生成（LivePortrait）
- ✅ `/merge` - 视频+音频+字幕+BGM 合并
- ✅ `/machine-code` - 生成唯一机器码
- ✅ `/verify-license` - 激活码验证

## 环境要求

```bash
python >= 3.8
fastapi
uvicorn
edge-tts
yt-dlp
ffmpeg
whisper
```

## 启动方式

### 方式1: 直接运行
```bash
cd /root
python -m uvicorn main_api:app --host 0.0.0.0 --port 6006
```

### 方式2: 后台运行（推荐）
```bash
nohup python -m uvicorn main_api:app --host 0.0.0.0 --port 6006 > api.log 2>&1 &
```

### 方式3: 使用 uvicorn 路径
```bash
/root/miniconda3/bin/python /root/miniconda3/bin/uvicorn main_api:app --host 0.0.0.0 --port 6006
```

## 配置说明

### 环境变量
```bash
export QWEN_API_KEY="sk-xxxxx"  # 阿里云 Qwen API Key
export DOUYIN_COOKIE="..."       # 抖音 Cookie
```

### 请求头传递（支持多用户）
```bash
# 覆盖 Qwen API Key
-H "X-Qwen-Key: sk-xxxxx"

# 传递 Douyin Cookie
-H "X-Douyin-Cookie: xxxxxx"
```

## API 使用示例

### 1. 获取机器码
```bash
curl https://backend-url/machine-code
```

### 2. 验证激活码
```bash
curl -X POST https://backend-url/verify-license \
  -H "Content-Type: application/json" \
  -d '{"activation_code": "LICENSE-DEMO-2026"}'
```

### 3. 拉取博主视频
```bash
curl -X POST https://backend-url/user-videos \
  -H "Content-Type: application/json" \
  -H "X-Douyin-Cookie: xxxxx" \
  -d '{"url": "https://www.douyin.com/user/MS4wLjABxxxxxx", "count": 12, "sort_by": "play"}'
```

### 4. 文案改写
```bash
curl -X POST https://backend-url/rewrite \
  -H "X-Qwen-Key: sk-xxxxx" \
  -F "text=原始文案内容"
```

## 激活码管理

激活码存储在 `/root/licenses.json`，格式如下：

```json
{
  "codes": [
    {
      "code": "LICENSE-DEMO-2026",
      "machine_code": "*",
      "status": "active"
    }
  ]
}
```

- `code`: 激活码字符串
- `machine_code`: 绑定的机器码（"*" 表示不限制）
- `status`: "active" 或 "inactive"

## 注意事项

1. 抖音 Cookie 需要定期更新，过期会导致视频拉取失败
2. Qwen API Key 需要有有效的配额
3. LivePortrait 和 Whisper 模型需要提前下载到主机

## 更新日志

### 2026-04-07
- ✅ 新增 `/machine-code` 接口
- ✅ 新增 `/verify-license` 接口
- ✅ 优化抖音请求头，防止被识别为爬虫
- ✅ 支持 `sort_by` 参数（按点赞或播放量排序）
