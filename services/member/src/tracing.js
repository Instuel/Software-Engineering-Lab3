/**
 * NekoCafé Member Service - OpenTelemetry 初始化
 * 在应用启动前最先 require 此文件
 */

const { diag, DiagConsoleLogger, DiagLogLevel } = require('@opentelemetry/api');
const { NodeSDK } = require('@opentelemetry/sdk-node');
const { getNodeAutoInstrumentations } = require('@opentelemetry/auto-instrumentations-node');
const { OTLPTraceExporter } = require('@opentelemetry/exporter-trace-otlp-grpc');
const { OTLPMetricExporter } = require('@opentelemetry/exporter-metrics-otlp-grpc');
const { PeriodicExportingMetricReader } = require('@opentelemetry/sdk-metrics');
const { Resource } = require('@opentelemetry/resources');
const { ATTR_SERVICE_NAME, ATTR_SERVICE_VERSION, ATTR_DEPLOYMENT_ENVIRONMENT } = require('@opentelemetry/semantic-conventions');
const { ParentBasedTraceIdRatioSampler } = require('@opentelemetry/sdk-trace-node');

// ── 诊断日志（开发阶段开启） ──────────────────────────────
if (process.env.OTEL_LOG_LEVEL === 'debug') {
  diag.setLogger(new DiagConsoleLogger(), DiagLogLevel.DEBUG);
}

const serviceName = 'nekocafe-member';
const env = process.env.DEPLOYMENT_ENV || 'dev';
const otlpEndpoint = process.env.OTEL_EXPORTER_OTLP_ENDPOINT || 'http://otel-collector:4317';
const sampleRate = parseFloat(process.env.OTEL_TRACES_SAMPLING_RATE || (env === 'prod' ? '0.1' : '1.0'));

// ── 采样策略：开发环境 AlwaysOn，生产环境 ParentBased + TraceIdRatio ──
const sampler = env === 'prod'
  ? new ParentBasedTraceIdRatioSampler({ ratio: sampleRate })
  : undefined; // 默认 AlwaysOn

const sdk = new NodeSDK({
  resource: new Resource({
    [ATTR_SERVICE_NAME]: serviceName,
    [ATTR_SERVICE_VERSION]: process.env.APP_VERSION || '0.1.0',
    [ATTR_DEPLOYMENT_ENVIRONMENT]: env,
  }),
  traceExporter: new OTLPTraceExporter({ url: otlpEndpoint }),
  metricReader: new PeriodicExportingMetricReader({
    exporter: new OTLPMetricExporter({ url: otlpEndpoint }),
    exportIntervalMillis: 15000,
  }),
  instrumentations: [
    getNodeAutoInstrumentations({
      '@opentelemetry/instrumentation-fs': { enabled: false },
      '@opentelemetry/instrumentation-express': { enabled: true },
      '@opentelemetry/instrumentation-http': { enabled: true },
    }),
  ],
  sampler,
});

sdk.start();

console.log(JSON.stringify({
  timestamp: new Date().toISOString(),
  level: 'INFO',
  service: 'member',
  message: `OpenTelemetry initialized: service=${serviceName}, env=${env}, endpoint=${otlpEndpoint}, sampleRate=${sampleRate}`,
}));

// 优雅关闭
process.on('SIGTERM', () => {
  sdk.shutdown()
    .then(() => console.log(JSON.stringify({ timestamp: new Date().toISOString(), level: 'INFO', service: 'member', message: 'OTel SDK shut down' })))
    .catch((err) => console.error('OTel shutdown error', err))
    .finally(() => process.exit(0));
});
