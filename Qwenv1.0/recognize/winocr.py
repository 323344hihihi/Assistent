"""调用 Windows 自带的OCR（Windows.Media.Ocr）。

为什么用它：零安装、离线，Windows 10/11 装了中文语言包就带简体中文识别。只能在 Windows 上用，
所以识别引擎里它只是"没配云端密钥时的本地方案"。

做法：PowerShell 加载 WinRT 的 OcrEngine，读图，输出每行文字和每个词的坐标（JSON）。
脚本用 -EncodedCommand 传进去，图片路径走环境变量，这样中文路径和中文输出都不会乱码。
脚本不编译任何代码（没有 Add-Type），但会加载系统自带的 System.Runtime.WindowsRuntime 程序集，
因为 Windows PowerShell 5.1 等待 WinRT 异步操作只有这一条路（轮询 Status 不行：拿到的 COM 对象上
没有投影出 Status / GetResults）。有的受管环境把"加载程序集"也拦掉，那种环境下本地识别用不了，
只能配云端密钥。

实测（2026-11，Windows 11）：截图上的字只有十来个像素高时直接识别错字很多，放大 3 倍再认基本全对，
所以小图默认先放大（见 _SCALE_TARGET）。
"""
import base64
import json
import os
import subprocess
import sys

import config

from .common import RecognizeError

# 纯 ASCII 脚本。ASSISTENT_OCR_SRC / ASSISTENT_OCR_LANG / ASSISTENT_OCR_SCALE 由 Python 通过环境变量传入。
_SCRIPT = r'''
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
[void][System.Reflection.Assembly]::Load('System.Runtime.WindowsRuntime, Version=4.0.0.0, Culture=neutral, PublicKeyToken=b77a5c561934e089')
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, $type) {
    $task = $asTaskGeneric.MakeGenericMethod($type).Invoke($null, @($op))
    $task.Wait(-1) | Out-Null
    $task.Result
}
[void][Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
[void][Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime]
[void][Windows.Graphics.Imaging.BitmapTransform, Windows.Foundation, ContentType=WindowsRuntime]
[void][Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
[void][Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]
[void][Windows.Storage.Streams.IRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]

# The engine refuses images above MaxImageDimension: scale those down. Either way the coordinates
# change with the scale; relative positions do not.
$max = [Windows.Media.Ocr.OcrEngine]::MaxImageDimension
$transform = [Windows.Graphics.Imaging.BitmapTransform]::new()
$transform.InterpolationMode = [Windows.Graphics.Imaging.BitmapInterpolationMode]::Cubic
$scale = 1.0
if ($env:ASSISTENT_OCR_SCALE) { $scale = [double]::Parse($env:ASSISTENT_OCR_SCALE, [System.Globalization.CultureInfo]::InvariantCulture) }
$stream = $null
try {
    $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:ASSISTENT_OCR_SRC)) ([Windows.Storage.StorageFile])
    $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $scale = [Math]::Min($scale, [Math]::Min($max / $decoder.PixelWidth, $max / $decoder.PixelHeight))
    if ($scale -ne 1.0) {
        $transform.ScaledWidth = [uint32][Math]::Floor($decoder.PixelWidth * $scale)
        $transform.ScaledHeight = [uint32][Math]::Floor($decoder.PixelHeight * $scale)
    }
    $bitmap = Await ($decoder.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8, [Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied, $transform, [Windows.Graphics.Imaging.ExifOrientationMode]::IgnoreExifOrientation, [Windows.Graphics.Imaging.ColorManagementMode]::DoNotColorManage)) ([Windows.Graphics.Imaging.SoftwareBitmap])
} catch {
    if ($stream) { $stream.Dispose() }
    throw 'cannot read image: ' + $_.Exception.Message
}

try {
    $lang = [Windows.Globalization.Language]::new($env:ASSISTENT_OCR_LANG)
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
    if (-not $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
    if (-not $engine) { throw 'no OCR language available' }
    $langTag = $engine.RecognizerLanguage.LanguageTag
    $res = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])

    $sb = New-Object System.Text.StringBuilder
    [void]$sb.Append('@@OCR@@{"width":' + $bitmap.PixelWidth + ',"height":' + $bitmap.PixelHeight + ',"lang":' + (ConvertTo-Json $langTag -Compress) + ',"lines":[')
    $firstLine = $true
    foreach ($l in $res.Lines) {
        if (-not $firstLine) { [void]$sb.Append(',') }
        $firstLine = $false
        [void]$sb.Append('{"text":' + (ConvertTo-Json $l.Text -Compress) + ',"words":[')
        $firstWord = $true
        foreach ($w in $l.Words) {
            if (-not $firstWord) { [void]$sb.Append(',') }
            $firstWord = $false
            $r = $w.BoundingRect
            [void]$sb.Append('{"text":' + (ConvertTo-Json $w.Text -Compress) + ',"x":' + $r.X + ',"y":' + $r.Y + ',"w":' + $r.Width + ',"h":' + $r.Height + '}')
        }
        [void]$sb.Append(']}')
    }
    [void]$sb.Append(']}')
    [Console]::Out.WriteLine($sb.ToString())
} finally {
    if ($stream) { $stream.Dispose() }
}
'''

_MARKER = "@@OCR@@"
_TIMEOUT = 180
_SCALE_MAX = 3.0          # 最多放大 3 倍
_SCALE_TARGET = 1400      # 图的短边不到这个像素数就放大，让字有 30 像素上下高


def available():
    """这台机器能不能用本地 OCR：只有 Windows，且系统里带着 PowerShell。"""
    return sys.platform == "win32" and os.path.isfile(_powershell())


def _powershell():
    root = os.environ.get("SystemRoot", r"C:\Windows")
    return os.path.join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")


def recognize(path, lang=None, scale=None):
    """识别一张图片，返回 {"width", "height", "lang", "lines": [{"text", "x0", "y0", "x1", "y1", "words"}]}。
    坐标是识别所用图的像素（放大或缩小后的，但各行相对位置不变）。scale 不传就按图的短边决定放大倍数。"""
    path = os.path.abspath(str(path))
    if not os.path.isfile(path):
        raise RecognizeError("图片文件不存在：%s" % path)
    if scale is None:
        width, height = image_size(path)
        short = min(width or 0, height or 0)
        if short and short < _SCALE_TARGET:
            scale = min(_SCALE_MAX, _SCALE_TARGET / float(short))
    env = dict(os.environ)
    env["ASSISTENT_OCR_SRC"] = path
    env["ASSISTENT_OCR_LANG"] = lang or config.OCR_LANG
    if scale and scale != 1.0:
        env["ASSISTENT_OCR_SCALE"] = repr(float(scale))
    else:
        env.pop("ASSISTENT_OCR_SCALE", None)
    encoded = base64.b64encode(_SCRIPT.encode("utf-16le")).decode("ascii")
    cmd = [_powershell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
           "-EncodedCommand", encoded]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=_TIMEOUT, env=env,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise RecognizeError("本地 OCR 超时（%d 秒），请换小一点的截图或改用云端识别。" % _TIMEOUT)
    out = proc.stdout.decode("utf-8", "replace")
    if _MARKER not in out:
        detail = _tail(proc.stderr.decode("utf-8", "replace")) or _tail(out) or "没有输出"
        raise RecognizeError("本地 OCR 调用失败（PowerShell）：%s" % detail)
    try:
        data = json.loads(out[out.index(_MARKER) + len(_MARKER):].strip())
    except ValueError as e:
        raise RecognizeError("本地 OCR 返回的内容解析不了：%s" % e)
    lines = []
    for ln in data.get("lines") or []:
        words = [{"text": w.get("text", ""), "x0": w["x"], "y0": w["y"],
                  "x1": w["x"] + w["w"], "y1": w["y"] + w["h"]}
                 for w in ln.get("words") or [] if w.get("w") and w.get("h")]
        if not words:
            continue
        lines.append({
            "text": ln.get("text", ""),
            "x0": min(w["x0"] for w in words), "y0": min(w["y0"] for w in words),
            "x1": max(w["x1"] for w in words), "y1": max(w["y1"] for w in words),
            "words": words,
        })
    return {"width": data.get("width"), "height": data.get("height"),
            "lang": data.get("lang") or "", "lines": lines}


def image_size(path):
    """从文件头里读图片的宽高（PNG、JPG、GIF、BMP），读不出返回 (0, 0)。只读文件头，不解码。"""
    with open(path, "rb") as f:
        head = f.read(26)
        if head[:8] == b"\x89PNG\r\n\x1a\n" and len(head) >= 24:
            return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
        if head[:6] in (b"GIF87a", b"GIF89a"):
            return int.from_bytes(head[6:8], "little"), int.from_bytes(head[8:10], "little")
        if head[:2] == b"BM" and len(head) >= 26:
            return int.from_bytes(head[18:22], "little", signed=True), int.from_bytes(head[22:26], "little", signed=True)
        if head[:2] == b"\xff\xd8":
            f.seek(2)
            while True:
                seg = f.read(2)
                if len(seg) < 2 or seg[0] != 0xFF:
                    break
                marker = seg[1]
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    continue
                size = f.read(2)
                if len(size) < 2:
                    break
                length = int.from_bytes(size, "big")
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    body = f.read(5)
                    if len(body) >= 5:
                        return int.from_bytes(body[3:5], "big"), int.from_bytes(body[1:3], "big")
                    break
                f.seek(length - 2, 1)
    return 0, 0


def _tail(text, limit=300):
    text = " ".join(text.split())
    return text[-limit:]
