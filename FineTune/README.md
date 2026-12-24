# Dữ liệu YouTube cho fine-tune IndexTTS 2.5 (đợt 2)

Nguồn: `IndexTTS2_Finetune_YouTube_Dataset.xlsx` (55 video lẻ + 19 playlist/kênh, 5 miền). Mục tiêu: thêm
250–320 giờ **sạch**, cộng 371 giờ đợt 1 thành ~620–700 giờ. Toàn bộ dữ liệu nằm ở ổ 2T:
`/data2t/ViDub/finetune/youtube/`.

## Quy trình

| Bước | Việc | Công cụ (venv) | Đầu ra |
| --- | --- | --- | --- |
| 1 | Tải audio gốc | yt-dlp | `raw/…/<id>.opus`, `manifest/downloaded.tsv` |
| 2 | Vùng có lời trên audio gốc | Silero VAD v6 (speech, CPU) | `work/<id>/regions.json` |
| 3 | Tách giọng, chỉ trên vùng có lời | BS-RoFormer / htdemucs (demucs, GPU) | `work/<id>/vocals.flac` 24 kHz mono |
| 4 | Chép lời + cắt câu + lọc | faster-whisper large-v3 (speech, GPU) | `work/<id>/utts.jsonl`, `segments/…/<utt>.wav` |
| 5 | Đối chiếu chéo tiếng Việt | PhoWhisper-large (speech, GPU) | `work/<id>/verify.jsonl` (CER) |
| 6 | Chất lượng + người nói | UTMOS, ECAPA, gom cụm (bench, GPU) | `work/<id>/quality.jsonl`, `emb.npy` |
| 7 | Nhãn cảm xúc | Emotion2Vec+ | **chưa làm**: cần dựng venv mới (funasr) và tải model |
| 8 | Chốt manifest | phễu lọc, trần giờ (bench) | `final/manifest*.jsonl`, `funnel.tsv`, `stats.md` |
| 9 | Ghép với 371 h cũ, trích đặc trưng, train | `training/indextts25/*` | checkpoint |

Chạy Bước 2–8: `FineTune/scripts/preprocess.sh` (`--wait-download` để đợi Bước 1 xong). Script chạy cuốn chiếu theo lô
`BATCH_HOURS` (mặc định 10 giờ audio có lời): tách giọng một lô, rồi ASR, đối chiếu, chất lượng cho lô đó, lặp lại.
Mọi bước tuần tự, mỗi bước một tiến trình có trần RAM 10 GB (`scripts/mem-cap.sh`), chạy lại an toàn (`work/<id>/<bước>.done`).
Cấu hình: `configs/preprocess.yaml`. Log: `/data2t/ViDub/finetune/youtube/logs/preprocess.log` và `step*.log`.

## Tiền xử lý: quyết định và số đo (18/12/2026)

Máy: RTX 3060 12 GB, nhưng một dịch vụ khác giữ sẵn 5,5 GB VRAM, nên mọi bước GPU phải vừa khoảng 6 GB. RAM 31 GB.

- **VAD trước, tách giọng sau.** Đo trên audio gốc, tỉ lệ thời lượng có lời: phim lồng tiếng 48–63%, kịch truyền thanh
  80–97%, bình luận 93–95%, TVC 57–89%. Chỉ tách giọng phần có lời (các vùng ghép liền, cách nhau 0,3 s im lặng; bảng
  ánh xạ mốc ở `regions.json`). Cách này giảm khoảng 25% khối lượng mọi bước sau, riêng phim giảm khoảng 40%.
- **Tách giọng theo miền.** BS-RoFormer viperx RTF 0,25 (batch 2 hay 4 như nhau); htdemucs RTF 0,06. RoFormer cho
  dubbing_vi và tvc_vi (tiếng Việt, nhiều nhạc nền). htdemucs cho sports_vi (ít nhạc), drama_en và drama_zh (chỉ trộn
  ~10% để chống quên). Nếu dùng RoFormer cho tất cả thì khoảng 6 ngày GPU; phương án này khoảng 2,5–3 ngày.
- **Cắt câu theo mốc từ của Whisper.** Cắt ở dấu kết câu hoặc khoảng lặng ≥ 0,35 s khi câu đã đủ độ dài tối thiểu.
  Không bao giờ cắt nối qua hai vùng VAD. Khi quá 12 s thì lùi về chỗ lặng dài nhất phía trước. Câu bị cắt cưỡng bức
  (hai từ dính nhau) bị bỏ.
- **Tiếng Trung:** mồi Whisper bằng `initial_prompt` để có dấu câu và chữ giản thể. Không có mồi thì câu không có dấu
  câu, bị cắt giữa từ và gộp lời hai nhân vật. Bộ lọc ảo giác bắt câu kiểu "请不吝点赞 订阅 转发…" mà Whisper bịa trên
  đoạn nhạc.
- **Lệch xlsx:** độ dài tối thiểu của drama_zh/drama_en hạ từ 3 s xuống 1,5 s, vì kịch là hội thoại: câu 3 s thường gộp
  hai nhân vật.
- **no_speech:** chế độ batch của faster-whisper cho no_speech ~0,6 cả với câu chép tốt, nên chỉ bỏ khi no_speech > 0,6
  **và** avg_logprob < −1 (quy tắc gốc của Whisper).
- **PhoWhisper-large:** chuyển sang safetensors fp16 ở `/data2t/ViDub/finetune/models/` vì bản .bin fp32 vượt trần
  RAM khi nạp. Hết VRAM thì chia đôi lô, không lui về CPU. Đã thử CTranslate2 int8 nhưng không nhanh hơn.
  Tốc độ ~0,27 s/câu. Ngưỡng CER 0,10 như đợt 1. Câu bị bỏ phần lớn là mốc từ lệch ở ranh giới câu (một chữ bị gán
  sang câu bên cạnh) hoặc Whisper chép sai từ.
- **Người nói:** gom cụm ECAPA trong từng video với ngưỡng 0,55. Thử trên một tập phim: 0,55 cho 9 cụm chính hợp lý;
  0,6 trở lên bắt đầu gộp nhầm nhiều người. Câu ≥ 3 s có cosine nửa đầu/nửa sau < 0,25 bị coi là lẫn hai người nói và
  bị bỏ.

### Chạy thử 5 video (một video mỗi miền, trừ drama_en)

| Miền | Thô | Sạch | Tỉ lệ giữ |
| --- | ---: | ---: | ---: |
| dubbing_vi (1 tập phim cổ trang, 44 phút) | 0,73 h | 0,15 h | 20% |
| tvc_vi (2 video) | 0,2 h | 0,1 h | 47% |
| sports_vi (1 video) | 0,2 h | 0,13 h | 66% |
| drama_zh (1 video, 35 phút) | 0,6 h | 0,1 h | 17% |

**Phim lồng tiếng giữ ít hơn nhiều so với ước tính 50–60% của xlsx:** chỉ 53% thời lượng có lời, sau đó CER lọc
thêm 35%. Nếu tỉ lệ này đúng cho cả miền thì 221 h thô chỉ còn khoảng 45 h sạch, so với mục tiêu 100–120 h. Số chắc
chắn có sau khi chạy hết (`final/stats.md`).

## Bước 1: tải audio

```bash
FineTune/scripts/step1_download.sh all        # sources -> list -> plan -> download
FineTune/scripts/step1_download.sh status     # giờ đã tải theo miền, dung lượng, video lỗi
FineTune/scripts/step1_download.sh download --domain sports_vi --limit 5   # tải thử một phần
```

Cấu hình: `configs/step1_download.yaml` (ngân sách giờ thô theo miền, trần riêng từng kênh, nhịp nghỉ).
Chạy lại an toàn: yt-dlp ghi `manifest/archive.txt`, video đã có thì bỏ qua; video lỗi tự tải lại 3 lượt,
còn lỗi thì nằm ở `logs/failed.tsv`.

- **Cách chọn video.** Video lẻ: lấy hết. Playlist/kênh: lọc 10 s ≤ thời lượng ≤ 45.000 s, bỏ live, tối đa 80
  video/nguồn, rồi chia phần ngân sách còn lại của miền đều cho các nguồn (nguồn thiếu hàng nhường phần dư).
  Ngân sách thô = mục tiêu sạch tối đa ÷ 0,55: dubbing_vi 220 h, các miền khác 90 h.
- **Định dạng.** Giữ nguyên luồng audio gốc (opus 48 kHz stereo, ~60 MB/giờ), không chuyển mã ở bước này. Bước
  2–3 mới đổi sang 24 kHz mono.

### Kết quả liệt kê và kế hoạch (18/12/2026)

| Miền | Video | Giờ thô dự kiến | Ngân sách | Ghi chú |
| --- | ---: | ---: | ---: | --- |
| dubbing_vi | 184 | 221,0 | 220 | 10 video lẻ 35 h + 3 playlist phim bộ + kênh Mê Phim Lồng Tiếng 88 h |
| tvc_vi | 1.696 | 89,3 | 90 | xlsx chỉ có 7,6 h; bù bằng 14 kênh studio thu âm (mục dưới) |
| sports_vi | 362 | 78,3 | 90 | Mỗi kênh BLV ≤ 15 h thô (≈ 5–8 h sạch) |
| drama_en | 45 | 92,7 | 90 | 5 video lẻ 12,6 h + 40 tập playlist Radio Drama |
| drama_zh | 11 | 80,5 | 90 | 10 video lẻ 71 h; playlist 有声小说 chỉ còn 1 video |
| **Tổng** | **2.298** | **561,9** | 580 | ~33 GB opus |

### Nguồn TVC bổ sung (18/12/2026)

Nguồn TVC trong xlsx chỉ có 7,6 h thô vì là vài playlist mẫu giọng nhỏ, cộng thêm trần 80 video/kênh. Khi liệt kê
**cả kênh** thì các studio thu âm có hàng nghìn clip. 14 kênh được thêm vào `extra_sources` trong
`configs/step1_download.yaml`, không sửa xlsx:

| Nguồn | Nội dung | Giờ còn sau lọc | Lấy (giờ thô) |
| --- | --- | ---: | ---: |
| ch_radioad | Radio Ad: MC nam/nữ 3 miền, mỗi clip đọc một lượt | 91 | 8,6 |
| ch_tvc24_phimdn | TVC24: phim doanh nghiệp có lời bình | 27 | 8,5 |
| ch_tvc24, ch_tvc24_khaitruong | TVC24: quảng cáo khuyến mại | 87 + 58 | 8,0 + 4,0 |
| ch_ycn_media | YCN Media: thu âm quảng cáo giọng Bắc | 60 | 8,0 |
| ch_tav | TAV cả kênh, có video tổng hợp giọng 45–70 phút | 12 | 7,2 |
| ch_trungvoice | Trung Zep Audio: lời bình, phim DN, TVC (nam Bắc) | 7,6 | 7,1 |
| ch_tanphong | Tân Phong: mẫu giọng 3 miền, lời bình | 9 | 6,1 |
| ch_vnvo, ch_3sm_voice, ch_tiengvang | Studio nhỏ | 6 + 3 + 5,7 | 5,0 + 2,9 + 4,2 |
| ch_thuamphatloa, ch_thuam_giare, ch_thuam_khaitruong | Kênh phát loa, chỉ lấy video không lặp | 16 + 12 + 10 | 5,1 + 4,0 + 3,0 |

- Lọc theo tiêu đề (`title_exclude`): bỏ nhạc/karaoke/MV, hướng dẫn, dịch vụ cho thuê, giọng tiếng Anh/Trung. Kênh
  `phongthu_hcm2009` đã xem nhưng loại vì gần như toàn nhạc.
- `skip_loops`: bỏ tiêu đề "phát loa / khai trương / rao bán / xả hàng / đồng giá". Loại video này thường lặp một
  câu quảng cáo 30–60 s nhiều lần trong một video. Video "khuyến mại" của TVC24 vẫn có thể lặp, nên **Bước 4 phải
  bỏ câu trùng lời trong cùng video** (giữ một bản).
- `order: spread`: với kênh lớn, chọn rải đều theo thời gian (xáo trộn cố định theo source_id) thay vì chỉ lấy
  video mới nhất, để có nhiều giọng MC hơn.
- Ngân sách 90 h chia đều cho các nguồn, nên kênh nhỏ lấy gần hết còn Radio Ad chỉ lấy 8,6/30 h. Muốn nghiêng về
  Radio Ad thì tăng `domain_raw_hours.tvc_vi`, hoặc hạ `max_hours` của kênh nhỏ.
- Giới hạn: TVC có ít người nói (mỗi studio vài MC) và nhiều nhạc nền. Với tỉ lệ giữ ~55% thì còn ~49 h sạch;
  thực tế có thể thấp hơn vì clip ngắn nhiều khoảng lặng và có lời lặp. Biết chắc sau Bước 4–5.

Vấn đề nguồn phát hiện khi liệt kê:

- `pl_tinhyeubaotap` (Tình Yêu Bão Táp) trả về 0 video: playlist đã xoá hoặc để riêng tư.
- `pl_tongtaigianhvo` chỉ còn 3 video (2 video mới, 1 trùng video lẻ số 4).
- `pl_yousheng_zh` chỉ còn 1 video (9,5 h).
- `ch_truyensen3s`: một video đã dài 3,4 h nên chỉ lấy 1 video (trần 3 h/giọng).
- **tvc_vi** từ xlsx chỉ đạt ~7,6 h thô; đã bù bằng nguồn bổ sung (mục trên).
- YouTube cần bộ giải JS (EJS) để giải n-challenge; máy chưa cài nên thỉnh thoảng gặp HTTP 403. Tải lại là
  được, script tự tải lại 3 lượt.
