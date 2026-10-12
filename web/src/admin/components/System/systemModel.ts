/**
 * Logic thuần của trang Hệ thống (prototype System.dc.html): đổi GET /health và GET /system/status thành câu
 * bằng lời (tình trạng chung, ảnh hưởng tới người dùng, từng phần của hệ thống), trạng thái máy xử lý theo
 * heartbeat, danh sách bộ giọng và công cụ từ capabilities và models.
 */
import type {
  Capabilities,
  HealthResponse,
  StageKey,
  SystemModels,
  SystemStatus,
} from '@/api/adminSystem';
import { APP_TIME_ZONE, formatNumber } from '@/shared/format';

/** Sắc thái của chấm trạng thái (luôn đi kèm chữ). */
export type SysTone = 'ok' | 'busy' | 'warn' | 'off' | 'down';

/** Worker ghi heartbeat mỗi 10 giây; trang báo "Phản hồi chậm" khi trễ quá 15 giây (ADR 0950). */
export const HEARTBEAT_EVERY_S = 10;
export const SLOW_AFTER_S = 15;
/** Ngưỡng chỗ trống của checks.disk = low (Hợp đồng API). */
export const DISK_LOW_GB = 50;

const clockFormatter = new Intl.DateTimeFormat('en-GB', {
  timeZone: APP_TIME_ZONE,
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hourCycle: 'h23',
});

/** Giờ dạng 14:31:05 theo giờ Việt Nam. */
export function formatClock(value: string | number | Date): string {
  const date = value instanceof Date ? value : new Date(value);
  return Number.isNaN(date.getTime()) ? '—' : clockFormatter.format(date);
}

/** Số giây từ heartbeat tới `now` (không âm); null khi chưa từng có heartbeat. */
export function heartbeatAge(lastHeartbeat: string | null, now: number): number | null {
  if (!lastHeartbeat) return null;
  const at = new Date(lastHeartbeat).getTime();
  if (Number.isNaN(at)) return null;
  return Math.max(0, Math.round((now - at) / 1000));
}

/** Trạng thái một máy theo online và tuổi heartbeat. */
export type WorkerState = 'never' | 'down' | 'slow' | 'busy' | 'idle';

export function workerState(online: boolean, lastHeartbeat: string | null, now: number, busy: boolean): WorkerState {
  if (!online) return lastHeartbeat ? 'down' : 'never';
  const age = heartbeatAge(lastHeartbeat, now);
  if (age !== null && age > SLOW_AFTER_S) return 'slow';
  return busy ? 'busy' : 'idle';
}

export function gpuState(status: SystemStatus, now: number): WorkerState {
  const g = status.gpu;
  return workerState(g.online, g.last_heartbeat, now, Boolean(g.current_job_id));
}

export function cpuState(status: SystemStatus, now: number): WorkerState {
  return workerState(status.cpu_worker.online, status.cpu_worker.last_heartbeat, now, false);
}

export const WORKER_PILL: Record<WorkerState, { tone: SysTone; label: string }> = {
  busy: { tone: 'busy', label: 'Đang bận' },
  idle: { tone: 'ok', label: 'Rảnh' },
  slow: { tone: 'warn', label: 'Phản hồi chậm' },
  down: { tone: 'down', label: 'Mất kết nối' },
  never: { tone: 'off', label: 'Chưa kết nối' },
};

/** Ổ lưu trữ sắp đầy theo checks.disk của /health, hoặc free_gb dưới ngưỡng khi chưa có /health. */
export function diskLow(status: SystemStatus | null, health: HealthResponse | null): boolean {
  if (health) return health.checks.disk === 'low';
  return status !== null && status.storage.free_gb < DISK_LOW_GB;
}

/* ------------------------------------------------------------------ tình trạng chung */

export interface ImpactItem {
  label: string;
  word: string;
  tone: SysTone;
}

export interface PartCheck {
  name: string;
  word: string;
  note: string;
  tone: SysTone;
}

export interface Overall {
  /** ok | warn | down: màu viền thẻ và biểu tượng. */
  tone: 'ok' | 'warn' | 'down';
  title: string;
  desc: string;
  /** "Việc cần làm" khi có vấn đề. */
  todo: string;
  impact: ImpactItem[];
  checks: PartCheck[];
  /** Máy xử lý chính (GPU) chậm hoặc mất kết nối: tab Máy xử lý và Hàng chờ có chấm báo. */
  gpuTrouble: 'slow' | 'down' | null;
}

const RESTART_GPU =
  'Bạn nhờ nhóm kỹ thuật khởi động lại máy xử lý chính (cách làm ghi trong Chi tiết kỹ thuật ở cuối thẻ này), rồi bấm “Kiểm tra lại ngay”. Khi máy kết nối lại, video đang chờ tự chạy tiếp, người dùng không cần làm gì. Video nào không xong được sẽ tự hoàn credit.';

function impact(newDub: [string, SysTone], preview: [string, SysTone], view: [string, SysTone]): ImpactItem[] {
  return [
    { label: 'Lồng tiếng video mới', word: newDub[0], tone: newDub[1] },
    { label: 'Nghe thử giọng', word: preview[0], tone: preview[1] },
    { label: 'Xem và tải video đã xong', word: view[0], tone: view[1] },
  ];
}

function workerCheck(name: string, state: WorkerState, lastHeartbeat: string | null, now: number): PartCheck {
  const age = heartbeatAge(lastHeartbeat, now);
  switch (state) {
    case 'busy':
    case 'idle':
      return { name, tone: 'ok', word: 'Hoạt động', note: age === null ? 'Đang báo cáo bình thường' : `Báo cáo ${age} giây trước` };
    case 'slow':
      return {
        name,
        tone: 'warn',
        word: 'Phản hồi chậm',
        note: `Báo cáo ${age ?? '?'} giây trước, bình thường là ${HEARTBEAT_EVERY_S} giây`,
      };
    case 'down':
      return {
        name,
        tone: 'down',
        word: 'Mất kết nối',
        note: lastHeartbeat ? `Không nhận được báo cáo từ ${formatClock(lastHeartbeat)}` : 'Không nhận được báo cáo',
      };
    case 'never':
      return { name, tone: 'down', word: 'Chưa kết nối', note: 'Chưa nhận được báo cáo nào' };
  }
}

function serviceCheck(name: string, value: string | undefined, okNote: string, errorNote: string): PartCheck {
  if (value === 'ok') return { name, tone: 'ok', word: 'Hoạt động', note: okNote };
  if (value === undefined) return { name, tone: 'off', word: 'Chưa rõ', note: 'Chưa kiểm tra được' };
  return { name, tone: 'down', word: 'Lỗi kết nối', note: errorNote };
}

/**
 * Tình trạng chung của hệ thống: chọn vấn đề nặng nhất (kho dữ liệu, máy xử lý chính, máy việc nhẹ, máy xử lý
 * chậm, ổ đầy) để viết tiêu đề và việc cần làm; danh sách "Từng phần của hệ thống" ghi mọi phần.
 */
export function overallState(status: SystemStatus | null, health: HealthResponse | null, now: number): Overall {
  const checks = health?.checks;
  const gpu = status ? gpuState(status, now) : null;
  const cpu = status ? cpuState(status, now) : null;
  const low = diskLow(status, health);
  const freeGb = status?.storage.free_gb ?? null;

  const parts: PartCheck[] = [
    serviceCheck('Dữ liệu tài khoản và video', checks?.database, 'Đọc và lưu bình thường', 'Không đọc được dữ liệu'),
    serviceCheck('Hàng chờ', checks?.redis, 'Nhận và chia việc bình thường', 'Không nhận được việc mới'),
  ];
  if (status && gpu && cpu) {
    parts.push(workerCheck('Máy xử lý chính', gpu, status.gpu.last_heartbeat, now));
    parts.push(workerCheck('Máy chạy việc nhẹ', cpu, status.cpu_worker.last_heartbeat, now));
  }
  if (freeGb !== null) {
    const free = `Còn ${formatNumber(freeGb, Number.isInteger(freeGb) ? 0 : 1)} GB trống`;
    parts.push(
      low
        ? { name: 'Ổ lưu trữ', tone: 'warn', word: 'Sắp đầy', note: `${free}, dưới mức ${DISK_LOW_GB} GB` }
        : { name: 'Ổ lưu trữ', tone: 'ok', word: 'Hoạt động', note: free },
    );
  } else if (checks) {
    parts.push(
      checks.disk === 'ok'
        ? { name: 'Ổ lưu trữ', tone: 'ok', word: 'Hoạt động', note: 'Còn nhiều chỗ' }
        : checks.disk === 'low'
          ? { name: 'Ổ lưu trữ', tone: 'warn', word: 'Sắp đầy', note: `Còn dưới ${DISK_LOW_GB} GB trống` }
          : { name: 'Ổ lưu trữ', tone: 'down', word: 'Lỗi', note: 'Không đo được chỗ trống' },
    );
  }

  const gpuTrouble: Overall['gpuTrouble'] = gpu === 'down' || gpu === 'never' ? 'down' : gpu === 'slow' ? 'slow' : null;
  const base = { checks: parts, gpuTrouble };

  if (checks && (checks.database !== 'ok' || checks.redis !== 'ok')) {
    return {
      ...base,
      tone: 'down',
      title: 'Hệ thống không đọc được dữ liệu',
      desc: 'Hệ thống không kết nối được kho dữ liệu hoặc hàng chờ. Người dùng tạm thời không đăng nhập, tải video lên hay xem kết quả được.',
      todo: 'Bạn nhờ nhóm kỹ thuật kiểm tra ngay (chi tiết ở cuối thẻ này), rồi bấm “Kiểm tra lại ngay”.',
      impact: impact(['Tạm ngừng', 'down'], ['Tạm ngừng', 'down'], ['Tạm ngừng', 'down']),
    };
  }
  if (status && (gpu === 'down' || gpu === 'never')) {
    const since = status.gpu.last_heartbeat;
    return {
      ...base,
      tone: 'down',
      title: 'Máy xử lý mất kết nối, video mới đang chờ',
      desc: since
        ? `Từ ${formatClock(since)} hệ thống không nhận được báo cáo của máy xử lý chính. Video đang lồng giọng tạm dừng, video mới vẫn được nhận nhưng phải chờ.`
        : 'Hệ thống chưa nhận được báo cáo nào của máy xử lý chính. Video mới vẫn được nhận nhưng phải chờ.',
      todo: RESTART_GPU,
      impact: impact(['Phải chờ', 'down'], ['Tạm ngừng', 'down'], ['Bình thường', 'ok']),
    };
  }
  if (status && (cpu === 'down' || cpu === 'never')) {
    const since = status.cpu_worker.last_heartbeat;
    return {
      ...base,
      tone: 'down',
      title: 'Máy chạy việc nhẹ mất kết nối, video mới đang chờ',
      desc: `${since ? `Từ ${formatClock(since)} hệ thống không nhận được` : 'Hệ thống chưa nhận được'} báo cáo của máy chạy việc nhẹ. Bước tách âm thanh và ghép thành video tạm dừng, video mới vẫn được nhận nhưng phải chờ.`,
      todo: 'Bạn nhờ nhóm kỹ thuật khởi động lại máy chạy việc nhẹ (cách làm ghi trong Chi tiết kỹ thuật ở cuối thẻ này), rồi bấm “Kiểm tra lại ngay”. Video nào không xong được sẽ tự hoàn credit.',
      impact: impact(['Phải chờ', 'down'], ['Bình thường', 'ok'], ['Bình thường', 'ok']),
    };
  }
  if (gpu === 'slow') {
    return {
      ...base,
      tone: 'warn',
      title: 'Máy xử lý đang chậm, video mới sẽ chờ lâu hơn',
      desc: 'Máy xử lý chính báo cáo trễ hơn bình thường. Video vẫn chạy nhưng chậm hơn, nghe thử giọng có thể phải chờ.',
      todo: 'Chưa cần làm gì ngay, video vẫn đang chạy. Nếu sau khoảng 5 phút máy vẫn chậm, bạn nhờ nhóm kỹ thuật khởi động lại máy xử lý chính (cách làm ghi trong Chi tiết kỹ thuật ở cuối thẻ này).',
      impact: impact(['Chờ lâu hơn', 'warn'], ['Có thể phải chờ', 'warn'], ['Bình thường', 'ok']),
    };
  }
  if (cpu === 'slow') {
    return {
      ...base,
      tone: 'warn',
      title: 'Máy chạy việc nhẹ đang chậm',
      desc: 'Máy chạy việc nhẹ báo cáo trễ hơn bình thường. Bước tách âm thanh và ghép thành video có thể chậm hơn.',
      todo: 'Chưa cần làm gì ngay. Nếu sau khoảng 5 phút máy vẫn chậm, bạn nhờ nhóm kỹ thuật khởi động lại máy chạy việc nhẹ.',
      impact: impact(['Chờ lâu hơn', 'warn'], ['Bình thường', 'ok'], ['Bình thường', 'ok']),
    };
  }
  if (low) {
    return {
      ...base,
      tone: 'warn',
      title: 'Ổ lưu trữ sắp đầy',
      desc: `Ổ lưu trữ còn dưới ${DISK_LOW_GB} GB trống. Video vẫn chạy bình thường, nhưng khi ổ đầy hệ thống không lưu được video mới.`,
      todo: 'Bạn mở tab Lưu trữ và dọn video cũ để lấy thêm chỗ.',
      impact: impact(['Có thể bị gián đoạn', 'warn'], ['Bình thường', 'ok'], ['Bình thường', 'ok']),
    };
  }
  return {
    ...base,
    tone: 'ok',
    title: 'Mọi thứ hoạt động bình thường',
    desc: 'Người dùng đang thấy “Hệ thống sẵn sàng” ở thanh trên cùng.',
    todo: '',
    impact: impact(['Bình thường', 'ok'], ['Bình thường', 'ok'], ['Bình thường', 'ok']),
  };
}

/* ------------------------------------------------------------------ khâu */

/** Bước người dùng thấy trên trang Tải lên và xử lý. */
export const STAGE_STEP: Record<StageKey, string> = {
  extract: 'Phân tích âm thanh',
  separate: 'Phân tích âm thanh',
  asr: 'Chép và dịch lời thoại',
  diarize: 'Chép và dịch lời thoại',
  translate: 'Chép và dịch lời thoại',
  tts: 'Lồng giọng tiếng Việt',
  mix: 'Ghép thành video',
};

/** Việc máy đang làm ở từng khâu ("Lồng giọng cho “Clip tiếng Anh 03”"). */
export const STAGE_ACTIVITY: Record<StageKey, string> = {
  extract: 'Tách âm thanh',
  separate: 'Tách lời thoại khỏi nhạc nền',
  asr: 'Chép lời thoại',
  diarize: 'Nhận ra từng nhân vật',
  translate: 'Dịch lời thoại',
  tts: 'Lồng giọng',
  mix: 'Ghép thành video',
};

/* ------------------------------------------------------------------ bộ giọng và công cụ */

export type EngineGroup = 'voice' | 'translate' | 'other';

export interface EngineCap {
  label: string;
  /** Điều cần biết (chip màu cam). */
  warn: boolean;
}

export interface EngineRow {
  key: string;
  group: EngineGroup;
  name: string;
  isDefault: boolean;
  isRunning: boolean;
  whereLabel: string;
  where: string;
  caps: EngineCap[];
  status: string;
  tone: SysTone;
  tech: string;
}

const TTS_NAMES: Record<string, string> = {
  indextts2_vi: 'Giữ giọng nhân vật',
  f5tts_vi: 'Giữ giọng nhân vật · bản nhanh',
  mms_tts_vie: 'Giọng đọc chuẩn',
  indextts25_vi: 'Giọng mới của nhóm',
  indextts25_base: 'Bản gốc chưa học tiếng Việt',
  vixtts: 'Bản thử nghiệm giữ chất giọng',
};

const TRANSLATE_NAMES: Record<string, string> = {
  qwen25_hf: 'Dịch theo ngữ cảnh cả đoạn',
  qwen25_gguf: 'Dịch theo ngữ cảnh, bản nhẹ',
  nllb200: 'Dịch nhanh từng câu',
  llm_api: 'Dịch theo ngữ cảnh qua dịch vụ ngoài',
  xah: 'Dịch theo ngữ cảnh qua dịch vụ XAH',
  openrouter: 'Dịch theo ngữ cảnh qua OpenRouter',
  xai: 'Dịch theo ngữ cảnh qua xAI',
};

const MOCK_NAME = 'Bộ giả lập để kiểm thử';

function isMock(name: string): boolean {
  return name === 'mock' || name.startsWith('mock_');
}

export function ttsName(name: string): string {
  if (isMock(name)) return MOCK_NAME;
  return TTS_NAMES[name] ?? `Bộ giọng ${name}`;
}

export function translateName(name: string): string {
  if (isMock(name)) return MOCK_NAME;
  return TRANSLATE_NAMES[name] ?? `Cách dịch ${name}`;
}

const LANG_NAMES: Record<string, string> = { vi: 'tiếng Việt', en: 'tiếng Anh', zh: 'tiếng Trung' };

function langList(codes: readonly string[]): string {
  const names = codes.map((c) => LANG_NAMES[c] ?? c);
  if (names.length <= 1) return names.join('');
  return `${names.slice(0, -1).join(', ')} và ${names[names.length - 1] ?? ''}`;
}

function factorRange(range: readonly number[] | null | undefined): string | null {
  if (range?.length !== 2) return null;
  const [min = 1, max = 1] = range;
  const f = (x: number) => formatNumber(x, Number.isInteger(x) ? 0 : Number.isInteger(Math.round(x * 1000) / 100) ? 1 : 2);
  return `Tốc độ đọc chỉnh được: ${f(min)} đến ${f(max)} lần`;
}

/** Danh sách bộ giọng, cách dịch và công cụ của các bước khác. `caps` null khi không đọc được capabilities. */
export function engineRows(caps: Capabilities | null, status: SystemStatus): EngineRow[] {
  const running = status.gpu.online ? status.gpu.current_adapter : null;
  const rows: EngineRow[] = [];
  const models: SystemModels = status.models;

  if (caps) {
    for (const t of caps.adapters.tts) {
      const list: EngineCap[] = [];
      if (isMock(t.name)) list.push({ label: 'Chỉ dùng để kiểm thử, không tạo giọng thật', warn: true });
      list.push(t.clone ? { label: 'Giữ chất giọng nhân vật', warn: false } : { label: 'Một giọng chung, không giữ chất giọng', warn: true });
      if (t.needs_ref_text) list.push({ label: 'Cần lời của đoạn giọng mẫu', warn: true });
      if (!t.languages.includes('vi')) list.push({ label: `Chỉ đọc tốt ${langList(t.languages)}`, warn: true });
      list.push(t.duration_modes.some((m) => m >= 2) ? { label: 'Khớp khẩu hình được', warn: false } : { label: 'Chưa khớp khẩu hình', warn: true });
      const speed = factorRange(t.duration_factor_range);
      if (speed) list.push({ label: speed, warn: false });
      rows.push({
        key: `tts:${t.name}`,
        group: 'voice',
        name: ttsName(t.name),
        isDefault: t.default,
        isRunning: running === t.name,
        whereLabel: 'Người dùng thấy',
        where: t.default
          ? 'Lựa chọn mặc định khi lồng tiếng, có nhãn Khuyên dùng'
          : t.available
            ? 'Có trong lựa chọn giọng lồng tiếng'
            : 'Chưa chọn được vì chưa cài lên máy xử lý',
        caps: list,
        status: t.available ? 'Sẵn sàng' : 'Chưa cài',
        tone: t.available ? 'ok' : 'off',
        tech: `${t.name} · duration_modes ${t.duration_modes.join(',')} · available ${t.available}`,
      });
    }
    for (const t of caps.adapters.translate) {
      const list: EngineCap[] = [];
      if (isMock(t.name)) list.push({ label: 'Chỉ dùng để kiểm thử, không dịch thật', warn: true });
      list.push(t.uses_context ? { label: 'Dịch theo ngữ cảnh', warn: false } : { label: 'Dịch từng câu riêng', warn: true });
      list.push(
        t.respects_max_chars
          ? { label: 'Giữ câu vừa thời gian nói', warn: false }
          : { label: 'Không giữ câu vừa thời gian nói', warn: true },
      );
      if (t.languages.length) list.push({ label: `Từ ${langList(t.languages)}`, warn: false });
      rows.push({
        key: `translate:${t.name}`,
        group: 'translate',
        name: translateName(t.name),
        isDefault: t.default,
        isRunning: running === t.name,
        whereLabel: 'Người dùng thấy',
        where: t.default ? 'Cách dịch mặc định cho mọi video' : 'Không thấy trên web, chỉ chọn được qua API hoặc dòng lệnh',
        caps: list,
        status: t.available ? 'Sẵn sàng' : 'Chưa cài',
        tone: t.available ? 'ok' : 'off',
        tech: `${t.name} · available ${t.available}`,
      });
    }
  } else {
    // Không đọc được capabilities: chỉ biết bộ mặc định của TTS và dịch theo /system/status.
    rows.push({
      key: `tts:${models.tts.adapter}`,
      group: 'voice',
      name: ttsName(models.tts.adapter),
      isDefault: true,
      isRunning: running === models.tts.adapter,
      whereLabel: 'Người dùng thấy',
      where: 'Lựa chọn mặc định khi lồng tiếng, có nhãn Khuyên dùng',
      caps: [],
      status: 'Đang dùng',
      tone: 'ok',
      tech: `${models.tts.adapter} · ${models.tts.model ?? 'không có checkpoint'}`,
    });
    rows.push({
      key: `translate:${models.translate.adapter}`,
      group: 'translate',
      name: translateName(models.translate.adapter),
      isDefault: true,
      isRunning: running === models.translate.adapter,
      whereLabel: 'Người dùng thấy',
      where: 'Cách dịch mặc định cho mọi video',
      caps: [],
      status: 'Đang dùng',
      tone: 'ok',
      tech: `${models.translate.adapter} · ${models.translate.model ?? 'không có checkpoint'}`,
    });
  }

  const other = (
    key: string,
    name: string,
    where: string,
    adapter: string,
    model: string | null,
    list: EngineCap[],
  ): EngineRow => ({
    key: `other:${key}`,
    group: 'other',
    name,
    isDefault: false,
    isRunning: running === adapter,
    whereLabel: 'Dùng ở bước',
    where,
    caps: isMock(adapter) ? [{ label: 'Bộ giả lập, chỉ dùng để kiểm thử', warn: true }] : list,
    status: 'Đang dùng',
    tone: 'ok',
    tech: `${adapter} · ${model ?? 'không có checkpoint'}`,
  });
  rows.push(
    other('extract', 'Tách âm thanh khỏi video', 'Phân tích âm thanh', 'ffmpeg_extract', null, [
      { label: 'Chạy trên máy việc nhẹ', warn: false },
    ]),
    other('separate', 'Tách lời thoại khỏi nhạc nền', 'Phân tích âm thanh', models.separate.adapter, models.separate.model, [
      { label: 'Tách riêng lời thoại và nhạc nền', warn: false },
    ]),
    other('asr', 'Chép lời thoại', 'Chép và dịch lời thoại', models.asr.adapter, models.asr.model, [
      { label: 'Tự nhận biết ngôn ngữ', warn: false },
      { label: 'Căn thời gian từng từ', warn: false },
    ]),
    other(
      'diarize',
      'Nhận ra từng nhân vật',
      'Chép và dịch lời thoại',
      models.diarize.adapter,
      models.diarize.model,
      models.diarize.adapter === 'single_speaker'
        ? [{ label: 'Coi cả video là một người nói', warn: true }]
        : [{ label: 'Nhận được số nhân vật người dùng nhập', warn: false }],
    ),
    other('mix', 'Ghép thành video', 'Ghép thành video', models.mix.adapter, models.mix.model, [
      { label: 'Chạy trên máy việc nhẹ', warn: false },
      { label: 'Hạ nhạc nền khi có lời', warn: false },
    ]),
  );
  return rows;
}

/* ------------------------------------------------------------------ dọn video cũ */

export const CLEAN_DAY_OPTIONS = [
  { value: '14', label: '14 ngày' },
  { value: '30', label: '30 ngày (khuyên dùng)' },
  { value: '60', label: '60 ngày' },
] as const;

/** Những phần dọn thường xoá (archive=false). */
export const CLEAN_NORMAL = [
  'Âm thanh gốc chất lượng cao tách từ video',
  'File nháp khi đọc thử và đọc lại từng câu',
  'File tạm khi ghép thành video',
  'Video và âm thanh của các bản cũ, giữ lại bản mới nhất',
] as const;

/** Những phần dọn sâu xoá thêm (archive=true). */
export const CLEAN_DEEP = [
  'File âm thanh tách riêng: lời thoại gốc và nhạc nền',
  'Các bản lồng giọng của từng câu',
  'Đoạn giọng mẫu của từng nhân vật',
] as const;

export function cleanupKeep(deep: boolean): string[] {
  return [
    deep
      ? 'Video lồng tiếng và phụ đề của bản mới nhất'
      : 'Bản mới nhất của mỗi video, để người dùng vẫn sửa phụ đề và tạo lại video',
    'Video đang xử lý, đang xếp hàng hoặc đang chờ duyệt phụ đề',
    'Các video ví dụ có sẵn',
    'Giọng đọc người dùng đã thêm và kết quả khảo sát chất lượng',
  ];
}

/** Câu khi xem trước không còn gì để dọn. */
export function cleanupEmptyText(days: string, deep: boolean, deepHasJobs: boolean): string {
  if (!deep && deepHasJobs) {
    return `Video cũ hơn ${days} ngày đã được dọn rồi. Nếu vẫn cần thêm chỗ, bạn có thể chọn Dọn sâu ngay bên dưới.`;
  }
  return `Không còn video nào cũ hơn ${days} ngày cần dọn${deep ? ' sâu' : ''}. Các video còn lại đều mới hơn ${days} ngày hoặc thuộc nhóm luôn giữ.`;
}
