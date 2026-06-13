# ══════════════════════════════════════════════════════════
# NekoCafé Reservation Service - 多阶段构建
# 目标: 最终镜像 ≤ 200MB, 非 root 用户, 无编译工具残留
# ══════════════════════════════════════════════════════════

# ── 阶段1: 构建依赖 ──────────────────────────────────────
FROM python:3.12-slim AS builder

WORKDIR /app

# 仅复制依赖声明，利用 Docker 缓存层
COPY requirements.txt .

# 将依赖安装到独立前缀目录，便于阶段2精确复制
RUN pip install --no-cache-dir --upgrade "pip<26" && \
    pip install --no-cache-dir --prefix=/install "setuptools<81" && \
    pip install --no-cache-dir --prefix=/install -r requirements.txt

# ── 阶段2: 运行时 ────────────────────────────────────────
FROM python:3.12-slim

# 元数据
LABEL maintainer="nekocafe-team"
LABEL service="reservation"
LABEL version="0.1.0"

# 安全: 创建非 root 用户和组
RUN groupadd -r appuser && \
    useradd -r -g appuser -d /app -s /sbin/nologin -c "Application User" appuser

WORKDIR /app

# 仅复制阶段1安装好的依赖（不含 pip、setuptools 等构建工具）
COPY --from=builder /install /usr/local
RUN pip install --no-cache-dir "setuptools<81"

# 复制应用代码
COPY . .

# 创建非 root 用户可写的日志目录
RUN mkdir -p /app/logs && chown -R appuser:appuser /app

# 切换到非 root 用户
USER appuser

EXPOSE 8080

# 健康检查: 确认 HTTP 服务可用
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8080/health')"]

CMD ["python", "-m", "uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8080"]
