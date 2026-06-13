# NekoCafé Rollback - 回滚手册

## 一键回滚命令

### K8s 环境（Helm）

```bash
# 查看当前部署历史
helm history nekocafe-reservation -n prod
helm history nekocafe-member -n prod

# 回滚预约服务到上一版本
helm rollback nekocafe-reservation -n prod

# 回滚会员服务到上一版本
helm rollback nekocafe-member -n prod

# 回滚到指定版本（如 REVISION=2）
helm rollback nekocafe-reservation 2 -n prod
```

### Docker Compose 环境（本地开发）

```bash
# 回滚到上一镜像版本
docker compose down
# 修改镜像 tag 后重新启动
docker compose up -d
```

## 自动回滚触发条件

以下条件任一满足，CD 流水线自动执行回滚：

| 指标 | 阈值 | 观测窗口 | 动作 |
|------|------|---------|------|
| HTTP P95 响应时延 | > 800ms | 3 min | 自动回滚 |
| HTTP 5xx 错误率 | > 1% | 2 min | 自动回滚 |
| Pod 重启次数 | > 3 次 / 10 min | 10 min | 自动回滚 |

## 手动回滚步骤

### 步骤1: 确认回滚必要性

1. 在 Grafana Dashboard 确认异常指标
2. 在 Loki 检索错误日志
3. 在 Tempo 定位 traceId
4. 评估是否需要立即回滚（P0 故障 → 立即回滚）

### 步骤2: 执行回滚

```bash
# 1. 回滚预约服务
helm rollback nekocafe-reservation -n prod

# 2. 回滚会员服务（如需要）
helm rollback nekocafe-member -n prod

# 3. 验证回滚结果
kubectl get pods -n prod
kubectl get services -n prod
```

### 步骤3: 验证回滚成功

```bash
# 健康检查
curl https://api.nekocafe.com/v1/reservations/health
curl https://api.nekocafe.com/v1/members/health

# 确认版本号
helm list -n prod
```

### 步骤4: 通知与记录

1. 在 Slack #nekocafe-ops 频道发送回滚通知
2. 记录 DORA MTTR 计时（从告警触发到回滚完成的时间）
3. 48 小时内完成故障复盘，更新 ADR

## 金丝雀发布回滚

金丝雀发布期间，如观测窗口内指标异常：

```bash
# 删除金丝雀 Deployment，流量自动回到稳定版本
kubectl delete deployment nekocafe-reservation-canary -n prod

# 或通过 Helm values 关闭金丝雀
helm upgrade nekocafe-reservation ./infra/helm \
  --set canary.enabled=false \
  -n prod
```

## 数据库回滚注意事项

- **禁止删除已产生的业务数据**
- 回滚仅切换读写路径，不修改数据
- 如涉及 Schema 变更，使用 Expand/Contract 模式
- 回滚后 24 小时内完成全量数据对账
