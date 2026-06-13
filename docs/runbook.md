# NekoCafé Runbook - 运维手册

## 服务概览

| 服务 | 端口 | 技术栈 | 健康检查端点 |
|------|------|--------|-------------|
| 预约服务 (reservation) | 8081 | Python/FastAPI | GET /health |
| 会员营销服务 (member) | 8082 | Node.js/Express | GET /health |
| PostgreSQL (预约) | 5432 | postgres:16-alpine | pg_isready |
| PostgreSQL (会员) | 5433 | postgres:16-alpine | pg_isready |
| Redis | 6379 | redis:7-alpine | redis-cli ping |
| RabbitMQ | 5672/15672 | rabbitmq:3.13-management | rabbitmq-diagnostics |

## 服务异常告警时

### 步骤1: 查看 Grafana Dashboard

1. 打开 Grafana（默认 http://localhost:3000，admin/admin）
2. 查看 NekoCafé Overview Dashboard
3. 关注以下面板：
   - QPS 趋势（是否有突增/突降）
   - P99 延迟（是否超过 1s 阈值线）
   - 错误率（5xx 率是否超过 1%）
   - 资源使用率（CPU/内存是否饱和）

### 步骤2: 在 Loki 检索最近 5 分钟的 ERROR 日志

```logcli
# 查询预约服务错误日志
logcli query '{service="reservation",level="ERROR"}' --limit=50 --since=5m

# 查询会员服务错误日志
logcli query '{service="member",level="ERROR"}' --limit=50 --since=5m

# 按关键词搜索
logcli query '{service=~"reservation|member"} |= "Exception"' --limit=50 --since=5m
```

### 步骤3: 在 Tempo 找出涉事 traceId

1. 从 Loki 日志中获取 `traceId` 字段
2. 在 Tempo UI 中搜索该 traceId
3. 查看完整调用链，定位耗时最长/出错的 Span
4. 根据 Span 的 service.name 和 operation.name 定位具体接口

### 步骤4: 确认影响范围

```bash
# 查看容器状态
docker compose ps

# 查看特定服务日志
docker compose logs reservation --tail=100 -f
docker compose logs member --tail=100 -f

# 查看资源使用
docker stats
```

## 常见故障与处置

### 预约服务无响应

| 症状 | 可能原因 | 处置 |
|------|---------|------|
| /health 返回超时 | 容器 OOM / CPU 饱和 | `docker compose restart reservation` |
| 409 冲突激增 | 乐观锁版本冲突 | 检查并发量，确认是否需要扩容 |
| 500 内部错误 | 代码异常 | 查看 Loki 日志，定位 traceId |

### 会员服务积分扣减失败

| 症状 | 可能原因 | 处置 |
|------|---------|------|
| 409 POINT_INSUFFICIENT | 积分余额不足 | 正常业务逻辑，无需处理 |
| 409 IDEMPOTENCY_CONFLICT | 重复幂等令牌 | 正常幂等保护，无需处理 |
| 500 内部错误 | 数据库连接异常 | 检查 PostgreSQL 健康状态 |

### RabbitMQ 消费延迟

```bash
# 查看 RabbitMQ 队列状态
curl -u nekocafe:nekocafe_dev http://localhost:15672/api/queues

# 查看消费者连接
curl -u nekocafe:nekocafe_dev http://localhost:15672/api/consumers
```

### PostgreSQL 连接异常

```bash
# 检查预约服务数据库
docker compose exec postgres-reservation pg_isready -U nekocafe

# 检查会员服务数据库
docker compose exec postgres-member pg_isready -U nekocafe

# 查看活跃连接
docker compose exec postgres-reservation psql -U nekocafe -d nekocafe_reserve -c "SELECT count(*) FROM pg_stat_activity;"
```

## 紧急联系人

| 角色 | 姓名 | 联系方式 |
|------|------|---------|
| 服务负责人 | — | — |
| 运维值班 | — | — |
| 架构师 | — | — |
