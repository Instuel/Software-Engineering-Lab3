#!/bin/bash
# ============================================================
# NekoCafé 一键回滚脚本
# 用法: ./rollback.sh [环境] [版本号]
# 示例:
#   ./rollback.sh prod              # 回滚生产环境到上一版本
#   ./rollback.sh prod 3            # 回滚生产环境到指定 Helm revision
#   ./rollback.sh staging           # 回滚预发环境到上一版本
# ============================================================

set -euo pipefail

# ── 颜色输出 ──────────────────────────────────────────────
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

# ── 参数校验 ──────────────────────────────────────────────
ENV="${1:-}"
REVISION="${2:-}"

if [[ -z "$ENV" ]]; then
    echo -e "${RED}错误: 请指定环境${NC}"
    echo "用法: $0 <dev|staging|prod> [revision]"
    exit 1
fi

if [[ ! "$ENV" =~ ^(dev|staging|prod)$ ]]; then
    echo -e "${RED}错误: 环境必须是 dev/staging/prod${NC}"
    exit 1
fi

RELEASE_NAME="nekocafe-${ENV}"
NAMESPACE="${ENV}"

echo -e "${YELLOW}═══════════════════════════════════════════${NC}"
echo -e "${YELLOW}  NekoCafé 一键回滚 - 环境: ${ENV}${NC}"
echo -e "${YELLOW}═══════════════════════════════════════════${NC}"

# ── 显示当前部署历史 ──────────────────────────────────────
echo ""
echo -e "${GREEN}[1/4] 当前部署历史:${NC}"
helm history "$RELEASE_NAME" -n "$NAMESPACE" --max 10

# ── 确定回滚版本 ──────────────────────────────────────────
if [[ -z "$REVISION" ]]; then
    # 自动获取上一版本
    CURRENT_REVISION=$(helm history "$RELEASE_NAME" -n "$NAMESPACE" -o json | jq -r '.[-1].revision')
    ROLLBACK_REVISION=$((CURRENT_REVISION - 1))
    echo ""
    echo -e "${YELLOW}当前版本: ${CURRENT_REVISION}${NC}"
    echo -e "${YELLOW}将回滚到: ${ROLLBACK_REVISION}${NC}"
else
    ROLLBACK_REVISION="$REVISION"
    echo ""
    echo -e "${YELLOW}将回滚到指定版本: ${ROLLBACK_REVISION}${NC}"
fi

# ── 确认回滚 ──────────────────────────────────────────────
read -p "确认回滚? (yes/no): " CONFIRM
if [[ "$CONFIRM" != "yes" ]]; then
    echo "回滚已取消"
    exit 0
fi

# ── 执行回滚 ──────────────────────────────────────────────
echo ""
echo -e "${GREEN}[2/4] 执行回滚...${NC}"
helm rollback "$RELEASE_NAME" "$ROLLBACK_REVISION" -n "$NAMESPACE"
echo -e "${GREEN}回滚命令已执行${NC}"

# ── 等待回滚完成 ──────────────────────────────────────────
echo ""
echo -e "${GREEN}[3/4] 等待回滚完成...${NC}"
kubectl rollout status deployment -n "$NAMESPACE" -l app=nekocafe-reservation --timeout=180s
kubectl rollout status deployment -n "$NAMESPACE" -l app=nekocafe-member --timeout=180s

# ── 验证回滚结果 ──────────────────────────────────────────
echo ""
echo -e "${GREEN}[4/4] 验证回滚结果:${NC}"
echo ""
echo "Pod 状态:"
kubectl get pods -n "$NAMESPACE" -l app=nekocafe
echo ""
echo "Deployment 状态:"
kubectl get deployments -n "$NAMESPACE"
echo ""
echo "HPA 状态:"
kubectl get hpa -n "$NAMESPACE" 2>/dev/null || echo "无 HPA 配置"

echo ""
echo -e "${GREEN}═══════════════════════════════════════════${NC}"
echo -e "${GREEN}  回滚完成!${NC}"
echo -e "${GREEN}═══════════════════════════════════════════${NC}"
