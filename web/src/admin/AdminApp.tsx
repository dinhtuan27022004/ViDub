/**
 * Cây route /admin/* (khu quản trị). File này và mọi thứ trong src/admin nằm trong chunk "admin" nạp lười:
 * người dùng thường không tải mã quản trị (docs/spec/07-…-01-thành-phần.md, mục Khu quản trị).
 */
import { Route, Routes } from 'react-router-dom';

import { RequireAdmin } from './auth/RequireAdmin';
import { AdminShell } from './components/AdminShell';
import { AdminBillingPage } from './pages/AdminBillingPage';
import { AdminDashboardPage } from './pages/AdminDashboardPage';
import { AdminLoginPage } from './pages/AdminLoginPage';
import { AdminNotFoundPage } from './pages/AdminNotFoundPage';
import { AdminUsersPage } from './pages/AdminUsersPage';
import { MosResultsPage } from './pages/MosResultsPage';
import { SystemPage } from './pages/SystemPage';

export function AdminApp() {
  return (
    <Routes>
      <Route path="login" element={<AdminLoginPage />} />
      <Route
        element={
          <RequireAdmin>
            <AdminShell />
          </RequireAdmin>
        }
      >
        <Route index element={<AdminDashboardPage />} />
        <Route path="users" element={<AdminUsersPage />} />
        <Route path="billing" element={<AdminBillingPage />} />
        <Route path="eval" element={<MosResultsPage />} />
        <Route path="system" element={<SystemPage />} />
        <Route path="*" element={<AdminNotFoundPage />} />
      </Route>
    </Routes>
  );
}
