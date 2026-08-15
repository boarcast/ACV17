"""
save_system.py — 時空存檔（本地加密讀寫）
================================================================
使用 cryptography 套件的 Fernet 對稱加密（AES128-CBC + HMAC），
金鑰存放於本機 save.key（首次執行自動產生），存檔本體為加密後的
JSON blob，寫在 savegame.dat。

安全性說明（誠實揭露，避免過度承諾）：
  - 這是「本機檔案層級」的加密，防止一般使用者直接用文字編輯器
    打開存檔改數值，不是防止擁有金鑰檔案的人破解。
  - 金鑰與密文放在同一台機器上，嚴格來說只能防「隨手看」，
    不能防「蓄意逆向」；若要更高安全性需把金鑰移出本機（不在此範疇）。
"""
import json
import os

from cryptography.fernet import Fernet, InvalidToken

DEFAULT_SAVE_PATH = "savegame.dat"
DEFAULT_KEY_PATH = "save.key"


def _load_or_create_key(key_path):
    if os.path.exists(key_path):
        with open(key_path, "rb") as f:
            return f.read()
    key = Fernet.generate_key()
    with open(key_path, "wb") as f:
        f.write(key)
    return key


def gamestate_to_dict(gs):
    """把 GameState 物件轉成可序列化的 dict（只挑需要存檔的欄位）。"""
    return {
        "x": gs.x, "y": gs.y,
        "hp": gs.hp, "max_hp": gs.max_hp,
        "ammo": gs.ammo, "max_ammo": gs.max_ammo,
        "gold": gs.gold, "materials": gs.materials,
        "skill_points": gs.skill_points,
        "talent_lv": gs.talent_lv,
        "owned_weapons": list(gs.owned_weapons),
        "equipped_weapon": gs.equipped_weapon,
        "soul_cards": gs.soul_cards,
        "black_market_inventory": gs.black_market_inventory,
        "carrying_contraband": gs.carrying_contraband,
    }


def apply_dict_to_gamestate(gs, saved):
    """把讀檔回來的 dict 套用回 GameState 物件（就地修改）。"""
    gs.x = saved.get("x", gs.x)
    gs.y = saved.get("y", gs.y)
    gs.hp = saved.get("hp", gs.hp)
    gs.max_hp = saved.get("max_hp", gs.max_hp)
    gs.ammo = saved.get("ammo", gs.ammo)
    gs.max_ammo = saved.get("max_ammo", gs.max_ammo)
    gs.gold = saved.get("gold", gs.gold)
    gs.materials = saved.get("materials", gs.materials)
    gs.skill_points = saved.get("skill_points", gs.skill_points)
    gs.talent_lv = saved.get("talent_lv", gs.talent_lv)
    gs.owned_weapons = set(saved.get("owned_weapons", list(gs.owned_weapons)))
    gs.equipped_weapon = saved.get("equipped_weapon", gs.equipped_weapon)
    gs.soul_cards = saved.get("soul_cards", gs.soul_cards)
    gs.black_market_inventory = saved.get("black_market_inventory", gs.black_market_inventory)
    gs.carrying_contraband = saved.get("carrying_contraband", gs.carrying_contraband)
    return gs


def save_game(gs, save_path=DEFAULT_SAVE_PATH, key_path=DEFAULT_KEY_PATH):
    key = _load_or_create_key(key_path)
    fernet = Fernet(key)
    payload = json.dumps(gamestate_to_dict(gs), ensure_ascii=False).encode("utf-8")
    encrypted = fernet.encrypt(payload)
    with open(save_path, "wb") as f:
        f.write(encrypted)
    return True


def load_game(gs, save_path=DEFAULT_SAVE_PATH, key_path=DEFAULT_KEY_PATH):
    """成功回傳 (True, None)；失敗回傳 (False, 錯誤訊息)。找不到存檔不算錯誤，回傳 (False, 'no_save')。"""
    if not os.path.exists(save_path) or not os.path.exists(key_path):
        return False, "no_save"
    key = _load_or_create_key(key_path)
    fernet = Fernet(key)
    with open(save_path, "rb") as f:
        encrypted = f.read()
    try:
        payload = fernet.decrypt(encrypted)
    except InvalidToken:
        return False, "decrypt_failed"
    try:
        saved = json.loads(payload.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return False, "corrupt_data"
    apply_dict_to_gamestate(gs, saved)
    return True, None


def clear_save(save_path=DEFAULT_SAVE_PATH):
    if os.path.exists(save_path):
        os.remove(save_path)
        return True
    return False
