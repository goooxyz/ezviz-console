#!/bin/bash
# 萤石摄像头控制台一键部署脚本
# 用法（在服务器上跑一次）：
#   curl -fsSL https://raw.githubusercontent.com/goooxyz/ezviz-console/main/install.sh | bash
# 装完按提示填好 /opt/ezviz-console/.env 里的密钥，再跑一次本脚本即可启动。
set -e

REPO="https://github.com/goooxyz/ezviz-console.git"
DIR="/opt/ezviz-console"

echo "== 1/4 拉取代码 =="
fetch_code() {
  # 先试 git 直连，不行就改打包下载（有的服务器 git 连不上 GitHub，但 curl 能通）
  if git clone --depth 1 "$REPO" "$DIR" 2>/dev/null; then
    return 0
  fi
  echo "git 直连失败，改用打包下载..."
  tmp=$(mktemp -d)
  if ! curl -fsSL "https://codeload.github.com/goooxyz/ezviz-console/tar.gz/refs/heads/main" -o "$tmp/pkg.tar.gz"; then
    curl -fsSL "https://mirror.ghproxy.com/https://github.com/goooxyz/ezviz-console/archive/refs/heads/main.tar.gz" -o "$tmp/pkg.tar.gz"
  fi
  mkdir -p "$DIR"
  tar xzf "$tmp/pkg.tar.gz" -C "$tmp"
  cp -a "$tmp/ezviz-console-main/." "$DIR/"
  rm -rf "$tmp"
}
if [ -d "$DIR/.git" ]; then
  cd "$DIR"
  git pull --ff-only || echo "更新失败，继续用现有代码。"
elif [ -d "$DIR" ]; then
  # 不是 git 仓库（之前打包下载的）：先备份 .env，再重新拉一份
  [ -f "$DIR/.env" ] && cp "$DIR/.env" /tmp/ezviz-console.env.bak
  rm -rf "$DIR"
  fetch_code
  cd "$DIR"
  [ -f /tmp/ezviz-console.env.bak ] && cp /tmp/ezviz-console.env.bak "$DIR/.env"
else
  fetch_code
  cd "$DIR"
fi

echo "== 2/4 准备配置 =="
if [ ! -f .env ]; then
  cp .env.example .env
  echo ".env 已从模板创建，位置：$DIR/.env"
else
  echo ".env 已存在，不覆盖。"
fi

# 检查必填项是否还空着
need_fill=0
for k in EZVIZ_AUTH COS_SECRET_ID COS_SECRET_KEY; do
  if ! grep -q "^$k=.\+" .env 2>/dev/null; then
    echo "  还没填：$k"
    need_fill=1
  fi
done
if [ "$need_fill" = "1" ]; then
  echo ""
  echo "先填好密钥再启动："
  echo "  nano $DIR/.env"
  echo "  必填：EZVIZ_AUTH（萤石 AppKey&Secret）"
  echo "       COS_SECRET_ID、COS_SECRET_KEY（腾讯云访问密钥）"
  echo "  桶名和地域已经预填好了，不用改。"
  echo "填完再跑一次本脚本："
  echo "  curl -fsSL https://raw.githubusercontent.com/goooxyz/ezviz-console/main/install.sh | bash"
  exit 0
fi

echo "== 3/4 启动服务 =="
if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  docker compose up -d --build
  echo "Docker 已启动。"
else
  echo "没检测到 docker compose，改用直接部署："
  if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "  正在装 ffmpeg（录像要用）..."
    (apt-get update -qq && apt-get install -y -qq ffmpeg) || yum install -y ffmpeg || echo "  ffmpeg 没装上，录像会报错，直播抓拍不受影响。"
  fi
  python3 -m venv .venv 2>/dev/null || true
  .venv/bin/pip install -q -r requirements.txt
  cp ezviz-console.service /etc/systemd/system/ 2>/dev/null || true
  systemctl daemon-reload 2>/dev/null || true
  systemctl enable --now ezviz-console 2>/dev/null || (.venv/bin/python app.py >/var/log/ezviz-console.log 2>&1 &)
  echo "直接部署已启动。"
fi

echo "== 4/4 检查 =="
sleep 3
if curl -fs -o /dev/null "http://127.0.0.1:5000/api/status"; then
  echo ""
  echo "部署好了，打开 http://服务器IP:5000 就能用。"
  echo "日志：docker compose logs -f（Docker）或 journalctl -u ezviz-console -f（直接部署）"
else
  echo "服务好像没起来，看一下日志："
  echo "  Docker：cd $DIR && docker compose logs -f"
  echo "  直接部署：journalctl -u ezviz-console -f"
  exit 1
fi
