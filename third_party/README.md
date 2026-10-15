# third_party: mã nguồn bên ngoài được chép vào repo

Hai thư viện TTS cần đúng một commit và có thể cần vá nhỏ (ép dừng mức 2, embedding thời lượng mức 3 của
indextts25_vi), nên được chép nguyên mã vào đây thay cho git submodule (docs/adr/0400). Phần model RoFormer của
MSST (adapter separate.roformer) cũng chép vào đây vì MSST không phát hành gói PyPI có đúng mã đó (docs/adr/0708). Không sửa tay mà không
cập nhật bảng dưới. `scripts/build_envs.sh` cài hai gói này KHÔNG editable, từ bản sao tạm, nên sửa mã xong
phải chạy lại `scripts/build_envs.sh indextts` (hoặc `xtts`); script nhận ra mã đổi qua băm cây thư mục.

| Thư mục | Nguồn | Commit | Giấy phép | Venv |
|---|---|---|---|---|
| `index-tts/` | https://github.com/index-tts/index-tts (chép từ clone của nhóm `/data_hdd/Vidub/do-an-long-tieng-indextts/third_party/index-tts`) | `d9e41aac89fd00b3d71497fddb287b7f24613712` (30/09/2026, "fix: 末尾加淡出…") | mã: bilibili IndexTTS (LICENSE, LICENSE_ZH.txt, DISCLAIMER); model: bilibili Model Use License | indextts |
| `msst-roformer/` | https://github.com/ZFTurbo/Music-Source-Separation-Training: chỉ `models/bs_roformer/{attend,bs_roformer,mel_band_roformer}.py` và `LICENSE`, đặt vào gói `msst_roformer` (thêm `__init__.py`, `pyproject.toml`) | `84b1eac0887756b4f1a9d7a1ff49105939749ed2` (26/09/2026) | MIT (LICENSE); trọng số ghi ở models.lock.yaml | demucs |
| `vixtts-TTS/` | https://github.com/thinhlpg/TTS (fork Coqui TTS 0.22.0 thêm tiếng Việt cho viXTTS) | tag `0.1.1` = `ff217b3f27b294de194cc59c5119d1e08b06413c` | MPL-2.0 (LICENSE.txt); model viXTTS: Coqui Public Model License | xtts |

## Phần không chép

- `index-tts/`: `checkpoints/` (chỉ có `pinyin.vocab`, không code nào đọc), `assets/` (ảnh và video của
  README, 15 MB), `indextts/utils/maskgct/models/codec/facodec/modules/JDC/bst.t7` (trọng số 20 MB; code tải
  `Plachta/JDCnet` khi cần, IndexTTS2 không dùng), và file sinh lúc chạy (`indextts/utils/tagger_cache/`,
  `indextts/s2mel/modules/bigvgan/alias_free_activation/cuda/build/`, `__pycache__`). Mọi file còn lại giống
  hệt `git show d9e41aa:<file>`.
- `vixtts-TTS/`: `tests/` (34 MB), `docs/`, `notebooks/`, `recipes/`, `images/`, `.github/`, `dockerfiles/`,
  `scripts/`, `Dockerfile`, `Makefile`, `run_bash_tests.sh`, `CODE_OF_CONDUCT.md`, `CONTRIBUTING.md`,
  `CODE_OWNERS.rst`, file cấu hình lint và `TTS/vocoder/pqmf_output.wav`. `setup.py` vẫn đọc đủ
  `requirements*.txt`, `README.md`, `TTS/VERSION`.

- `msst-roformer/`: mọi thứ ngoài ba file model trên. Sửa duy nhất: dòng `from models.bs_roformer.attend import
  Attend` thành `from .attend import Attend` trong `bs_roformer.py` và `mel_band_roformer.py` (có chú thích
  "ViDub" ở cuối dòng).

## Cập nhật lên commit khác

1. Chép bản mới (bỏ đúng các phần trên), sửa bảng.
2. `scripts/build_envs.sh --lock indextts` (xuất lại `envs/indextts/upstream-lock.txt` từ `uv.lock` của upstream)
   hoặc `--lock xtts`.
3. `scripts/build_envs.sh indextts` rồi chạy smoke test trong docs/dev/envs.md.
