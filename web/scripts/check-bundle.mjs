// Kiểm bản build: khu quản trị là chunk nạp lười riêng, bundle người dùng không chứa mã quản trị
// (docs/spec/07-thiết-kế-hệ-thống--10-yêu-cầu-phi-chức-năng.md, mục Phân quyền).
// Đọc dist/.vite/manifest.json; chạy sau `vite build` (npm run build gọi tự động).
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const dist = path.join(root, 'dist');

/** Chuỗi chỉ có trong mã khu quản trị (nhãn thanh bên, tiêu đề đăng nhập quản trị, API phiên quản trị). */
const ADMIN_MARKERS = ['Thanh điều hướng quản trị', 'Đăng nhập khu quản trị', '/admin/auth/'];

/** @type {Record<string, {file: string, name?: string, src?: string, isEntry?: boolean, imports?: string[], dynamicImports?: string[]}>} */
const manifest = JSON.parse(readFileSync(path.join(dist, '.vite', 'manifest.json'), 'utf8'));

/**
 * @param {string} message
 * @returns {never}
 */
const fail = (message) => {
  console.error(`check-bundle: ${message}`);
  process.exit(1);
};

const entryKey = Object.keys(manifest).find((key) => manifest[key]?.isEntry) ?? fail('không thấy chunk vào (isEntry) trong manifest.');

const adminKeys = Object.keys(manifest).filter((key) => {
  const chunk = manifest[key];
  return chunk?.file.endsWith('.js') && (chunk.name === 'admin' || /(^|\/)admin-[^/]+\.js$/.test(chunk.file));
});
if (adminKeys.length !== 1) fail(`cần đúng một chunk "admin", thấy ${adminKeys.length}.`);
const adminKey = /** @type {string} */ (adminKeys[0]);

/** Các chunk tải cùng trang đầu tiên: chunk vào và mọi import tĩnh của nó. */
const initial = new Set();
const stack = [entryKey];
while (stack.length > 0) {
  const key = stack.pop();
  if (!key || initial.has(key)) continue;
  initial.add(key);
  for (const next of manifest[key]?.imports ?? []) stack.push(next);
}
if (initial.has(adminKey)) fail('chunk "admin" bị import tĩnh từ chunk vào: khu quản trị phải nạp lười.');

/** Chunk admin phải tới được qua import động. */
const reachable = new Set();
const queue = [entryKey];
while (queue.length > 0) {
  const key = queue.pop();
  if (!key || reachable.has(key)) continue;
  reachable.add(key);
  const chunk = manifest[key];
  for (const next of [...(chunk?.imports ?? []), ...(chunk?.dynamicImports ?? [])]) queue.push(next);
}
if (!reachable.has(adminKey)) fail('chunk "admin" không được import động từ app.');

for (const key of initial) {
  const file = manifest[key]?.file;
  if (!file?.endsWith('.js')) continue;
  const code = readFileSync(path.join(dist, file), 'utf8');
  for (const marker of ADMIN_MARKERS) {
    if (code.includes(marker)) fail(`bundle người dùng (${file}) chứa mã quản trị: "${marker}".`);
  }
}

const adminFile = manifest[adminKey]?.file ?? '';
const adminCode = readFileSync(path.join(dist, adminFile), 'utf8');
if (!ADMIN_MARKERS.some((marker) => adminCode.includes(marker))) {
  fail(`chunk "admin" (${adminFile}) không chứa trang quản trị.`);
}

console.log(`check-bundle: OK — khu quản trị nằm riêng ở ${adminFile}, nạp lười; ${initial.size} chunk tải ban đầu không có mã quản trị.`);
