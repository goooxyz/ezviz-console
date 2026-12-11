"""手动录像：ffmpeg 拉 HLS 直播流，存成本地 mp4。

只录手动开始到手动停止这一段，不做 24 小时录像。
停止时把文件传到 COS（videos/日期/时间.mp4），再删本地文件。
同一时间只允许一路在录。
"""
import os
import shutil
import signal
import subprocess
import threading
import time
from datetime import datetime

import config
import cos_store


class RecordError(Exception):
    """面向用户的错误，文案可直接显示在页面上。"""


class Recorder:
    def __init__(self):
        self._lock = threading.Lock()
        self._proc = None
        self._started_at = None
        self._started_ts = None
        self._path = None
        self._log_path = None
        self._last = None  # 上一段录像的结果 {cos_key/url, size, duration, ...}

    def status(self):
        with self._lock:
            running = self._proc is not None and self._proc.poll() is None
            if self._proc is not None and not running:
                # ffmpeg 自己退出了（比如断流），记下原因并清理状态
                self._last = {
                    "ok": False,
                    "error": "录像中断：ffmpeg 退出了，原因见服务器日志 " + (self._log_path or ""),
                    "stopped_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
                self._proc = None
            info = {
                "running": running,
                "started_at": self._started_at,
                "elapsed": int(time.time() - self._started_ts) if running and self._started_ts else 0,
                "size": self._file_size(),
                "last": self._last,
            }
            return info

    def _file_size(self):
        if self._path and os.path.isfile(self._path):
            try:
                return os.path.getsize(self._path)
            except OSError:
                return 0
        return 0

    def start(self, stream_url):
        """开始录像。stream_url 是 HLS 直播地址（和看直播用同一路）。"""
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                raise RecordError("已经在录像了，先点停止")
            ffmpeg = shutil.which("ffmpeg")
            if not ffmpeg:
                raise RecordError("服务器上没装 ffmpeg：录像需要 ffmpeg，请先安装（见 README）")
            if not stream_url:
                raise RecordError("拿不到直播地址，无法开始录像")
            os.makedirs(config.RECORD_DIR, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            self._path = os.path.join(config.RECORD_DIR, "rec_%s.mp4" % stamp)
            self._log_path = os.path.join(config.RECORD_DIR, "rec_%s.log" % stamp)
            log_file = open(self._log_path, "wb")
            try:
                self._proc = subprocess.Popen(
                    [ffmpeg, "-hide_banner", "-loglevel", "error",
                     "-timeout", "15000000",
                     "-i", stream_url, "-c", "copy",
                     "-movflags", "+faststart", self._path],
                    stdout=subprocess.DEVNULL,
                    stderr=log_file,
                    stdin=subprocess.DEVNULL,
                )
            except Exception as e:
                log_file.close()
                raise RecordError("启动 ffmpeg 失败：" + str(e)[:200])
            self._started_ts = time.time()
            self._started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self._last = None
            # 很快就退出说明拉流失败（比如地址不对），直接报错
            time.sleep(2)
            if self._proc.poll() is not None:
                err = self._read_log_tail()
                self._proc = None
                raise RecordError("拉流失败，ffmpeg 已退出" + ("：" + err if err else ""))
            return {"started_at": self._started_at, "file": os.path.basename(self._path)}

    def stop(self):
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                self._proc = None
                raise RecordError("现在没有在录像")
            proc = self._proc
            started = self._started_at
            path = self._path
            # 先发 SIGINT 让 ffmpeg 正常收尾（写好 mp4 文件头），等 10 秒还不退再强杀
            try:
                proc.send_signal(signal.SIGINT)
            except Exception:
                proc.kill()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
            self._proc = None
            duration = int(time.time() - self._started_ts) if self._started_ts else 0
            size = os.path.getsize(path) if path and os.path.isfile(path) else 0
            result = {
                "ok": True,
                "started_at": started,
                "stopped_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "duration": duration,
                "size": size,
                "cos_key": None,
                "cos_url": None,
                "local_file": None,
            }
            if size <= 0:
                result["ok"] = False
                result["error"] = "录到的文件是空的，可能是直播流断了"
                self._last = result
                return result
            if not cos_store.configured():
                # 没配 COS：文件留在服务器上，告诉用户在哪
                result["local_file"] = path
                result["error"] = "没配 COS，录像保存在服务器本地，没有上传"
                self._last = result
                return result
            key = "videos/%s/%s.mp4" % (
                datetime.now().strftime("%Y-%m-%d"),
                datetime.now().strftime("%H%M%S"),
            )
            try:
                cos_store.upload_file(key, path, "video/mp4")
            except cos_store.CosError as e:
                result["ok"] = False
                result["local_file"] = path
                result["error"] = str(e) + "；录像还保存在服务器本地"
                self._last = result
                return result
            try:
                os.remove(path)
            except OSError:
                pass
            result["cos_key"] = key
            result["cos_url"] = cos_store.presigned_url(key)
            self._last = result
            return result

    def _read_log_tail(self):
        try:
            with open(self._log_path, "rb") as f:
                data = f.read()[-500:].decode("utf-8", "replace").strip()
            lines = [ln for ln in data.splitlines() if ln.strip()]
            return lines[-1][:200] if lines else ""
        except Exception:
            return ""


recorder = Recorder()
