const request = require('supertest');
const { app, seedData } = require('../src/index');

beforeEach(() => {
  seedData();
});

describe('Health Check', () => {
  test('GET /health should return UP', async () => {
    const res = await request(app).get('/health');
    expect(res.status).toBe(200);
    expect(res.body.status).toBe('UP');
    expect(res.body.service).toBe('member');
  });

  test('GET /actuator/health should return UP', async () => {
    const res = await request(app).get('/actuator/health');
    expect(res.status).toBe(200);
    expect(res.body.status).toBe('UP');
  });
});

describe('Member Profile', () => {
  test('GET /v1/members/:memberId - seed member exists', async () => {
    const res = await request(app).get('/v1/members/member-seed-001');
    expect(res.status).toBe(200);
    expect(res.body.memberId).toBe('member-seed-001');
    expect(res.body.level).toBe('GOLD');
    expect(res.body.phone).toMatch(/^\d{3}\*\*\*\*\d{4}$/);
  });

  test('GET /v1/members/:memberId - not found', async () => {
    const res = await request(app).get('/v1/members/nonexistent');
    expect(res.status).toBe(404);
    expect(res.body.code).toBe('MEMBER_NOT_FOUND');
  });

  test('PATCH /v1/members/:memberId - update nickname', async () => {
    const res = await request(app)
      .patch('/v1/members/member-seed-001')
      .send({ nickname: '超级猫奴' });
    expect(res.status).toBe(200);
    expect(res.body.nickname).toBe('超级猫奴');
  });
});

describe('Points Operations', () => {
  test('POST /v1/members/:memberId/points/award - award points', async () => {
    const res = await request(app)
      .post('/v1/members/member-seed-001/points/award')
      .send({
        amount: 100,
        reason: '消费赠送',
        idempotencyToken: 'idem-award-test-001',
        sourceType: 'ORDER',
        sourceId: 'ORD-001',
      });
    expect(res.status).toBe(200);
    expect(res.body.amount).toBe(100);
    expect(res.body.balanceAfter).toBe(2680);
  });

  test('POST /v1/members/:memberId/points/deduct - deduct points', async () => {
    const res = await request(app)
      .post('/v1/members/member-seed-001/points/deduct')
      .send({
        amount: 500,
        reason: '兑换免费饮品券',
        idempotencyToken: 'idem-deduct-test-001',
      });
    expect(res.status).toBe(200);
    expect(res.body.amount).toBe(-500);
    expect(res.body.balanceAfter).toBe(2080);
  });

  test('POST /v1/members/:memberId/points/deduct - insufficient points', async () => {
    const res = await request(app)
      .post('/v1/members/member-seed-001/points/deduct')
      .send({
        amount: 99999,
        reason: '超额兑换',
        idempotencyToken: 'idem-deduct-insufficient-001',
      });
    expect(res.status).toBe(409);
    expect(res.body.code).toBe('POINT_INSUFFICIENT');
  });

  test('POST /v1/members/:memberId/points/deduct - idempotency check', async () => {
    const payload = {
      amount: 100,
      reason: '兑换',
      idempotencyToken: 'idem-deduct-dup-001',
    };
    const res1 = await request(app)
      .post('/v1/members/member-seed-001/points/deduct')
      .send(payload);
    expect(res1.status).toBe(200);

    const res2 = await request(app)
      .post('/v1/members/member-seed-001/points/deduct')
      .send(payload);
    expect(res2.status).toBe(409);
    expect(res2.body.code).toBe('IDEMPOTENCY_CONFLICT');
  });

  test('GET /v1/members/:memberId/points - list point history', async () => {
    const res = await request(app).get('/v1/members/member-seed-001/points');
    expect(res.status).toBe(200);
    expect(res.body).toHaveProperty('content');
    expect(res.body).toHaveProperty('balance');
    expect(res.body).toHaveProperty('meta');
  });
});

describe('Campaign Operations', () => {
  test('GET /v1/campaigns - list campaigns', async () => {
    const res = await request(app).get('/v1/campaigns');
    expect(res.status).toBe(200);
    expect(res.body.content.length).toBeGreaterThan(0);
  });

  test('POST /v1/campaigns - create campaign', async () => {
    const res = await request(app)
      .post('/v1/campaigns')
      .send({
        name: '夏日猫咖派对',
        type: 'DISCOUNT',
        startDate: '2026-07-01T00:00:00.000Z',
        endDate: '2026-07-31T23:59:59.000Z',
        rules: { benefitDescription: '全场8折' },
        storeIds: ['store-001'],
      });
    expect(res.status).toBe(201);
    expect(res.body.name).toBe('夏日猫咖派对');
    expect(res.body.status).toBe('DRAFT');
  });

  test('POST /v1/campaigns/:campaignId/redeem - redeem benefit', async () => {
    const res = await request(app)
      .post('/v1/campaigns/campaign-seed-001/redeem')
      .send({
        memberId: 'member-seed-001',
        pointsCost: 200,
      });
    expect(res.status).toBe(200);
    expect(res.body).toHaveProperty('redemptionId');
    expect(res.body.pointsCost).toBe(200);
  });
});
