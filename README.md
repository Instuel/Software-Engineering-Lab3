# NekoCafé - 猫咪主题餐饮预约平台

NekoCafé 是一个猫咪主题餐饮预约平台的 PoC（概念验证）项目，包含预约服务（Reservation Service）和会员营销服务（Member Marketing Service）两个核心微服务。

## 前置依赖

| 依赖 | 最低版本 | 说明 |
|------|---------|------|
| Docker | 24+ | 容器运行时 |
| Docker Compose | v2+ | 容器编排 |
| Make | GNU Make | 命令封装（可选） |

> 如不安装 Make，可直接使用下方对应的 docker compose 命令。

## 一键启动

```bash
# 方式1: 使用 Make
make up

# 方式2: 直接使用 Docker Compose
docker compose up -d --build
```

首次启动约需 2-3 分钟（拉取镜像 + 构建），后续启动约 30 秒。

## 验证步骤

启动完成后，执行以下命令验证各服务正常运行：

```bash
# 预约服务健康检查
curl http://localhost:8081/health
# 预期返回: {"status":"UP","service":"reservation"}

# 会员服务健康检查
curl http://localhost:8082/health
# 预期返回: {"status":"UP","service":"member"}

# 查询桌位可用性
curl "http://localhost:8081/v1/table-slots/availability?storeId=store-001&date=2026-06-15&timeSlot=10:00-12:00"

# 查询种子会员
curl http://localhost:8082/v1/members/member-seed-001

# 创建预约
curl -X POST http://localhost:8081/v1/reservations \
  -H "Content-Type: application/json" \
  -d '{
    "storeId": "store-001",
    "tableSlotId": "slot-001",
    "date": "2026-06-15",
    "timeSlot": "10:00-12:00",
    "guestCount": 2,
    "idempotencyToken": "idem-test-001",
    "version": 1
  }'

# 积分发放
curl -X POST http://localhost:8082/v1/members/member-seed-001/points/award \
  -H "Content-Type: application/json" \
  -d '{
    "amount": 100,
    "reason": "消费赠送",
    "idempotencyToken": "idem-award-001"
  }'
```

## 管理界面

| 服务 | 地址 | 说明 |
|------|------|------|
| RabbitMQ Management | http://localhost:15672 | 默认账号 nekocafe / nekocafe_dev |
| 预约服务 API | http://localhost:8081 | FastAPI 自动文档: /docs |
| 会员服务 API | http://localhost:8082 | Express REST API |

## 运行测试

```bash
# 运行所有测试
make test

# 单独运行预约服务测试
make test-reservation

# 单独运行会员服务测试
make test-member
```

## 停止 / 清理

```bash
# 停止容器（保留数据）
make down
# 或
docker compose down

# 完全清理（删除数据卷）
make clean
# 或
docker compose down -v
```

## 回滚

```bash
# 回滚预约服务到上一版本
helm rollback nekocafe-reservation -n prod

# 回滚会员服务到上一版本
helm rollback nekocafe-member -n prod
```

详细回滚步骤请参考 [docs/rollback.md](docs/rollback.md)。

## 项目结构

```
nekocafe/
├── README.md                 # 本文件
├── docker-compose.yml        # 本地一键起栈
├── Makefile                  # 常用命令封装
├── .editorconfig             # 编辑器统一配置
├── .pre-commit-config.yaml   # pre-commit 钩子
├── services/
│   ├── reservation/          # 预约服务 (Python/FastAPI, BC-2)
│   │   ├── src/              # 源码
│   │   ├── tests/            # 测试
│   │   ├── Dockerfile        # 多阶段构建
│   │   └── requirements.txt  # Python 依赖
│   └── member/               # 会员营销服务 (Node.js/Express, BC-7)
│       ├── src/              # 源码
│       ├── tests/            # 测试
│       ├── Dockerfile        # 多阶段构建
│       └── package.json      # Node.js 依赖
├── infra/
│   ├── helm/                 # Helm Chart
│   ├── k8s-manifests/        # K8s 原生清单
│   └── observability/        # 可观测性配置
├── .github/workflows/
│   ├── ci.yml                # CI 流水线
│   └── cd.yml                # CD 流水线
└── docs/
    ├── runbook.md            # 运维手册
    └── rollback.md           # 回滚手册
```

## Monorepo 取舍说明

本项目采用 **Monorepo** 结构，将两个 PoC 服务放在同一仓库中，理由如下：

1. **跨服务变更原子性**：API 契约变更可在一个 PR 中同时修改两个服务，避免跨仓库同步问题。
2. **CI/CD 流水线统一管理**：一套 GitHub Actions Workflow 管理所有服务，降低维护成本。
3. **共享基础设施配置**：Helm Chart、K8s manifests、可观测性配置集中管理。
4. **团队规模小**：2 人 PoC 阶段，Monorepo 的合并冲突风险极低。

当服务数量超过 5 个或团队规模超过 15 人时，建议迁移至 Polyrepo + 共享库模式。
