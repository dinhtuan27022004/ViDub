# Mục lục tài liệu ViDub

Tổng hợp mọi tài liệu hiện có trong repo (cập nhật 19/11/2026): mỗi tài liệu nói gì, nằm ở đâu, liên quan với
nhau thế nào và nên đọc theo thứ tự nào. Tài liệu gốc vẫn là nguồn sự thật; file này chỉ là bản đồ.

Số lượng: 1 kế hoạch HTML, 55 mục spec (cộng bản đầy đủ `_full.md`), 18 màn hình prototype, 179 ADR,
11 file kịch bản nghiệm thu, 4 tài liệu dev, 1 tài liệu gỡ lỗi, 1 sơ đồ gọi hàm, 6 README thành phần.

## 1. Sơ đồ tài liệu

```mermaid
flowchart TB
    PLAN["Kế hoạch Lồng tiếng Việt.html<br/>(kế hoạch gốc, 1 MB)"]

    subgraph SPEC["docs/spec/ — kế hoạch tách mục"]
        S00["00 Tổng quan"]
        S01["01–04 Pipeline, Giai đoạn,<br/>Adapter, Thời lượng"]
        S05["05 Chức năng trang web"]
        S06["06 Hợp đồng API"]
        S07["07 Thiết kế hệ thống"]
        S0810["08–10 Checklist, Metric, Rủi ro"]
        FULL["_full.md (bản đầy đủ)"]
    end

    PROTO["docs/prototype/project/<br/>18 màn hình *.dc.html + canvas.json"]

    CONV["docs/dev/conventions.md<br/>(quy ước bắt buộc)"]
    ADR["docs/adr/ — 179 ADR<br/>(quyết định lệch kế hoạch)"]
    ACC["docs/acceptance/<br/>kịch bản nghiệm thu F01–F77"]

    subgraph DEV["Hướng dẫn chạy và dựng máy"]
        ENVS["docs/dev/envs.md"]
        RUN["docs/dev/run-local.md"]
        DOCK["docs/dev/docker.md"]
        DBG["docs/debug.md"]
        DIAG["docs/diagrams/dubcore_run.svg"]
    end

    subgraph COMP["README từng thành phần"]
        RROOT["README.md (gốc)"]
        RCORE["dubcore/README.md"]
        RSRV["server/README.md"]
        RWEB["web/README.md"]
        RENV["envs/README.md"]
        R3P["third_party/README.md"]
    end

    CLAUDE["CLAUDE.md<br/>(chỉ dẫn cho agent)"]
    PR[".github/pull_request_template.md"]

    PLAN -->|chuyển sang markdown| SPEC
    PLAN -->|giao diện| PROTO
    S05 -.->|màn hình| PROTO
    SPEC -->|chốt chỗ mơ hồ| CONV
    CONV -->|mọi lệch kế hoạch ghi vào| ADR
    S05 -->|cột Nghiệm thu| ACC
    ACC --> PR
    CLAUDE --> CONV
    RROOT --> CONV
    RROOT --> DOCK
    CONV --> ENVS & RUN
    S07 -->|viztracer, code2flow| DBG --> DIAG
    RCORE -.->|ADR 0100–0108| ADR
    RWEB -.->|ADR 0300–0309| ADR
    RENV --> ENVS
    R3P -.->|ADR 0400| ADR
```

Thứ tự ưu tiên khi kế hoạch tự mâu thuẫn (theo `docs/dev/conventions.md`):

```mermaid
flowchart LR
    A["dev/conventions.md"] --> B["Code khung<br/>spec 03…05"] --> C["Hợp đồng API<br/>spec 06-*"] --> D["Thiết kế hệ thống<br/>spec 07-*"] --> E["Phần còn lại<br/>của kế hoạch"]
```

Mọi quyết định đi ngược kế hoạch được ghi thành một ADR trong `docs/adr/`.

## 2. Nên đọc theo thứ tự nào

| Bạn là | Đọc |
|---|---|
| Người mới vào dự án | [README.md](../README.md) → [spec 00 Tổng quan](spec/00-00-tong-quan.md) → [spec 01 Pipeline](spec/01-kiến-trúc-pipeline.md) → [spec 02 Bốn giai đoạn](spec/02-bốn-giai-đoạn.md) → [dev/conventions.md](dev/conventions.md) |
| Người dựng máy, chạy thử | [dev/conventions.md](dev/conventions.md) mục 5 → [dev/envs.md](dev/envs.md) → [dev/run-local.md](dev/run-local.md) hoặc [dev/docker.md](dev/docker.md) |
| Người viết adapter, khâu pipeline | spec 03 (adapter, nhất là `05-code-khung`, `08-thêm-một-adapter-mới`) → spec 04 → [dubcore/README.md](../dubcore/README.md) → ADR 01xx, 07xx |
| Người làm server | spec 06 (Hợp đồng API), spec 07 → [server/README.md](../server/README.md) → ADR 02xx, 06xx, 08xx |
| Người làm web | spec 05 → prototype → [web/README.md](../web/README.md) → ADR 03xx, 09xx |
| Người kiểm thử, nghiệm thu | [acceptance/README.md](acceptance/README.md) → mẫu PR → spec 09 (metric) |
| Agent (Claude Code) | [CLAUDE.md](../CLAUDE.md) → [dev/conventions.md](dev/conventions.md) |

## 3. Kế hoạch gốc và spec

### 3.1. Kế hoạch gốc

- [Kế hoạch Lồng tiếng Việt.html](Kế%20hoạch%20Lồng%20tiếng%20Việt.html): bản kế hoạch toàn hệ thống của đồ án
  (nhóm 3 người), có tab Pipeline, Giai đoạn, Adapter, Thời lượng, Chức năng web, API, Hệ thống, Checklist, Metric,
  Rủi ro. Checklist trong bản HTML là phần tương tác (lưu trạng thái cho cả nhóm), bản markdown không giữ được.

### 3.2. `docs/spec/` — kế hoạch tách theo mục

Tên file: `<số mục>-<tên mục>--<số mục con>-<tên mục con>.md`. [_full.md](spec/_full.md) (khoảng 9 500 dòng) là
toàn bộ kế hoạch trong một file.

| Mục | File | Nội dung |
|---|---|---|
| 00 | [00-00-tong-quan.md](spec/00-00-tong-quan.md) | Mục tiêu, phạm vi, hai việc còn thiếu thông tin (GPU, email đăng ký dữ liệu) |
| 01 | [01-kiến-trúc-pipeline.md](spec/01-kiến-trúc-pipeline.md) | Bảy khâu extract → separate → asr → diarize → translate → tts → mix |
| 02 | [02-bốn-giai-đoạn.md](spec/02-bốn-giai-đoạn.md) | GĐ1 hệ thống chạy được, GĐ2 fine-tune và hoàn thiện, GĐ3 đóng băng, điều kiện "xong" |
| 03 | `03-kiến-trúc-adapter--00…10` (11 file) | Cách khâu gọi adapter, bảy khâu và adapter cắm vào, nguyên tắc, **adapter dự kiến**, **code khung** (interfaces, registry, run), cô lập môi trường (venv riêng), kiểm thử chung, thêm adapter mới, ánh xạ mã lỗi, rủi ro |
| 04 | [04-điều-khiển-thời-lượng-câu-nói.md](spec/04-điều-khiển-thời-lượng-câu-nói.md) | Ba mức điều khiển thời lượng câu TTS cho khớp khẩu hình |
| 05 | `05-chức-năng-trang-web--00…10` (11 file) | Nguyên tắc giao diện cho người không rành kỹ thuật, danh sách màn hình, bảng chức năng F01–F77, **7 luồng người dùng** (lồng một video, sửa nhân vật và phụ đề, tinh chỉnh, chấm MOS, lồng lại khi lỗi, credit có tính phí, quản trị) |
| 06 | `06-hợp-đồng-api--00…07` (8 file) | Quy ước chung, **danh sách endpoint** (file lớn nhất, gần 4 000 dòng), sự kiện SSE, mã lỗi, luồng credit giữ tạm/trừ/hoàn, giao diện nội bộ giữa các module, định dạng `job.json` |
| 07 | `07-thiết-kế-hệ-thống--00…13` (14 file) | Thành phần, một job đi qua hệ thống, trạng thái job, cơ sở dữ liệu, thư mục dữ liệu và repo, chạy model trên GPU, viztracer, code2flow, triển khai, yêu cầu phi chức năng, lựa chọn công nghệ, rủi ro, **ngoài phạm vi phiên bản 1** |
| 08 | [08-checklist-theo-giai-đoạn.md](spec/08-checklist-theo-giai-đoạn.md) | Chỉ còn khung (checklist là phần tương tác trong bản HTML) |
| 09 | [09-bộ-metric-đo-hệ-thống.md](spec/09-bộ-metric-đo-hệ-thống.md) | Metric chất lượng từng khâu, hiệu năng, bộ benchmark, đánh giá người nghe (MOS), dùng metric để ra quyết định |
| 10 | [10-rủi-ro-và-cách-xử-lý.md](spec/10-rủi-ro-và-cách-xử-lý.md) | Rủi ro chung của dự án và cách xử lý |

### 3.3. Prototype giao diện

[prototype/project/](prototype/project/): 18 màn hình HTML tương tác. Tên hiển thị lấy từ `canvas.json`; chữ trên
giao diện web phải lấy nguyên văn từ đây.

| Khu | Màn hình (file → tên) |
|---|---|
| Công khai | `Login` Đăng nhập và tạo tài khoản · `Home` Trang giới thiệu · `MosRate` Khảo sát nghe thử |
| Người dùng | `Dashboard` Trang chủ · `Jobs` Dự án của tôi · `JobProgress` Tải lên và xử lý · `Speakers` Thông tin nhân vật · `Address` Ma trận xưng hô · `Editor` Duyệt phụ đề · `Result` Hoàn thành · `Voices` Giọng đọc · `Credits` Credit và nạp thêm |
| Quản trị | `AdminLogin` Đăng nhập · `AdminDashboard` Tổng quan · `AdminUsers` Người dùng · `AdminBilling` Credit và giao dịch · `Eval` Khảo sát chất lượng · `System` Hệ thống |

## 4. Quy ước và hướng dẫn cho người phát triển

| File | Nội dung |
|---|---|
| [CLAUDE.md](../CLAUDE.md) | Chỉ dẫn ngắn cho agent: đọc conventions trước, luôn `source scripts/dev-env.sh`, lệnh test, không tự commit |
| [dev/conventions.md](dev/conventions.md) | **Bắt buộc cho mọi người.** Bố cục repo, tên module dubcore chốt, 9 venv adapter, 4 profile (`dev`, `cpu_debug`, `gpu12`, `gpu24`), quy tắc máy dev (ổ `/` gần đầy, cổng, GPU dùng chung, model có sẵn), ngôn ngữ và phong cách code, kiểm thử |
| [dev/envs.md](dev/envs.md) | Dựng venv bằng `scripts/build_envs.sh`, tải và liên kết model, dung lượng, media test, những gì đã kiểm chứng trên RTX 5070 Ti (ADR 0400–0409) |
| [dev/run-local.md](dev/run-local.md) | Chạy API, hai worker Celery và web trực tiếp trên máy dev; lồng một video thật qua web; e2e trên stack thật; kết quả đo |
| [dev/docker.md](dev/docker.md) | Bốn file compose (gốc, gpu, dev, local), biến môi trường, máy demo GPU, laptop, chạy theo lô trên Colab/Kaggle, sao lưu, sự cố thường gặp |
| [debug.md](debug.md) | Gỡ lỗi bằng viztracer (chạy thật, có thời gian) và code2flow (sơ đồ gọi hàm tĩnh) |
| [diagrams/dubcore_run.svg](diagrams/dubcore_run.svg) | Sơ đồ gọi hàm của `dubcore.run` do code2flow vẽ (nguồn `dubcore_run.gv`) |

README của từng thành phần:

| File | Nội dung |
|---|---|
| [README.md](../README.md) | Giới thiệu, sơ đồ pipeline, cấu trúc repo, cài đặt, chạy trực tiếp, `run_full.py`, Docker, kiểm thử, **bảng tiến độ** |
| [dubcore/README.md](../dubcore/README.md) | Lõi pipeline: bố cục, CLI `python -m dubcore.run`, kênh tiến độ, cách viết khâu, tác vụ lẻ, nghe thử, `job.json`, kiểm thử |
| [server/README.md](../server/README.md) | API FastAPI: cấu trúc gói `app`, thêm endpoint, lỗi, ID, đường dẫn `/data`, trả media, SSE, worker Celery, CSDL, test |
| [web/README.md](../web/README.md) | React + Vite + Mantine: lệnh, ranh giới khu người dùng / quản trị / công khai, route, lấy dữ liệu, component dùng chung, chữ giao diện, kiểm thử |
| [envs/README.md](../envs/README.md) | Bảng venv: Python, adapter dùng, gói chính đã ghim |
| [third_party/README.md](../third_party/README.md) | Mã IndexTTS (commit d9e41aa) và fork viXTTS chép vào repo, giấy phép, cách cập nhật |
| [dubcore/tests/fixtures/media/LICENSES.md](../dubcore/tests/fixtures/media/LICENSES.md) | Nguồn và giấy phép media test, video mẫu |

Tài liệu dạng dữ liệu (không phải văn bản nhưng nên biết): [schemas/job.schema.json](../schemas/job.schema.json) và
job.json mẫu ở `schemas/fixtures/`, `configs/pipeline.yaml`, `configs/billing.yaml`, `models.lock.yaml`,
`notebooks/colab_batch_runner.ipynb`.

## 5. ADR — quyết định kỹ thuật (`docs/adr/`)

Mỗi file `NNNN-ten.md` gồm Trạng thái, Phạm vi, Bối cảnh, Quyết định. Số ADR nhóm theo dải, ứng với phần việc:

```mermaid
flowchart LR
    subgraph DUB["dubcore"]
        A1["01xx lõi, khâu,<br/>kiểm thử adapter"]
        A7["07xx adapter<br/>model thật"]
    end
    subgraph SRV["server"]
        A2["02xx nền server"]
        A6["06xx hợp đồng HTTP"]
        A8["08xx credit, orchestrator,<br/>worker, quản trị"]
    end
    subgraph WEB["web"]
        A3["03xx nền web"]
        A9a["09xx màn hình"]
    end
    subgraph INFRA["hạ tầng"]
        A4["04xx venv, model"]
        A5["05xx dịch qua API, debug"]
        A9b["096x–099x Docker, CI,<br/>nghiệm thu, sửa sau tích hợp"]
    end
```

| Dải | Chủ đề | Ví dụ |
|---|---|---|
| 0100–0108 | Lõi dubcore: mã thoát, kênh tiến độ, `job.json`, cấu hình và profile, điểm vào khâu, gói hatchling | 0100 mã thoát OOM, 0101 giao thức kênh tiến độ |
| 0150–0159 | Khâu âm thanh và mix: diarize, extract, ASR, mẫu giọng, atempo, ducking, phụ đề SRT/VTT, adapter giả | 0156 atempo và đặt câu, 0157 hạ nhạc nền và độ to |
| 0170–0178 | Khâu dịch và TTS: ngữ cảnh lô, hậu kiểm và gợi ý xưng hô, retranslate/shorten, hash TTS, chuẩn hoá văn bản Việt | 0172 hậu kiểm xưng hô, 0173 gợi ý ma trận |
| 0190–0194 | Bộ kiểm thử chung cho adapter, e2e profile dev | 0190 ba tầng kiểm thử |
| 0200–0213 | Nền server: enum CSDL, migration theo GĐ, mã lỗi, cookie và xác thực, rate limit Redis, SSE, health, test | 0204 phiên cookie, 0207 sự kiện SSE |
| 0300–0309 | Nền web: code splitting, phiên bản thư viện, font, SSE nối lại, proxy Vite, port prototype sang React | 0308 các điểm không chép nguyên prototype |
| 0400–0409 | Venv, model, third_party, checkpoint chính, media test, khoá phụ thuộc | 0407 checkpoint chính indextts25_vi r3_040000 |
| 0500–0501 | Dịch bằng LLM qua API làm mặc định; viztracer, graphviz | 0500 dịch qua OpenRouter/xAI |
| 0600–0661 | Hợp đồng HTTP viết trước: credit, đơn mua, quản trị, jobs, thư viện giọng, task lẻ, MOS, Celery, capabilities | 0600 trả 501 khi chưa làm, 0660 ghép hợp đồng ba nhóm |
| 0700–0751 | Adapter model thật: Demucs, faster-whisper, WhisperX, pyannote, Qwen2.5 (HF, GGUF), NLLB-200, MMS-TTS, IndexTTS, F5-TTS, viXTTS | 0730–0734 điều khiển thời lượng IndexTTS |
| 0800–0806 | Credit và thanh toán: seed gói, báo giá, giữ tạm, đối soát, khoá đồng thời | 0803 báo giá và giữ tạm |
| 0820–0848 | Orchestrator và job: capabilities, đồng bộ CSDL ↔ `job.json`, khoá, huỷ, rerun, hàng đợi, task lẻ, sửa nhân vật, mẫu giọng, ma trận | 0823 thứ tự khoá, 0826 rerun |
| 0860–0869 | Runner và worker: pipe tiến độ riêng, CLI worker, nhận khâu, bundle theo lô, dọn dẹp, tự tắt, khởi động lại | 0860 `--progress-fd` |
| 0880–0888 | Giọng tải lên, đăng nhập và số liệu quản trị, MOS (hình vuông Latin), xoá giọng đang dùng | 0883 chia bài MOS |
| 0900–0952 | Từng màn hình web: trang chủ, nhân vật, ma trận, duyệt phụ đề, giọng đọc, credit, MOS, khu quản trị | 0921 tắt tiếng từng track trên trình duyệt |
| 0960–0963 | Docker Compose, seed ngày bảo vệ, CI và notebook theo lô, kịch bản nghiệm thu | 0960 bộ file compose |
| 0980–0992 | Sửa sau khi ghép đầu-cuối: capabilities cho admin, tốc độ nói, nginx, httpx, TTS mặc định | 0992 TTS mặc định là indextts25_vi |

Danh sách đầy đủ: `ls docs/adr/`, hoặc tìm theo chủ đề bằng `grep -l "<từ khoá>" docs/adr/*.md`.

## 6. Kiểm thử và nghiệm thu

- [acceptance/README.md](acceptance/README.md): cách chuẩn bị dữ liệu (`scripts/seed_samples.py`), bốn mốc chạy lại
  toàn bộ (CLI đầu-cuối trong GĐ1, Web MVP cuối GĐ1, cổng kiểm tra sau fine-tune thử trong GĐ2, đóng băng cuối GĐ3).
- Mười file kịch bản theo nhóm chức năng:

| File | Chức năng |
|---|---|
| [01-tai-len-va-tao-job.md](acceptance/01-tai-len-va-tao-job.md) | F01, F02, F03, F46, F44, F47 |
| [02-theo-doi-tien-do.md](acceptance/02-theo-doi-tien-do.md) | F05, F06 |
| [03-bien-tap-phu-de.md](acceptance/03-bien-tap-phu-de.md) | F08, F70, F09, F12, F13, F15, F76 |
| [04-nhan-vat-xung-ho-giong-noi.md](acceptance/04-nhan-vat-xung-ho-giong-noi.md) | F18–F25, F73, F74, F75 |
| [05-xem-va-tai-ket-qua.md](acceptance/05-xem-va-tai-ket-qua.md) | F26, F27, F28 |
| [06-quan-ly-job.md](acceptance/06-quan-ly-job.md) | F30, F72, F77, F31, F32, F45, F33 |
| [07-danh-gia.md](acceptance/07-danh-gia.md) | F35–F38 |
| [08-he-thong-va-dang-nhap.md](acceptance/08-he-thong-va-dang-nhap.md) | F39–F42, F71 |
| [09-tai-khoan-va-credit.md](acceptance/09-tai-khoan-va-credit.md) | F48–F55, F57, F58, F59 |
| [10-khu-quan-tri.md](acceptance/10-khu-quan-tri.md) | F60–F68 |

- [.github/pull_request_template.md](../.github/pull_request_template.md): mẫu PR, bắt ghi mã chức năng, giai đoạn
  và kết quả chạy kịch bản nghiệm thu.

## 7. Chỗ còn thiếu hoặc lệch

- `docs/spec/08-checklist-theo-giai-đoạn.md` chỉ còn khung; trạng thái checklist chỉ có trong bản HTML.
- `docs/dev/conventions.md` liệt kê thư mục `training/` nhưng repo chưa có; mã fine-tune IndexTTS 2.5 nằm ngoài repo
  (`/data_hdd/Vidub/do-an-long-tieng-indextts/`), như bảng tiến độ trong README gốc ghi.
- Benchmark `python -m dubcore.bench` chưa làm nên chưa có tài liệu bảng baseline theo spec 09.
- Chưa có tài liệu riêng cho `configs/pipeline.yaml` (preset, profile); thông tin rải ở conventions, README gốc và
  spec 03.
