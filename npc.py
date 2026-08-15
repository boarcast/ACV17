"""
npc.py — 巡邏 NPC / 違禁品盤查偵測系統
================================================================
取代 Phase 1 的 K 鍵手動 debug 觸發：軍警 NPC 在地圖上巡邏，
當玩家「持有違禁品（gs.carrying_contraband）」且進入 NPC 視野半徑內，
自動觸發 30 秒盤查羈押狀態機 —— 對應原版：
    // 違禁品盤查系統：持有違禁品進入警員視野觸發
"""
import math
import random
import pygame

VISION_RADIUS = 160
PATROL_SPEED = 60.0
DETECT_COOLDOWN_MS = 4000  # 剛被放出來後給玩家一點緩衝，避免立刻又被抓


class OfficerNPC:
    def __init__(self, x, y, patrol_radius=140):
        self.home_x, self.home_y = x, y
        self.x, self.y = x, y
        self.angle = random.uniform(0, math.tau)
        self.patrol_radius = patrol_radius
        self._retarget()

    def _retarget(self):
        a = random.uniform(0, math.tau)
        r = random.uniform(20, self.patrol_radius)
        self.target_x = self.home_x + math.cos(a) * r
        self.target_y = self.home_y + math.sin(a) * r

    def update(self, dt):
        dx, dy = self.target_x - self.x, self.target_y - self.y
        dist = math.hypot(dx, dy)
        if dist < 6:
            self._retarget()
            return
        self.angle = math.atan2(dy, dx)
        step = min(dist, PATROL_SPEED * dt)
        self.x += math.cos(self.angle) * step
        self.y += math.sin(self.angle) * step

    def sees(self, px, py):
        return math.hypot(px - self.x, py - self.y) <= VISION_RADIUS


def spawn_officers(count=3, spread=420):
    """在出生點附近隨機灑幾個巡邏警員。"""
    officers = []
    for _ in range(count):
        x = random.uniform(-spread, spread)
        y = random.uniform(-spread, spread)
        officers.append(OfficerNPC(x, y))
    return officers


def check_contraband_detection(officers, gs, now_tick, last_release_tick):
    """
    每幀呼叫。若玩家持有違禁品且進入任一 NPC 視野，回傳 True 觸發盤查。
    last_release_tick：上次被釋放的時間戳，用於 DETECT_COOLDOWN_MS 緩衝，
    避免玩家一被放出來就馬上又被同一個 NPC 抓到。
    """
    if not gs.carrying_contraband:
        return False
    if now_tick - last_release_tick < DETECT_COOLDOWN_MS:
        return False
    for officer in officers:
        if officer.sees(gs.x, gs.y):
            return True
    return False


def draw_officers(screen, officers, camera_offset, vision_color=(255, 210, 90)):
    ox, oy = camera_offset
    for o in officers:
        sx, sy = o.x - ox, o.y - oy
        if -60 < sx < screen.get_width() + 60 and -60 < sy < screen.get_height() + 60:
            pygame.draw.circle(screen, vision_color, (int(sx), int(sy)), VISION_RADIUS, 1)
            pygame.draw.circle(screen, (230, 60, 60), (int(sx), int(sy)), 10)
            end = (sx + math.cos(o.angle) * 18, sy + math.sin(o.angle) * 18)
            pygame.draw.line(screen, (230, 60, 60), (sx, sy), end, 2)
