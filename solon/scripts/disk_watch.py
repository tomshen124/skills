#!/usr/bin/env python3
"""
Disk usage monitor for OpenClaw.
Checks mount points and reports when usage >= threshold.
Outputs JSON for cron agent to decide whether to notify.

Usage:
  python3 disk_watch.py --mount / --threshold 80 --top-n 5
"""

import argparse
import json
import subprocess
import os
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")


def sh(cmd: list[str]) -> tuple[int, str]:
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return p.returncode, p.stdout


def get_disk_usage(mount: str) -> dict:
    """Get disk usage for a mount point."""
    rc, out = sh(["df", "-h", mount])
    if rc != 0:
        return {"error": f"df failed: {out}"}
    
    lines = out.strip().split("\n")
    if len(lines) < 2:
        return {"error": "unexpected df output"}
    
    # Parse header and data
    header = lines[0].split()
    data = lines[1].split()
    
    # Find percentage column
    pct_idx = -1
    for i, h in enumerate(header):
        if "Use%" in h or "Use%" in h:
            pct_idx = i
            break
    
    if pct_idx == -1:
        pct_idx = 4  # default position
    
    pct_str = data[pct_idx].replace("%", "")
    try:
        pct = int(pct_str)
    except ValueError:
        return {"error": f"cannot parse percentage: {pct_str}"}
    
    return {
        "mount": mount,
        "filesystem": data[0],
        "size": data[1],
        "used": data[2],
        "avail": data[3],
        "use_pct": pct,
    }


def get_top_dirs(base: str, n: int = 5) -> list[dict]:
    """Get top N directories by size under base."""
    if not os.path.exists(base):
        return []
    
    rc, out = sh(["du", "-sh", f"{base}/*"])
    if rc != 0:
        return []
    
    dirs = []
    for line in out.strip().split("\n"):
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) >= 2:
            size = parts[0].strip()
            path = parts[1].strip()
            dirs.append({"path": os.path.basename(path), "size": size, "full_path": path})
    
    # Sort by size (parse human-readable sizes)
    def parse_size(s: str) -> int:
        s = s.upper().strip()
        multipliers = {"K": 1024, "M": 1024**2, "G": 1024**3, "T": 1024**4}
        for suffix, mult in multipliers.items():
            if s.endswith(suffix):
                try:
                    return int(float(s[:-1]) * mult)
                except ValueError:
                    return 0
        try:
            return int(s)
        except ValueError:
            return 0
    
    dirs.sort(key=lambda x: parse_size(x["size"]), reverse=True)
    return dirs[:n]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mount", default="/", help="Mount point to check")
    ap.add_argument("--threshold", type=int, default=80, help="Alert threshold (%)")
    ap.add_argument("--top-n", type=int, default=5, help="Number of top dirs to show")
    ap.add_argument("--check-paths", action="append", default=[
        "./agents",
        "./workspace",
        "./workspace-alt",
    ], help="Additional paths to check for top usage")
    args = ap.parse_args()
    
    now = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    
    # Check disk usage
    usage = get_disk_usage(args.mount)
    if "error" in usage:
        result = {
            "action": "notify",
            "level": "error",
            "time": now,
            "message": f"⚠️ Disk Watch 错误：{usage['error']}",
        }
        print(json.dumps(result, ensure_ascii=False))
        return 0
    
    use_pct = usage["use_pct"]
    
    # Collect top directories
    all_top = []
    for path in args.check_paths:
        top = get_top_dirs(path, args.top_n)
        all_top.extend(top)
    
    # Sort and dedupe
    all_top.sort(key=lambda x: x["path"])
    seen = set()
    unique_top = []
    for d in all_top:
        if d["path"] not in seen:
            seen.add(d["path"])
            unique_top.append(d)
    unique_top = unique_top[:args.top_n]
    
    # Decide action
    if use_pct >= args.threshold:
        # Build message
        lines = [
            f"🔴 磁盘告警：{args.mount} 使用率 {use_pct}% (阈值 {args.threshold}%)",
            f"  总计：{usage['size']} | 已用：{usage['used']} | 可用：{usage['avail']}",
            "",
            "📁 Top 占用目录:",
        ]
        for d in unique_top:
            lines.append(f"  - {d['path']}: {d['size']}")
        
        result = {
            "action": "notify",
            "level": "warning",
            "time": now,
            "mount": args.mount,
            "use_pct": use_pct,
            "threshold": args.threshold,
            "usage": usage,
            "top_dirs": unique_top,
            "message": "\n".join(lines),
        }
    else:
        result = {
            "action": "silent",
            "level": "ok",
            "time": now,
            "mount": args.mount,
            "use_pct": use_pct,
            "threshold": args.threshold,
            "reason": f"使用率 {use_pct}% < 阈值 {args.threshold}%",
        }
    
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
