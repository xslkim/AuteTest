# Ollama（Snap）开机运维指南

> 本文记录 **当前机器已采用的部署方式**：Ubuntu（含 WSL2）上通过 **Snap** 安装 Ollama，监听 **`0.0.0.0:8801`**，模型 **`minicpm-v`**。下次开机按下方「开机自检」即可确认是否可用。

详细裸机/CUDA/驱动步骤仍以根目录 [deploy_ollama_ubuntu.md](deploy_ollama_ubuntu.md) 为准；若未来迁移到官方 `.deb` + systemd，请以该文档为准并同步修改本节。

---

## 一、架构摘要

| 项目 | 说明 |
|------|------|
| 安装方式 | `snap`（通道：`edge`，版本随商店更新） |
| 后台服务 | systemd：`snap.ollama.listener.service` |
| 监听地址 | 由 `snapctl get host` 决定，当前应为 **`0.0.0.0:8801`** |
| 模型目录 | `/var/snap/ollama/common/models` |
| 客户端基址 | `http://<本机局域网 IP>:8801` |

Snap 会在开机时自动拉起 `ollama.listener`，**无需**再手写 `ollama serve`。

---

## 二、开机自检（复制执行）

```bash
# 1) 服务是否在跑
systemctl is-active snap.ollama.listener

# 2) 端口是否监听（应看到 *:8801 或 0.0.0.0:8801）
ss -tlnp | grep 8801

# 3) HTTP 探活
curl -fsS http://127.0.0.1:8801/

# 4) 模型是否在本地
OLLAMA_HOST=http://127.0.0.1:8801 ollama list
```

期望：`active`、`Ollama is running`、列表中含 **`minicpm-v`**。

---

## 三、常用运维命令

### 3.1 查看 / 修改监听地址（持久化，重启后仍生效）

```bash
sudo snap get ollama host          # 查看
sudo snap set ollama host=0.0.0.0:8801
sudo systemctl restart snap.ollama.listener
```

说明：Snap 包通过 **`snap set ollama host=...`** 注入 `OLLAMA_HOST`；不要依赖给 `snap.ollama.listener` 写 systemd `Environment=`（易被忽略或与 snap 配置不一致）。

### 3.2 启停与日志

```bash
sudo systemctl restart snap.ollama.listener
sudo systemctl status snap.ollama.listener --no-pager
journalctl -u snap.ollama.listener -n 80 --no-pager
```

### 3.3 拉取 / 更新模型（CLI 指向本机 8801）

```bash
OLLAMA_HOST=http://127.0.0.1:8801 ollama pull minicpm-v
OLLAMA_HOST=http://127.0.0.1:8801 ollama list
```

### 3.4 升级 Ollama（Snap）

```bash
sudo snap refresh ollama
sudo systemctl restart snap.ollama.listener
```

---

## 四、防火墙与安全组

- 本机若启用 **UFW**：`sudo ufw allow 8801/tcp && sudo ufw reload`
- 云主机还需在控制台 **安全组**放行 **TCP 8801** 入站。

---

## 五、Windows 客户端怎么填地址

将脚本或应用里的 Ollama 基址改为：

```text
http://<Ubuntu/WSL 所在机器的局域网 IP>:8801
```

同一套 HTTP API（如 `/api/generate`），仅端口从默认 `11434` 改为 **`8801`**。

在 WSL2 中获取可被 Windows 访问的 IP，可在 **PowerShell** 中查看 WSL 分布信息，或在 Ubuntu 内用 `hostname -I` / `ip addr` 对照宿主机网络文档。

---

## 六、GPU 说明（WSL2 + Snap）

在 **WSL2** 下使用 **Snap 版** Ollama 时，日志里可能出现 **`library=cpu`、`total_vram=0`**，即推理走 CPU。若必须用 **RTX 5060 Ti 做 GPU 推理**，建议改为：

- 官方安装脚本 / `.deb` + **systemd**（见 [deploy_ollama_ubuntu.md](deploy_ollama_ubuntu.md)），或  
- 带 NVIDIA Container Toolkit 的 **Docker** 方案（自行检索「Ollama Docker GPU」）。

迁移前可先 `sudo snap remove ollama`（会删除 Snap 内模型目录规划，注意备份 `/var/snap/ollama/common` 下数据）。

---

## 七、故障速查

| 现象 | 处理 |
|------|------|
| `inactive` 或端口无监听 | `sudo systemctl restart snap.ollama.listener`，再看 `journalctl` |
| `curl` 连接被拒绝 | 确认 `sudo snap get ollama host` 含 `8801`，且服务已重启 |
| 拉模型极慢 | 配置系统级 `HTTPS_PROXY`/`HTTP_PROXY`，或在网络空闲时段重试 |
| 升级后异常 | `sudo snap revert ollama`（若 snap 保留上一修订）或重装通道 |

---

## 八、与本仓库脚本的关系

- [deploy_ollama_cn.sh](deploy_ollama_cn.sh)：面向 **官方 install.sh + systemd `ollama.service`**；当前环境若以 **Snap** 为准，请以本文第三节为准配置 **`snap set ollama host`**，两者勿混用同一套 override。

---

**文档版本**：与当前 Snap + `8801` + `minicpm-v` 部署一致；变更安装方式时请同步更新本文。
