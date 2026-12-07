import { describe, expect, it } from 'vitest';

import { JOB_STATUS_GROUPS, groupCount, jobStatusLabel, totalCount } from './jobStatus';
import { jobEntryPath, loginPathFor, paths, routeArea, safeNextPath } from './routes';

describe('đường dẫn trang', () => {
  it('đúng đường dẫn của spec', () => {
    expect(paths.job('job_7k2m9qxa')).toBe('/jobs/job_7k2m9qxa');
    expect(paths.jobSpeakers('job_7k2m9qxa')).toBe('/jobs/job_7k2m9qxa/speakers');
    expect(paths.jobEditorAddress('job_7k2m9qxa')).toBe('/jobs/job_7k2m9qxa/editor?xung-ho=1');
    expect(paths.jobEditor('job_7k2m9qxa')).toBe('/jobs/job_7k2m9qxa/editor');
    expect(paths.jobResult('job_7k2m9qxa')).toBe('/jobs/job_7k2m9qxa/result');
    expect(paths.mos('set_4m8q2x7c')).toBe('/eval/set_4m8q2x7c');
  });

  it('nút Mở dẫn theo trạng thái', () => {
    expect(jobEntryPath('j', 'awaiting_speakers')).toBe('/jobs/j'); // job cũ: lồng tiếng tiếp ở trang tiến độ
    expect(jobEntryPath('j', 'awaiting_review')).toBe('/jobs/j/editor');
    expect(jobEntryPath('j', 'completed')).toBe('/jobs/j/result');
    expect(jobEntryPath('j', 'running')).toBe('/jobs/j');
    expect(jobEntryPath('j', 'queued')).toBe('/jobs/j');
    expect(jobEntryPath('j', 'failed')).toBe('/jobs/j');
    expect(jobEntryPath('j', 'cancelled')).toBe('/jobs/j');
  });

  it('khu của đường dẫn', () => {
    expect(routeArea('/')).toBe('public');
    expect(routeArea('/login')).toBe('public');
    expect(routeArea('/eval/set_4m8q2x7c')).toBe('public');
    expect(routeArea('/system')).toBe('public');
    expect(routeArea('/home')).toBe('user');
    expect(routeArea('/jobs/job_1/editor')).toBe('user');
    expect(routeArea('/admin')).toBe('admin');
    expect(routeArea('/admin/users')).toBe('admin');
    expect(routeArea('/admin/login')).toBe('admin-login');
    expect(routeArea('/administrator')).toBe('user');
  });

  it('trang đăng nhập giữ đường quay lại', () => {
    expect(loginPathFor('user', '/jobs?status=failed')).toBe('/login?next=%2Fjobs%3Fstatus%3Dfailed');
    expect(loginPathFor('admin', '/admin/users')).toBe('/admin/login?next=%2Fadmin%2Fusers');
    expect(loginPathFor('user', null)).toBe('/login');
  });

  it('chỉ quay lại đường dẫn cùng origin, đúng khu', () => {
    expect(safeNextPath('/jobs/job_1/editor?seg=seg_00012', 'user')).toBe('/jobs/job_1/editor?seg=seg_00012');
    expect(safeNextPath(null, 'user')).toBe('/home');
    expect(safeNextPath('https://evil.example/x', 'user')).toBe('/home');
    expect(safeNextPath('//evil.example/x', 'user')).toBe('/home');
    expect(safeNextPath('/\\evil.example', 'user')).toBe('/home');
    expect(safeNextPath('/admin/users', 'user')).toBe('/home');
    expect(safeNextPath('/login', 'user')).toBe('/home');
    expect(safeNextPath('/admin/users', 'admin')).toBe('/admin/users');
    expect(safeNextPath('/jobs', 'admin')).toBe('/admin');
    expect(safeNextPath('/admin/login', 'admin')).toBe('/admin');
    expect(safeNextPath('/jobs\n', 'user')).toBe('/home');
  });
});

describe('trạng thái job bằng lời', () => {
  it('nhãn theo prototype, khu quản trị ghi rõ người dùng', () => {
    expect(jobStatusLabel('queued')).toBe('Đang xếp hàng');
    expect(jobStatusLabel('running')).toBe('Đang xử lý');
    expect(jobStatusLabel('awaiting_speakers')).toBe('Chờ bạn duyệt');
    expect(jobStatusLabel('awaiting_review')).toBe('Chờ bạn duyệt');
    expect(jobStatusLabel('awaiting_review', 'admin')).toBe('Chờ người dùng duyệt');
    expect(jobStatusLabel('completed')).toBe('Đã xong');
    expect(jobStatusLabel('failed')).toBe('Gặp sự cố');
    expect(jobStatusLabel('cancelled')).toBe('Đã huỷ');
  });

  it('gộp nhóm như ô Lọc (dữ liệu seed của Minh Anh: 9 video)', () => {
    const counts = {
      queued: 0,
      running: 1,
      awaiting_speakers: 1,
      awaiting_review: 0,
      completed: 4,
      failed: 1,
      cancelled: 2,
    };
    const byKey = Object.fromEntries(JOB_STATUS_GROUPS.map((g) => [g.key, groupCount(counts, g)]));
    expect(byKey).toEqual({ running: 1, awaiting: 1, completed: 4, failed: 1, cancelled: 2 });
    expect(totalCount(counts)).toBe(9);
    expect(totalCount(null)).toBe(0);
  });
});
