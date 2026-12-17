"""python -m dubcore.run <khâu>|retranslate|shorten|address_suggest|synthesize|preview|selfcheck ...

Chuyển sang dubcore.core.run.main (xem docstring ở đó cho tham số, kênh tiến độ và mã thoát).
"""

from __future__ import annotations

from dubcore.core.run import main

if __name__ == "__main__":
    raise SystemExit(main())
