import { SegmentedControl } from '@mantine/core';

import type { AddressMatrix } from '@/api/types';
import { ADDRESS_TERM_MAX, type SpeakerGender } from '@/api/address';
import { formatNumber } from '@/shared/format';

import { SpeakerAvatar } from '../Speakers/SpeakerAvatar';
import { speakerInitials } from '../Speakers/speakerModel';

import classes from './Address.module.css';
import {
  cellEdited,
  cellValue,
  findCell,
  genderValue,
  GROUP_ID,
  GROUP_NAME,
  roleLabel,
  selfEdited,
  selfValue,
  type PendingEdits,
} from './addressModel';

export interface AddressMatrixTableProps {
  matrix: AddressMatrix;
  edits: PendingEdits;
  disabled: boolean;
  onCellChange: (from: string, to: string, value: string) => void;
  onSelfChange: (speakerId: string, value: string) => void;
  onCellReset: (from: string, to: string) => void;
  onSelfReset: (speakerId: string) => void;
  /** Bấm Nam / Nữ / Chưa rõ: lưu ngay, máy chủ đổi từ gọi theo giới tính mới (docs/adr/1036). */
  onGenderChange: (speakerId: string, gender: SpeakerGender) => void;
  /** Dòng báo dưới bảng sau khi đổi giới tính, khoá speaker_id. */
  notes?: Readonly<Record<string, string>>;
  /** Rời một ô: lưu sớm phần đã sửa. */
  onLeave: () => void;
}

const GENDER_OPTIONS = [
  { value: 'male', label: 'Nam' },
  { value: 'female', label: 'Nữ' },
  { value: 'unknown', label: 'Chưa rõ' },
];

/** Cột tên 248px, mỗi cột người nghe ít nhất 132px; khung hẹp hơn thì cuộn ngang, cột tên đứng yên. */
function tableMinWidth(columns: number): number {
  return 248 + columns * 132;
}

/** Biểu tượng ↺ của nút "Về gợi ý". */
function ResetIcon() {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M4 12a8 8 0 1 0 2.4-5.7" />
      <path d="M4 4v4.5h4.5" />
    </svg>
  );
}

/** Mũi tên nhỏ của hai trục ở góc bảng: xuống (người nói) hoặc sang phải (người được gọi). */
function AxisArrow({ dir }: { dir: 'down' | 'right' }) {
  return (
    <svg
      className={classes.mxAxisArrow}
      width="12"
      height="12"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {dir === 'down' ? <path d="M12 4v16M6 14l6 6 6-6" /> : <path d="M4 12h16M14 6l6 6-6 6" />}
    </svg>
  );
}

/** Gộp các dòng báo giống hệt nhau (bấm giới tính cho nhiều nhân vật mà từ gọi không đổi) thành một dòng. */
function groupNotes(
  speakers: readonly { id: string; name: string }[],
  notes: Readonly<Record<string, string>> | undefined,
): { text: string; names: string[] }[] {
  const groups = new Map<string, string[]>();
  for (const s of speakers) {
    const text = notes?.[s.id];
    if (!text) continue;
    groups.set(text, [...(groups.get(text) ?? []), s.name]);
  }
  return [...groups].map(([text, names]) => ({ text, names }));
}

interface TermCellProps {
  id: string;
  /** Nhãn cho trình đọc màn hình: "Nhân vật 3 gọi Nhân vật 2 là", "Nhân vật 3 tự xưng là". */
  label: string;
  /** Chữ nhỏ hiện dưới ô: "6 câu" hoặc "tự xưng". */
  caption: string;
  self?: boolean;
  value: string;
  placeholder: string;
  edited: boolean;
  resetLabel: string;
  disabled: boolean;
  onChange: (value: string) => void;
  onReset: () => void;
  onLeave: () => void;
}

function TermCell({
  id,
  label,
  caption,
  self = false,
  value,
  placeholder,
  edited,
  resetLabel,
  disabled,
  onChange,
  onReset,
  onLeave,
}: TermCellProps) {
  return (
    <td className={classes.mxCell} data-self={self}>
      <div className={classes.mxBox} data-edited={edited}>
        <label className="vd-sr-only" htmlFor={id}>
          {label}
        </label>
        <input
          id={id}
          type="text"
          className={classes.mxInput}
          value={value}
          placeholder={placeholder}
          maxLength={ADDRESS_TERM_MAX}
          disabled={disabled}
          aria-describedby={`${id}-ghi-chu`}
          onChange={(e) => onChange(e.currentTarget.value)}
          onBlur={onLeave}
        />
        {edited ? (
          <button
            type="button"
            className={classes.mxReset}
            title="Về gợi ý"
            aria-label={resetLabel}
            disabled={disabled}
            onClick={onReset}
          >
            <ResetIcon />
          </button>
        ) : null}
      </div>
      <span id={`${id}-ghi-chu`} className={classes.mxCaption}>
        {caption}
        {edited ? <span className={classes.mxEditedTag}> · đã sửa</span> : null}
      </span>
    </td>
  );
}

/**
 * Ma trận xưng hô (docs/adr/1035, 1036): hàng là người nói, cột là người được gọi, ô chéo là cách người đó tự
 * xưng. Đầu hàng có Nam / Nữ / Chưa rõ để sửa giới tính máy đoán sai; từ gọi đổi theo ngay. Cặp không nói với nhau
 * để trống; cột "Cả nhóm" chỉ hiện khi có người nói với cả nhóm. Ô đã đổi khác gợi ý có vạch màu bên trái và nút ↺.
 */
export function AddressMatrixTable({
  matrix,
  edits,
  disabled,
  onCellChange,
  onSelfChange,
  onCellReset,
  onSelfReset,
  onGenderChange,
  notes,
  onLeave,
}: AddressMatrixTableProps) {
  const hasGroup = matrix.cells.some((c) => c.to === GROUP_ID && c.line_count > 0);
  const columns: { id: string; name: string; colorIndex: number | 'group' }[] = [
    ...matrix.speakers.map((s, index) => ({ id: s.id, name: s.name, colorIndex: index })),
    ...(hasGroup ? [{ id: GROUP_ID, name: GROUP_NAME, colorIndex: 'group' as const }] : []),
  ];
  const noteGroups = groupNotes(matrix.speakers, notes);

  return (
    <div role="group" aria-label="Cách các nhân vật xưng hô" className={classes.mxWrap}>
      <div className={classes.mxScroll}>
        <table className={classes.mxTable} style={{ minWidth: tableMinWidth(columns.length) }}>
          <caption className="vd-sr-only">Người ở hàng gọi người ở cột như thế nào; ô chéo là cách tự xưng</caption>
          <colgroup>
            <col className={classes.mxNameCol} />
            {columns.map((col) => (
              <col key={col.id} />
            ))}
          </colgroup>
          <thead>
            <tr>
              <th scope="col" className={classes.mxCorner}>
                <span className={classes.mxAxis} data-axis="row">
                  Người nói
                  <AxisArrow dir="down" />
                </span>
                <span className={classes.mxAxis} data-axis="col">
                  gọi
                  <AxisArrow dir="right" />
                </span>
              </th>
              {columns.map((col) => (
                <th key={col.id} scope="col" className={classes.mxColHead} title={col.name}>
                  <span className={classes.mxPerson}>
                    <SpeakerAvatar
                      text={col.id === GROUP_ID ? '··' : speakerInitials(col.name)}
                      colorIndex={col.colorIndex}
                      size={24}
                    />
                    <span className={classes.mxPersonName}>{col.name}</span>
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {matrix.speakers.map((row, rowIndex) => {
              const role = roleLabel(row.relation);
              const gender = genderValue(matrix, row.id, edits);
              return (
                <tr key={row.id}>
                  <th scope="row" className={classes.mxRowHead}>
                    <span className={classes.mxPerson}>
                      <SpeakerAvatar text={speakerInitials(row.name)} colorIndex={rowIndex} size={34} />
                      <span className={classes.mxRowText}>
                        <span className={classes.mxPersonName}>{row.name}</span>
                        {role ? <span className={classes.mxRole}>{role}</span> : null}
                      </span>
                    </span>
                    <SegmentedControl
                      className={classes.mxGender}
                      classNames={{ label: classes.mxGenderLabel, indicator: classes.mxGenderIndicator }}
                      size="xs"
                      fullWidth
                      aria-label={`Giới tính của ${row.name}`}
                      value={gender ?? 'unknown'}
                      disabled={disabled}
                      data={GENDER_OPTIONS}
                      onChange={(value) =>
                        onGenderChange(row.id, value === 'male' || value === 'female' ? value : null)
                      }
                    />
                  </th>
                  {columns.map((col) => {
                    const id = `mx-${row.id}-${col.id}`;
                    if (col.id === row.id) {
                      return (
                        <TermCell
                          key={col.id}
                          id={id}
                          self
                          label={`${row.name} tự xưng là`}
                          caption="tự xưng"
                          value={selfValue(matrix, row.id, edits)}
                          placeholder={matrix.suggested_self_terms[row.id] ?? 'tôi'}
                          edited={selfEdited(matrix, row.id, edits)}
                          resetLabel={`Về gợi ý cho cách ${row.name} tự xưng`}
                          disabled={disabled}
                          onChange={(value) => onSelfChange(row.id, value)}
                          onReset={() => onSelfReset(row.id)}
                          onLeave={onLeave}
                        />
                      );
                    }
                    const cell = findCell(matrix, row.id, col.id);
                    if (!cell || cell.line_count === 0) {
                      return (
                        <td key={col.id} className={classes.mxCell} data-none="true">
                          <span className="vd-sr-only">
                            {row.name} và {col.name} không nói chuyện trực tiếp
                          </span>
                        </td>
                      );
                    }
                    const listener = col.id === GROUP_ID ? GROUP_NAME.toLowerCase() : col.name;
                    return (
                      <TermCell
                        key={col.id}
                        id={id}
                        label={`${row.name} gọi ${listener} là`}
                        caption={`${formatNumber(cell.line_count)} câu`}
                        value={cellValue(cell, edits)}
                        placeholder={cell.suggested_term ?? ''}
                        edited={cellEdited(cell, edits)}
                        resetLabel={`Về gợi ý cho cách ${row.name} gọi ${listener}`}
                        disabled={disabled}
                        onChange={(value) => onCellChange(row.id, col.id, value)}
                        onReset={() => onCellReset(row.id, col.id)}
                        onLeave={onLeave}
                      />
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {noteGroups.length > 0 ? (
        <div className={classes.mxNotes}>
          {noteGroups.map((g) => (
            <p key={g.text} role="status" className={classes.mxNote}>
              <svg
                className={classes.mxNoteIcon}
                width="16"
                height="16"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.4"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d="M20 6 9 17l-5-5" />
              </svg>
              <span>
                <strong>{g.names.join(', ')}:</strong> {g.text}
              </span>
            </p>
          ))}
        </div>
      ) : null}
    </div>
  );
}
