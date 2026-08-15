"""
ui_engine.py — 賽博戰術面板與介面快取器
==========================================
職責：
  - HUD（血條 / 彈藥 / 金幣 / 建材 / 天賦點）
  - [ 羈 押 中 ] 粉紅高亮警告框
  - I 天賦樹 / J 聖樹法典 / V 狸貓商店 三大可互動面板（滑鼠點擊購買/升級）
  - 事件紀錄 Log（addLog 對應）

效能防線（Surface Caching）：
  面板「未發生資料變動」時，絕不重新執行線條與幾何矩形計算。
  開啟視窗當下才建立一次靜態 Surface，之後每一幀只做低消耗的
  screen.blit(cached_surface, pos)。只有在購買/升級等資料異動時才呼叫
  mark_dirty() 觸發一次性重繪，把面板開啟時的效能損耗壓到趨近於零。
"""
import pygame
import math

import data

# ── 賽博龐克配色（碳晶深灰藍面板 + 螢光綠邊框 + 青色點綴）──────────────
COL_BG_PANEL    = (9, 13, 19, 236)
COL_BORDER      = (0, 255, 100, 90)
COL_BORDER_HI   = (0, 255, 120, 230)
COL_TITLE       = (170, 255, 190)
COL_TEXT        = (190, 220, 200)
COL_TEXT_DIM    = (95, 130, 110)
COL_TEXT_WARN   = (255, 120, 120)
COL_ACCENT_CY   = (0, 188, 212)
COL_HP_BG       = (45, 10, 14)
COL_HP_FILL     = (0, 255, 90)
COL_HP_LOW      = (255, 60, 70)
COL_DETAIN_PINK = (255, 60, 150)
COL_DETAIN_BG   = (18, 4, 14, 235)
COL_BTN_OK      = (0, 255, 100)
COL_BTN_DISABLED = (70, 80, 75)
COL_REMOTE_PLAYER = (0, 188, 212)

FONT_CACHE = {}


def _font(size, bold=False):
    key = (size, bold)
    if key not in FONT_CACHE:
        FONT_CACHE[key] = pygame.font.SysFont("Microsoft JhengHei,Arial", size, bold=bold)
    return FONT_CACHE[key]


# ── Surface 快取容器 ──────────────────────────────────────────────
class PanelCache:
    """
    單一面板的快取容器。dirty=True（資料變動 / 首次開啟）才呼叫 build_fn 重繪；
    其餘每一幀僅 blit()。build_fn(surf, data, buttons) 會把可點擊區塊
    以「面板本地座標」寫入 buttons list，供 UIEngine 做點擊命中判定。
    """
    def __init__(self, size, build_fn):
        self.size = size
        self.build_fn = build_fn
        self.surface = None
        self.buttons = []
        self.dirty = True

    def mark_dirty(self):
        self.dirty = True

    def get_surface(self, game_state):
        if self.dirty or self.surface is None:
            self.surface = pygame.Surface(self.size, pygame.SRCALPHA)
            self.buttons = []
            self.build_fn(self.surface, game_state, self.buttons)
            self.dirty = False
        return self.surface


def _draw_panel_frame(surf, title, subtitle=""):
    w, h = surf.get_size()
    surf.fill(COL_BG_PANEL)
    pygame.draw.rect(surf, COL_BORDER_HI, (0, 0, w, h), 2)
    pygame.draw.rect(surf, COL_BORDER, (4, 4, w - 8, h - 8), 1)
    surf.blit(_font(22, bold=True).render(title, True, COL_TITLE), (20, 16))
    if subtitle:
        surf.blit(_font(11).render(subtitle, True, COL_TEXT_DIM), (20, 44))
    pygame.draw.line(surf, COL_BORDER, (16, 60), (w - 16, 60), 1)


def _draw_button(surf, rect, label, enabled, buttons, action, action_id):
    col = COL_BTN_OK if enabled else COL_BTN_DISABLED
    pygame.draw.rect(surf, col, rect, 1)
    t = _font(12).render(label, True, col)
    surf.blit(t, (rect.x + (rect.w - t.get_width()) // 2, rect.y + (rect.h - t.get_height()) // 2))
    buttons.append({"rect": rect, "enabled": enabled, "action": action, "id": action_id})


# ── I 天賦樹（可升級，扣天賦點） ────────────────────────────────
def build_talent_panel(surf, gs, buttons):
    _draw_panel_frame(surf, "◆ 天賦樹", f"TALENT TREE · 剩餘天賦點 {gs.skill_points} SP")
    surf.blit(_font(12).render("[ I ] 關閉面板", True, COL_TEXT_DIM), (20, surf.get_height() - 28))
    for i, t in enumerate(data.TALENTS):
        x, y = 24 + (i % 2) * 270, 78 + (i // 2) * 100
        lv = gs.talent_lv.get(t["id"], 0)
        maxed = lv >= t["max_lv"]
        pygame.draw.rect(surf, COL_BORDER, (x, y, 250, 88), 1)
        surf.blit(_font(16).render(f"{t['icon']} {t['name']}", True, COL_TITLE), (x + 10, y + 8))
        desc_lines = [t["desc"][j:j + 22] for j in range(0, len(t["desc"]), 22)]
        for k, line in enumerate(desc_lines[:2]):
            surf.blit(_font(10).render(line, True, COL_TEXT_DIM), (x + 10, y + 32 + k * 14))
        surf.blit(_font(11).render(f"等級 {lv}/{t['max_lv']}", True, COL_TEXT), (x + 10, y + 62))
        btn_rect = pygame.Rect(x + 130, y + 58, 108, 22)
        enabled = (not maxed) and gs.skill_points >= 1
        label = "已滿等" if maxed else "投入 1 SP 升級"
        _draw_button(surf, btn_rect, label, enabled, buttons, "invest_talent", t["id"])


# ── J 聖樹法典（背包 / 魂卡 / 已購武器展示） ────────────────────
def build_codex_panel(surf, gs, buttons):
    _draw_panel_frame(surf, "◆ 聖樹法典", "CODEX · 武器 & 聖樹魂卡")
    surf.blit(_font(12).render("[ J ] 關閉面板", True, COL_TEXT_DIM), (20, surf.get_height() - 28))

    surf.blit(_font(13, bold=True).render("武器庫", True, COL_ACCENT_CY), (20, 68))
    for i, w in enumerate(data.WEAPONS):
        y = 90 + i * 30
        owned = w["id"] in gs.owned_weapons
        equipped = gs.equipped_weapon == w["id"]
        col = COL_TITLE if equipped else (COL_TEXT if owned else COL_TEXT_DIM)
        tag = "✓ 裝備中" if equipped else ("持有" if owned else f"{w['cost']}G 未購")
        line = f"{w['icon']} {w['name']}  —  {tag}"
        surf.blit(_font(12).render(line, True, col), (30, y))

    surf.blit(_font(13, bold=True).render("聖樹魂卡背包", True, COL_ACCENT_CY), (300, 68))
    if not gs.soul_cards:
        surf.blit(_font(11).render("尚未獲得任何魂卡", True, COL_TEXT_DIM), (310, 92))
    else:
        for i, cid in enumerate(gs.soul_cards):
            card = data.find_by_id(data.SOUL_CARD_POOL, cid)
            if not card:
                continue
            y = 90 + i * 26
            surf.blit(
                _font(12).render(f"{card['icon']} {card['name']} ({card['rarity']})", True, COL_TEXT),
                (310, y),
            )


# ── V 狸貓商店（黑市，可購買違禁品，觸發盤查風險） ──────────────
def build_shop_panel(surf, gs, buttons):
    _draw_panel_frame(surf, "◆ 狸貓商店", f"BLACK MARKET · 金幣 {gs.gold} G")
    surf.blit(_font(12).render("[ V ] 關閉面板", True, COL_TEXT_DIM), (20, surf.get_height() - 28))
    for i, item in enumerate(data.BLACK_MARKET_ITEMS):
        y = 70 + i * 84
        pygame.draw.rect(surf, COL_BORDER, (20, y, surf.get_width() - 40, 76), 1)
        surf.blit(_font(14, bold=True).render(f"{item['icon']} {item['name']}", True, COL_TEXT), (32, y + 8))
        surf.blit(_font(10).render(item["desc"][:40], True, COL_TEXT_DIM), (32, y + 30))
        surf.blit(_font(9).render(item["warn"], True, COL_TEXT_WARN), (32, y + 46))
        surf.blit(_font(12).render(f"◎ {item['price']} G", True, (212, 175, 55)), (32, y + 60))

        already_owned = (not item["stackable"]) and item["id"] in gs.black_market_inventory
        affordable = gs.gold >= item["price"]
        enabled = affordable and not already_owned
        label = "已持有" if already_owned else ("購 買" if affordable else "金幣不足")
        btn_rect = pygame.Rect(surf.get_width() - 130, y + 26, 100, 26)
        _draw_button(surf, btn_rect, label, enabled, buttons, "buy_black_market", item["id"])


PANEL_DEFS = {
    "talent": {"size": (560, 300), "build": build_talent_panel},
    "codex":  {"size": (560, 260), "build": build_codex_panel},
    "shop":   {"size": (560, 320), "build": build_shop_panel},
}


class UIEngine:
    """管理面板開關、Surface 快取繪製、滑鼠點擊命中判定，以及事件 Log。"""

    def __init__(self):
        self.open_panels = set()
        self.caches = {name: PanelCache(cfg["size"], cfg["build"]) for name, cfg in PANEL_DEFS.items()}
        self._panel_screen_rects = {}   # name -> pygame.Rect（用於點擊命中換算）
        self.log_lines = []             # addLog 對應：(text, color, expire_tick)

    def toggle(self, name):
        if name in self.open_panels:
            self.open_panels.discard(name)
        else:
            self.open_panels.add(name)
            self.caches[name].mark_dirty()

    def close_all(self):
        self.open_panels.clear()

    def any_open(self):
        return len(self.open_panels) > 0

    def mark_dirty(self, name):
        if name in self.caches:
            self.caches[name].mark_dirty()

    def add_log(self, text, color=COL_TEXT, ttl_ms=3500):
        self.log_lines.append([text, color, pygame.time.get_ticks() + ttl_ms])
        self.log_lines = self.log_lines[-6:]

    def draw(self, screen, game_state):
        self._draw_log(screen)
        if not self.open_panels:
            return
        sw, sh = screen.get_size()
        self._panel_screen_rects.clear()
        for name in self.open_panels:
            cache = self.caches[name]
            surf = cache.get_surface(game_state)  # dirty 時才重繪，其餘只回傳快取
            pos = ((sw - surf.get_width()) // 2, (sh - surf.get_height()) // 2)
            screen.blit(surf, pos)
            self._panel_screen_rects[name] = pygame.Rect(pos, surf.get_size())

    def _draw_log(self, screen):
        now = pygame.time.get_ticks()
        self.log_lines = [l for l in self.log_lines if l[2] > now]
        base_y = 16
        for text, color, _ in self.log_lines:
            t = _font(13).render(text, True, color)
            screen.blit(t, (24, base_y))
            base_y += 20

    def handle_click(self, pos, game_state, on_action):
        """滑鼠左鍵點擊：命中面板按鈕時呼叫 on_action(action, action_id)。"""
        for name in list(self.open_panels):
            rect = self._panel_screen_rects.get(name)
            if not rect or not rect.collidepoint(pos):
                continue
            local = (pos[0] - rect.x, pos[1] - rect.y)
            cache = self.caches[name]
            for btn in cache.buttons:
                if btn["enabled"] and btn["rect"].collidepoint(local):
                    on_action(btn["action"], btn["id"])
                    cache.mark_dirty()  # 資料異動，下一幀才重繪一次
                    return True
        return False


# ── HUD（每幀繪製，但只是簡單矩形/文字，成本極低）────────────────
def draw_hud(screen, gs):
    bar_w, bar_h = 240, 18
    x, y = 24, screen.get_height() - 76
    pygame.draw.rect(screen, COL_HP_BG, (x, y, bar_w, bar_h))
    ratio = max(0.0, gs.hp / gs.max_hp)
    fill_col = COL_HP_FILL if ratio > 0.3 else COL_HP_LOW
    pygame.draw.rect(screen, fill_col, (x, y, int(bar_w * ratio), bar_h))
    pygame.draw.rect(screen, COL_BORDER_HI, (x, y, bar_w, bar_h), 1)
    screen.blit(_font(13).render(f"HP {int(gs.hp)}/{gs.max_hp}", True, COL_TEXT), (x + 6, y - 18))

    ammo_txt = _font(15, bold=True).render(f"{gs.ammo} / {gs.max_ammo}", True, COL_ACCENT_CY)
    screen.blit(ammo_txt, (screen.get_width() - ammo_txt.get_width() - 24, y - 4))

    screen.blit(_font(13).render(f"💰 {gs.gold} G", True, (212, 175, 55)), (x, y + bar_h + 4))
    screen.blit(_font(13).render(f"🔧 建材 {gs.materials}", True, COL_ACCENT_CY), (x + 110, y + bar_h + 4))
    screen.blit(_font(13).render(f"✦ SP {gs.skill_points}", True, COL_TITLE), (x + 230, y + bar_h + 4))


def draw_detained_overlay(screen, remaining_sec, total_sec, gold_lost):
    sw, sh = screen.get_size()
    overlay = pygame.Surface((sw, sh), pygame.SRCALPHA)
    overlay.fill((0, 0, 0, 90))
    screen.blit(overlay, (0, 0))

    box_w, box_h = 380, 190
    bx, by = (sw - box_w) // 2, 60
    box = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
    box.fill(COL_DETAIN_BG)
    pygame.draw.rect(box, COL_DETAIN_PINK, (0, 0, box_w, box_h), 2)

    title = _font(22, bold=True).render("[ 羈 押 中 ]", True, COL_DETAIN_PINK)
    box.blit(title, ((box_w - title.get_width()) // 2, 14))
    box.blit(_font(11).render("DETAINED · PROCESSING", True, COL_TEXT_DIM), ((box_w - 140) // 2, 44))

    label = _font(12).render("釋放倒計時", True, COL_TEXT)
    box.blit(label, ((box_w - label.get_width()) // 2, 72))
    count = _font(34, bold=True).render(str(int(math.ceil(remaining_sec))), True, COL_DETAIN_PINK)
    box.blit(count, ((box_w - count.get_width()) // 2, 92))

    penalty = _font(11).render("► 移動 · 開火 · 傳送 已鎖定", True, COL_TEXT_DIM)
    box.blit(penalty, ((box_w - penalty.get_width()) // 2, 138))
    gold_txt = _font(11).render(f"► 金幣已沒收 {gold_lost} G（原 40%）", True, COL_TEXT_DIM)
    box.blit(gold_txt, ((box_w - gold_txt.get_width()) // 2, 156))

    screen.blit(box, (bx, by))


def draw_remote_player(screen, remote_player, camera_offset=(0, 0)):
    """繪製隊友（以 Lerp/Dead-Reckoning 後的 render_x/render_y 為準）。"""
    if not remote_player.online:
        return
    cx = remote_player.render_x - camera_offset[0]
    cy = remote_player.render_y - camera_offset[1]
    pygame.draw.circle(screen, COL_REMOTE_PLAYER, (int(cx), int(cy)), 13, 2)
    end = (cx + math.cos(remote_player.render_angle) * 24, cy + math.sin(remote_player.render_angle) * 24)
    pygame.draw.line(screen, COL_REMOTE_PLAYER, (cx, cy), end, 2)


def draw_room_list(screen, net):
    """
    局域網搜尋到的房間清單（即時清單，資料變動頻繁，故不走 Surface Caching，
    直接每幀繪製 —— 內容量小，成本可忽略，僅在連線畫面短暫顯示）。
    回傳 {ip: pygame.Rect}，供呼叫端做滑鼠點擊命中判定。
    """
    hosts = list(net.discovered_hosts.items())
    box_w, box_h = 420, 60 + max(1, len(hosts)) * 40
    x, y = (screen.get_width() - box_w) // 2, (screen.get_height() - box_h) // 2
    box = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
    box.fill(COL_BG_PANEL)
    pygame.draw.rect(box, COL_BORDER_HI, (0, 0, box_w, box_h), 2)
    title = _font(18, bold=True).render("◆ 局域網房間搜尋中...", True, COL_TITLE)
    box.blit(title, (20, 16))

    rects = {}
    if not hosts:
        box.blit(_font(12).render("尚未搜尋到房間，請確認房主已按 F5 開房", True, COL_TEXT_DIM), (20, 50))
    else:
        for i, (ip, info) in enumerate(hosts):
            ry = 54 + i * 40
            row_rect_local = pygame.Rect(20, ry, box_w - 40, 32)
            pygame.draw.rect(box, COL_BORDER, row_rect_local, 1)
            label = _font(13).render(f"{info['name']}  @ {ip}", True, COL_TEXT)
            box.blit(label, (row_rect_local.x + 10, row_rect_local.y + 8))
            rects[ip] = pygame.Rect(x + row_rect_local.x, y + row_rect_local.y, row_rect_local.w, row_rect_local.h)

    screen.blit(box, (x, y))
    hint = _font(11).render("點擊房間即可連線　·　按 ESC 取消搜尋", True, COL_TEXT_DIM)
    screen.blit(hint, (x, y + box_h + 6))
    return rects


def draw_net_status(screen, net):
    if net.role is None:
        txt = "[F5] 開房(Host)　[F6] 搜尋房間(Discover)"
        col = COL_TEXT_DIM
    elif net.connected:
        txt = f"● 已連線 ({net.role})"
        col = COL_BTN_OK
    else:
        txt = f"○ 等待連線中... ({net.role})"
        col = (255, 200, 60)
    t = _font(12).render(txt, True, col)
    screen.blit(t, (screen.get_width() - t.get_width() - 20, 16))

    if net.role == "client" and not net.connected and net.discovered_hosts:
        y = 40
        hint = _font(11).render("[F7] 連線至第一個搜尋到的房間：", True, COL_TEXT_DIM)
        screen.blit(hint, (screen.get_width() - hint.get_width() - 20, y))
        for ip, info in list(net.discovered_hosts.items())[:3]:
            y += 16
            line = _font(11).render(f"  {info['name']} @ {ip}", True, COL_ACCENT_CY)
            screen.blit(line, (screen.get_width() - line.get_width() - 20, y))
