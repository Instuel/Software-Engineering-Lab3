/**
 * NekoCafé Member Marketing Service - 会员营销服务入口（Express）
 * BC-7: 管理会员积分/等级/权益（RFM画像），负责活动创建与定向投放
 */

const express = require('express');
const { v4: uuidv4 } = require('uuid');
const { metrics } = require('@opentelemetry/api');

const app = express();
app.use(express.json());

// ── OpenTelemetry Meter ──────────────────────────────────
const meter = metrics.getMeter('nekocafe-member', '0.1.0');

// RED 指标
const requestCounter = meter.createCounter('http_server_request_duration_seconds_count', {
  description: 'HTTP 请求计数',
  unit: '1',
});
const requestDuration = meter.createHistogram('http_server_request_duration_seconds', {
  description: 'HTTP 请求延迟分布',
  unit: 's',
});
// 业务指标
const pointsAwardedCounter = meter.createCounter('member_points_awarded_total', {
  description: '积分发放总数',
  unit: '1',
});
const pointsDeductedCounter = meter.createCounter('member_points_deducted_total', {
  description: '积分扣减总数',
  unit: '1',
});
const campaignRedemptionCounter = meter.createCounter('member_campaign_redemption_total', {
  description: '活动兑换总数',
  unit: '1',
});

// ── 结构化日志 ──────────────────────────────────────────
const log = (level, message, extra = {}) => {
  console.log(JSON.stringify({
    timestamp: new Date().toISOString(),
    level,
    service: 'member',
    message,
    ...extra,
  }));
};

// ── 数据模型 ────────────────────────────────────────────
const MemberLevel = {
  BRONZE: 'BRONZE',
  SILVER: 'SILVER',
  GOLD: 'GOLD',
  PLATINUM: 'PLATINUM',
  DIAMOND: 'DIAMOND',
};

const PointTransactionType = {
  PURCHASE_AWARD: 'PURCHASE_AWARD',
  CAMPAIGN_AWARD: 'CAMPAIGN_AWARD',
  MANUAL_AWARD: 'MANUAL_AWARD',
  REDEMPTION_DEDUCT: 'REDEMPTION_DEDUCT',
  EXPIRATION_DEDUCT: 'EXPIRATION_DEDUCT',
  REFUND_REVERSE: 'REFUND_REVERSE',
};

const CampaignStatus = {
  DRAFT: 'DRAFT',
  ACTIVE: 'ACTIVE',
  PAUSED: 'PAUSED',
  COMPLETED: 'COMPLETED',
  CANCELLED: 'CANCELLED',
};

// ── 内存存储（PoC 阶段） ────────────────────────────────
const members = new Map();
const pointTransactions = new Map();
const campaigns = new Map();
const idempotencyTokens = new Set();

const nowISO = () => new Date().toISOString();

// ── 辅助函数 ────────────────────────────────────────────
function getMemberLevel(totalPoints) {
  if (totalPoints >= 20000) return MemberLevel.DIAMOND;
  if (totalPoints >= 5000) return MemberLevel.PLATINUM;
  if (totalPoints >= 1000) return MemberLevel.GOLD;
  if (totalPoints >= 1000) return MemberLevel.SILVER;
  return MemberLevel.BRONZE;
}

function maskPhone(phone) {
  if (!phone || phone.length < 7) return phone;
  return phone.slice(0, 3) + '****' + phone.slice(-4);
}

// ── 健康检查 ────────────────────────────────────────────
app.get('/health', (_req, res) => {
  res.json({ status: 'UP', service: 'member' });
});

app.get('/actuator/health', (_req, res) => {
  res.json({ status: 'UP' });
});

// ── 会员档案 ────────────────────────────────────────────
app.get('/v1/members/:memberId', (req, res) => {
  const member = members.get(req.params.memberId);
  if (!member) {
    return res.status(404).json({
      code: 'MEMBER_NOT_FOUND',
      message: '会员不存在',
      traceId: uuidv4(),
      timestamp: nowISO(),
    });
  }
  res.json({
    ...member,
    phone: maskPhone(member.phone),
  });
});

app.patch('/v1/members/:memberId', (req, res) => {
  const member = members.get(req.params.memberId);
  if (!member) {
    return res.status(404).json({
      code: 'MEMBER_NOT_FOUND',
      message: '会员不存在',
      traceId: uuidv4(),
      timestamp: nowISO(),
    });
  }
  if (req.body.nickname) member.nickname = req.body.nickname;
  if (req.body.avatarUrl) member.avatarUrl = req.body.avatarUrl;
  member.updatedAt = nowISO();
  log('INFO', `Member updated: id=${member.memberId}`);
  res.json({ ...member, phone: maskPhone(member.phone) });
});

// ── 积分查询 ────────────────────────────────────────────
app.get('/v1/members/:memberId/points', (req, res) => {
  const member = members.get(req.params.memberId);
  if (!member) {
    return res.status(404).json({
      code: 'MEMBER_NOT_FOUND',
      message: '会员不存在',
      traceId: uuidv4(),
      timestamp: nowISO(),
    });
  }

  const page = parseInt(req.query.page) || 1;
  const size = parseInt(req.query.size) || 20;
  const type = req.query.type;

  let txns = Array.from(pointTransactions.values())
    .filter(t => t.memberId === req.params.memberId);
  if (type) {
    txns = txns.filter(t => t.type === type);
  }

  const total = txns.length;
  const start = (page - 1) * size;
  const pageItems = txns.slice(start, start + size);

  res.json({
    content: pageItems,
    balance: member.currentPoints,
    meta: {
      page,
      size,
      totalElements: total,
      totalPages: Math.max(1, Math.ceil(total / size)),
    },
  });
});

// ── 积分扣减 ────────────────────────────────────────────
app.post('/v1/members/:memberId/points/deduct', (req, res) => {
  const member = members.get(req.params.memberId);
  if (!member) {
    return res.status(404).json({
      code: 'MEMBER_NOT_FOUND',
      message: '会员不存在',
      traceId: uuidv4(),
      timestamp: nowISO(),
    });
  }

  const { amount, reason, idempotencyToken, sourceType, sourceId } = req.body;

  // 幂等性校验
  if (idempotencyTokens.has(idempotencyToken)) {
    return res.status(409).json({
      code: 'IDEMPOTENCY_CONFLICT',
      message: '重复的幂等令牌',
      traceId: uuidv4(),
      timestamp: nowISO(),
    });
  }
  idempotencyTokens.add(idempotencyToken);

  // 余额校验
  if (member.currentPoints < amount) {
    return res.status(409).json({
      code: 'POINT_INSUFFICIENT',
      message: '积分余额不足',
      traceId: uuidv4(),
      timestamp: nowISO(),
    });
  }

  // ACID 事务扣减
  member.currentPoints -= amount;
  const txn = {
    transactionId: uuidv4(),
    memberId: member.memberId,
    type: PointTransactionType.REDEMPTION_DEDUCT,
    amount: -amount,
    balanceAfter: member.currentPoints,
    sourceType: sourceType || 'REDEMPTION',
    sourceId: sourceId || null,
    idempotencyToken,
    createdAt: nowISO(),
  };
  pointTransactions.set(txn.transactionId, txn);
  member.updatedAt = nowISO();

  // 业务指标：积分扣减
  pointsDeductedCounter.add(1, { member_level: member.level, source_type: sourceType || 'REDEMPTION' });

  log('INFO', `Points deducted: memberId=${member.memberId}, amount=${amount}, balance=${member.currentPoints}`);
  res.json(txn);
});

// ── 积分发放 ────────────────────────────────────────────
app.post('/v1/members/:memberId/points/award', (req, res) => {
  const member = members.get(req.params.memberId);
  if (!member) {
    return res.status(404).json({
      code: 'MEMBER_NOT_FOUND',
      message: '会员不存在',
      traceId: uuidv4(),
      timestamp: nowISO(),
    });
  }

  const { amount, reason, idempotencyToken, sourceType, sourceId } = req.body;

  // 幂等性校验
  if (idempotencyTokens.has(idempotencyToken)) {
    return res.status(409).json({
      code: 'IDEMPOTENCY_CONFLICT',
      message: '重复的幂等令牌',
      traceId: uuidv4(),
      timestamp: nowISO(),
    });
  }
  idempotencyTokens.add(idempotencyToken);

  member.currentPoints += amount;
  member.totalPoints += amount;
  member.level = getMemberLevel(member.totalPoints);

  const txn = {
    transactionId: uuidv4(),
    memberId: member.memberId,
    type: PointTransactionType.PURCHASE_AWARD,
    amount,
    balanceAfter: member.currentPoints,
    sourceType: sourceType || 'ORDER',
    sourceId: sourceId || null,
    idempotencyToken,
    createdAt: nowISO(),
  };
  pointTransactions.set(txn.transactionId, txn);
  member.updatedAt = nowISO();

  // 业务指标：积分发放
  pointsAwardedCounter.add(1, { member_level: member.level, source_type: sourceType || 'ORDER' });

  log('INFO', `Points awarded: memberId=${member.memberId}, amount=${amount}, balance=${member.currentPoints}`);
  res.json(txn);
});

// ── 营销活动 ────────────────────────────────────────────
app.get('/v1/campaigns', (req, res) => {
  const page = parseInt(req.query.page) || 1;
  const size = parseInt(req.query.size) || 20;
  const status = req.query.status;

  let items = Array.from(campaigns.values());
  if (status) items = items.filter(c => c.status === status);

  const total = items.length;
  const start = (page - 1) * size;
  const pageItems = items.slice(start, start + size);

  res.json({
    content: pageItems,
    meta: {
      page,
      size,
      totalElements: total,
      totalPages: Math.max(1, Math.ceil(total / size)),
    },
  });
});

app.post('/v1/campaigns', (req, res) => {
  const {
    name, description, type, startDate, endDate,
    rules, storeIds, targetLevel,
  } = req.body;

  const campaign = {
    campaignId: uuidv4(),
    name,
    description: description || '',
    type,
    status: CampaignStatus.DRAFT,
    startDate,
    endDate,
    rules: rules || {},
    storeIds: storeIds || [],
    targetLevel: targetLevel || null,
    currentRedemptions: 0,
    createdAt: nowISO(),
  };
  campaigns.set(campaign.campaignId, campaign);

  log('INFO', `Campaign created: id=${campaign.campaignId}, name=${name}`);
  res.status(201).json(campaign);
});

app.post('/v1/campaigns/:campaignId/redeem', (req, res) => {
  const campaign = campaigns.get(req.params.campaignId);
  if (!campaign) {
    return res.status(404).json({
      code: 'CAMPAIGN_NOT_FOUND',
      message: '活动不存在',
      traceId: uuidv4(),
      timestamp: nowISO(),
    });
  }

  const { memberId, pointsCost } = req.body;
  const member = members.get(memberId);
  if (!member) {
    return res.status(404).json({
      code: 'MEMBER_NOT_FOUND',
      message: '会员不存在',
      traceId: uuidv4(),
      timestamp: nowISO(),
    });
  }

  if (member.currentPoints < pointsCost) {
    return res.status(409).json({
      code: 'POINT_INSUFFICIENT',
      message: '积分余额不足',
      traceId: uuidv4(),
      timestamp: nowISO(),
    });
  }

  // 原子扣减积分 + 兑换权益
  member.currentPoints -= pointsCost;
  campaign.currentRedemptions += 1;

  const redemption = {
    redemptionId: uuidv4(),
    campaignId: campaign.campaignId,
    memberId: member.memberId,
    pointsCost,
    benefitDescription: campaign.rules.benefitDescription || '活动权益',
    redeemedAt: nowISO(),
  };

  // 业务指标：活动兑换
  campaignRedemptionCounter.add(1, { campaign_type: campaign.type, member_level: member.level });

  log('INFO', `Campaign redeemed: campaignId=${campaign.campaignId}, memberId=${memberId}`);
  res.json(redemption);
});

// ── 初始化种子数据 ──────────────────────────────────────
function seedData() {
  members.clear();
  pointTransactions.clear();
  campaigns.clear();
  idempotencyTokens.clear();
  const memberId = 'member-seed-001';
  members.set(memberId, {
    memberId,
    phone: '13812341234',
    nickname: '猫咪爱好者',
    avatarUrl: '',
    level: MemberLevel.GOLD,
    currentPoints: 2580,
    totalPoints: 12580,
    rfmProfile: {
      recencyDays: 3,
      frequency: 8,
      monetary: 680.0,
      segment: 'CHAMPION',
    },
    registeredAt: '2026-01-15T10:00:00.000Z',
    levelUpgradedAt: '2026-04-01T00:00:00.000Z',
    updatedAt: nowISO(),
  });

  const campaignId = 'campaign-seed-001';
  campaigns.set(campaignId, {
    campaignId,
    name: '端午猫咪主题节',
    description: '消费满50元享双倍积分',
    type: 'POINTS_MULTIPLIER',
    status: CampaignStatus.ACTIVE,
    startDate: '2026-06-01T00:00:00.000Z',
    endDate: '2026-06-30T23:59:59.000Z',
    rules: {
      pointsMultiplier: 2.0,
      minConsumeAmount: 50.0,
      maxRedemptions: 1000,
      benefitDescription: '消费满50元享双倍积分',
    },
    storeIds: ['store-001'],
    targetLevel: null,
    currentRedemptions: 256,
    createdAt: '2026-05-20T10:00:00.000Z',
  });

  log('INFO', 'Seed data initialized');
}

// ── 启动服务 ────────────────────────────────────────────
function startServer(port = process.env.PORT || 8080) {
  seedData();
  return app.listen(port, '0.0.0.0', () => {
    log('INFO', `Member service started on port ${port}`);
  });
}

if (require.main === module) {
  startServer();
}

module.exports = {
  app,
  seedData,
  startServer,
};
