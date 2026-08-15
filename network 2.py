"""
network.py — 動態非阻塞 P2P 連線引擎
================================================================
架構：
  UDP 軌道（高頻 20Hz）：WASD 座標與滑鼠視角走 UDP，封包隨丟隨棄，
                          拒絕因個別封包遺失造成畫面卡頓。
  TCP 軌道（低頻、精確）：黑市交易、升級天賦、機槍塔建造、
                          違禁品被盤查羈押走 TCP，確保 100% 安全抵達。
  LAN Beacon（零設定房間偵測）：房主背景向 255.255.255.255 廣播微小
                          辨識封包，隊友進大廳自動秒搜尋，免除手動輸入 IP。

效能防線（根除黑畫面 + 降耗能）：
  - 所有 socket 一律 setblocking(False)。無資料可讀時 Python 會拋出
    BlockingIOError，一律「捕獲並跳過（pass）」，絕不讓網路 I/O
    阻塞主執行緒 → 徹底根除「點進去一片黑」問題。
  - 背景執行緒（LAN Beacon 廣播）一律 daemon=True，玩家關閉視窗時
    殘餘執行緒隨程序瞬間被作業系統銷毀，不會佔用 Port 導致下次啟動黑屏。
  - 內插平滑（Lerp）：收到隊友新座標時不讓其瞬間移動，而是在 100ms
    內平滑滑行過去。
  - 航位推測（Dead Reckoning）：短暫斷線時依隊友最後的速度向量
    自動「往前幫畫 1-2 幀」，根治畫面抖動與卡頓。
"""
import json
import socket
import threading
import time

UDP_PORT = 9999          # 座標同步（高頻）
TCP_PORT = 9998          # 交易 / 事件（可靠）
BEACON_PORT = 9997       # LAN 房間廣播
BEACON_INTERVAL_SEC = 1.0
INTERP_MS = 100.0        # Lerp 平滑時間窗
DEAD_RECKON_AFTER_MS = 300.0  # 超過此時間沒收到封包才啟動航位推測


class RemotePlayer:
    """
    隊友的畫面呈現狀態。
    render_x/render_y 是「畫面上實際畫出來的位置」，
    target_x/target_y 是「最新收到的封包座標」。
    update() 每幀呼叫，負責 Lerp 與 Dead Reckoning 運算。
    """
    def __init__(self):
        self.render_x = 0.0
        self.render_y = 0.0
        self.render_angle = 0.0
        self._prev_x = 0.0
        self._prev_y = 0.0
        self._target_x = 0.0
        self._target_y = 0.0
        self._target_angle = 0.0
        self._vx = 0.0
        self._vy = 0.0
        self._last_packet_tick = 0
        self._interp_start_tick = 0
        self.online = False

    def on_packet(self, x, y, angle, now_tick):
        dt_sec = (now_tick - self._last_packet_tick) / 1000.0 if self._last_packet_tick else 0.0
        if dt_sec > 0:
            self._vx = (x - self._target_x) / dt_sec
            self._vy = (y - self._target_y) / dt_sec
        self._prev_x, self._prev_y = self.render_x, self.render_y
        self._target_x, self._target_y, self._target_angle = x, y, angle
        self._interp_start_tick = now_tick
        self._last_packet_tick = now_tick
        self.online = True

    def update(self, now_tick):
        if not self.online:
            return
        since_last = now_tick - self._last_packet_tick
        if since_last > DEAD_RECKON_AFTER_MS:
            # 航位推測：依最後已知速度向量往前推算 1-2 幀，避免斷線瞬間卡死畫面
            predict_sec = since_last / 1000.0
            self.render_x = self._target_x + self._vx * predict_sec
            self.render_y = self._target_y + self._vy * predict_sec
        else:
            t = min(1.0, (now_tick - self._interp_start_tick) / INTERP_MS)
            self.render_x = self._prev_x + (self._target_x - self._prev_x) * t
            self.render_y = self._prev_y + (self._target_y - self._prev_y) * t
        self.render_angle = self._target_angle


class NetworkEngine:
    """
    混合式 P2P 連線引擎。main.py 每幀呼叫一次 poll()，本引擎絕不阻塞。
    """
    def __init__(self, player_name="Player"):
        self.player_name = player_name
        self.role = None            # None / 'host' / 'client'
        self.connected = False

        self.udp_sock = None
        self.tcp_listen_sock = None   # 只有 host 會用到
        self.tcp_conn = None          # 實際用來收發交易的 TCP 連線
        self.peer_udp_addr = None

        self.remote_player = RemotePlayer()
        self.discovered_hosts = {}    # ip -> {name, tcp_port, last_seen}

        self._discover_sock = None
        self._beacon_thread = None
        self._beacon_stop = threading.Event()
        self._tcp_recv_buffer = b""

        # main.py 可設定這個 callback：收到 TCP 交易封包時被呼叫 (dict) -> None
        self.on_transaction = None

    # ── HOST：開房 ──────────────────────────────────────────
    def host_start(self):
        self.role = "host"

        self.udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.udp_sock.bind(("0.0.0.0", UDP_PORT))
        self.udp_sock.setblocking(False)

        self.tcp_listen_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp_listen_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.tcp_listen_sock.bind(("0.0.0.0", TCP_PORT))
        self.tcp_listen_sock.listen(1)
        self.tcp_listen_sock.setblocking(False)

        self._beacon_stop.clear()
        self._beacon_thread = threading.Thread(
            target=self._beacon_broadcast_loop, daemon=True  # 守護執行緒：視窗關閉即銷毀
        )
        self._beacon_thread.start()

    def _beacon_broadcast_loop(self):
        beacon_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        beacon_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        beacon_sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        payload = json.dumps(
            {"t": "beacon", "name": self.player_name, "tcp_port": TCP_PORT}
        ).encode()
        while not self._beacon_stop.is_set():
            try:
                beacon_sock.sendto(payload, ("255.255.255.255", BEACON_PORT))
            except OSError:
                pass  # 廣播失敗（例如網路介面暫時不可用）不影響主程式
            time.sleep(BEACON_INTERVAL_SEC)
        beacon_sock.close()

    def poll_accept(self):
        """Host：非阻塞檢查是否有隊友連進來。"""
        if self.role != "host" or self.tcp_conn is not None:
            return
        try:
            conn, addr = self.tcp_listen_sock.accept()
            conn.setblocking(False)
            self.tcp_conn = conn
            self.peer_udp_addr = (addr[0], UDP_PORT)
            self.connected = True
        except BlockingIOError:
            pass  # 尚無連線請求，正常情況
        except OSError:
            pass

    # ── CLIENT：局域網搜尋房間 ──────────────────────────────
    def start_discovery(self):
        self._discover_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._discover_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._discover_sock.bind(("0.0.0.0", BEACON_PORT))
        self._discover_sock.setblocking(False)

    def poll_discovery(self):
        if not self._discover_sock:
            return
        try:
            while True:
                data, addr = self._discover_sock.recvfrom(2048)
                msg = self._safe_json(data)
                if msg and msg.get("t") == "beacon":
                    self.discovered_hosts[addr[0]] = {
                        "name": msg.get("name", "?"),
                        "tcp_port": msg.get("tcp_port", TCP_PORT),
                        "last_seen": time.time(),
                    }
        except BlockingIOError:
            pass  # 目前沒有新的廣播封包，正常情況
        except OSError:
            pass

    # ── CLIENT：連進 Host ───────────────────────────────────
    def client_connect(self, host_ip, tcp_port=TCP_PORT):
        self.role = "client"

        self.udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp_sock.bind(("0.0.0.0", 0))
        self.udp_sock.setblocking(False)
        self.peer_udp_addr = (host_ip, UDP_PORT)

        self.tcp_conn = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp_conn.setblocking(False)
        try:
            self.tcp_conn.connect((host_ip, tcp_port))
        except BlockingIOError:
            pass  # non-blocking connect 一定會先丟出這個例外，屬正常流程，稍後用 poll() 確認完成

    # ── 每幀輪詢（絕不阻塞主執行緒）───────────────────────────
    def poll(self, now_tick):
        if self.role == "host":
            self.poll_accept()
        self.poll_discovery()
        self._poll_udp(now_tick)
        self._poll_tcp()
        if self.tcp_conn is not None:
            self.connected = True
        self.remote_player.update(now_tick)

    def _poll_udp(self, now_tick):
        if not self.udp_sock:
            return
        try:
            while True:
                data, addr = self.udp_sock.recvfrom(2048)
                msg = self._safe_json(data)
                if not msg or msg.get("t") != "pos":
                    continue
                self.remote_player.on_packet(msg["x"], msg["y"], msg["a"], now_tick)
                if self.role == "host" and self.peer_udp_addr is None:
                    self.peer_udp_addr = addr
        except BlockingIOError:
            pass  # 這幀沒有新座標封包，跳過即可，絕不等待
        except OSError:
            pass

    def _poll_tcp(self):
        if not self.tcp_conn:
            return
        try:
            while True:
                chunk = self.tcp_conn.recv(4096)
                if not chunk:
                    self._on_peer_disconnected()
                    return
                self._tcp_recv_buffer += chunk
        except BlockingIOError:
            pass  # 這幀沒有新交易封包
        except (ConnectionResetError, ConnectionAbortedError, OSError):
            self._on_peer_disconnected()
            return

        # 換行分隔的 JSON 訊框（framing），確保交易封包不會黏包/斷包
        while b"\n" in self._tcp_recv_buffer:
            line, self._tcp_recv_buffer = self._tcp_recv_buffer.split(b"\n", 1)
            if not line:
                continue
            msg = self._safe_json(line)
            if msg and self.on_transaction:
                self.on_transaction(msg)

    def _on_peer_disconnected(self):
        self.connected = False
        try:
            self.tcp_conn.close()
        except OSError:
            pass
        self.tcp_conn = None

    # ── 發送 ────────────────────────────────────────────────
    def send_position(self, x, y, angle):
        """UDP · 高頻座標同步。封包隨丟隨棄，絕不重送、絕不阻塞。"""
        if not self.udp_sock or not self.peer_udp_addr:
            return
        payload = json.dumps({"t": "pos", "x": x, "y": y, "a": angle}).encode()
        try:
            self.udp_sock.sendto(payload, self.peer_udp_addr)
        except (BlockingIOError, OSError):
            pass  # 送不出去就丟棄這一包，下一個 tick 會有新座標覆蓋，無需理會

    def send_transaction(self, data: dict):
        """TCP · 黑市交易 / 天賦升級 / 建造 / 羈押事件，確保 100% 安全抵達。"""
        if not self.tcp_conn:
            return False
        payload = json.dumps(data).encode() + b"\n"
        try:
            self.tcp_conn.sendall(payload)
            return True
        except (BlockingIOError, OSError):
            return False

    # ── 收尾 ────────────────────────────────────────────────
    def shutdown(self):
        self._beacon_stop.set()
        for s in (self.udp_sock, self.tcp_listen_sock, self.tcp_conn, self._discover_sock):
            if s:
                try:
                    s.close()
                except OSError:
                    pass

    @staticmethod
    def _safe_json(raw_bytes):
        try:
            return json.loads(raw_bytes.decode())
        except (ValueError, UnicodeDecodeError):
            return None
