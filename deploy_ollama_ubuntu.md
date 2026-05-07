# Ollama 视觉模型部署文档
> 目标：在 Ubuntu 22.04 + RTX 5060 Ti 上部署 Ollama，对外暴露 8801 端口，供 Windows 客户端调用 minicpm-v 视觉模型（主选）。

---

## 环境信息

| 项目 | 值 |
|------|-----|
| 操作系统 | Ubuntu 22.04 LTS |
| GPU | NVIDIA RTX 5060 Ti 16GB（Blackwell GB206） |
| 对外端口 | 8801 |
| 服务地址 | `http://<ubuntu-ip>:8801` |

---

## 部署流程总览

```
Step 1: 安装 NVIDIA 驱动（570+，支持 Blackwell）
Step 2: 安装 CUDA Toolkit 12.8
Step 3: 安装 Ollama
Step 4: 配置 Ollama 监听 0.0.0.0:8801
Step 5: 配置 systemd 服务开机自启
Step 6: 开放防火墙端口 8801
Step 7: 拉取视觉模型（主选 minicpm-v）
Step 8: 验证部署
```

---

## Step 1: 安装 NVIDIA 驱动

RTX 5060 Ti（Blackwell 架构）需要驱动版本 **570 或更高**。

```bash
# 更新系统
sudo apt update && sudo apt upgrade -y

# 移除旧驱动（如有）
sudo apt purge nvidia* libnvidia* -y
sudo apt autoremove -y

# 添加 NVIDIA 官方 PPA
sudo add-apt-repository ppa:graphics-drivers/ppa -y
sudo apt update

# 安装推荐驱动（自动检测最新稳定版）
sudo ubuntu-drivers autoinstall

# 或指定安装 570 版本
# sudo apt install nvidia-driver-570 -y

# 重启系统
sudo reboot
```

重启后验证驱动：

```bash
nvidia-smi
```

期望输出包含：`Driver Version: 570.xx.xx` 以及 `CUDA Version: 12.8`，并能看到 `RTX 5060 Ti`。

**如果 `ubuntu-drivers` 未找到 570+ 驱动，改用手动安装：**

```bash
# 从 NVIDIA 官网下载 570 驱动
wget https://us.download.nvidia.com/XFree86/Linux-x86_64/570.86.15/NVIDIA-Linux-x86_64-570.86.15.run

# 停止图形服务
sudo systemctl stop gdm3 || sudo systemctl stop lightdm

# 安装
sudo bash NVIDIA-Linux-x86_64-570.86.15.run --no-questions --accept-license

sudo reboot
```

---

## Step 2: 安装 CUDA Toolkit 12.8

```bash
# 安装 CUDA keyring
wget https://developer.download.nvidia.com/compute/cuda/repos/ubuntu2204/x86_64/cuda-keyring_1.1-1_all.deb
sudo dpkg -i cuda-keyring_1.1-1_all.deb
sudo apt update

# 安装 CUDA 12.8
sudo apt install cuda-toolkit-12-8 -y

# 配置环境变量
echo 'export PATH=/usr/local/cuda-12.8/bin:$PATH' >> ~/.bashrc
echo 'export LD_LIBRARY_PATH=/usr/local/cuda-12.8/lib64:$LD_LIBRARY_PATH' >> ~/.bashrc
source ~/.bashrc

# 验证
nvcc --version
```

期望输出：`Cuda compilation tools, release 12.8`

---

## Step 3: 安装 Ollama

```bash
# 官方一键安装脚本
curl -fsSL https://ollama.com/install.sh | sh

# 验证安装
ollama --version
```

安装完成后 Ollama 会自动创建 systemd 服务，默认监听 `127.0.0.1:11434`。

---

## Step 4: 配置 Ollama 监听 0.0.0.0:8801

修改 systemd 服务配置，让 Ollama 对外暴露 8801 端口：

```bash
# 创建 systemd override 目录
sudo mkdir -p /etc/systemd/system/ollama.service.d

# 写入环境变量配置
sudo tee /etc/systemd/system/ollama.service.d/override.conf > /dev/null << 'EOF'
[Service]
Environment="OLLAMA_HOST=0.0.0.0:8801"
EOF

# 重新加载 systemd 并重启 Ollama
sudo systemctl daemon-reload
sudo systemctl restart ollama

# 验证 Ollama 正在监听 8801
sudo ss -tlnp | grep 8801
```

期望输出包含：`0.0.0.0:8801`

---

## Step 5: 设置 Ollama 开机自启

```bash
sudo systemctl enable ollama
sudo systemctl status ollama
```

期望状态：`active (running)`

---

## Step 6: 开放防火墙端口 8801

```bash
# 使用 ufw（Ubuntu 默认防火墙）
sudo ufw allow 8801/tcp
sudo ufw reload

# 查看规则确认
sudo ufw status | grep 8801
```

如果服务器在云平台（阿里云/腾讯云/AWS 等），还需要在云控制台的**安全组**中放行 TCP 8801 入站规则。

---

## Step 7: 拉取视觉模型（主选 minicpm-v）

针对 RTX 5060 Ti 16GB，推荐模型及显存占用如下：

| 优先级 | 模型 | 大小 | 显存 | 特点 |
|--------|------|------|------|------|
| **主选** | `minicpm-v` | ~6GB | ~6GB | 中文理解强，UI 坐标识别准确 |
| 次选 | `llava:13b` | ~8GB | ~10GB | 精度最高，显存稍紧 |
| 备用 | `llava` (7b) | ~4.7GB | ~5GB | 通用，速度快 |
| 轻量 | `moondream` | ~1.8GB | ~2GB | 最快，精度一般 |

```bash
# 主选：拉取 minicpm-v（中文 UI 识别最佳）
ollama pull minicpm-v

# 验证模型已下载
ollama list
```

期望输出包含 `minicpm-v` 模型及其大小。

**如需备用模型：**
```bash
ollama pull llava:13b   # 精度更高，占用 ~10GB 显存
ollama pull llava       # 通用备用，占用 ~5GB 显存
ollama pull moondream   # 最轻量，占用 ~2GB 显存
```

---

## Step 8: 验证部署

### 8.1 本机 API 连通性测试

```bash
# 测试 Ollama 根接口
curl http://localhost:8801

# 期望返回: Ollama is running
```

### 8.2 本机视觉能力测试

```bash
# 下载一张测试图片
curl -o /tmp/test.png https://upload.wikimedia.org/wikipedia/commons/thumb/4/47/PNG_transparency_demonstration_1.png/280px-PNG_transparency_demonstration_1.png

# 将图片转为 base64 并发送给 minicpm-v
IMAGE_B64=$(base64 -w 0 /tmp/test.png)

curl http://localhost:8801/api/generate \
  -H "Content-Type: application/json" \
  -d "{
    \"model\": \"minicpm-v\",
    \"prompt\": \"这张图片里有什么？用中文回答。\",
    \"images\": [\"$IMAGE_B64\"],
    \"stream\": false
  }"
```

期望返回 JSON，其中 `response` 字段包含对图片的中文描述。

### 8.3 GPU 使用确认

```bash
# 另开一个终端，在 minicpm-v 推理时执行
watch -n 1 nvidia-smi
```

期望看到 GPU 利用率 > 0%，显存占用约 6GB。

### 8.4 从 Windows 机器远程测试

在 Windows PowerShell 中执行（将 `UBUNTU_IP` 替换为实际 IP）：

```powershell
$UBUNTU_IP = "192.168.x.x"   # 替换为实际 IP
Invoke-RestMethod -Uri "http://${UBUNTU_IP}:8801" -Method Get
# 期望返回: Ollama is running
```

---

## 常见问题排查

### 问题 1: `nvidia-smi` 显示驱动未找到

```bash
# 检查内核模块
lsmod | grep nvidia

# 手动加载
sudo modprobe nvidia

# 查看错误日志
sudo dmesg | grep -i nvidia | tail -20
```

### 问题 2: Ollama 未使用 GPU（全部走 CPU）

```bash
# 查看 Ollama 日志
sudo journalctl -u ollama -f

# 确认 CUDA 库可被 Ollama 找到
ls /usr/local/cuda/lib64/libcudart.so*

# 确认 LD_LIBRARY_PATH（在 Ollama 服务环境中）
sudo systemctl show ollama | grep Environment
```

如果 Ollama 找不到 CUDA，在 override.conf 中追加：

```bash
sudo tee -a /etc/systemd/system/ollama.service.d/override.conf > /dev/null << 'EOF'
Environment="LD_LIBRARY_PATH=/usr/local/cuda/lib64"
Environment="PATH=/usr/local/cuda/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
EOF
sudo systemctl daemon-reload && sudo systemctl restart ollama
```

### 问题 3: 端口 8801 无法从外部访问

```bash
# 检查监听状态
sudo ss -tlnp | grep 8801

# 检查 ufw 规则
sudo ufw status verbose

# 临时关闭 ufw 测试（仅测试用，完成后重新开启）
sudo ufw disable
curl http://localhost:8801
sudo ufw enable
```

### 问题 4: RTX 5060 Ti 不被识别（Blackwell 兼容性）

RTX 5060 Ti 为 2025 年新卡，如 Ollama 版本过旧（< 0.5.0）可能不支持：

```bash
# 检查 Ollama 版本
ollama --version

# 更新到最新版
curl -fsSL https://ollama.com/install.sh | sh

# 查看 llama.cpp 后端日志确认 GPU 被识别
sudo journalctl -u ollama --since "1 minute ago" | grep -i "cuda\|gpu\|device"
```

---

## 最终状态检查清单

部署完成后，以下命令均应返回正常结果：

```bash
# 1. 驱动版本 >= 570
nvidia-smi | grep "Driver Version"

# 2. Ollama 服务运行中
systemctl is-active ollama

# 3. 监听 8801 端口
ss -tlnp | grep 8801

# 4. minicpm-v 模型已就绪
ollama list | grep minicpm-v

# 5. API 响应正常
curl -s http://localhost:8801 | grep "Ollama"
```

全部通过后，在 Windows 端修改调用地址：

```bash
py D:\temp\calc_vision.py --backend ollama --model minicpm-v
```

并在 [calc_vision.py](calc_vision.py) 中将 OllamaBackend 的请求地址从 `localhost:11434` 改为 `<ubuntu-ip>:8801`。

---

## Windows 客户端适配

部署成功后，需修改 Windows 端脚本中 Ollama 的请求地址和模型名：

文件：`D:\temp\calc_vision.py`，找到 `OllamaBackend` 类中的地址：

```python
# 修改前（本地 llava）
r = requests.get("http://localhost:11434/api/tags", timeout=3)
# ...
response = self.requests.post("http://localhost:11434/api/generate", ...)

# 修改后（远程 Ubuntu + minicpm-v）
OLLAMA_BASE = "http://192.168.x.x:8801"   # 替换为实际 IP
r = requests.get(f"{OLLAMA_BASE}/api/tags", timeout=3)
# ...
response = self.requests.post(f"{OLLAMA_BASE}/api/generate", ...)
```

运行命令：
```bash
py D:\temp\calc_vision.py --backend ollama --model minicpm-v
```
