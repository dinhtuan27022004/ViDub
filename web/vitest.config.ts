import { fileURLToPath, URL } from 'node:url';

import { defineConfig } from 'vitest/config';

// Unit test cho phần logic thuần (định dạng, client API, vá cache theo sự kiện SSE); chạy trên Node, không cần DOM.
export default defineConfig({
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts'],
    restoreMocks: true,
  },
});
