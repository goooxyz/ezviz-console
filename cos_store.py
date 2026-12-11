"""腾讯云 COS 存取：照片和录像的上传、列表、临时访问链接。

只在真正用的时候才建客户端；没配 COS 或没装 SDK 时，
configured() 为 False，调用会抛 CosError，页面会明确提示缺什么。
密钥只从环境变量读，绝不写日志。
"""
import os

import config


class CosError(Exception):
    """面向用户的错误，文案可直接显示在页面上。"""


def configured():
    return config.cos_configured()


def _client():
    if not configured():
        raise CosError(
            "没配 COS：请设置环境变量 COS_BUCKET、COS_REGION、"
            "COS_SECRET_ID、COS_SECRET_KEY"
        )
    try:
        from qcloud_cos import CosConfig, CosS3Client
    except ImportError:
        raise CosError("没装 COS 依赖：请先 pip install -r requirements.txt")
    cfg = CosConfig(
        Region=config.COS_REGION,
        SecretId=config.COS_SECRET_ID,
        SecretKey=config.COS_SECRET_KEY,
        Token=None,
        Scheme="https",
    )
    return CosS3Client(cfg)


def upload_bytes(key, data, content_type):
    """上传一段二进制内容，返回对象 key。"""
    client = _client()
    try:
        client.put_object(
            Bucket=config.COS_BUCKET,
            Body=data,
            Key=key,
            ContentType=content_type,
        )
    except Exception as e:
        raise CosError("上传到 COS 失败：" + _short_err(e))
    return key


def upload_file(key, local_path, content_type):
    """上传一个本地文件。"""
    client = _client()
    try:
        with open(local_path, "rb") as f:
            client.put_object(
                Bucket=config.COS_BUCKET,
                Body=f,
                Key=key,
                ContentType=content_type,
            )
    except Exception as e:
        raise CosError("上传到 COS 失败：" + _short_err(e))
    return key


def list_objects(prefix, limit=100):
    """列出某个前缀下的对象，按 key 倒序（最新的在前），返回 [{key, size, time}]。"""
    client = _client()
    try:
        resp = client.list_objects(
            Bucket=config.COS_BUCKET, Prefix=prefix, MaxKeys=min(limit, 1000)
        )
    except Exception as e:
        raise CosError("读 COS 列表失败：" + _short_err(e))
    items = []
    for obj in resp.get("Contents") or []:
        items.append(
            {
                "key": obj.get("Key", ""),
                "size": obj.get("Size", 0),
                "time": obj.get("LastModified", ""),
            }
        )
    items.sort(key=lambda x: x["key"], reverse=True)
    return items[:limit]


def presigned_url(key, expire=None):
    """生成一个有时效的访问链接（默认 1 小时）。"""
    client = _client()
    try:
        return client.get_presigned_url(
            Method="GET",
            Bucket=config.COS_BUCKET,
            Key=key,
            Expired=expire or config.COS_URL_EXPIRE,
        )
    except Exception as e:
        raise CosError("生成访问链接失败：" + _short_err(e))


def _short_err(e):
    """把 SDK 报错截短，避免把密钥或长堆栈带出来。"""
    msg = str(e)
    return msg[:200]
