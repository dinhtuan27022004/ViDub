# 0407. Checkpoint chính của indextts25_vi là run3 bước 40000 (r3_040000)

- Trạng thái: chấp nhận
- Phạm vi: models.lock.yaml (indextts25_vi-ckpt_main), $DUB_DATA_DIR/models/indextts25_vi/ckpt_main

## Bối cảnh

Nhóm đã fine-tune IndexTTS-2.5 cho tiếng Việt trong dự án `/data_hdd/Vidub/do-an-long-tieng-indextts`
(gộp LoRA vào `gpt.pth`, các file khác giữ của IndexTTS-2.5). Có các checkpoint r1 (LR 2e-5, 5e-5), r2 (bước
24k–55,59k), r3 (24k–55,59k), r3p/r3p1 (pilot). `finetune_info.json` chỉ có loss, không so được giữa các lượt
vì tập dev khác nhau. Chương 4.5 của báo cáo chọn r2_028000 theo CER dev; sau đó nhóm chốt r3_040000
(docs/cai-thien-nguoi-noi-va-giong.md, mục 5, ngày 09/10/2026) và `checkpoints/IndexTTS-2.5-vi` trỏ tới
r3_040000.

Số đo của nhóm (bao-cao-do-an/so-lieu/tong-hop-danh-gia-tts.csv, results/dubbing/ab_*), chưa đo lại bằng
`dubcore.bench`:

| Bộ đo | Chỉ số | r2_028000 | r3_040000 |
|---|---|---|---|
| dev 100 câu | CER / WER | 0,032 / 0,074 | 0,033 / 0,081 |
| dev 100 câu | SS ECAPA / SS WavLM / UTMOS | 0,741 / 0,946 / 2,90 | 0,769 / 0,951 / 2,79 |
| test zero-shot 180 câu, 25 người nói chưa nghe | CER / WER | 0,031 / 0,072 | 0,043 / 0,095 |
| test zero-shot 180 câu | SS ECAPA / SS WavLM / UTMOS | 0,726 / 0,950 / 2,54 | 0,762 / 0,954 / 2,45 |
| ESD 86 câu mẫu tiếng Anh | CER / SS ECAPA / khớp cảm xúc | 0,007 / 0,460 / 51% | 0,004 / 0,502 / 72% |
| A/B lồng tiếng 72 câu phim (giọng mẫu ghép) | SS câu gốc↔câu lồng / CER | 0,218 / 0,168 | 0,282 / 0,291 |

So sánh theo cặp r2 → r3 trên câu phim: ΔCER +0,097 [0,031; 0,167], ΔUTMOS −0,12 [−0,22; −0,02].
Mốc IndexTTS-2.5 gốc trên test: CER 0,714 (chưa học tiếng Việt); dinhthuan (IndexTTS2 cộng đồng): CER 0,014,
SS 0,678.

## Quyết định

`indextts25_vi/ckpt_main` = r3_040000 (source local, step 40000, `runs/run3/step_040000.pt`, sha256 của
`gpt.pth` ghi trong khoá), theo quyết định đã chốt của nhóm: ưu tiên giống giọng (SS ECAPA tăng ở mọi bộ) và
giữ cảm xúc khi mẫu là tiếng Anh/Trung (đúng tình huống lồng tiếng phim), chấp nhận CER câu phim cao hơn r2.
`indextts25_vi/config.yaml` trỏ `ckpt_main/config.yaml` (giống hệt config của IndexTTS-2.5).

## Hệ quả

- Smoke test trên GPU: IndexTTS2.5 (infer_v2_5, lang 'vi', text_normalization=False) nạp ckpt_main và sinh câu
  tiếng Việt; PhoWhisper-small chép lại đúng hoàn toàn; đỉnh VRAM (torch reserved) 7,2 GB ở fp32.
- r2_028000 là phương án dự phòng khi cần CER thấp: thêm mục khoá với `link: {path: .../checkpoints/r2_028000}`
  (preset `indextts25_vi_s028000` do scripts/register_ckpt.py ghi). Bảng baseline cuối GĐ1 phải đo lại cả hai
  bằng `python -m dubcore.bench run --suite gate` trước khi đổi mặc định ở GĐ3.
