## Hợp đồng API

### Sự kiện thời gian thực (SSE)

Trình duyệt mở `GET /api/v1/jobs/{job_id}/events`. Mỗi sự kiện có id lấy từ Redis Stream, nên khi mất kết nối trình duyệt gửi lại `Last-Event-ID` để nhận bù.

##### ▸ job.statusTrạng thái job đổi (queued, running, awaiting_speakers, awaiting_review, completed, failed, cancelled) hoặc cancel_requested bật. diarize xong thì job sang awaiting_speakers, web mở Thông tin nhân vật; translate xong thì sang awaiting_review. Mỗi lần client kết nối, server gửi trước một job.status ảnh chụp không có id, previous null. Hoàn tất job cũng báo bằng sự kiện này với status completed.

```
{
  "job_id": "job_7k2m9qxa",
  "status": "awaiting_review",
  "previous": "running",
  "progress": 0.60,
  "current_stage": null,
  "queue_position": null,
  "cancel_requested": false,
  "run_no": 1,
  "outputs_stale": false,
  "error": null,
  "at": "2026-10-07T10:49:40Z"
}
```

##### ▸ stage.startedRunner bắt đầu một khâu (khâu chuyển running). adapter là tên adapter chạy khâu, lấy từ options (tts, translate) hoặc cấu hình máy chủ (các khâu khác). Khâu GPU kèm message báo đang nạp model.

```
{
  "job_id": "job_7k2m9qxa",
  "stage": "tts",
  "run_no": 1,
  "adapter": "indextts2_vi",
  "message": "Đang nạp model, khoảng 30 giây",
  "at": "2026-10-07T10:55:12Z"
}
```

##### ▸ stage.progressTrong lúc khâu chạy. Tiến trình con gửi tiến độ dạng JSON trên một kênh riêng (fd đã dup, tách khỏi log), runner gộp lại để gửi tối đa 2 sự kiện mỗi giây.

```
{
  "job_id": "job_7k2m9qxa",
  "stage": "tts",
  "progress": 0.35,
  "job_progress": 0.71,
  "message": "Đã sinh 50/142 câu",
  "at": "2026-10-07T10:58:41Z"
}
```

##### ▸ stage.completedMột khâu kết thúc done. Giá trị skipped còn trong hợp đồng nhưng không khâu nào phát (ADR 1019). Khâu vừa xong là asr, diarize, translate hoặc tts thì frontend tải lại segments và speakers. Khâu translate xong thì summary có thêm address_mismatch (số câu lệch xưng hô).

```
{
  "job_id": "job_7k2m9qxa",
  "stage": "diarize",
  "status": "done",
  "elapsed_sec": 48.2,
  "job_progress": 0.45,
  "summary": {
    "speakers": 3,
    "segments": 142
  },
  "at": "2026-10-07T10:41:35Z"
}
```

##### ▸ stage.failedMột khâu vẫn lỗi sau khi runner tự hạ cấu hình 1 bậc và chạy lại một lần. Ngay sau đó có job.status failed. Huỷ job không phát sự kiện này vì khâu dở về pending. Ví dụ lấy từ một job khác. Lỗi riêng của adapter được runner ánh xạ về mã lỗi khâu, mã gốc nằm ở error.details.adapter_code, ví dụ TTS_FAILED kèm adapter_code EMPTY_AUDIO.

```
{
  "job_id": "job_8h3x6p2n",
  "stage": "translate",
  "error": {
    "code": "GPU_OUT_OF_MEMORY",
    "message": "Hết bộ nhớ GPU khi chạy Qwen2.5-7B-Instruct, kể cả sau khi hạ cấu hình",
    "details": {
      "profile": "gpu12",
      "downgraded": true,
      "vram_total_mb": 12288
    }
  },
  "at": "2026-10-06T15:22:47Z"
}
```

##### ▸ segment.updatedMột câu đổi ngoài luồng chạy hàng loạt: người dùng sửa câu (PATCH), gộp nhân vật, task lẻ ghi kết quả (retranslate, shorten, synthesize), hoặc PUT ma trận xưng hô đánh dấu câu stale (fields có "translation.stale"). segment là bản đầy đủ để áp thẳng vào cache. Khâu asr, translate, tts không phát sự kiện này cho từng câu; frontend tải lại danh sách sau stage.completed.

```
{
  "job_id": "job_7k2m9qxa",
  "segment_id": "seg_00012",
  "fields": ["tts"],
  "task_id": "task_k2p9x4mz",
  "segment": {
    "id": "seg_00012",
    "idx": 12,
    "start": 83.42,
    "end": 86.10,
    "duration": 2.68,
    "speaker": "spk_0",
    "addressee": "spk_1",
    "text": "你怎么现在才来？",
    "words": [
      {"w": "你", "start": 83.42, "end": 83.66},
      {"w": "怎么", "start": 83.66, "end": 84.18},
      {"w": "现在", "start": 84.18, "end": 84.80},
      {"w": "才", "start": 84.80, "end": 85.12},
      {"w": "来", "start": 85.12, "end": 86.10}
    ],
    "vi": "Sao giờ anh mới tới?",
    "vi_max_chars": 46,
    "asr_confidence": 0.87,
    "flags": {
      "too_long": false,
      "overlap": false,
      "low_confidence": false,
      "address_mismatch": false
    },
    "vi_edited": false,
    "timing_edited": false,
    "version": 4,
    "tts": {
      "status": "done",
      "stale": false,
      "audio_url": "/api/v1/jobs/job_7k2m9qxa/segments/seg_00012/audio?kind=tts",
      "duration": 2.66,
      "target_duration": 2.68,
      "duration_mode": 2,
      "speed": 1.0
    }
  }
}
```

##### ▸ speaker.updatedNhân vật đổi tên, giọng (voice_mode clone, clone_per_line hoặc voice), mẫu tham chiếu, quan hệ (relation do address_suggest ghi), hoặc bị gộp. Gộp nhân vật phát cho cả hai: nhân vật được giữ lại có segment_count và total_speech mới, nhân vật bị gộp có speaker null. speaker là bản đầy đủ, null khi nhân vật bị xoá do gộp.

```
{
  "job_id": "job_7k2m9qxa",
  "speaker_id": "spk_1",
  "fields": ["voice_mode", "voice_id"],
  "affected_segments": 63,
  "speaker": {
    "id": "spk_1",
    "label": "SPK_1",
    "name": "Nhân vật 2",
    "relation": {"age_group": "younger", "gender": "male", "role": null},
    "segment_count": 63,
    "total_speech": 128.7,
    "voice_mode": "voice",
    "voice_id": "voice_3h8d1x7k",
    "ref": {
      "audio_url": "/api/v1/jobs/job_7k2m9qxa/speakers/spk_1/ref-audio",
      "spans": [
        {"start": 86.40, "end": 88.95},
        {"start": 112.10, "end": 118.30}
      ],
      "duration": 8.75,
      "source": "auto"
    }
  }
}
```

##### ▸ task.updatedTask lẻ gắn với job (retranslate, shorten, synthesize, address_suggest, preview theo job_id và speaker_id) đổi trạng thái queued, running, done hoặc failed. Khi done, segment.updated được gửi trước (retranslate, shorten, synthesize). address_suggest done thì address_matrix.updated được gửi trước, result có {matrix_version, cells, speakers}; hộp "Đang chuẩn bị ma trận xưng hô" đổi % theo progress của task rồi mở trang Ma trận xưng hô. shorten done thì result có {vi, vi_max_chars}. Khi failed, error dùng mã lỗi khâu (ví dụ TTS_FAILED cho synthesize, mã gốc của adapter ở error.details.adapter_code) và trạng thái job giữ nguyên.

```
{
  "job_id": "job_7k2m9qxa",
  "task_id": "task_k2p9x4mz",
  "action": "synthesize",
  "status": "done",
  "segment_id": "seg_00012",
  "queue_position": null,
  "eta_hint": null,
  "result": {
    "audio_url": "/api/v1/jobs/job_7k2m9qxa/segments/seg_00012/audio?kind=tts",
    "duration": 2.66
  },
  "error": null,
  "at": "2026-10-07T11:31:18Z"
}
```

##### ▸ address_matrix.updatedMa trận xưng hô của job đổi: address_suggest ghi gợi ý xong (status suggesting thành ready), người dùng lưu bằng PUT, hoặc approve. matrix là bản đầy đủ như GET /address-matrix để áp thẳng vào cache. stale_segments chỉ có khi ma trận được sửa sau khi đã dịch, liệt kê câu thuộc cặp bị đổi; mỗi câu đó cũng có segment.updated riêng.

```
{
  "job_id": "job_7k2m9qxa",
  "reason": "edited",
  "version": 3,
  "status": "ready",
  "changed_cells": [
    {"from": "spk_2", "to": "spk_1", "term": "anh", "suggested_term": "cậu", "edited": true, "line_count": 5}
  ],
  "stale_segments": ["seg_00047", "seg_00052", "seg_00088", "seg_00091", "seg_00120"],
  "at": "2026-10-07T11:40:05Z"
}
```

##### ▸ credit.updatedKhoản giữ credit của job đổi trạng thái: giữ tạm khi tạo job hoặc chạy lại có tính phí, chốt khi job completed, hoàn khi failed, cancelled hoặc bị xoá. Phát sau khi transaction commit. Web cập nhật chip số dư và câu "6 credit đã được hoàn lại" mà không tải lại trang. Không lưu vào job_events. Đơn mua gói cập nhật chip bằng response, không qua sự kiện này. Ví dụ lấy từ job trailer_moi.

```
{
  "job_id": "job_5r8t2w6y",
  "run_no": 1,
  "kind": "dub",
  "status": "released",
  "credits": 6,
  "hold_id": "hld_9p3x7k2m",
  "balance": 24,
  "held": 0,
  "at": "2026-10-06T09:14:27Z"
}
```

##### ▸ pingMỗi 15 giây để giữ kết nối qua Nginx và phát hiện mất mạng. Không có id và không lưu vào Redis Stream.

```
{
  "at": "2026-10-07T10:39:28Z"
}
```

