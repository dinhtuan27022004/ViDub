## Hợp đồng API

### Định dạng dữ liệu chung (job.json)

Mỗi video có một file JSON. Thời gian tính bằng giây. Các endpoint câu thoại, nhân vật và ma trận xưng hô ở trên đọc và ghi đúng các trường này. Không còn trường `review_before_tts`: job luôn dừng ở `awaiting_speakers` (sau diarize) và `awaiting_review` (sau translate).

```
{
  "video": "phim_mau_01.mp4",
  "status": "awaiting_review",
  "source_lang": "zh",
  "background": "stems/phim_mau_01_bgm.wav",
  "speakers": {
    "spk_0": { "name": "Lão Trương", "voice_mode": "clone", "ref_audio": "refs/SPK_0.wav",
               "relation": { "age_group": "older", "gender": "male", "role": null } },
    "spk_1": { "name": "Nhân vật 2", "voice_mode": "clone_per_line", "ref_audio": "refs/SPK_1.wav",
               "relation": { "age_group": "younger", "gender": "male", "role": null } },
    "spk_2": { "name": "Nhân vật 3", "voice_mode": "voice", "voice_id": "voice_3h8d1x7k",
               "relation": { "age_group": null, "gender": null, "role": "superior" } }
  },
  "address_matrix": {
    "version": 3,
    "status": "ready",
    "self_terms": { "spk_0": "tôi", "spk_1": "tôi", "spk_2": "tôi" },
    "cells": [
      { "from": "spk_0", "to": "spk_1", "term": "anh", "suggested_term": "anh", "edited": false, "line_count": 31 },
      { "from": "spk_0", "to": "spk_2", "term": "sếp", "suggested_term": "sếp", "edited": false, "line_count": 4 },
      { "from": "spk_0", "to": "all", "term": null, "suggested_term": null, "edited": false, "line_count": 0 },
      { "from": "spk_1", "to": "spk_0", "term": "ông", "suggested_term": "ông", "edited": false, "line_count": 38 },
      { "from": "spk_1", "to": "spk_2", "term": "sếp", "suggested_term": "sếp", "edited": false, "line_count": 6 },
      { "from": "spk_1", "to": "all", "term": "mọi người", "suggested_term": "mọi người", "edited": false, "line_count": 2 },
      { "from": "spk_2", "to": "spk_0", "term": "ông", "suggested_term": "ông", "edited": false, "line_count": 7 },
      { "from": "spk_2", "to": "spk_1", "term": "anh", "suggested_term": "cậu", "edited": true, "line_count": 5 },
      { "from": "spk_2", "to": "all", "term": "mọi người", "suggested_term": "mọi người", "edited": false, "line_count": 11 }
    ],
    "approved_version": 3,
    "approved_at": "2026-10-07T10:47:12Z"
  },
  "segments": [
    {
      "id": "seg_00012",
      "start": 83.42, "end": 86.10,
      "speaker": "spk_0",
      "addressee": "spk_1",
      "text": "你怎么现在才来？",
      "words": [ { "w": "你", "start": 83.42, "end": 83.58 } ],
      "vi": "Sao giờ anh mới tới?",
      "translation": { "stale": false, "matrix_version": 3 },
      "flags": { "too_long": false, "overlap": false, "low_confidence": false, "address_mismatch": false },
      "tts": { "audio": "tts/12.wav", "duration": 2.61, "speed": 1.0 }
    }
  ]
}
```

- `status`: queued, running, awaiting_speakers, awaiting_review, completed, failed, cancelled. Runner ghi lại khi xuất job.json, khâu chỉ đọc.
- `speakers[].voice_mode`: clone (Giữ giọng gốc của nhân vật), clone_per_line (Giọng gốc theo từng câu: mẫu là đoạn gốc của chính câu, câu ngắn hoặc ồn thì lùi về `ref_audio` của nhân vật), voice (Chọn một giọng có sẵn, kèm `voice_id`).
- `speakers[].relation`: do address_suggest suy ra. age_group older, younger, peer hoặc null; gender male, female hoặc null; role superior, subordinate, peer hoặc null.
- `address_matrix`: hàng là người nói (`from`), cột là người nghe (`to` là speaker_id hoặc "all" cho Cả nhóm). `term` null khi cặp có 0 câu (ô "—"). `edited` true khi người dùng đổi khác `suggested_term` ("Về gợi ý" đặt lại term bằng suggested_term). Đường chéo nằm ở `self_terms`, một giá trị mỗi nhân vật. status suggesting khi address_suggest đang chạy, ready khi đã có gợi ý. Ma trận đã duyệt khi approved_version bằng version; mỗi lần PUT tăng version.
- `segments[].addressee`: người nghe của câu, speaker_id hoặc "all".
- `segments[].translation.stale`: true khi ô của cặp (speaker, addressee) đổi sau lần dịch câu này; approve ma trận thì retranslate các câu stale, trừ câu vi_edited=true (chỉ gắn `flags.address_mismatch`).
- `flags.address_mismatch`: hậu kiểm thấy câu không dùng đúng từ gọi hoặc từ tự xưng của ma trận; Duyệt phụ đề hiện "Cần kiểm tra".
- `segments[].speaker_source`, `speaker_confidence`, `speaker_reason`, `flags.speaker_conflict`: khâu diarize ghi khi gán người nói có LLM đọc kịch bản (docs/adr/1017); câu không lời mà bước này tách ra có `keep_original: true` (by rule hoặc llm).
- `segments[].vi_phrases`: câu Việt chia theo cụm lời gốc (chỗ diễn viên ngừng), nối bằng dấu cách đúng bằng vi; khâu translate và các tác vụ retranslate, shorten ghi, sửa vi thì bị xoá (docs/adr/1016).
- `segments[].tts.pieces`, `tts.split_mode`: mảnh của file tts ứng với từng cụm (start, end trên timeline; file_start, file_end trong file); khâu mix thêm placed_start, placed_end, atempo. `tts.mix_gain_db`: số dB khớp mức giọng gốc (docs/adr/1015).
- `attribution`: tóm tắt bước gán người nói có LLM (số đơn vị, LLM quyết bao nhiêu, mâu thuẫn, cặp gộp, lỗi chép đồng âm, mô tả nhân vật); `outputs.loudness_target`, `outputs.ducking_db`, `outputs.bleed`: độ to đích, mức hạ nhạc nền thực dùng và độ lọt giọng gốc trong nhạc nền.

