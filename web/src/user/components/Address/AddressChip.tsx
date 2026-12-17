import { Button, Popover, TextInput } from '@mantine/core';
import { useQuery } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';

import { ADDRESS_TERM_MAX } from '@/api/address';
import { addressMatrixQuery } from '@/api/queries';
import type { AddressMatrix, Segment } from '@/api/types';

import classes from './Address.module.css';
import { affectedSegmentIds, QUICK_CALL_TERMS, QUICK_SELF_TERMS } from './addressApply';
import { cellKey, cellValue, findCell, GROUP_ID, GROUP_NAME, NO_EDITS, selfValue, type PendingEdits } from './addressModel';

export interface AddressChipProps {
  jobId: string;
  segment: Segment;
  /** Mọi câu của job, để đếm số câu sẽ được sửa. */
  segments: readonly Segment[];
  nameOf: (speakerId: string) => string;
  /** Đang lồng tiếng, chỉ đọc hoặc đang áp dụng: chỉ hiện chữ. */
  disabled: boolean;
  busy: boolean;
  onApply: (edits: PendingEdits) => Promise<boolean>;
}

/**
 * Cách xưng hô của câu đang sửa, ngay đầu thẻ câu (docs/adr/1033): "gọi “cô” · xưng “tôi”". Bấm vào để đổi từ gọi
 * của cặp người nói → người nghe và từ tự xưng của người nói; bấm "Đổi xưng hô" là áp dụng luôn cho mọi câu của cặp
 * đó, phụ đề được sửa theo (câu đã sửa tay chỉ đổi từ xưng hô).
 */
export function AddressChip({ jobId, segment, segments, nameOf, disabled, busy, onApply }: AddressChipProps) {
  const matrixQuery = useQuery({ ...addressMatrixQuery(jobId), enabled: Boolean(jobId) });
  const matrix = matrixQuery.data;
  const [opened, setOpened] = useState(false);
  const from = segment.speaker;
  const to = segment.addressee;
  const cell = matrix && from && to ? findCell(matrix, from, to) : undefined;
  if (!matrix || !from || !to || !cell || matrix.status === 'suggesting') return null;

  const call = cellValue(cell, NO_EDITS);
  const self = selfValue(matrix, from, NO_EDITS);
  const speaker = nameOf(from);
  const listener = to === GROUP_ID ? GROUP_NAME.toLowerCase() : nameOf(to);
  const text = (
    <>
      với {listener}: gọi <strong>“{call || '…'}”</strong> · xưng <strong>“{self || '…'}”</strong>
    </>
  );
  const label = `Cách ${speaker} nói với ${listener}: gọi “${call}”, xưng “${self}”`;

  if (disabled) {
    return (
      <span className={classes.chip} data-static="true" title={label}>
        {text}
      </span>
    );
  }
  return (
    <Popover opened={opened} onChange={setOpened} position="bottom-start" withinPortal shadow="md" trapFocus width={340}>
      <Popover.Target>
        <button
          type="button"
          className={classes.chip}
          aria-label={`${label}. Bấm để đổi`}
          title="Đổi cách xưng hô"
          aria-busy={busy}
          disabled={busy}
          onClick={() => setOpened((o) => !o)}
        >
          {text}
          <span aria-hidden="true" className={classes.chipCaret}>
            ▾
          </span>
        </button>
      </Popover.Target>
      <Popover.Dropdown>
        {opened ? (
          <AddressForm
            matrix={matrix}
            from={from}
            to={to}
            speaker={speaker}
            listener={listener}
            call={call}
            self={self}
            segments={segments}
            onCancel={() => setOpened(false)}
            onApply={async (edits) => {
              if (await onApply(edits)) setOpened(false);
            }}
          />
        ) : null}
      </Popover.Dropdown>
    </Popover>
  );
}

interface AddressFormProps {
  matrix: AddressMatrix;
  from: string;
  to: string;
  speaker: string;
  listener: string;
  call: string;
  self: string;
  segments: readonly Segment[];
  onCancel: () => void;
  onApply: (edits: PendingEdits) => Promise<void>;
}

function AddressForm({ from, to, speaker, listener, call, self, segments, onCancel, onApply }: AddressFormProps) {
  const [nextCall, setNextCall] = useState(call);
  const [nextSelf, setNextSelf] = useState(self);
  const [sending, setSending] = useState(false);

  const edits: PendingEdits = {
    cells: nextCall.trim() && nextCall.trim() !== call ? { [cellKey(from, to)]: nextCall.trim() } : {},
    self: nextSelf.trim() && nextSelf.trim() !== self ? { [from]: nextSelf.trim() } : {},
  };
  const changed = Object.keys(edits.cells).length > 0 || Object.keys(edits.self).length > 0;
  const count = changed ? affectedSegmentIds(segments, edits).length : 0;
  const scope =
    Object.keys(edits.self).length > 0
      ? `mọi câu của ${speaker}`
      : `các câu ${speaker} nói với ${listener}`;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!changed || sending) return;
    setSending(true);
    try {
      await onApply(edits);
    } finally {
      setSending(false);
    }
  };

  return (
    <form className={classes.chipForm} onSubmit={(e) => void submit(e)} aria-label={`Cách ${speaker} nói với ${listener}`}>
      <p className={classes.chipTitle}>
        Cách <strong>{speaker}</strong> nói với <strong>{listener}</strong>
      </p>
      <TermField
        label={`${speaker} gọi ${listener} là`}
        value={nextCall}
        quick={QUICK_CALL_TERMS}
        quickLabel="Từ gọi hay dùng"
        onChange={setNextCall}
        autoFocus
      />
      <TermField
        label={`${speaker} tự xưng là`}
        value={nextSelf}
        quick={QUICK_SELF_TERMS}
        quickLabel="Từ tự xưng hay dùng"
        onChange={setNextSelf}
      />
      <p className={classes.chipNote} role="status">
        {changed
          ? `Sẽ sửa ${count} câu (${scope}). Câu bạn đã sửa tay chỉ đổi từ xưng hô, phần còn lại giữ nguyên.`
          : 'Chọn hoặc gõ từ mới, phụ đề sẽ được sửa theo.'}
      </p>
      <div className={classes.chipActions}>
        <Button variant="default" onClick={onCancel}>
          Huỷ
        </Button>
        <Button type="submit" disabled={!changed} loading={sending}>
          Đổi xưng hô
        </Button>
      </div>
    </form>
  );
}

interface TermFieldProps {
  label: string;
  value: string;
  quick: readonly string[];
  quickLabel: string;
  onChange: (value: string) => void;
  autoFocus?: boolean;
}

function TermField({ label, value, quick, quickLabel, onChange, autoFocus }: TermFieldProps) {
  return (
    <div className={classes.termField}>
      <TextInput
        label={label}
        value={value}
        maxLength={ADDRESS_TERM_MAX}
        onChange={(e) => onChange(e.currentTarget.value)}
        data-autofocus={autoFocus ? true : undefined}
      />
      <div role="group" aria-label={quickLabel} className={classes.quickTerms}>
        {quick.map((term) => (
          <button
            key={term}
            type="button"
            className={classes.quickTerm}
            aria-pressed={value.trim() === term}
            onClick={() => onChange(term)}
          >
            {term}
          </button>
        ))}
      </div>
    </div>
  );
}
