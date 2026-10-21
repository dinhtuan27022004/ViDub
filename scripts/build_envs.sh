#!/usr/bin/env bash
# Dựng venv của các adapter bằng uv tại $DUB_VENVS_DIR/<env> (máy dev: ./.venvs/<env>, Docker: /opt/venvs/<env>).
#
#   scripts/build_envs.sh [env...]            dựng (hoặc cập nhật) venv, mặc định mọi env ML bên dưới
#   scripts/build_envs.sh --check [env...]    chỉ chạy kiểm tra import và torch.cuda.is_available()
#   scripts/build_envs.sh --lock [env...]     sinh lại envs/<env>/requirements.txt từ requirements.in
#
# Mỗi env: uv venv --python <phiên bản> -> uv pip install -r envs/<env>/requirements.txt -> bước riêng của env
# (llama-cpp-python dựng từ mã nguồn cho gguf, gói vendored cho indextts và xtts) -> uv pip install -e dubcore
# -> kiểm tra import. Chạy lại nhiều lần cho cùng kết quả (idempotent): venv đúng phiên bản Python thì giữ,
# gói đã khớp khoá thì uv bỏ qua, bản dựng llama.cpp và gói vendored chỉ dựng lại khi dấu (stamp) đổi.
#
# Biến môi trường:
#   DUB_VENVS_DIR, UV_CACHE_DIR, UV_LINK_MODE ...  đặt bởi scripts/dev-env.sh (script tự source nếu thiếu)
#   DUB_GGUF_CUDA=auto|1|0     dựng llama-cpp-python bản CUDA (auto: khi nvcc hỗ trợ kiến trúc GPU cần dựng)
#   DUB_CUDA_ARCHS="120"       kiến trúc CUDA cho llama.cpp; mặc định đọc từ nvidia-smi (vd. 12.0 -> 120)
#   DUB_NVCC=/đường/dẫn/nvcc   chọn nvcc cụ thể (mặc định: $CUDACXX, /usr/local/cuda/bin/nvcc, nvcc trên PATH)
#   DUB_DUBCORE_REQUIRED=0     không báo lỗi khi dubcore/pyproject.toml chưa có (chỉ cảnh báo)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ -z "${DUB_VENVS_DIR:-}" || -z "${UV_CACHE_DIR:-}" ]]; then
  # shellcheck source=dev-env.sh
  source "$ROOT/scripts/dev-env.sh"
fi
export UV_LINK_MODE="${UV_LINK_MODE:-hardlink}"
export PYTHONNOUSERSITE=1

ALL_ENVS=(demucs speech llm gguf f5tts indextts xtts nemo moss bench)
TORCH_INDEX="https://download.pytorch.org/whl/cu128"
# Mọi khoá được sinh cho Linux x86_64 glibc >= 2.28 (bánh xe torch cu128 là manylinux_2_28).
LOCK_PLATFORM="x86_64-manylinux_2_28"
LLAMA_CPP_VERSION="0.3.36"
INDEX_ARGS=(--extra-index-url "$TORCH_INDEX" --index-strategy unsafe-best-match)

log() { printf '[build_envs] %s\n' "$*" >&2; }
die() { printf '[build_envs] LỖI: %s\n' "$*" >&2; exit 1; }

python_version_for() {
  # Python 3.11 cho mọi venv (quy ước mục 3); xtts cũng 3.11 vì setup.py của fork cho phép <3.12 (ADR 0405).
  # Env nào cần bản khác thì đặt file envs/<env>/python-version (một dòng, ví dụ 3.10).
  local f="$ROOT/envs/$1/python-version"
  if [[ -f "$f" ]]; then tr -d '[:space:]' <"$f"; else echo "3.11"; fi
}

usage() {
  sed -n '2,18p' "$0" | sed 's/^# \{0,1\}//'
}

venv_python() { echo "$DUB_VENVS_DIR/$1/bin/python"; }

ensure_venv() {
  local env="$1" ver venv py cur
  ver="$(python_version_for "$env")"
  venv="$DUB_VENVS_DIR/$env"
  py="$venv/bin/python"
  if [[ -x "$py" ]]; then
    cur="$("$py" -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")' 2>/dev/null || true)"
    if [[ "$cur" == "$ver" ]]; then
      log "$env: giữ venv có sẵn (Python $cur) tại $venv"
      return 0
    fi
    log "$env: venv đang là Python '${cur:-?}', cần $ver: tạo lại"
  fi
  uv venv --clear --managed-python --python "$ver" "$venv" >&2
}

install_locked() {
  local env="$1" py req
  py="$(venv_python "$env")"
  req="$ROOT/envs/$env/requirements.txt"
  [[ -f "$req" ]] || die "$env: thiếu $req (chạy scripts/build_envs.sh --lock $env)"
  log "$env: cài gói theo khoá $req"
  uv pip install --python "$py" "${INDEX_ARGS[@]}" -r "$req" >&2
}

tree_hash() {
  # Băm nội dung cây mã (bỏ .git, __pycache__) để biết gói vendored có đổi không.
  (cd "$1" && find . -type f ! -path './.git/*' ! -path '*/__pycache__/*' ! -name '*.pyc' -print0 \
    | LC_ALL=C sort -z | xargs -0 sha256sum | sha256sum | cut -c1-32)
}

install_vendored() {
  # Cài gói từ third_party/ dạng không editable, từ bản sao tạm: không ghi file dựng (build/, *.egg-info,
  # *.so của Cython) hay cache lúc chạy (tagger_cache của IndexTTS) vào cây mã của repo (ADR 0400).
  local env="$1" name="$2" import_name="$3" src="$4"
  shift 4
  local py stamp want have tmp
  py="$(venv_python "$env")"
  stamp="$DUB_VENVS_DIR/$env/.dub-vendored-$name.sha256"
  want="$(tree_hash "$src")"
  have="$(cat "$stamp" 2>/dev/null || true)"
  if [[ "$want" == "$have" ]] \
      && "$py" -I -c "import importlib.util, sys; sys.exit(importlib.util.find_spec('$import_name') is None)" \
      2>/dev/null; then
    log "$env: $name (vendored) đã cài đúng bản $want"
    return 0
  fi
  tmp="$(mktemp -d "${TMPDIR:-/tmp}/dub-vendored-$name-XXXXXX")"
  cp -a "$src/." "$tmp/"
  log "$env: cài $name từ $src (bản sao tạm $tmp)"
  if ! uv pip install --python "$py" --no-deps --reinstall-package "$name" "$@" "$tmp" >&2; then
    rm -rf "$tmp"
    die "$env: cài $name thất bại"
  fi
  rm -rf "$tmp"
  echo "$want" > "$stamp"
}

detect_nvcc() {
  local c
  for c in "${DUB_NVCC:-}" "${CUDACXX:-}" /usr/local/cuda/bin/nvcc "$(command -v nvcc 2>/dev/null || true)"; do
    if [[ -n "$c" && -x "$c" ]]; then echo "$c"; return 0; fi
  done
  return 1
}

detect_cuda_archs() {
  if [[ -n "${DUB_CUDA_ARCHS:-}" ]]; then echo "$DUB_CUDA_ARCHS"; return 0; fi
  command -v nvidia-smi >/dev/null 2>&1 || return 1
  nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null | head -n1 | tr -d ' .\r' | grep -E '^[0-9]+$'
}

nvcc_supports_archs() {
  local nvcc="$1" archs="$2" a list
  list="$("$nvcc" --list-gpu-arch 2>/dev/null || true)"
  for a in ${archs//;/ }; do
    grep -qx "compute_${a%-*}" <<<"$list" || return 1
  done
}

install_llama_cpp() {
  # llama-cpp-python chỉ có sdist trên PyPI: dựng từ mã nguồn. CUDA khi có nvcc hỗ trợ kiến trúc GPU,
  # ngược lại bản CPU (ADR 0403). Dấu ghi phiên bản và cờ dựng để không dựng lại khi không đổi.
  local env="$1" py mode archs nvcc="" cmake_args stamp want have
  py="$(venv_python "$env")"
  mode="${DUB_GGUF_CUDA:-auto}"
  archs="$(detect_cuda_archs || true)"
  if [[ "$mode" != "0" ]]; then
    nvcc="$(detect_nvcc || true)"
    if [[ -z "$nvcc" || -z "$archs" ]] || ! nvcc_supports_archs "$nvcc" "$archs"; then
      if [[ "$mode" == "1" ]]; then
        die "gguf: DUB_GGUF_CUDA=1 nhưng không có nvcc hỗ trợ kiến trúc '${archs:-?}' (nvcc: ${nvcc:-không có})"
      fi
      log "gguf: không có nvcc hỗ trợ kiến trúc '${archs:-?}' (nvcc: ${nvcc:-không có}): dựng bản CPU"
      nvcc=""
    fi
  fi
  if [[ -n "$nvcc" ]]; then
    cmake_args="-DGGML_CUDA=on -DCMAKE_CUDA_ARCHITECTURES=${archs} -DCMAKE_CUDA_COMPILER=${nvcc}"
  else
    cmake_args="-DGGML_CUDA=off"
  fi
  stamp="$DUB_VENVS_DIR/$env/.dub-llama-cpp.stamp"
  want="llama-cpp-python==${LLAMA_CPP_VERSION} ${cmake_args}"
  have="$(cat "$stamp" 2>/dev/null || true)"
  if [[ "$want" == "$have" ]] && "$py" -I -c "import llama_cpp" 2>/dev/null; then
    log "gguf: llama-cpp-python đã dựng đúng ($want)"
    return 0
  fi
  log "gguf: dựng llama-cpp-python ${LLAMA_CPP_VERSION} với CMAKE_ARGS='${cmake_args}' (mất 5-20 phút)"
  CMAKE_ARGS="$cmake_args" CMAKE_BUILD_PARALLEL_LEVEL="${CMAKE_BUILD_PARALLEL_LEVEL:-$(nproc)}" \
    uv pip install --python "$py" --no-cache --reinstall-package llama-cpp-python \
    "llama-cpp-python==${LLAMA_CPP_VERSION}" >&2
  echo "$want" > "$stamp"
}

install_dubcore() {
  local env="$1" py
  py="$(venv_python "$env")"
  if [[ ! -f "$ROOT/dubcore/pyproject.toml" ]]; then
    if [[ "${DUB_DUBCORE_REQUIRED:-1}" == "0" ]]; then
      log "$env: CẢNH BÁO dubcore/pyproject.toml chưa có, bỏ qua bước cài dubcore"
      return 0
    fi
    die "$env: thiếu dubcore/pyproject.toml (đặt DUB_DUBCORE_REQUIRED=0 để bỏ qua tạm)"
  fi
  log "$env: cài dubcore dạng editable"
  uv pip install --python "$py" "${INDEX_ARGS[@]}" -e "$ROOT/dubcore" >&2
}

install_env_specific() {
  local env="$1"
  case "$env" in
    gguf) install_llama_cpp "$env" ;;
    # Mã model RoFormer (MSST) cho adapter separate.roformer (docs/adr/0708).
    demucs) install_vendored "$env" msst-roformer msst_roformer "$ROOT/third_party/msst-roformer" ;;
    indextts) install_vendored "$env" indextts indextts "$ROOT/third_party/index-tts" ;;
    # Cython monotonic_align dựng với numpy của venv (không isolation) để khớp ABI lúc chạy.
    xtts) install_vendored "$env" TTS TTS "$ROOT/third_party/vixtts-TTS" --no-build-isolation ;;
    core)
      if [[ -f "$ROOT/server/pyproject.toml" ]]; then
        log "core: cài server (dub-server) dạng editable"
        uv pip install --python "$(venv_python core)" "${INDEX_ARGS[@]}" -e "$ROOT/server" >&2
      fi
      ;;
  esac
}

check_env() {
  # In một dòng JSON: phiên bản các gói chính, torch.cuda.is_available() và tên GPU; lỗi import thì mã 1.
  local env="$1" py
  py="$(venv_python "$env")"
  [[ -x "$py" ]] || { log "$env: chưa có venv"; return 1; }
  # -I: không đưa thư mục hiện tại vào sys.path (tránh nhận nhầm thư mục dubcore/ của repo là gói).
  (cd "$DUB_VENVS_DIR" && "$py" -I - "$env") <<'PYEOF'
from __future__ import annotations

import importlib
import json
import os
import sys
import warnings

warnings.filterwarnings("ignore")
env = sys.argv[1]
# Mỗi env: các module phải import được (kể cả đường nạp model của adapter) và gói cần in phiên bản.
CHECKS: dict[str, tuple[list[str], list[str]]] = {
    "core": (["dubcore"], []),
    "demucs": (["torch", "torchaudio", "demucs", "demucs.separate", "demucs.api", "demucs.pretrained",
                "msst_roformer"],
               ["torch", "torchaudio", "demucs", "msst-roformer", "rotary-embedding-torch", "librosa"]),
    "speech": (["torch", "torchaudio", "torchcodec", "ctranslate2", "faster_whisper", "whisperx",
                "whisperx.alignment", "pyannote.audio", "transformers"],
               ["torch", "torchaudio", "torchcodec", "ctranslate2", "faster-whisper", "whisperx",
                "pyannote.audio", "transformers", "huggingface-hub"]),
    "llm": (["torch", "transformers", "accelerate", "bitsandbytes", "sentencepiece"],
            ["torch", "transformers", "accelerate", "bitsandbytes", "sentencepiece"]),
    "gguf": (["llama_cpp"], ["llama-cpp-python"]),
    "f5tts": (["torch", "torchaudio", "torchcodec", "f5_tts", "f5_tts.infer.utils_infer", "vocos"],
              ["torch", "torchaudio", "torchcodec", "f5-tts", "transformers"]),
    "indextts": (["torch", "torchaudio", "indextts", "indextts.infer_v2", "indextts.infer_v2_5"],
                 ["torch", "torchaudio", "indextts", "transformers"]),
    "xtts": (["torch", "torchaudio", "TTS", "TTS.tts.models.xtts", "TTS.tts.configs.xtts_config", "vinorm"],
             ["torch", "torchaudio", "TTS", "transformers", "vinorm", "numpy"]),
    # NeMo nhánh main ghim commit (docs/adr/1002): đường nạp SortformerEncLabelModel của diarize.nemotron3.
    "nemo": (["torch", "torchaudio", "nemo.collections.asr.models"],
             ["torch", "torchaudio", "nemo-toolkit", "lightning", "lhotse", "transformers"]),
    # MOSS-Transcribe-Diarize ghim commit GitHub (docs/adr/1005): tiện ích sinh và đọc kết quả của diarize.moss.
    "moss": (["torch", "torchaudio", "transformers", "moss_transcribe_diarize.inference_utils"],
             ["torch", "torchaudio", "moss-transcribe-diarize", "transformers", "accelerate"]),
    "bench": (["torch", "torchaudio", "comet", "jiwer", "sacrebleu", "pyannote.metrics.diarization",
               "torchmetrics.audio", "speechbrain.inference.speaker", "transformers", "pyloudnorm",
               "whisper.normalizers", "opencc", "scipy.stats"],
              ["torch", "torchaudio", "unbabel-comet", "jiwer", "sacrebleu", "pyannote.metrics",
               "torchmetrics", "speechbrain", "transformers", "pyloudnorm", "openai-whisper", "opencc"]),
}
modules, dists = CHECKS.get(env, ([], []))
# DUB_DUBCORE_REQUIRED=0: chưa đòi dubcore (khi dubcore/pyproject.toml chưa có).
if env != "core" and os.environ.get("DUB_DUBCORE_REQUIRED", "1") != "0":
    modules = modules + ["dubcore"]
out: dict[str, object] = {"env": env, "python": sys.version.split()[0]}
errors: dict[str, str] = {}
for name in modules:
    try:
        mod = importlib.import_module(name)
        # dubcore phải là gói thật (có __init__.py); vài gói khác (f5_tts) vốn là namespace package.
        if name == "dubcore" and getattr(mod, "__file__", None) is None:
            raise ImportError("dubcore chỉ là namespace package, gói chưa được cài")
    except Exception as exc:  # noqa: BLE001 - báo nguyên nhân cho người dựng venv
        errors[name] = f"{type(exc).__name__}: {exc}"[:300]
from importlib import metadata

versions: dict[str, str] = {}
for dist in dists:
    try:
        versions[dist] = metadata.version(dist)
    except metadata.PackageNotFoundError:
        versions[dist] = "MISSING"
out["versions"] = versions
try:
    import torch

    out["cuda_available"] = bool(torch.cuda.is_available())
    out["torch_cuda"] = torch.version.cuda
    if out["cuda_available"]:
        out["device"] = torch.cuda.get_device_name(0)
        out["capability"] = ".".join(map(str, torch.cuda.get_device_capability(0)))
        out["arch_list"] = torch.cuda.get_arch_list()
except ImportError:
    out["cuda_available"] = None
if env == "gguf":
    try:
        import llama_cpp

        out["llama_gpu_offload"] = bool(llama_cpp.llama_supports_gpu_offload())
    except Exception as exc:  # noqa: BLE001
        errors["llama_cpp.gpu"] = repr(exc)[:300]
if env == "speech":
    try:
        import ctranslate2

        out["ctranslate2_cuda_devices"] = ctranslate2.get_cuda_device_count()
    except Exception as exc:  # noqa: BLE001
        errors["ctranslate2.cuda"] = repr(exc)[:300]
if errors:
    out["errors"] = errors
print(json.dumps(out, ensure_ascii=False))
sys.exit(1 if errors else 0)
PYEOF
}

lock_env() {
  local env="$1" ver in out
  ver="$(python_version_for "$env")"
  in="envs/$env/requirements.in"
  out="envs/$env/requirements.txt"
  [[ -f "$ROOT/$in" ]] || die "$env: thiếu $in"
  if [[ "$env" == "indextts" ]]; then
    # Khoá của IndexTTS lấy nguyên từ uv.lock của repo upstream (commit d9e41aa), chỉ thêm phụ thuộc lõi dubcore.
    log "indextts: xuất uv.lock của third_party/index-tts ra envs/indextts/upstream-lock.txt"
    {
      echo "# Sinh tự động từ third_party/index-tts/uv.lock (IndexTTS commit d9e41aa) bằng:"
      echo "#   scripts/build_envs.sh --lock indextts"
      echo "# Không sửa tay: muốn đổi phiên bản thì sửa uv.lock của upstream rồi sinh lại."
      (cd "$ROOT" && uv export --project third_party/index-tts --frozen --no-dev --no-hashes \
        --no-emit-project --no-header --format requirements-txt)
    } > "$ROOT/envs/indextts/upstream-lock.txt"
  fi
  log "$env: uv pip compile $in -> $out (Python $ver, $LOCK_PLATFORM)"
  (cd "$ROOT" && uv pip compile "$in" -o "$out" --python-version "$ver" --python-platform "$LOCK_PLATFORM" \
    "${INDEX_ARGS[@]}" --emit-index-url --custom-compile-command "scripts/build_envs.sh --lock $env" >&2)
}

build_env() {
  local env="$1"
  [[ -d "$ROOT/envs/$env" ]] || die "không có envs/$env"
  log "===== $env ====="
  ensure_venv "$env"
  install_locked "$env"
  install_env_specific "$env"
  install_dubcore "$env"
  check_env "$env"
}

main() {
  local mode="build" envs=() env rc=0
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --check) mode="check" ;;
      --lock) mode="lock" ;;
      -h|--help) usage; exit 0 ;;
      -*) die "tuỳ chọn lạ: $1" ;;
      *) envs+=("$1") ;;
    esac
    shift
  done
  [[ ${#envs[@]} -gt 0 ]] || envs=("${ALL_ENVS[@]}")
  command -v uv >/dev/null 2>&1 || die "chưa cài uv (https://docs.astral.sh/uv/)"
  mkdir -p "$DUB_VENVS_DIR"
  local failed=()
  for env in "${envs[@]}"; do
    # Mỗi env chạy trong subshell riêng có set -e, để một env lỗi không chặn các env sau.
    set +e
    case "$mode" in
      lock) (set -e; lock_env "$env") ;;
      check) (set -e; check_env "$env") ;;
      build) (set -e; build_env "$env") ;;
    esac
    rc=$?
    set -e
    if [[ $rc -ne 0 ]]; then failed+=("$env"); log "$env: THẤT BẠI (mã $rc)"; fi
  done
  if [[ ${#failed[@]} -gt 0 ]]; then
    log "các env lỗi: ${failed[*]}"
    exit 1
  fi
  log "xong: ${envs[*]}"
}

main "$@"
