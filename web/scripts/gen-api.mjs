// Sinh kiểu TypeScript từ OpenAPI của server:
//   1. ../.venvs/core/bin/python -m app.openapi  >  src/api/openapi.json   (khi server và venv core đã có)
//   2. openapi-typescript src/api/openapi.json  ->  src/api/schema.d.ts
// Chưa dump được OpenAPI (chưa có server/app/openapi.py hoặc venv core) thì dùng src/api/openapi.json đã có;
// không có file nào thì giữ schema.d.ts giữ chỗ và thoát 0 (thêm --strict để coi là lỗi).
// Python khác có thể chỉ định bằng biến DUB_PYTHON. Mọi file ghi ra .part rồi đổi tên.
import { spawnSync } from 'node:child_process';
import { existsSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const webDir = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const repoRoot = path.resolve(webDir, '..');
const serverDir = path.join(repoRoot, 'server');
const python = process.env.DUB_PYTHON ?? path.join(repoRoot, '.venvs', 'core', 'bin', 'python');
const openapiJson = path.join(webDir, 'src', 'api', 'openapi.json');
const schemaTs = path.join(webDir, 'src', 'api', 'schema.d.ts');
const openapiTsBin = path.join(webDir, 'node_modules', '.bin', 'openapi-typescript');
const strict = process.argv.includes('--strict');

/** @param {string} message */
function info(message) {
  console.warn(`gen:api: ${message}`);
}

/**
 * @param {string} message
 * @returns {never}
 */
function fail(message) {
  console.error(`gen:api: ${message}`);
  process.exit(1);
}

/**
 * Ghi file qua .part rồi đổi tên để không bao giờ để lại file dở.
 * @param {string} target
 * @param {string} content
 */
function writeAtomic(target, content) {
  const part = `${target}.part`;
  writeFileSync(part, content, 'utf8');
  renameSync(part, target);
}

/** @returns {boolean} true khi đã ghi được src/api/openapi.json mới. */
function dumpOpenApi() {
  if (!existsSync(python)) {
    info(`không thấy Python của venv core (${path.relative(webDir, python)}), bỏ qua bước dump OpenAPI.`);
    return false;
  }
  const pythonPath = [serverDir, process.env.PYTHONPATH].filter(Boolean).join(path.delimiter);
  const result = spawnSync(python, ['-m', 'app.openapi'], {
    cwd: existsSync(serverDir) ? serverDir : repoRoot,
    env: { ...process.env, PYTHONPATH: pythonPath },
    encoding: 'utf8',
    maxBuffer: 64 * 1024 * 1024,
    timeout: 120_000,
  });
  if (result.error || result.status !== 0) {
    const reason = result.error ? result.error.message : (result.stderr || '').trim().split('\n').slice(-3).join(' | ');
    info(`chưa chạy được "python -m app.openapi" (${reason || `mã thoát ${String(result.status)}`}).`);
    return false;
  }
  /** @type {unknown} */
  let doc;
  try {
    doc = JSON.parse(result.stdout);
  } catch {
    info('"python -m app.openapi" không in ra JSON hợp lệ.');
    return false;
  }
  if (!doc || typeof doc !== 'object' || !('openapi' in doc) || !('paths' in doc)) {
    info('kết quả của "python -m app.openapi" không phải tài liệu OpenAPI.');
    return false;
  }
  writeAtomic(openapiJson, `${JSON.stringify(doc, null, 2)}\n`);
  console.log(`gen:api: đã ghi ${path.relative(webDir, openapiJson)}`);
  return true;
}

function generateTypes() {
  if (!existsSync(openapiTsBin)) fail('thiếu openapi-typescript, chạy npm install trước.');
  const part = `${schemaTs}.part`;
  const result = spawnSync(openapiTsBin, [openapiJson, '--output', part], {
    cwd: webDir,
    encoding: 'utf8',
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  if (result.error || result.status !== 0) {
    rmSync(part, { force: true });
    fail(`openapi-typescript lỗi: ${result.error ? result.error.message : (result.stderr || '').trim()}`);
  }
  // Chuẩn hoá xuống dòng cuối file để diff gọn.
  const content = readFileSync(part, 'utf8').replace(/\s*$/, '\n');
  writeFileSync(part, content, 'utf8');
  renameSync(part, schemaTs);
  console.log(`gen:api: đã sinh ${path.relative(webDir, schemaTs)} từ ${path.relative(webDir, openapiJson)}`);
}

const dumped = dumpOpenApi();
if (!dumped && !existsSync(openapiJson)) {
  const message = 'chưa có OpenAPI (server/app/openapi.py hoặc src/api/openapi.json); giữ nguyên schema.d.ts giữ chỗ.';
  if (strict) fail(message);
  info(message);
  process.exit(0);
}
if (!dumped) info(`dùng ${path.relative(webDir, openapiJson)} có sẵn.`);
generateTypes();
