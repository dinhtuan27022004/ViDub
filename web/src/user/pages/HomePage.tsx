import { useEffect, useRef, useState, type MouseEvent, type ReactNode } from 'react';
import { Link } from 'react-router-dom';

import {
  IconChevronRight,
  IconDownload,
  IconPause,
  IconPlay,
  IconSpeaker,
  IconSplitAudio,
  IconSubtitles,
  IconTimer,
  IconTranslate,
} from '@/shared/components/icons';
import { Logo } from '@/shared/components/Logo';
import { formatDuration } from '@/shared/format';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { paths } from '@/shared/routes';

import {
  DEMO_CLIP_SECONDS,
  DEMOS,
  demoLineAt,
  demoVideoUrl,
  type Demo,
  type DemoMode,
} from './homeDemo';
import classes from './HomePage.module.css';
import { signupPath } from './loginForm';

/** Bộ khảo sát giọng lồng tiếng đang mở (đổi bằng VITE_MOS_SET_ID khi dựng bản build). */
const envSurveySet: unknown = import.meta.env.VITE_MOS_SET_ID;
const SURVEY_SET_ID = typeof envSurveySet === 'string' && envSurveySet !== '' ? envSurveySet : 'set_4m8q2x7c';

const TRY_PATH = signupPath(paths.login);

interface Feature {
  title: string;
  text: string;
  icon: ReactNode;
}

const FEATURES: readonly Feature[] = [
  {
    title: 'Tách lời thoại khỏi nhạc nền',
    text: 'Giữ nguyên nhạc và tiếng động của phim.',
    icon: <IconSplitAudio size={22} />,
  },
  {
    title: 'Dịch theo ngữ cảnh',
    text: 'Dịch cả đoạn hội thoại, câu dịch vừa với lúc nhân vật nói.',
    icon: <IconTranslate size={22} />,
  },
  {
    title: 'Giữ giọng từng nhân vật',
    text: 'Mỗi nhân vật có giọng Việt riêng, gần với giọng gốc.',
    icon: <IconSpeaker size={22} />,
  },
  {
    title: 'Khớp thời lượng',
    text: 'Giọng Việt bắt đầu và kết thúc đúng lúc nhân vật nói.',
    icon: <IconTimer size={22} />,
  },
  {
    title: 'Sửa phụ đề trước khi lồng',
    text: 'Xem lại từng câu, sửa chữ và nghe thử ngay.',
    icon: <IconSubtitles size={22} />,
  },
  {
    title: 'Tải về đủ bộ',
    text: 'Video lồng tiếng, phụ đề và file âm thanh.',
    icon: <IconDownload size={22} />,
  },
];

const SECTION_IDS = { hero: 'view-hero', features: 'view-features', demo: 'view-demo' } as const;

/** Cuộn mượt tới một phần của trang (liên kết trên thanh đầu trang, nút Demo). */
function scrollToSection(id: string, event?: MouseEvent) {
  const target = document.getElementById(id);
  if (!target) return;
  event?.preventDefault();
  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  target.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
}

/**
 * / — Trang giới thiệu công khai (F71): giới thiệu lồng tiếng Việt cho phim tiếng Anh và tiếng Trung, nút Dùng thử,
 * 6 thẻ chức năng, video demo 3 phim mẫu chuyển được tiếng Việt và tiếng gốc, lời mời cuối trang. Trang tĩnh,
 * không gọi API (prototype Home.dc.html); người đã đăng nhập bấm Dùng thử thì /login tự chuyển vào Trang chủ.
 */
export function HomePage() {
  usePageTitle(null);
  return (
    <div className={classes.page}>
      <header className={classes.header}>
        <div className={classes.headerInner}>
          <Logo to={paths.landing} />
          <nav aria-label="Trang giới thiệu" className={classes.nav}>
            <a href={`#${SECTION_IDS.hero}`} onClick={(e) => scrollToSection(SECTION_IDS.hero, e)}>
              Giới thiệu
            </a>
            <a href={`#${SECTION_IDS.features}`} onClick={(e) => scrollToSection(SECTION_IDS.features, e)}>
              Chức năng
            </a>
            <a href={`#${SECTION_IDS.demo}`} onClick={(e) => scrollToSection(SECTION_IDS.demo, e)}>
              Video demo
            </a>
          </nav>
          <div className={classes.headerActions}>
            <Link to={paths.login} className={classes.headerLogin}>
              Đăng nhập
            </Link>
            <Link to={TRY_PATH} className={classes.headerTry}>
              Dùng thử
            </Link>
          </div>
        </div>
      </header>

      <main className={classes.main}>
        <section id={SECTION_IDS.hero} aria-labelledby="hero-title" className={classes.hero}>
          <div className={classes.heroInner}>
            <div className={classes.heroText}>
              <h1 id="hero-title" className={classes.heroTitle}>
                Lồng tiếng Việt cho phim tiếng Anh và tiếng Trung
              </h1>
              <p className={classes.heroLead}>
                Tải video lên, hệ thống dịch lời thoại và đọc lại bằng giọng Việt, giữ chất giọng của từng nhân vật.
              </p>
              <div className={classes.heroActions}>
                <Link to={TRY_PATH} className={classes.heroPrimary}>
                  <span>Dùng thử</span>
                  <IconChevronRight strokeWidth={2} />
                </Link>
                <button
                  type="button"
                  className={classes.heroSecondary}
                  onClick={() => scrollToSection(SECTION_IDS.demo)}
                >
                  <IconPlay size={16} />
                  <span>Demo</span>
                </button>
              </div>
              <p className={classes.heroNote}>Đăng kí ngay để nhận được 10 credit miễn phí!</p>
            </div>

            <button
              type="button"
              aria-label="Xem video demo"
              className={`${classes.heroVisual} vd-on-dark`}
              onClick={() => scrollToSection(SECTION_IDS.demo)}
            >
              <IllustratedFrame
                bg={DEMOS[0]?.bg}
                panel={DEMOS[0]?.panel}
                label="Khung hình minh hoạ: hai nhân vật trong phòng khách buổi tối"
                window
              />
              <span className={classes.frameTag}>Khung hình minh hoạ</span>
              <span className={classes.frameWho}>
                <span aria-hidden="true" className={classes.whoDot} style={{ background: 'var(--vd-color-primary-on-dark)' }} />
                Lão Trương · giọng Việt
              </span>
              <span className={classes.subtitles}>
                <span lang="zh" className={classes.subSmall}>
                  你怎么现在才来？
                </span>
                <span className={classes.subBig}>Sao giờ anh mới tới?</span>
              </span>
              <span aria-hidden="true" className={classes.heroPlay}>
                <IconPlay size={26} />
              </span>
            </button>
          </div>
        </section>

        <section id={SECTION_IDS.features} aria-labelledby="feat-title" className={classes.features}>
          <div className={classes.featuresInner}>
            <h2 id="feat-title" className={classes.sectionTitle}>
              Chúng tôi có thể làm gì ?
            </h2>
            <ul className={classes.featureGrid}>
              {FEATURES.map((feature) => (
                <li key={feature.title} className={classes.featureCard}>
                  <span aria-hidden="true" className={classes.featureIcon}>
                    {feature.icon}
                  </span>
                  <h3 className={classes.featureTitle}>{feature.title}</h3>
                  <p className={classes.featureText}>{feature.text}</p>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section id={SECTION_IDS.demo} aria-labelledby="demo-title" className={classes.demo}>
          <div className={classes.demoInner}>
            <h2 id="demo-title" className={classes.sectionTitle}>
              Video demo
            </h2>
            <DemoSection />
          </div>
        </section>

        <section aria-labelledby="cta-title" className={`${classes.cta} vd-on-dark`}>
          <div className={classes.ctaInner}>
            <h2 id="cta-title" className={classes.ctaTitle}>
              Lồng tiếng video đầu tiên của bạn
            </h2>
            <Link to={TRY_PATH} className={classes.ctaButton}>
              Dùng thử miễn phí
              <IconChevronRight strokeWidth={2} />
            </Link>
          </div>
        </section>
      </main>

      <footer className={classes.footer}>
        <div className={classes.footerInner}>
          <span>Lồng Tiếng Việt</span>
          <Link to={paths.mos(SURVEY_SET_ID)} className={classes.footerLink}>
            Tham gia khảo sát giọng lồng tiếng
          </Link>
        </div>
      </footer>
    </div>
  );
}

/* ------------------------------------------------------------------ Khung hình minh hoạ */

function IllustratedFrame({
  bg,
  panel,
  label,
  window: withWindow = false,
}: {
  bg: string | undefined;
  panel: string | undefined;
  label: string;
  /** Kẻ ô cửa sổ (khung lớn ở phần giới thiệu). */
  window?: boolean;
}) {
  return (
    <svg viewBox="0 0 1280 720" role="img" aria-label={label} className={classes.frame}>
      <rect width="1280" height="720" style={{ fill: bg }} />
      <rect x="770" y="90" width="360" height="250" rx="6" style={{ fill: panel }} />
      {withWindow ? <path d="M770 215h360M950 90v250" className={classes.frameMullion} strokeWidth="6" /> : null}
      <rect y="560" width="1280" height="160" className={classes.frameFloor} />
      <circle cx="420" cy="300" r="62" className={classes.frameFigureA} />
      <path d="M300 560c0-120 54-190 120-190s120 70 120 190z" className={classes.frameFigureA} />
      <circle cx="880" cy="332" r="54" className={classes.frameFigureB} />
      <path d="M780 560c0-104 45-168 100-168s100 64 100 168z" className={classes.frameFigureB} />
    </svg>
  );
}

function DemoThumb({ demo }: { demo: Demo }) {
  return (
    <span aria-hidden="true" className={classes.thumb} style={{ background: demo.bg }}>
      <svg viewBox="0 0 160 90" width="96" height="54" className={classes.thumbSvg}>
        <rect x="96" y="12" width="45" height="31" rx="2" style={{ fill: demo.panel }} />
        <circle cx="52" cy="38" r="8" className={classes.frameFigureA} />
        <path d="M37 70c0-15 7-24 15-24s15 9 15 24z" className={classes.frameFigureA} />
        <circle cx="110" cy="42" r="7" className={classes.frameFigureB} />
        <path d="M97 70c0-13 6-21 13-21s13 8 13 21z" className={classes.frameFigureB} />
      </svg>
      <span className={`${classes.thumbLength} vd-mono`}>{demo.length}</span>
    </span>
  );
}

/* ------------------------------------------------------------------ Video demo */

/**
 * Trình phát demo: một khung, chọn phim mẫu, chuyển Tiếng Việt / Tiếng gốc mà vẫn ở cùng giây. Bấm phát thì thử
 * nạp file video tĩnh của phim mẫu; chưa có file (hoặc trình duyệt không phát được) thì phát đoạn minh hoạ 24 giây
 * trên khung hình vẽ sẵn kèm phụ đề.
 */
function DemoSection() {
  const firstDemo = DEMOS[0];
  const [demoKey, setDemoKey] = useState(firstDemo?.key ?? '');
  const [mode, setMode] = useState<DemoMode>('vi');
  const [playing, setPlaying] = useState(false);
  const [t, setT] = useState(0);
  /** Người xem đã bấm phát phim này: lúc đó mới nạp file video. */
  const [activated, setActivated] = useState(false);
  /** File video không nạp được (theo URL). */
  const [missing, setMissing] = useState<Readonly<Record<string, true>>>({});
  const [ready, setReady] = useState(false);
  const [duration, setDuration] = useState<number | null>(null);
  const videoRef = useRef<HTMLVideoElement>(null);

  const demo = DEMOS.find((item) => item.key === demoKey) ?? firstDemo;
  const src = demo ? demoVideoUrl(demo, mode) : '';
  const useVideo = activated && !missing[src];
  const real = useVideo && ready;
  const total = real && duration ? duration : DEMO_CLIP_SECONDS;
  const ended = !real && t >= DEMO_CLIP_SECONDS;
  const isPlaying = playing && !ended;

  // Đoạn minh hoạ: đồng hồ giả chạy 0,25 giây một nhịp khi không có video thật.
  useEffect(() => {
    if (!isPlaying || real) return undefined;
    const timer = setInterval(() => setT((prev) => Math.min(DEMO_CLIP_SECONDS, prev + 0.25)), 250);
    return () => clearInterval(timer);
  }, [isPlaying, real]);

  if (!demo) return null;
  const { line, speaker } = demoLineAt(demo, t);
  const vi = mode === 'vi';
  const pct = Math.min(100, Math.round((t / total) * 100));

  const togglePlay = () => {
    const video = videoRef.current;
    if (isPlaying) {
      setPlaying(false);
      video?.pause();
      return;
    }
    if (ended) setT(0);
    setActivated(true);
    setPlaying(true);
    if (real && video) void video.play().catch(() => setPlaying(false));
  };

  const switchMode = (next: DemoMode) => {
    if (next === mode) return;
    setMode(next);
    // Bản kia là một file khác: nạp lại rồi tua tới đúng giây đang xem.
    setReady(false);
  };

  const pick = (key: string) => {
    if (key === demoKey) return;
    videoRef.current?.pause();
    setDemoKey(key);
    setPlaying(false);
    setT(0);
    setActivated(false);
    setReady(false);
    setDuration(null);
  };

  return (
    <div className={classes.demoLayout}>
      <section aria-label={`Trình phát video demo: ${demo.title}`} className={`${classes.player} vd-on-dark`}>
        <div className={classes.stage}>
          <IllustratedFrame bg={demo.bg} panel={demo.panel} label={`Khung hình minh hoạ của ${demo.title}`} />
          {useVideo ? (
            <video
              key={src}
              ref={videoRef}
              src={src}
              preload="auto"
              playsInline
              className={classes.video}
              data-ready={ready || undefined}
              onLoadedMetadata={(event) => {
                const video = event.currentTarget;
                setDuration(Number.isFinite(video.duration) ? video.duration : null);
                if (t > 0 && t < video.duration) video.currentTime = t;
              }}
              onCanPlay={(event) => {
                if (ready) return;
                setReady(true);
                if (playing) void event.currentTarget.play().catch(() => setPlaying(false));
              }}
              onTimeUpdate={(event) => {
                if (ready) setT(event.currentTarget.currentTime);
              }}
              onEnded={() => setPlaying(false)}
              onError={() => {
                setMissing((prev) => ({ ...prev, [src]: true }));
                setReady(false);
              }}
            />
          ) : null}
          {real ? null : (
            <>
              <span className={classes.frameTag}>Khung hình minh hoạ</span>
              <span className={classes.frameWho}>
                <span aria-hidden="true" className={classes.whoDot} style={{ background: speaker.color }} />
                {speaker.name}
                {vi ? ' · giọng Việt' : ' · giọng gốc'}
              </span>
              <div aria-live="polite" className={classes.subtitles}>
                {vi ? (
                  <span lang={demo.langCode} className={classes.subSmall}>
                    {line.orig}
                  </span>
                ) : null}
                <span lang={vi ? 'vi' : demo.langCode} className={classes.subBig}>
                  {vi ? line.vi : line.orig}
                </span>
              </div>
            </>
          )}
        </div>
        <div
          role="progressbar"
          aria-label="Đã xem"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={pct}
          className={classes.progress}
        >
          <div className={classes.progressFill} style={{ width: `${pct}%` }} />
        </div>
        <div className={classes.controls}>
          <button
            type="button"
            className={classes.playButton}
            aria-label={isPlaying ? 'Tạm dừng' : 'Phát đoạn demo'}
            onClick={togglePlay}
          >
            {isPlaying ? <IconPause size={18} /> : <IconPlay size={18} />}
          </button>
          <span className={`${classes.time} vd-mono`}>
            {formatDuration(t)} / {formatDuration(total)}
          </span>
          <span role="group" aria-label="Nghe bản" className={classes.modeGroup}>
            <button
              type="button"
              className={classes.modeButton}
              aria-pressed={vi}
              onClick={() => switchMode('vi')}
            >
              Tiếng Việt
            </button>
            <button
              type="button"
              className={classes.modeButton}
              aria-pressed={!vi}
              onClick={() => switchMode('orig')}
            >
              Tiếng gốc
            </button>
          </span>
        </div>
      </section>

      <div className={classes.demoSide}>
        <ul aria-label="Chọn video demo" className={classes.demoList}>
          {DEMOS.map((item) => (
            <li key={item.key}>
              <button
                type="button"
                className={classes.demoItem}
                aria-pressed={item.key === demo.key}
                onClick={() => pick(item.key)}
              >
                <DemoThumb demo={item} />
                <span className={classes.demoMeta}>
                  <span className={classes.demoTitle}>{item.title}</span>
                  <span className={classes.demoSub}>{item.lang} → Tiếng Việt</span>
                  <span className={classes.demoSub}>{item.kind}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
        <Link to={TRY_PATH} className={classes.demoTry}>
          Thử với video của bạn
        </Link>
      </div>
    </div>
  );
}
