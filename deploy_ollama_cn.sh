#!/usr/bin/env bash
# Ollama 国产网络友好部署（对齐 deploy_ollama_ubuntu.md）
# 用法：chmod +x deploy_ollama_cn.sh && ./deploy_ollama_cn.sh
# 需要 sudo（安装二进制、systemd、可选 CUDA / ufw）
#
# WSL2 说明：若在 WSL 内运行且 Windows 已安装 NVIDIA 驱动，请勿执行文档中的「apt purge nvidia*」；
# 本脚本默认跳过宿主机驱动/CUDA 重装，仅安装 Ollama 并监听 0.0.0.0:8801。

set -euo pipefail

# root 下不嵌套 sudo（便于 `sudo bash deploy_ollama_cn.sh` 一次性跑完）
SUDO_CMD=()
if [[ "${EUID:-$(id -u)}" -ne 0 ]]; then
  SUDO_CMD=(sudo)
fi

OLLAMA_PORT="${OLLAMA_PORT:-8801}"
INSTALL_SH_URL="${INSTALL_SH_URL:-https://ollama.com/install.sh}"

# ollama.com/download 会被脚本拼接为：BASE/ollama-linux-amd64.tar.zst
# 等价官方跳转：https://github.com/ollama/ollama/releases/latest/download/ollama-linux-amd64.tar.zst
GITHUB_DL_BASE="https://github.com/ollama/ollama/releases/latest/download"
# 国内线路可按实际可用性增删；最后一项为官方源（直连 GitHub release）
DOWNLOAD_MIRRORS=(
  "https://ghproxy.cn/${GITHUB_DL_BASE}"
  "https://mirror.ghproxy.com/${GITHUB_DL_BASE}"
  "https://ghfast.top/${GITHUB_DL_BASE}"
  "https://github.moeyy.xyz/${GITHUB_DL_BASE}"
  "https://ollama.com/download"
)

die() { echo "ERROR: $*" >&2; exit 1; }
need_cmd() { command -v "$1" >/dev/null 2>&1 || die "缺少命令: $1"; }

if [[ "${SKIP_CUDA_INSTALL:-1}" == "1" ]]; then
  echo ">>> 跳过 CUDA Toolkit 安装（默认）。WSL 或已可用 nvidia-smi 时可省略。"
  echo "    若需在裸机 Ubuntu 上用清华源安装 CUDA，请自行参考：https://mirrors.tuna.tsinghua.edu.cn/help/"
  echo "    并设置 SKIP_CUDA_INSTALL=0 后在本脚本末尾按需追加命令。"
fi

need_cmd curl
if [[ "$(uname -s)" != "Linux" ]]; then
  die "本脚本仅适用于 Linux"
fi

export DEBIAN_FRONTEND=noninteractive

echo ">>> 安装依赖：zstd（解压 .tar.zst 可能需要）"
"${SUDO_CMD[@]}" apt-get update -qq
"${SUDO_CMD[@]}" apt-get install -y zstd ca-certificates curl

fetch_install_sh() {
  # 部分网络环境下 HTTP/2 会触发 framing error，强制 HTTP/1.1 更稳
  curl --http1.1 --retry 3 --retry-delay 2 -fsSL --connect-timeout 45 "$INSTALL_SH_URL"
}

patch_install_payload() {
  local script="$1"
  local base="$2"
  echo "$script" \
    | sed "s|https://ollama.com/download|${base}|g" \
    | sed 's/curl --fail/curl --http1.1 --fail/g' \
    | sed 's/curl -fsSL/curl --http1.1 -fsSL/g'
}

run_install_with_mirror() {
  local base="$1"
  local script="$2"
  echo ">>> 尝试下载源 BASE=${base}"
  local payload
  payload="$(patch_install_payload "$script" "$base")"
  if [[ ${#SUDO_CMD[@]} -eq 0 ]]; then
    echo "$payload" | bash
  else
    echo "$payload" | sudo -E bash
  fi
}

installed=0
script=""
set +e
script="$(fetch_install_sh)"
fetch_ec=$?
set -e
if [[ $fetch_ec -ne 0 ]] || [[ -z "${script:-}" ]]; then
  die "无法下载官方 install.sh（curl 退出码 ${fetch_ec}），请检查网络后重试"
fi

for base in "${DOWNLOAD_MIRRORS[@]}"; do
  set +e
  run_install_with_mirror "$base" "$script"
  ins_ec=$?
  set -e
  if [[ $ins_ec -eq 0 ]] && command -v ollama >/dev/null 2>&1; then
    installed=1
    break
  fi
  echo "WARN: 本线路安装失败 (exit=${ins_ec})，尝试下一个…" >&2
done

[[ "$installed" -eq 1 ]] || die "所有下载镜像均失败，请检查网络或自行 export https_proxy 后重试"

need_cmd ollama

echo ">>> 配置 systemd：OLLAMA_HOST=0.0.0.0:${OLLAMA_PORT}"
"${SUDO_CMD[@]}" mkdir -p /etc/systemd/system/ollama.service.d
"${SUDO_CMD[@]}" tee /etc/systemd/system/ollama.service.d/override.conf >/dev/null <<EOF
[Service]
Environment="OLLAMA_HOST=0.0.0.0:${OLLAMA_PORT}"
EOF

"${SUDO_CMD[@]}" systemctl daemon-reload
"${SUDO_CMD[@]}" systemctl enable ollama
"${SUDO_CMD[@]}" systemctl restart ollama

echo ">>> 监听检查"
"${SUDO_CMD[@]}" ss -tlnp | grep ":${OLLAMA_PORT}" || die "未看到端口 ${OLLAMA_PORT} 监听"

if "${SUDO_CMD[@]}" ufw status >/dev/null 2>&1; then
  echo ">>> ufw 放行 TCP ${OLLAMA_PORT}"
  "${SUDO_CMD[@]}" ufw allow "${OLLAMA_PORT}/tcp" || true
  "${SUDO_CMD[@]}" ufw reload || true
  "${SUDO_CMD[@]}" ufw status | grep "${OLLAMA_PORT}" || true
else
  echo ">>> 未检测到 ufw 或未启用，跳过防火墙规则"
fi

echo ">>> 拉取模型 minicpm-v（体积较大，可视网络设置 export https_proxy=…）"
OLLAMA_HOST="127.0.0.1:${OLLAMA_PORT}" ollama pull minicpm-v

echo ">>> 本机校验"
curl -fsS "http://127.0.0.1:${OLLAMA_PORT}/" | head -c 200 || true
echo

echo "OK：部署完成。对外地址 http://<本机IP>:${OLLAMA_PORT}"
echo "    systemctl status ollama | ollama list"
