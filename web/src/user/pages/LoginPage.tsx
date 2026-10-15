import { Button, Checkbox, TextInput, UnstyledButton } from '@mantine/core';
import { queryOptions, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useId, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react';
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom';

import { confirmPasswordReset, login, register, requestPasswordReset } from '@/api/auth';
import { api, hasErrorCode } from '@/api/client';
import { meQuery } from '@/api/queries';
import { qk } from '@/api/queryKeys';
import {
  AuthClockIcon,
  AuthLayout,
  AuthLead,
  AuthLeadMark,
  AuthLockBar,
  AuthNotice,
  AuthSpinner,
  AuthSub,
  AuthTitle,
  BrandLogo,
} from '@/shared/components/AuthLayout';
import { friendlyError, type FriendlyError } from '@/shared/errors';
import { useNow } from '@/shared/hooks/useNow';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { NEXT_PARAM, paths, safeNextPath } from '@/shared/routes';

import {
  DEFAULT_SIGNUP_BONUS,
  emailError,
  formatWait,
  isValidEmail,
  lockSeconds,
  MAX_DISPLAY_NAME,
  newPasswordError,
  passwordStrength,
  RESET_PARAM,
  secondsLeft,
  TAB_PARAM,
  weakPasswordMessage,
} from './loginForm';
import classes from './LoginPage.module.css';

type View = 'login' | 'signup' | 'forgot' | 'sent' | 'reset';

interface PricingBody {
  pricing?: { signup_bonus?: number };
}

/** GET /api/v1/billing/packs (công khai): trang đăng nhập chỉ đọc pricing.signup_bonus. */
const packsQuery = () =>
  queryOptions({
    queryKey: qk.billing.packs(),
    queryFn: ({ signal }) => api.get<PricingBody>('/billing/packs', { signal, skipAuthRedirect: true }),
    staleTime: 5 * 60_000,
  });

/** Lỗi đăng nhập không gắn được vào ô nào: dùng câu riêng của trang này. */
const LOGIN_ERRORS = {
  FORBIDDEN: {
    title: 'Đây là tài khoản quản trị',
    text: 'Tài khoản quản trị đăng nhập ở trang riêng dành cho nhóm vận hành.',
  },
} satisfies Record<string, FriendlyError>;

/** Đổi a/b mỗi lần bấm gửi: lỗi hiện ra rung nhẹ lại từ đầu (AuthLayout.module.css). */
function shakeKey(attempt: number): 'a' | 'b' | undefined {
  return attempt === 0 ? undefined : attempt % 2 === 1 ? 'a' : 'b';
}

/**
 * /login — Đăng nhập và tạo tài khoản (F41, F48, F58): một thẻ có hai tab Đăng nhập / Tạo tài khoản, quên mật
 * khẩu và đặt mật khẩu mới (link trong thư mở /login?reset=<token>). Đăng nhập hoặc tạo tài khoản xong thì làm
 * mới phiên và quay lại safeNextPath(?next=) hoặc Trang chủ. Giao diện theo prototype LoginGold.dc.html: tường
 * poster phim phủ cả trang, thẻ kính mờ, luôn nền tối.
 */
export function LoginPage() {
  usePageTitle('Đăng nhập');
  const [searchParams, setSearchParams] = useSearchParams();
  const resetToken = searchParams.get(RESET_PARAM);
  const nextPath = safeNextPath(searchParams.get(NEXT_PARAM), 'user');
  const me = useQuery(meQuery());
  const packs = useQuery({ ...packsQuery(), select: (body) => body.pricing?.signup_bonus });
  const bonus = typeof packs.data === 'number' ? packs.data : DEFAULT_SIGNUP_BONUS;

  const [view, setView] = useState<View>(() =>
    resetToken ? 'reset' : searchParams.get(TAB_PARAM) === 'signup' ? 'signup' : 'login',
  );
  const [loginEmail, setLoginEmail] = useState('');
  const [forgotEmail, setForgotEmail] = useState('');
  const [resetDone, setResetDone] = useState(false);

  // Đã đăng nhập (trừ khi đang mở link đặt lại mật khẩu): vào thẳng trang cần tới.
  if (me.data && !resetToken) return <Navigate to={nextPath} replace />;

  const openForgot = (email: string) => {
    setForgotEmail(email.trim());
    setView('forgot');
  };
  const backToLogin = () => {
    setView('login');
    if (resetToken) {
      setSearchParams(
        (prev) => {
          const params = new URLSearchParams(prev);
          params.delete(RESET_PARAM);
          return params;
        },
        { replace: true },
      );
    }
  };

  const showTabs = view === 'login' || view === 'signup';
  const title = {
    login: 'Chào mừng bạn trở lại',
    signup: 'Tạo tài khoản miễn phí',
    forgot: 'Đặt lại mật khẩu',
    sent: 'Bạn kiểm tra email nhé',
    reset: 'Đặt mật khẩu mới',
  }[view];

  return (
    <AuthLayout
      labelledBy="auth-title"
      aside={
        <>
          <BrandLogo to={paths.landing} />
          <AuthLead>
            Phim Tây, phim Trung giờ <AuthLeadMark>nói tiếng Việt</AuthLeadMark> ngon ơ 🎬
          </AuthLead>
          <AuthSub>Thả video vào là có bản lồng tiếng, giọng từng nhân vật vẫn giữ nguyên vibe. Xem phim thôi, khỏi dò phụ đề!</AuthSub>
        </>
      }
    >
      {showTabs ? (
        <div
          role="group"
          aria-label="Đăng nhập hoặc tạo tài khoản"
          className={classes.tabs}
          data-active={view === 'signup' ? 'signup' : 'login'}
        >
          <span aria-hidden="true" className={classes.tabIndicator} />
          <button
            type="button"
            className={classes.tab}
            aria-pressed={view === 'login'}
            onClick={() => setView('login')}
          >
            Đăng nhập
          </button>
          <button
            type="button"
            className={classes.tab}
            aria-pressed={view === 'signup'}
            onClick={() => setView('signup')}
          >
            Tạo tài khoản
          </button>
        </div>
      ) : null}
      {view === 'forgot' || view === 'reset' ? (
        <UnstyledButton className={classes.back} onClick={backToLogin}>
          <ChevronLeft />
          Quay lại đăng nhập
        </UnstyledButton>
      ) : null}

      <AuthTitle id="auth-title">{title}</AuthTitle>

      {view === 'login' ? (
        <LoginForm
          email={loginEmail}
          onEmailChange={setLoginEmail}
          bonus={bonus}
          resetDone={resetDone}
          nextPath={nextPath}
          onForgot={() => openForgot(loginEmail)}
          onSignup={() => setView('signup')}
        />
      ) : null}
      {view === 'signup' ? (
        <SignupForm
          bonus={bonus}
          nextPath={nextPath}
          onLoginWithEmail={(email) => {
            setLoginEmail(email);
            setView('login');
          }}
        />
      ) : null}
      {view === 'forgot' ? (
        <ForgotForm
          email={forgotEmail}
          onEmailChange={setForgotEmail}
          onSent={() => setView('sent')}
        />
      ) : null}
      {view === 'sent' ? (
        <ForgotSent
          email={forgotEmail}
          onBack={backToLogin}
          onOtherEmail={() => setView('forgot')}
        />
      ) : null}
      {view === 'reset' && resetToken ? (
        <ResetForm
          token={resetToken}
          onDone={() => {
            setResetDone(true);
            backToLogin();
          }}
          onRequestNew={() => openForgot('')}
        />
      ) : null}
    </AuthLayout>
  );
}

/* ------------------------------------------------------------------ Biểu tượng riêng của trang */

function ChevronLeft() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M15 6l-6 6 6 6" />
    </svg>
  );
}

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

function LockIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
      <rect x="5" y="11" width="14" height="9" rx="2" />
      <path d="M8 11V8a4 4 0 0 1 8 0v3" />
    </svg>
  );
}

function RefreshIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M20 11a8 8 0 1 0-2.3 5.7" />
      <path d="M20 4v7h-7" />
    </svg>
  );
}

function ExpiredIcon() {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5l3 2" />
    </svg>
  );
}

/* ------------------------------------------------------------------ Ô mật khẩu */

interface PasswordFieldProps {
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  autoComplete: 'current-password' | 'new-password';
  disabled: boolean;
  error?: ReactNode;
  /** Thanh độ mạnh hoặc gợi ý nằm ngay dưới ô (aria-describedby). */
  below?: ReactNode;
  belowId?: string;
  /** Nút cạnh nhãn (Quên mật khẩu?). */
  labelAside?: ReactNode;
}

/** Ô mật khẩu có nút Hiện mật khẩu và cảnh báo Caps Lock, giống nhau ở mọi form của trang. */
function PasswordField({
  id,
  label,
  value,
  onChange,
  autoComplete,
  disabled,
  error,
  below,
  belowId,
  labelAside,
}: PasswordFieldProps) {
  const [shown, setShown] = useState(false);
  const [caps, setCaps] = useState(false);
  const capsId = `${id}-caps`;
  const checkCaps = (event: KeyboardEvent<HTMLInputElement>) => {
    setCaps(event.getModifierState('CapsLock'));
  };
  const describedBy = [belowId, error ? `${id}-error` : null, caps ? capsId : null].filter(Boolean).join(' ');
  return (
    <div className={classes.field}>
      <div className={classes.labelRow}>
        <label htmlFor={id} className={classes.label}>
          {label}
        </label>
        {labelAside}
      </div>
      <TextInput
        id={id}
        size="lg"
        type={shown ? 'text' : 'password'}
        autoComplete={autoComplete}
        value={value}
        onChange={(event) => onChange(event.currentTarget.value)}
        onKeyUp={checkCaps}
        onKeyDown={checkCaps}
        disabled={disabled}
        error={error}
        errorProps={{ role: 'alert' }}
        aria-describedby={describedBy || undefined}
        rightSectionWidth={56}
        rightSectionPointerEvents="all"
        rightSection={
          <UnstyledButton
            className={classes.eye}
            aria-label="Hiện mật khẩu"
            aria-pressed={shown}
            aria-controls={id}
            onClick={() => setShown((value) => !value)}
          >
            <EyeIcon off={shown} />
          </UnstyledButton>
        }
        inputWrapperOrder={['input', 'error']}
      />
      {below}
      {caps ? (
        <span id={capsId} className={classes.caps}>
          <WarningIcon />
          Phím viết hoa (Caps Lock) đang bật.
        </span>
      ) : null}
    </div>
  );
}

function StrengthMeter({ id, password }: { id: string; password: string }) {
  const strength = passwordStrength(password);
  return (
    <div id={id} className={classes.meter} data-level={strength.level}>
      {strength.level > 0 ? (
        <>
          <span className={classes.meterLabel}>{strength.label}</span>
          <span aria-hidden="true" className={classes.meterBars}>
            {[1, 2, 3].map((bar) => (
              <span key={bar} className={classes.meterBar} data-on={bar <= strength.level || undefined}>
                <i />
              </span>
            ))}
          </span>
        </>
      ) : null}
      <span className={classes.meterHint}>{strength.hint}</span>
    </div>
  );
}

/** Nút chính của form: bình thường, đang chờ máy chủ (vòng xoay) hoặc đang tạm dừng (ổ khoá). */
function SubmitButton({
  state,
  busyLabel,
  children,
}: {
  state: 'idle' | 'busy' | 'locked';
  busyLabel: string;
  children: ReactNode;
}) {
  return (
    <Button
      type="submit"
      size="lg"
      fullWidth
      data-state={state}
      disabled={state !== 'idle'}
      leftSection={state === 'busy' ? <AuthSpinner /> : state === 'locked' ? <LockIcon /> : undefined}
    >
      {state === 'busy' ? busyLabel : children}
    </Button>
  );
}

function FormError({ error }: { error: FriendlyError | null }) {
  if (!error) return null;
  return (
    <AuthNotice tone="danger" role="alert" title={error.title}>
      {error.text}
    </AuthNotice>
  );
}

/* ------------------------------------------------------------------ Đăng nhập */

interface LoginFormProps {
  email: string;
  onEmailChange: (value: string) => void;
  bonus: number;
  resetDone: boolean;
  nextPath: string;
  onForgot: () => void;
  onSignup: () => void;
}

interface LockState {
  until: number;
  total: number;
}

function LoginForm({ email, onEmailChange, bonus, resetDone, nextPath, onForgot, onSignup }: LoginFormProps) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [password, setPassword] = useState('');
  const [remember, setRemember] = useState(true);
  const [emailErr, setEmailErr] = useState('');
  const [passwordErr, setPasswordErr] = useState<'' | 'empty' | 'wrong'>('');
  const [formError, setFormError] = useState<FriendlyError | null>(null);
  const [lock, setLock] = useState<LockState | null>(null);
  const [lockEnded, setLockEnded] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const now = useNow(1000, lock !== null);
  const left = lock ? Math.min(lock.total, secondsLeft(lock.until, now)) : 0;
  const locked = lock !== null && left > 0;
  // Hết giờ chờ: bỏ khoá và báo có thể đăng nhập lại (nút Đăng nhập tự mở lại).
  if (lock !== null && !locked) {
    setLock(null);
    setLockEnded(true);
  }

  const mutation = useMutation({
    mutationFn: login,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: qk.auth.me() });
      navigate(nextPath, { replace: true });
    },
    onError: (error) => {
      if (hasErrorCode(error, 'INVALID_CREDENTIALS')) {
        setPasswordErr('wrong');
      } else if (hasErrorCode(error, 'RATE_LIMITED')) {
        const total = lockSeconds(error);
        setLock({ until: Date.now() + total * 1000, total });
      } else {
        setFormError(friendlyError(error, LOGIN_ERRORS));
      }
    },
  });
  const checking = mutation.isPending || mutation.isSuccess;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (locked || checking) return;
    const nextEmailErr = emailError(email, 'Bạn nhập email để đăng nhập nhé.');
    const nextPasswordErr = password === '' ? 'empty' : '';
    setAttempt((n) => n + 1);
    setEmailErr(nextEmailErr);
    setPasswordErr(nextPasswordErr);
    setFormError(null);
    setLockEnded(false);
    if (nextEmailErr || nextPasswordErr) return;
    mutation.mutate({ email: email.trim(), password, remember_me: remember });
  };

  const passwordMessage =
    passwordErr === 'wrong' ? (
      <span className={classes.errorStack}>
        <span>Email hoặc mật khẩu chưa đúng. Bạn kiểm tra lại rồi thử lần nữa.</span>
        <span className={classes.tip}>
          Mẹo: bạn để ý phím viết hoa (Caps Lock) và bộ gõ tiếng Việt khi nhập mật khẩu.
        </span>
      </span>
    ) : passwordErr === 'empty' ? (
      'Bạn nhập mật khẩu để đăng nhập nhé.'
    ) : undefined;

  const wait = formatWait(lock?.total ?? 60);
  const note = locked
    ? `Nút Đăng nhập tự mở lại khi hết ${wait} chờ.`
    : checking
      ? 'Đang kiểm tra mật khẩu của bạn.'
      : '';

  return (
    <div className={classes.block}>
      <form className={classes.form} onSubmit={submit} noValidate data-shake={shakeKey(attempt)}>
        {lock && locked ? (
          <AuthNotice tone="warning" role="alert" icon={<AuthClockIcon />} title="Bạn đợi một chút rồi thử lại nhé">
            <span>
              Mật khẩu chưa đúng 3 lần liên tiếp nên hệ thống tạm dừng đăng nhập {wait} để giữ an toàn cho tài khoản
              của bạn.
            </span>
            <AuthLockBar left={left} total={lock.total} />
            <UnstyledButton className={classes.lockForgot} onClick={onForgot}>
              Quên mật khẩu? Đặt lại bằng email
            </UnstyledButton>
          </AuthNotice>
        ) : null}
        {lockEnded && !locked && !checking ? (
          <AuthNotice tone="success" title="Bạn có thể đăng nhập lại">
            Nếu chưa nhớ ra mật khẩu, bạn bấm “Quên mật khẩu?” để đặt lại bằng email.
          </AuthNotice>
        ) : null}
        {resetDone && !lockEnded && !locked ? (
          <AuthNotice tone="success" title="Đã đặt mật khẩu mới">
            Bạn đăng nhập bằng mật khẩu mới nhé.
          </AuthNotice>
        ) : null}
        <FormError error={formError} />

        <TextInput
          id="login-email"
          size="lg"
          label="Email"
          type="email"
          autoComplete="email"
          placeholder="ten@example.com"
          value={email}
          onChange={(event) => {
            onEmailChange(event.currentTarget.value);
            setEmailErr('');
          }}
          disabled={checking}
          error={emailErr || undefined}
          errorProps={{ role: 'alert' }}
        />

        <PasswordField
          id="login-pass"
          label="Mật khẩu"
          value={password}
          onChange={(value) => {
            setPassword(value);
            setPasswordErr('');
          }}
          autoComplete="current-password"
          disabled={checking}
          error={passwordMessage}
          labelAside={
            <UnstyledButton className={classes.forgotLink} onClick={onForgot}>
              Quên mật khẩu?
            </UnstyledButton>
          }
        />

        <Checkbox
          className={classes.remember}
          label="Ghi nhớ tôi trên máy này trong 7 ngày"
          checked={remember}
          onChange={(event) => setRemember(event.currentTarget.checked)}
          vars={() => ({ root: { '--checkbox-size': '22px' } })}
          description={
            remember
              ? undefined
              : 'Bạn sẽ cần đăng nhập lại mỗi khi mở lại trình duyệt. Cách này hợp khi bạn dùng máy chung.'
          }
        />

        <div className={classes.actions}>
          <SubmitButton state={locked ? 'locked' : checking ? 'busy' : 'idle'} busyLabel="Đang kiểm tra…">
            Đăng nhập
          </SubmitButton>
          <p aria-live="polite" className={classes.note}>
            {note}
          </p>
        </div>
      </form>

      <div role="separator" className={classes.separator} />
      <div className={classes.switchRow}>
        <span>Chưa có tài khoản?</span>
        <UnstyledButton className={classes.switchLink} onClick={onSignup}>
          Tạo tài khoản miễn phí
          <span className={classes.bonusBadge}>Tặng {bonus} credit</span>
        </UnstyledButton>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ Tạo tài khoản */

interface SignupFormProps {
  bonus: number;
  nextPath: string;
  onLoginWithEmail: (email: string) => void;
}

function SignupForm({ bonus, nextPath, onLoginWithEmail }: SignupFormProps) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const agreeErrorId = useId();
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [agree, setAgree] = useState(false);
  const [tried, setTried] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [taken, setTaken] = useState(false);
  const [serverPasswordErr, setServerPasswordErr] = useState('');
  const [serverNameErr, setServerNameErr] = useState('');
  const [formError, setFormError] = useState<FriendlyError | null>(null);

  const mutation = useMutation({
    mutationFn: register,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: qk.auth.me() });
      navigate(nextPath, { replace: true });
    },
    onError: (error, variables) => {
      if (hasErrorCode(error, 'EMAIL_TAKEN')) {
        setTaken(true);
      } else if (hasErrorCode(error, 'WEAK_PASSWORD')) {
        setServerPasswordErr(weakPasswordMessage(variables.password));
      } else if (hasErrorCode(error, 'VALIDATION_ERROR') && error.field === 'display_name') {
        setServerNameErr(`Tên dài tối đa ${MAX_DISPLAY_NAME} ký tự.`);
      } else {
        setFormError(friendlyError(error));
      }
    },
  });
  const checking = mutation.isPending || mutation.isSuccess;

  const trimmedName = name.trim();
  const nameErr =
    serverNameErr ||
    (tried && trimmedName === ''
      ? 'Bạn nhập tên để hiện trên tài khoản nhé.'
      : tried && trimmedName.length > MAX_DISPLAY_NAME
        ? `Tên dài tối đa ${MAX_DISPLAY_NAME} ký tự.`
        : '');
  const emailErr = taken ? 'Email này đã có tài khoản.' : tried ? emailError(email, 'Bạn nhập email để tạo tài khoản nhé.') : '';
  const passwordErr = serverPasswordErr || (tried ? newPasswordError(password) : '');
  const agreeErr = tried && !agree ? 'Bạn cần đồng ý với điều khoản.' : '';
  const formOk =
    trimmedName !== '' &&
    trimmedName.length <= MAX_DISPLAY_NAME &&
    isValidEmail(email) &&
    newPasswordError(password) === '' &&
    agree;
  const note = checking
    ? 'Đang kiểm tra email của bạn.'
    : formOk && !taken
      ? `Sau khi tạo, bạn vào thẳng trang lồng tiếng với ${bonus} credit trong tài khoản.`
      : '';

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (checking) return;
    setTried(true);
    setAttempt((n) => n + 1);
    setFormError(null);
    if (!formOk || taken) return;
    mutation.mutate({ email: email.trim(), password, display_name: trimmedName, accept_terms: true });
  };

  return (
    <form className={`${classes.form} ${classes.signupForm}`} onSubmit={submit} noValidate data-shake={shakeKey(attempt)}>
      <FormError error={formError} />
      <TextInput
        id="su-name"
        size="lg"
        label="Tên của bạn"
        autoComplete="name"
        placeholder="Ví dụ: Minh Anh"
        value={name}
        onChange={(event) => {
          setName(event.currentTarget.value);
          setServerNameErr('');
        }}
        disabled={checking}
        error={nameErr || undefined}
        errorProps={{ role: 'alert' }}
      />
      <div className={classes.field}>
        <TextInput
          id="su-email"
          size="lg"
          label="Email"
          type="email"
          autoComplete="email"
          placeholder="ten@example.com"
          value={email}
          onChange={(event) => {
            setEmail(event.currentTarget.value);
            setTaken(false);
          }}
          disabled={checking}
          error={emailErr || undefined}
          errorProps={{ role: 'alert' }}
        />
        {taken ? (
          <div className={classes.takenRow}>
            <span>Có thể bạn đã đăng ký trước đây.</span>
            <UnstyledButton className={classes.inlineLink} onClick={() => onLoginWithEmail(email.trim())}>
              Đăng nhập bằng email này
            </UnstyledButton>
          </div>
        ) : null}
      </div>
      <PasswordField
        id="su-pass"
        label="Mật khẩu"
        value={password}
        onChange={(value) => {
          setPassword(value);
          setServerPasswordErr('');
        }}
        autoComplete="new-password"
        disabled={checking}
        error={passwordErr || undefined}
        below={<StrengthMeter id="su-pass-meter" password={password} />}
        belowId="su-pass-meter"
      />
      <div className={classes.agree}>
        <Checkbox
          id="su-agree"
          label="Tôi đồng ý với điều khoản sử dụng"
          checked={agree}
          onChange={(event) => setAgree(event.currentTarget.checked)}
          disabled={checking}
          error={Boolean(agreeErr)}
          aria-invalid={agreeErr ? true : undefined}
          aria-describedby={agreeErr ? agreeErrorId : undefined}
          vars={() => ({ root: { '--checkbox-size': '22px' } })}
        />
        {agreeErr ? (
          <span id={agreeErrorId} role="alert" className={classes.agreeError}>
            {agreeErr}
          </span>
        ) : null}
      </div>
      <div className={classes.actions}>
        <SubmitButton state={checking ? 'busy' : 'idle'} busyLabel="Đang tạo tài khoản…">
          Tạo tài khoản
        </SubmitButton>
        <p aria-live="polite" className={classes.note}>
          {note}
        </p>
      </div>
    </form>
  );
}

/* ------------------------------------------------------------------ Quên mật khẩu */

interface ForgotFormProps {
  email: string;
  onEmailChange: (value: string) => void;
  onSent: () => void;
}

function ForgotForm({ email, onEmailChange, onSent }: ForgotFormProps) {
  const [tried, setTried] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [formError, setFormError] = useState<FriendlyError | null>(null);
  const mutation = useMutation({
    mutationFn: requestPasswordReset,
    onSuccess: onSent,
    onError: (error) => setFormError(friendlyError(error)),
  });
  const error = tried ? emailError(email, 'Bạn nhập email đã dùng để đăng nhập nhé.') : '';

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (mutation.isPending) return;
    setTried(true);
    setAttempt((n) => n + 1);
    setFormError(null);
    if (!isValidEmail(email)) return;
    mutation.mutate(email.trim());
  };

  return (
    <form className={classes.form} onSubmit={submit} noValidate data-shake={shakeKey(attempt)}>
      <FormError error={formError} />
      <TextInput
        id="forgot-email"
        size="lg"
        label="Email của bạn"
        type="email"
        autoComplete="email"
        placeholder="ten@example.com"
        value={email}
        onChange={(event) => {
          onEmailChange(event.currentTarget.value);
          setTried(false);
        }}
        disabled={mutation.isPending}
        error={error || undefined}
        errorProps={{ role: 'alert' }}
        description={error ? undefined : 'Link đặt lại mật khẩu dùng được trong 30 phút.'}
        inputWrapperOrder={['label', 'input', 'description', 'error']}
      />
      <SubmitButton state={mutation.isPending ? 'busy' : 'idle'} busyLabel="Đang gửi…">
        Gửi link đặt lại mật khẩu
      </SubmitButton>
    </form>
  );
}

function ForgotSent({ email, onBack, onOtherEmail }: { email: string; onBack: () => void; onOtherEmail: () => void }) {
  const [resent, setResent] = useState(false);
  const [formError, setFormError] = useState<FriendlyError | null>(null);
  const mutation = useMutation({
    mutationFn: requestPasswordReset,
    onSuccess: () => setResent(true),
    onError: (error) => setFormError(friendlyError(error)),
  });
  return (
    <div className={classes.form}>
      <AuthNotice tone="success" title={`Đã gửi link tới ${email}`}>
        <span>
          Bạn mở email và bấm vào link trong vòng 30 phút nhé. Không thấy thư thì bạn xem thêm trong mục Thư rác.
        </span>
        {resent && !mutation.isPending ? (
          <span className={classes.resent}>Đã gửi lại một link mới. Link cũ không còn dùng được.</span>
        ) : null}
      </AuthNotice>
      <FormError error={formError} />
      <Button size="lg" fullWidth onClick={onBack}>
        Quay lại đăng nhập
      </Button>
      <div className={classes.sentLinks}>
        <Button
          variant="subtle"
          disabled={mutation.isPending}
          leftSection={mutation.isPending ? <AuthSpinner small /> : <RefreshIcon />}
          onClick={() => {
            setResent(false);
            setFormError(null);
            mutation.mutate(email);
          }}
        >
          {mutation.isPending ? 'Đang gửi lại…' : 'Gửi lại link'}
        </Button>
        <Button variant="subtle" onClick={onOtherEmail}>
          Dùng email khác
        </Button>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ Đặt mật khẩu mới (link trong thư) */

function ResetForm({
  token,
  onDone,
  onRequestNew,
}: {
  token: string;
  onDone: () => void;
  onRequestNew: () => void;
}) {
  const [password, setPassword] = useState('');
  const [tried, setTried] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [serverErr, setServerErr] = useState('');
  const [formError, setFormError] = useState<FriendlyError | null>(null);
  const [expired, setExpired] = useState(false);
  const mutation = useMutation({
    mutationFn: (value: string) => confirmPasswordReset(token, value),
    onSuccess: onDone,
    onError: (error, value) => {
      if (hasErrorCode(error, 'TOKEN_INVALID')) setExpired(true);
      else if (hasErrorCode(error, 'WEAK_PASSWORD')) setServerErr(weakPasswordMessage(value));
      else setFormError(friendlyError(error));
    },
  });
  const error = serverErr || (tried ? newPasswordError(password) : '');

  if (expired) {
    return (
      <div className={classes.form}>
        <AuthNotice tone="danger" role="alert" shake icon={<ExpiredIcon />} title="Link đặt lại mật khẩu đã hết hạn">
          Mỗi link chỉ dùng được một lần trong 30 phút. Bạn gửi link mới nhé.
        </AuthNotice>
        <Button size="lg" fullWidth onClick={onRequestNew}>
          Gửi link mới
        </Button>
      </div>
    );
  }

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (mutation.isPending) return;
    setTried(true);
    setAttempt((n) => n + 1);
    setFormError(null);
    if (newPasswordError(password)) return;
    mutation.mutate(password);
  };

  return (
    <form className={classes.form} onSubmit={submit} noValidate data-shake={shakeKey(attempt)}>
      <FormError error={formError} />
      <PasswordField
        id="reset-pass"
        label="Mật khẩu mới"
        value={password}
        onChange={(value) => {
          setPassword(value);
          setServerErr('');
        }}
        autoComplete="new-password"
        disabled={mutation.isPending}
        error={error || undefined}
        below={<StrengthMeter id="reset-pass-meter" password={password} />}
        belowId="reset-pass-meter"
      />
      <SubmitButton state={mutation.isPending ? 'busy' : 'idle'} busyLabel="Đang lưu…">
        Lưu mật khẩu mới
      </SubmitButton>
    </form>
  );
}
