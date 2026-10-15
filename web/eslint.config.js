// ESLint (flat config) cho web: TypeScript có kiểu, React hooks, Fast Refresh và ranh giới giữa các khu.
//
// Ranh giới (eslint-plugin-boundaries): src/user và src/admin không import lẫn nhau; cả hai chỉ dùng chung
// src/shared và src/api. src/public (trang chấm MOS) cũng chỉ dùng src/shared và src/api. Các file gốc
// (main.tsx, router.tsx, RootLayout.tsx) ghép mọi khu lại.
import js from '@eslint/js';
import boundaries from 'eslint-plugin-boundaries';
import reactHooks from 'eslint-plugin-react-hooks';
import reactRefresh from 'eslint-plugin-react-refresh';
import globals from 'globals';
import tseslint from 'typescript-eslint';

const tsFiles = ['**/*.{ts,tsx}'];

/** Khu (element) và khu được phép import. */
const AREAS = {
  app: ['app', 'user', 'admin', 'public', 'shared', 'api'],
  user: ['user', 'shared', 'api'],
  admin: ['admin', 'shared', 'api'],
  public: ['public', 'shared', 'api'],
  shared: ['shared', 'api'],
  api: ['api'],
};

export default tseslint.config(
  {
    ignores: [
      'dist/**',
      'node_modules/**',
      'playwright-report/**',
      'test-results/**',
      'blob-report/**',
      'src/api/schema.d.ts',
    ],
  },
  {
    files: ['**/*.{js,mjs,cjs}'],
    extends: [js.configs.recommended],
    languageOptions: {
      ecmaVersion: 2023,
      sourceType: 'module',
      globals: { ...globals.node },
    },
  },
  {
    files: ['public/sw.js'],
    languageOptions: { sourceType: 'script', globals: { ...globals.serviceworker } },
  },
  {
    files: tsFiles,
    extends: [js.configs.recommended, ...tseslint.configs.strictTypeChecked, ...tseslint.configs.stylisticTypeChecked],
    languageOptions: {
      ecmaVersion: 2023,
      parserOptions: {
        projectService: true,
        tsconfigRootDir: import.meta.dirname,
      },
    },
    rules: {
      '@typescript-eslint/consistent-type-imports': ['error', { fixStyle: 'inline-type-imports' }],
      '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_', varsIgnorePattern: '^_' }],
      '@typescript-eslint/restrict-template-expressions': ['error', { allowNumber: true }],
      '@typescript-eslint/no-confusing-void-expression': ['error', { ignoreArrowShorthand: true }],
      '@typescript-eslint/no-misused-promises': ['error', { checksVoidReturn: { attributes: false } }],
      '@typescript-eslint/no-unnecessary-condition': ['error', { allowConstantLoopConditions: true }],
      '@typescript-eslint/consistent-type-definitions': 'off',
      eqeqeq: ['error', 'always'],
      'no-console': ['error', { allow: ['warn', 'error'] }],
    },
  },
  {
    files: ['src/**/*.{ts,tsx}'],
    extends: [reactHooks.configs.flat['recommended-latest'], reactRefresh.configs.vite],
    languageOptions: {
      globals: { ...globals.browser },
    },
    plugins: { boundaries },
    settings: {
      'import/resolver': {
        typescript: { project: './tsconfig.app.json', alwaysTryTypes: true },
        node: { extensions: ['.ts', '.tsx', '.js'] },
      },
      'boundaries/include': ['src/**/*'],
      // Khu cụ thể khớp trước và dừng; file còn lại trực tiếp trong src/ (main.tsx, router.tsx...) là "app".
      'boundaries/elements': [
        { type: 'user', pattern: 'src/user', partialMatch: false, stopMatching: true },
        { type: 'admin', pattern: 'src/admin', partialMatch: false, stopMatching: true },
        { type: 'public', pattern: 'src/public', partialMatch: false, stopMatching: true },
        { type: 'shared', pattern: 'src/shared', partialMatch: false, stopMatching: true },
        { type: 'api', pattern: 'src/api', partialMatch: false, stopMatching: true },
        { type: 'app', pattern: 'src', partialMatch: false },
      ],
    },
    rules: {
      'boundaries/no-unknown-files': 'error',
      'boundaries/dependencies': [
        'error',
        {
          default: 'disallow',
          policies: [
            // Thư viện ngoài và module có sẵn của Node: không giới hạn.
            { allow: { to: { module: { origin: ['external', 'core'] } } } },
            ...Object.entries(AREAS).map(([from, allowed]) => ({
              from: { element: { type: from } },
              allow: { to: { element: { types: { anyOf: allowed } } } },
            })),
          ],
        },
      ],
    },
  },
  {
    // Hai khu tách hẳn, kể cả khi lách qua đường dẫn tương đối. Trang công khai cũng không dùng API quản trị.
    files: ['src/user/**/*.{ts,tsx}', 'src/public/**/*.{ts,tsx}', 'src/shared/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            { group: ['@/admin', '@/admin/*', '**/admin/**'], message: 'Chỉ src/admin (và file gốc của app) được import src/admin.' },
            { group: ['@/api/admin', '**/api/admin'], message: 'API riêng của khu quản trị chỉ dùng trong src/admin.' },
          ],
        },
      ],
    },
  },
  {
    files: ['src/admin/**/*.{ts,tsx}'],
    rules: {
      'no-restricted-imports': [
        'error',
        { patterns: [{ group: ['@/user', '@/user/*', '**/user/**'], message: 'src/admin không được import src/user.' }] },
      ],
    },
  },
  {
    files: ['src/**/*.test.ts', 'e2e/**/*.ts'],
    rules: {
      '@typescript-eslint/no-non-null-assertion': 'off',
    },
  },
);
