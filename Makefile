.PHONY: up down test test-reservation test-member lint build clean logs ps

# ── 一键启动 / 停止 ──────────────────────────────────────
up:           ## 一键启动完整栈（构建 + 后台运行）
	docker compose up -d --build

down:         ## 停止并删除容器（保留数据卷）
	docker compose down

clean:        ## 停止并删除容器 + 数据卷（完全清理）
	docker compose down -v

# ── 测试 ──────────────────────────────────────────────────
test:         ## 运行所有服务单元测试
	$(MAKE) test-reservation
	$(MAKE) test-member

test-reservation: ## 预约服务单元测试
	cd services/reservation && pip install -q -r requirements-dev.txt && python -m pytest tests/ -v

test-member:  ## 会员服务单元测试
	cd services/member && npm install && npx jest --coverage --forceExit

# ── 代码检查 ──────────────────────────────────────────────
lint:         ## 运行 Lint 检查
	$(MAKE) lint-reservation
	$(MAKE) lint-member

lint-reservation:
	cd services/reservation && python -m flake8 src/ tests/ --max-line-length=120 || true

lint-member:
	cd services/member && npx eslint src/ tests/ || true

# ── 构建 ──────────────────────────────────────────────────
build:        ## 构建所有镜像
	docker compose build

# ── 运维 ──────────────────────────────────────────────────
logs:         ## 查看所有服务日志
	docker compose logs -f

ps:           ## 查看运行状态
	docker compose ps

# ── 帮助 ──────────────────────────────────────────────────
help:         ## 显示帮助信息
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'
