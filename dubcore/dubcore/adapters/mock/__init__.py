"""Adapter giả của profile dev (CI, test, laptop không GPU): separate, asr, align, diarize, translate, tts.

Module: dubcore.adapters.mock.separate, .asr, .align, .diarize, .translate, .tts; mỗi module đăng ký
adapter tên "mock" của khâu tương ứng ở venv core. extract và mix vẫn dùng ffmpeg thật.
"""
