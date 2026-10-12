# 0700. Adapter separate.demucs: gọi thẳng get_model/apply_model, xử lý theo khối, stem PCM16 hoặc float

- Trạng thái: chấp nhận
- Phạm vi: dubcore/dubcore/adapters/separate/demucs.py, khối stages.separate của configs/pipeline.yaml

## Bối cảnh

Kế hoạch (mục Adapter dự kiến, demucs) ghi "gọi demucs.separate.main([...]) hoặc CLI, không dựa vào
demucs.api" vì lúc viết chưa kiểm được gói PyPI có module api hay không. docs/dev/envs.md đã kiểm: demucs 4.1.0
có `demucs.api.Separator`, và chính `separate.main` dựng `Separator` rồi gọi `get_model` + `apply_model`.
Gọi `separate.main` có ba nhược điểm cho adapter: nạp model ở mỗi lần gọi (load() thành rỗng, hợp đồng vòng đời
"load hai lần không nạp lại" không còn ý nghĩa), không có callback tiến độ (chỉ tqdm ra stderr), và giữ cả bốn
stem của cả file trong RAM (phim 90 phút, 44,1 kHz stereo float32: khoảng 4 GB cho bốn stem cộng bản gốc).
`--clip-mode rescale` mặc định còn hạ cả track khi có mẫu vượt 1,0, làm vocals + bgm không còn bằng gốc.

## Quyết định

- load() gọi `demucs.pretrained.get_model(name, repo=<thư mục cục bộ>)` (LocalRepo, không gọi mạng; thiếu
  `<model>.yaml` thì MODEL_LOAD_FAILED trước khi import torch) rồi đưa model lên device. separate() làm đúng các
  bước của `Separator.separate_tensor` (chuẩn hoá theo trung bình và độ lệch chuẩn của kênh trung bình, nhưng tính
  trên cả file) và `apply_model(..., split=True, segment, shifts, overlap, callback)`; callback đổi thành tiến độ.
- Xử lý theo khối 120 s, đọc thêm 4 s ngữ cảnh mỗi bên, trộn chéo tuyến tính 1 s ở chỗ nối (tổng trọng số luôn
  bằng 1). Đo trên clip_30s_en với khối 10 s: chênh lệch quanh chỗ nối nhỏ hơn chênh lệch do dịch ngẫu nhiên
  (shifts), không nghe thấy.
- two_stems chỉ nhận "vocals". Phần nền mặc định là gốc trừ vocals (`other_method: minus`, cập nhật
  12/10/2026), `add` (tổng các stem còn lại, mặc định của CLI) vẫn chọn được. Lý do: khâu mix và bộ kiểm thử
  chung đòi vocals + bgm dựng lại bản gốc (SNR tái tạo > 20 dB), mà các model con của bag htdemucs_ft được
  huấn luyện riêng cho từng stem nên tổng bốn stem lệch xa bản gốc. Đo trên en_5s (chuẩn hoá -20 LUFS, 44,1 kHz
  stereo, CPU): htdemucs_ft add 14,9 dB, htdemucs add 20,9 dB, minus 66,2 dB với cả hai model (giới hạn bởi
  PCM16). Với `minus`, phần lời model không bắt được nằm lại trong bgm, đúng nghĩa "nhạc nền cùng mọi âm thanh
  còn lại" của kế hoạch; với `add` phần đó mất hẳn khỏi bản trộn.
- Stem ghi PCM16 khi đỉnh không quá 1,0, ngược lại giữ float32 (không cắt, không hạ mức) để vocals + bgm vẫn
  dựng lại bản gốc; khâu separate đưa về đúng độ dài và 44,1 kHz stereo bằng fit_stem.
- shifts > 0 dùng `random.randint`: adapter đặt seed cố định theo khối để chạy lại cho cùng kết quả.
- Tiến độ: callback của `apply_model` chỉ có `audio_length` khi người gọi đặt trong `callback_arg` (Separator
  làm vậy), nên adapter truyền `callback_arg={"audio_length": độ dài khối}` và tính tỉ lệ theo (model trong bag,
  lần dịch, segment_offset + độ dài đoạn) bằng `pass_fraction`. Clip 30 s báo tiến độ sau từng đoạn 7 s thay
  vì nhảy thẳng tới cuối khối.
- segment kiểm trong [1; 7,8] lúc tạo adapter và so với `max_allowed_segment` của model lúc nạp
  (INVALID_ADAPTER_PARAMS). device cuda mà máy không có CUDA thì MODEL_LOAD_FAILED.
- vram_gb khai báo 3,0 (README, segment 7–8 s), chưa đo trên máy nhóm vì GPU máy dev đang bận.

## Hệ quả

- Bộ nhớ RAM giới hạn theo cỡ khối, không theo độ dài phim; tiến độ báo theo từng đoạn tách.
- SNR dựng lại (vocals + bgm so với gốc) trên clip_30s_en, htdemucs, CPU, shifts 1: 34,5 dB (ngưỡng 20 dB).
