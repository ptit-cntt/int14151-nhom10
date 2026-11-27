#!/usr/bin/env bash
# Triển khai DocQA:
#   Trình duyệt -HTTPS-> <project>.pages.dev (web tĩnh + Pages Function /api/*)
#               -HTTP-> Nginx reverse proxy -LAN-> Docker (API DocQA) trên máy chủ ứng dụng
#
# Dùng:  deploy/deploy.sh <bước>
#   prepare   tạo deploy/.env chứa ORIGIN_SECRET ngẫu nhiên (không commit)
#   docker    build & chạy stack Docker Compose trên máy này
#   pages     build web + deploy Cloudflare Pages, cấu hình secret (cần `npx wrangler login`)
#   nginx     cài site Nginx trên reverse proxy (cần sudo trên server)
#   check     kiểm tra end-to-end
#   all       chạy lần lượt tất cả
#
# Cấu hình hạ tầng đặt trong deploy/.env (không commit) hoặc biến môi trường:
#   SSH_CMD      lệnh SSH tới reverse proxy, vd: ssh user@proxy-host
#   ORIGIN_HOST  hostname công khai của reverse proxy (vd: docqa.<ip-dạng-gạch>.sslip.io)
#   UPSTREAM     địa chỉ API trong LAN mà proxy chuyển tới, vd: 10.0.0.5:8020
#   PAGES_PROJECT (mặc định docqa-nhom10), SUDO_PASSWORD (tùy chọn)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEPLOY="$ROOT/deploy"
ENV_FILE="$DEPLOY/.env"
# Nạp cấu hình hạ tầng (biến môi trường đang có được ưu tiên)
if [[ -f "$ENV_FILE" ]]; then
  while IFS='=' read -r key value; do
    [[ -z "$key" || "$key" == \#* ]] && continue
    [[ -z "${!key:-}" ]] && export "$key=$value"
  done <"$ENV_FILE"
fi
REMOTE_DIR="docqa-deploy"
PAGES_PROJECT="${PAGES_PROJECT:-docqa-nhom10}"
WRANGLER="npx --yes wrangler@4"
PAGES_DIR="$DEPLOY/cloudflare-pages"

log() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
remote() { $SSH_CMD "$@"; }
require() {
  local name
  for name in "$@"; do
    [[ -n "${!name:-}" ]] || { echo "Thiếu $name trong $ENV_FILE"; exit 1; }
  done
}
env_get() { printf '%s' "${!1:-}"; }
rand() { LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c "$1"; }

step_prepare() {
  log "Chuẩn bị bí mật origin"
  if [[ ! -f "$ENV_FILE" ]]; then
    umask 077
    printf 'ORIGIN_SECRET=%s\n' "$(rand 48)" >"$ENV_FILE"
    echo "Đã tạo $ENV_FILE"
  fi
  [[ -f "$ROOT/.env" ]] || { echo "Thiếu $ROOT/.env (copy từ .env.example)"; exit 1; }
}

step_docker() {
  log "Build & chạy Docker Compose"
  cd "$ROOT"
  docker compose up -d --build
  docker compose ps
}

step_pages() {
  require ORIGIN_HOST ORIGIN_SECRET
  log "Cloudflare Pages: project $PAGES_PROJECT"
  rm -rf "$PAGES_DIR/public" && cp -r "$ROOT/web" "$PAGES_DIR/public"
  cd "$PAGES_DIR"
  $WRANGLER pages project list 2>/dev/null | grep -q " $PAGES_PROJECT " \
    || $WRANGLER pages project create "$PAGES_PROJECT" --production-branch main
  printf '%s' "http://$ORIGIN_HOST" | $WRANGLER pages secret put ORIGIN_URL --project-name "$PAGES_PROJECT"
  env_get ORIGIN_SECRET | tr -d '\n' | $WRANGLER pages secret put ORIGIN_SECRET --project-name "$PAGES_PROJECT"
  # Secret chỉ có hiệu lực từ lần deploy kế tiếp -> deploy sau khi đặt secret
  $WRANGLER pages deploy public --project-name "$PAGES_PROJECT" --branch main --commit-dirty=true
  cd "$ROOT"
}

public_host() {
  echo "${PUBLIC_HOST:-$PAGES_PROJECT.pages.dev}"
}

step_nginx() {
  require SSH_CMD ORIGIN_HOST UPSTREAM ORIGIN_SECRET
  local host conf remote_home staged install
  host="$(public_host)"
  log "Cài site Nginx $ORIGIN_HOST -> $UPSTREAM (Host công khai: $host)"
  conf="$(sed -e "s|__ORIGIN_HOST__|$ORIGIN_HOST|g" -e "s|__UPSTREAM__|$UPSTREAM|g" \
              -e "s|__PUBLIC_HOST__|$host|g" -e "s|__ORIGIN_SECRET__|$(env_get ORIGIN_SECRET)|g" \
              "$DEPLOY/nginx/docqa.conf.template")"
  remote "mkdir -p ~/$REMOTE_DIR"
  printf '%s\n' "$conf" | remote "umask 077; cat > ~/$REMOTE_DIR/docqa.nginx.conf"
  # sudo đổi HOME thành /root -> dùng đường dẫn tuyệt đối
  remote_home="$(remote 'printf %s "$HOME"')"
  staged="$remote_home/$REMOTE_DIR/docqa.nginx.conf"
  install="install -m 644 $staged /etc/nginx/sites-available/$ORIGIN_HOST \
    && ln -sf /etc/nginx/sites-available/$ORIGIN_HOST /etc/nginx/sites-enabled/$ORIGIN_HOST \
    && nginx -t && systemctl reload nginx && rm -f $staged"
  if [[ -n "${SUDO_PASSWORD:-}" ]]; then
    printf '%s\n' "$SUDO_PASSWORD" | remote "sudo -S -p '' bash -c '$install'"
  else
    $SSH_CMD -t "sudo bash -c '$install'"
  fi
}

step_check() {
  require SSH_CMD ORIGIN_HOST UPSTREAM
  local host
  host="$(public_host)"
  log "Kiểm tra"
  echo -n "Local  /ready: "; curl -s --max-time 5 "http://localhost:8020/ready"; echo
  echo -n "Server -> upstream /api/ready: "; remote "curl -s --max-time 5 http://$UPSTREAM/api/ready"; echo
  echo -n "Origin không có header bí mật (mong đợi 403): "
  curl -s -o /dev/null -w '%{http_code}\n' "http://$ORIGIN_HOST/api/ready"
  echo -n "Công khai https://$host/api/ready: "; curl -s --max-time 15 "https://$host/api/ready"; echo
}

case "${1:-}" in
  prepare) step_prepare ;;
  docker) step_docker ;;
  pages) step_pages ;;
  nginx) step_nginx ;;
  check) step_check ;;
  all) step_prepare; step_docker; step_pages; step_nginx; step_check ;;
  *) sed -n '2,16p' "$0"; exit 1 ;;
esac
