import os
import time
import json
import sqlite3
import streamlit as st
import requests
import subprocess
import sys
import pandas as pd
from datetime import datetime

# ==========================================
# 0. 多語言字典設定 (i18n)
# ==========================================
LANG_DICTS = {
    "zh": {
        "title": "🎬 內部影音素材檢索庫",
        "caption": "支援 AI 中文情境標籤搜尋，所有素材皆為本地端直接讀取。",
        "sys_status": "ONLINE",
        "music_db": "🎵 MUSIC.DB :",
        "sfx_db": "🔊 SFX.DB :",
        "vol_total": "📦 VOL.TOTAL :",
        "recent_act": "📈 RECENT_ACTIVITY",
        "no_data": "SYS.LOG // 無資料",
        "select_type": "選擇素材類型",
        "tab_sfx": "🔊 音效素材 (SFX)",
        "tab_music": "🎵 音樂配樂 (Music)",
        "target_search": "🔍 TARGET_SEARCH // 搜尋素材 (支援中文情境、曲風或 AI 標籤)",
        "search_placeholder": "例如：科技感、懸疑、吉他...",
        "btn_scan": "🚀 啟動掃描",
        "query_results": "SYS.QUERY_RESULTS // 檢索結果",
        "no_results": "找不到符合條件的素材，請嘗試其他關鍵字。",
        "show_latest": "顯示最新抓取的資料...",
        "sidebar_title": "⚙️ 系統狀態面板",
        "cloud_mode": "☁️ 雲端展示模式運作中",
        "cloud_info": "ℹ️ 本系統為動態檢索展示庫，爬蟲引擎與 AI 排程已於雲端環境安全鎖定。",
        "lang_select": "🌐 Language / 語言"
    },
    "en": {
        "title": "🎬 Internal Audio Assets Library",
        "caption": "Supports AI scene tag search with direct local asset access.",
        "sys_status": "ONLINE",
        "music_db": "🎵 MUSIC.DB :",
        "sfx_db": "🔊 SFX.DB :",
        "vol_total": "📦 TOTAL VOL :",
        "recent_act": "📈 RECENT_ACTIVITY",
        "no_data": "SYS.LOG // NO_DATA",
        "select_type": "Select Category",
        "tab_sfx": "🔊 Sound Effects (SFX)",
        "tab_music": "🎵 Background Music",
        "target_search": "🔍 TARGET_SEARCH // Search Assets (Tags, Genres, AI Descriptions)",
        "search_placeholder": "e.g., Sci-Fi, Suspense, Guitar...",
        "btn_scan": "🚀 SEARCH",
        "query_results": "SYS.QUERY_RESULTS // Search Results",
        "no_results": "No assets found. Try other keywords.",
        "show_latest": "Displaying latest assets...",
        "sidebar_title": "⚙️ System Control",
        "cloud_mode": "☁️ Cloud Demo Mode Active",
        "cloud_info": "ℹ️ Running in cloud demo mode. Scraper and AI scheduler are disabled.",
        "lang_select": "🌐 Language / 語言"
    }
}

# ==========================================
# 1. 系統路徑與基本設定
# ==========================================
# 取得目前 app.py 所在的資料夾
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
# 往內指向 Envato_Library 資料夾
BASE_DIR = os.path.join(CURRENT_DIR, "Envato_Library")
DB_PATH = os.path.join(BASE_DIR, "music_library.db")
CONFIG_PATH = os.path.join(BASE_DIR, "settings.json") 

def init_db():
    """確保資料庫與資料表結構存在"""
    os.makedirs(BASE_DIR, exist_ok=True)
    # 1. 加入 timeout=15，讓系統遇到鎖定時願意等待 15 秒而不是直接報錯
    conn = sqlite3.connect(DB_PATH, timeout=15.0)
    cursor = conn.cursor()
    # 2. 啟用 WAL 模式，允許「前端搜尋」與「背景寫入」同時進行！
    cursor.execute('PRAGMA journal_mode=WAL;')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS music (
            id TEXT PRIMARY KEY,
            title TEXT,
            author TEXT,
            duration INTEGER,
            bpm TEXT,
            tags TEXT,
            original_tags TEXT,
            file_path TEXT,
            download_date TEXT,
            category TEXT
        )
    ''')
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS daily_logs (
            log_date TEXT PRIMARY KEY,
            music_added INTEGER DEFAULT 0,
            sfx_added INTEGER DEFAULT 0
        )
    ''')
    conn.commit()
    return conn

init_db()
st.set_page_config(page_title="內部影音素材庫", page_icon="🎬", layout="wide")

# ==========================================
# 2. 全域 CSS 與隱藏預設按鈕
# ==========================================
st.markdown("""
<style>
    /* 壓縮音訊播放器的高度與區塊留白 */
    audio { height: 35px !important; width: 100%; }
    div[data-testid="stVerticalBlock"] { gap: 0.2rem !important; }
    hr { margin: 0.8em 0px !important; border-top: 1px solid #333 !important; }
    
    /* 隱藏原生 Dialog 的 Close 按鈕，強制使用自訂按鈕 */
    button[aria-label="Close"] { display: none !important; }
</style>
""", unsafe_allow_html=True)

# ==========================================
# 3. 資料庫與設定檔操作邏輯
# ==========================================
def get_db_connection():
    # 每次前端查詢時，也加入等待時間
    conn = sqlite3.connect(DB_PATH, timeout=15.0)
    conn.row_factory = sqlite3.Row  
    return conn

def get_stats():
    if not os.path.exists(DB_PATH):
        return {"music": 0, "sfx": 0}
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT category, COUNT(id) FROM music GROUP BY category")
    data = cursor.fetchall()
    conn.close()
    
    stats = {"music": 0, "sfx": 0}
    for row in data:
        if row[0] == 'music': stats["music"] = row[1]
        if row[0] == 'sfx': stats["sfx"] = row[1]
    return stats

def load_settings():
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"cookie": ""}

def save_settings(cookie_str):
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump({"cookie": cookie_str}, f)

def search_materials(category, keyword=""):
    if not os.path.exists(DB_PATH):
        return []
    conn = get_db_connection()
    conn.row_factory = sqlite3.Row  
    cursor = conn.cursor()
    clean_kw = keyword.strip()
    
    if clean_kw:
        terms = clean_kw.split()
        taxonomy = []
        config_path = os.path.join(BASE_DIR, "config.json")
        if os.path.exists(config_path):
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    taxonomy = json.load(f).get("controlled_game_taxonomy", [])
            except Exception:
                pass
        
        all_term_conditions = []
        params = [category]
        for term in terms:
            term_keywords = [term]
            for cat in taxonomy:
                for tag in cat["tags"]:
                    matched = (term.lower() in tag["preferred_zh"].lower())
                    if not matched:
                        for alias in tag["aliases"]:
                            if term.lower() in alias.lower():
                                matched = True
                                break
                    if matched:
                        if tag["preferred_zh"] not in term_keywords:
                            term_keywords.append(tag["preferred_zh"])
                        for alias in tag["aliases"]:
                            if alias not in term_keywords:
                                term_keywords.append(alias)
            
            single_term_clauses = []
            for kw in term_keywords:
                single_term_clauses.append("(title LIKE ? OR author LIKE ? OR tags LIKE ? OR original_tags LIKE ?)")
                params.extend([f"%{kw}%", f"%{kw}%", f"%{kw}%", f"%{kw}%"])
            
            all_term_conditions.append("(" + " OR ".join(single_term_clauses) + ")")
            
        final_where_clause = " AND ".join(all_term_conditions)
        query = f"SELECT * FROM music WHERE category = ? AND ({final_where_clause}) ORDER BY download_date DESC LIMIT 150"
        cursor.execute(query, params)
        results = cursor.fetchall()
    else:
        subquery = """
            SELECT DISTINCT CASE WHEN INSTR(id, '_') > 0 THEN SUBSTR(id, 1, INSTR(id, '_') - 1) ELSE id END as base_id
            FROM music WHERE category = ? ORDER BY download_date DESC LIMIT 30
        """
        main_query = f"""
            SELECT * FROM music 
            WHERE category = ? AND (CASE WHEN INSTR(id, '_') > 0 THEN SUBSTR(id, 1, INSTR(id, '_') - 1) ELSE id END) IN ({subquery})
            ORDER BY download_date DESC
        """
        cursor.execute(main_query, (category, category))
        results = cursor.fetchall()
        
    conn.close()
    return results

def check_cookie_validity(cookie_str):
    if not cookie_str: return False
    url = "https://app.envato.com/download.data"
    params = {"itemUuid": "health-check", "itemType": "music", "projectName": "test", "_routes": "routes/download/route"}
    headers = {"User-Agent": "Mozilla/5.0", "Cookie": cookie_str}
    try:
        res = requests.get(url, params=params, headers=headers, timeout=5)
        if res.status_code == 200: return True
    except:
        pass
    return False

# ==========================================
# 4. 彈窗控制台模組 (FUI)
# ==========================================
@st.dialog("💻 系統終端機：背景抓取任務監控", width="large")
def show_terminal_log():
    progress_file_path = os.path.join(BASE_DIR, "progress.json")
    is_running, current, total = False, 0, 0
    if os.path.exists(progress_file_path):
        try:
            with open(progress_file_path, "r", encoding="utf-8") as f:
                p_data = json.load(f)
                if p_data.get("status") == "running":
                    is_running, current, total = True, p_data.get("current", 0), p_data.get("total", 0)
        except: pass

    colA, colB = st.columns([8, 2])
    with colA:
        if is_running:
            st.markdown(f"#### ⏳ 背景抓取中... **({current}/{total})**")
            st.caption("此視窗每 2 秒自動刷新日誌進度。")
        else:
            st.markdown("#### 🟢 系統處於閒置狀態")
            st.caption("請設定參數並啟動背景抓取。")
    with colB:
        if st.button("❌ 關閉面板", use_container_width=True):
            st.session_state.show_dialog = False
            st.rerun()

    st.markdown("""<style>div[data-testid="column"]:nth-of-type(3) button { height: 132px !important; min-height: 132px !important; display: flex; align-items: center; justify-content: center; font-size: 1.1rem !important; font-weight: bold !important; }</style>""", unsafe_allow_html=True)

    col1, col2, col3 = st.columns([3.5, 3.5, 2.2])
    with col1:
        manual_target = st.selectbox("📁 抓取目標", ["🔊 音效 (SFX)", "🎵 配樂 (Music)"], key="manual_target", disabled=is_running)
        manual_kw_input = st.text_input("🎯 指定搜尋字", placeholder="搜尋字 (留空隨機)", disabled=is_running)
    with col2:
        manual_limit = st.number_input("📥 預計抓取數量", min_value=1, max_value=1000, value=24, step=10, disabled=is_running)
        manual_duration_limit = st.number_input("⏱️ 限制最長秒數 (0代表不限)", min_value=0, max_value=3600, value=10, step=5, disabled=is_running)
    with col3:
        st.markdown("<div style='margin-top: 28px;'></div>", unsafe_allow_html=True)
        if not is_running:
            if st.button("⚡\n\n開\n始\n執\n行", use_container_width=True, type="primary"):
                target_arg = "music" if "Music" in manual_target else "sfx"
                try:
                    my_env = os.environ.copy()
                    my_env["PYTHONIOENCODING"], my_env["PYTHONUNBUFFERED"] = "utf-8", "1"
                    log_file = open(os.path.join(BASE_DIR, "worker.log"), "w", encoding="utf-8") 
                    cmd = [sys.executable, "-u", "worker.py", "--target", target_arg, "--limit", str(manual_limit), "--max-duration", str(manual_duration_limit)]
                    if manual_kw_input.strip(): cmd.extend(["--keyword", manual_kw_input.strip()])
                    subprocess.Popen(cmd, stdout=log_file, stderr=subprocess.STDOUT, env=my_env, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
                    with open(progress_file_path, "w", encoding="utf-8") as f: json.dump({"current": 0, "total": manual_limit, "status": "running"}, f)
                    st.rerun()
                except Exception as e: st.error(f"啟動失敗: {e}")
        else:
            st.button(f"⏳\n\n抓\n取\n中\n\n({current}/{total})", use_container_width=True, disabled=True)

    st.write("")
    st.markdown("##### 📝 即時日誌輸出 (最新置頂)")
    log_path = os.path.join(BASE_DIR, "worker.log")
    log_content = "ℹ️ 尚無執行紀錄，或日誌檔案尚未建立。"
    if os.path.exists(log_path):
        with open(log_path, "r", encoding="utf-8") as f:
            all_lines = f.readlines()
            if all_lines:
                recent_lines = all_lines[-100:]
                recent_lines.reverse()
                log_content = "".join(recent_lines)
            else:
                log_content = "爬蟲剛啟動，日誌正在生成中..."

    st.markdown(f"""
<style>
[data-testid="stDialog"] button {{ background-color: transparent !important; border: 1px solid #00f3ff !important; color: #00f3ff !important; border-radius: 0px !important; clip-path: polygon(10px 0, 100% 0, 100% calc(100% - 10px), calc(100% - 10px) 100%, 0 100%, 0 10px) !important; transition: all 0.3s ease !important; font-family: 'Orbitron', sans-serif !important; font-weight: bold !important; }}
[data-testid="stDialog"] button:hover {{ background-color: rgba(0, 243, 255, 0.2) !important; box-shadow: 0 0 15px #00f3ff !important; color: #fff !important; border-color: #fff !important; }}
</style>
<div id="log-container" style="background: linear-gradient(135deg, rgba(0, 15, 25, 0.95) 0%, rgba(0, 30, 50, 0.98) 100%); border: 1px solid #00f3ff; box-shadow: inset 0 0 20px rgba(0, 243, 255, 0.15), 0 0 10px rgba(0, 243, 255, 0.2); clip-path: polygon(15px 0, 100% 0, 100% calc(100% - 15px), calc(100% - 15px) 100%, 0 100%, 0 15px); padding: 15px; height: 480px; overflow-y: auto; font-family: 'Courier New', Courier, monospace; font-size: 0.85rem; line-height: 1.5; color: #00f3ff; text-shadow: 0 0 5px rgba(0, 243, 255, 0.4); white-space: pre-wrap;">{log_content}</div>
    """, unsafe_allow_html=True)
    if is_running:
        __import__("time").sleep(2)
        st.rerun()

SCHEDULER_PID_FILE = os.path.join(BASE_DIR, "scheduler.pid")

@st.dialog("⏰ 自動排程任務控制台", width="large")
def show_scheduler_panel():
    is_running = os.path.exists(SCHEDULER_PID_FILE)
    state_file = os.path.join(BASE_DIR, "scheduler_state.txt")
    countdown_text = ""
    if is_running and os.path.exists(state_file):
        try:
            with open(state_file, "r", encoding="utf-8") as f: state_val = f.read().strip()
            if state_val == "RUNNING": countdown_text = " 🚀 **[狀態：爬蟲正在執行中...]**"
            else:
                rem_sec = int(float(state_val) - time.time())
                if rem_sec > 0:
                    mins, secs = divmod(rem_sec, 60)
                    countdown_text = f" ⏱️ **[狀態：休息中，距下次啟動約 {mins:02d}:{secs:02d}]**"
                else: countdown_text = " ⚡ **[狀態：即將啟動...]**"
        except: pass

    colA, colB = st.columns([8, 2])
    with colA:
        if is_running:
            st.markdown(f"#### ⏳ 自動排程正在背景巡邏中...{countdown_text}")
            st.caption("系統正定期自動喚醒 AI 進行素材擴充。")
        else:
            st.markdown("#### 🟢 排程器處於閒置狀態")
            st.caption("設定後將在背景無限期循環執行。")
    with colB:
        if st.button("❌ 關閉面板", key="close_sched", use_container_width=True):
            st.session_state.show_sched_dialog = False
            st.rerun()

    if is_running:
        if st.button("🛑 終止自動排程", type="primary", use_container_width=True):
            try:
                with open(SCHEDULER_PID_FILE, "r") as f: pid = int(f.read().strip())
                if os.name == 'nt': subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True)
                else: os.kill(pid, __import__("signal").SIGTERM)
            except: pass
            finally:
                if os.path.exists(SCHEDULER_PID_FILE): os.remove(SCHEDULER_PID_FILE)
                if os.path.exists(state_file): os.remove(state_file)
                st.success("✅ 排程已成功終止！")
                st.rerun()
    else:
        col1, col2 = st.columns(2)
        with col1:
            schedule_target = st.selectbox("📁 巡邏目標", ["🔊 音效 (SFX)", "🎵 配樂 (Music)"])
            schedule_interval = st.number_input("⏱️ 間隔時間 (分鐘)", min_value=1, max_value=1440, value=60, step=10)
        with col2:
            schedule_limit = st.number_input("📥 每次抓取上限", min_value=1, max_value=100, value=24, step=4)
            schedule_dur = st.number_input("⏱️ 限長秒數 (0不限)", min_value=0, max_value=300, value=0, step=10)
        if st.button("⚡ 啟動背景巡邏", type="primary", use_container_width=True):
            target_arg = "sfx" if "SFX" in schedule_target else "music"
            try:
                my_env = os.environ.copy()
                my_env["PYTHONIOENCODING"], my_env["PYTHONUNBUFFERED"] = "utf-8", "1"
                cmd = [sys.executable, "-u", "scheduler.py", str(schedule_interval), target_arg, str(schedule_limit), str(schedule_dur)]
                proc = subprocess.Popen(cmd, env=my_env, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
                with open(SCHEDULER_PID_FILE, "w") as f: f.write(str(proc.pid))
                st.rerun()
            except Exception as e: st.error(f"啟動失敗: {e}")

    st.write("")
    st.markdown("##### 📝 排程器即時日誌 (最新置頂)")
    sched_log_path = os.path.join(BASE_DIR, "scheduler.log")
    log_content = "ℹ️ 尚無排程執行紀錄..."
    if os.path.exists(sched_log_path):
        with open(sched_log_path, "r", encoding="utf-8") as f:
            all_lines = f.readlines()
            if all_lines:
                recent_lines = all_lines[-150:]
                recent_lines.reverse()
                log_content = "".join(recent_lines)

    # 建立一個固定的空殼容器 (Placeholder)，強迫 Streamlit 在原地刷新
    log_placeholder = st.empty()
    
    # 注意：我已經把 div 裡面的 id="sched-log-container" 移除了
    log_placeholder.markdown(f"""
<div style="background: linear-gradient(135deg, rgba(0, 15, 25, 0.95) 0%, rgba(0, 30, 50, 0.98) 100%); border: 1px solid #00f3ff; box-shadow: inset 0 0 20px rgba(0, 243, 255, 0.15), 0 0 10px rgba(0, 243, 255, 0.2); clip-path: polygon(15px 0, 100% 0, 100% calc(100% - 15px), calc(100% - 15px) 100%, 0 100%, 0 15px); padding: 15px; height: 480px; overflow-y: auto; font-family: 'Courier New', Courier, monospace; font-size: 0.85rem; line-height: 1.5; color: #4CAF50; text-shadow: 0 0 5px rgba(76, 175, 80, 0.4); white-space: pre-wrap;">{log_content}</div>
    """, unsafe_allow_html=True)
    
    if is_running:
        __import__("time").sleep(2)
        st.rerun()

# ==========================================
# 5. 側邊欄：智慧管理面板 
# ==========================================
# 💡 雙重判定：檢查 Streamlit Cloud 的官方環境變數，或伺服器主機名
IS_CLOUD_ENV = (
    "STREAMLIT_RUNTIME" in os.environ or 
    "STREAMLIT_SERVER_GATHER_USAGE_STATS" in os.environ or
    os.path.exists("/app")  # Streamlit Cloud 容器的固定根目錄
)

with st.sidebar:
    # 初始化語言 Session State
    if "lang" not in st.session_state:
        st.session_state.lang = "zh"

    # 語言切換選單
    selected_lang_label = st.selectbox(
        "🌐 Language / 語言",
        ["繁體中文", "English"],
        index=0 if st.session_state.lang == "zh" else 1,
        key="lang_selector"
    )
    
    # 根據選擇更新 lang 狀態
    st.session_state.lang = "zh" if selected_lang_label == "繁體中文" else "en"
    t = LANG_DICTS[st.session_state.lang] # 快捷取得當前語言文字

    st.markdown("""
    <style>
        [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3 { color: #00f3ff !important; text-shadow: 0 0 8px rgba(0, 243, 255, 0.5) !important; font-family: 'Orbitron', sans-serif !important; letter-spacing: 1px; }
        [data-testid="stSidebar"] button { background-color: transparent !important; border: 1px solid #00f3ff !important; color: #00f3ff !important; border-radius: 0px !important; clip-path: polygon(10px 0, 100% 0, 100% calc(100% - 10px), calc(100% - 10px) 100%, 0 100%, 0 10px) !important; transition: all 0.3s ease !important; font-weight: bold !important; }
        [data-testid="stSidebar"] button:hover { background-color: rgba(0, 243, 255, 0.2) !important; box-shadow: 0 0 15px #00f3ff !important; color: #fff !important; border-color: #fff !important; }
        [data-testid="stSidebar"] button[kind="primary"] { border-color: #FFB300 !important; color: #FFB300 !important; box-shadow: 0 0 8px rgba(255, 179, 0, 0.4) !important; }
        [data-testid="stSidebar"] button[kind="primary"]:hover { background-color: rgba(255, 179, 0, 0.2) !important; box-shadow: 0 0 15px #FFB300 !important; color: #fff !important; }
    </style>
    """, unsafe_allow_html=True)
    
    st.header("⚙️ 系統狀態面板")
    
    # 💡 雲端模式下：完全隱藏 Cookie 設定與背景按鈕！
    if IS_CLOUD_ENV:
        st.success("☁️ 雲端展示模式運作中")
        st.info("ℹ️ 本系統為動態檢索展示庫，爬蟲引擎與 AI 排程已於雲端環境安全鎖定。")
    else:
        # 🟢 本地端模式：才顯示完整的 Cookie 設定與爬蟲按鈕
        current_settings = load_settings()
        old_cookie = current_settings.get("cookie", "").strip() 
        
        if "cookie_valid" not in st.session_state:
            st.session_state.cookie_valid = check_cookie_validity(old_cookie)
            
        if st.session_state.cookie_valid: st.success("🟢 授權狀態：正常連線中")
        else: st.error("🔴 授權狀態：已過期，請更新！")
        
        with st.expander("🔑 更新 Envato Cookie", expanded=not st.session_state.cookie_valid):
            new_cookie = st.text_area("請貼上 Request Cookie 字串:", value=old_cookie, height=150)
            if st.button("💾 儲存並驗證設定"):
                input_cookie = new_cookie.strip()
                if not input_cookie: st.warning("⚠️ Cookie 不能為空。")
                elif input_cookie == old_cookie and st.session_state.cookie_valid: st.info("ℹ️ 無需更新。")
                else:
                    with st.spinner("驗證憑證中..."):
                        if check_cookie_validity(input_cookie):
                            save_settings(input_cookie)
                            st.session_state.cookie_valid = True 
                            st.success("✅ 憑證已更新。")
                            st.rerun() 
                        else: st.error("❌ 驗證失敗。")

        st.divider() 
        st.header("🚀 背景任務控制台")
        if "show_dialog" not in st.session_state: st.session_state.show_dialog = False
        
        progress_file_path = os.path.join(BASE_DIR, "progress.json")
        btn_label = "⚙️ 進入背景抓取任務控制台"
        if os.path.exists(progress_file_path):
            try:
                with open(progress_file_path, "r", encoding="utf-8") as f:
                    p_data = json.load(f)
                    if p_data.get("status") == "running": btn_label = f"⏳ 任務執行中 ({p_data.get('current', 0)}/{p_data.get('total', 0)})"
            except: pass

        if st.button(btn_label, use_container_width=True, type="primary" if "⏳" in btn_label else "secondary"):
            st.session_state.show_dialog = True
            st.rerun()
        
        st.divider()
        st.header("⏰ 自動排程引擎")
        sched_is_running = os.path.exists(os.path.join(BASE_DIR, "scheduler.pid"))
        if st.button("⏳ 排程啟動中..." if sched_is_running else "⚙️ 進入排程控制台", use_container_width=True, type="primary" if sched_is_running else "secondary"):
            st.session_state.show_sched_dialog = True
            st.rerun()

# ==========================================
# 6. 前端 UI 介面主畫面
# ==========================================
st.title(t["title"])
st.caption(t["caption"])

ENVATO_MUSIC_TOTAL, ENVATO_SFX_TOTAL = 1500000.0, 800000.0    
stats = get_stats()
local_music, local_sfx = stats['music'], stats['sfx']
total_local = local_music + local_sfx
music_pct, sfx_pct = (local_music / ENVATO_MUSIC_TOTAL) * 100, (local_sfx / ENVATO_SFX_TOTAL) * 100

# 取得日誌以顯示 Recent Activity
conn = get_db_connection()
cursor = conn.cursor()
try:
    cursor.execute("SELECT log_date, music_added, sfx_added FROM daily_logs ORDER BY log_date DESC LIMIT 5")
    logs = cursor.fetchall()
except: logs = []
conn.close()

# 大屏監控面板
col_inv, col_log = st.columns([7, 3])
with col_inv:
    st.markdown(f"""
<style>
.fui-panel {{ background: linear-gradient(135deg, rgba(4, 15, 30, 0.9) 0%, rgba(10, 35, 65, 0.8) 100%); border: 1px solid #00f3ff; box-shadow: 0 0 10px rgba(0, 243, 255, 0.2), inset 0 0 15px rgba(0, 243, 255, 0.15); clip-path: polygon(15px 0, 100% 0, 100% calc(100% - 15px), calc(100% - 15px) 100%, 0 100%, 0 15px); padding: 18px 25px; font-family: 'Orbitron', 'Microsoft JhengHei', sans-serif; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; position: relative; height: 120px; }}
.fui-panel::before {{ content: ''; position: absolute; top: 0; left: 0; width: 50px; height: 3px; background-color: #00f3ff; box-shadow: 0 0 10px #00f3ff; }}
.fui-panel::after {{ content: ''; position: absolute; bottom: 0; right: 0; width: 50px; height: 3px; background-color: #00f3ff; box-shadow: 0 0 10px #00f3ff; }}
.fui-item {{ display: flex; align-items: baseline; gap: 8px; }}
.fui-label {{ font-size: 13px; color: #4DB8FF; letter-spacing: 1.5px; }}
.fui-value {{ font-size: 22px; font-weight: 700; color: #fff; text-shadow: 0 0 8px #00f3ff; }}
.fui-sub {{ font-size: 11px; color: #00f3ff; opacity: 0.6; letter-spacing: 1px; }}
.fui-divider {{ height: 30px; width: 1px; background: rgba(0, 243, 255, 0.3); margin: 0 15px; }}
</style>
<div class="fui-panel">
    <div class="fui-item"><span class="fui-label">SYS.STATUS //</span><span style="font-size: 14px; font-weight: bold; letter-spacing: 2px; text-shadow: 0 0 8px #4caf50; color: #4caf50;">ONLINE</span></div>
    <div class="fui-divider"></div>
    <div class="fui-item"><span class="fui-label">🎵 MUSIC.DB :</span><span class="fui-value">{local_music}</span><span class="fui-sub">/ 1.5M ({music_pct:.4f}%)</span></div>
    <div class="fui-item"><span class="fui-label">🔊 SFX.DB :</span><span class="fui-value">{local_sfx}</span><span class="fui-sub">/ 800K ({sfx_pct:.4f}%)</span></div>
    <div class="fui-item"><span class="fui-label">📦 VOL.TOTAL :</span><span class="fui-value" style="color: #FFB300; text-shadow: 0 0 8px #FFB300;">{total_local}</span></div>
</div>
    """, unsafe_allow_html=True)

with col_log:
    log_content_html = "".join([f"<div style='margin-bottom:6px; border-bottom: 1px dashed rgba(0, 243, 255, 0.2); padding-bottom: 4px; display:flex; justify-content:space-between;'><span style='color:#00f3ff;'>[{log['log_date']}]</span> <span style='color:#ccc;'>+{log['sfx_added']} SFX | +{log['music_added']} BGM</span></div>" for log in logs]) if logs else "<div style='color:#888; text-align:center; margin-top:20px;'>SYS.LOG // NO_DATA</div>"
    st.markdown(f"""
    <div style="background: linear-gradient(135deg, rgba(4, 15, 30, 0.8) 0%, rgba(10, 35, 65, 0.6) 100%); border: 1px solid rgba(0, 243, 255, 0.4); border-left: 3px solid #00f3ff; padding: 12px 15px; height: 120px; overflow-y: auto; font-family: 'Orbitron', 'Courier New', monospace; font-size: 11px;">
        <div style="color: #4DB8FF; margin-bottom: 10px; font-weight: bold; letter-spacing: 1px;">📈 RECENT_ACTIVITY</div>
        {log_content_html}
    </div>
    """, unsafe_allow_html=True)

st.write("")
st.markdown("<div style='margin-top: 25px;'></div>", unsafe_allow_html=True)
st.markdown(f"<div style='color:#4DB8FF; font-size:13px; font-weight:bold; margin-bottom: 8px; letter-spacing: 1px;'>📂 CATEGORY_SELECT // {t['select_type']}</div>", unsafe_allow_html=True)

selected_tab_val = st.segmented_control(
    t["select_type"], 
    options=[t["tab_sfx"], t["tab_music"]], 
    default=t["tab_sfx"], 
    label_visibility="collapsed",  # 👈 隱藏預設擠在一起的小標題
    key="nav_tab"
)

current_category = "sfx" if "SFX" in selected_tab_val else "music"

# ==========================================
# FUI 搜尋控制台 (維持雙欄排版 + 完美結合多國語言 t[...])
# ==========================================
st.markdown("<div style='margin-top: 40px;'></div>", unsafe_allow_html=True)
st.markdown(f"<div style='color:#4DB8FF; font-size:13px; font-weight:bold; margin-bottom: 8px; letter-spacing: 1px;'>{t['target_search']}</div>", unsafe_allow_html=True)

col_input, col_btn = st.columns([8, 2])
with col_input:
    # 💡 整份程式碼唯一保留的 main_search_input，並換成 t["search_placeholder"]
    search_kw = st.text_input("Search", placeholder=t["search_placeholder"], label_visibility="collapsed", key="main_search_input")

with col_btn:
    st.markdown('''
<style>
div[data-testid="column"]:nth-of-type(2) button { background: rgba(0, 243, 255, 0.05) !important; border: 1px solid #00f3ff !important; color: #00f3ff !important; border-radius: 0px !important; clip-path: polygon(10px 0, 100% 0, 100% calc(100% - 10px), calc(100% - 10px) 100%, 0 100%, 0 10px) !important; transition: all 0.3s ease !important; font-family: 'Orbitron', 'Microsoft JhengHei', sans-serif !important; font-weight: bold !important; letter-spacing: 1px !important; height: 40px !important; margin-top: 1px !important; }
div[data-testid="column"]:nth-of-type(2) button:hover { background: rgba(0, 243, 255, 0.2) !important; box-shadow: 0 0 15px #00f3ff !important; color: #fff !important; }
</style>
    ''', unsafe_allow_html=True)
    st.button(t["btn_scan"], use_container_width=True)

st.markdown("""
<div style="margin-top: 40px; border-bottom: 1px solid rgba(0,243,255,0.3); padding-bottom: 5px; margin-bottom: 20px;">
    <span style="color:#00f3ff; font-family:'Orbitron', sans-serif; font-size:18px; font-weight:bold; letter-spacing:2px; text-shadow: 0 0 8px rgba(0,243,255,0.5);">
        SYS.QUERY_RESULTS // 檢索結果
    </span>
</div>
""", unsafe_allow_html=True)

# 搜尋與結果渲染
results = search_materials(current_category, search_kw)

if not results:
    st.info("找不到符合條件的素材，請嘗試其他關鍵字。")
else:
    if not search_kw: st.caption("顯示最新抓取的資料...")
    
    # 💡 1. 狀態管理：切換關鍵字或類別時，自動將頁碼重置為 1
    if "search_page" not in st.session_state:
        st.session_state.search_page = 1
    if "last_search_key" not in st.session_state or st.session_state.last_search_key != search_kw + current_category:
        st.session_state.search_page = 1
        st.session_state.last_search_key = search_kw + current_category

    # 注入共用 CSS (與原本相同)
    st.markdown("""
    <style>
        .fui-result-box { border-left: 3px solid #00f3ff; padding-left: 12px; background: linear-gradient(90deg, rgba(0, 243, 255, 0.08) 0%, transparent 100%); margin-bottom: 5px; }
        .fui-track-title { font-family: 'Orbitron', 'Microsoft JhengHei', sans-serif; font-size: 16px; font-weight: 700; text-shadow: 0 0 5px rgba(255, 255, 255, 0.3); }
        .fui-track-title a { color: #00f3ff; text-decoration: none; transition: 0.3s; }
        .fui-track-title a:hover { color: #FFB300; text-shadow: 0 0 10px #FFB300; }
        .fui-track-meta { font-family: 'Orbitron', sans-serif; font-size: 11px; color: #888; margin-top: 4px; letter-spacing: 1px; }
        .fui-tag-envato { color: #4DB8FF; font-size: 11px; margin-top: 6px; }
        .fui-tag-ai { color: #4CAF50; font-size: 11px; opacity: 0.8; margin-top: 2px; }
        div[data-testid="stDownloadButton"] button { background: transparent !important; border: 1px solid #00f3ff !important; color: #00f3ff !important; border-radius: 0px !important; clip-path: polygon(8px 0, 100% 0, 100% calc(100% - 8px), calc(100% - 8px) 100%, 0 100%, 0 8px) !important; transition: all 0.3s ease !important; }
        div[data-testid="stDownloadButton"] button:hover { background: rgba(0, 243, 255, 0.2) !important; box-shadow: 0 0 10px #00f3ff !important; color: #fff !important; border-color: #fff !important; }
    </style>
    """, unsafe_allow_html=True)

    # 💡 2. 將資料分組並轉換為列表
    grouped_results = {}
    for row in results:
        base_id = str(row['id']).split('_')[0]  
        if base_id not in grouped_results: grouped_results[base_id] = []
        grouped_results[base_id].append(row)
        
    grouped_list = list(grouped_results.items())

    # 💡 3. 分頁計算邏輯
    ITEMS_PER_PAGE = 15 # 👈 你可以在這裡調整每頁想要顯示的數量
    total_items = len(grouped_list)
    import math
    total_pages = math.ceil(total_items / ITEMS_PER_PAGE) if total_items > 0 else 1

    # 確保頁碼不超界
    if st.session_state.search_page > total_pages: st.session_state.search_page = total_pages
    if st.session_state.search_page < 1: st.session_state.search_page = 1

    # 切割出「當前頁面」要顯示的資料
    start_idx = (st.session_state.search_page - 1) * ITEMS_PER_PAGE
    end_idx = start_idx + ITEMS_PER_PAGE
    current_page_items = grouped_list[start_idx:end_idx]

    # 💡 4. 先渲染當前頁的資料清單 (放上面)
    for idx_offset, (base_id, tracks) in enumerate(current_page_items):
        idx = start_idx + idx_offset # 讓前面的編號維持連續正確
        main_track = tracks[0] 

        # 💡 神級改造：不管資料庫以前記成 Z:\ 還是 C:\，我們只取「檔案名稱」，
        # 並重新綁定回當前這台電腦真實的 Envato_Library/Audio 資料夾底下！
        filename_only = os.path.basename(main_track['file_path'])
        file_path_norm = os.path.join(BASE_DIR, "Audio", filename_only)
        
        zip_path = None
        current_dir = os.path.dirname(file_path_norm)
        for _ in range(5):  
            temp_zip = os.path.join(current_dir, f"{base_id}.zip")
            if os.path.exists(temp_zip):
                zip_path = temp_zip
                break
            parent_dir = os.path.dirname(current_dir)
            if parent_dir == current_dir: break
            current_dir = parent_dir
            
        if not zip_path:
            parts = file_path_norm.split(os.sep)
            dir_idx = -1
            for i, part in enumerate(parts):
                if part.lower() in ["downloads", "audio_files", "audio", "sfx"]:
                    dir_idx = i
                    break
            if dir_idx != -1:
                audio_dir = parts[0] + os.sep + os.path.join(*parts[1:dir_idx+1]) if (len(parts) > 0 and ":" in parts[0] and dir_idx > 0) else os.path.join(*parts[:dir_idx+1])
                zip_path = os.path.join(audio_dir, f"{base_id}.zip")
            else:
                zip_path = os.path.join("downloads", f"{base_id}.zip")

        with st.container():
            col_info_track, col_player, col_action = st.columns([4.5, 4.5, 1.5])
            with col_info_track:
                ai_tags_display = main_track['tags'] if main_track['tags'] else "NULL"
                envato_tags_display = main_track['original_tags'] if main_track['original_tags'] else "NULL"
                st.markdown(f"""
                <div class="fui-result-box">
                    <div class="fui-track-title"><a href="https://elements.envato.com/audio-{base_id}" target="_blank">[{idx+1:03d}] {main_track['title']}</a></div>
                    <div class="fui-track-meta">ID: {base_id} // AUTH: {main_track['author']} // DUR: {dict(main_track).get('duration', 0)}s // BPM: {main_track['bpm']}</div>
                    <div class="fui-tag-envato">▰▰▰ ENVATO_TAGS: {envato_tags_display}</div>
                    <div class="fui-tag-ai">▰▰▱ AI_SCAN: {ai_tags_display}</div>
                </div>
                """, unsafe_allow_html=True)
                
            with col_player:
                # 💡 修改 1：將試聽與判斷全部改成 file_path_norm
                if os.path.exists(file_path_norm): st.audio(file_path_norm)
                else: st.error("⚠️ DATA_NOT_FOUND")
                                
            with col_action:
                st.write("")
                if os.path.exists(zip_path):
                    with open(zip_path, "rb") as file:
                        st.download_button(label="💾 EXTRACT ZIP", data=file, file_name=f"{main_track['title']}.zip", mime="application/zip", key=f"dl_{base_id}", use_container_width=True)
                else:
                    # 💡 修改 2：單曲下載按鈕也全面換成 file_path_norm
                    if os.path.exists(file_path_norm):
                        with open(file_path_norm, "rb") as file:
                            file_ext = os.path.splitext(file_path_norm)[1]
                            st.download_button(label="💾 GET AUDIO", data=file, file_name=f"{main_track['title']}{file_ext}", mime=f"audio/{file_ext.replace('.', '')}", key=f"dl_single_{base_id}", use_container_width=True)
                            
        st.markdown('<div style="height: 1px; background: linear-gradient(90deg, transparent, #00f3ff, transparent); margin: 15px 0; opacity: 0.4;"></div>', unsafe_allow_html=True)

    # 💡 5. 將分頁控制列移到清單最底下 (置底)
    st.write("") # 稍微增加一點留白
    col_prev, col_info, col_next = st.columns([2, 6, 2])
    with col_prev:
        if st.button("⬅️ PREV PAGE", use_container_width=True, disabled=(st.session_state.search_page == 1)):
            st.session_state.search_page -= 1
            st.rerun()
    with col_info:
        st.markdown(f"<div style='text-align: center; color: #00f3ff; font-weight: bold; font-family: Orbitron; padding-top: 8px; letter-spacing: 2px;'>PAGE {st.session_state.search_page} / {total_pages} <span style='color:#888; font-size:12px;'>({total_items} RESULTS)</span></div>", unsafe_allow_html=True)
    with col_next:
        if st.button("NEXT PAGE ➡️", use_container_width=True, disabled=(st.session_state.search_page == total_pages)):
            st.session_state.search_page += 1
            st.rerun()

# ==========================================
# 7. 系統詳細軌跡 (JSONL Logs)
# ==========================================
st.write("")
st.divider()
with st.expander("📜 檢視今日詳細抓取軌跡 (JSONL Logs)", expanded=False):
    today_str = datetime.now().strftime("%Y-%m-%d")
    jsonl_path = os.path.join(BASE_DIR, "Logs", f"history_{today_str}.jsonl")
    
    if os.path.exists(jsonl_path):
        records = []
        with open(jsonl_path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip(): records.append(json.loads(line))
        if records:
            df = pd.DataFrame(records).iloc[::-1].reset_index(drop=True)
            st.dataframe(df, use_container_width=True, height=300)
        else: st.info("今日帳本尚無紀錄。")
    else: st.info("今日尚未產生任何抓取軌跡 (Logs)。")

# ==========================================
# 💡 守護神：維持自動刷新視窗開啟
# ==========================================
if st.session_state.get("show_dialog", False): show_terminal_log()
if st.session_state.get("show_sched_dialog", False): show_scheduler_panel()