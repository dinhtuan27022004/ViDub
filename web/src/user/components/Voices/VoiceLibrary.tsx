import { Button, CloseButton, NativeSelect, TextInput } from '@mantine/core';
import { useMutation, useQueries, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Link } from 'react-router-dom';

import { hasErrorCode } from '@/api/client';
import { jobQuery } from '@/api/queries';
import { qk } from '@/api/queryKeys';
import type { Job } from '@/api/types';
import {
  deleteVoice,
  updateVoice,
  voiceUsageFromDetails,
  type Voice,
  type VoiceList,
  type VoiceUsage,
} from '@/api/voices';
import { ConfirmDialog } from '@/shared/components/ConfirmDialog';
import { ErrorState } from '@/shared/components/ErrorState';
import { IconSearch } from '@/shared/components/icons';
import { Notice } from '@/shared/components/Notice';
import { Pager } from '@/shared/components/Pager';
import { friendlyError } from '@/shared/errors';
import { paths } from '@/shared/routes';

import { useAudioPlayer } from './audioPlayer';
import { SlideTabs } from './SlideTabs';
import { VoiceCard, type VoiceEditState } from './VoiceCard';
import { IconVolume } from './voiceIcons';
import classes from './Voices.module.css';
import {
  GENDER_FILTERS,
  librarySummary,
  matchesVoice,
  pageOf,
  SORT_OPTIONS,
  sortVoices,
  VOICE_GROUPS,
  voiceGroup,
  type LibraryView,
  type VoiceSort,
} from './voiceLogic';

export interface VoiceLibraryProps {
  voices: readonly Voice[];
  loading: boolean;
  error: unknown;
  onRetry: () => void;
  view: LibraryView;
  onViewChange: (patch: Partial<LibraryView>) => void;
  /** Giọng vừa thêm trên trang (nhãn "Mới"). */
  newIds: ReadonlySet<string>;
  onTry: (voiceId: string) => void;
  onOpenAdd: () => void;
}

interface DeleteState {
  voiceId: string;
  /** Có sau khi máy chủ báo 409 VOICE_IN_USE. */
  usage: VoiceUsage[] | null;
  error: string | null;
}

interface ResultNotice {
  title: string;
  text: string;
}

/** Câu "Nhân vật trong video “Phỏng vấn tiếng Anh”" từ danh sách nhân vật đang dùng giọng. */
function usageText(usage: readonly VoiceUsage[], titles: ReadonlyMap<string, string>): { who: string; where: string } {
  const jobIds = Array.from(new Set(usage.map((u) => u.job_id)));
  const named = jobIds.map((id) => titles.get(id)).filter((t): t is string => Boolean(t));
  const who = usage.length > 1 ? `${usage.length} nhân vật` : 'một nhân vật';
  let where = 'video của bạn';
  if (named.length === 1 && jobIds.length === 1) where = `video “${named[0] ?? ''}”`;
  else if (jobIds.length > 1) where = `${jobIds.length} video của bạn`;
  return { who, where };
}

/** Tab "Danh sách giọng": hai nhóm Giọng có sẵn / Giọng của bạn, tìm, lọc, sắp xếp, đổi tên và xoá. */
export function VoiceLibrary({
  voices,
  loading,
  error,
  onRetry,
  view,
  onViewChange,
  newIds,
  onTry,
  onOpenAdd,
}: VoiceLibraryProps) {
  const queryClient = useQueryClient();
  const player = useAudioPlayer();
  const [edit, setEdit] = useState<(VoiceEditState & { voiceId: string }) | null>(null);
  const [del, setDel] = useState<DeleteState | null>(null);
  const [notice, setNotice] = useState<ResultNotice | null>(null);
  /** Câu "Đang dùng cho …" của giọng mà máy chủ đã báo đang dùng (giữ khi bấm Giữ lại). */
  const [inUse, setInUse] = useState<ReadonlyMap<string, VoiceUsage[]>>(new Map());

  const usageJobIds = Array.from(
    new Set(Array.from(inUse.values()).flatMap((list) => list.map((u) => u.job_id))),
  ).slice(0, 5);
  const jobs = useQueries({ queries: usageJobIds.map((id) => ({ ...jobQuery(id), retry: false })) });
  const titles = new Map<string, string>();
  jobs.forEach((q, i) => {
    const id = usageJobIds[i];
    const data: Job | undefined = q.data;
    if (id && data) titles.set(id, data.title);
  });

  const patchLists = (fn: (list: Voice[]) => Voice[]) => {
    queryClient.setQueriesData<VoiceList>({ queryKey: qk.voices.all() }, (old) => {
      if (!old) return old;
      const items = fn(old.items);
      return { ...old, items, total: old.total - (old.items.length - items.length) };
    });
  };

  const save = useMutation({
    mutationFn: (input: { voiceId: string; name: string; gender: Voice['gender'] }) =>
      updateVoice(input.voiceId, { name: input.name, gender: input.gender }),
    onSuccess: (updated) => {
      patchLists((list) => list.map((v) => (v.id === updated.id ? updated : v)));
      setEdit(null);
      setNotice({
        title: `Đã lưu thông tin giọng “${updated.name}”`,
        text: 'Giọng đọc giữ nguyên nên không video nào phải làm lại.',
      });
    },
    onError: (err) => {
      setEdit((old) => (old ? { ...old, saving: false, error: friendlyError(err).text } : old));
    },
  });

  const remove = useMutation({
    mutationFn: (input: { voice: Voice; force: boolean }) => deleteVoice(input.voice.id, input.force),
    onSuccess: (_data, { voice, force }) => {
      player.stop(`voice:${voice.id}`);
      patchLists((list) => list.filter((v) => v.id !== voice.id));
      void queryClient.invalidateQueries({ queryKey: qk.voices.all() });
      const usage = inUse.get(voice.id);
      if (force) void queryClient.invalidateQueries({ queryKey: qk.jobs.all() });
      setDel(null);
      if (usage?.length) {
        const { who, where } = usageText(usage, titles);
        setNotice({
          title: `Đã xoá giọng “${voice.name}”`,
          text: `${who.charAt(0).toUpperCase()}${who.slice(1)} trong ${where} đã quay về “Giữ giọng gốc của nhân vật”. Bạn chọn lại giọng cho nhân vật này khi duyệt video nhé.`,
        });
      } else {
        setNotice({
          title: `Đã xoá giọng “${voice.name}”`,
          text: 'Giọng không còn trong danh sách. Các video đã lồng xong vẫn giữ nguyên.',
        });
      }
    },
    onError: (err, { voice }) => {
      if (hasErrorCode(err, 'VOICE_IN_USE')) {
        const usage = voiceUsageFromDetails(err.details);
        setInUse((old) => new Map(old).set(voice.id, usage));
        setDel({ voiceId: voice.id, usage, error: null });
        return;
      }
      if (hasErrorCode(err, 'JOB_NOT_REVIEWABLE')) {
        setDel((old) =>
          old
            ? {
                ...old,
                error: 'Một video dùng giọng này đang được xử lý. Bạn đợi video xử lý xong rồi xoá giọng nhé.',
              }
            : old,
        );
        return;
      }
      const f = friendlyError(err);
      setDel((old) => (old ? { ...old, error: `${f.title}. ${f.text}` } : old));
    },
  });

  if (loading && voices.length === 0) {
    return (
      <div role="status" aria-live="polite" aria-busy="true" className={`${classes.card} ${classes.loadingCard}`}>
        <span className={classes.loadingLine}>
          <span aria-hidden="true" className={classes.spin} />
          Đang tải danh sách giọng…
        </span>
        <div className={classes.grid}>
          <span className={`vd-skeleton ${classes.skelCard}`} />
          <span className={`vd-skeleton ${classes.skelCard}`} />
          <span className={`vd-skeleton ${classes.skelCard}`} />
        </div>
      </div>
    );
  }
  if (error && voices.length === 0) return <ErrorState error={error} onRetry={onRetry} />;

  const filter = { q: view.q, gender: view.gender };
  const builtinCount = voices.filter((v) => v.is_builtin).length;
  const ownCount = voices.length - builtinCount;
  const filtered = view.gender !== 'all' || view.q.trim() !== '';
  const shown = voices.filter((v) => matchesVoice(v, filter)).length;
  const group = VOICE_GROUPS.find((g) => g.key === view.group) ?? VOICE_GROUPS[0];
  const all = voices.filter((v) => voiceGroup(v) === view.group);
  const list = sortVoices(
    all.filter((v) => matchesVoice(v, filter)),
    view.sort,
  );
  const paged = pageOf(list, view.page);

  const startEdit = (voice: Voice) => {
    setDel(null);
    setEdit({ voiceId: voice.id, name: voice.name, gender: voice.gender ?? '', invalid: false, saving: false, error: null });
  };

  const saveEdit = () => {
    if (!edit) return;
    const name = edit.name.trim();
    if (name === '') {
      setEdit({ ...edit, invalid: true });
      return;
    }
    setEdit({ ...edit, saving: true, error: null });
    save.mutate({ voiceId: edit.voiceId, name, gender: edit.gender === '' ? null : edit.gender });
  };

  const deleteDialogFor = (voice: Voice) => {
    if (del?.voiceId !== voice.id) return null;
    const usage = del.usage;
    const inUseNow = usage !== null && usage.length > 0;
    const { who, where } = usageText(usage ?? [], titles);
    return (
      <ConfirmDialog
        opened
        icon="trash"
        headingLevel={4}
        title={`Xoá giọng “${voice.name}”?`}
        description={
          inUseNow
            ? `Giọng này đang được dùng cho ${who} trong ${where}. Nếu xoá, nhân vật đó sẽ quay về “Giữ giọng gốc của nhân vật”. Bạn không thể khôi phục giọng đã xoá.`
            : 'Giọng sẽ biến mất khỏi Giọng đọc và bạn không thể khôi phục lại. Các video đã lồng xong vẫn giữ nguyên.'
        }
        cancelLabel="Giữ lại"
        confirmLabel={inUseNow ? 'Vẫn xoá giọng' : 'Xoá giọng'}
        loading={remove.isPending}
        onCancel={() => setDel(null)}
        onConfirm={() => remove.mutate({ voice, force: inUseNow })}
        footnote={del.error ? <span role="alert">{del.error}</span> : undefined}
      />
    );
  };

  const usageLine = (voice: Voice): string | null => {
    const usage = inUse.get(voice.id);
    if (!usage?.length) return null;
    const { who, where } = usageText(usage, titles);
    return `Đang dùng cho ${who} trong ${where}`;
  };

  return (
    <section aria-labelledby="thu-vien" className={`${classes.card} ${classes.libraryCard} vd-fade-up`}>
      <div className={classes.sectionHead}>
        <div className={classes.sectionTitleRow}>
          <h2 id="thu-vien" className={classes.bigTitle}>
            Danh sách giọng
          </h2>
          <p className={classes.sectionSummary}>{librarySummary(builtinCount, ownCount)}</p>
        </div>
        <p className={classes.sectionDesc}>
          {group?.title}: {group?.desc}
        </p>
      </div>

      {notice ? (
        <Notice
          tone="success"
          title={notice.title}
          className={`${classes.notice} vd-pop`}
          actions={<CloseButton aria-label="Đóng thông báo" size="lg" onClick={() => setNotice(null)} />}
        >
          {notice.text}
        </Notice>
      ) : null}

      <div className={classes.toolbar}>
        <SlideTabs
          kind="radio"
          aria-label="Nhóm giọng"
          value={view.group}
          onChange={(value) => onViewChange({ group: value, page: 1 })}
          options={VOICE_GROUPS.map((g) => ({
            value: g.key,
            label: g.title,
            count: voices.filter((v) => voiceGroup(v) === g.key && matchesVoice(v, filter)).length,
          }))}
        />
        <div className={classes.search}>
          <TextInput
            type="search"
            aria-label="Tìm theo tên giọng"
            placeholder="Tìm theo tên giọng"
            leftSection={<IconSearch size={18} />}
            value={view.q}
            onChange={(event) => onViewChange({ q: event.currentTarget.value, page: 1 })}
          />
        </div>
        <SlideTabs
          kind="radio"
          aria-label="Lọc theo loại giọng"
          value={view.gender}
          onChange={(value) => onViewChange({ gender: value, page: 1 })}
          options={GENDER_FILTERS.map((f) => ({
            value: f.key,
            label: f.label,
            count: voices.filter((v) => f.key === 'all' || v.gender === f.key).length,
          }))}
        />
        <div className={classes.sortWrap}>
          <label htmlFor="sap-xep" className={classes.sortLabel}>
            Sắp xếp
          </label>
          <NativeSelect
            id="sap-xep"
            value={view.sort}
            onChange={(event) => onViewChange({ sort: event.currentTarget.value as VoiceSort, page: 1 })}
            data={SORT_OPTIONS.map((o) => ({ value: o.value, label: o.label }))}
          />
        </div>
      </div>

      {filtered ? (
        <div className={classes.filterLine}>
          <span>
            Đang hiện {shown} trong {voices.length} giọng.
          </span>
          <Button variant="subtle" size="sm" onClick={() => onViewChange({ q: '', gender: 'all', page: 1 })}>
            Xoá bộ lọc
          </Button>
        </div>
      ) : null}

      {error ? <ErrorState variant="inline" error={error} onRetry={onRetry} className={classes.mt16} /> : null}

      <div className={classes.group}>
        <h3 className="vd-sr-only">
          {group?.title} · {all.length} giọng
        </h3>
        {list.length > 0 ? (
          <div className={classes.grid}>
            {paged.items.map((voice) => (
              <VoiceCard
                key={voice.id}
                voice={voice}
                isNew={newIds.has(voice.id)}
                inUseText={usageLine(voice)}
                edit={edit?.voiceId === voice.id ? edit : null}
                deleteDialog={deleteDialogFor(voice)}
                onTry={() => onTry(voice.id)}
                onStartEdit={() => startEdit(voice)}
                onEditChange={(patch) => setEdit((old) => (old ? { ...old, ...patch, invalid: false } : old))}
                onEditSave={saveEdit}
                onEditCancel={() => setEdit(null)}
                onAskDelete={() => {
                  setEdit(null);
                  setDel((old) =>
                    old?.voiceId === voice.id ? null : { voiceId: voice.id, usage: inUse.get(voice.id) ?? null, error: null },
                  );
                }}
              />
            ))}
          </div>
        ) : null}

        {all.length > 0 && list.length === 0 ? (
          <p className={classes.noMatch}>Không có giọng nào trong nhóm này khớp với bộ lọc.</p>
        ) : null}

        <Pager
          page={paged.page}
          pageCount={paged.pageCount}
          onChange={(page) => onViewChange({ page })}
          label="Trang danh sách giọng"
          summary={paged.range}
        />

        {view.group === 'own' && all.length === 0 ? (
          <div className={classes.emptyOwn}>
            <span aria-hidden="true" className={classes.dropIcon}>
              <IconVolume size={24} />
            </span>
            <h4 className={classes.voiceName}>Bạn chưa có giọng riêng</h4>
            <div className={classes.emptyActions}>
              <Button variant="default" onClick={onOpenAdd}>
                Thêm giọng của bạn
              </Button>
              <Button component={Link} to={paths.jobs} variant="subtle">
                Lưu giọng từ nhân vật
              </Button>
            </div>
          </div>
        ) : null}

        {view.group === 'builtin' && all.length === 0 ? (
          <p className={classes.noMatch}>Hiện chưa có giọng có sẵn nào.</p>
        ) : null}
      </div>
    </section>
  );
}
