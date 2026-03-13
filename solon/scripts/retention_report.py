#!/usr/bin/env python3
"""
Retention Report - check 15-day retention policy compliance.

Reports on:
- Session JSONL age (should be <= 15 days for active retention)
- Daily logs age
- Artifacts age
- .learnings age

Does NOT delete anything - just reports for manual review.
Outputs JSON for cron agent to decide whether to notify.

Usage:
  python3 retention_report.py --base . --retention-days 15
"""

import argparse
import json
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Shanghai")


def get_file_age_days(path: str) -> int | None:
    """Get file age in days."""
    if not os.path.exists(path):
        return None
    try:
        mtime = os.path.getmtime(path)
        age = datetime.now(TZ) - datetime.fromtimestamp(mtime, TZ)
        return age.days
    except Exception:
        return None


def scan_directory_age(path: str, pattern: str = "") -> dict:
    """Scan directory for oldest/newest files."""
    if not os.path.exists(path):
        return {"path": path, "exists": False, "error": "directory not found"}
    
    files = []
    try:
        for root, dirs, filenames in os.walk(path):
            # Skip hidden directories
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            
            for f in filenames:
                if pattern and pattern not in f:
                    continue
                full_path = os.path.join(root, f)
                try:
                    mtime = os.path.getmtime(full_path)
                    age_days = (datetime.now(TZ) - datetime.fromtimestamp(mtime, TZ)).days
                    files.append({
                        "path": full_path.replace(path, ""),
                        "age_days": age_days,
                        "mtime": datetime.fromtimestamp(mtime, TZ).strftime("%Y-%m-%d"),
                    })
                except Exception:
                    pass
    except Exception as e:
        return {"path": path, "exists": True, "error": str(e)}
    
    if not files:
        return {"path": path, "exists": True, "file_count": 0}
    
    files.sort(key=lambda x: x["age_days"], reverse=True)
    
    return {
        "path": path,
        "exists": True,
        "file_count": len(files),
        "oldest": files[0] if files else None,
        "newest": files[-1] if files else None,
        "over_15_days": sum(1 for f in files if f["age_days"] > 15),
        "over_30_days": sum(1 for f in files if f["age_days"] > 30),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=".")
    ap.add_argument("--retention-days", type=int, default=15)
    ap.add_argument("--notify-threshold", type=int, default=30, help="Notify if any files older than this")
    args = ap.parse_args()
    
    now = datetime.now(TZ).strftime("%Y-%m-%d %H:%M")
    
    # Directories to check
    dirs_to_check = [
        ("sessions", f"{args.base}/agents"),
        ("workspace-tg-main", f"{args.base}/workspace-tg-main"),
        ("workspace", f"{args.base}/workspace"),
        ("artifacts", f"{args.base}/workspace-tg-main/artifacts"),
        ("memory", f"{args.base}/workspace-tg-main/memory"),
        ("learnings", f"{args.base}/workspace-tg-main/.learnings"),
    ]
    
    report = {
        "time": now,
        "retention_days": args.retention_days,
        "notify_threshold": args.notify_threshold,
        "directories": {},
    }
    
    any_over_threshold = False
    total_over_15 = 0
    total_over_30 = 0
    
    for name, path in dirs_to_check:
        result = scan_directory_age(path)
        report["directories"][name] = result
        
        if result.get("over_15_days", 0) > 0:
            total_over_15 += result["over_15_days"]
        if result.get("over_30_days", 0) > 0:
            total_over_30 += result["over_30_days"]
            any_over_threshold = True
    
    # Decide action
    if any_over_threshold:
        # Build message
        lines = [
            f"📅 保留策略报告 (>{args.retention_days}天)",
            f"  检查时间：{now}",
            "",
            f"⚠️ 发现 {total_over_15} 个文件超过 {args.retention_days} 天",
            f"⚠️ 发现 {total_over_30} 个文件超过 30 天",
            "",
            "📁 详情:",
        ]
        
        for name, result in report["directories"].items():
            if result.get("over_15_days", 0) > 0:
                oldest = result.get("oldest", {})
                lines.append(f"  - {name}: {result['over_15_days']} 个文件 >15 天 (最旧：{oldest.get('age_days', '?')}天)")
        
        lines.append("")
        lines.append("💡 建议：手动审查是否需要归档或清理")
        
        result = {
            "action": "notify",
            "level": "info",
            "time": now,
            "retention_days": args.retention_days,
            "total_over_15": total_over_15,
            "total_over_30": total_over_30,
            "message": "\n".join(lines),
            "report": report,
        }
    else:
        result = {
            "action": "silent",
            "level": "ok",
            "time": now,
            "reason": f"所有文件都在 {args.retention_days} 天保留窗口内",
            "report": report,
        }
    
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
