import { Button, TextInput, UnstyledButton } from '@mantine/core';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent, type KeyboardEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';

import { adminLogin } from '@/api/admin';
import { qk } from '@/api/queryKeys';
import type { AdminMe } from '@/api/types';
import { AuthClockIcon, AuthLockBar, AuthNotice, AuthSpinner } from '@/shared/components/AuthLayout';
import { useNow } from '@/shared/hooks/useNow';
import { paths } from '@/shared/routes';

import {
  codeMessage,
  emailMessage,
  hasIssues,
  loginNote,
  NO_ISSUES,
  passwordMessage,
  readLoginFailure,
  sanitizeCode,
  secondsLeft,
  validateAdminLogin,
  type AdminLoginIssues,
  type FormNotice,
} from './adminLoginForm';
import classes from './AdminLoginForm.module.css';

interface LockState {
  until: number;
  total: number;
}

/**
 * Form đăng nhập khu quản trị (F60, F68): email, mật khẩu, mã xác thực 6 số bắt buộc. Sai 3 lần liên tiếp thì
 * máy chủ tạm dừng 1 phút (429), form đếm ngược rồi tự mở lại. Tài khoản người dùng bị từ chối ở ô email.
 */
export function AdminLoginForm({ nextPath }: { nextPath: string }) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [issues, setIssues] = useState<AdminLoginIssues>(NO_ISSUES);
  const [notice, setNotice] = useState<FormNotice | null>(null);
  const [fails, setFails] = useState(0);
  const [lock, setLock] = useState<LockState | null>(null);
  const [lockEnded, setLockEnded] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [caps, setCaps] = useState(false);
  const [pwHelp, setPwHelp] = useState(false);
  const [codeHelp, setCodeHelp] = useState(false);
  const [attempt, setAttempt] = useState(0);

  const now = useNow(1000, lock !== null);
  const left = lock ? Math.min(lock.total, secondsLeft(lock.until, now)) : 0;
  const locked = lock !== null && left > 0;
  // Hết giờ chờ: bỏ khoá, báo có thể đăng nhập lại.
  if (lock !== null && !locked) {
    setLock(null);
    setLockEnded(true);
  }

  const mutation = useMutation({
    mutationFn: adminLogin,
    onSuccess: (data) => {
      const me: AdminMe = { user: { ...data.user, role: 'admin' }, expires_at: data.expires_at };
      queryClient.setQueryData(qk.admin.me(), me);
      navigate(nextPath, { replace: true });
    },
    onError: (error) => {
      const failure = readLoginFailure(error);
      if (failure.kind === 'locked') {
        setFails(0);
        setCode('');
        setLock({ until: Date.now() + failure.seconds * 1000, total: failure.seconds });
      } else if (failure.kind === 'field') {
        setIssues(failure.issues);
        if (failure.countsAsFailure) setFails((n) => n + 1);
      } else {
        setNotice(failure.notice);
      }
    },
  });
  const checking = mutation.isPending || mutation.isSuccess;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (locked || checking) return;
    const next = validateAdminLogin({ email, password, code });
    setAttempt((n) => n + 1);
    setIssues(next);
    setNotice(null);
    setLockEnded(false);
    if (hasIssues(next)) return;
    mutation.mutate({ email: email.trim(), password, otp_code: code });
  };

  const checkCaps = (event: KeyboardEvent<HTMLInputElement>) => setCaps(event.getModifierState('CapsLock'));
  const note = loginNote({ locked, checking, fails });
  const emailErr = emailMessage(issues.email);
  const passwordErr = passwordMessage(issues.password);
  const codeErr = codeMessage(issues.code, code);
  const passwordDescribedBy = [passwordErr ? 'admin-pass-error' : null, caps ? 'admin-pass-caps' : null]
    .filter(Boolean)
    .join(' ');

  return (
    <form
      className={classes.form}
      onSubmit={submit}
      noValidate
      data-shake={attempt === 0 ? undefined : attempt % 2 === 1 ? 'a' : 'b'}
    >
      {lock && locked ? (
        <AuthNotice tone="warning" role="alert" icon={<AuthClockIcon />} title="Bạn đợi một chút rồi thử lại nhé">
          <span>
            Thông tin đăng nhập chưa đúng 3 lần liên tiếp nên hệ thống tạm dừng 1 phút để giữ an toàn cho khu quản
            trị.
          </span>
          <AuthLockBar left={left} total={lock.total} />
        </AuthNotice>
      ) : null}
      {lockEnded && !locked && !checking ? (
        <AuthNotice tone="success" title="Bạn có thể đăng nhập lại">
          Bạn kiểm tra lại mật khẩu và nhập mã mới đang hiện trong ứng dụng trên điện thoại. Nếu chưa nhớ ra mật
          khẩu, bạn bấm “Quên mật khẩu?” để xem cách lấy lại.
        </AuthNotice>
      ) : null}
      {notice ? (
        <AuthNotice tone="danger" role="alert" title={notice.title}>
          {notice.text}
        </AuthNotice>
      ) : null}

      <TextInput
        id="admin-email"
        size="lg"
        label="Email quản trị"
        type="email"
        autoComplete="username"
        placeholder="ten@example.com"
        value={email}
        onChange={(event) => {
          setEmail(event.currentTarget.value);
          setIssues((prev) => ({ ...prev, email: '' }));
        }}
        disabled={checking}
        error={
          emailErr ? (
            <span className={classes.errorStack}>
              <span>{emailErr}</span>
              {issues.email === 'not_admin' ? (
                <Link to={paths.login} className={classes.errorLink}>
                  Về trang người dùng
                </Link>
              ) : null}
            </span>
          ) : undefined
        }
        errorProps={{ role: 'alert' }}
      />

      <div className={classes.field}>
        <div className={classes.labelRow}>
          <label htmlFor="admin-pass" className={classes.label}>
            Mật khẩu
          </label>
          <UnstyledButton
            className={classes.helpLink}
            aria-expanded={pwHelp}
            aria-controls="admin-pass-help"
            onClick={() => setPwHelp((v) => !v)}
          >
            Quên mật khẩu?
          </UnstyledButton>
        </div>
        <TextInput
          id="admin-pass"
          size="lg"
          type={showPassword ? 'text' : 'password'}
          autoComplete="current-password"
          value={password}
          onChange={(event) => {
            setPassword(event.currentTarget.value);
            setIssues((prev) => ({ ...prev, password: '' }));
          }}
          onKeyUp={checkCaps}
          onKeyDown={checkCaps}
          disabled={checking}
          error={
            passwordErr ? (
              <span className={classes.errorStack}>
                <span>{passwordErr}</span>
                {issues.password === 'wrong' ? (
                  <span className={classes.tip}>
                    Mẹo: bạn để ý phím viết hoa (Caps Lock) và bộ gõ tiếng Việt khi nhập mật khẩu.
                  </span>
                ) : null}
              </span>
            ) : undefined
          }
          errorProps={{ role: 'alert', id: 'admin-pass-error' }}
          aria-describedby={passwordDescribedBy || undefined}
          rightSectionWidth={56}
          rightSectionPointerEvents="all"
          rightSection={
            <UnstyledButton
              className={classes.eye}
              aria-label="Hiện mật khẩu"
              aria-pressed={showPassword}
              aria-controls="admin-pass"
              onClick={() => setShowPassword((v) => !v)}
            >
              <EyeIcon off={showPassword} />
            </UnstyledButton>
          }
          inputWrapperOrder={['input', 'error']}
        />
        {caps ? (
          <span id="admin-pass-caps" className={classes.caps}>
            <WarningIcon />
            Phím viết hoa (Caps Lock) đang bật.
          </span>
        ) : null}
        {pwHelp ? (
          <div id="admin-pass-help" className={classes.help}>
            <InfoIcon />
            <span>
              Để giữ an toàn, mật khẩu quản trị không được đặt lại qua email. Bạn nhờ trưởng nhóm đặt lại mật khẩu
              cho tài khoản của bạn, rồi đăng nhập như bình thường.
            </span>
          </div>
        ) : null}
      </div>

      <div className={classes.field}>
        <div className={classes.labelRow}>
          <label htmlFor="admin-code" className={classes.label}>
            Mã xác thực 6 số
          </label>
          <span aria-hidden="true" className={`${classes.count} vd-num`} data-full={code.length === 6 || undefined}>
            {code.length}/6 số
          </span>
        </div>
        <TextInput
          id="admin-code"
          size="lg"
          type="text"
          inputMode="numeric"
          autoComplete="one-time-code"
          placeholder="Nhập 6 số"
          value={code}
          onChange={(event) => {
            setCode(sanitizeCode(event.currentTarget.value));
            setIssues((prev) => ({ ...prev, code: '' }));
          }}
          disabled={checking}
          error={Boolean(codeErr)}
          aria-describedby={['admin-code-hint', codeErr ? 'admin-code-error' : null].filter(Boolean).join(' ')}
          classNames={{ input: classes.codeInput }}
          data-filled={code.length > 0 || undefined}
          inputWrapperOrder={['input']}
        />
        <div aria-hidden="true" className={classes.slots}>
          {[0, 1, 2, 3, 4, 5].map((slot) => (
            <span key={slot} className={classes.slot} data-on={slot < code.length || undefined}>
              <i />
            </span>
          ))}
        </div>
        {/* Lỗi của ô mã nằm dưới 6 vạch (như prototype), nên không dùng ô lỗi có sẵn của Mantine. */}
        {codeErr ? (
          <span id="admin-code-error" role="alert" className={classes.codeError}>
            {codeErr}
          </span>
        ) : null}
        <span id="admin-code-hint" className={classes.hint}>
          Mở ứng dụng xác thực trên điện thoại để xem mã. Mã đổi sau mỗi 30 giây.
        </span>
        <div>
          <UnstyledButton
            className={classes.disclosure}
            aria-expanded={codeHelp}
            aria-controls="admin-code-help"
            onClick={() => setCodeHelp((v) => !v)}
          >
            <ChevronRightIcon open={codeHelp} />
            Không lấy được mã?
          </UnstyledButton>
        </div>
        {codeHelp ? (
          <div id="admin-code-help" className={classes.help}>
            <InfoIcon />
            <span>
              Mã hiện trong ứng dụng xác thực mà bạn cài khi được cấp quyền quản trị. Nếu bạn đổi điện thoại hoặc
              không mở được ứng dụng, bạn nhờ trưởng nhóm thiết lập lại mã xác thực cho tài khoản của bạn.
            </span>
          </div>
        ) : null}
      </div>

      <div className={classes.actions}>
        <Button
          type="submit"
          size="lg"
          fullWidth
          data-state={locked ? 'locked' : checking ? 'busy' : 'idle'}
          disabled={locked || checking}
          leftSection={checking ? <AuthSpinner /> : locked ? <LockIcon /> : undefined}
        >
          {checking ? 'Đang kiểm tra…' : 'Vào khu quản trị'}
        </Button>
        <p aria-live="polite" className={classes.note} data-warn={note.warn || undefined}>
          {note.text}
        </p>
      </div>
    </form>
  );
}

/* ------------------------------------------------------------------ Biểu tượng riêng của form */

function EyeIcon({ off }: { off: boolean }) {
  return off ? (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
      <path d="M3 3l18 18" />
      <path d="M10.6 5.1A10 10 0 0 1 12 5c6.4 0 10 7 10 7a17 17 0 0 1-3.2 4.1M6.6 6.6A17 17 0 0 0 2 12s3.6 7 10 7a9.6 9.6 0 0 0 5.4-1.6" />
      <path d="M9.9 9.9a3 3 0 0 0 4.2 4.2" />
    </svg>
  ) : (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" />
      <circle cx="12" cy="12" r="3" />
    </svg>
  );
}

function WarningIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 3l9.5 17h-19z" />
      <path d="M12 10v4M12 17v.5" />
    </svg>
  );
}

function InfoIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
      <circle cx="12" cy="12" r="9" />
      <path d="M12 11v5M12 8v.5" />
    </svg>
  );
}

function ChevronRightIcon({ open }: { open: boolean }) {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className={classes.chevron} data-open={open || undefined}>
      <path d="M9 6l6 6-6 6" />
    </svg>
  );
}

function LockIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
      <rect x="5" y="11" width="14" height="9" rx="2" />
      <path d="M8 11V8a4 4 0 0 1 8 0v3" />
    </svg>
  );
}
