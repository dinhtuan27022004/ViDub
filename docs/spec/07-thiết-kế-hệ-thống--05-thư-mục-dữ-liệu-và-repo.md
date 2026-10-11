## Thiết kế hệ thống

### Thư mục dữ liệu và repo

Kho file /data

```
/data/
  jobs/
    job_7k2m9qxa/                  # một thư mục cho mỗi job (ví dụ phim_mau_01)
      job.json                     # file JSON chung giữa các khâu; "background": "stems/bgm.wav"; mọi đường dẫn bên trong là tương đối
      input/
        source.mp4                 # video gốc; đuôi theo file tải lên: mp4 | mkv | mov | webm
      audio/
        source_16k.wav             # extract: 16 kHz mono cho asr, diarize
        source_44k.wav             # extract: 44.1 kHz stereo cho separate (bị dọn)
        thumbnail.jpg              # extract: khung hình ở giây thứ 5
      stems/
        vocals.wav                 # separate: giọng nói, dùng cắt mẫu giọng và tải kind vocals
        bgm.wav                    # separate: nhạc nền và tiếng động, mix luôn cần
      refs/
        SPK_0.wav                  # diarize: mẫu 5-10 giây của spk_0, chỉ lấy từ câu của chính spk_0
        SPK_1.wav                  # diarize: mẫu của spk_1 (giọng thư viện không chép vào đây, tts đọc thẳng /data/voices)
      tts/
        12.wav                     # tts: seg_00012 (idx 12), dài 2.61 giây cho khe 2.68 giây; bị ghi đè khi rerun đổi adapter TTS
        13.wav                     # tts: seg_00013 (86.40 đến 88.95, spk_1)
        tmp/                       # bản sinh lần 1 của mức 1; audio nghe thử {task_id}.wav gắn job, xoá sau 24 giờ (bị dọn)
      mix/                         # file tạm của mix: vi_voice.wav (chỉ giọng), bgm_ducked.wav (bị dọn)
      output/
        r1/
          dubbed.mp4               # video lồng tiếng lượt 1; tải về với tên phim_mau_01_vi.mp4
          vi_audio.wav             # audio lồng tiếng hoàn chỉnh (giọng Việt đã trộn nhạc nền, -16 LUFS), kind dubbed_audio
        r2/                        # lượt rerun từ tts (có thể bằng adapter TTS khác); dọn dẹp chỉ giữ lượt mới nhất
          dubbed.mp4
          vi_audio.wav
      logs/
        extract.log                # stderr của tiến trình con (mọi print của thư viện) cộng log JSON lines của runner
        separate.log
        asr.log
        diarize.log
        translate.log
        tts.log
        mix.log
  voices/
    voice_3h8d1x7k.wav             # giọng thư viện đã chuẩn hoá, tối đa 10 giây; tts đọc qua cfg.paths.voices_dir
    tmp/                           # audio nghe thử theo voice_id: {task_id}.wav, xoá sau 24 giờ
  models/                          # scripts/fetch_models.py tải trước; sha256 ghi vào models.lock.yaml trong repo
    indextts2-vi/                  # checkpoint IndexTTS2 tiếng Việt cộng đồng (adapter indextts2_vi)
    indextts25/                    # IndexTTS 2.5 gốc, commit d9e41aa (adapter indextts25_base)
    indextts25-vi/
      ckpt-2026-09-28/             # mỗi checkpoint fine-tune đăng ký thành adapter indextts25_vi
    f5tts-vi/                      # checkpoint F5-TTS tiếng Việt cộng đồng
    vixtts/                        # XTTS-v2 fine-tune tiếng Việt
    faster-whisper-large-v3/
    qwen2.5-7b-instruct/
    hf/                            # HF_HOME cho model còn lại (pyannote, wav2vec2 căn mốc, htdemucs)
  eval/
    mos/
      set_4m8q2x7c/                # một bộ MOS; audio được chép vào đây nên xoá job không ảnh hưởng
        mi_q7w2k9ze.wav            # bài nghe
        mi_q7w2k9ze_ref.wav        # giọng gốc để chấm similarity
        mi_q7w2k9ze.mp4            # clip để chấm sync (nếu có)
    bench/
      {suite}/                     # bộ test 3-5 clip: video, transcript chuẩn Anh/Trung, bản dịch tham chiếu, nhãn người nghe từng câu
    runs/
      {run_id}/                    # kết quả một lần python -m dubcore.bench run|score|report: audio sinh ra, metric, bảng báo cáo
  samples/
    sample_zh_01/                  # video gốc để scripts/seed_samples.py dựng job mẫu (F46)
      source.mp4
      sample.json                  # title, source_lang, duration, demo_job_id
  traces/                          # chỉ có trên máy dev, không sao lưu, dọn cùng job
    jobs/
      job_7k2m9qxa/
        translate.json             # viztracer của một khâu khi DUB_TRACE=1, mở bằng vizviewer
    api/
      test_approve_address_matrix.json  # viztracer của một endpoint, sinh khi chạy contract test với DUB_TRACE=1

Quy tắc:
- Ghi file tạm (.part) rồi os.replace, nên huỷ hay worker chết đều không để lại file dở.
- Trên đĩa luôn dùng tên cố định. Tên đẹp khi tải về (phim_mau_01_vi.mp4) chỉ đặt ở Content-Disposition.
- Dọn dẹp (POST /system/cleanup, API chạy đồng bộ) nhận older_than_days 14, 30 (mặc định, khuyên dùng) hoặc 60 và dry_run để chạy thử. Dọn thường chỉ xoá audio/source_44k.wav, tts/tmp/, mix/ và output/r{n} cũ (giữ bản mới nhất). Giữ stems, tts, refs để vẫn sửa và rerun được.
- Dọn sâu: gửi "archive": true (mặc định false) trong body của POST /system/cleanup. API xoá thêm stems/, tts/ và refs/ của các job thoả older_than_days, đặt archived = true và trả thêm "archived_jobs": n. Job đã archived bị chặn sửa và rerun bằng 409 JOB_ARCHIVED.
- Job mẫu không xoá được (409 SAMPLE_JOB_PROTECTED) và không bị dọn sâu.
- Adapter chỉ nhận đường dẫn cục bộ dưới /data/models, không tự tải model lúc chạy.
- Ngoài /data: venv của adapter ở /opt/venvs/<adapter> trong image worker-gpu (dựng bằng uv từ envs/<adapter>/), bản sao lưu ở ./backups trên máy chủ.
```

Repo

```
dubbing-vi/                                  # monorepo
  README.md
  docker-compose.yml                         # nginx, api, worker-cpu, worker-gpu, redis, postgres
  docker-compose.gpu.yml                     # cấp GPU cho worker-gpu
  docker-compose.dev.yml                     # máy không GPU, DUB_PROFILE=dev
  .env.example                               # DATABASE_URL, REDIS_URL, API_KEY, SECRET_KEY, PAYMENT_PROVIDER, PAYMENT_WEBHOOK_SECRET (could), HF_TOKEN, DUB_PROFILE, GPU_MODE, DUB_TRACE
  Makefile                                   # make dev | test | demo | backup | restore | envs | bench | diagrams | trace-api
  models.lock.yaml                           # tên model, nguồn, revision, sha256; scripts/fetch_models.py ghi và kiểm
  .github/
    pull_request_template.md                 # checklist nghiệm thu
    workflows/ci.yml                         # lint, test, contract test, build
  docs/
    adr/                                     # mỗi quyết định kỹ thuật một file
    acceptance/                              # kịch bản nghiệm thu
    debug.md                                 # cách dùng viztracer và code2flow
    diagrams/                                # code2flow, sinh bằng make diagrams, không vẽ trong CI
      orchestrator.svg
      runner.svg
      api/                                   # mỗi endpoint một sơ đồ <method>_<path>.svg, ví dụ post_jobs_job_id_address_matrix_approve.svg
  schemas/
    job.schema.json                          # chốt đầu GĐ1
    fixtures/                                # job.json mẫu job_7k2m9qxa cho contract test
  configs/
    pipeline.yaml                            # adapter mặc định từng khâu (tts: indextts2_vi, translate: qwen25_hf), max_total_speedup 1.3, mix -16 LUFS
    dev.yaml                                 # adapter mock, model nhỏ
    gpu12.yaml
    gpu24.yaml
    billing.yaml                             # gói credit và giá mặc định để seed; nguồn giá khi cắt cài đặt giá trên web
  envs/                                      # mỗi adapter một thư mục, requirements ghim phiên bản; uv dựng thành /opt/venvs/<adapter>
    audio/requirements.txt                   # htdemucs, faster_whisper, whisperx, pyannote31 dùng chung
    qwen25_hf/requirements.txt               # transformers, bitsandbytes
    qwen25_gguf/requirements.txt             # llama-cpp-python
    indextts2_vi/requirements.txt
    indextts25/requirements.txt              # IndexTTS 2.5 commit d9e41aa, dùng cho indextts25_base và indextts25_vi
    f5tts_vi/requirements.txt                # f5-tts==1.1.22
    vixtts/requirements.txt                  # fork thinhlpg/TTS tag 0.1.1
    mms_tts_vie/requirements.txt             # could
    bench/requirements.txt                   # jiwer, sacrebleu, unbabel-comet, UTMOS, speaker embedding
  dubcore/                                   # thư viện pipeline, chạy được không cần web
    pyproject.toml
    dubcore/
      run.py                                 # điểm vào python -m dubcore.run, chuyển sang core/run.py
      core/
        interfaces.py                        # run(job_dir, cfg, progress) -> None, giao diện adapter TTS, StageError (chốt đầu GĐ1)
        registry.py                          # tên adapter -> khâu, module, env, khả năng (clone, needs_ref_text, duration_modes, duration_factor_range, languages, available)
        run.py                               # <stage>|retranslate|shorten|address_suggest|synthesize|preview; dựng cfg từ pipeline.yaml + profile + options
        jobfile.py                           # đọc, ghi job.json nguyên tử
        progress.py                          # tiến độ JSON trên fd riêng; print của thư viện sang stderr
        errors.py                            # ánh xạ mã lỗi adapter về mã khâu canon, giữ details.adapter_code
        audio_utils.py                       # speech_span(path, top_db=40) dùng chung cho tts, mix và bench
      adapters/
        extract/ffmpeg.py
        separate/htdemucs.py
        asr/faster_whisper.py                # faster-whisper + căn mốc WhisperX
        diarize/pyannote31.py                # kèm cắt refs, chế độ một người
        translate/qwen25_hf.py               # ngân sách ký tự, prompt theo ma trận xưng hô, hậu kiểm address_mismatch, address_suggest, shorten
        translate/qwen25_gguf.py
        tts/indextts2_vi.py                  # kèm clone_per_line
        tts/indextts25.py                    # indextts25_base và indextts25_vi (mỗi checkpoint một mục registry)
        tts/f5tts_vi.py
        tts/vixtts.py
        tts/mms_tts_vie.py                   # could
        mix/ffmpeg_mix.py                    # timeline, atempo, ducking, loudnorm -16 LUFS
        mock/                                # mock cho từng khâu
      tts/
        duration.py                          # none, regenerate, native, post_stretch; speed = 1 / duration_factor; ngân sách max_total_speedup
      bench/                                 # python -m dubcore.bench run|score|report --suite <tên> --presets <a,b,c>
        asr_metrics.py                       # WER, CER, DER
        mt_metrics.py                        # BLEU, chrF++, COMET, độ đúng người nghe, tỉ lệ dùng đúng xưng hô
        tts_metrics.py                       # CER bằng PhoWhisper, độ giống giọng, UTMOS, sai lệch thời lượng, độ to so với cấu hình mix
    tests/
      contract/                              # OpenAPI khớp kiểu TypeScript, job.json khớp schema; mỗi adapter qua cùng bộ test giao diện
      fixtures/                              # clip_30s_zh.mp4, clip_30s_en.mp4, clip_music_only.mp4
      test_audio/
      test_translate/
      test_mix/
      test_tts/
  server/
    pyproject.toml
    alembic/                                 # migration cho 23 bảng, ba đợt GĐ1, GĐ2, GĐ3
    Dockerfile.api
    Dockerfile.worker-cpu
    Dockerfile.worker-gpu                    # dựng mọi venv từ envs/ bằng uv
    app/
      main.py
      auth/                                  # đăng ký, đăng nhập, cookie session và admin_session, X-API-Key, current_user, require_admin
      users/                                 # python -m app.users.create | set_password | totp
      credits/                               # CreditService (quote, hold, settle_for_job, grant_signup, purchase, adjust, reverse_purchase)
      billing/                               # gói, đơn, hoá đơn, PaymentProvider; python -m app.billing.reconcile
      admin/audit.py                         # ghi admin_audit_log (không có trang xem)
      errors.py                              # định dạng lỗi chung
      routers/
        auth.py                              # /auth (đăng ký, đăng nhập, ghi nhớ 7 ngày, khoá tạm 1 phút, quên mật khẩu bằng email)
        me.py                                # /me/dashboard cho Trang chủ
        credits.py                           # /credits (số dư, lịch sử, báo giá)
        billing.py                           # /billing (gói, đơn, hoá đơn, webhook)
        admin.py                             # /admin (đăng nhập quản trị, người dùng, điều chỉnh, khoá, video, gói, giá, giao dịch, số liệu, xoá lượt trả lời MOS)
        jobs.py                              # tạo, danh sách, chi tiết, huỷ, rerun (kể cả đổi options.tts.adapter), approve, xoá, export, import
        segments.py                          # danh sách, PATCH lời tiếng Việt (vi) của một câu, retranslate, shorten
        speakers.py                          # danh sách, PATCH, ref-audio, merge, confirm, save-as-voice
        address.py                           # GET, PUT, approve ma trận xưng hô
        voices.py                            # thư viện giọng
        tts.py                               # synthesize, tts/preview, tasks
        eval.py                              # MOS, metrics
        outputs.py
        events.py                            # SSE
        system.py                            # health, status (ổ lưu trữ, worker, phiên bản, nhiệt độ GPU), capabilities (kèm adapters), cleanup
        internal.py                          # bundle, results cho chế độ theo lô
      schemas/                               # Pydantic; mỗi router một file
      db/models.py
      core/
        orchestrator.py                      # advance_job
        jobfile_sync.py                      # xuất, nhập job.json và DB
        events.py                            # XADD events:{job_id}
        storage.py                           # đường dẫn trong /data
        cleanup.py                           # dọn dẹp đồng bộ 14/30/60 ngày, chạy thử, archive
      worker/
        celery_app.py                        # hàng đợi cpu, gpu, gpu_interactive
        tasks.py
        runner.py                            # chọn venv theo adapter, tiến trình con, heartbeat, đo VRAM, OOM, huỷ, reconcile; DUB_TRACE=1 thì bọc tiến trình con bằng viztracer
      eval/
        build_mos_set.py                     # python -m app.eval.build_mos_set
        delete_session.py                    # python -m app.eval.delete_session <session_id> (dự phòng cho API xoá theo response_code)
    tests/
      conftest.py                            # fixture trace_api: DUB_TRACE=1 thì ghi viztracer cho từng test endpoint vào /data/traces/api/
      contract/                              # mỗi endpoint một test gọi qua TestClient
  web/
    package.json
    src/
      api/                                   # client, schema.d.ts sinh bằng openapi-typescript
      shared/                                # dùng chung cho hai khu: hooks/useJobEvents.ts (SSE, Last-Event-ID, polling 3 giây khi lỗi), bảng lịch sử credit, định dạng tiền
      user/                                  # cây route / của ứng dụng người dùng, không import src/admin
        pages/
          LoginPage.tsx                      # Đăng nhập và Tạo tài khoản
          HomePage.tsx                       # Trang giới thiệu (/), công khai: chức năng, video demo tĩnh, không gọi API
          DashboardPage.tsx                  # Trang chủ (/home): lời chào, số dư, Credit đã dùng 10 ngày qua, Dự án theo trạng thái, Dự án gần đây
          JobsPage.tsx                       # Dự án của tôi: Lưới và Danh sách, ô Lọc theo trạng thái có số video, tìm, sắp xếp
          JobUploadPage.tsx                  # Tải lên và xử lý (/jobs/new, /jobs/:jobId): form, XHR, tracker 5 mục, nút theo trạng thái, tự chuyển sang Thông tin nhân vật sau 1,5 giây
          SpeakersPage.tsx                   # Thông tin nhân vật (bước 1): tab mỗi nhân vật, Giọng Việt 3 chế độ, Tóm tắt, Tiếp tục
          AddressPage.tsx                    # Ma trận xưng hô (bước 2): bảng người nói × người nghe, Tự xưng, Về gợi ý
          EditorPage.tsx                     # Duyệt phụ đề (bước 3), Rút gọn giúp tôi, Cần kiểm tra, Tiếp tục
          ResultPage.tsx                     # Hoàn thành (bước 4), tiêu đề Xem và tải về: xem và tải video
          VoicesPage.tsx                     # Giọng đọc
          CreditsPage.tsx                    # Credit và thanh toán, thanh toán thử
        components/
          SegmentTable.tsx                   # danh sách ảo
          StageProgress.tsx
          JourneyBar.tsx                     # thanh hành trình 4 bước dùng chung cho trang của một video, nút Tiếp tục ở cuối
          ProcessingDialog.tsx               # hộp xử lý có thanh % giữa các bước (Đang chuẩn bị ma trận xưng hô, Đang dịch phụ đề, Đang lồng tiếng)
          UsageCharts.tsx                    # hai biểu đồ ở Trang chủ
          TrackTimeline.tsx                  # dòng thời gian dưới video ở trang Duyệt phụ đề: mỗi nhân vật một track, track Âm thanh nền, tắt tiếng từng track
          VoicePicker.tsx
          SynthesizePanel.tsx                # nút Nghe thử giọng Việt, tạo giọng mới khi câu chưa có hoặc giọng đã cũ, trình phát nhỏ
      admin/                                 # cây route /admin/*, chunk nạp lười riêng, không import src/user
        pages/
          AdminLoginPage.tsx                 # Đăng nhập quản trị
          AdminDashboardPage.tsx             # Tổng quan
          AdminUsersPage.tsx                 # Người dùng, điều chỉnh credit, khoá tài khoản
          AdminBillingPage.tsx               # Credit và giao dịch
          MosResultsPage.tsx                 # Khảo sát chất lượng
          SystemPage.tsx                     # Hệ thống
      public/MosPage.tsx                     # trang chấm công khai /eval/:setId
  notebooks/
    colab_batch_runner.ipynb                 # cell dựng venv TTS, venv audio và dịch
  scripts/
    fetch_models.py                          # tải model vào /data/models, ghi và kiểm sha256 trong models.lock.yaml
    build_envs.sh                            # uv venv + uv pip sync cho từng envs/<adapter>/
    seed_samples.py                          # job mẫu is_sample, quantri@example.com, Minh Anh (12 credit) và dữ liệu khu quản trị; ghi sổ qua CreditService rồi chạy reconcile --check
    backup.sh                                # pg_dump + nén /data
    restore.sh
    diagrams.py                              # duyệt app.routes, chạy code2flow --target-function cho từng endpoint ra docs/diagrams/api/
  training/
    tts_finetune/                            # port trainer sang IndexTTS 2.5; đo token mỗi âm tiết với tiktoken gốc, chỉ mở rộng .tiktoken và text_embedding khi chuỗi quá dài
    data_prep/                               # đăng ký, lọc, chuẩn hoá dữ liệu tiếng Việt (GĐ1, chưa huấn luyện)
    asr_experiments/
    mt_prompts/
```

