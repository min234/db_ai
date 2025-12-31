from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

from detector import detect
from anomaly_sink import append_jsonl


def main() -> None:
    if len(sys.argv) != 3:
        print("Usage: python main.py <slowlog_week_dir> <current_log_file>")
        sys.exit(2)

    week_dir = sys.argv[1]
    current_file = sys.argv[2]

    result = detect(week_dir, current_file)

    # 1️⃣ anomaly jsonl 저장
     
    cands = result.get("slow_candidates", [])
    print("slow_candidates_len:", len(cands))

    out_path = "data/anomalies/anomalies.jsonl"
    for a in cands:
        append_jsonl(out_path, a)

    

if __name__ == "__main__":
    main()
