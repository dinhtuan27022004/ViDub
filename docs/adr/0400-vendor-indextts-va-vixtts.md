# 0400. Vendor mã IndexTTS và fork viXTTS vào third_party, cài không editable

- Trạng thái: chấp nhận
- Phạm vi: third_party/index-tts, third_party/vixtts-TTS, envs/indextts, envs/xtts, scripts/build_envs.sh

## Bối cảnh

Kế hoạch ghi IndexTTS là submodule ghim commit d9e41aa, dựng venv bằng
`UV_PROJECT_ENVIRONMENT=... uv sync --project third_party/index-tts --frozen`, và viXTTS là submodule
`third_party/vixtts-TTS` ghim commit của tag 0.1.1 rồi `uv pip install -e`. Repo này không dùng submodule
(không commit), quy ước mục 3 chốt `envs/<env>/requirements.txt` + `scripts/build_envs.sh`. Cài editable thì
setuptools/Cython của Coqui ghi `temp_build/`, `*.egg-info`, file `.so` vào cây mã, còn IndexTTS lúc chạy ghi
cache FST vào `indextts/utils/tagger_cache/` cạnh mã nguồn, tức là ghi vào repo dùng chung.

## Quyết định

- Chép mã vào repo:
  - `third_party/index-tts`: bản sao từ clone chỉ đọc của nhóm, commit
    `d9e41aac89fd00b3d71497fddb287b7f24613712`. Mọi file giống hệt `git show HEAD:<file>` (đã so từng file).
    Bỏ `checkpoints/` (chỉ có `pinyin.vocab`, không code nào đọc), `assets/` (ảnh, video README, 15 MB),
    `indextts/utils/maskgct/models/codec/facodec/modules/JDC/bst.t7` (trọng số 20 MB, code tải
    `Plachta/JDCnet` khi cần, đường IndexTTS2 không dùng) và file sinh lúc chạy (tagger_cache, cuda/build).
  - `third_party/vixtts-TTS`: fork `thinhlpg/TTS` tag `0.1.1` = commit
    `ff217b3f27b294de194cc59c5119d1e08b06413c`. Giữ gói `TTS/`, `setup.py`, `setup.cfg`, `pyproject.toml`,
    `requirements*.txt`, `README.md`, `LICENSE.txt`, `MANIFEST.in`; bỏ `tests/` (34 MB), `docs/`, `notebooks/`,
    `recipes/`, `images/`, `.github/`, `dockerfiles/`, `scripts/` và `TTS/vocoder/pqmf_output.wav`.
  - Nguồn gốc và danh sách phần bỏ ghi ở `third_party/README.md`.
- Phụ thuộc:
  - indextts: `envs/indextts/upstream-lock.txt` xuất nguyên từ `third_party/index-tts/uv.lock`
    (`uv export --frozen --no-dev --no-emit-project`), `requirements.in` = upstream + jsonschema của dubcore.
    Giữ đúng các ghim của upstream (transformers 4.52.1, torch 2.8.0+cu128, numpy 2.2.6...).
  - xtts: `requirements.in` gồm `-r ../../third_party/vixtts-TTS/requirements.txt` cộng các ghim của ViDub.
- Cài gói vendored KHÔNG editable, `--no-deps`, từ bản sao tạm trong `$TMPDIR` (xtts thêm
  `--no-build-isolation` để phần mở rộng Cython dựng với numpy của venv). Script lưu băm cây mã ở
  `$DUB_VENVS_DIR/<env>/.dub-vendored-<gói>.sha256`, chỉ cài lại khi mã đổi.

## Hệ quả

- Sửa mã trong third_party (vá IndexTTS cho mức 2, mức 3) rồi chạy lại `scripts/build_envs.sh indextts`;
  không cần thao tác git submodule. Cache chạy (tagger_cache, kernel CUDA của BigVGAN) nằm trong venv.
- `indextts/infer_v2_5.py` đặt `os.environ['HF_HUB_CACHE'] = './checkpoints/hf_cache'` ngay khi import; model
  phụ ở d9e41aa đọc từ `<model_dir>/hf_cache` nên không ảnh hưởng, nhưng adapter không nên dựa vào
  HF_HUB_CACHE sau khi import module này.
- Muốn cập nhật upstream: chép bản mới vào third_party, cập nhật `third_party/README.md`, chạy
  `scripts/build_envs.sh --lock indextts` (hoặc `xtts`) rồi dựng lại.
