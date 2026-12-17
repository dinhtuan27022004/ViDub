"""Giám khảo nghe lại giọng Việt của khâu tts (docs/adr/1014): ASR tiếng Việt chép lại câu vừa sinh.

Không phải adapter của registry (không có khâu riêng): dubcore.tts.verify.create_judge dựng theo tên trong
stages.tts.verify.judge. Module không import torch hay transformers ở mức module.
"""
