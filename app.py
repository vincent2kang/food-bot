import math
import random
import json
import os
from datetime import datetime
from flask import Flask, request, abort
from linebot import LineBotApi, WebhookHandler
from linebot.exceptions import InvalidSignatureError
from linebot.models import (
    MessageEvent, TextMessage, TextSendMessage, LocationMessage, 
    QuickReply, QuickReplyButton, MessageAction, LocationAction,
    FlexSendMessage, BubbleContainer, BoxComponent, TextComponent, 
    ButtonComponent, URIAction
)

app = Flask(__name__)

# --- 基礎設定 (資安升級版) ---
# 從 Render 的 Environment Variables 讀取設定
# 這樣你的 Token 就不會暴露在 GitHub 的公開程式碼中
CHANNEL_ACCESS_TOKEN = os.getenv('LINE_CHANNEL_ACCESS_TOKEN')
CHANNEL_SECRET = os.getenv('LINE_CHANNEL_SECRET')

# 若在本地執行且沒設定環境變數，這會報錯提醒你
if not CHANNEL_ACCESS_TOKEN or not CHANNEL_SECRET:
    print("⚠️ 警告：找不到 LINE Channel 設定，請確認環境變數已設定！")

line_bot_api = LineBotApi(CHANNEL_ACCESS_TOKEN)
handler = WebhookHandler(CHANNEL_SECRET)

DB_FILE = 'meishi.json'

def load_data():
    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
        except: return []
    return []

def save_data(data):
    with open(DB_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=4)

food_storage = load_data()
user_states = {}

# --- 工具函式 (保持不變) ---
def get_distance(lat1, lon1, lat2, lon2):
    R = 6371.0 
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat/2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon/2)**2
    return 2 * R * math.asin(math.sqrt(a))

def create_food_card(food, dist=None):
    color_map = {
        "早餐": "#FFD700", "午餐": "#FF8C00", "晚餐": "#FF4500", 
        "早午餐": "#ADFF2F", "午晚餐": "#E9967A", "飲料": "#00BFFF", 
        "甜點": "#FF69B4", "宵夜": "#483D8B", "全天候": "#20B2AA"
    }
    tag_color = color_map.get(food.get('category'), "#666666")
    dist_info = f"📍 距離約 {dist:.1f} km" if dist is not None else f"💰 {food.get('price', '未設定')}"
    return BubbleContainer(
        body=BoxComponent(layout='vertical', contents=[
            TextComponent(text=food.get('category', '未知'), size='xs', color=tag_color, weight='bold'),
            TextComponent(text=food.get('name', '未命名'), weight='bold', size='xl', margin='md'),
            BoxComponent(layout='vertical', margin='lg', spacing='sm', contents=[
                BoxComponent(layout='baseline', spacing='sm', contents=[TextComponent(text=dist_info, size='sm', color='#666666')]),
                TextComponent(text=f"💬 {food.get('note', '無備註')}", size='xs', color='#999999', wrap=True)
            ])
        ]),
        footer=BoxComponent(layout='vertical', contents=[
            ButtonComponent(action=URIAction(label='Google 地圖導航', uri=f"https://www.google.com/maps/dir/?api=1&destination={food['lat']},{food['lon']}"), style='primary', color='#06C755')
        ])
    )

def get_category_qr():
    categories = ["🍳 早餐", "🍱 午餐", "🍲 晚餐", "🥪 早午餐", "🌆 午晚餐", "🥤 飲料", "🍰 甜點", "🌙 宵夜", "🌟 全天候"]
    return QuickReply(items=[QuickReplyButton(action=MessageAction(label=c, text=c)) for c in categories])

def get_price_qr():
    prices = ["🪙 銅板價", "💵 日常吃", "💰 小聚餐", "💎 奢華大餐"]
    return QuickReply(items=[QuickReplyButton(action=MessageAction(label=p, text=p)) for p in prices])

# --- 核心邏輯 ---
@app.route("/callback", methods=['POST'])
def callback():
    signature = request.headers.get('X-Line-Signature', '')
    body = request.get_data(as_text=True)
    try: handler.handle(body, signature)
    except InvalidSignatureError: abort(400)
    return 'OK'

@handler.add(MessageEvent, message=TextMessage)
def handle_message(event):
    user_id = event.source.user_id
    user_msg = event.message.text
    if user_id not in user_states: user_states[user_id] = {}
    
    if user_msg == "新增餐廳":
        user_states[user_id] = {'mode': 'add'}
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="📍 請問這家店的性質是？", quick_reply=get_category_qr()))
    
    elif user_msg == "附近":
        user_states[user_id] = {'mode': 'check'}
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="🧭 想找哪種性質的收藏？", quick_reply=get_category_qr()))

    elif user_msg == "幫我決定":
        user_states[user_id] = {'mode': 'decide'}
        line_bot_api.reply_message(event.reply_token, TextSendMessage(
            text="🎲 餓了嗎？想抽正餐還是甜點飲料？",
            quick_reply=QuickReply(items=[
                QuickReplyButton(action=MessageAction(label="🍱 我要吃正餐", text="決定_正餐")),
                QuickReplyButton(action=MessageAction(label="🍰 甜點/飲料", text="決定_甜點")),
                QuickReplyButton(action=MessageAction(label="🎲 完全隨機", text="決定_完全隨機"))
            ])
        ))

    elif user_msg in ["決定_正餐", "決定_甜點"]:
        user_states[user_id]['sub_target'] = user_msg
        line_bot_api.reply_message(event.reply_token, TextSendMessage(
            text="好的！那要考慮哪些篩選條件？",
            quick_reply=QuickReply(items=[
                QuickReplyButton(action=MessageAction(label="💰 依預算抽", text="篩選_價格")),
                QuickReplyButton(action=MessageAction(label="🕒 依時間抽", text="篩選_時間")),
                QuickReplyButton(action=MessageAction(label="⚖️ 預算+時間", text="篩選_價格時間"))
            ])
        ))

    elif user_msg in ["篩選_價格", "篩選_價格時間"]:
        user_states[user_id]['sub_mode'] = user_msg
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="預算範圍？", quick_reply=get_price_qr()))

    elif user_msg == "篩選_時間":
        user_states[user_id]['sub_mode'] = user_msg
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="請傳送位置，我會根據目前時段幫你挑選！", quick_reply=QuickReply(items=[QuickReplyButton(action=LocationAction(label="📍 開啟地圖"))])))

    elif user_msg == "決定_完全隨機":
        if not food_storage: line_bot_api.reply_message(event.reply_token, TextSendMessage(text="名單空空！"))
        else:
            chosen = random.choice(food_storage)
            line_bot_api.reply_message(event.reply_token, [TextSendMessage(text="🎲 沒時間解釋了，去吃這家："), FlexSendMessage(alt_text="結果", contents=create_food_card(chosen))])
        user_states[user_id] = {}

    elif user_msg in ["🍳 早餐", "🍱 午餐", "🍲 晚餐", "🥪 早午餐", "🌆 午晚餐", "🥤 飲料", "🍰 甜點", "🌙 宵夜", "🌟 全天候"]:
        mode = user_states[user_id].get('mode')
        if mode in ['add', 'check']:
            user_states[user_id]['category'] = user_msg.split(" ")[1]
            if mode == 'add':
                line_bot_api.reply_message(event.reply_token, TextSendMessage(text="那預算呢？", quick_reply=get_price_qr()))
            else:
                line_bot_api.reply_message(event.reply_token, TextSendMessage(text="最後請傳送位置進行雷達掃描！", quick_reply=QuickReply(items=[QuickReplyButton(action=LocationAction(label="📍 定位"))])))

    elif user_msg in ["🪙 銅板價", "💵 日常吃", "💰 小聚餐", "💎 奢華大餐"]:
        if user_states[user_id].get('mode') in ['add', 'decide']:
            user_states[user_id]['price'] = user_msg.split(" ")[1]
            line_bot_api.reply_message(event.reply_token, TextSendMessage(text="最後一步：請傳送「位置」！", quick_reply=QuickReply(items=[QuickReplyButton(action=LocationAction(label="📍 開啟地圖"))])))

    elif user_states[user_id].get('waiting_note'):
        new_food = user_states[user_id]['pending_food']
        final_note = "無" if user_msg == "跳過" else user_msg
        new_food['note'] = final_note
        food_storage.append(new_food); save_data(food_storage)
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text=f"✅ 收錄成功！")); user_states[user_id] = {}

    elif user_msg == "查看名單":
        if not food_storage: line_bot_api.reply_message(event.reply_token, TextSendMessage(text="名單空空！"))
        else:
            bubbles = [create_food_card(f) for f in food_storage[-10:]]
            line_bot_api.reply_message(event.reply_token, FlexSendMessage(alt_text="名單", contents={'type': 'carousel', 'contents': bubbles}))
    elif user_msg == "清空名單":
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="確定清空？", quick_reply=QuickReply(items=[QuickReplyButton(action=MessageAction(label="確定", text="確認清空")), QuickReplyButton(action=MessageAction(label="取消", text="取消清空"))])))
    elif user_msg == "確認清空":
        food_storage.clear(); save_data(food_storage)
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="🗑️ 已清空！"))
    elif user_msg == "查看成就":
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text=f"🏆 目前已收藏 {len(food_storage)} 家！"))

@handler.add(MessageEvent, message=LocationMessage)
def handle_location(event):
    user_id = event.source.user_id
    lat, lon = event.message.latitude, event.message.longitude
    name = event.message.title or "這家好店"
    state = user_states.get(user_id, {})
    mode = state.get('mode')

    if mode == 'add':
        user_states[user_id]['pending_food'] = {"name": name, "lat": lat, "lon": lon, "category": state['category'], "price": state['price']}
        user_states[user_id]['waiting_note'] = True
        line_bot_api.reply_message(event.reply_token, TextSendMessage(text="最後請輸入備註或點選跳過", quick_reply=QuickReply(items=[QuickReplyButton(action=MessageAction(label="跳過", text="跳過"))])))
    
    elif mode == 'check':
        cat = state.get('category')
        matches = [f for f in food_storage if get_distance(lat, lon, f['lat'], f['lon']) < 2.0 and f['category'] == cat]
        if matches:
            bubbles = [create_food_card(f, get_distance(lat, lon, f['lat'], f['lon'])) for f in matches[:10]]
            line_bot_api.reply_message(event.reply_token, FlexSendMessage(alt_text="掃描結果", contents={'type': 'carousel', 'contents': bubbles}))
        else:
            gmaps_url = f"https://www.google.com/maps/search/?api=1&query={lat},{lon}+{cat}"
            line_bot_api.reply_message(event.reply_token, TextSendMessage(text=f"附近沒存過【{cat}】喔！用 Google 找：\n{gmaps_url}"))
        user_states[user_id] = {}

    elif mode == 'decide':
        sub_target = state.get('sub_target')
        sub_mode = state.get('sub_mode')
        nearby_all = [f for f in food_storage if get_distance(lat, lon, f['lat'], f['lon']) < 2.0]
        
        meal_cats = ["全天候", "早餐", "午餐", "晚餐", "早午餐", "午晚餐", "宵夜"]
        snack_cats = ["甜點", "飲料", "全天候"]
        target_list = meal_cats if sub_target == "決定_正餐" else snack_cats

        if "價格" in sub_mode:
            pool = [f for f in nearby_all if f['category'] in target_list and f['price'] == state.get('price')]
        else:
            pool = [f for f in nearby_all if f['category'] in target_list]
        
        if pool:
            chosen = random.choice(pool)
            line_bot_api.reply_message(event.reply_token, [
                TextSendMessage(text=f"🎯 幫你從附近口袋名單精選了："),
                FlexSendMessage(alt_text="結果", contents=create_food_card(chosen, get_distance(lat, lon, chosen['lat'], chosen['lon'])))
            ])
        elif nearby_all:
            chosen = random.choice(nearby_all)
            line_bot_api.reply_message(event.reply_token, [
                TextSendMessage(text="💡 附近沒有完全符合條件的店，但這家也是你的收藏，要試試嗎？"),
                FlexSendMessage(alt_text="推薦", contents=create_food_card(chosen, get_distance(lat, lon, chosen['lat'], chosen['lon'])))
            ])
        else:
            gmaps_url = f"https://www.google.com/maps/search/?api=1&query={lat},{lon}+美食"
            line_bot_api.reply_message(event.reply_token, TextSendMessage(text=f"🍃 附近沒有你的收藏紀錄！\n點擊 Google 地圖看看吧：\n{gmaps_url}"))
        user_states[user_id] = {}

if __name__ == "__main__":
    # 在 Render 部署時，通訊埠通常由環境變數決定
    port = int(os.environ.get("PORT", 5000))
    app.run(host='0.0.0.0', port=port)