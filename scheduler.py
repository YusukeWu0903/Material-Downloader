import time
import subprocess
import sys
import os

def run_scheduler():
    interval_minutes = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    target = sys.argv[2] if len(sys.argv) > 2 else "sfx"
    limit = sys.argv[3] if len(sys.argv) > 3 else "24"
    max_duration = sys.argv[4] if len(sys.argv) > 4 else "0"
    
    interval_seconds = interval_minutes * 60
    # 動態抓取路徑並指向 Envato_Library
    current_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.join(current_dir, "Envato_Library")
    log_path = os.path.join(base_dir, "scheduler.log")
    state_path = os.path.join(base_dir, "scheduler_state.txt") # 🆕 狀態溝通檔
    
    while True:
        # 1. 爬蟲執行前，將狀態標記為 RUNNING
        with open(state_path, "w", encoding="utf-8") as f:
            f.write("RUNNING")

        with open(log_path, "a", encoding="utf-8") as log_file:
            log_file.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] ⏰ 排程器觸發自動抓取任務 ({target})...\n")
        
        my_env = os.environ.copy()
        my_env["PYTHONIOENCODING"] = "utf-8"
        subprocess.run(
            [
                sys.executable, "worker.py", 
                "--target", target, 
                "--limit", limit,
                "--max-duration", max_duration
            ],
            env=my_env,
            stdout=open(log_path, "a", encoding="utf-8"),
            stderr=subprocess.STDOUT
        )
        
        # 2. 爬蟲結束後，計算下次啟動的絕對時間戳記，並寫入狀態檔
        next_run_time = time.time() + interval_seconds
        with open(state_path, "w", encoding="utf-8") as f:
            f.write(str(next_run_time))
        
        # 3. 乖乖睡覺等待下一次
        time.sleep(interval_seconds)

if __name__ == "__main__":
    run_scheduler()