import { AuthLayout, AuthLead, AuthTitle } from '@/shared/components/AuthLayout';
import { Logo } from '@/shared/components/Logo';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { paths } from '@/shared/routes';

/**
 * /login — Đăng nhập và tạo tài khoản (F41, F48, F58): thẻ có hai tab Đăng nhập / Tạo tài khoản, quên mật khẩu.
 * Khung trang theo prototype Login.dc.html; form do trang đăng nhập hoàn thiện (dùng login(), register()
 * trong src/api/auth.ts, quay lại safeNextPath(?next=) sau khi đăng nhập).
 */
export function LoginPage() {
  usePageTitle('Đăng nhập');
  return (
    <AuthLayout
      labelledBy="auth-title"
      aside={
        <>
          <Logo to={paths.landing} />
          <AuthLead>Lồng tiếng Việt cho video tiếng Anh và tiếng Trung, giữ giọng từng nhân vật.</AuthLead>
        </>
      }
    >
      <AuthTitle id="auth-title">Đăng nhập</AuthTitle>
    </AuthLayout>
  );
}
