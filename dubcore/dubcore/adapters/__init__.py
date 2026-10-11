"""Adapter của từng khâu: mỗi module bọc một model và tự đăng ký bằng @register(khâu, tên, venv=...).

Module adapter KHÔNG import thư viện nặng (torch, transformers, ...) ở mức module: chỉ import trong load()
hoặc hàm xử lý, để venv core đọc được capabilities. Danh sách "khâu.tên" -> module ở
dubcore.core.registry.MANIFEST.
"""
