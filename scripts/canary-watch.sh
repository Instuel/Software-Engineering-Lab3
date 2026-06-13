#!/bin/bash
# ============================================================
# NekoCafé 金丝雀指标观测脚本
# 在金丝雀发布期间持续观测 P95 延迟和错误率
# 触发条件: P95 延迟 > 500ms 或 错误率 > 1%
# ============================================================

set -euo pipefail

# ── 配置 ──────────────────────────────────────────────────
NAMESPACE="${1:-prod}"
PROMETHEUS_URL="${PROMETHEUS_URL:-http://prometheus-server.monitoring:9090}"
P95_THRESHOLD_MS=500        # P95 延迟阈值 (ms)
ERROR_RATE_THRESHOLD=0.01   # 错误率阈值 (1%)
CHECK_INTERVAL=30           # 检查间隔 (秒)
MAX_CHECKS=60               # 最大检查次数 (30分钟)

# ── 颜色输出 ──────────────────────────────────────────────
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

echo -e "${YELLOW}═══════════════════════════════════════════${NC}"
echo -e "${YELLOW}  NekoCafé 金丝雀指标观测${NC}"
echo -e "${YELLOW}  环境: ${NAMESPACE}${NC}"
echo -e "${YELLOW}  P95 阈值: ${P95_THRESHOLD_MS}ms${NC}"
echo -e "${YELLOW}  错误率阈值: $(echo "$ERROR_RATE_THRESHOLD * 100" | bc)%${NC}"
echo -e "${YELLOW}═══════════════════════════════════════════${NC}"

check_count=0
fail_count=0

while [ $check_count -lt $MAX_CHECKS ]; do
    check_count=$((check_count + 1))
    echo ""
    echo -e "${GREEN}[检查 ${check_count}/${MAX_CHECKS}] $(date '+%H:%M:%S')${NC}"

    # ── 查询 P95 延迟 ────────────────────────────────────
    P95_QUERY='histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket{namespace="'${NAMESPACE}'",job=~"nekocafe-.+"}[1m])) by (le, job))'
    P95_RESPONSE=$(curl -sf "${PROMETHEUS_URL}/api/v1/query?query=$(python3 -c "import urllib.parse; print(urllib.parse.quote('''${P95_QUERY}'''))")" 2>/dev/null || echo '{"data":{"result":[]}}')

    P95_VALUE=$(echo "$P95_RESPONSE" | jq -r '.data.result[0].value[1] // "N/A"')

    if [[ "$P95_VALUE" != "N/A" ]]; then
        P95_MS=$(echo "$P95_VALUE * 1000" | bc -l | cut -c1-7)
        if (( $(echo "$P95_VALUE > $P95_THRESHOLD_MS / 1000" | bc -l) )); then
            echo -e "  P95 延迟: ${RED}${P95_MS}ms (超过阈值!)${NC}"
            fail_count=$((fail_count + 1))
        else
            echo -e "  P95 延迟: ${GREEN}${P95_MS}ms${NC}"
        fi
    else
        echo -e "  P95 延迟: ${YELLOW}N/A (无数据)${NC}"
    fi

    # ── 查询错误率 ────────────────────────────────────────
    ERROR_QUERY='sum(rate(http_requests_total{namespace="'${NAMESPACE}'",code=~"5.."}[1m])) / sum(rate(http_requests_total{namespace="'${NAMESPACE}'"}[1m]))'
    ERROR_RESPONSE=$(curl -sf "${PROMETHEUS_URL}/api/v1/query?query=$(python3 -c "import urllib.parse; print(urllib.parse.quote('''${ERROR_QUERY}'''))")" 2>/dev/null || echo '{"data":{"result":[]}}')

    ERROR_VALUE=$(echo "$ERROR_RESPONSE" | jq -r '.data.result[0].value[1] // "N/A"')

    if [[ "$ERROR_VALUE" != "N/A" ]]; then
        ERROR_PCT=$(echo "$ERROR_VALUE * 100" | bc -l | cut -c1-5)
        if (( $(echo "$ERROR_VALUE > $ERROR_RATE_THRESHOLD" | bc -l) )); then
            echo -e "  错误率:   ${RED}${ERROR_PCT}% (超过阈值!)${NC}"
            fail_count=$((fail_count + 1))
        else
            echo -e "  错误率:   ${GREEN}${ERROR_PCT}%${NC}"
        fi
    else
        echo -e "  错误率:   ${YELLOW}N/A (无数据)${NC}"
    fi

    # ── 连续失败判定 ──────────────────────────────────────
    if [ $fail_count -ge 3 ]; then
        echo ""
        echo -e "${RED}═══════════════════════════════════════════${NC}"
        echo -e "${RED}  告警: 连续 ${fail_count} 次指标超阈值!${NC}"
        echo -e "${RED}  建议立即执行回滚!${NC}"
        echo -e "${RED}═══════════════════════════════════════════${NC}"
        exit 1
    fi

    sleep $CHECK_INTERVAL
done

echo ""
echo -e "${GREEN}═══════════════════════════════════════════${NC}"
echo -e "${GREEN}  观测完成: 指标正常，金丝雀发布可以继续${NC}"
echo -e "${GREEN}═══════════════════════════════════════════${NC}"
