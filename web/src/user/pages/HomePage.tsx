import { useEffect, useRef, useState, type MouseEvent, type ReactNode } from 'react';
import { Link } from 'react-router-dom';

import { BrandLogo } from '@/shared/components/AuthLayout';
import { formatDuration } from '@/shared/format';
import { usePageTitle } from '@/shared/hooks/usePageTitle';
import { paths } from '@/shared/routes';

import {
  DEMO_CLIP_SECONDS,
  DEMOS,
  demoLineAt,
  demoVideoUrl,
  FILM_CREDIT,
  HERO_SLIDES,
  POSTERS,
  PROMO_VIDEO,
  promoPhaseAt,
  STILLS,
  type DemoMode,
  type FilmImage,
} from './homeDemo';
import classes from './HomePage.module.css';
import { signupPath } from './loginForm';

/** Bộ khảo sát giọng lồng tiếng đang mở (đổi bằng VITE_MOS_SET_ID khi dựng bản build). */
const envSurveySet: unknown = import.meta.env.VITE_MOS_SET_ID;
const SURVEY_SET_ID = typeof envSurveySet === 'string' && envSurveySet !== '' ? envSurveySet : 'set_4m8q2x7c';

const TRY_PATH = signupPath(paths.login);

/* ------------------------------------------------------------------ Biểu tượng riêng của trang */

function Glyph({ size = 28, strokeWidth = 2.2, children }: { size?: number; strokeWidth?: number; children: ReactNode }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {children}
    </svg>
  );
}

function ChevronRight() {
  return (
    <span className={classes.chev}>
      <Glyph size={20} strokeWidth={2.6}>
        <path d="M9 6l6 6-6 6" />
      </Glyph>
    </span>
  );
}

/** Tam giác phát nhỏ (nút Demo, khung hình minh hoạ, băng phim). */
function PlayTiny({ size = 12 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false">
      <path d="M7 4l13 8-13 8z" />
    </svg>
  );
}

/** Tam giác phát bo góc (nút phát lớn). */
function PlayRound({ size }: { size: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false">
      <path d="M8 5.5v13a1 1 0 0 0 1.5.86l10.5-6.5a1 1 0 0 0 0-1.72L9.5 4.64A1 1 0 0 0 8 5.5z" />
    </svg>
  );
}

function PauseGlyph({ size }: { size: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false">
      <rect x="6.5" y="5" width="4" height="14" rx="1" />
      <rect x="13.5" y="5" width="4" height="14" rx="1" />
    </svg>
  );
}

/** Bốn vạch sóng âm nhảy theo nhịp: nhân vật đang nói. */
function Wave() {
  return (
    <span aria-hidden="true" className={classes.wave}>
      <span />
      <span />
      <span />
      <span />
    </span>
  );
}

interface Feature {
  title: string;
  text: string;
  icon: ReactNode;
}

const FEATURES: readonly Feature[] = [
  {
    title: 'Tách lời thoại khỏi nhạc nền',
    text: 'Giữ nguyên nhạc và tiếng động của phim.',
    icon: (
      <Glyph>
        <path d="M3 9v6M7 6v12M11 9v6" />
        <path d="M15 12h6M18 9l3 3-3 3" />
      </Glyph>
    ),
  },
  {
    title: 'Dịch theo ngữ cảnh',
    text: 'Dịch cả đoạn hội thoại, câu dịch vừa với lúc nhân vật nói.',
    icon: (
      <Glyph>
        <path d="M4 5h8M8 3v2M6 5c0 4 3 7 6 8M10 5c0 3-2 6-6 8" />
        <path d="M13 21l4-10 4 10M14.5 17.5h5" />
      </Glyph>
    ),
  },
  {
    title: 'Giữ giọng từng nhân vật',
    text: 'Mỗi nhân vật có giọng Việt riêng, gần với giọng gốc.',
    icon: (
      <Glyph>
        <path d="M4 9v6h4l5 4V5L8 9z" />
        <path d="M16.5 8.5a5 5 0 0 1 0 7M19.5 5.5a9 9 0 0 1 0 13" />
      </Glyph>
    ),
  },
  {
    title: 'Khớp thời lượng',
    text: 'Giọng Việt bắt đầu và kết thúc đúng lúc nhân vật nói.',
    icon: (
      <Glyph>
        <circle cx="12" cy="13" r="8" />
        <path d="M12 9v4l2.5 2.5M9 2h6" />
      </Glyph>
    ),
  },
  {
    title: 'Sửa phụ đề trước khi lồng',
    text: 'Xem lại từng câu, sửa chữ và nghe thử ngay.',
    icon: (
      <Glyph>
        <rect x="3" y="5" width="18" height="14" rx="2" />
        <path d="M7 14h4M13 14h4M7 10h10" />
      </Glyph>
    ),
  },
  {
    title: 'Tải về đủ bộ',
    text: 'Video lồng tiếng, phụ đề và file âm thanh.',
    icon: (
      <Glyph>
        <path d="M12 4v11M7 10l5 5 5-5" />
        <path d="M4 19h16" />
      </Glyph>
    ),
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
 * video quảng cáo trước và sau khi lồng tiếng trong khung màn hình, băng phim trượt, 6 thẻ chức năng, video demo 3 phim mẫu chuyển được tiếng Việt và tiếng gốc, lời mời cuối trang.
 * Trang tĩnh, không gọi API (prototype HomeGold.dc.html), luôn nền tối; người đã đăng nhập bấm Dùng thử thì /login
 * tự chuyển vào Trang chủ.
 */
export function HomePage() {
  usePageTitle(null);
  return (
    <div className={classes.page}>
      <header className={classes.header}>
        <div className={classes.headerInner}>
          <BrandLogo to={paths.landing} className={classes.logo} />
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
            <Link to={TRY_PATH} className={`${classes.btn} ${classes.headerTry}`}>
              Dùng thử
            </Link>
          </div>
        </div>
      </header>

      <main>
        <section id={SECTION_IDS.hero} aria-labelledby="hero-title" className={classes.hero}>
          <div aria-hidden="true" className={classes.heroBg}>
            {HERO_SLIDES.map((src) => (
              <div key={src} className={classes.slide} style={{ backgroundImage: `url(${src})` }} />
            ))}
            <div className={classes.heroShade} />
          </div>
          <div className={classes.heroInner}>
            <div className={classes.heroText}>
              <h1 id="hero-title" className={classes.heroTitle}>
                <span className={classes.up}>Lồng tiếng Việt</span>{' '}
                <span className={classes.up}>cho phim tiếng</span>{' '}
                <span className={classes.up}>
                  <span className={classes.gradientText}>Anh và tiếng Trung</span>
                </span>
              </h1>
              <p className={`${classes.heroLead} ${classes.up}`}>
                Tải video lên, hệ thống dịch lời thoại và đọc lại bằng giọng Việt, giữ chất giọng của từng nhân vật.
              </p>
              <div className={`${classes.heroActions} ${classes.up}`}>
                <Link to={TRY_PATH} className={`${classes.btn} ${classes.heroPrimary}`}>
                  Dùng thử
                  <ChevronRight />
                </Link>
                <button type="button" className={classes.glass} onClick={() => scrollToSection(SECTION_IDS.demo)}>
                  <span className={classes.glassPlay}>
                    <PlayTiny size={14} />
                  </span>
                  Demo
                </button>
              </div>
              <p className={`${classes.heroNote} ${classes.up}`}>
                Đăng kí ngay để nhận được <strong>10 credit</strong> miễn phí!
              </p>
            </div>

            <div className={`${classes.heroVisual} ${classes.up}`}>
              <div className={classes.screenWrap}>
                <PromoScreen />
              </div>
            </div>
          </div>
        </section>

        <div aria-hidden="true" className={classes.strips}>
          <FilmStrip films={POSTERS} kind="poster" />
          <FilmStrip films={STILLS} kind="still" />
        </div>

        <section id={SECTION_IDS.features} aria-labelledby="feat-title" className={classes.section}>
          <h2 id="feat-title" className={classes.sectionTitle}>
            Chúng tôi có thể làm gì ?
          </h2>
          <ul className={classes.featureGrid}>
            {FEATURES.map((feature) => (
              <li key={feature.title} className={classes.featureItem}>
                <div className={classes.featureCard}>
                  <span aria-hidden="true" className={classes.featureIcon}>
                    {feature.icon}
                  </span>
                  <h3 className={classes.featureTitle}>{feature.title}</h3>
                  <p className={classes.featureText}>{feature.text}</p>
                </div>
              </li>
            ))}
          </ul>
        </section>

        <section id={SECTION_IDS.demo} aria-labelledby="demo-title" className={classes.section}>
          <h2 id="demo-title" className={classes.sectionTitle}>
            Video demo
          </h2>
          <DemoSection />
        </section>

        <section aria-labelledby="cta-title" className={classes.ctaSection}>
          <div className={classes.cta}>
            <h2 id="cta-title" className={classes.ctaTitle}>
              Lồng tiếng video đầu tiên của bạn
            </h2>
            <Link to={TRY_PATH} className={classes.ctaButton}>
              Dùng thử miễn phí
              <ChevronRight />
            </Link>
          </div>
        </section>
      </main>

      <footer className={classes.footer}>
        <div className={classes.footerInner}>
          <div className={classes.footerRow}>
            <span className={classes.footerBrand}>Lồng Tiếng Việt</span>
            <Link to={paths.mos(SURVEY_SET_ID)} className={classes.footerLink}>
              Tham gia khảo sát giọng lồng tiếng
            </Link>
          </div>
          <span className={classes.credit}>{FILM_CREDIT}</span>
        </div>
      </footer>
    </div>
  );
}

/* ------------------------------------------------------------------ Video quảng cáo trước / sau */

function SoundGlyph({ muted }: { muted: boolean }) {
  return (
    <Glyph size={16} strokeWidth={2.4}>
      <path d="M4 9v6h4l5 4V5L8 9z" />
      {muted ? <path d="M17 9l5 6M22 9l-5 6" /> : <path d="M16.5 8.5a5 5 0 0 1 0 7M19.5 5.5a9 9 0 0 1 0 13" />}
    </Glyph>
  );
}

/**
 * Khung màn hình ở phần giới thiệu phát video ghép bản gốc rồi bản lồng tiếng Việt của cùng một đoạn phim. Tự phát
 * không tiếng và lặp lại (trình duyệt chỉ cho tự phát khi tắt tiếng); người xem bấm "Bật tiếng" thì phát lại từ đầu
 * để nghe bản gốc trước rồi bản Việt. Người chọn giảm chuyển động thì không tự phát.
 */
function PromoScreen() {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(true);
  /** Đã bật tiếng lần nào chưa: lần đầu bật tiếng thì tua về đầu. */
  const [heard, setHeard] = useState(false);
  const [t, setT] = useState(0);
  const [duration, setDuration] = useState<number>(PROMO_VIDEO.duration);

  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    video.muted = true;
    void video.play().catch(() => setPlaying(false));
  }, []);

  const phase = promoPhaseAt(t);
  const pct = duration > 0 ? Math.min(100, (t / duration) * 100) : 0;
  const splitPct = (PROMO_VIDEO.afterStartsAt / duration) * 100;

  const togglePlay = () => {
    const video = videoRef.current;
    if (!video) return;
    if (video.paused) void video.play().catch(() => setPlaying(false));
    else video.pause();
  };

  const toggleSound = () => {
    const video = videoRef.current;
    if (!video) return;
    const next = !video.muted;
    video.muted = next;
    setMuted(next);
    if (!next && !heard) {
      setHeard(true);
      video.currentTime = 0;
    }
    if (!next && video.paused) void video.play().catch(() => setPlaying(false));
  };

  return (
    <div className={`${classes.screen} ${classes.promoScreen}`}>
      <div className={classes.screenBar}>
        <span aria-hidden="true" className={classes.screenDots}>
          <i />
          <i />
          <i />
        </span>
        <span className={classes.frameTag} data-phase={phase}>
          {phase === 'before' ? 'Trước · phim gốc tiếng Trung' : 'Sau · lồng tiếng Việt'}
        </span>
        <span className={classes.grow} />
        <button
          type="button"
          className={`${classes.frameWho} ${classes.soundButton}`}
          aria-pressed={!muted}
          onClick={toggleSound}
        >
          <SoundGlyph muted={muted} />
          {muted ? 'Bật tiếng' : 'Tắt tiếng'}
          {!muted && playing ? <Wave /> : null}
        </button>
      </div>
      <div className={`${classes.screenView} ${classes.promoView}`}>
        <video
          ref={videoRef}
          src={PROMO_VIDEO.src}
          poster={PROMO_VIDEO.poster}
          muted
          loop
          playsInline
          preload="metadata"
          aria-label="Video quảng cáo: một đoạn phim tiếng Trung trước và sau khi lồng tiếng Việt"
          className={classes.promoVideo}
          onClick={togglePlay}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onLoadedMetadata={(event) => {
            const d = event.currentTarget.duration;
            if (Number.isFinite(d) && d > 0) setDuration(d);
          }}
          onTimeUpdate={(event) => setT(event.currentTarget.currentTime)}
        />
        {playing ? null : (
          <button type="button" aria-label="Phát video" className={classes.screenPlay} onClick={togglePlay}>
            <PlayRound size={28} />
          </button>
        )}
      </div>
      <div className={classes.screenControls}>
        <button
          type="button"
          className={classes.screenPi}
          aria-label={playing ? 'Tạm dừng' : 'Phát video'}
          onClick={togglePlay}
        >
          {playing ? <PauseGlyph size={14} /> : <PlayTiny />}
        </button>
        <span aria-hidden="true" className={`${classes.screenTrack} ${classes.promoTrack}`}>
          <span className={classes.promoFill} style={{ width: `${pct}%` }} />
          <i className={classes.promoSplit} style={{ left: `${splitPct}%` }} />
        </span>
        <span className={`${classes.screenTime} vd-mono`}>
          {formatDuration(t)} / {formatDuration(duration)}
        </span>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ Băng phim trượt */

/** Một hàng ảnh phim trượt ngang vô tận (danh sách nhân đôi), dừng lại khi rê chuột. */
function FilmStrip({ films, kind }: { films: readonly FilmImage[]; kind: 'poster' | 'still' }) {
  return (
    <div className={classes.marquee}>
      <div className={classes.track} data-kind={kind}>
        {[...films, ...films].map((film, index) => (
          <div key={index} className={classes.film} data-kind={kind}>
            <img src={film.src} alt="" loading="lazy" decoding="async" />
            <div className={classes.filmOverlay}>
              <strong>{film.title}</strong>
              <span className={classes.filmDot}>
                <PlayTiny />
              </span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ Video demo */

/**
 * Trình phát demo: một khung, chọn phim mẫu, chuyển Tiếng Việt / Tiếng gốc mà vẫn ở cùng giây. Bấm phát thì thử
 * nạp file video tĩnh của phim mẫu; chưa có file (hoặc trình duyệt không phát được) thì phát đoạn minh hoạ 24 giây
 * trên khung hình phim kèm phụ đề.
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
      <section aria-label={`Trình phát video demo: ${demo.title}`} className={classes.player}>
        <div className={classes.stage} data-playing={isPlaying || undefined}>
          {DEMOS.map((item) => (
            <div key={item.key} className={classes.shot} data-on={item.key === demo.key || undefined}>
              <img src={item.image} alt={item.key === demo.key ? `Khung hình minh hoạ của ${item.title}` : ''} />
            </div>
          ))}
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
              {!isPlaying && t === 0 ? (
                <div aria-hidden="true" className={classes.pause}>
                  <span>
                    <PlayRound size={34} />
                  </span>
                </div>
              ) : null}
              <span className={`${classes.frameTag} ${classes.stageTag}`}>Khung hình minh hoạ</span>
              <span className={`${classes.frameWho} ${classes.stageWho}`}>
                <span
                  aria-hidden="true"
                  className={isPlaying ? `${classes.whoDot} ${classes.live}` : classes.whoDot}
                  style={{ background: speaker.color }}
                />
                {speaker.name}
                {vi ? ' · giọng Việt' : ' · giọng gốc'}
                {isPlaying ? <Wave /> : null}
              </span>
              <div aria-live="polite" className={classes.stageSubs}>
                <div key={`${demo.key}|${line.orig}|${mode}`} className={classes.subIn}>
                  {vi ? (
                    <span lang={demo.langCode} className={classes.subSmall}>
                      {line.orig}
                    </span>
                  ) : null}
                  <span lang={vi ? 'vi' : demo.langCode} className={classes.subBig}>
                    {vi ? line.vi : line.orig}
                  </span>
                </div>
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
            {isPlaying ? <PauseGlyph size={22} /> : <PlayRound size={22} />}
          </button>
          <span className={`${classes.time} vd-mono`}>
            {formatDuration(t)} / {formatDuration(total)}
          </span>
          <span role="group" aria-label="Nghe bản" className={classes.modeGroup} data-mode={mode}>
            <span aria-hidden="true" className={classes.modeIndicator} />
            <button type="button" className={classes.modeButton} aria-pressed={vi} onClick={() => switchMode('vi')}>
              Tiếng Việt
            </button>
            <button type="button" className={classes.modeButton} aria-pressed={!vi} onClick={() => switchMode('orig')}>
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
                <span aria-hidden="true" className={classes.thumb}>
                  <img src={item.image} alt="" loading="lazy" decoding="async" />
                  <span className={`${classes.thumbLength} vd-mono`}>{item.length}</span>
                </span>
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
