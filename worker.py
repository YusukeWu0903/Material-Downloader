import os
import time
import random
import sqlite3
import requests
import re
import json
import argparse
import zipfile
import tempfile
import sys
from pydub import AudioSegment
from io import BytesIO
from datetime import datetime, timedelta  # 🆕 加上 timedelta 用來計算過期天數
import glob                               # 🆕 加上 glob 用來搜尋舊日誌檔案

import gemini_api

import tensorflow as tf
import tensorflow_hub as hub
import librosa
import numpy as np
import csv
import io
import urllib.request

# ==========================================
# 🧠 YAMNet 核心模型初始化 (全域變數，啟動時加載一次即可)
# ==========================================
try:
    print("⏳ 正在加載 YAMNet 本地模型與標籤庫，請稍候...")
    # 從 TensorFlow Hub 加載模型
    yamnet_model = hub.load('https://tfhub.dev/google/yamnet/1')
    
    # 下載並解析 YAMNet 的 521 種聲音分類標籤 (class_map.csv)
    class_map_path = yamnet_model.class_map_path().numpy().decode('utf-8')
    class_names = []
    with tf.io.gfile.GFile(class_map_path) as csvfile:
        reader = csv.DictReader(csvfile)
        for row in reader:
            class_names.append(row['display_name'])
    print("✅ YAMNet 模型與標籤庫加載完成！")
except Exception as e:
    print(f"❌ YAMNet 初始化失敗: {e}")
    yamnet_model = None
    class_names = []

def analyze_audio_with_yamnet(file_path, top_n=5):
    """
    使用本地 YAMNet 模型分析音訊物理特徵，回傳最有可能的 Top N 標籤。
    """
    if yamnet_model is None or not class_names:
        return "YAMNet 模型未就緒"

    try:
        # 1. 讀取音檔並重採樣：YAMNet 強制要求 16kHz 單聲道 (float32)
        # librosa 會自動幫我們把 mp3 解碼並處理好
        wav_data, sr = librosa.load(file_path, sr=16000, mono=True)
        
        # 2. 將資料轉為 TensorFlow 張量
        waveform = tf.convert_to_tensor(wav_data, dtype=tf.float32)
        
        # 3. 丟給 YAMNet 進行推論
        # scores 的形狀是 (N個影格, 521個類別)
        scores, embeddings, spectrogram = yamnet_model(waveform)
        
        # 4. 把所有影格的預測分數平均起來，得到整首音效的最終得分
        mean_scores = np.mean(scores.numpy(), axis=0)
        
        # 5. 抓出分數最高的 Top N 個標籤索引
        top_class_indices = np.argsort(mean_scores)[::-1][:top_n]
        
        # 6. 轉換成文字標籤 (🆕 這裡加入黑名單過濾機制！)
        banned_ai_tags = ["Speech", "Silence"]
        ai_tags = [class_names[i] for i in top_class_indices if class_names[i] not in banned_ai_tags]
        
        return ", ".join(ai_tags)
        
        return ", ".join(ai_tags)
        
    except Exception as e:
        print(f"⚠️ YAMNet 分析發生錯誤: {e}")
        return "音訊分析失敗"
    
# ==========================================
# 1. 系統路徑與資料庫設定
# ==========================================
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
BASE_DIR = os.path.join(CURRENT_DIR, "Envato_Library")
DB_PATH = os.path.join(BASE_DIR, "music_library.db")
AUDIO_DIR = os.path.join(BASE_DIR, "Audio")
LOGS_DIR = os.path.join(BASE_DIR, "Logs") # 🆕 定義日誌專屬資料夾

os.makedirs(AUDIO_DIR, exist_ok=True)
os.makedirs(LOGS_DIR, exist_ok=True)      # 🆕 確保日誌資料夾存在

def clean_old_logs(days=30):
    """自動清理超過指定天數的舊日誌檔"""
    now = datetime.now()
    log_files = glob.glob(os.path.join(LOGS_DIR, "history_*.jsonl"))
    
    for file_path in log_files:
        try:
            # 從檔名 history_YYYY-MM-DD.jsonl 萃取日期進行比對
            basename = os.path.basename(file_path)
            date_str = basename.replace("history_", "").replace(".jsonl", "")
            file_date = datetime.strptime(date_str, "%Y-%m-%d")
            
            if (now - file_date).days > days:
                os.remove(file_path)
                print(f"🗑️ [系統維護] 已自動清理 {days} 天前的過期日誌: {basename}")
        except Exception:
            pass

def log_to_file(item_id, title, category, status, message=""):
    """將抓取結果寫入『當日』專屬的 JSONL 日誌檔"""
    today_str = datetime.now().strftime("%Y-%m-%d")
    log_file = os.path.join(LOGS_DIR, f"history_{today_str}.jsonl")
    
    log_entry = {
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "id": item_id,
        "title": title,
        "category": category,
        "status": status,
        "message": message
    }
    
    # 寫入當日檔案，若跨日會自動產生新檔
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(json.dumps(log_entry, ensure_ascii=False) + "\n")

def map_english_tags_to_chinese(envato_tags_str, title=""):
    """讀取 config.json，將 Envato 抓到的英文標籤，自動轉換為我們的中文標準標籤 (零 API 成本)"""
    config_path = os.path.join(BASE_DIR, "config.json")
    if not os.path.exists(config_path):
        return ""
        
    mapped_chinese_tags = []
    text_to_scan = f"{envato_tags_str} {title}".lower()
    
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            taxonomy = json.load(f).get("controlled_game_taxonomy", [])
            
            for cat in taxonomy:
                for tag in cat["tags"]:
                    # 檢查這首歌的英文標籤或標題，有沒有命中我們的 alias (別名)
                    for alias in tag["aliases"]:
                        # 使用正則表達式確保是獨立單字比對 (避免 bat 命中 battle)
                        if re.search(rf'\b{re.escape(alias.lower())}\b', text_to_scan):
                            if tag["preferred_zh"] not in mapped_chinese_tags:
                                mapped_chinese_tags.append(tag["preferred_zh"])
                            break # 只要命中一個別名，這個中文標籤就確立了，換檢查下一個
                            
        return ", ".join(mapped_chinese_tags)
    except Exception as e:
        print(f"⚠️ 本地標籤翻譯失敗: {e}")
        return ""

def init_db():
    # 加入 timeout，避免排程器寫入時遇到剛好有人在搜尋而崩潰
    conn = sqlite3.connect(DB_PATH, timeout=15.0) 
    cursor = conn.cursor() 
    cursor.execute('PRAGMA journal_mode=WAL;') # 啟用 WAL 模式
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS music (
            id TEXT PRIMARY KEY,
            title TEXT,
            author TEXT,
            duration INTEGER,
            bpm TEXT,
            tags TEXT,
            original_tags TEXT,  -- 🆕 新增：專門放 Envato 原創作者給的標籤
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
    conn.commit() #[cite: 1]
    return conn #[cite: 1]

PROGRESS_FILE = os.path.join(BASE_DIR, "progress.json")

def update_progress(current, total, status="running"):
    """更新背景抓取進度到 JSON 檔案中"""
    try:
        with open(PROGRESS_FILE, "w", encoding="utf-8") as f:
            json.dump({"current": current, "total": total, "status": status}, f)
    except Exception:
        pass

# ==========================================
# 💎 VIP 付費帳號設定區 (動態讀取 Cookie)
# ==========================================
PROJECT_NAME = "LUCK MESH" 

def get_envato_cookie():
    config_path = os.path.join(BASE_DIR, "settings.json")
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                return json.load(f).get("cookie", "")
        except Exception:
            pass
    return "" 

ENVATO_COOKIE = get_envato_cookie()

def get_official_download_info(item_uuid, item_type="music"):
    url = "https://app.envato.com/download.data"
    params = {
        "itemUuid": item_uuid,
        "itemType": item_type,
        "projectName": PROJECT_NAME,
        "_routes": "routes/download/route"
    }
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json",
        "Cookie": ENVATO_COOKIE,
        "Referer": "https://elements.envato.com/"
    }

    try:
        response = requests.get(url, params=params, headers=headers, timeout=15)
        
        if response.status_code == 200:
            res_text = response.text

            # 🚨 煞車核心：一旦偵測到關鍵字，立刻回傳死亡代碼
            if "Fair use limit exceeded" in res_text:
                print("\n🚨 [緊急煞車] 偵測到 Envato 合理使用上限 (Fair use limit exceeded)！")
                return "FAIR_USE_LIMIT_TRIGGERED"
        
            match = re.search(r'"downloadUrl"\s*,\s*"([^"]+)"', res_text)
            
            if match:
                raw_url = match.group(1).replace("\\u0026", "&")
                return raw_url
            else:
                if "<!DOCTYPE html>" in res_text or "Redirecting" in res_text:
                    print(f"🚨 [嚴重錯誤] Cookie 授權已失效！官方伺服器拒絕存取。")
                    return "AUTH_FAILED" 
                
                print(f"⚠️ 無法從回傳內容中解析出網址。回傳片段: {res_text[:100]}...")
                return None
        else:
            print(f"❌ 官方 API 拒絕連線 (狀態碼: {response.status_code})")
            return None
            
    except Exception as e:
        print(f"❌ [連線失敗]: {e}")
        return None
        
# ==========================================
# 2. AI 智慧生成任務
# ==========================================
def generate_daily_keyword():
    print("🧠 [AI 思考中] 正在讀取配置，為遊戲開發策劃今日素材搜尋策略...")
    
    config_path = os.path.join(BASE_DIR, "config.json")
    backup_list = ["chiptune", "boss-fight", "sci-fi-ui", "magical-spell"]
    
    if not os.path.exists(config_path):
        print("⚠️ 找不到 config.json 設定檔，使用內建保底關鍵字。")
        return random.choice(backup_list)
        
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            cfg = json.load(f).get("daily_keyword_settings", {})
            
        prompt = f"""
        {cfg.get('prompt_template')}
        
        You can brainstorm based on these high-value dimensions for games:
        - Genres: {', '.join(cfg.get('categories', {}).get('genres', []))}
        - SFX: {', '.join(cfg.get('categories', {}).get('sfx_categories', []))}
        - Moods: {', '.join(cfg.get('categories', {}).get('moods_scenes', []))}
        - Styles: {', '.join(cfg.get('categories', {}).get('styles', []))}
        
        🚨 Strictly BANNED words (Do NOT use):
        {', '.join(cfg.get('banned_keywords', []))}
        
        Return ONLY the word or phrase, with no punctuation or explanation.
        """
        
        try:
            keyword = gemini_api.ask_ai(prompt, temperature=1.2)
        except TypeError:
            keyword = gemini_api.ask_ai(prompt)
            
        backup_list = cfg.get("backup_keywords", backup_list)
        
    except Exception as e:
        print(f"⚠️ 讀取設定檔發生錯誤: {e}，使用保底模式。")
        keyword = None

    if not keyword or len(keyword) > 25: 
        return random.choice(backup_list).strip().lower()
        
    return keyword.strip().lower().replace('"', '').replace("'", "")

def generate_smart_tags(title, bpm):
    prompt = f"有一首無版權音樂，歌名是『{title}』，BPM 是 {bpm}。請幫我生成 5 到 8 個適合用來搜尋這首歌的「中文情境與情緒標籤」，只能用半形逗號分隔，不要有任何其他文字。範例格式：科技感,賽博龐克,戰鬥,未來,重低音"
    tags = gemini_api.ask_ai(prompt)
    return tags if tags else ""

# ==========================================
# 3. Envato API 抓取邏輯
# ==========================================
def build_envato_api_path(category, keyword, filters, page=1):
    # 💡 1. 修正正確的分類根目錄 (SFX 不要再跑到 /audio 底下了！)
    if category == "music":
        path_segments = ["/audio", "royalty-free-music"]
    else:
        path_segments = ["/sound-effects"] 
        
    if keyword:
        # 💡 2. 修正網址的空格字元 (Envato 是用減號 - 而不是加號 +)
        # 例如 cybernetic pulse 會完美轉成 cybernetic-pulse
        clean_kw = keyword.strip().replace(" ", "-").lower()
        path_segments.append(clean_kw)
        
    if page > 1:
        path_segments.append(f"pg-{page}")
        
    return "/".join(path_segments).replace("//", "/")

def search_envato_items(category, keyword, filters, page=1):
    time.sleep(random.uniform(1.0, 2.0))
    url = "https://elements.envato.com/data-api/page/items-neue-page" 
    formatted_path = build_envato_api_path(category, keyword, filters, page)
    
    params = {"path": formatted_path, "languageCode": "en"}
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "application/json",
        "Referer": "https://elements.envato.com/",
    }

    try:
        response = requests.get(url, params=params, headers=headers, timeout=10)
        if response.status_code == 200:
            return response.json().get("data", {}).get("data", {}).get("items", [])
            
        # 🚨 新增：如果遇到 401(未授權), 403(禁止), 429(請求過多) 等嚴重狀態碼
        elif response.status_code in [401, 403, 429]:
            print(f"🚨 [API 拒絕連線] 狀態碼 {response.status_code}，Cookie 可能失效或已被官方暫時封鎖！")
            return "API_BLOCKED"
        else:
            print(f"⚠️ API 回傳異常狀態碼: {response.status_code}")
            return "API_BLOCKED"
            
    except Exception as e:
        print(f"❌ [錯誤] 網路連線完全失敗: {e}")
        return "API_BLOCKED" # 網路斷線也視為致命錯誤，直接煞車

def fetch_envato_item_tags(item_url):
    """前往 Envato 素材詳細頁面，依據最新 F12 結構，暴力扒出所有 term 標籤"""
    if not item_url:
        return ""
        
    url = item_url if item_url.startswith("http") else f"https://elements.envato.com{item_url}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Cookie": get_envato_cookie() 
    }
    
    try:
        res = requests.get(url, headers=headers, timeout=10)
        html = res.text
        
        # 🛡️ 必殺技：利用你提供的 F12 情資，掃描所有帶有 searchSource=item-tags 的 term 參數
        # 格式可能長這樣：term=Fruit+smash&amp;searchSource=item-tags 或 term=Circle&searchSource=item-tags
        tags_matches = re.findall(r'term=([^&"\'\s>]+)(?:&amp;|&)[^"\']*searchSource=item-tags', html)
        
        if tags_matches:
            # 將網址的 + 號或 %20 換回空格，並進行去重清理
            cleaned_tags = []
            for tag in tags_matches:
                # 解碼加號與網址編碼 (如 Fruit+smash -> fruit smash)
                import urllib.parse
                decoded_tag = urllib.parse.unquote(tag.replace('+', ' ')).strip().lower()
                if decoded_tag and decoded_tag not in cleaned_tags:
                    cleaned_tags.append(decoded_tag)
            
            return ", ".join(cleaned_tags)
            
        # 保底備線：如果找不到 searchSource，直接暴力搜尋網頁中所有的 term=xxxx 且後面跟著 sound-effects 的地方
        backup_matches = re.findall(r'term=([^&"\'\s>]+)', html)
        if backup_matches:
            cleaned_tags = list(set([urllib.parse.unquote(t.replace('+', ' ')).strip().lower() for t in backup_matches if len(t) < 30]))
            return ", ".join(cleaned_tags)
            
    except Exception as e:
        print(f"   ⚠️ [標籤深掘連線失敗]: {e}")
        
    return ""

def fetch_real_tags_from_detail_page(item_url):
    """進入專屬詳細頁面，透過解析 INITIAL_HYDRATION_DATA 取得 100% 準確的原生標籤"""
    if not item_url:
        return ""
        
    url = item_url if item_url.startswith("http") else f"https://elements.envato.com{item_url}"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Cookie": get_envato_cookie() 
    }
    
    try:
        res = requests.get(url, headers=headers, timeout=10)
        if res.status_code != 200:
            return ""
            
        html = res.text
        import re
        import json
        import base64
        
        # 🎯 終極神技：直接攔截 Envato 藏在網頁底部的 Base64 初始資料
        match = re.search(r'window\.INITIAL_HYDRATION_DATA="([^"]+)"', html)
        if match:
            try:
                # 取出加密字串並解碼
                encoded_data = match.group(1)
                decoded_data = base64.b64decode(encoded_data).decode('utf-8')
                data = json.loads(decoded_data)
                
                # 順藤摸瓜，直搗黃龍找出 tags 陣列
                item_data = data.get("page", {}).get("data", {}).get("data", {}).get("item", {})
                tags_list = item_data.get("tags") or []
                
                if tags_list:
                    # 成功拿到！例如 ['wind', 'air', 'blow', 'woosh', 'transition', 'sfx', 'sound']
                    return ", ".join([str(t).strip().lower() for t in tags_list])
            except Exception as e:
                print(f"   ⚠️ [Base64解析失敗]: {e}")

        # 🎯 鋼鐵保底方案：直接在 HTML 裡抓取 "Item Tags" 區塊的實體文字
        html_tags = re.findall(r'<p[^>]*>Item Tags</p>.*?<ul[^>]*>(.*?)</ul>', html, re.DOTALL | re.IGNORECASE)
        if html_tags:
            list_content = html_tags[0]
            # 依據照妖鏡抓到的真實 Class 解析：<div class="YvP5xCsZ">標籤文字</div>
            tag_matches = re.findall(r'<div class="YvP5xCsZ">([^<]+)</div>', list_content)
            if tag_matches:
                return ", ".join([t.strip().lower() for t in tag_matches])

    except Exception as e:
        print(f"   ⚠️ [標籤深掘連線失敗]: {e}")
        
    return ""

# ==========================================
# 4. 實體下載與寫入資料庫
# ==========================================
def download_audio_file(audio_url, file_name):
    file_path = os.path.join(AUDIO_DIR, file_name)
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    try:
        response = requests.get(audio_url, headers=headers, stream=True, timeout=15)
        if response.status_code == 200:
            with open(file_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=1024):
                    if chunk:
                        f.write(chunk)
            return file_path
    except Exception:
        pass
    return None

def process_sfx_item(item, conn):
    item_id = item.get("id")
    true_uuid = item.get("itemUuid")
    title = item.get("title", "未命名").replace("/", "_").replace("\\", "_")
    
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM music WHERE id = ?', (f"{item_id}_0",))
    if cursor.fetchone():
        print(f"⏭️ [跳過] 資料庫已存在該音效包: {title}")
        return "EXISTED" 
    
    # ✅ 貼上這段全新的暴力攔截邏輯
    print("   📥 正在尋找無浮水印預覽檔...")
    preview_url = ""
    
    # 將整筆素材資料轉成字串，準備進行暴力搜查
    item_json_str = json.dumps(item)
    
    # 直接鎖定 public-assets 這個乾淨 CDN 的 m4a/mp3 網址！
    clean_cdn_match = re.search(r'(https://public-assets\.content-platform\.envatousercontent\.com/[^"]+\.(?:m4a|mp3))', item_json_str)
    
    if clean_cdn_match:
        preview_url = clean_cdn_match.group(1)
        print("   🎯 成功從底層資料中攔截到 public-assets 乾淨預覽檔！")
    else:
        # 如果真的沒有隱藏版，退回舊版的找法
        music_variants = item.get("musicVariants")
        if music_variants:
            main_track = music_variants.get("mainTrack")
            if main_track and main_track.get("audioSourceUrl"):
                preview_url = main_track["audioSourceUrl"].get("m4a") or main_track["audioSourceUrl"].get("mp3", "")
                
            if not preview_url:
                variant_tracks = music_variants.get("variantTracks", [])
                for vt in variant_tracks:
                    if vt.get("audioSourceUrl"):
                        preview_url = vt["audioSourceUrl"].get("m4a") or vt["audioSourceUrl"].get("mp3", "")
                        if preview_url:
                            break

        if not preview_url:
            fallback_url = item.get("audioSourceUrl")
            if isinstance(fallback_url, str):
                preview_url = fallback_url
        
    print(f"\n🎧 [處理音效] {title}")
        
    print("   📥 正在獲取輕量化 MP3 預覽檔...")
    preview_res = requests.get(preview_url, timeout=10)
    
    # 💡 改變 1：將 MP3 預覽檔「永久保留」下來，供網頁播放使用
    preview_file_path = os.path.join(AUDIO_DIR, f"{item_id}_preview.mp3")
    with open(preview_file_path, "wb") as f:
        f.write(preview_res.content)
        
    try:
        # 計算預覽檔的真實秒數
        audio = AudioSegment.from_file(preview_file_path)
        real_preview_duration = len(audio) / 1000 
        
        max_dur_limit = 0
        if "--max-duration" in sys.argv:
            idx = sys.argv.index("--max-duration")
            if idx + 1 < len(sys.argv):
                max_dur_limit = int(sys.argv[idx + 1])
                
        if max_dur_limit > 0 and real_preview_duration > max_dur_limit:
            print(f"⏭️ [實體長度過濾] {title} 實際長度為 {real_preview_duration:.1f} 秒，放棄分析與下載。")
            os.remove(preview_file_path) # 過濾掉就刪除預覽檔
            return "FILTERED"
            
        # 💡 為了 YAMNet 分析，我們還是在記憶體中切出前 15 秒存成暫存檔
        with tempfile.NamedTemporaryFile(delete=False, suffix=".mp3") as temp_file:
            temp_yamnet_path = temp_file.name
        
        if len(audio) > 15000:
            audio[:15000].export(temp_yamnet_path, format="mp3")
        else:
            audio.export(temp_yamnet_path, format="mp3")

        # ------------------------------------------------
        # 🏷️ [終極實戰] 前往詳細頁面，刮取真實標籤
        # ------------------------------------------------
        print("   🔍 正在深入素材專屬網頁提取真實標籤...")
        item_url = item.get("itemUrl", "")
        original_tags_str = fetch_real_tags_from_detail_page(item_url)
        
        if not original_tags_str:
            clean_title = re.sub(r'\(Variation\s+\d+\)', '', title, flags=re.IGNORECASE)
            title_tags = [w.strip().lower() for w in re.sub(r'[^a-zA-Z\s]', ' ', clean_title).split() if len(w.strip()) > 1]
            cat_tags = [str(c).strip().lower() for c in (item.get("categoryNames") or [])]
            original_tags_str = ", ".join(list(set(title_tags + cat_tags)))

        print("   🧠 [YAMNet] 正在進行本地音訊物理特徵分析...")
        ai_tags = analyze_audio_with_yamnet(temp_yamnet_path, top_n=3)
        os.remove(temp_yamnet_path) # 用完就刪掉 YAMNet 專用暫存檔
        
        local_zh_tags = map_english_tags_to_chinese(original_tags_str, title)
        final_tags = local_zh_tags
        if ai_tags:
            final_tags = f"{local_zh_tags}, {ai_tags}" if local_zh_tags else ai_tags

        print(f"   ✅ [AI識別標籤] {final_tags}")
        print(f"   🏷️ [Envato標籤] {original_tags_str[:150]}")
    except Exception as e:
        print(f"⚠️ 處理音檔發生錯誤: {e}")
        return False
            
    # 下載高音質 ZIP
    zip_download_url = get_official_download_info(true_uuid, "sound-effects")
    
    # ✅ 補上這兩行：攔截死亡代碼並往上回報
    if zip_download_url == "FAIR_USE_LIMIT_TRIGGERED": 
        return "FAIR_USE_LIMIT_TRIGGERED"
        
    if zip_download_url == "AUTH_FAILED": return "AUTH_FAILED" 
    if not zip_download_url: return False
        
    print("   📦 正在下載官方授權 ZIP...")
    cookie_str = get_envato_cookie()
    headers = {"Cookie": cookie_str, "User-Agent": "Mozilla/5.0"}
    zip_res = requests.get(zip_download_url, headers=headers, timeout=30)
    
    if zip_res.status_code != 200: return False

    raw_zip_path = os.path.join(AUDIO_DIR, f"{item_id}.zip")
    with open(raw_zip_path, "wb") as f:
        f.write(zip_res.content)

    # 💡 改變 2：不解壓縮！只「偷看」ZIP 裡面有幾個不重複的音檔
    unique_basenames = set()
    with zipfile.ZipFile(raw_zip_path, 'r') as z:
        for file_info in z.infolist():
            filename_lower = file_info.filename.lower()
            if "__MACOSX" in filename_lower: continue
            
            # 只找 wav 和 mp3
            if filename_lower.endswith(('.wav', '.mp3')):
                # 只取檔名，不要副檔名 (例如 "impact_01.wav" -> "impact_01")
                base_name = os.path.splitext(os.path.basename(file_info.filename))[0].lower()
                unique_basenames.add(base_name)
                
    variation_count = len(unique_basenames)
    display_title = f"{title} (包內含 {variation_count} 個變體音檔)" if variation_count > 1 else title

    # 💡 改變 3：只寫入一筆資料，且檔案路徑指向 MP3 預覽檔
    cursor = conn.cursor()
    today = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    today_date = datetime.now().strftime("%Y-%m-%d")
    author = item.get("author", "未知")
    
    # 注意：id 直接使用原始 item_id，不再加 _0
    cursor.execute('''
        INSERT OR REPLACE INTO music (id, title, author, duration, bpm, tags, original_tags, file_path, download_date, category)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (item_id, display_title, author, int(real_preview_duration), "無", final_tags, original_tags_str, preview_file_path, today, "sfx"))
           
    cursor.execute('''
        INSERT INTO daily_logs (log_date, sfx_added) VALUES (?, 1)
        ON CONFLICT(log_date) DO UPDATE SET sfx_added = sfx_added + 1
    ''', (today_date,))

    conn.commit()
    success_msg = f"完成！已儲存輕量試聽檔，並保留 {variation_count} 個變體。"
    print(f"   ✅ {success_msg}")
    
    # 🆕 紀錄光榮勝利
    log_to_file(item_id, display_title, "sfx", "SUCCESS", success_msg)
    
    time.sleep(random.uniform(2.0, 4.0))
    return True

def process_music_items(items, conn):
    cursor = conn.cursor()
    download_count = 0
    
    for item in items:
        item_id = item.get("id") 
        true_uuid = item.get("itemUuid")
        title = item.get("title", "未命名").replace("/", "_").replace("\\", "_")
        bpm = str(item.get("bpm", "未知"))
        
        # 💡 1. 取得這首配樂的專屬網頁 URL
        item_url = item.get("itemUrl", "")
        
        cursor.execute('SELECT id FROM music WHERE id = ?', (item_id,))
        if cursor.fetchone():
            print(f"⏭️ [跳過] 資料庫已存在: {title}")
            continue
            
        print(f"⬇️ [VIP 官方下載中] {title} ...")
        
        # --- 處理輕量化 MP3 預覽檔 ---
        item_json_str = json.dumps(item)
        preview_url = ""
        clean_cdn_match = re.search(r'(https://public-assets\.content-platform\.envatousercontent\.com/[^"]+\.(?:m4a|mp3))', item_json_str)
        
        if clean_cdn_match:
            preview_url = clean_cdn_match.group(1)
        else:
            music_variants = item.get("musicVariants")
            if music_variants and music_variants.get("mainTrack"):
                preview_url = music_variants["mainTrack"].get("audioSourceUrl", {}).get("mp3", "")
                
        if not preview_url:
            preview_url = item.get("audioSourceUrl", "") if isinstance(item.get("audioSourceUrl"), str) else ""

        preview_file_path = os.path.join(AUDIO_DIR, f"{item_id}_preview.mp3")
        if preview_url:
            print("   📥 正在獲取配樂 MP3 預覽檔...")
            try:
                preview_res = requests.get(preview_url, timeout=10)
                with open(preview_file_path, "wb") as f:
                    f.write(preview_res.content)
            except Exception as e:
                print(f"   ⚠️ 預覽檔下載失敗: {e}")
        
        # --- 下載官方高音質 ZIP 包 ---
        zip_download_url = get_official_download_info(true_uuid, "music")

        if zip_download_url == "FAIR_USE_LIMIT_TRIGGERED":
           return "FAIR_USE_LIMIT_TRIGGERED"
        if zip_download_url == "AUTH_FAILED": break
        
        if not zip_download_url:
            print(f"⚠️ 無法取得 {title} 的官方授權連結，可能 Cookie 已過期。")
            continue

        file_name = f"{item_id}_{title}.zip"
        saved_path = download_audio_file(zip_download_url, file_name)
        
        if saved_path:
            author = item.get("author", "未知")
            
            # 💡 2. 深入專屬網頁提取真實標籤 (跟音效使用一樣的函式)
            print("   🔍 正在深入配樂專屬網頁提取真實標籤...")
            original_tags_str = fetch_real_tags_from_detail_page(item_url)
            print(f"   🏷️ [Envato官方標籤] {original_tags_str[:150]}")
            
            print(f"   🧠 [AI 貼標籤] 正在為 {title} 分析情境...")
            ai_tags = generate_smart_tags(title, bpm)
            
            # 計算配樂秒數
            try:
                if os.path.exists(preview_file_path):
                    audio_data = AudioSegment.from_file(preview_file_path)
                    real_duration = int(len(audio_data) / 1000)
                else:
                    real_duration = 0
            except Exception:
                real_duration = 0
                
            today = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            today_date = datetime.now().strftime("%Y-%m-%d")
            
            # 💡 3. 將 original_tags 補上資料庫的 INSERT 語法中
            cursor.execute('''
                INSERT INTO music (id, title, author, duration, bpm, tags, original_tags, file_path, download_date, category)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (item_id, title, author, real_duration, bpm, ai_tags, original_tags_str, preview_file_path, today, "music"))
            
            cursor.execute('''
                INSERT INTO daily_logs (log_date, music_added) VALUES (?, 1)
                ON CONFLICT(log_date) DO UPDATE SET music_added = music_added + 1
            ''', (today_date,))

            conn.commit()
            
            log_to_file(item_id, title, "music", "SUCCESS", "高音質配樂下載與 AI 標籤分析完成")
            
            download_count += 1
            time.sleep(random.uniform(3.0, 6.0))
            
    return download_count

# ==========================================
# 5. 主程式入口 (Try-Finally 金剛不壞、精確打擊版)
# ==========================================
if __name__ == "__main__":
    LOCK_FILE = os.path.join(BASE_DIR, "worker.lock")
    
    if os.path.exists(LOCK_FILE):
        print("\n🚨 [拒絕啟動] 偵測到另一個下載任務正在執行中！")
        print("💡 為了避免資料庫損壞與防封鎖，同一時間只允許一個爬蟲運作。")
        sys.exit(1) 
        
    with open(LOCK_FILE, "w") as f:
        f.write(str(os.getpid()))

    try:
        parser = argparse.ArgumentParser(description="Envato 素材自動化抓取腳本")
        parser.add_argument("--target", choices=["music", "sfx"], help="指定要抓取的類別 (music 或 sfx)")
        parser.add_argument("--limit", type=int, default=24, help="設定本次要成功抓取的數量 (預設: 24)")
        parser.add_argument("--max-duration", type=int, default=0, help="限制下載的最長秒數 (例如 15 代表只抓 15 秒內的，0 代表不限制)")
        
        # 🆕 新增指令：允許手動直接指派關鍵字
        parser.add_argument("--keyword", type=str, default="", help="直接指定本次要抓取的英文關鍵字 (例如 click, magic)")
        
        args = parser.parse_args()

        clean_old_logs(days=30)  # 🆕 啟動前先檢查並清理 30 天前的舊日誌
        db_conn = init_db()
        print("✅ 系統初始化與資料庫連線完成。")
        
        # 1. 決定目標類別
        if args.target:
            target_category = "music" if args.target == "music" else "sfx"
            category_name = "配樂" if target_category == "music" else "音效"
            print(f"🤖 接收到面板指令：強制執行【{category_name}】抓取任務。")
        else:
            print("\n" + "="*45)
            print("🎬 Luck Mesh 內部素材抓取系統")
            print("  [1] 🎵 抓取配樂 (Music) - 文字通靈模式")
            print("  [2] 🔊 抓取音效 (SFX)   - AI 試聽切片模式")
            print("="*45)
            user_choice = input("👉 請選擇本次要執行的任務 (輸入 1 或 2): ").strip()
            target_category = "sfx" if user_choice == "2" else "music"
            category_name = "音效" if target_category == "sfx" else "配樂"
        
        # 2. 確定「搜尋關鍵字序列」
        search_keywords_queue = []
        
        # 情況 A：如果使用者在指令中直接指定了關鍵字，直接精準打擊！
        if args.keyword:
            # 支援用逗號輸入多個關鍵字，例如 --keyword click,magic
            search_keywords_queue = [k.strip().lower() for k in args.keyword.split(",") if k.strip()]
            print(f"🎯 [精準打擊模式] 收到指定搜尋字: {search_keywords_queue}")
        else:
            # 情況 B：讀取 config.json 看看有沒有自訂字庫
            config_path = os.path.join(BASE_DIR, "config.json")
            if os.path.exists(config_path):
                try:
                    with open(config_path, "r", encoding="utf-8") as f:
                        cfg = json.load(f)
                        human_keys = cfg.get("human_keywords", [])
                        if human_keys:
                            # 💡 魔法：隨機打亂（Shuffle）清單順序，確保每次執行順序都不同！
                            search_keywords_queue = [k.strip().lower() for k in human_keys if k.strip()]
                            random.shuffle(search_keywords_queue)
                            print(f"👥 [字庫模式] 載入人類自訂字庫，已打亂順序：{search_keywords_queue}")
                except Exception as e:
                    print(f"⚠️ 讀取自訂字庫失敗: {e}")
            
            # 情況 C：如果前面都落空，啟動 AI 通靈保底
            if not search_keywords_queue:
                print("\n🧠 [AI 思考中] 正在為您生成隨機搜尋策略...")
                target_keyword = generate_daily_keyword()
                search_keywords_queue = [target_keyword]
                print(f"🎯 今日 AI 決定搜尋的【{category_name}】關鍵字是: 【{target_keyword}】\n")

        # 3. 展開多關鍵字接力抓取任務
        TARGET_QUOTA = args.limit
        success_count = 0
        
        # 🆕 初始化進度檔
        update_progress(0, TARGET_QUOTA, "running")
        
        for active_keyword in search_keywords_queue:
            if success_count >= TARGET_QUOTA:
                break
                
            print(f"\n🚀 [開始抓取] 目前關鍵字: 【{active_keyword}】 (進度: {success_count}/{TARGET_QUOTA})")
            current_page = 1
            consecutive_existed_count = 0 # 紀錄連續跳過的數量，用來判斷這個字是不是「乾涸」了
            
            while success_count < TARGET_QUOTA:
                print(f"🔍 正在索取【{active_keyword}】的第 {current_page} 頁資料...")
                items = search_envato_items(target_category, active_keyword, filters={}, page=current_page)

                # ✅ 加上這段：一接收到死亡代碼，立刻終止整個程式
                if items == "API_BLOCKED":
                    print("\n🛑=================================================🛑")
                    print("🛑 偵測到 Envato 官方 API 阻擋或網路異常，強制中止任務！")
                    print("🛑 避免帳號受損，請檢查 Cookie 或稍後再試。")
                    print("🛑=================================================🛑\n")
                    sys.exit(1)
                
                if not items:
                    print(f"🏁 官方已經沒有更多關於【{active_keyword}】的素材了，切換下一個關鍵字。")
                    break
                
                page_all_existed = True # 旗標：如果這一頁 100% 都是已下載的，代表這個字我們抓得差不多了！
                
                for item in items:
                    if success_count >= TARGET_QUOTA:
                        break
                        
                    # 判斷是否為重複資料
                    item_id = item.get("id")
                    cursor = db_conn.cursor()
                    
                    if target_category == "music":
                        cursor.execute('SELECT id FROM music WHERE id = ?', (item_id,))
                    else:
                        cursor.execute('SELECT id FROM music WHERE id = ?', (f"{item_id}_0",))
                        
                    if cursor.fetchone():
                        consecutive_existed_count += 1
                        continue # 重複了，直接跳過比對與下載，不花費任何頻寬與 API！
                    
                    # 走到這裡，代表發現了資料庫沒有的新素材！
                    page_all_existed = False
                    consecutive_existed_count = 0 # 重設連續跳過計數
                    
                    # 檢查秒數過濾 ( args.max_duration )
                    if args.max_duration > 0:
                        item_duration = item.get("duration") or 0
                        if not item_duration:
                            music_variants = item.get("musicVariants")
                            if music_variants:
                                item_duration = music_variants.get("mainTrack", {}).get("lengthInSeconds", 0)
                        
                        if item_duration > args.max_duration:
                            print(f"   ⏭️ [長度過濾] {item.get('title')} 長度 {item_duration} 秒超標，跳過。")
                    
                    # 執行下載與 AI 聽覺/文字標籤
                    if target_category == "music":
                        status = process_music_items([item], db_conn)
                        if isinstance(status, int) and status > 0:
                            success_count += 1
                            update_progress(success_count, TARGET_QUOTA, "running")
                    else:
                        status = process_sfx_item(item, db_conn)
                        if status is True:
                            success_count += 1
                            update_progress(success_count, TARGET_QUOTA, "running")

                    # 🚨 接收死亡代碼：強制拔插頭！
                    if status == "FAIR_USE_LIMIT_TRIGGERED":
                        print("\n🛑=================================================🛑")
                        print("🛑 系統已強制啟動煞車機制，中斷所有排程！")
                        print("🛑 為了保護帳號安全，請等待 24 小時後再重新登入執行。")
                        print("🛑=================================================🛑\n")
                        sys.exit(1) # 強制關閉整個腳本
                        
                    elif status == "AUTH_FAILED":
                        print("\n🛑 [任務強制中斷] 偵測到 Cookie 失效，已停止後續抓取！")
                        success_count = TARGET_QUOTA
                        break
                        
                    elif status == "FILTERED":
                        continue

                # 💡 智慧防枯竭機制：如果一整頁全都是重複資料，或者連續跳過超過 24 個素材，
                # 說明這個關鍵字我們在資料庫裡已經飽和了！沒必要繼續往後翻頁比對。
                if page_all_existed or consecutive_existed_count >= 24:
                    print(f"💡 【{active_keyword}】在本地資料庫似乎已達飽和狀態，自動切換至下一個關鍵字！")
                    break
                    
                current_page += 1
                if current_page > 10:  
                    print("⚠️ 已達到單一關鍵字最大安全翻頁限制 (10 頁)，切換下一個關鍵字。")
                    break
                    
        print(f"\n🎉 任務結束！本次共成功補湊並寫入 {success_count} 個全新素材。")
        db_conn.close()

    finally:
        if os.path.exists(LOCK_FILE):
            os.remove(LOCK_FILE)
            print("🔓 任務結束，已釋放系統鎖定。")
        
        # 🆕 標記任務已完成，清除或更新進度檔狀態
        update_progress(0, 0, "idle")