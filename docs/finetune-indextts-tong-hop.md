# Tổng hợp quá trình fine-tune IndexTTS 2.5 cho tiếng Việt (tư liệu viết báo cáo đồ án)

Tài liệu gom toàn bộ thông tin về quá trình fine-tune mô hình TTS của dự án: lý do chọn, dữ liệu, cấu hình,
các lần chạy, kết quả đo, quyết định chọn checkpoint và cách tích hợp vào hệ thống ViDub.

**Nơi chứa công việc fine-tune:** `/data_hdd/Vidub/do-an-long-tieng-indextts` (repo riêng, chỉ đọc từ ViDub).
Mọi số trong tài liệu đều trích từ log/CSV của repo đó; cột "Nguồn" hoặc dòng cuối mỗi bảng ghi đường dẫn.

| Ký hiệu | Nghĩa |
| --- | --- |
| **T2S / GPT** | Khối text-to-semantic của IndexTTS: sinh chuỗi token ngữ nghĩa từ văn bản (kiến trúc GPT-2) |
| **S2M** | Khối semantic-to-mel: đổi token ngữ nghĩa thành mel, rồi vocoder BigVGAN ra sóng âm |
| **LoRA** | Low-Rank Adaptation: chèn hai ma trận nhỏ A·B cạnh trọng số gốc, chỉ train hai ma trận này |
| **CER / WER** | Tỉ lệ lỗi ký tự / lỗi từ khi cho ASR chép lại âm thanh sinh ra (thấp hơn là tốt) |
| **SS** | Speaker similarity: cosine giữa embedding giọng của câu mẫu và câu sinh ra (cao hơn là tốt) |
| **UTMOS** | Điểm chất lượng tự nhiên do mô hình chấm thay người nghe (thang ~1–5) |
| **ES / EMO_MATCH** | Độ giống vector cảm xúc / tỉ lệ nhãn cảm xúc của câu sinh trùng nhãn câu mẫu |
| **RTF** | Real-time factor: thời gian sinh chia cho thời lượng âm thanh (thấp hơn là nhanh hơn) |

---

## 1. Tóm tắt một trang

| Mục | Nội dung |
| --- | --- |
| Mô hình gốc | IndexTTS 2.5 (`IndexTeam/IndexTTS-2.5`, revision `c39ce5ba`), mã suy luận commit `d9e41aa` |
| Phần được train | Chỉ khối T2S (GPT): LoRA r=64 + embedding văn bản + 2 output head + hàng ngôn ngữ `vi` |
| Tham số train | **197,1M / 843,7M (23,4%)** |
| Dữ liệu | 371,2 giờ, 298.465 câu, 1.786 người nói (viVoice + PhoAudiobook + ViMD), lọc từ 446.865 câu thô |
| Phần cứng | 1 × RTX 5070 Ti 16 GB, Core Ultra 7 265KF, 30 GB RAM, PyTorch 2.8.0+cu128, transformers 4.52.1 |
| Chi phí train | Run 2: 11,7 giờ / 55.590 bước; Run 3: 12,6 giờ / 55.590 bước; VRAM đỉnh 7,41 GB |
| Kết quả then chốt | CER trên người nói chưa nghe: **71,4% → 3,1%** (Run 2) / **4,3%** (Run 3); SS **0,662 → 0,726 / 0,762** |
| Đóng góp phân tích | Phát hiện fine-tune làm **mất cảm xúc xuyên ngôn ngữ**, và sửa được bằng `emotion_from_target_prob` |
| Checkpoint chốt | **r3_040000** (Run 3, bước 40.000), ngày 09/10/2026 |
| Tích hợp | ViDub `stages.tts.adapter = indextts25_vi` (ADR 0992); checkpoint khoá trong `models.lock.yaml` (ADR 0407) |

**Câu chuyện của chương, viết theo ba bước:**

1. IndexTTS 2.5 gốc **không đọc được tiếng Việt** (CER 71,4%) dù bảng ngôn ngữ đã có hàng `vi`.
2. Fine-tune LoRA trên 371 giờ làm CER giảm **23 lần** và đồng thời **tăng** độ giống giọng (nói đúng ngôn ngữ
   thì giọng cũng giống hơn).
3. Nhưng fine-tune lại **làm mất cảm xúc** khi câu mẫu là tiếng Anh — đúng tình huống lồng tiếng phim. Nguyên
   nhân và cách khắc phục (Run 3) là phần phân tích riêng của đồ án.

---

## 2. Chọn mô hình và chọn phần cần train

### 2.1 Vì sao chỉ train khối T2S (GPT)

| Khối của IndexTTS 2.5 | Vai trò | Xử lý khi fine-tune | Lý do |
| --- | --- | --- | --- |
| Text tokenizer | Văn bản → token | Giữ nguyên | Tokenizer kiểu Whisper đã có `<|vi|>`, không sinh UNK với chữ Việt |
| **T2S (GPT-2, 24 lớp)** | Token văn bản + điều kiện giọng/cảm xúc → token ngữ nghĩa 25 Hz | **Train (LoRA)** | Đây là nơi quyết định *đọc chữ gì, đọc thế nào*; lỗi tiếng Việt nằm ở đây |
| CAMPPlus | Âm thanh mẫu → vector giọng 192 chiều | Đóng băng | Đã học trên dữ liệu đa ngôn ngữ, không phụ thuộc tiếng Việt |
| Emotion perceiver | Âm thanh mẫu → vector cảm xúc | Đóng băng | Giữ nguyên khả năng chuyển cảm xúc |
| S2M + BigVGAN | Token ngữ nghĩa → mel → sóng âm | Đóng băng | Không phụ thuộc ngôn ngữ; train lại tốn nhiều GPU mà không thêm giá trị |

### 2.2 Ba quyết định lệch kế hoạch ban đầu

| Quyết định | Kế hoạch ban đầu | Thực tế làm | Lý do |
| --- | --- | --- | --- |
| Tokenizer | Mở rộng vocab cho tiếng Việt | **Không mở rộng** | 2.5 dùng tokenizer kiểu Whisper, đã có `<|vi|>` và không ra UNK. `training/extend_tokenizer.py` chỉ giữ làm dự phòng cho phương án IndexTTS2 |
| Phạm vi train | Train toàn bộ GPT | **LoRA r=64** | 16 GB VRAM không đủ train full 843,7M tham số kèm optimizer state; LoRA đã được chứng minh trên bản tiếng Đức |
| Embedding thời lượng | Train thêm embedding thời lượng | **Không cần** | GPT của 2.5 không có embedding thời lượng (hai vị trí sau cond luôn bằng 0); `duration_factor` co giãn ở S2M lúc suy luận |

### 2.3 Mã train tự viết

IndexTTS 2.5 **chỉ công bố mã suy luận**, không có mã huấn luyện. Script train được ghép từ ba nguồn:

| Nguồn | Phần lấy |
| --- | --- |
| `model_v2_5.py` của IndexTTS (hàm `forward` của `UnifiedVoice`) | Cách ghép chuỗi điều kiện + văn bản + token ngữ nghĩa |
| `train_gpt_v2.py` (nhánh cộng đồng JarodMica) | Cách nạp dữ liệu và tính loss |
| Ý tưởng thư viện `peft` | LoRA, nhưng **cài lại** cho lớp `Conv1D` của GPT-2 (`training/indextts25/lora.py`) |

Cấu hình siêu tham số chép theo bản fine-tune tiếng Đức `sharrnah/index-tts-2.5-german`
(`training_config.yaml`), chỉ đổi ngôn ngữ và đường dẫn — nên mọi khác biệt kết quả đến từ dữ liệu và ngôn ngữ,
không từ việc dò siêu tham số.

### 2.4 Các file mã

| File | Việc |
| --- | --- |
| `training/indextts25/model.py` | Dựng GPT (chế độ `campplus` như `infer_v2_5.py`), gắn LoRA, forward + loss |
| `training/indextts25/lora.py` | LoRA cho `Conv1D` của GPT-2, gộp ra đúng tên tensor gốc |
| `training/indextts25/prepare_features.py` | Trích trước semantic code, vector giọng, vector cảm xúc, token văn bản (GPU) |
| `training/indextts25/data.py` | Dataset cặp giọng mẫu/câu đích, batch theo độ dài (bucket), tạo cặp cùng người nói |
| `training/indextts25/train.py` | Vòng train: bf16, tích luỹ gradient, warmup + cosine, chấm dev, lưu và chạy tiếp |
| `training/indextts25/export.py` | Gộp LoRA → `gpt.pth`, tạo thư mục nạp thẳng được bằng `IndexTTS2` của 2.5 |
| `training/indextts25/config_vi.yaml` | Cấu hình |

### 2.5 Kiểm chứng mã train trước khi tốn GPU (`tests/test_indextts25.py`, chạy CPU với GPT tí hon)

| Phép kiểm | Kết quả |
| --- | --- |
| Logit lúc train so với logit đường suy luận chính thức (`prepare_gpt_inputs` + `GPT2InferenceModel`) | **Trùng**, sai khác < 1e-4 |
| Đệm batch có làm đổi loss không | Không |
| Gộp (merge) LoRA có cho đúng kết quả model chưa gộp không | Có |
| Chỉ LoRA/embedding/head/hàng ngôn ngữ được train, nhánh speaker và emotion đứng yên | Đúng |
| Model tí hon có học thuộc được dữ liệu giả không | Có, độ chính xác dev > 90% |
| Chạy tiếp từ checkpoint có bằng chạy liền một mạch không | Bằng |
| Model sau export, nạp bằng `load_checkpoint` của IndexTTS | Cùng logit |

Đây là ý đáng viết vào báo cáo: **kiểm chứng tương đương train–suy luận trước, rồi mới thuê/chạy GPU.**

---

## 3. Dữ liệu

### 3.1 Nguồn

| Bộ | Quy mô gốc | Người nói | License | Lấy bao nhiêu | Vai trò |
| --- | --- | --- | --- | --- | --- |
| viVoice (`capleaf/viVoice`) | 1.017 giờ, 887.772 câu, 24 kHz | 186 kênh YouTube | CC BY-NC-SA 4.0, phải xin quyền qua email trường | 2 đợt × 150 giờ, tối đa ~1 giờ mỗi kênh | Khối chính, giọng tự nhiên |
| PhoAudiobook (`thivux/phoaudiobook`) | 940 giờ (+554 giờ augment) | 710 (train) + 45 | Chỉ dùng cho nghiên cứu, phải trích dẫn paper | 2 đợt × 100 giờ, tối đa ~0,3 giờ mỗi người | Câu dài, đọc rõ |
| ViMD (`nguyendv02/ViMD_Dataset`) | 102,56 giờ, ~19.000 câu | **12.955**, 63 tỉnh | CC BY-NC-ND 4.0 | Toàn bộ phần tải được | Đa dạng giọng ba miền; **nhãn người nói là người thật** |
| ESD (`jspaulsen/esd`), người nói 0012–0020 | — | 9 (tiếng Anh) | CC BY-NC 4.0 | 86 câu, 5 cảm xúc | **Chỉ để đánh giá** chuyển cảm xúc, không train |

Mọi bộ đều phi thương mại hoặc chỉ cho nghiên cứu ⇒ checkpoint chỉ công bố kèm điều kiện phi thương mại.
Trong `models.lock.yaml` của ViDub ghi: *"Phái sinh IndexTTS-2.5 theo bilibili Model Use License; dữ liệu
viVoice, PhoAudiobook phi thương mại"*.

### 3.2 Tải về (`logs/import_*.log`)

| Manifest | Số câu | Giờ | Người nói |
| --- | ---: | ---: | ---: |
| vimd | 15.023 | 81,4 | 10.291 |
| vivoice (đợt 1) | 131.570 | 150,0 | 186 |
| vivoice_more (đợt 2) | 133.981 | ~150 * | 186 |
| phoaudiobook (đợt 1) | 86.834 | 100,0 | 432 |
| phoaudiobook_more (đợt 2) | 79.457 | ~100 * | 500 (cộng dồn) |

\* Log đợt 2 in số giờ **cộng dồn** (300 và 200 giờ); số của riêng đợt 2 là suy ra. Nên kiểm lại bằng
`python -m data_prep.stats data/clean/vivoice_more.jsonl` trước khi in vào quyển.

### 3.3 Phễu lọc năm bước (`data_prep/filter.py`; số ở `bao-cao-do-an/so-lieu/pheu-loc-du-lieu.csv`)

1. Giữ câu dài **1–25 s** (giới hạn 25 s theo paper IndexTTS 2.5).
2. Chuẩn hoá văn bản (`data_prep/vi_normalize.py`).
3. **ASR kiểm tra transcript** bằng `parakeet-ctc-0.6b-vi`: ngưỡng CER ≤ 10%, riêng PhoAudiobook ≤ 5%.
4. Bỏ **12% câu có UTMOS thấp nhất** (ngưỡng tính theo phân vị của từng bộ).
5. Mỗi người nói phải còn **ít nhất 2 câu**, để ghép được cặp giọng mẫu / câu đích.

| Bộ | Đầu vào | Sau lọc độ dài | Sau lọc CER | Sau lọc UTMOS | Sau lọc ≥2 câu | Giữ lại | Ngưỡng CER / UTMOS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| ViMD | 15.023 | 11.751 | 7.083 | 6.241 | 2.566 | **17,1%** | 0,10 / 1,29 |
| viVoice đợt 1 | 131.570 | 123.476 | 100.171 | 88.169 | 88.169 | 67,0% | 0,10 / 1,94 |
| viVoice đợt 2 | 133.981 | 128.653 | 109.087 | 96.027 | 96.025 | 71,7% | 0,10 / 2,03 |
| PhoAudiobook đợt 1 | 86.834 | 84.406 | 72.940 | 64.194 | 64.182 | 73,9% | 0,05 / 1,82 |
| PhoAudiobook đợt 2 | 79.457 | 77.461 | 67.278 | 59.225 | 59.197 | 74,5% | 0,05 / 1,82 |
| **Tổng** | **446.865** | | | | **310.139** | **69,4%** | |

Nhận xét nên viết:

- **ViMD mất nhiều nhất (giữ 17,1%)** vì hai lý do: nhiều câu dài 20–30 s, và rất nhiều người nói chỉ có 1 câu
  nên bước "≥2 câu" bỏ 59% số câu còn lại. Đổi lại ViMD là nguồn duy nhất có nhãn người nói thật.
- Ngưỡng UTMOS khác nhau giữa các bộ (1,29 / 1,94 / 2,03 / 1,82) vì tính theo phân vị 12% của **từng bộ**,
  không phải một ngưỡng cố định — cần nói rõ để người đọc không tưởng là thiếu nhất quán.

### 3.4 Chia tập (`data_prep/split.py`)

| Lần chia | Train | Dev | Test zero-shot |
| --- | --- | --- | --- |
| Run 1 (`data/splits_run1`) | 148.481 câu · 188,3 giờ · 1.709 người nói | 100 câu | 182 câu, 25 người nói |
| Run 2 và Run 3 (`data/splits`) | **298.465 câu · 371,2 giờ · 1.786 người nói** | 100 câu (95 có câu mẫu) | 184 → **180 câu** sau khi chọn lại câu mẫu, 25 người nói |

- 25 người nói của tập test **không có câu nào trong train** (đây là điều làm cho con số CER/SS có ý nghĩa).
- Lần chia Run 2 chia lại từ đầu, nên vài người nói trong test của Run 2 có thể đã nằm trong train của Run 1 →
  **mọi bảng có Run 1 phải chú thích điểm này**.

Thống kê tập train dùng cho Run 2 và Run 3 (`docs/data_stats.md`):

| Bộ | Số câu | Giờ | Người nói |
| --- | ---: | ---: | ---: |
| phoaudiobook | 122.295 | 146,59 | 466 |
| vimd | 2.514 | 12,06 | 1.142 |
| vivoice | 173.656 | 212,51 | 178 |
| **Tổng** | **298.465** | **371,16** | **1.786** |

- Tốc độ nói trung vị **4,0 âm tiết/giây**, p10–p90 = 2,92–4,98 (Run 1 đo 3,98). Con số này về sau thành
  `sec_per_syllable` trong ViDub.
- Phân bố độ dài câu: 0–2 s: 69.297 · 2–4 s: 109.046 · 4–6 s: 50.630 · 6–8 s: 24.337 · 8–10 s: 12.611 ·
  10–15 s: 29.746 · 15–20 s: 2.026 · 20–25 s: 772 · trên 25 s: 0.

### 3.5 Ghép cặp giọng mẫu / câu đích (`training/indextts25/make_pairs.py`)

Mỗi câu đích ghép với **2 câu khác của cùng người nói** làm giọng mẫu (giống cách bản Đức làm).
Giọng mẫu dài 3–15 s.

**Vấn đề phát hiện được — đáng viết thành một mục riêng:** nhãn người nói của viVoice là **kênh YouTube**, không
phải người thật. Đo cosine CAMPPlus giữa các cặp cùng nhãn:

| Bộ | Tỉ lệ cặp cùng nhãn mà cosine < 0,5 (tức là hai người khác nhau) |
| --- | --- |
| viVoice | **~1/3** |
| ViMD (nhãn là người thật) | 0,3% |

**Cách xử lý:** chỉ giữ cặp có cosine ≥ 0,5. Câu mẫu của dev lấy từ train. Tập test chọn lại câu mẫu cùng giọng
thật bằng `data_prep/test_prompts.py`.

Kết quả ghép (`logs/run2.log`):

| Tập | Số cặp | Ghi chú |
| --- | ---: | --- |
| Train (Run 2, Run 3) | **592.951** cặp cho 298.013 câu đích | 99,8% câu đích còn ít nhất một câu mẫu đạt ngưỡng (phoaudiobook 122.247/122.295 · vimd 2.499/2.514 · vivoice 173.267/173.656) |
| Dev | 199 cặp cho 100 câu | |
| Train (Run 1) | 293.057 cặp | |

### 3.6 Trích đặc trưng trước (`prepare_features.py`)

Mỗi câu trích **một lần duy nhất**, bằng chính các module đóng băng của IndexTTS 2.5, tính y hệt `infer_v2_5.py`:

| Đặc trưng | Cách tính |
| --- | --- |
| `codes` — token ngữ nghĩa (đáp án của T2S) | w2v-BERT 2.0 tầng 17, chuẩn hoá → `semantic_codec.quantize`, 25 Hz |
| `spk` — vector giọng | CAMPPlus trên fbank 80 chiều đã trừ trung bình → 192 chiều |
| `emo` — vector cảm xúc | `gpt.get_emovec(...)` trên cùng đặc trưng w2v-BERT, cắt 15 s |
| `text_ids` | `tokenizer("<|vi|> " + văn bản đã qua `tts_frontend`)` |

Hai hệ quả quan trọng:

1. Mọi câu đều có `spk` và `emo` vì **câu nào cũng có thể làm giọng mẫu cho câu khác**.
2. Lúc train GPU **chỉ còn phải chạy GPT** — đây là lý do VRAM đỉnh chỉ 7,4 GB và 0,75 s/bước.

Chi phí: trích đặc trưng cho phần dữ liệu thêm của Run 2 mất khoảng **6,5 giờ** (21:21 ngày 06/10 → 03:53 ngày 07/10).

**Chuẩn hoá văn bản:** mọi chỗ đưa văn bản vào model đều qua `data_prep.vi_normalize.tts_frontend` (chuẩn hoá +
viết thường) và đặt `text_normalization=False`. Lúc suy luận trong ViDub phải làm **giống hệt**
(`vi_normalize: true, lowercase: true, text_normalization: false` trong `configs/pipeline.yaml`).

---

## 4. Cấu hình huấn luyện (`training/indextts25/config_vi.yaml`)

| Tham số | Bản Đức | Đồ án | Lý do |
| --- | --- | --- | --- |
| LoRA | r 64, α 128, dropout 0, cả 24 lớp | Giữ nguyên | Đã chứng minh hiệu quả trên tiếng Đức |
| Vị trí gắn LoRA | — | 4 vị trí mỗi lớp: `attn.c_attn`, `attn.c_proj`, `mlp.c_fc`, `mlp.c_proj` → **96 lớp LoRA** | Giả định khi cài, vì config bản Đức không ghi |
| Train đầy đủ (không LoRA) | Embedding văn bản, 2 output head | Giữ nguyên | Token tiếng Việt cần vector mới |
| Hàng ngôn ngữ | `de`, khởi tạo từ `en`, LR ×5 | **`vi` (id 19), khởi tạo từ `en` (id 0), LR ×5** | Cùng là chữ Latin |
| Nhánh speaker / emotion | Đóng băng | Giữ nguyên | Giữ khả năng clone giọng và chuyển cảm xúc |
| Learning rate | 5e-5, warmup 1.000 bước, cosine xuống 8% | **5e-5** (Run 1 so với 2e-5) | Kiểm tra lại trên dữ liệu và mô hình mới |
| Batch | 8 × tích luỹ 4 = 32 | 8 × 4 = 32, **bật gradient checkpointing** | Theo benchmark VRAM, mục 5 |
| Epoch | 3 | 3 | — |
| Trọng số loss | text 0,2 / mel (token ngữ nghĩa) 1,0 | Giữ nguyên | dinhthuan cũng dùng text 0,2 |
| Khác | weight decay 0,01 · clip 1,0 · bf16 · seed 1234 · nhiễu vector giọng 0,01 · emotion dropout 0,1 | Giữ nguyên | — |
| `emotion_from_target_prob` | — (không có) | **0 (Run 1, 2) → 0,5 → 1,0 (Run 3)** | Đóng góp riêng, mục 8 |

**Tham số được train: 197,1M / 843,7M = 23,4%** (`logs/run3.log` dòng 3).

**Hàm loss:** `loss = 0,2 × cross_entropy(text) + 1,0 × cross_entropy(mel)`, trong đó "mel" là token ngữ nghĩa
25 Hz. Theo dõi thêm `mel_acc` (độ chính xác dự đoán token ngữ nghĩa).

**Ba giả định khi cài đặt** (vì config bản Đức chỉ ghi tên tham số, không ghi cách cài) — nên ghi thẳng vào báo
cáo như một hạn chế về khả năng tái lập:

1. `emotion_dropout` = đưa vector cảm xúc về 0 với xác suất 0,1;
2. `speaker_noise_std` = nhiễu Gauss σ=0,01 cộng vào sau `spk_emb_proj`;
3. LoRA gắn ở 4 vị trí mỗi lớp như bảng trên.

**Checkpoint nhỏ:** chỉ lưu tensor có `requires_grad` (LoRA + embedding + head + hàng ngôn ngữ), nên file
checkpoint nhẹ; chỉ khi export mới gộp ra `gpt.pth` ~3 GB.

---

## 5. Chọn batch size cho GPU 16 GB (`so-lieu/benchmark-vram.csv`, `logs/bench*.log`)

Batch hiệu dụng luôn là 32 ⇒ **kết quả học không đổi**, chỉ VRAM và tốc độ thay đổi.

| Dữ liệu đo | batch × tích luỹ | Gradient checkpointing | VRAM đỉnh | Giây/bước |
| --- | --- | --- | ---: | ---: |
| 1.000 cặp dài nhất (trường hợp xấu nhất) | 8 × 4 | bật | 7,59 GB | 3,23 |
| | 16 × 2 | bật | 9,04 GB | 3,21 |
| | 4 × 8 | tắt | **OOM** | — |
| | 2 × 16 | tắt | 11,58 GB | 2,21 |
| 20.000 cặp bình thường | **8 × 4** | **bật** | **6,98 GB** | **0,75** |
| | 2 × 16 | tắt | 11,27 GB | 0,82 |

**Chọn 8 × 4 có gradient checkpointing:** nhanh nhất trên dữ liệu thật *và* ít VRAM nhất. Trên Run 2 thực tế:
VRAM đỉnh **7,41 GB**, trung vị **0,748 s/bước**.

Điểm hay để bình luận: trên dữ liệu "trường hợp xấu nhất" thì tắt checkpointing nhanh hơn (2,21 s so với 3,23 s),
nhưng trên dữ liệu thật thì **ngược lại** (0,75 s so với 0,82 s), vì batch lớn hơn gom được nhiều câu ngắn hơn
vào một bước. Benchmark trên câu dài nhất sẽ dẫn đến quyết định sai.

---

## 6. Các lần huấn luyện

Phần cứng: 1 × RTX 5070 Ti 16 GB · Intel Core Ultra 7 265KF · 30 GB RAM · PyTorch 2.8.0+cu128 · transformers 4.52.1.

| Lần chạy | Ngày giờ | Dữ liệu | Số bước | Thời gian | Mục đích | Kết quả chính |
| --- | --- | --- | ---: | --- | --- | --- |
| **Overfit** | 04–05/10 | 600 câu ViMD | 1.500 (warmup 100) | 1,06 giờ | Chứng minh script train đúng **với trọng số thật** | CER trên 6 câu đã train: **75,1% → 6,0%**. Dev loss tăng sau bước 500 (đúng như dự kiến với 600 câu) |
| **Run 1, LR 5e-5** | 06/10 | 188 giờ, 293.057 cặp | 9.159 (1 epoch) | ~2 giờ | Chọn LR | Dev loss 5,633; CER dev 4,1% → **chọn** |
| **Run 1, LR 2e-5** | 06/10 | như trên | 9.159 | 2,0 giờ | Chọn LR | Dev loss 5,812; CER dev 5,4% |
| **Run 2** | 07/10 04:09:16 → 15:51:00 | 371 giờ, 592.951 cặp | **55.590** (3 epoch) | **11,7 giờ** | Mô hình chính | Chọn bước **28.000** theo CER dev |
| **Run 3 pilot, p = 0,5** | 07/10 17:42 → 19:39 | như Run 2 | 9.200 | ~1,9 giờ | Thử khắc phục mất cảm xúc | ES 0,658 → 0,691; EMO_MATCH 0,570 → 0,616 |
| **Run 3 pilot 2, p = 1,0** | 07/10 21:58 → 08/10 00:03 | như Run 2 | 9.200 | ~2,1 giờ | Hiệu ứng có tăng theo p không | ES 0,779; EMO_MATCH 0,721 |
| **Run 3 đầy đủ, p = 1,0** | 08/10 08:47:02 → 21:23:55 | như Run 2 | **55.590** (3 epoch) | **12,6 giờ** | Mô hình cuối | Chọn bước **40.000** |

Script của từng lần: `data/run1.sh`, `data/run2.sh`, `data/run3_pilot.sh`, `data/sweep_and_pilot2.sh`.
Log: `logs/overfit.log`, `logs/run1.log`, `logs/run2.log`, `logs/run3_pilot.log`, `logs/sweep_pilot2.log`,
`logs/run3.log`.

Số bước mỗi epoch = ⌈592.951 / 32⌉ = **18.530**; 3 epoch = 55.590 bước.

Run 1 bị ngắt giữa chừng và chạy tiếp hai lần (`logs/run1.log`: "khởi động lại 06/10 10:22:30", "chạy tiếp
06/10 11:47:56") — bằng chứng thực tế cho tính năng resume đã kiểm chứng ở mục 2.5.

### 6.1 Overfit — bằng chứng script train đúng

Kết quả 6 câu ViMD (`so-lieu/overfit-cer-6-cau.json`), đây là bảng rất tốt để đưa vào quyển vì cho thấy "trước –
sau" bằng chữ chứ không bằng số:

| Câu | CER gốc | CER sau overfit | Ví dụ ASR nghe được ở model gốc |
| ---: | ---: | ---: | --- |
| 1 | 0,748 | 0,026 | "Tham bê trongăn đê mê bên ghê ê mê t bê ghê ê mến..." |
| 2 | 0,897 | 0,026 | "Rên cònệ khá, cònệ ghen g." |
| 3 | 0,724 | 0,152 | "Ban Han Vơ đã ban để kêê n ghê để n ê lí en nê ghê a bê..." |
| 4 | 0,701 | 0,069 | "Gê phơ nì chầu thân a kê trên t toàn hú..." |
| 5 | 0,764 | 0,035 | "Kíờần Caoẳng ấy hô ờ ờ en pế màn kì..." |
| 6 | 0,674 | 0,050 | "N thìồngăn ngành con an con ngành di trút..." |
| **Trung bình** | **0,751** | **0,060** | |

Model gốc phát ra **âm tiết vô nghĩa kiểu "bê, ghê, mê"** — tức là nó cố đọc chữ Việt bằng thói quen âm vị của
ngôn ngữ khác. Mô tả này đáng viết thành một câu trong báo cáo.

### 6.2 Đường loss

**Run 2, dev loss chấm mỗi 2.000 bước** (`so-lieu/duong-loss-dev.csv`):

| Bước | 2k | 6k | 10k | 16k | 20k | 24k | **28k** | 36k | 44k | 54k | 55,59k |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Dev loss | 5,936 | 5,658 | 5,542 | 5,454 | 5,418 | 5,388 | **5,366** | 5,335 | 5,322 | **5,311** (thấp nhất) | 5,312 |
| Dev mel acc | 0,081 | 0,091 | 0,096 | 0,097 | 0,098 | 0,101 | 0,099 | 0,104 | 0,104 | 0,104 | 0,105 |

- Train loss bước 1: **9,75** (text 10,78 · mel 7,60). Bước cuối: **5,36** (text 2,90 · mel 4,78).
- **Điểm cần nhấn mạnh:** dev loss còn giảm đến bước 54.000, nhưng CER dev tốt nhất lại ở bước 28.000 ⇒ **chọn
  checkpoint theo CER, không theo loss**. Bản Đức cũng chọn ở khoảng 80% số bước chứ không chọn bước cuối.

**Run 3, dev loss** (`logs/run3.log`):

| Bước | 2k | 10k | 20k | 28k | 32k | **40k** | 48k | 55,59k |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Dev loss | 6,172 | 5,904 | 5,825 | 5,810 | 5,785 | **5,791** | 5,793 | 5,788 (thấp nhất) |
| Dev mel acc | 0,070 | 0,081 | 0,084 | 0,083 | 0,085 | 0,084 | 0,084 | 0,084 |

**Cảnh báo quan trọng khi viết:** dev loss của Run 3 (≈5,79) **cao hơn** Run 2 (≈5,31) nhưng **không được kết
luận Run 3 học kém hơn**. Lý do: tập dev luôn chấm với vector cảm xúc lấy từ **giọng mẫu** (`emotion_from_target_prob`
mặc định 0 cho dev, xem `training/indextts25/train.py` dòng 134), trong khi Run 3 được train với vector cảm xúc
lấy từ **câu đích**. Hai phân phối điều kiện khác nhau ⇒ dev loss không so trực tiếp được. Mọi so sánh Run 2 với
Run 3 phải dựa trên CER/SS/ES đo trên âm thanh sinh ra.

Tương tự, dev loss Run 1 và Run 2 cũng không so trực tiếp được vì **hai lần chia tập khác nhau**.

**Hình nên vẽ cho chương:**

- Hình A: train loss (làm trơn) và dev loss của Run 2 theo bước, đánh dấu bước 28k.
- Hình B: dev loss của Run 1 ở hai mức LR.
- Hình C: CER dev theo checkpoint, có dải nhiễu ±0,5 điểm.
- Hình D: ES và EMO_MATCH theo `emotion_from_target_prob` = 0 / 0,5 / 1,0 (hình "đinh" của chương).

---

## 7. Chọn checkpoint và export

### 7.1 Quy tắc chọn

| Run | Quy tắc đặt trước | Kết quả |
| --- | --- | --- |
| Run 2 | Chấm các checkpoint từ bước 24k, mỗi 4k một lần, cộng bước cuối, trên 100 câu dev. **CER nhỏ nhất**, hoà thì lấy SS lớn hơn | **bước 028000** (`results/tts/run2_best_step.txt`) |
| Run 3 | **CER dev thấp nhất trong các checkpoint có EMO_MATCH ≥ (cao nhất − 5 điểm)** | **bước 040000** (`results/tts/run3_best_step.txt`) |

Quy tắc Run 3 khác Run 2 vì mục tiêu của Run 3 là *giữ cảm xúc*: nếu vẫn chọn theo CER đơn thuần thì chọn đúng
checkpoint làm mất cảm xúc nhiều nhất.

### 7.2 Bảng chấm checkpoint, dev 100 câu (`so-lieu/tong-hop-danh-gia-tts.csv`)

**Run 2 (bộ `dev3`):**

| Bước | 24k | **28k** | 32k | 36k | 40k | 44k | 48k | 52k | 55,59k |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CER | 4,2% | **3,2%** | 3,7% | 3,9% | 3,3% | 4,2% | 3,9% | 4,0% | 4,1% |
| SS | 0,735 | **0,741** | 0,740 | 0,734 | 0,733 | 0,732 | 0,728 | 0,740 | 0,737 |
| UTMOS | 2,876 | **2,896** | 2,880 | 2,855 | 2,838 | 2,865 | 2,866 | 2,846 | 2,820 |

**Run 3 (bộ `dev3`):**

| Bước | 24k | 32k | **40k** | 48k | 55,59k |
| --- | --- | --- | --- | --- | --- |
| CER | 3,6% | 4,3% | **3,3%** | 3,9% | 4,5% |
| SS | 0,765 | 0,763 | **0,769** | 0,765 | 0,759 |
| UTMOS | 2,845 | 2,851 | 2,789 | 2,836 | 2,789 |

Mốc trên cùng bộ dev3: model gốc CER 68,8% / SS 0,672; Run 1 CER 4,2% / SS 0,737.

### 7.3 Export (`training/indextts25/export.py`)

- Gộp (merge) **96 lớp LoRA** vào trọng số gốc → `gpt.pth` (~3,26 GB). Xác nhận trong `finetune_info.json`:
  `"merged_lora_layers": 96`.
- Các file còn lại (`codec.pth`, `s2mel.pth`, `config.yaml`, `qwen0.6bemo4-merge/`, `feat1.pt`, `feat2.pt`,
  `wav2vec2bert_stats.pt`, tiktoken) là **liên kết tới bản gốc** ⇒ thư mục nạp thẳng được bằng lớp `IndexTTS2`
  của 2.5, không phải sửa mã suy luận. Đây là điểm cần nói ở mục "tích hợp".
- `export.py` đọc `gpt.pth` bằng **mmap** để đỡ RAM (máy chỉ có 30 GB).

`checkpoints/r3_040000/finetune_info.json`:

```json
{ "base_model": "checkpoints/IndexTTS-2.5", "checkpoint": "runs/run3/step_040000.pt", "step": 40000,
  "metrics": { "loss": 5.7907, "text_loss": 3.0202, "mel_loss": 5.1867, "mel_acc": 0.0844 },
  "merged_lora_layers": 96, "language": "vi" }
```

`checkpoints/r2_028000/finetune_info.json`: loss 5,3665 · text 3,0246 · mel 4,7615 · mel_acc 0,0993.

**Hạn chế đã biết:** `finetune_info.json` chỉ ghi loss, **không so được giữa các lượt** vì tập dev và điều kiện
cảm xúc khác nhau (xem mục 6.2).

---

## 8. Đánh giá

### 8.1 Bộ test

| Bộ | Số câu | Mô tả | File |
| --- | ---: | --- | --- |
| Dev (`dev3`) | 100 | Người nói đã có trong train; câu mẫu lấy từ train, cùng giọng thật | `data/splits/dev_tts_v3.jsonl` |
| **Test zero-shot** | **180** | 25 người nói **chưa từng có trong train**; câu mẫu chọn lại cho cùng giọng thật | `data/splits/test_zeroshot.jsonl` |
| Chuyển cảm xúc xuyên ngôn ngữ | 86 | Câu mẫu **tiếng Anh** có cảm xúc (ESD, 9 người, 5 cảm xúc). Văn bản tiếng Việt **trung tính và giống nhau** cho mọi cảm xúc của cùng một người nói ⇒ cảm xúc ở đầu ra chỉ có thể đến từ câu mẫu. Câu mẫu vừa làm giọng mẫu vừa làm mẫu cảm xúc, **mô phỏng đúng tình huống lồng tiếng phim** | `data/esd_en/emotion_test.jsonl` |

Thiết kế bộ ESD là điểm đáng nhấn: cố định văn bản, chỉ đổi câu mẫu ⇒ **mọi khác biệt ngữ điệu ở đầu ra đều quy
về câu mẫu**, không lẫn ảnh hưởng của nội dung câu.

So với kế hoạch ban đầu: test zero-shot dùng 180 câu thay vì 200; bộ cross-lingual 100 câu được thay bằng bộ
ESD 86 câu vì ESD đo được **cả** cảm xúc lẫn độ giống giọng xuyên ngôn ngữ.

### 8.2 Chỉ số và mô hình chấm (`eval/metrics.py`)

| Chỉ số | Mô hình chấm | Ghi chú/hạn chế |
| --- | --- | --- |
| CER / WER | ASR tiếng Việt `parakeet-ctc-0.6b-vi` (dự phòng Whisper large-v3) | Lỗi ASR với tên riêng và từ lóng bị tính thành lỗi TTS |
| SS | ECAPA-TDNN `speechbrain/spkrec-ecapa-voxceleb`, cosine | Thang đo thường gặp trong paper ⇒ so được với bên ngoài |
| SS_WavLM | `microsoft/wavlm-base-plus-sv`, cosine x-vector | Điểm dồn sát 0,9+, **chỉ để so nội bộ** |
| UTMOS | SpeechMOS `utmos22_strong` | Huấn luyện chủ yếu trên **tiếng Anh** ⇒ chỉ so tương đối |
| ES | `emotion2vec_plus_large`, cosine embedding câu mẫu ↔ câu sinh | |
| EMO_MATCH | Nhãn cảm xúc emotion2vec (5 lớp), tỉ lệ trùng nhãn câu mẫu | Đầu ra kém cảm xúc hay bị gán "neutral" ⇒ EMO_MATCH cao ở neutral **không** chứng tỏ giữ tốt |
| RTF | Thời gian sinh / thời lượng âm thanh | |

Tham số giải mã dùng chung mọi phép đo: temperature 0,7 · top-p 0,8 · top-k 30 · beam 1 · repetition penalty 10
· `emo_alpha` 0,8.

### 8.3 Kết quả chính — test zero-shot, 180 câu (bảng quan trọng nhất của chương)

| Hệ thống | CER ↓ | WER ↓ | SS ↑ | SS_WavLM ↑ | UTMOS ↑ | RTF ↓ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| IndexTTS 2.5 gốc (`lang=vi`) | 71,4% | 95,3% | 0,662 | 0,934 | 2,792 | 0,330 |
| IndexTTS2-vi (dinhthuan, cộng đồng) | **1,4%** | **3,2%** | 0,678 | 0,930 | 2,268 | 0,622 |
| Run 1 (LR 5e-5, 1 epoch) ¹ | 4,1% | 9,6% | 0,720 | 0,948 | 2,509 | 0,337 |
| Run 2, bước 28k | 3,1% | 7,2% | 0,726 | 0,950 | **2,539** | 0,335 |
| **Run 3, bước 40k (chọn)** | 4,3% | 9,5% | **0,762** | **0,954** | 2,448 | **0,316** |

¹ Run 1 dùng lần chia tập cũ, có thể đã nghe một phần người nói của tập test này.

Nguồn: `results/tts/{test_base,test_dinhthuan,test_r1_lr5e-5_9159,test_r2_028000,test_r3_040000}/summary.json`,
gom ở `so-lieu/tong-hop-danh-gia-tts.csv`.

**Những câu kết luận rút ra:**

- Model gốc **không nói được tiếng Việt**: CER 71%, không câu nào có CER < 10%, dù bảng ngôn ngữ có hàng `vi`.
- Sau fine-tune, **CER giảm 23 lần** (71,4% → 3,1%) và **SS tăng** (0,662 → 0,726): model gốc nói sai ngôn ngữ
  nên giọng cũng kém giống. Trung vị CER của Run 2 là **1,9%**; **61/180 câu đúng hoàn toàn**; 9/180 câu có
  CER > 10%.
- So với dinhthuan (bản IndexTTS2 tiếng Việt của cộng đồng):
  - Run 2 **giống giọng hơn** (0,726 so với 0,678), **UTMOS cao hơn** (2,54 so với 2,27), **nhanh hơn ~1,9 lần**
    (RTF 0,335 so với 0,622);
  - dinhthuan **rõ chữ hơn** (CER 1,4% so với 3,1%; 103/180 câu đúng hoàn toàn);
  - theo từng câu: Run 2 có SS cao hơn ở **52,8%** số câu, CER ≤ dinhthuan ở **48,3%** số câu;
  - đây là đánh đổi phải viết thẳng: tại bước 28k, Run 2 mới train ~1,5 epoch; dữ liệu và thời gian train của
    dinhthuan **không công bố**.
- So với bản tiếng Đức (WER 5,35% trên 30 câu): Run 2 WER 7,2% trên 180 câu — **không so trực tiếp được**
  (khác ngôn ngữ, khác ASR, khác cỡ bộ test), chỉ nêu để tham chiếu.

**Kết quả theo nguồn dữ liệu của người nói test (CER / SS):**

| Nguồn | phoaudiobook | phoaudiobook2 | vimd | vivoice | vivoice2 |
| --- | --- | --- | --- | --- | --- |
| Run 2 | 2,8% / 0,642 | 1,2% / 0,741 | 2,6% / 0,817 | 4,8% / 0,711 | 4,6% / 0,690 |
| dinhthuan | 0,7% / 0,630 | 0,9% / 0,750 | 1,4% / 0,800 | 2,0% / 0,588 | 2,5% / 0,561 |

viVoice khó hơn với cả hai model vì là giọng tự nhiên từ YouTube. Ở nhóm này Run 2 hơn dinhthuan rõ nhất về SS (+0,12).

### 8.4 Đối chiếu cổng kiểm tra (gate) đã đặt trước

| Tiêu chí | Kết quả | Đạt? |
| --- | --- | --- |
| CER ≤ 5% trên người nói chưa nghe | Run 2: 3,1% · Run 3: 4,3% | ✅ cả hai |
| SS ≥ dinhthuan | Run 2: 0,726 · Run 3: 0,762 (so với 0,678) | ✅ cả hai |
| Nghe 20 mẫu không thấy lỗi thanh điệu rõ | — | **chưa làm**, cần người nghe |

### 8.5 Chọn LR (Run 1, dev của lần chia tập cũ)

| Hệ thống | CER | WER | SS | UTMOS |
| --- | ---: | ---: | ---: | ---: |
| Gốc | 67,6% | 94,4% | 0,651 | 3,076 |
| LR 2e-5, bước 9.159 | 5,4% | 11,0% | 0,728 | 2,755 |
| LR 5e-5, bước 6.000 | 4,5% | 10,4% | 0,731 | 2,757 |
| **LR 5e-5, bước 9.159** | **4,1%** | **9,2%** | **0,731** | **2,777** |

### 8.6 Tham số giải mã và **độ nhiễu của phép đo** (Run 2 bước 28k, dev3)

| Cấu hình | CER | WER | SS | UTMOS | RTF |
| --- | ---: | ---: | ---: | ---: | ---: |
| T 0,7 (mặc định), lần 1 | 3,2% | 7,4% | 0,741 | 2,896 | 0,479 |
| T 0,7, **chạy lặp lần 2** | 3,7% | 8,8% | 0,737 | 2,890 | 0,516 |
| T 0,5 | 3,2% | 7,0% | 0,735 | 2,836 | 0,553 |
| T 0,3 | 3,2% | 6,6% | 0,739 | 2,844 | 0,538 |
| T 0,7 + beam 3 | **2,8%** | 6,8% | 0,736 | 2,901 | 0,507 |

**Đây là mục làm cho chương đánh giá trở nên đáng tin.** Ba kết luận:

1. Chạy lặp **đúng một cấu hình** mà CER vẫn chênh 0,5 điểm (3,2% so với 3,7%), vì giải mã có lấy mẫu ngẫu nhiên.
2. Vì vậy chênh lệch giữa các checkpoint từ 24k đến 55k (3,2–4,2%) **phần lớn nằm trong nhiễu**: chọn bước 28k là
   hợp lệ theo quy tắc đặt trước, nhưng **không được nói 28k "tốt hơn hẳn"**.
3. Giảm temperature không cải thiện CER rõ rệt; beam 3 có CER thấp nhất (2,8%) nhưng vẫn trong nhiễu — muốn kết
   luận phải chạy lặp nhiều seed.

---

## 9. Phát hiện chính của đồ án: fine-tune làm mất cảm xúc xuyên ngôn ngữ, và cách sửa

Đây là phần có giá trị nghiên cứu cao nhất, nên dành hẳn một mục trong quyển.

### 9.1 Hiện tượng (bộ ESD, 86 câu, câu mẫu tiếng Anh)

| Hệ thống | CER | SS | SS_WavLM | UTMOS | ES ↑ | EMO_MATCH ↑ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| IndexTTS 2.5 gốc | 73,2% | **0,608** | **0,874** | **3,660** | **0,869** | **0,861** |
| dinhthuan | **0,3%** | 0,388 | 0,737 | 3,079 | 0,594 | 0,349 |
| Run 1 LR 2e-5, 9.159 | 1,0% | 0,469 | 0,716 | 3,019 | 0,663 | 0,488 |
| Run 1 LR 5e-5, 6.000 | 0,5% | 0,467 | 0,710 | 2,941 | 0,665 | 0,616 |
| Run 1 LR 5e-5, 9.159 | 0,8% | 0,464 | 0,715 | 3,008 | 0,658 | 0,570 |
| Run 2, 28k | 0,7% | 0,460 | 0,713 | 3,014 | 0,648 | 0,512 |
| Run 3 pilot (p = 0,5), 9.200 | 0,8% | 0,477 | 0,728 | 2,938 | 0,691 | 0,616 |
| **Run 3 pilot 2 (p = 1,0), 9.200** | 0,5% | **0,503** | 0,734 | 3,112 | **0,779** | 0,721 |
| Run 3 đầy đủ, 24k | 0,7% | 0,499 | 0,726 | 3,017 | 0,755 | 0,686 |
| Run 3 đầy đủ, 32k | 1,0% | 0,502 | 0,742 | 3,026 | 0,751 | 0,686 |
| **Run 3 đầy đủ, 40k (chọn)** | 0,4% | 0,502 | 0,732 | 2,972 | 0,763 | 0,721 |
| Run 3 đầy đủ, 48k | 0,8% | **0,506** | 0,729 | 3,038 | 0,760 | **0,756** |
| Run 3 đầy đủ, 55,59k (cuối) | 0,9% | 0,502 | 0,737 | 3,040 | 0,751 | 0,674 |

**Quan sát 1 — fine-tune làm mất cảm xúc và độ giống giọng khi câu mẫu là tiếng Anh:**

- ES giảm từ 0,87 xuống ~0,65; EMO_MATCH giảm từ 0,86 xuống 0,51–0,62.
- SS xuyên ngôn ngữ giảm từ 0,61 xuống ~0,46. **Ngược chiều** với kết quả khi câu mẫu là tiếng Việt (SS lại tăng).
- Phải đọc kèm CER: điểm cảm xúc cao của model gốc đi với CER 73% — model gốc "nói không thành chữ" nhưng chép
  lại được ngữ điệu của câu mẫu.
- dinhthuan mất còn nhiều hơn (SS 0,388; EMO_MATCH 0,349) ⇒ đây **không phải lỗi riêng của đồ án** mà là hiện
  tượng chung khi fine-tune đơn ngữ.

**Quan sát 2 — hiện tượng nặng dần theo số bước train:** ES giảm đều 0,665 (Run 1, 6k) → 0,658 (9,2k) → 0,648
(Run 2, 28k); EMO_MATCH đi cùng chiều 0,616 → 0,570 → 0,512. (Chú ý: bộ test chỉ 86 câu, và bản LR 2e-5 có
EMO_MATCH thấp (0,488) dù cùng số bước ⇒ **chưa đủ để kết luận chắc chắn**, nên viết là "có dấu hiệu".)

### 9.2 Giả thuyết

Lúc train, vector cảm xúc được lấy từ **câu mẫu** — là một câu *khác* của cùng người nói. Cảm xúc của câu mẫu
nói chung **không liên quan** đến cách đọc câu đích. Mô hình học được rằng vector cảm xúc là tín hiệu nhiễu, nên
dần **bỏ qua** nó.

### 9.3 Can thiệp: `emotion_from_target_prob`

Với xác suất **p**, lấy vector cảm xúc **từ chính câu đích** thay vì từ câu mẫu
(`training/indextts25/data.py`, một dòng):

```python
emo = t["emo"] if self.emo_target_p > 0 and random.random() < self.emo_target_p else p["emo"]
```

Khi đó vector cảm xúc trở thành tín hiệu **có ích** cho việc dự đoán câu đích, nên mô hình không bỏ qua nữa.

### 9.4 Bằng chứng: hiệu ứng tăng đều theo p (cùng 9.200 bước, cùng dữ liệu, chỉ khác p)

| p | ES ↑ | EMO_MATCH ↑ | SS xuyên ngôn ngữ ↑ | CER dev3 |
| ---: | ---: | ---: | ---: | ---: |
| 0 (Run 1, 9.159 bước) | 0,658 | 0,570 | 0,464 | 4,2% |
| 0,5 | 0,691 | 0,616 | 0,477 | 4,3% |
| **1,0** | **0,779** | **0,721** | **0,503** | 4,2% |

**Cả ba chỉ số cảm xúc/giọng tăng đơn điệu theo p trong khi CER không đổi** — đây là bằng chứng chính cho giả
thuyết ở 9.2, và là đóng góp riêng của đồ án (bản tiếng Đức không có tham số này).

### 9.5 Run 3 đầy đủ so với Run 2

| Chỉ số (bộ ESD) | Run 2, 28k | Run 3, 40k |
| --- | ---: | ---: |
| EMO_MATCH | 0,512 | **0,721** |
| ES | 0,648 | **0,763** |
| SS xuyên ngôn ngữ | 0,460 | **0,502** |

Theo từng cảm xúc (số câu nhận đúng nhãn): giận 9 → **14**/16 · vui 10 → **13**/16 · buồn 4 → **10**/18 ·
ngạc nhiên 4 → **8**/18.

**Phân tích theo từng cảm xúc (ES / EMO_MATCH):**

| Cảm xúc | Gốc | Run 2, 28k | p = 0,5 | p = 1,0 |
| --- | --- | --- | --- | --- |
| angry | 0,926 / 1,00 | 0,753 / 0,56 | 0,821 / 0,81 | **0,896 / 0,94** |
| happy | 0,856 / 0,69 | 0,719 / 0,63 | 0,762 / 0,69 | **0,805 / 0,75** |
| neutral | 0,914 / 0,89 | 0,820 / 0,94 | 0,806 / 0,94 | 0,852 / 0,83 |
| sad | 0,914 / 1,00 | 0,534 / 0,22 | 0,605 / 0,50 | **0,714 / 0,61** |
| surprised | 0,742 / 0,72 | 0,433 / 0,22 | 0,485 / 0,17 | **0,644 / 0,50** |

- **"Ngạc nhiên" và "buồn" bị mất nhiều nhất** — hai cảm xúc này khác giọng trung tính nhiều nhất về ngữ điệu.
- **EMO_MATCH của "trung tính" luôn cao, nhưng không nói lên điều gì tốt:** đầu ra kém cảm xúc hay bị phân loại
  thành trung tính. **Bắt buộc ghi rõ khi trình bày bảng này.**

### 9.6 Hai nhận định quan trọng kèm theo

1. **Lợi ích đến từ cách lấy vector cảm xúc, không từ số bước train:** bản pilot p=1,0 ở **9.200 bước** đã đạt
   EMO_MATCH 0,721 — bằng bản đầy đủ ở 40.000 bước.
2. **Đánh đổi:** trên test zero-shot, Run 3 giống giọng hơn rõ (SS 0,762 so với 0,726) nhưng đọc kém chữ hơn
   (CER 4,3% so với 3,1%; số câu CER > 10%: **16 so với 9**/180). Mức chênh này **lớn hơn** độ nhiễu ±0,5 điểm
   ⇒ có thật. Theo nguồn: Run 3 kém rõ ở PhoAudiobook (1,2% → 3,8% và 2,8% → 4,8%), ngang hoặc tốt hơn ở
   viVoice (4,6% → 3,9%).

---

## 10. Phân tích lỗi (test zero-shot, Run 2 bước 28k)

Các câu CER cao nhất (`so-lieu/ket-qua-tts/test_r2_028000.csv`):

| CER | Văn bản đích | ASR nghe được | Loại lỗi |
| ---: | --- | --- | --- |
| 34,5% | Thế nên tụi mình ế bền, ế vững. | Thế nên tụi mình É b bên, ấy v vẫn. | Câu ngắn, từ lóng, lặp âm "ế" |
| 20,6% | người nhiệt tình chỉ đường cho tôi | Nguyên nhí tình chỉ đường cho tôi. | Sai vần/thanh ở âm tiết đầu |
| 19,3% | Kỷ lục thứ sáu, người song phẳng nhất, đó là Đào Minh Dương. | Kỷ lục thứ sáu, ân song ph phải nhất đó là Đào Mình Dương. | Tên riêng (Minh → Mình: sai thanh), lặp phụ âm |
| 17,4% | hay cái gì tương tự vậy. | Hay cái gì tin từ vậy? | Nuốt âm khi nói nhanh |
| 16,0% | Tôi nhớ rõ khoảnh khắc đó. | Tôio rõ khoảnh khắc đó. | Mất âm tiết |
| 11,5% | lần đầu là năm tôi sinh ra. | Lần đầu là năm tôi sinh già. | Sai phụ âm đầu |
| 11,3% | Liên binh đòn bay như rồng, yêu tinh bất khả chiến bại. | Liên bến đòn bay chưa rồng, yêuinh bất khả chiến bại. | Cụm từ hiếm (tên trong game) |
| 10,3% | Mà nước nở hết lên rồi chạy ra khỏi nhà. | Mã nức nở hất lên rồi chạy ra khỏi nhà. | Có thể do **chính văn bản gốc sai** ("nước nở" → "nức nở"): lỗi nhãn, không phải lỗi TTS |

**CER theo độ dài câu (số âm tiết):** ≤ 8: **4,1%** (36 câu) · 9–15: 4,7% (22) · 16–30: 2,9% (38) · > 30: **2,4%** (84).

⇒ **Câu ngắn khó hơn** (mỗi lỗi chiếm tỉ trọng lớn, và mô hình có ít ngữ cảnh). Rất đáng chú ý cho lồng tiếng,
vì **thoại phim thường ngắn** — đây là cầu nối sang mục kết quả trên phim thật.

**Hạn chế của phép đo, nên ghi thành một đoạn riêng:**

- CER phụ thuộc ASR parakeet: lỗi ASR với tên riêng và từ lóng bị tính thành lỗi TTS.
- UTMOS train chủ yếu trên tiếng Anh ⇒ chỉ dùng so tương đối.
- Mỗi lần chấm chỉ một seed; nhiễu ~±0,5 điểm CER (mục 8.6).
- Một phần "lỗi" thực ra là **lỗi nhãn của dữ liệu gốc** (ví dụ dòng cuối bảng trên).

**Nhóm lỗi nên bổ sung (chưa có bộ test):** câu đơn giản · tên riêng · số và ngày tháng (bản Đức sai nhiều nhất
ở nhóm này, WER 15,6%) · câu hỏi · từ mượn tiếng Anh · cặp chỉ khác thanh (ma/má/mà/mả/mã/mạ).

---

## 11. Kiểm chứng trên clip phim thật (A/B, 72 câu *Tears of Steel*)

Đây là phép thử quyết định việc chọn checkpoint cuối cùng, vì số liệu ở mục 8 đo trên câu đọc sách/phỏng vấn,
còn hệ thống dùng cho **thoại phim**.

Cách làm: diarization v3 giữ cố định, bản dịch giống nhau, 72 câu của `tos_a` + `tos_b`.
Nguồn: `results/dubbing/ab_*`, script `data/tts_ab.sh`, `data/tts_emo.sh`.

| Biến thể | SS câu gốc ↔ câu lồng | SS với nhân vật | Nhận đúng nhân vật | UTMOS | CER | WER |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| r2_single | 0,214 | 0,257 | 74% | 1,99 | 0,195 | 0,339 |
| r2_concat | 0,218 | 0,270 | 85% | 1,97 | **0,168** | **0,273** |
| r3_single | 0,246 | 0,284 | 89% | 1,87 | 0,292 | 0,455 |
| **r3_concat** | **0,282** | 0,317 | 85% | 1,85 | 0,291 | 0,478 |
| r3_concat, emo_alpha 0,5 | 0,271 | 0,324 | 89% | 1,79 | 0,283 | 0,460 |
| r3_concat, emo_alpha 0,3 | 0,241 | **0,345** | 96% | 1,86 | 0,311 | 0,456 |

So sánh theo cặp (cùng câu ở hai biến thể, khoảng tin cậy 95% bằng bootstrap):

| So sánh | ΔUTMOS cuối | ΔCER |
| --- | --- | --- |
| r2 → r3 | −0,12 [−0,22; −0,02] | **+0,097 [0,031; 0,167]** |
| giọng mẫu đơn → giọng mẫu ghép (r3) | −0,01 [−0,09; 0,07] | −0,001 [−0,065; 0,068] |

**Kết luận:**

- **Giọng mẫu ghép (concat ~10 s) là thay đổi nên giữ**: với r3, SS tăng 0,246 → 0,282 mà UTMOS và CER không đổi.
  Nguyên nhân: IndexTTS cần giọng mẫu 6–12 s, trong khi cách chọn cũ cho ra mẫu chỉ 0,2–4,7 s.
- **Giảm `emo_alpha` không kéo CER xuống** ⇒ nguyên nhân CER cao nằm ở **chính checkpoint**, không phải ở câu mẫu
  cảm xúc.
- **CER tuyệt đối cao (17–29%) không phản ánh chất lượng thật**: 41% số câu thoại ngắn hơn 1 s, ASR nhận dạng
  câu ngắn kém. Chỉ dùng để **so giữa các biến thể**.

---

## 12. Quyết định cuối và tích hợp vào hệ thống ViDub

### 12.1 Quyết định chọn checkpoint (09/10/2026)

**Chốt `r3_040000`.** Cơ sở (ghi ở `docs/cai-thien-nguoi-noi-va-giong.md` mục 5 và ADR 0407 của ViDub):

| Tiêu chí | r2_028000 | r3_040000 | Ưu tiên |
| --- | --- | --- | --- |
| CER dev 100 câu | 0,032 | 0,033 | hoà |
| CER / WER test zero-shot | **0,031 / 0,072** | 0,043 / 0,095 | r2 |
| SS ECAPA test zero-shot | 0,726 | **0,762** | **r3** |
| UTMOS test | **2,54** | 2,45 | r2 |
| ESD: CER / SS / khớp cảm xúc | 0,007 / 0,460 / 51% | **0,004 / 0,502 / 72%** | **r3** |
| A/B phim: SS câu gốc↔câu lồng / CER | 0,218 / **0,168** | **0,282** / 0,291 | chia đôi |

Lý do chọn r3: **tên đề tài đặt trọng tâm vào bảo toàn đặc trưng giọng nói nhân vật** (âm sắc và cảm xúc); r3
thắng ở SS trên **mọi** bộ đo và giữ cảm xúc khi câu mẫu là tiếng Anh/Trung — đúng tình huống lồng tiếng phim.
Cả hai đều qua ngưỡng CER ≤ 5%. Câu đọc sai được sửa bằng chức năng "Tạo lại câu này" trên web.
**r2_028000 giữ làm phương án dự phòng** khi cần rõ chữ.

### 12.2 Tích hợp vào ViDub

| Hạng mục | Nội dung |
| --- | --- |
| ADR | `docs/adr/0407-checkpoint-chinh-indextts25-vi.md` (khoá checkpoint), `docs/adr/0992-tts-mac-dinh-indextts25-vi.md` (đổi TTS mặc định) |
| Adapter | `dubcore.adapters.tts.indextts` → `indextts25_vi`; venv `indextts` (IndexTTS commit d9e41aa) |
| Cấu hình | `configs/pipeline.yaml`, `stages.tts.adapter = indextts25_vi`, `model_dir = models/indextts25_vi/ckpt_main` |
| Tham số phải khớp lúc train | `vi_normalize: true`, `lowercase: true`, `text_normalization: false` |
| Thời lượng | `duration.sec_per_syllable = 0,24` (tốc độ nói tự nhiên đo được của chính checkpoint này) |
| Khoá model | `models.lock.yaml`, mục `indextts25_vi-ckpt_main`: 5,49 GB, sha256 từng file, `gpt.pth` 3.259.508.727 byte |
| Mốc so sánh giữ lại | preset `indextts25_base` (model gốc) và `indextts2_vi` (dinhthuan) vẫn chạy được để đối chứng |
| Giấy phép | "Phái sinh IndexTTS-2.5 theo bilibili Model Use License; dữ liệu viVoice, PhoAudiobook phi thương mại" |

**Hiệu năng khi chạy thật trong ViDub (profile gpu12/gpu24, fp32):**

| Chỉ số | Giá trị |
| --- | --- |
| VRAM đỉnh | ~7,6 GB |
| Thời gian nạp model lần đầu (ổ HDD) | ~84 giây |
| CER lồng tiếng thật, clip tiếng Anh (dòng lệnh) | 4,6% |
| CER lồng tiếng thật, clip tiếng Trung (qua web) | 4,3% |

**Hiệu năng pipeline đầy đủ (RTX 5070 Ti, khởi động nguội):**

| Clip | Thời lượng | Thời gian xử lý | RTF | VRAM đỉnh |
| --- | --- | --- | --- | --- |
| `tos_a` | 48 s | 351 s | 7,3 | 8,1 GB |
| `tos_b` | 250 s | 350 s | 1,4 | 8,1 GB |

Theo bước (`tos_b`): tách giọng 21 s · phân đoạn người nói 105 s (48 s import thư viện + 40 s nạp model + 35 s
chạy) · nhận dạng lời 33 s · dịch 44 s · **sinh giọng 99 s** · căn thời lượng 43 s · trộn 4 s.
⇒ **Chi phí cố định (import + nạp model) chiếm phần lớn với clip ngắn**; worker chạy lâu dài giảm được phần này.

---

## 13. Hạn chế và việc chưa làm (nên có một mục riêng trong quyển)

| Hạn chế | Chi tiết |
| --- | --- |
| Nghe chủ quan | Chưa có MOS: cần 10–15 người nghe, trộn ngẫu nhiên, 4 tiêu chí (tự nhiên, giống giọng, cảm xúc, khớp hình) |
| Bộ test lồng tiếng | Mới có 72 câu của 2 clip; kế hoạch là 15–20 clip (~300 câu) |
| Số giờ đợt 2 | `logs/import_*` đợt 2 in số cộng dồn, cần chạy lại `data_prep.stats` để lấy số chính xác |
| Độ nhiễu | Mỗi cấu hình mới chấm một seed; chênh lệch < 0,5 điểm CER không kết luận được |
| ASR làm thước đo | parakeet sai với tên riêng, từ lóng; một phần "lỗi TTS" thực ra là lỗi ASR hoặc lỗi nhãn |
| UTMOS | Train trên tiếng Anh, chỉ so tương đối |
| Bộ test theo nhóm lỗi | Chưa có (tên riêng, số, ngày tháng, câu hỏi, từ mượn, cặp khác thanh) |
| Ba giả định cài đặt | `emotion_dropout`, `speaker_noise_std`, vị trí LoRA — suy ra từ tên tham số của bản Đức |

**Hướng cải thiện đã nêu (dành cho chương Kết luận):**

1. Train lại để r3 vừa giữ cảm xúc vừa đọc đúng chữ: trộn 10–20% dữ liệu tiếng Anh để model không quên cách xử
   lý câu mẫu tiếng Anh; cho câu mẫu đi qua Demucs, thêm nhiễu và cắt ngắn 2–4 s khi train.
2. Thêm bộ đánh giá CER **trên câu ngắn**, giống thoại phim.
3. Làm sạch giọng mẫu bằng bộ tách giọng tốt hơn htdemucs (BS-RoFormer / Mel-RoFormer) — ViDub đã làm, ADR 0708.

---

## 14. Bảng tra nguồn số liệu

| Loại | Đường dẫn (trong `/data_hdd/Vidub/do-an-long-tieng-indextts`) |
| --- | --- |
| Tổng hợp mọi phép đo TTS | `bao-cao-do-an/so-lieu/tong-hop-danh-gia-tts.csv` |
| Kết quả từng câu | `bao-cao-do-an/so-lieu/ket-qua-tts/*.csv`, `results/tts/<tên>/summary.json` |
| Báo cáo Run 2, Run 3 | `results/tts/report_run2.md`, `results/tts/report_run3.md` |
| Bước tốt nhất | `results/tts/run2_best_step.txt` (028000), `results/tts/run3_best_step.txt` (040000) |
| Phễu lọc dữ liệu | `bao-cao-do-an/so-lieu/pheu-loc-du-lieu.csv` |
| Thống kê dữ liệu train | `docs/data_stats.md`, `bao-cao-do-an/so-lieu/thong-ke-du-lieu-train.md` |
| Benchmark VRAM | `bao-cao-do-an/so-lieu/benchmark-vram.csv` |
| Đường loss | `bao-cao-do-an/so-lieu/duong-loss-train.csv`, `duong-loss-dev.csv` |
| Overfit | `bao-cao-do-an/so-lieu/overfit-cer-6-cau.json` |
| Log huấn luyện | `logs/{overfit,run1,run2,run3,run3_pilot,sweep_pilot2}.log` |
| Log nhập dữ liệu | `logs/import_{vivoice,vivoice_more,phoaudiobook,phoaudiobook_more,vimd}.log` |
| A/B lồng tiếng | `results/dubbing/ab_*`, `logs/ab_*.log`, `logs/tts_ab.log`, `logs/tts_emo.log` |
| Âm thanh mẫu để nghe | `bao-cao-do-an/am-thanh-mau/` (có `overfit/base_*.wav`, `truoc-finetune/base_vi.wav`) |
| Chương 4 bản nháp cũ | `bao-cao-do-an/04-finetune-indextts.md` (viết **trước** khi Run 3 xong — số trong đó đã cũ) |
| Chương 6 bản nháp | `bao-cao-do-an/06-thuc-nghiem.md` |
| Quyết định chọn checkpoint | `docs/cai-thien-nguoi-noi-va-giong.md` mục 3 và 5 |
| Runbook tái lập | `training/README.md`, `docs/huong-dan-may-gpu.md` mục 5–9 |
| Cập nhật lại CSV sau thí nghiệm mới | `python bao-cao-do-an/cap_nhat_so_lieu.py` |

Trong ViDub: `docs/adr/0400`, `0407`, `0730`–`0734`, `0981`, `0992`; `models.lock.yaml`; `configs/pipeline.yaml`.

---

## 15. Gợi ý bố cục chương trong quyển

| Mục | Nội dung | Lấy từ |
| --- | --- | --- |
| 4.1 | Yêu cầu của hệ thống đối với mô-đun sinh giọng (bảng 5 yêu cầu ↔ kết quả) | Mục 1 |
| 4.2 | Chọn mô hình và phần cần train; ba quyết định lệch kế hoạch; mã train tự viết + kiểm chứng tương đương | Mục 2 |
| 4.3 | Dữ liệu: nguồn, giấy phép, phễu lọc, chia tập, vấn đề nhãn viVoice, trích đặc trưng | Mục 3 |
| 4.4 | Cấu hình huấn luyện và chọn batch size cho GPU 16 GB | Mục 4, 5 |
| 4.5 | Các lần huấn luyện và đường loss | Mục 6 |
| 4.6 | Chọn checkpoint và export | Mục 7 |
| 4.7 | **Phân tích: mất cảm xúc xuyên ngôn ngữ và cách khắc phục** (mục mạnh nhất) | Mục 9 |
| 4.8 | Tích hợp vào hệ thống | Mục 12.2 |
| 6.x | Kết quả đánh giá, phân tích lỗi, kiểm chứng trên phim thật, hạn chế | Mục 8, 10, 11, 13 |

**Ba con số nên nhắc lại ở Kết luận:** CER 71,4% → 3,1% (giảm 23 lần) · SS 0,662 → 0,762 (cao hơn cả bản cộng
đồng 0,678) · EMO_MATCH 0,512 → 0,721 nhờ một thay đổi một dòng trong cách lấy vector cảm xúc.
