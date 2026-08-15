"""
main.py — 主程式核心與動作狀態機
《絕對因果：無限邊界》 HTML → Python 重構計畫  完整版（Phase 1-4）
================================================================
效能防線：
  1. clock.tick(60) 鎖定 60 FPS，硬體消耗直接暴跌。
  2. 網路同步降頻：座標同步走 UDP，每 3 幀（Tick Rate 20）才發送一次。
  3. 30 秒違禁品盤查羈押狀態機：倒數運算全透過 pygame.time.get_ticks()
     做時間戳差值計算，絕不使用耗能的 time.sleep()。
  4. 面板 Surface Caching（ui_engine.py）與非阻塞網路引擎（network.py）。

操作：
  WASD / 方向鍵：移動　　滑鼠：轉向
  I：天賦樹　J：聖樹法典　V：狸貓商店　F：與建築互動　ESC：關閉面板/取消搜尋
  F5：開房(Host)　F6：局域網搜尋房間(點擊清單連線)
  F9：存檔　F10：讀檔
  K：debug — 手動模擬觸發盤查羈押（真實觸發已改由 NPC 視野偵測，見 npc.py）
"""
import sys
import math
import pygame

import data
import npc
import world_map
import save_system
from ui_engine import (
    UIEngine, draw_hud, draw_detained_overlay,
    draw_remote_player, draw_net_status, draw_room_list,
)
from network import NetworkEngine

WIDTH, HEIGHT = 1280, 720
FPS = 60
DETAIN_SECONDS = 30.0

STATE_NORMAL = "normal"
STATE_DETAINED = "detained"

# 網路同步降頻：畫面 60 幀，但座標同步只需要 20Hz（每 3 幀送一次）
NETWORK_TICK_RATE = 20
FRAMES_PER_NETWORK_TICK = FPS // NETWORK_TICK_RATE

DEBUG_TRIGGER_DETAIN_KEY = pygame.K_k


class GameState:
    """玩家的完整經濟 / 進度狀態，對應網頁版 G.* 全域物件。"""
    def __init__(self, x, y):
        self.x = x
        self.y = y
        self.angle = 0.0
        self.speed = 260.0

        self.hp = 100
        self.max_hp = 100
        self.ammo = 300
        self.max_ammo = 300

        self.gold = 500
        self.materials = 60
        self.skill_points = 3

        self.talent_lv = {}
        self.owned_weapons = {"axe"}
        self.equipped_weapon = "axe"
        self.soul_cards = []
        self.black_market_inventory = {}
        self.carrying_contraband = False

    def update_angle(self, screen_anchor):
        mx, my = pygame.mouse.get_pos()
        self.angle = math.atan2(my - screen_anchor[1], mx - screen_anchor[0])

    def move(self, keys, dt):
        dx = dy = 0.0
        if keys[pygame.K_w] or keys[pygame.K_UP]:
            dy -= 1
        if keys[pygame.K_s] or keys[pygame.K_DOWN]:
            dy += 1
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            dx -= 1
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            dx += 1
        if dx or dy:
            length = math.hypot(dx, dy)
            dx, dy = dx / length, dy / length
            self.x += dx * self.speed * dt
            self.y += dy * self.speed * dt


class Game:
    def __init__(self):
        pygame.init()
        pygame.display.set_caption("絕對因果：無限邊界 — Python Engine (完整版)")
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        self.clock = pygame.time.Clock()

        self.gs = GameState(0, 0)  # 世界座標以出生點為原點 (0,0)
        self.ui = UIEngine()
        self.net = NetworkEngine(player_name="玩家")
        self.net.on_transaction = self._on_remote_transaction

        # 世界：建築群 + 巡邏警員
        self.buildings = world_map.build_world()
        self.officers = npc.spawn_officers(count=4)
        self._last_release_tick = -99999
        self._nearby_building = None

        self.state = STATE_NORMAL
        self._detain_start_tick = 0
        self._last_gold_lost = 0
        self._net_frame_counter = 0
        self.show_room_list = False
        self._room_rects = {}
        self.running = True

        self._font_small = pygame.font.SysFont("Microsoft JhengHei,Arial", 12)
        self._font_big = pygame.font.SysFont("Microsoft JhengHei,Arial", 20, bold=True)

        self._try_autoload()

    # ── 存檔 / 讀檔 ───────────────────────────────────────────
    def _try_autoload(self):
        ok, err = save_system.load_game(self.gs)
        if ok:
            self.ui.add_log("💾 已自動讀取上次進度", (150, 220, 255))
        elif err != "no_save":
            self.ui.add_log(f"⚠ 讀檔失敗：{err}", (255, 120, 120))

    def save_now(self):
        save_system.save_game(self.gs)
        self.ui.add_log("💾 進度已儲存（本機加密）", (150, 220, 255))

    def load_now(self):
        ok, err = save_system.load_game(self.gs)
        if ok:
            self.ui.add_log("💾 已讀取存檔", (150, 220, 255))
            for name in ("talent", "codex", "shop"):
                self.ui.mark_dirty(name)
        else:
            msg = "找不到存檔" if err == "no_save" else f"讀檔失敗：{err}"
            self.ui.add_log(f"⚠ {msg}", (255, 120, 120))

    # ── 羈押狀態機 ────────────────────────────────────────────
    def enter_detained(self, broadcast=True, confiscate=True):
        self.state = STATE_DETAINED
        self._detain_start_tick = pygame.time.get_ticks()
        self._last_gold_lost = int(self.gs.gold * data.DETAIN_GOLD_LOSS_RATIO)
        self.gs.gold -= self._last_gold_lost
        if confiscate:
            self.gs.carrying_contraband = False  # 違禁品被沒收
        self.ui.add_log(f"🚨 觸發盤查！金幣沒收 {self._last_gold_lost} G", (255, 90, 90))
        if broadcast:
            self.net.send_transaction({"type": "detain_notice"})

    def detain_remaining(self):
        elapsed_sec = (pygame.time.get_ticks() - self._detain_start_tick) / 1000.0
        return max(0.0, DETAIN_SECONDS - elapsed_sec)

    def _update_detained(self):
        if self.detain_remaining() <= 0:
            self.state = STATE_NORMAL
            self._last_release_tick = pygame.time.get_ticks()
            self.ui.add_log("✅ 羈押解除，恢復行動自由", (120, 255, 150))

    # ── UI 面板點擊互動（購買 / 升級）→ 觸發 TCP 交易 ──────────
    def _on_panel_action(self, action, action_id):
        if action == "invest_talent":
            self._do_invest_talent(action_id, broadcast=True)
        elif action == "buy_black_market":
            self._do_buy_black_market(action_id, broadcast=True)

    def _do_invest_talent(self, talent_id, broadcast):
        talent = data.find_by_id(data.TALENTS, talent_id)
        if not talent:
            return
        lv = self.gs.talent_lv.get(talent_id, 0)
        if self.gs.skill_points < 1 or lv >= talent["max_lv"]:
            return
        self.gs.skill_points -= 1
        self.gs.talent_lv[talent_id] = lv + 1
        self.ui.add_log(f"✦ {talent['icon']} {talent['name']} 升級至 {lv + 1}/{talent['max_lv']}", (150, 255, 180))
        self.ui.mark_dirty("talent")
        if broadcast:
            self.net.send_transaction({"type": "talent_invest", "id": talent_id, "lv": lv + 1})

    def _do_buy_black_market(self, item_id, broadcast):
        item = data.find_by_id(data.BLACK_MARKET_ITEMS, item_id)
        if not item:
            return
        already_owned = (not item["stackable"]) and item_id in self.gs.black_market_inventory
        if already_owned or self.gs.gold < item["price"]:
            return
        self.gs.gold -= item["price"]
        self.gs.black_market_inventory[item_id] = self.gs.black_market_inventory.get(item_id, 0) + 1
        if item.get("contraband"):
            self.gs.carrying_contraband = True
        self.ui.add_log(f"{item['icon']} 購入【{item['name']}】-{item['price']}G", (255, 210, 120))
        self.ui.mark_dirty("shop")
        self.ui.mark_dirty("codex")
        if broadcast:
            self.net.send_transaction({"type": "buy_black_market", "id": item_id, "price": item["price"]})

    # ── 接收隊友的 TCP 交易封包 ──────────────────────────────
    def _on_remote_transaction(self, msg):
        mtype = msg.get("type")
        if mtype == "buy_black_market":
            item = data.find_by_id(data.BLACK_MARKET_ITEMS, msg.get("id"))
            self.ui.add_log(f"📡 隊友購入【{item['name'] if item else msg.get('id')}】", (0, 188, 212))
        elif mtype == "talent_invest":
            t = data.find_by_id(data.TALENTS, msg.get("id"))
            self.ui.add_log(f"📡 隊友升級了「{t['name'] if t else msg.get('id')}」", (0, 188, 212))
        elif mtype == "detain_notice":
            self.ui.add_log("📡 隊友遭到盤查羈押！", (255, 120, 150))

    # ── 事件處理 ──────────────────────────────────────────────
    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    self.ui.close_all()
                    self.show_room_list = False
                elif event.key == pygame.K_i:
                    self.ui.toggle("talent")
                elif event.key == pygame.K_j:
                    self.ui.toggle("codex")
                elif event.key == pygame.K_v:
                    self.ui.toggle("shop")
                elif event.key == pygame.K_f and self._nearby_building and self.state == STATE_NORMAL:
                    label = world_map.ZONE_LABELS.get(self._nearby_building.zone, self._nearby_building.zone)
                    self.ui.add_log(f"🚪 進入「{label}」（尚未實作內部場景）", (150, 220, 255))
                elif event.key == DEBUG_TRIGGER_DETAIN_KEY and self.state == STATE_NORMAL:
                    self.enter_detained()
                elif event.key == pygame.K_F5 and self.net.role is None:
                    self.net.host_start()
                    self.ui.add_log("🏠 已開房，等待隊友連線... (Port 9998/9999)", (0, 188, 212))
                elif event.key == pygame.K_F6 and self.net.role is None:
                    self.net.start_discovery()
                    self.show_room_list = True
                    self.ui.add_log("🔍 搜尋局域網房間中...", (0, 188, 212))
                elif event.key == pygame.K_F9:
                    self.save_now()
                elif event.key == pygame.K_F10:
                    self.load_now()

            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.show_room_list:
                    self._handle_room_click(event.pos)
                else:
                    self.ui.handle_click(event.pos, self.gs, self._on_panel_action)

    def _handle_room_click(self, pos):
        for ip, rect in self._room_rects.items():
            if rect.collidepoint(pos):
                info = self.net.discovered_hosts[ip]
                self.net.client_connect(ip, info.get("tcp_port"))
                self.ui.add_log(f"🔗 連線至 {info['name']} @ {ip} ...", (0, 188, 212))
                self.show_room_list = False
                return

    # ── 更新 ──────────────────────────────────────────────────
    def update(self, dt):
        now_tick = pygame.time.get_ticks()
        self.net.poll(now_tick)

        keys = pygame.key.get_pressed()

        if self.state == STATE_DETAINED:
            self._update_detained()
        elif not self.ui.any_open() and not self.show_room_list:
            anchor = (WIDTH / 2, HEIGHT / 2)
            self.gs.update_angle(anchor)
            self.gs.move(keys, dt)

            for officer in self.officers:
                officer.update(dt)
            self._nearby_building = world_map.find_nearby_building(self.buildings, self.gs.x, self.gs.y)

            if npc.check_contraband_detection(self.officers, self.gs, now_tick, self._last_release_tick):
                self.enter_detained()

        # 網路降頻發送：每 3 幀（20Hz）才送一次座標
        self._net_frame_counter += 1
        if self._net_frame_counter >= FRAMES_PER_NETWORK_TICK:
            self._net_frame_counter = 0
            self.net.send_position(self.gs.x, self.gs.y, self.gs.angle)

    # ── 繪製 ──────────────────────────────────────────────────
    def draw(self):
        self.screen.fill((6, 9, 14))
        offset = (self.gs.x - WIDTH / 2, self.gs.y - HEIGHT / 2)

        self._draw_world_grid()
        world_map.draw_world(self.screen, self.buildings, offset, self._font_small)
        npc.draw_officers(self.screen, self.officers, offset)
        draw_remote_player(self.screen, self.net.remote_player, offset)
        self._draw_player()

        if self._nearby_building and self.state == STATE_NORMAL:
            world_map.draw_interact_prompt(self.screen, self._nearby_building, self._font_big, self._font_small)

        draw_hud(self.screen, self.gs)
        draw_net_status(self.screen, self.net)

        if self.state == STATE_DETAINED:
            draw_detained_overlay(self.screen, self.detain_remaining(), DETAIN_SECONDS, self._last_gold_lost)

        if self.show_room_list:
            self._room_rects = draw_room_list(self.screen, self.net)

        self.ui.draw(self.screen, self.gs)
        pygame.display.flip()

    def _draw_world_grid(self):
        ox, oy = self.gs.x - WIDTH / 2, self.gs.y - HEIGHT / 2
        grid_col = (18, 36, 27)
        step = 64
        start_x = -int(ox) % step
        start_y = -int(oy) % step
        for gx in range(start_x, WIDTH, step):
            pygame.draw.line(self.screen, grid_col, (gx, 0), (gx, HEIGHT), 1)
        for gy in range(start_y, HEIGHT, step):
            pygame.draw.line(self.screen, grid_col, (0, gy), (WIDTH, gy), 1)

    def _draw_player(self):
        cx, cy = WIDTH / 2, HEIGHT / 2
        col = (255, 210, 90) if self.gs.carrying_contraband else (0, 255, 120)
        pygame.draw.circle(self.screen, col, (int(cx), int(cy)), 14)
        end = (cx + math.cos(self.gs.angle) * 28, cy + math.sin(self.gs.angle) * 28)
        pygame.draw.line(self.screen, col, (cx, cy), end, 3)

    # ── 主迴圈 ────────────────────────────────────────────────
    def run(self):
        while self.running:
            dt = self.clock.tick(FPS) / 1000.0  # 鎖定 60 FPS
            self.handle_events()
            self.update(dt)
            self.draw()
        self.save_now()
        self.net.shutdown()
        pygame.quit()
        sys.exit()


if __name__ == "__main__":
    Game().run()
