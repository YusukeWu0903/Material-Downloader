import os
import time
import json
from google import genai
from google.genai import types
from google.genai.errors import APIError

# ==========================================
# 1. 系統與模型設定 (2026 新版 Client 架構)
# ==========================================
# 這裡請替換成你的真實 API Key
GOOGLE_API_KEY = "AIzaSyAQoxWya2DnFag6-XtHK47VTo7384ZJr0M" 

# 🆕 新版架構：宣告專屬的 Client 物件
client = genai.Client(api_key=GOOGLE_API_KEY)

# 🏆 真實可用的免費模型輪替清單 (依優先順序)
AVAILABLE_MODELS = [
    "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3-flash",
    "gemini-2.5-flash"
]

# ==========================================
# 2. 音樂 (Music) 專用的純文字標籤生成 (升級：納入 BPM 聯想)
# ==========================================
def generate_smart_tags(title, bpm="未知"):
    """
    極速省 Token 模式：結合「標題」與「BPM 節奏」進行曲風情境推論 (Music 專用)
    """
    prompt = f"""
    你是一個專業的電影配樂分類專家。
    請根據這首音樂的檔名/標題：「{title}」，以及它的節奏速度「BPM：{bpm}」，推測其音樂風格與適用情境。
    
    💡 速度聯想指南（僅供參考）：
    - BPM 低於 80：通常適合平靜探索、憂傷、懸疑、空間氛圍。
    - BPM 80 ~ 120：通常適合城鎮安寧、輕鬆休閒、潛行、中等節奏戰鬥。
    - BPM 120 以上：通常適合熱血戰鬥、史詩對決、極速追逐。
    
    請直接給我 8 個最精準的「繁體中文」情境或曲風標籤，用逗號分隔，不要有任何其他廢話或括號。
    例如：史詩, 壯闊, 懸疑, 冒險, 決戰, 緊張, 電影感, 磅礡
    """
    try:
        response = client.models.generate_content(
            model='gemini-3.1-flash-lite',
            contents=prompt
        )
        return response.text.strip()
    except Exception as e:
        print(f"   ❌ [純文字分析失敗]: {e}")
        return "配樂, 綜合, 待分類"

# ==========================================
# 3. 音效 (SFX) 專用的 AI 聽覺大腦 (含自動備援)
# ==========================================
def generate_audio_tags(audio_file_path, title="未知音效", duration=0):
    """
    高階智慧對照聽覺模式：導入檔名與長度作為防呆線索
    """
    taxonomy_prompt_data = ""
    config_path = os.path.join("./Envato_Library", "config.json")
    
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
                # 讀取結構化的分類庫
                taxonomy = cfg.get("controlled_game_taxonomy", [])
                
                # 💡 智慧組裝：把整個分類庫轉成給 AI 看得懂的對照指南
                lines = []
                for cat in taxonomy:
                    lines.append(f"分類: {cat['category_name']}")
                    for tag in cat["tags"]:
                        lines.append(f"  - 標準標籤: 【{tag['preferred_zh']}】(別名對照: {', '.join(tag['aliases'])})")
                taxonomy_prompt_data = "\n".join(lines)
        except Exception as e:
            print(f"   ⚠️ 讀取結構化標籤庫失敗: {e}")
            
    # 如果讀取失敗，提供極簡保底
    if not taxonomy_prompt_data:
        taxonomy_prompt_data = "標準標籤: 【UI點擊】(別名: 按鈕點擊, Button Click, 決定音)\n標準標籤: 【系統警告】(別名: 報警音, Error Alert)\n標準標籤: 【等級提升】(別名: 升級, Level Up)"

    # 💡 重新設計強大的對照 Prompt
    # 💡 修正 Prompt：嚴格命令 AI 不准加上任何括號！
    prompt = f"""
    你是一位極度專業的遊戲聲音總監與音效設計師。請聆聽這段音效（已裁切為前 15 秒）。
    
    【🕵️‍♂️ 重要防呆線索】
    - 素材原始名稱：{title}
    - 原始總長度：{duration} 秒
    🚨 邏輯防呆警告：如果長度超過 10 秒，它【絕對不可能】是「UI點擊」、「武器揮砍」、「腳步聲」等短促音效！請優先從「環境底噪」、「科幻氛圍」、「機械運作」等長時長標籤中挑選。
    
    你的任務是為這段音效打上 6 ~ 8 個繁體中文標籤。
    
    🚨 標籤必須遵守以下「智慧同義詞對照」規則：
    
    1. 【標準分類對照】(2 ~ 3 個標籤)：
       請比對底下的「中英日同義詞分類庫」。不論這段聲音符合裡面的「標準標籤」還是「別名對照」，
       你都【必須且只能】輸出其對應的【首選標準標籤】名稱。
       ⚠️ 注意：請直接輸出乾淨的文字，絕對不要加上任何「【】」、「[]」或「()」等括號！
       
       【中英日同義詞分類庫】：
       {taxonomy_prompt_data}
       
    2. 【自由物理細節描述】(3 ~ 4 個標籤)：
       請自由發揮，描述該聲音的物理材質、音色或情緒特徵（例如：氣壓釋放, 八位元, 碎玻璃, 厚重, 機械感）。
       ⚠️ 注意：一樣不要帶有任何括號。
       
    請直接給我這 6 ~ 8 個繁體中文標籤，用逗號分隔，不要有任何其他說明、解釋或括號。
    正確範例格式：UI點擊, 介面轉場, 氣壓釋放, 電子合成, 未來感
    """
    
    uploaded_file = None
    
    try:
        print(f"   ☁️ [AI 聽覺] 正在上傳音檔至 Google 伺服器...")
        uploaded_file = client.files.upload(file=audio_file_path)
        
        for model_name in AVAILABLE_MODELS:
            try:
                print(f"   🧠 [AI 聽覺] 正在呼叫模型 {model_name} 進行分析...")
                response = client.models.generate_content(
                    model=model_name,
                    contents=[uploaded_file, prompt]
                )
                
                # 成功取得標籤，準備回傳
                result_tags = response.text.strip()
                
                # 💡 雙重保險：強制物理移除所有可能出現的括號字元
                result_tags = result_tags.replace("【", "").replace("】", "").replace("[", "").replace("]", "")
                
                print(f"   ✅ [AI 聽覺] 成功產出結構化標籤：{result_tags}")
                return result_tags
                
            except APIError as e:
                if e.code == 429:
                    print(f"   ⚠️ 模型 {model_name} 額度吃緊 (429)！準備切換...")
                    time.sleep(2)
                    continue
                else:
                    print(f"   ❌ 模型 {model_name} 發生 API 錯誤: {e.message}")
                    break
            except Exception as e:
                print(f"   ❌ 模型 {model_name} 發生未知錯誤: {e}")
                break 
                
        print("   ❌ 所有備用模型額度皆已耗盡！")
        return "音效, 待人工分類"
        
    except Exception as general_e:
        print(f"   ❌ 上傳或處理音檔時發生錯誤: {general_e}")
        return "音效, 待人工分類"
        
    finally:
        if uploaded_file:
            try:
                client.files.delete(name=uploaded_file.name)
                print("   🧹 [AI 聽覺] 雲端暫存音檔已自動銷毀。")
            except Exception as e:
                print(f"   ⚠️ 刪除雲端暫存檔失敗: {e}")

# ==========================================
# 4. 通用 AI 問答 (供 worker.py 呼叫)
# ==========================================
def ask_ai(prompt, temperature=1.0):
    """
    基礎文字通靈功能，用來生成隨機關鍵字等。
    支援調整 temperature (創意度)。
    """
    try:
        # 🆕 新版參數設定：使用 types.GenerateContentConfig
        config = types.GenerateContentConfig(temperature=temperature)
        
        response = client.models.generate_content(
            model='gemini-3.1-flash-lite',
            contents=prompt,
            config=config
        )
        return response.text.strip()
    except Exception as e:
        print(f"   ❌ [AI 通用問答失敗]: {e}")
        return ""