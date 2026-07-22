import os
import shutil
import sqlite3
import glob
import json

# ==========================================
# 1. 系統路徑設定
# ==========================================
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.join(CURRENT_DIR, "Envato_Library")
DB_PATH = os.path.join(BASE_DIR, "music_library.db")
AUDIO_DIR = os.path.join(BASE_DIR, "Audio")
LOGS_DIR = os.path.join(BASE_DIR, "Logs") # 🆕 加入未來的日誌目錄
PROGRESS_FILE = os.path.join(BASE_DIR, "progress.json")
LOCK_FILE = os.path.join(BASE_DIR, "worker.lock")

# 確保基礎目錄存在
for d in [AUDIO_DIR, LOGS_DIR]:
    os.makedirs(d, exist_ok=True)

# ==========================================
# 2. 各項清理功能模組
# ==========================================
def soft_reset():
    """輕度重置：只解除卡死狀態，不動任何資料"""
    print("\n🛠️ [輕度重置] 正在解除系統卡死狀態...")
    if os.path.exists(LOCK_FILE):
        os.remove(LOCK_FILE)
        print("   ✅ 已破壞系統鎖定檔 (worker.lock)")
    
    with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
        json.dump({"current": 0, "total": 0, "status": "idle"}, f)
    print("   ✅ 已重置前端進度檔為閒置狀態 (progress.json)")

def clean_orphans():
    """深度清理：以資料庫為中心，主動普查實體檔案是否存在，徹底清除所有幽靈紀錄與殘缺檔案"""
    print("\n🧹 [深度清理] 正在全面普查資料庫與硬碟檔案的一致性...")
    if not os.path.exists(DB_PATH):
        print("   ❌ 找不到資料庫檔案，跳過清理。")
        return
        
    conn = sqlite3.connect(DB_PATH, timeout=15.0)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute('PRAGMA journal_mode=DELETE;')
    
    # 抓出資料庫裡所有的音樂/音效紀錄
    cursor.execute("SELECT id, file_path FROM music")
    rows = cursor.fetchall()
    
    deleted_count = 0
    
    for row in rows:
        item_id = row['id']
        file_path = row['file_path']
        
        # 1. 檢查記錄中的預覽檔實體是否存在
        has_preview = file_path and os.path.exists(file_path)
        
        # 2. 檢查硬碟中有沒有任何開頭是這個 item_id 的 zip 檔
        matching_zips = glob.glob(os.path.join(AUDIO_DIR, f"{item_id}*.zip"))
        has_zip = len(matching_zips) > 0
        
        # 狀況 A：試聽檔跟 ZIP 檔「兩者都不存在」，這就是幽靈資料！
        if not has_preview and not has_zip:
            cursor.execute("DELETE FROM music WHERE id = ?", (item_id,))
            deleted_count += 1
            print(f"   🗑️ 發現幽靈資料庫紀錄 (ID: {item_id} - {item_id}.zip)，已從資料庫強制清除。")
            
        # 狀況 B：有預覽檔但沒 ZIP，半殘品，直接兩邊都清掉
        elif has_preview and not has_zip:
            try:
                os.remove(file_path)
            except: pass
            cursor.execute("DELETE FROM music WHERE id = ?", (item_id,))
            deleted_count += 1
            print(f"   🗑️ 發現缺少 ZIP 的殘缺紀錄 (ID: {item_id})，已清除。")
            
        # 狀況 C：有 ZIP 但沒預覽檔，也是半殘品，清掉
        elif has_zip and not has_preview:
            for z in matching_zips:
                try: os.remove(z)
                except: pass
            cursor.execute("DELETE FROM music WHERE id = ?", (item_id,))
            deleted_count += 1
            print(f"   🗑️ 發現缺少試聽檔的殘缺紀錄 (ID: {item_id})，已清除。")
                
    conn.commit()
    conn.close()
    print(f"   ✅ 深度清理完成！共清除了 {deleted_count} 筆幽靈或殘缺紀錄。")

def factory_reset():
    """核彈級重置：回到最初的起點"""
    confirm = input("\n⚠️ 警告：這將會刪除『所有』下載的音檔與資料庫！確認執行請輸入 'YES': ")
    if confirm != "YES":
        print("   🛑 已取消核彈重置。")
        return
        
    print("\n💣 [核彈重置] 啟動毀滅程序...")
    if os.path.exists(DB_PATH):
        os.remove(DB_PATH)
        print("   ✅ 已刪除資料庫 (music_library.db)")
        
    if os.path.exists(AUDIO_DIR):
        shutil.rmtree(AUDIO_DIR)
        os.makedirs(AUDIO_DIR, exist_ok=True)
        print("   ✅ 已清空並重建 Audio 資料夾")
        
    if os.path.exists(LOGS_DIR):
        shutil.rmtree(LOGS_DIR)
        os.makedirs(LOGS_DIR, exist_ok=True)
        print("   ✅ 已清空並重建 Logs 資料夾")
        
    soft_reset() # 順便重置鎖定檔

# ==========================================
# 3. 互動式主選單
# ==========================================
if __name__ == "__main__":
    print("\n" + "="*45)
    print("🧰 Luck Mesh 系統管理員 (System Manager)")
    print("="*45)
    print("  [1] 🔓 輕度重置 (僅解除 UI 卡死與 Worker 鎖定)")
    print("  [2] 🧹 深度清理 (雙向刪除殘缺的試聽檔與 ZIP 檔)")
    print("  [3] 💣 核彈重置 (清空所有資料庫與音檔！)")
    print("  [0] ❌ 退出")
    print("="*45)
    
    choice = input("👉 請選擇要執行的功能 (0-3): ").strip()
    
    if choice == "1":
        soft_reset()
    elif choice == "2":
        clean_orphans()
    elif choice == "3":
        factory_reset()
    elif choice == "0":
        print("👋 已退出。")
    else:
        print("❌ 無效的選擇。")