// Service worker tối thiểu để cài giao diện như ứng dụng (PWA). Không cache tài nguyên hay dữ liệu: /assets đã có
// Cache-Control immutable từ Nginx, còn /api, /internal (SSE tiến độ, upload, tải file) không đi qua đây. Chỉ khi
// mở trang mà mất mạng thì trả offline.html thay cho trang lỗi của trình duyệt.
const CACHE = 'vidub-offline-v1';
const OFFLINE_URL = '/offline.html';

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.add(new Request(OFFLINE_URL, { cache: 'reload' })))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key)));
      // Tải trang song song với lúc service worker khởi động, không chậm thêm khi có mạng.
      await self.registration.navigationPreload?.enable();
      await self.clients.claim();
    })(),
  );
});

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.mode !== 'navigate') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || /^\/(api|internal)\//.test(url.pathname)) return;
  event.respondWith(
    (async () => {
      try {
        return (await event.preloadResponse) ?? (await fetch(request));
      } catch {
        return (await caches.match(OFFLINE_URL)) ?? Response.error();
      }
    })(),
  );
});
