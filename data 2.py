"""
data.py — 遊戲靜態資料表（Phase 3：網頁版資料 100% 移植）
================================================================
以下資料直接從 ac_v22.html 的原始 JS 資料結構轉譯而來，
確保 Python 版與網頁版數值/文案一致：
  - TALENTS               ← const TALENTS (I 天賦樹)
  - WEAPONS                ← G.weapons
  - MARKET_ITEMS           ← openMarket() 內的 items[]（霓虹市集）
  - BLACK_MARKET_ITEMS     ← _v20BlackMarketItems（狸貓黑市 · 違禁品）
  - SOUL_CARD_POOL         ← 聖樹魂卡系統的女神/守護卡池
  - 建造/羈押相關材料常數  ← G.materials 建材扣除邏輯
"""

TALENTS = [
    {"id": "vampire", "icon": "🩸", "name": "狂暴吸血", "max_lv": 5,
     "desc": "每次攻擊額外恢復生命。每級+4%吸血率"},
    {"id": "gravity", "icon": "💥", "name": "重力碎地", "max_lv": 5,
     "desc": "靈魂爆裂傷害+15，範圍+1m。每級疊加"},
    {"id": "armor", "icon": "🛡️", "name": "鋼鐵皮膚", "max_lv": 5,
     "desc": "每級HP上限+10，受傷減免+2%"},
    {"id": "speed", "icon": "⚡", "name": "鬼魅疾步", "max_lv": 5,
     "desc": "移動速度+10%每級，攻速小幅提升"},
]

WEAPONS = [
    {"id": "axe", "name": "粗糙鐵戰斧", "icon": "⚔️", "dmg": 0, "cost": 0,
     "desc": "初始武器", "owned": True},
    {"id": "scythe", "name": "深淵吸血巨鐮", "icon": "🩸", "dmg": 25, "cost": 600,
     "desc": "攻擊+25 吸血+15%", "owned": False},
    {"id": "hammer", "name": "重力毀滅鎚", "icon": "🔨", "dmg": 40, "cost": 900,
     "desc": "攻擊+40 爆裂範圍+2m", "owned": False},
    {"id": "blade", "name": "幽靈裂刃", "icon": "🗡️", "dmg": 18, "cost": 700,
     "desc": "攻擊+18 速度+30%", "owned": False},
    {"id": "staff", "name": "虛空法杖", "icon": "🪄", "dmg": 15, "cost": 800,
     "desc": "攻擊+15 技能傷害+50%", "owned": False},
    {"id": "cannon", "name": "末日砲擊砲", "icon": "💣", "dmg": 60, "cost": 1400,
     "desc": "攻擊+60 僅遠距離", "owned": False},
]

# 霓虹市集（合法消耗品，無盤查風險）
MARKET_ITEMS = [
    {"id": "medkit", "name": "急救包 (+45 HP)", "price": 55},
    {"id": "morphine", "name": "嗎啡止痛劑 (HP滿)", "price": 98},
    {"id": "soul_crystal", "name": "靈魂水晶 (SP滿)", "price": 118},
    {"id": "adrenaline", "name": "合成腎上腺素 (速度+)", "price": 80},
    {"id": "intel", "name": "傭兵情報 (+40 XP)", "price": 140},
    {"id": "gang_pass", "name": "黑市通行證", "price": 330},
    {"id": "chip", "name": "強化晶片 (攻擊+永久)", "price": 520},
    {"id": "armor_block", "name": "護甲強化塊 (HP上限+10)", "price": 400},
]

# 狸貓黑市（違禁品 · 持有時進入 NPC 視野會觸發盤查羈押）
BLACK_MARKET_ITEMS = [
    {"id": "geneDrug", "icon": "🧬", "name": "基因藥劑", "price": 800,
     "desc": "永久強化基因：最大HP+50，但盾值上限-20。效果立即生效且不可逆。",
     "warn": "⚠ 違禁管制品 · 進入 NPC 視野將觸發盤查",
     "consumable": False, "contraband": True, "stackable": False},
    {"id": "overloadChip", "icon": "⚡", "name": "過載晶片", "price": 1200,
     "desc": "60秒內射速翻倍，但每秒持續消耗2點護盾。護盾歸零後強制停止效果。",
     "warn": "⚠ 違禁品 · 危險性極高 · 盾耗盡即失效",
     "consumable": True, "contraband": True, "stackable": False},
    {"id": "alchemyGrenade", "icon": "💣", "name": "鍊金雷", "price": 400,
     "desc": "爆炸半徑80，傷害300，並對命中目標施加物理擊退（力度45）。可多顆攜帶。",
     "warn": "⚠ 違禁爆裂物 · 嚴禁攜帶入境",
     "consumable": True, "contraband": True, "stackable": True},
]

# 聖樹魂卡卡池
SOUL_CARD_POOL = [
    {"id": "sc_time_aurora", "name": "時空女神·奧蘿拉", "rarity": "傳說", "icon": "🌌",
     "type": "時空魂卡", "passive": "時空加護", "atk": 30, "def": 25, "spd": 20},
    {"id": "sc_time_stella", "name": "時空女神·史緹拉", "rarity": "史詩", "icon": "⭐",
     "type": "時空魂卡", "passive": "星力共鳴", "atk": 25, "def": 15, "spd": 15},
    {"id": "sc_time_luna", "name": "時空女神·路娜", "rarity": "稀有", "icon": "🌙",
     "type": "時空魂卡", "passive": "月光庇護", "atk": 10, "def": 20, "spd": 10},
    {"id": "sc_roland", "name": "聖騎士長·羅蘭卡", "rarity": "稀有", "icon": "⚔️",
     "type": "聖騎士魂卡", "passive": "光輝解禁", "atk": 28, "def": 22, "spd": 12},
    {"id": "sc_bunny", "name": "守護萌兔卡", "rarity": "普通", "icon": "🐰",
     "type": "守護魂卡", "passive": "疾風步伐", "atk": 5, "def": 8, "spd": 18},
]

# 建材扣除邏輯（G.materials）
SAFEHOUSE_BUILD_COST_MATERIALS = 40
TURRET_BUILD_COST_MATERIALS = 25
JAIL_RESCUE_MATERIALS = 5           # 0星通緝隊友靠近門 [E] 耗5建材可提早解鎖

DETAIN_GOLD_LOSS_RATIO = 0.4        # 羈押時金幣沒收比例（原 40%）


def find_by_id(collection, item_id):
    for item in collection:
        if item["id"] == item_id:
            return item
    return None
