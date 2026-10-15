import { SegmentedControl, Select, TextInput } from '@mantine/core';
import { useId, useState } from 'react';

import type { JobSort, JobStatusCounts } from '@/api/types';
import { IconCheck, IconChevronDown, IconGrid, IconList, IconSearch } from '@/shared/components/icons';
import { formatNumber } from '@/shared/format';

import classes from './Jobs.module.css';
import {
  JOB_FILTERS,
  JOB_LAYOUTS,
  JOB_SORTS,
  filterCount,
  type JobFilterKey,
  type JobLayout,
} from './jobsList';

export interface JobsToolbarProps {
  q: string;
  filter: JobFilterKey;
  sort: JobSort;
  layout: JobLayout;
  counts: JobStatusCounts | null;
  onQueryChange: (q: string) => void;
  onFilterChange: (filter: JobFilterKey) => void;
  onSortChange: (sort: JobSort) => void;
  onLayoutChange: (layout: JobLayout) => void;
}

/** Mũi tên của ô thả xuống, xoay ngược khi danh sách đang mở. */
function Chevron({ open }: { open: boolean }) {
  return (
    <span aria-hidden="true" className={classes.chevron} data-open={open}>
      <IconChevronDown size={18} />
    </span>
  );
}

const SELECT_CLASSES = {
  input: classes.selectInput,
  dropdown: classes.selectDropdown,
  option: classes.selectOption,
} as const;

/**
 * Hàng tìm, Lọc (kèm số video mỗi mục), Sắp xếp và Lưới/Danh sách (prototype JobsGold.dc.html): ô cao 56px, danh
 * sách thả xuống bật ra, nút Lưới/Danh sách có vạch trượt.
 */
export function JobsToolbar(props: JobsToolbarProps) {
  const searchId = useId();
  const filterId = useId();
  const sortId = useId();
  const [openSelect, setOpenSelect] = useState<'filter' | 'sort' | null>(null);
  const labels = new Map(JOB_FILTERS.map((f) => [f.key as string, f.label]));
  return (
    <div className={`${classes.toolbar} vd-fade-up`}>
      <div className={classes.search}>
        <label htmlFor={searchId} className="vd-sr-only">
          Tìm theo tên video
        </label>
        <TextInput
          id={searchId}
          type="search"
          value={props.q}
          onChange={(event) => props.onQueryChange(event.currentTarget.value)}
          placeholder="Tìm theo tên video"
          size="lg"
          leftSection={<IconSearch size={20} />}
          leftSectionWidth={50}
          classNames={{ input: classes.searchInput }}
        />
      </div>
      <div className={classes.field}>
        <label htmlFor={filterId} className={classes.fieldLabel}>
          Lọc
        </label>
        <Select
          id={filterId}
          className={classes.select}
          classNames={SELECT_CLASSES}
          size="lg"
          rightSection={<Chevron open={openSelect === 'filter'} />}
          rightSectionPointerEvents="none"
          onDropdownOpen={() => setOpenSelect('filter')}
          onDropdownClose={() => setOpenSelect(null)}
          comboboxProps={{ position: 'bottom-end', offset: 8, transitionProps: { transition: 'pop-top-right', duration: 220 } }}
          value={props.filter}
          allowDeselect={false}
          withCheckIcon={false}
          onChange={(value) => {
            if (value) props.onFilterChange(value as JobFilterKey);
          }}
          data={JOB_FILTERS.map((f) => ({
            value: f.key,
            label: `${f.label} (${formatNumber(filterCount(props.counts, f.key))})`,
          }))}
          renderOption={({ option, checked }) => (
            <span className={classes.option}>
              <span className={classes.optionLabel}>{labels.get(option.value) ?? option.label}</span>
              <span className={`${classes.optionCount} vd-num`}>
                {formatNumber(filterCount(props.counts, option.value as JobFilterKey))}
              </span>
              <span className={classes.optionCheck} aria-hidden="true">
                {checked ? <IconCheck size={16} strokeWidth={3} /> : null}
              </span>
            </span>
          )}
        />
      </div>
      <div className={classes.toolbarEnd}>
        <div className={classes.field}>
          <label htmlFor={sortId} className={classes.fieldLabel}>
            Sắp xếp
          </label>
          <Select
            id={sortId}
            className={classes.select}
            classNames={SELECT_CLASSES}
            size="lg"
            rightSection={<Chevron open={openSelect === 'sort'} />}
            rightSectionPointerEvents="none"
            onDropdownOpen={() => setOpenSelect('sort')}
            onDropdownClose={() => setOpenSelect(null)}
            comboboxProps={{ position: 'bottom-end', offset: 8, transitionProps: { transition: 'pop-top-right', duration: 220 } }}
            value={props.sort}
            allowDeselect={false}
            withCheckIcon={false}
            onChange={(value) => {
              if (value) props.onSortChange(value as JobSort);
            }}
            data={JOB_SORTS.map((s) => ({ value: s.key, label: s.label }))}
            renderOption={({ option, checked }) => (
              <span className={classes.option}>
                <span className={classes.optionLabel}>{option.label}</span>
                <span className={classes.optionCheck} aria-hidden="true">
                  {checked ? <IconCheck size={16} strokeWidth={3} /> : null}
                </span>
              </span>
            )}
          />
        </div>
        <SegmentedControl
          aria-label="Kiểu hiển thị"
          classNames={{ root: classes.layoutRoot, indicator: classes.layoutIndicator, label: classes.layoutLabel }}
          transitionDuration={360}
          transitionTimingFunction="cubic-bezier(0.34, 1.56, 0.64, 1)"
          value={props.layout}
          onChange={(value) => props.onLayoutChange(value as JobLayout)}
          data={JOB_LAYOUTS.map((layout) => ({
            value: layout.key,
            label: (
              <span className={classes.layoutOption}>
                {layout.key === 'cards' ? <IconGrid size={18} /> : <IconList size={18} />}
                {layout.label}
              </span>
            ),
          }))}
        />
      </div>
    </div>
  );
}
