import { fileURLToPath, URL } from 'node:url';

import react from '@vitejs/plugin-react';
import { defineConfig, type ProxyOptions } from 'vite';

/** Cổng dev theo quy ước máy dev (docs/dev/conventions.md): Vite 15173, API 18000. */
const WEB_PORT = Number(process.env.DUB_WEB_PORT ?? 15173);
const API_TARGET = process.env.DUB_API_URL ?? `http://127.0.0.1:${process.env.DUB_API_PORT ?? 18000}`;

/**
 * Proxy tới API giống Nginx khi chạy thật:
 * - giữ nguyên Host (changeOrigin: false) để API so Origin của request ghi với Host như sau Nginx;
 * - không đặt timeout để luồng SSE /api/v1/jobs/{job_id}/events và upload video 500 MB không bị cắt;
 * - trình duyệt đóng kết nối (rời trang, EventSource.close) thì huỷ luôn request tới API để máy chủ dừng luồng;
 * - luồng text/event-stream được gửi thẳng, không đệm.
 */
function apiProxy(): ProxyOptions {
  return {
    target: API_TARGET,
    changeOrigin: false,
    xfwd: true,
    ws: false,
    timeout: 0,
    proxyTimeout: 0,
    configure(proxy) {
      proxy.on('proxyReq', (proxyReq, _req, res) => {
        res.on('close', () => {
          if (!res.writableFinished) proxyReq.destroy();
        });
      });
      proxy.on('proxyRes', (proxyRes) => {
        const type = proxyRes.headers['content-type'] ?? '';
        if (type.startsWith('text/event-stream')) {
          proxyRes.headers['cache-control'] = 'no-cache';
          proxyRes.headers['x-accel-buffering'] = 'no';
        }
      });
    },
  };
}

const proxy = { '/api': apiProxy(), '/internal': apiProxy() };

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  server: {
    host: '127.0.0.1',
    port: WEB_PORT,
    strictPort: true,
    proxy,
  },
  preview: {
    host: '127.0.0.1',
    port: WEB_PORT,
    strictPort: true,
    proxy,
  },
  build: {
    target: 'es2022',
    sourcemap: true,
    // manifest.json để scripts/check-bundle.mjs kiểm chunk khu quản trị chỉ được nạp lười.
    manifest: true,
    rolldownOptions: {
      output: {
        // Tương đương manualChunks của Rollup (Vite 8 dùng Rolldown, manualChunks đã bị thay bằng
        // codeSplitting.groups): mọi module trong src/admin (và API riêng của khu quản trị src/api/admin.ts)
        // gom vào một chunk "admin" duy nhất, chỉ nạp khi mở /admin/*. Không kéo theo phụ thuộc dùng chung để
        // chunk chính không phải import chunk này.
        codeSplitting: {
          groups: [
            {
              name: 'admin',
              test: /[\\/]src[\\/](admin[\\/]|api[\\/]admin\.ts$)/,
              priority: 10,
              includeDependenciesRecursively: false,
            },
            // Thư viện trang nào cũng cần: tách riêng để bản build mới không làm trình duyệt tải lại chúng.
            { name: 'vendor-react', test: /[\\/]node_modules[\\/](react|react-dom|scheduler)[\\/]/, priority: 30 },
            { name: 'vendor-mantine', test: /[\\/]node_modules[\\/]@mantine[\\/]/, priority: 20 },
          ],
        },
      },
    },
  },
});
