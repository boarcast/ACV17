"""
world_map.py — 世界地圖 / 建築區域系統
================================================================
直接從 ac_v22.html 的建築群生成座標移植（原本是 3D cx/cz，這裡轉為
2D 俯視座標，乘上 SCALE 讓聚落間距在畫面上看起來合理）：
    {zone:'market',    cx:0,  cz:-35, count:7}
    {zone:'hospital',  cx:-50,cz:0,   count:4}
    {zone:'gang',      cx:50, cz:30,  count:5}
    {zone:'police',    cx:0,  cz:65,  count:5}
    {zone:'wasteland', cx:-65,cz:-55, count:8}
    {zone:'industrial',cx:75, cz:-40, count:6}
"""
import math
import pygame

SCALE = 6  # 原 3D 世界單位 → 2D 螢幕像素比例

ZONE_LABELS = {
    "market": "霓虹市集　買賣物品",
    "hospital": "城市醫院　治療 / 搶劫",
    "gang": "地下幫派　接取合約",
    "police": "邊境憲兵站",
    "wasteland": "廢土荒野　搜刮物資",
    "industrial": "工業區　採集零件",
}

ZONE_COLORS = {
    "market": (0, 200, 160),
    "hospital": (220, 70, 90),
    "gang": (170, 90, 220),
    "police": (90, 140, 230),
    "wasteland": (170, 140, 70),
    "industrial": (200, 140, 40),
}

ZONE_ICONS = {
    "market": "🏪", "hospital": "🏥", "gang": "🔫",
    "police": "🚓", "wasteland": "🏚️", "industrial": "⚙️",
}

_RAW_ZONES = [
    {"zone": "market", "cx": 0, "cz": -35, "count": 7},
    {"zone": "hospital", "cx": -50, "cz": 0, "count": 4},
    {"zone": "gang", "cx": 50, "cz": 30, "count": 5},
    {"zone": "police", "cx": 0, "cz": 65, "count": 5},
    {"zone": "wasteland", "cx": -65, "cz": -55, "count": 8},
    {"zone": "industrial", "cx": 75, "cz": -40, "count": 6},
]

INTERACT_RANGE = 70  # 像素


class Building:
    def __init__(self, zone, x, y, radius):
        self.zone = zone
        self.x = x
        self.y = y
        self.radius = radius
        self.destroyed = False


def build_world(origin_x=0, origin_y=0):
    """依照原版聚落座標生成 Building 清單（世界座標，以出生點為原點）。"""
    buildings = []
    for z in _RAW_ZONES:
        cx = origin_x + z["cx"] * SCALE
        cy = origin_y + z["cz"] * SCALE
        radius = 26 + z["count"] * 2
        buildings.append(Building(z["zone"], cx, cy, radius))
    return buildings


def find_nearby_building(buildings, px, py, max_dist=INTERACT_RANGE):
    nearest, nd = None, float("inf")
    for b in buildings:
        if b.destroyed:
            continue
        d = math.hypot(b.x - px, b.y - py)
        if d < max_dist and d < nd:
            nearest, nd = b, d
    return nearest


def draw_world(screen, buildings, camera_offset, font):
    ox, oy = camera_offset
    for b in buildings:
        if b.destroyed:
            continue
        sx, sy = b.x - ox, b.y - oy
        if -100 < sx < screen.get_width() + 100 and -100 < sy < screen.get_height() + 100:
            col = ZONE_COLORS.get(b.zone, (120, 120, 120))
            pygame.draw.circle(screen, col, (int(sx), int(sy)), b.radius, 2)
            label = f"{ZONE_ICONS.get(b.zone, '')} {b.zone}"
            t = font.render(label, True, col)
            screen.blit(t, (sx - t.get_width() // 2, sy - b.radius - 18))


def draw_interact_prompt(screen, building, font_big, font_small):
    if not building:
        return
    label = ZONE_LABELS.get(building.zone, building.zone)
    box_w, box_h = 300, 50
    x = (screen.get_width() - box_w) // 2
    y = screen.get_height() - 150
    box = pygame.Surface((box_w, box_h), pygame.SRCALPHA)
    box.fill((10, 14, 20, 200))
    pygame.draw.rect(box, (0, 255, 120, 220), (0, 0, box_w, box_h), 1)
    key = font_big.render("[ F ]", True, (0, 255, 120))
    box.blit(key, (14, 12))
    txt = font_small.render(label, True, (210, 240, 220))
    box.blit(txt, (76, 18))
    screen.blit(box, (x, y))
