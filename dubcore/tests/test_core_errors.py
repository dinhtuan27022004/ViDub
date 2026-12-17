"""Ánh xạ lỗi adapter -> mã lỗi khâu và mã thoát (code khung interfaces.py, mục "Mã lỗi adapter")."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from dubcore.core import errors
from dubcore.core.interfaces import (
    ADAPTER_TO_STAGE,
    STAGE_EXIT_CODES,
    TASK_STAGE,
    AdapterBase,
    AdapterError,
    Stage,
    StageError,
    as_stage,
    free_cuda,
    is_oom,
    stage_error,
)


class OutOfMemoryError(RuntimeError):
    """Cùng tên lớp với torch.cuda.OutOfMemoryError."""


# ---- Các trường hợp "Đã chạy thử" của code khung ----


def test_oom_in_tts_is_gpu_out_of_memory_exit_10() -> None:
    error, code = stage_error("tts", OutOfMemoryError("CUDA out of memory. Tried to allocate 2.00 GiB"))
    assert error["code"] == "GPU_OUT_OF_MEMORY"
    assert error["details"]["adapter_code"] == "GPU_OUT_OF_MEMORY"
    assert code == 10


def test_ref_text_required_in_synthesize_is_tts_failed_15_keeping_adapter_code() -> None:
    error, code = stage_error(
        "synthesize", AdapterError("REF_TEXT_REQUIRED", "thiếu văn bản mẫu", speaker="SPK_2")
    )
    assert (error["code"], code) == ("TTS_FAILED", 15)
    assert error["details"] == {"speaker": "SPK_2", "adapter_code": "REF_TEXT_REQUIRED"}
    assert "thiếu văn bản mẫu" in error["message"]


def test_language_not_supported_depends_on_stage() -> None:
    assert stage_error("asr", AdapterError("LANGUAGE_NOT_SUPPORTED"))[0]["code"] == "LANGUAGE_NOT_SUPPORTED"
    assert stage_error("asr", AdapterError("LANGUAGE_NOT_SUPPORTED"))[1] == 13
    error, code = stage_error("tts", AdapterError("LANGUAGE_NOT_SUPPORTED"))
    assert (error["code"], code) == ("TTS_FAILED", 15)
    assert error["details"]["adapter_code"] == "LANGUAGE_NOT_SUPPORTED"
    assert stage_error("synthesize", AdapterError("NO_SPEECH_DETECTED"))[0]["code"] == "TTS_FAILED"
    assert stage_error("asr", AdapterError("NO_SPEECH_DETECTED"))[1] == 12


def test_unexpected_exception_outside_tts_is_stage_failed_exit_1() -> None:
    error, code = stage_error("separate", KeyError("vocals"))
    assert (error["code"], code) == ("STAGE_FAILED", 1)
    assert error["details"]["adapter_code"] == "KeyError"


def test_unexpected_exception_in_tts_is_tts_failed() -> None:
    error, code = stage_error("tts", KeyError("x"))
    assert (error["code"], code) == ("TTS_FAILED", 15)
    assert error["details"]["adapter_code"] == "KeyError"


def test_cuda_oom_message_is_detected_without_torch() -> None:
    exc = RuntimeError("CUDA failed: CUDA out of memory (CTranslate2)")
    assert is_oom(exc)
    assert stage_error("asr", exc)[1] == 10
    assert not is_oom(RuntimeError("size mismatch"))


@pytest.mark.parametrize(("adapter_code", "stage_code"), sorted(ADAPTER_TO_STAGE.items()))
def test_every_adapter_code_maps_to_stage_code_and_exit_code(adapter_code: str, stage_code: str) -> None:
    for stage in ("extract", "separate", "asr", "diarize", "translate", "mix"):
        error, code = stage_error(stage, AdapterError(adapter_code, "x"))
        assert error["code"] == stage_code
        assert code == STAGE_EXIT_CODES.get(stage_code, 1)
        assert error["details"]["adapter_code"] == adapter_code
    error, code = stage_error("tts", AdapterError(adapter_code, "x"))
    expected = {"LANGUAGE_NOT_SUPPORTED": "TTS_FAILED", "NO_SPEECH_DETECTED": "TTS_FAILED"}.get(
        stage_code, stage_code
    )
    assert error["code"] == expected
    assert code == STAGE_EXIT_CODES[expected]


def test_exit_codes_table_is_fixed() -> None:
    assert STAGE_EXIT_CODES == {
        "GPU_OUT_OF_MEMORY": 10,
        "MODEL_LOAD_FAILED": 11,
        "NO_SPEECH_DETECTED": 12,
        "LANGUAGE_NOT_SUPPORTED": 13,
        "FFMPEG_FAILED": 14,
        "TTS_FAILED": 15,
    }
    assert errors.EXIT_UNEXPECTED == 1
    assert errors.EXIT_USAGE == 2


def test_message_is_truncated_to_500_chars() -> None:
    error, _ = stage_error("mix", AdapterError("FFMPEG_FAILED", "x" * 2000))
    assert len(error["message"]) == 500


def test_unknown_adapter_code_outside_table() -> None:
    assert stage_error("translate", AdapterError("WEIRD_CODE"))[0]["code"] == "STAGE_FAILED"
    assert stage_error("tts", AdapterError("WEIRD_CODE"))[0]["code"] == "TTS_FAILED"


# ---- StageError (khâu đã phân loại) ----


def test_stage_error_keeps_canonical_code() -> None:
    error, code = stage_error(
        "translate",
        StageError(
            "ADDRESS_MATRIX_NOT_APPROVED", "ma trận chưa duyệt", {"version": 3, "approved_version": None}
        ),
    )
    assert error["code"] == "ADDRESS_MATRIX_NOT_APPROVED"
    assert code == 1
    assert error["details"] == {
        "version": 3,
        "approved_version": None,
        "adapter_code": "ADDRESS_MATRIX_NOT_APPROVED",
    }


def test_stage_error_with_adapter_code_and_exit_code() -> None:
    error, code = stage_error("extract", StageError("FFMPEG_FAILED", "ffmpeg lỗi", stderr_tail="..."))
    assert (error["code"], code) == ("FFMPEG_FAILED", 14)
    error, code = stage_error(
        "tts",
        StageError(
            "TTS_FAILED",
            "Nhân vật SPK_2 không có văn bản mẫu",
            {"adapter_code": "REF_TEXT_REQUIRED", "segment_id": "seg_00040"},
        ),
    )
    assert (error["code"], code) == ("TTS_FAILED", 15)
    assert error["details"] == {"segment_id": "seg_00040", "adapter_code": "REF_TEXT_REQUIRED"}
    assert stage_error("tts", StageError("NO_SPEECH_DETECTED"))[0]["code"] == "TTS_FAILED"
    assert isinstance(StageError("TTS_FAILED"), AdapterError)


# ---- wrap_load, AdapterBase ----


class _Loader(AdapterBase):
    name = "fake_loader"
    stage = Stage.TTS

    def __init__(self, exc: BaseException | None) -> None:
        self.exc = exc
        self.unloaded = 0
        self.loaded = False

    def load(self) -> None:
        def _real() -> None:
            if self.exc is not None:
                raise self.exc
            self.loaded = True

        self.wrap_load(_real)

    def unload(self) -> None:
        self.unloaded += 1


def test_wrap_load_turns_size_mismatch_into_model_load_failed() -> None:
    ad = _Loader(RuntimeError("Error(s) in loading state_dict: size mismatch for gpt.weight"))
    with pytest.raises(AdapterError) as ei:
        ad.load()
    assert ei.value.code == "MODEL_LOAD_FAILED"
    assert "size mismatch" in str(ei.value)
    assert ad.unloaded == 1
    assert stage_error("tts", ei.value)[1] == 11


def test_wrap_load_turns_import_error_into_model_load_failed() -> None:
    with pytest.raises(AdapterError) as ei:
        _Loader(ImportError("No module named 'f5_tts'")).load()
    assert ei.value.code == "MODEL_LOAD_FAILED"


def test_wrap_load_lets_oom_and_adapter_errors_through_unchanged() -> None:
    oom = OutOfMemoryError("CUDA out of memory")
    with pytest.raises(OutOfMemoryError) as ei:
        _Loader(oom).load()
    assert ei.value is oom
    with pytest.raises(AdapterError) as ei2:
        _Loader(AdapterError("REF_TEXT_REQUIRED")).load()
    assert ei2.value.code == "REF_TEXT_REQUIRED"


def test_adapter_base_context_manager_loads_and_unloads() -> None:
    ad = _Loader(None)
    with ad as entered:
        assert entered is ad
        assert ad.loaded
    assert ad.unloaded == 1
    free_cuda()  # không có torch thì chỉ gc.collect()


def test_as_stage_accepts_tasks_and_rejects_unknown() -> None:
    assert as_stage("synthesize") is Stage.TTS
    for task in ("retranslate", "shorten", "address_suggest"):
        assert as_stage(task) is Stage.TRANSLATE
    assert as_stage(Stage.MIX) is Stage.MIX
    assert as_stage("align") is Stage.ALIGN
    with pytest.raises(AdapterError) as ei:
        as_stage("preview")
    assert ei.value.code == "INVALID_ADAPTER_PARAMS"
    assert set(TASK_STAGE) == {"synthesize", "retranslate", "address_suggest", "shorten"}


# ---- error_from_exit (runner suy lỗi từ mã thoát) ----


def test_error_from_exit_uses_exit_code_table() -> None:
    assert errors.error_from_exit("translate", 10)["code"] == "GPU_OUT_OF_MEMORY"
    assert errors.error_from_exit("asr", 13)["code"] == "LANGUAGE_NOT_SUPPORTED"
    err = errors.error_from_exit("separate", 1)
    assert err["code"] == "STAGE_FAILED"
    assert err["details"] == {"adapter_code": "EXIT_1", "exit_code": 1}


def test_error_from_exit_for_signals() -> None:
    err = errors.error_from_exit("synthesize", -9)
    assert err["code"] == "TTS_FAILED"
    assert err["details"]["adapter_code"] == "SIGNAL_SIGKILL"
    assert errors.error_from_exit("preview", 139)["code"] == "TTS_FAILED"
    assert errors.error_from_exit("mix", -11)["details"]["adapter_code"] == "SIGNAL_SIGSEGV"


def test_make_error_and_exit_code_for() -> None:
    assert errors.make_error("TTS_FAILED", "x", segment_id="seg_00001") == {
        "code": "TTS_FAILED",
        "message": "x",
        "details": {"segment_id": "seg_00001"},
    }
    assert errors.exit_code_for("FFMPEG_FAILED") == 14
    assert errors.exit_code_for("ADDRESS_MATRIX_NOT_APPROVED") == 1


# ---- Mọi mã AdapterError trong mã nguồn đều có dòng trong ADAPTER_TO_STAGE (contract test chung) ----


def test_every_adapter_error_code_in_source_is_mapped() -> None:
    src = Path(__file__).resolve().parents[1] / "dubcore"
    pattern = re.compile(r"(?<!Stage)AdapterError\(\s*[\"']([A-Z0-9_]+)[\"']")
    found: dict[str, list[str]] = {}
    for path in src.rglob("*.py"):
        for code in pattern.findall(path.read_text(encoding="utf-8")):
            found.setdefault(code, []).append(str(path.relative_to(src)))
    assert found, "không tìm thấy AdapterError nào trong mã nguồn"
    unmapped = {code: files for code, files in found.items() if code not in ADAPTER_TO_STAGE}
    assert not unmapped, f"mã adapter chưa có trong ADAPTER_TO_STAGE: {unmapped}"
