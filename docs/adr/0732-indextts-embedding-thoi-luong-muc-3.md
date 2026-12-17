# 0732. IndexTTS 2.5: mức 3 (embedding thời lượng) chỉ khi checkpoint có duration_emb.pt

- Trạng thái: chấp nhận (11/10/2026)
- Phạm vi: dubcore/dubcore/adapters/tts/indextts.py (`_IndexTTS25`, `_install_hooks`), presets.tts.indextts25_vi

## Bối cảnh

- Kế hoạch đặt mức 3 (TOKENS kèm embedding thời lượng, khoá `indextts25_vi_m3`) sau đợt fine-tune GĐ2 nhưng
  không nói checkpoint lưu embedding ở đâu. Ở d9e41aa, `gpt/model_v2.py` dựng `conds_latent` có ô thời lượng cuối;
  nhánh 2.5 (campplus) đặt ô này bằng vector 0 (dòng 768), 2.0 dùng `speed_emb`.
- Checkpoint chính `ckpt_main` (r3_040000, docs/adr/0407) chỉ fine-tune GPT + hàng lang 'vi', không học
  embedding thời lượng.

## Quyết định

- Quy ước file: `<model_dir>/duration_emb.pt`, tensor `[N, model_dim]` (hoặc dict có khoá `weight`); hàng t là
  embedding của T = t token. Bước xuất checkpoint GĐ2 ghi file này.
- Tham số `duration_embedding` (mặc định false) chỉ hợp lệ khi `forced_stop=true`. Khi bật và file có: bọc
  `gpt.prepare_gpt_inputs` để đặt hàng `min(T, N−1)` vào ô thời lượng cuối của `conditional_latents` cho từng
  đoạn, đồng thời vẫn ép dừng tại T (mức 2). Sai kích thước báo `MODEL_LOAD_FAILED`.
- Khai báo `capabilities.duration_embedding = duration_embedding and TOKENS`; lúc nạp, nếu thiếu file thì ghi cảnh
  báo và hạ capabilities về False. Yêu cầu `use_duration_embedding` khi không có embedding chạy mức 2,
  `meta.duration_level_fallback = 2`. DurationController cũng tự hạ mức 3 về 2 khi capabilities báo False.
- Preset `indextts25_vi` để `duration_embedding: false` (ckpt_main chưa có); preset checkpoint GĐ2 do
  scripts/register_ckpt.py sinh bật cờ này khi checkpoint có file.

## Hệ quả

- GET /system/capabilities chỉ liệt kê mức 3 cho checkpoint có embedding; bench `duration_modes: [1, 2, 3]` ghi
  mức 3 là skipped cho các preset còn lại.
