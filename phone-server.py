# -*- coding: utf-8 -*-
# PLAN VIEWER 폰 서버 (서버 PC 한 대에서만 돈다)
#
# 폰 · 다른 PC 는 이 서버의 공개 주소(Tailscale Funnel, https://<서버 PC>.ts.net) 하나로 들어온다. Tailscale 은 서버 PC 에만 있다.
#   - 로그인: 사람마다 아이디 · 비밀번호(phone-server.json 의 users). 기기마다 한 번 넣으면 쿠키로 오래 기억한다.
#   - 메일함: 서버는 아웃룩을 직접 읽지 않는다. 로그인한 사람의 요청을 그 사람 대기열에 넣어 두면,
#     그 사람 회사 PC 의 도우미(mail-server.ps1 -Agent)가 "내 일 있나?" 하고 먼저 물어 와서 가져가고, 자기 PC 의 아웃룩으로 처리해 결과를 올린다.
#     → 팀원 PC 로 밖에서 들어가는 연결은 하나도 없다. 내 일은 내 PC 도우미만 가져간다 (도우미 열쇠 ↔ 사람).
#   - 메일 쓰기 · 보내기는 이 길로는 하지 않는다 (읽기만). 하나만 예외: INBOUND 송부 (phone-server.json 에 "inboundSend": true 일 때, 로그인한 사람만).
#     폰은 '이 메일의 이 플랜 파일을 INBOUND 로 보내 줘' 와 정해진 선택지(머리말 · 수신 묶음 · 선박/항차/포트)만 넘긴다.
#     받는 사람 · 본문 · 첨부는 전부 그 사람 회사 PC 의 도우미가 자기 설정(mail-rules.json)으로 만든다 → 폰 쪽에서 주소나 글을 넣을 길이 없다.
#     공유 링크로는 안 됨 — "inboundLink": true 를 따로 켠 때만 됨 (2026-11-30 사용 결정: 로그인 없이도 보내게).
#     그때는 링크를 가진 사람 누구나, 링크 주인의 회사 PC 아웃룩으로 INBOUND 메일(정해진 받는 사람에게, 팀 네임카드 본문)을 보낼 수 있다.
#   - 폰에서 쓴 메일 보내기 (2026-12-03 사용자 결정: 퇴근 후 PC 를 켜지 않고 폰에서 끝내기): phone-server.json 에 "phoneSend": true 일 때, 로그인한 사람만.
#     플랜이 붙어 온 메일에 회신 · 긴급양하 요청 · COD NOTICE 세 가지. 글 · 받는 사람 · 첨부(베이 그림, 고친 플랜)는 폰의 뷰어가 만들어 넘기고,
#     그 사람 회사 PC 의 도우미가 자기 아웃룩으로 보낸다(또는 임시 보관함에 초안으로). 공유 링크로는 절대 안 됨 — 글과 받는 사람을 폰이 정하는 길이라서.
#     받는 사람은 도우미가 한 번 더 거른다: 그 PC 가 이미 아는 주소(설정 파일 · 회신하는 그 메일의 사람들 · 플랜을 보내온 사람들)와 사내 주소만.
#     한 사람이 한 시간에 30통까지. 같은 메일을 두 번 누르면(다시 시도) 한 번만 나간다.
#   - 알림 (Web Push, 2026-12-03): 폰의 뷰어 설정에서 «알림 켜기»를 한 기기로, 새 플랜 메일이 들어오면 알려 준다.
#     이 서버가 3분마다 그 사람 회사 PC 도우미에게 메일 목록을 물어 보고(읽기), 처음 보는 메일이 있으면 그 기기로 알림을 보낸다.
#     회사 PC 도우미가 6분 넘게 응답이 없을 때 · 아웃룩이 답하지 않을 때 · 이 서버가 꺼졌다 켜졌을 때도 알린다.
#     알림 글(보낸 사람 · 제목)은 그 기기의 열쇠로 암호화해서 보내므로 중간의 알림 서비스(애플 · 구글)는 내용을 못 본다.
#     알림을 보낼 곳은 애플 · 구글 · 모질라 · 마이크로소프트의 알림 주소만 받는다. python 의 cryptography 꾸러미가 없으면 이 기능만 꺼진다.
# 127.0.0.1 에서만 듣는다. 켜고 끄기: phone-setup.ps1 (끄기는 -Off). 죽으면 phone-watch.py 가 2분 안에 다시 켠다.
#
# 사람 관리 (서버 PC 에서):
#   python phone-server.py --add-user 아이디 [이름]     비밀번호를 무작위로 만들어 보여 줌
#   python phone-server.py --set-password 아이디 [비밀번호]
#   python phone-server.py --del-user 아이디
#   python phone-server.py --users                    등록된 사람 · 도우미 PC · 마지막으로 물어 온 때
# 공유 링크 (가진 사람은 로그인 없이 그 사람의 메일함을 봄 — 링크가 곧 열쇠):
#   python phone-server.py --link [아이디]              지금 링크 보기 (없으면 만듦)
#   python phone-server.py --new-link [아이디]          새로 만듦 (앞의 링크는 바로 못 쓰게 됨)
#   python phone-server.py --del-link [아이디]          없앰
import base64
import collections
import ctypes
import gzip
import hashlib
import hmac
import json
import os
import re
import secrets
import struct
import sys
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
# PV_TEST_DIR: 시험할 때만 — 설정 · 로그인 · 도우미 등록부를 그 폴더의 것으로 씀 (실제 서버의 것은 건드리지 않음)
CFG_FILE = os.path.join(os.environ.get("PV_TEST_DIR") or ROOT, "phone-server.json")
STATE = os.environ.get("PV_TEST_DIR") or os.path.join(os.environ.get("LOCALAPPDATA") or ROOT, "asc-viewer")
LOG_FILE = os.path.join(STATE, "phone-server.log")
SESS_FILE = os.path.join(STATE, "phone-sessions.json")
AGENT_FILE = os.path.join(STATE, "phone-agents.json")
PUSH_FILE = os.path.join(STATE, "phone-push.json")      # 알림: 이 서버의 열쇠 · 기기별 알림 주소 · 이미 알린 메일
BEAT_FILE = os.path.join(STATE, "phone-server.beat")    # 이 서버가 살아 있던 마지막 때 (꺼졌다 켜진 것을 알리려고)
COOKIE = "pvs"
# 공유 링크: https://<주소>/t/<열쇠>/  — 링크를 가진 사람은 로그인 없이 그 주인의 메일함(플랜 메일)을 본다. 열쇠가 틀리면 아무것도 안 열림.
LINK_TOKEN = re.compile(r"[A-Za-z0-9_-]{20,64}")
LINK_PATH = re.compile(r"^/t/([A-Za-z0-9_-]{1,80})(/.*)?$")
MAX_BODY = 1024 * 1024               # 폰 · 로그인 요청
MAX_MAIL = 8 * 1024 * 1024           # 폰에서 쓴 메일 한 통 (베이 그림 + 고친 플랜 파일이 같이 옴)
MAX_RESULT = 24 * 1024 * 1024        # 도우미가 올리는 결과 (첨부 파일)

os.makedirs(STATE, exist_ok=True)
_log_lock = threading.Lock()


def log(msg):
    try:
        with _log_lock:
            if os.path.exists(LOG_FILE) and os.path.getsize(LOG_FILE) > 1024 * 1024:
                os.replace(LOG_FILE, LOG_FILE + ".1")
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(time.strftime("%m-%d %H:%M:%S") + "  " + str(msg) + "\n")
    except OSError:
        pass


# ---------- 설정 (phone-server.json) ----------
def new_password():
    a = "abcdefghjkmnpqrstuvwxyz"     # 헷갈리는 글자(i l o) 뺀 소문자 8자. 5번 틀리면 15분 잠기므로 대입으로는 못 뚫음
    return "".join(secrets.choice(a) for _ in range(8))


def read_config():
    with open(CFG_FILE, encoding="utf-8-sig") as f:
        return json.load(f)


def write_config(c):
    tmp = CFG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(c, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, CFG_FILE)


def init_config():
    """설정 파일이 없으면 만들고, 예전 모양(아이디 하나)이면 users 모양으로 옮긴다. 새로 만들었으면 True."""
    if not os.path.exists(CFG_FILE):
        write_config({"port": 47800, "sessionDays": 180,
                      "users": [{"id": (os.environ.get("USERNAME") or "planner").lower(), "name": "", "password": new_password()}]})
        return True
    try:
        c = read_config()
    except Exception:
        return False
    if "users" not in c:
        u = [{"id": str(c.get("id") or "").strip().lower(), "name": "", "password": str(c.get("password") or "")}] if c.get("id") else []
        write_config({"port": int(c.get("port") or 47800), "sessionDays": 180, "users": u})
    return False


class Config:
    def __init__(self):
        self.mt = None
        self.d = {"port": 47800, "sessionDays": 180, "users": {}, "links": {}, "inbound": False, "inboundLink": False, "send": False, "pushContact": "mailto:planviewer@example.com"}
        self.lock = threading.Lock()

    def _load(self):
        try:
            mt = os.path.getmtime(CFG_FILE)
        except OSError:
            return
        if mt == self.mt:
            return
        self.mt = mt                              # 파일을 고치면 다시 켜지 않아도 바로 반영 (포트만 예외)
        try:
            j = read_config()
            users = {}
            for u in j.get("users") or []:
                uid = str(u.get("id") or "").strip().lower()
                if uid:
                    users[uid] = {"id": uid, "name": str(u.get("name") or ""), "password": str(u.get("password") or "").strip()}
            links = {}
            for k in j.get("links") or []:
                tok, uid = str(k.get("token") or ""), str(k.get("user") or "").strip().lower()
                if LINK_TOKEN.fullmatch(tok) and uid in users:
                    links[tok] = uid
            self.d = {"port": int(j.get("port") or 47800), "sessionDays": int(j.get("sessionDays") or 180), "users": users, "links": links,
                      "inbound": j.get("inboundSend") is True, "inboundLink": j.get("inboundSend") is True and j.get("inboundLink") is True,
                      "send": j.get("phoneSend") is True,
                      "pushContact": j["pushContact"] if re.fullmatch(r"(mailto:[^\s@]+@[^\s@]+|https://\S+)", str(j.get("pushContact") or "")) else "mailto:planviewer@example.com"}
        except Exception as e:                    # 잘못 고친 파일: 직전 값을 그대로 씀
            log("config: " + str(e))

    def get(self, key):
        with self.lock:
            self._load()
            return self.d[key]

    def user(self, uid):
        return self.get("users").get(uid)

    def link_user(self, tok):
        """공유 링크의 열쇠가 맞으면 그 메일함의 주인."""
        found = None
        for t, uid in self.get("links").items():
            if hmac.compare_digest(t.encode("ascii"), tok.encode("ascii", "replace")):
                found = uid
        return found


CFG = Config()


def cred_tag(uid):
    u = CFG.user(uid)
    return hashlib.sha256(("pv|%s|%s" % (uid, u["password"])).encode("utf-8")).hexdigest()[:16] if u else ""


def check_login(uid, pw):
    """아이디 · 비밀번호가 맞으면 그 아이디."""
    uid, pw = str(uid or "").strip().lower(), str(pw or "").strip()
    u = CFG.user(uid)
    want = u["password"] if u else secrets.token_hex(8)       # 없는 아이디도 같은 시간만큼 비교
    ok = hmac.compare_digest(pw.encode("utf-8"), want.encode("utf-8"))
    return uid if (u and ok and len(want) >= 8) else None


def _sha(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_json(path, d):
    try:
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(path + ".tmp", path)
    except OSError:
        pass


# ---------- 로그인 세션 (비밀번호를 바꾸면 그 사람의 모든 기기가 다시 로그인) ----------
class Sessions:
    def __init__(self):
        self.lock = threading.Lock()
        self.d = _load_json(SESS_FILE)

    def _save(self):
        now = time.time()
        self.d = {k: v for k, v in self.d.items() if v.get("exp", 0) > now}
        _save_json(SESS_FILE, self.d)

    def life(self):
        return max(1, min(365, CFG.get("sessionDays"))) * 86400

    def new(self, uid):
        tok = secrets.token_urlsafe(32)
        with self.lock:
            self.d[_sha(tok)] = {"exp": time.time() + self.life(), "tag": cred_tag(uid), "user": uid}
            self._save()
        return tok

    def check(self, tok):
        """(로그인한 사람 또는 None, 쿠키를 새로 내려 줄지)"""
        if not tok:
            return None, False
        with self.lock:
            s = self.d.get(_sha(tok))
            now = time.time()
            if not s or s.get("exp", 0) <= now:
                return None, False
            uid = s.get("user") or next(iter(CFG.get("users")), "")     # 사람이 하나뿐이던 때 만든 세션
            if not uid or s.get("tag") != cred_tag(uid):
                return None, False
            if s["exp"] - now < self.life() - 86400:        # 하루에 한 번쯤 기한을 늘림 (쓰는 동안은 로그인이 안 풀리게)
                s["exp"], s["user"] = now + self.life(), uid
                self._save()
                return uid, True
            return uid, False

    def drop(self, tok):
        if not tok:
            return
        with self.lock:
            if self.d.pop(_sha(tok), None):
                self._save()


SESS = Sessions()


# ---------- 비밀번호 대입 막기 ----------
class Guard:
    WINDOW, PER_IP, TOTAL = 900, 5, 40      # 15분 안에 같은 곳에서 5번, 전체 40번 틀리면 15분 잠금

    def __init__(self):
        self.lock = threading.Lock()
        self.fails = []                      # (time, ip)

    def blocked(self, ip):
        with self.lock:
            cut = time.time() - self.WINDOW
            self.fails = [x for x in self.fails if x[0] > cut]
            return len(self.fails) >= self.TOTAL or sum(1 for x in self.fails if x[1] == ip) >= self.PER_IP

    def fail(self, ip):
        with self.lock:
            self.fails.append((time.time(), ip))

    def ok(self, ip):
        with self.lock:
            self.fails = [x for x in self.fails if x[1] != ip]


GUARD = Guard()


# ---------- 도우미 등록부: 사람 ↔ 그 사람 PC (한 사람에 PC 하나. 다시 등록하면 앞의 PC 는 끊김) ----------
class Agents:
    def __init__(self):
        self.lock = threading.Lock()
        self.d = _load_json(AGENT_FILE)       # user -> {hash, pc, since, seen}
        self.saved = 0

    def register(self, uid, pc):
        key = secrets.token_urlsafe(32)
        with self.lock:
            self.d[uid] = {"hash": _sha(key), "pc": str(pc or "")[:60], "since": int(time.time()), "seen": 0}
            _save_json(AGENT_FILE, self.d)
        return key

    def user_of(self, key):
        if not key:
            return None
        h = _sha(key)
        with self.lock:
            for uid, a in self.d.items():
                if hmac.compare_digest(a.get("hash", ""), h):
                    return uid if CFG.user(uid) else None
        return None

    def touch(self, uid):
        with self.lock:
            a = self.d.get(uid)
            if a:
                a["seen"] = int(time.time())
                if time.time() - self.saved > 20:
                    self.saved = time.time()
                    _save_json(AGENT_FILE, self.d)

    def info(self, uid):
        with self.lock:
            return dict(self.d.get(uid) or {})


AGENTS = Agents()


# ---------- 대기열: 폰의 요청을 그 사람 PC 도우미가 가져갈 때까지 맡아 둠 ----------
class Offline(Exception):
    pass


class Hub:
    def __init__(self):
        self.cv = threading.Condition()
        self.queue = collections.defaultdict(collections.deque)     # user -> 아직 안 가져간 일
        self.jobs = {}                                              # id -> 일
        self.busy = collections.Counter()                           # user -> 도우미가 처리 중인 일 수

    def online(self, uid):
        return self.busy[uid] > 0 or time.time() - (AGENTS.info(uid).get("seen") or 0) < 75

    def submit(self, uid, name, q, timeout=300, verb="GET", body=None):
        """(상태 코드, 형식, 내용). 같은 사람이 같은 것을 또 물으면(다시 시도) 먼저 맡긴 일의 결과를 같이 받음.
        body: 그 일에 딸린 큰 내용(폰에서 쓴 메일). 도우미가 일을 가져간 뒤 /agent/payload 로 따로 받아 감."""
        key = (uid, name, tuple(sorted(q.items())))
        with self.cv:
            if not self.online(uid):
                raise Offline()
            job = next((j for j in self.jobs.values() if j["key"] == key and j["res"] is None), None)
            if not job:
                job = {"id": secrets.token_urlsafe(12), "key": key, "user": uid, "name": name, "q": q, "verb": verb, "body": body, "res": None, "taken": False, "t": time.time()}
                self.jobs[job["id"]] = job
                self.queue[uid].append(job)
                self.cv.notify_all()
            end = time.time() + timeout
            while job["res"] is None:
                left = end - time.time()
                if left <= 0 or (not job["taken"] and time.time() - job["t"] > 40 and not self.online(uid)):
                    self._drop(job)
                    if left <= 0:
                        raise TimeoutError()
                    raise Offline()
                self.cv.wait(min(left, 5))
            return job["res"]

    def _drop(self, job):
        if self.jobs.pop(job["id"], None):
            if job["taken"]:
                self.busy[job["user"]] -= 1
            else:
                try:
                    self.queue[job["user"]].remove(job)
                except ValueError:
                    pass

    def poll(self, uid, wait=25):
        """도우미가 물어 옴: 일이 생기면 바로, 없으면 wait 초 뒤 None."""
        end = time.time() + wait
        with self.cv:
            while True:
                AGENTS.touch(uid)
                if self.queue[uid]:
                    job = self.queue[uid].popleft()
                    job["taken"] = True
                    self.busy[uid] += 1
                    return job
                left = end - time.time()
                if left <= 0:
                    return None
                self.cv.wait(min(left, 5))

    def payload(self, uid, jid):
        """도우미가 가져간 일에 딸린 내용. 남의 일 · 없는 일이면 None."""
        with self.cv:
            job = self.jobs.get(jid)
            return job["body"] if job and job["user"] == uid and job["taken"] else None

    def result(self, uid, jid, res):
        with self.cv:
            job = self.jobs.get(jid)
            if not job or job["user"] != uid or not job["taken"]:      # 남의 일 · 없는 일에는 답할 수 없음
                return False
            del self.jobs[jid]
            self.busy[uid] -= 1
            job["res"] = res
            AGENTS.touch(uid)
            self.cv.notify_all()
            return True


HUB = Hub()
GET_API = {"ping", "list", "rotation", "cbf", "bk", "cll", "closemail", "mailhint", "file", "inbprep", "codrates", "mailwho"}     # 읽기만. 도우미 쪽에서도 이것만 받음 (inbprep = INBOUND 미리보기, mailwho = 회신할 메일의 보낸 사람 · 받는 사람)


# ---------- 폰에서 쓴 메일 보내기: 같은 메일이 두 번 나가지 않게 · 너무 많이 나가지 않게 ----------
class Sends:
    PER_HOUR = 30

    def __init__(self):
        self.lock = threading.Lock()
        self.done = {}                       # (사람, 메일 번호표) -> (끝난 때, 결과)   10분 동안 기억
        self.when = collections.defaultdict(list)

    def seen(self, uid, n):
        with self.lock:
            cut = time.time() - 600
            self.done = {k: v for k, v in self.done.items() if v[0] > cut}
            r = self.done.get((uid, n))
            return r[1] if r else None

    def allow(self, uid):
        with self.lock:
            cut = time.time() - 3600
            self.when[uid] = [t for t in self.when[uid] if t > cut]
            if len(self.when[uid]) >= self.PER_HOUR:
                return False
            self.when[uid].append(time.time())
            return True

    def keep(self, uid, n, res):
        with self.lock:
            self.done[(uid, n)] = (time.time(), res)


SENDS = Sends()


# ---------- 알림 (Web Push: RFC 8291 내용 암호화 + RFC 8292 VAPID) ----------
try:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    PUSH_OK = True
except Exception:                      # 꾸러미가 없는 PC: 알림만 꺼짐
    PUSH_OK = False
PUSH_HOST = re.compile(r"(^|\.)(fcm\.googleapis\.com|push\.apple\.com|push\.services\.mozilla\.com|notify\.windows\.com)$")
PUSH_EVERY = 180                       # 메일함을 물어 보는 간격(초)


def b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def b64d(s):
    s = str(s)
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def push_encrypt(p256dh, auth, plain):
    """알림 글을 그 기기만 풀 수 있게 (aes128gcm). 돌려주는 것 = 알림 서비스에 보낼 몸통."""
    ua_pub, auth = b64d(p256dh), b64d(auth)
    ua = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub)
    me = ec.generate_private_key(ec.SECP256R1())
    me_pub = me.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    ikm = HKDF(hashes.SHA256(), 32, auth, b"WebPush: info\x00" + ua_pub + me_pub).derive(me.exchange(ec.ECDH(), ua))
    salt = os.urandom(16)
    cek = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\x00").derive(ikm)
    return salt + struct.pack(">IB", 4096, len(me_pub)) + me_pub + AESGCM(cek).encrypt(nonce, plain + b"\x02", None)


class Push:
    def __init__(self):
        self.lock = threading.Lock()
        self.d = _load_json(PUSH_FILE) if PUSH_OK else {}
        self.d.setdefault("subs", {})
        self.d.setdefault("seen", {})
        self.priv = None
        self.jwt = {}                                   # 알림 서비스 -> (만든 때, 토큰)

    def _save(self):
        _save_json(PUSH_FILE, self.d)

    def key(self):
        """이 서버의 알림 열쇠(공개 쪽). 처음 부를 때 만든다."""
        with self.lock:
            if not self.priv:
                if not self.d.get("priv"):
                    k = ec.generate_private_key(ec.SECP256R1())
                    self.d["priv"] = b64u(k.private_numbers().private_value.to_bytes(32, "big"))
                    self.d["pub"] = b64u(k.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
                    self._save()
                self.priv = ec.derive_private_key(int.from_bytes(b64d(self.d["priv"]), "big"), ec.SECP256R1())
            return self.d["pub"]

    def users(self):
        with self.lock:
            return [u for u, L in self.d["subs"].items() if L]

    def add(self, uid, endpoint, p256dh, auth, link=""):
        with self.lock:
            L = [x for x in self.d["subs"].get(uid, []) if x.get("e") != endpoint]
            L.append({"e": endpoint, "p": p256dh, "a": auth, "lk": link, "t": int(time.time())})
            self.d["subs"][uid] = L[-12:]              # 한 사람에 기기 12대까지 (오래된 것부터 밀려남)
            self._save()

    def remove(self, uid, endpoint):
        with self.lock:
            L = self.d["subs"].get(uid, [])
            n = [x for x in L if x.get("e") != endpoint]
            if len(n) != len(L):
                self.d["subs"][uid] = n
                self._save()

    def has(self, uid, endpoint):
        with self.lock:
            return any(x.get("e") == endpoint for x in self.d["subs"].get(uid, []))

    def _auth(self, endpoint):
        u = urllib.parse.urlsplit(endpoint)
        aud = "%s://%s" % (u.scheme, u.netloc)
        with self.lock:
            j = self.jwt.get(aud)
            if j and time.time() - j[0] < 6 * 3600:
                return j[1]
        # sub = 연락처(형식상 꼭 있어야 함). 사람 · 서버 주소를 바깥에 알리지 않으려고 기본은 뜻 없는 주소. phone-server.json 의 "pushContact" 로 바꿀 수 있음.
        head = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
        body = b64u(json.dumps({"aud": aud, "exp": int(time.time()) + 12 * 3600, "sub": CFG.get("pushContact")}, separators=(",", ":")).encode())
        self.key()
        r, s_ = decode_dss_signature(self.priv.sign((head + "." + body).encode("ascii"), ec.ECDSA(hashes.SHA256())))
        tok = "vapid t=%s.%s.%s, k=%s" % (head, body, b64u(r.to_bytes(32, "big") + s_.to_bytes(32, "big")), self.d["pub"])
        with self.lock:
            self.jwt[aud] = (time.time(), tok)
        return tok

    def send(self, uid, note, only=None):
        """그 사람의 기기들로 알림. 보낸 수를 돌려줌. 없어진 기기(404 · 410)는 지움."""
        if not PUSH_OK:
            return 0
        with self.lock:
            subs = list(self.d["subs"].get(uid, []))
        live = {_sha(t) for t, u in CFG.get("links").items() if u == uid}
        data, sent = json.dumps(note, ensure_ascii=False).encode("utf-8"), 0
        for x in subs:
            if only and x.get("e") != only:
                continue
            if x.get("lk") and x["lk"] not in live:      # 없앤 공유 링크로 켠 알림: 더 보내지 않고 지움
                self.remove(uid, x["e"])
                continue
            try:
                req = urllib.request.Request(x["e"], data=push_encrypt(x["p"], x["a"], data), method="POST", headers={
                    "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": "14400", "Urgency": "high",
                    "Authorization": self._auth(x["e"])})
                with urllib.request.urlopen(req, timeout=20) as r:
                    r.read()
                sent += 1
            except urllib.error.HTTPError as e:
                if e.code in (404, 410):
                    self.remove(uid, x["e"])
                log("push: HTTP %d  %s" % (e.code, urllib.parse.urlsplit(x["e"]).netloc))
            except Exception as e:
                log("push: %r" % (e,))
        return sent

    def fresh(self, uid, items):
        """메일 목록에서 처음 보는 것. 그 사람을 처음 볼 때는 전부 '이미 본 것'으로 치고 아무것도 알리지 않음."""
        keys = {}
        for m in items:
            keys[hashlib.sha1(("%s|%s|%s" % (m.get("sub"), m.get("when"), m.get("from"))).encode("utf-8")).hexdigest()[:16]] = m
        with self.lock:
            first = uid not in self.d["seen"]
            old = set(self.d["seen"].get(uid, []))
            new = [] if first else [m for k, m in keys.items() if k not in old]
            if first or new or len(old - set(keys)) > 200:
                self.d["seen"][uid] = sorted(set(keys) | (old if len(old) < 3000 else set()))
                self._save()
        cut = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() - 12 * 3600))     # 한참 전 메일이 뒤늦게 목록에 들어온 것은 알리지 않음
        return [m for m in new if str(m.get("when") or "") >= cut]


PUSH = Push()


def watch_once(state, uid, started):
    """한 사람: 도우미가 살아 있나 보고, 살아 있으면 메일 목록을 물어 새 메일을 알림."""
    st = state.setdefault(uid, {"off": False, "bad": 0, "t": 0})
    seen = AGENTS.info(uid).get("seen") or 0
    if not seen:
        return                                           # 도우미를 붙인 적이 없는 사람
    if not HUB.online(uid):
        if not st["off"] and time.time() - seen > 360 and time.time() - started > 420:
            st["off"] = True
            PUSH.send(uid, {"title": "회사 PC 응답 없음", "tag": "pc", "body": "%s 이후로 회사 PC 가 응답하지 않아요. PC 가 켜져 있고 윈도우에 로그인돼 있는지 확인이 필요해요. 그동안 새 플랜 알림 · 메일함 · 메일 보내기가 안 돼요." % time.strftime("%H:%M", time.localtime(seen))})
            log("watch: agent offline  " + uid)
        return
    if st["off"]:
        st["off"] = False
        PUSH.send(uid, {"title": "회사 PC 다시 연결됨", "tag": "pc", "body": "회사 PC 가 다시 응답해요 (%s)." % time.strftime("%H:%M")})
    if time.time() - st["t"] < PUSH_EVERY:
        return
    st["t"] = time.time()
    try:
        code, ctype, data = HUB.submit(uid, "list", {"days": "2"}, timeout=150)
        items = json.loads(data.decode("utf-8")).get("items") if code == 200 else None
    except Exception:
        items = None
    if items is None:
        st["bad"] += 1
        if st["bad"] == 2:
            PUSH.send(uid, {"title": "아웃룩 응답 없음", "tag": "pc", "body": "회사 PC 는 켜져 있는데 아웃룩이 메일 목록을 주지 않아요. 아웃룩이 닫혔거나 멈춘 것 같아요."})
            log("watch: outlook not answering  " + uid)
        return
    if st["bad"] >= 2:
        PUSH.send(uid, {"title": "아웃룩 다시 응답함", "tag": "pc", "body": "메일 목록을 다시 읽을 수 있어요 (%s)." % time.strftime("%H:%M")})
    st["bad"] = 0
    new = PUSH.fresh(uid, items)
    if new:
        new.sort(key=lambda m: str(m.get("when") or ""), reverse=True)
        line = lambda m: "%s — %s" % (str(m.get("from") or "")[:30], str(m.get("sub") or "")[:90])
        note = ({"title": "새 플랜 메일", "body": line(new[0])} if len(new) == 1
                else {"title": "새 플랜 메일 %d건" % len(new), "body": "\n".join(line(m) for m in new[:4]) + ("\n…" if len(new) > 4 else "")})
        note["tag"] = "mail"
        n = PUSH.send(uid, note)
        log("watch: %d new mail(s) -> %d device(s)  %s" % (len(new), n, uid))


def watcher():
    started, state = time.time(), {}
    try:
        gap0 = os.path.getmtime(BEAT_FILE)
    except OSError:
        gap0 = 0
    told = not gap0 or started - gap0 < 600               # 10분 넘게 꺼져 있었으면 다시 켜졌다고 한 번 알림
    while True:
        try:
            with open(BEAT_FILE, "w") as f:
                f.write(str(int(time.time())))
            if not told and time.time() - started > 45:
                told = True
                for uid in PUSH.users():
                    PUSH.send(uid, {"title": "폰 서버 다시 켜짐", "tag": "pc", "body": "%s 부터 %s 까지 폰 서버가 꺼져 있었어요 (PC 재시작 등). 그 사이에 온 플랜은 메일함에서 확인해 주세요." % (
                        time.strftime("%m-%d %H:%M", time.localtime(gap0)), time.strftime("%H:%M", time.localtime(started)))})
            for uid in PUSH.users():
                if CFG.user(uid):                         # 없앤 아이디는 건너뜀
                    watch_once(state, uid, started)
        except Exception as e:
            log("watch: %r" % (e,))
        time.sleep(20)
MAIL_KINDS = {"reply", "urgent", "cod"}
MAIL_ADDR = re.compile(r"^[^\s<>\"',;]{1,64}@[A-Za-z0-9.-]{3,120}$")
INB_KEYS = {"id": 600, "i": 3, "vsl": 5, "voy": 5, "pol": 3, "tag": 1, "g": 120, "again": 1}       # INBOUND 송부 때 폰이 넘길 수 있는 것 전부 (이름: 최대 글자 수)

# ---------- 내어 주는 파일 (여기 적힌 것만. 토큰 · 규칙 · 스크립트는 절대 나가지 않음) ----------
PUBLIC = {       # 로그인 전에도 필요한 것: 앱 설치 정보 · 아이콘 · 서비스 워커
    "/manifest.webmanifest": "manifest.webmanifest", "/sw.js": "sw.js",
    "/icon-32.png": "icon-32.png", "/icon-180.png": "icon-180.png", "/icon-192.png": "icon-192.png",
    "/icon-512.png": "icon-512.png", "/icon-512-mask.png": "icon-512-mask.png", "/favicon.ico": "icon-32.png",
}
PRIVATE = {"/ships.js": "ships.js", "/mail-config.js": "mail-config.js"}
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".webmanifest": "application/manifest+json; charset=utf-8", ".png": "image/png"}
JSON_T = "application/json; charset=utf-8"
_files = {}
_files_lock = threading.Lock()


def load_file(name, inject=b""):
    """(etag, 원본, gzip 또는 None). 파일이 바뀔 때만 다시 읽음."""
    p = os.path.join(ROOT, name)
    st = os.stat(p)
    key = (st.st_mtime_ns, st.st_size)
    with _files_lock:
        c = _files.get((name, inject))
        if c and c[0] == key:
            return c[1], c[2], c[3]
    with open(p, "rb") as f:
        data = f.read()
    if inject:
        data = data.replace(b"/*__ASC_DATA__*/", inject, 1)
    etag = '"%x-%x-%s"' % (st.st_mtime_ns, st.st_size, hashlib.sha1(inject).hexdigest()[:6])
    gz = None if name.endswith(".png") else gzip.compress(data, 6)
    with _files_lock:
        if len(_files) > 60:
            _files.clear()
        _files[(name, inject)] = (key, etag, data, gz)
    return etag, data, gz


LOGIN_HTML = u"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="robots" content="noindex,nofollow">
<meta name="apple-mobile-web-app-capable" content="yes"><meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="PLAN VIEWER">
<link rel="apple-touch-icon" href="icon-180.png"><link rel="icon" type="image/png" href="icon-180.png">
<link rel="manifest" href="manifest.webmanifest"><meta name="theme-color" content="#000080">
<title>PLAN VIEWER MADE BY JUNJAE</title>
<style>
*{box-sizing:border-box}
html,body{height:100%}
body{margin:0;background:#bdbdbd;color:#000;font-family:Arial,"Malgun Gothic","Apple SD Gothic Neo",sans-serif;font-size:15px;line-height:1.45;
  display:flex;align-items:center;justify-content:center;
  padding:16px max(16px,env(safe-area-inset-right,0px)) 16px max(16px,env(safe-area-inset-left,0px))}
.win{width:100%;max-width:360px;background:#fff;border:1px solid #000;box-shadow:2px 2px 0 #808080}
.tb{background:#000080;color:#fff;font-weight:700;font-size:13px;padding:5px 10px}
.body{padding:16px 16px 18px;background:#d4d0c8}
p{margin:0 0 14px}
label{display:block;font-weight:700;font-size:13px;margin:0 0 4px}
input{display:block;width:100%;font:inherit;font-size:16px;padding:10px;margin:0 0 14px;border:1px solid #000;border-radius:0;background:#fff;color:#000}
input:focus-visible,button:focus-visible{outline:2px solid #0000c8;outline-offset:1px}
button{width:100%;font:inherit;font-weight:700;font-size:16px;padding:11px;background:#d4d0c8;color:#000;border:1px solid #000;border-radius:0;
  box-shadow:inset 1px 1px 0 #fff,inset -1px -1px 0 #808080;cursor:pointer}
button:active{box-shadow:inset 1px 1px 0 #808080,inset -1px -1px 0 #fff}
.err{background:#fff;border:1px solid #d00000;color:#b00000;padding:8px 10px;margin:0 0 14px;font-size:14px}
.note{margin:14px 0 0;font-size:12.5px;color:#3a3a3a}
</style></head><body>
<form class="win" method="post" action="login">
  <div class="tb">PLAN VIEWER MADE BY JUNJAE</div>
  <div class="body">
    <p>내 아이디로 로그인해 주세요.</p>
    <!--ERR-->
    <label for="id">아이디</label>
    <input id="id" name="id" type="text" autocomplete="username" autocapitalize="none" autocorrect="off" spellcheck="false" required>
    <label for="pw">비밀번호</label>
    <input id="pw" name="password" type="password" autocomplete="current-password" required>
    <button type="submit">로그인</button>
    <p class="note">이 기기에서는 한 번만 로그인하면 돼요.</p>
  </div>
</form>
</body></html>
"""
LOGIN_CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; manifest-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "pv"
    sys_version = ""
    timeout = 60

    def log_message(self, *a):
        pass

    # ---- 요청에서 읽는 것
    def ip(self):
        x = self.headers.get("X-Forwarded-For")           # Tailscale 이 붙여 주는 접속자 주소 (맨 끝 것이 Tailscale 이 본 주소)
        return x.split(",")[-1].strip() if x else self.client_address[0]

    def https(self):
        return (self.headers.get("X-Forwarded-Proto") or "").lower() == "https"

    def token(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                return v
        return ""

    def user(self):
        uid, renew = SESS.check(self.token())
        if renew:
            self._cookie = self.cookie(self.token(), SESS.life())
        return uid

    def agent(self):
        a = self.headers.get("Authorization") or ""
        return AGENTS.user_of(a[7:].strip()) if a.startswith("Bearer ") else None

    def cookie(self, value, age):
        return "%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Lax%s" % (COOKIE, value, age, "; Secure" if self.https() else "")

    def same_origin(self):
        """다른 사이트가 이 서버로 몰래 보내는 요청을 거름 (쿠키의 SameSite 와 이중으로)."""
        o = self.headers.get("Origin")
        if o and o != "null":
            return urllib.parse.urlsplit(o).netloc.lower() == (self.headers.get("Host") or "").lower()
        site = self.headers.get("Sec-Fetch-Site")      # 브라우저가 출처를 가려 보낸 때("null")는 이것으로 판단
        if site:
            return site in ("same-origin", "none")
        return not o

    # ---- 응답
    def out(self, code, body=b"", ctype="text/plain; charset=utf-8", cache="no-store", extra=()):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "SAMEORIGIN" if getattr(self, "_frame", False) else "DENY")   # 뷰어 페이지만 자기 자신 안에 띄울 수 있음(화면 나누기의 두 칸). 다른 사이트는 못 띄움
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        if self.https():
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        if getattr(self, "_cookie", None):
            self.send_header("Set-Cookie", self._cookie)
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def redirect(self, to):
        self.out(303, b"", extra=[("Location", to)])

    def login_page(self, code=401, err=""):
        h = LOGIN_HTML.replace("<!--ERR-->", '<div class="err" role="alert">' + err + "</div>" if err else "")
        self.out(code, h, "text/html; charset=utf-8", extra=[("Content-Security-Policy", LOGIN_CSP)])

    def static(self, name, cache, inject=b""):
        self._frame = name == "index.html"
        try:
            etag, data, gz = load_file(name, inject)
        except OSError:
            return self.out(404, "not found")
        ctype = TYPES.get(os.path.splitext(name)[1], "application/octet-stream")
        if self.headers.get("If-None-Match") == etag:
            return self.out(304, b"", ctype, cache, [("ETag", etag)])
        extra = [("ETag", etag)]
        if gz is not None:
            extra.append(("Vary", "Accept-Encoding"))
            if "gzip" in (self.headers.get("Accept-Encoding") or ""):
                data = gz
                extra.append(("Content-Encoding", "gzip"))
        self.out(200, data, ctype, cache, extra)

    def api(self, uid, name, query, link=False):
        a = AGENTS.info(uid)
        if name == "me":
            return self.out(200, json.dumps({"user": uid, "name": CFG.user(uid)["name"], "pc": "" if link else a.get("pc") or "", "online": HUB.online(uid), "link": link}), JSON_T)
        if name == "pushkey":                           # 알림을 켤 때 기기가 받아 가는 이 서버의 열쇠(공개 쪽)
            return self.out(200, json.dumps({"key": PUSH.key()}), JSON_T) if PUSH_OK else self.out(404, "not found")
        if name not in GET_API:
            return self.out(404, "not found")
        if name == "inbprep" and not CFG.get("inboundLink" if link else "inbound"):
            return self.out(403, "이 길로는 INBOUND 송부를 쓸 수 없어요.")
        if name == "mailwho" and (link or not CFG.get("send")):
            return self.out(403, "이 길로는 메일을 보낼 수 없어요.")
        q = {k: v for k, v in urllib.parse.parse_qsl(query, keep_blank_values=True) if k != "t"}
        try:
            code, ctype, data = HUB.submit(uid, name, q)
        except Offline:
            if link:
                return self.out(409, "메일함을 내어 주는 회사 PC 가 응답하지 않아요. 그 PC 가 켜져 있어야 해요.")
            if not a:
                return self.out(409, "내 회사 PC 가 아직 연결돼 있지 않아요. 회사 PC 에서 phone-agent-setup 을 한 번 실행해 주세요.")
            return self.out(409, "내 회사 PC(%s)가 응답하지 않아요. PC 가 켜져 있고 윈도우에 로그인돼 있는지 확인해 주세요." % a.get("pc"))
        except TimeoutError:
            return self.out(504, "회사 PC 가 답하는 데 너무 오래 걸려요. 아웃룩이 열려 있는지 확인하고 다시 시도해 주세요.")
        self.out(code, data, ctype)

    def link_get(self, tok, rest, query):
        """공유 링크로 들어온 요청: 로그인 없이, 링크 주인의 메일함만 (읽기)."""
        ip = self.ip()
        if GUARD.blocked(ip):
            return self.out(429, "잠시 뒤에 다시 해 주세요.")
        owner = CFG.link_user(tok)
        if not owner:                              # 틀린 · 없앤 링크: 대입을 막으려고 틀린 횟수에 넣음
            GUARD.fail(ip)
            log("link REJECTED  " + ip)
            gone = "이 링크는 더 이상 쓸 수 없어요. 새 링크를 받아 주세요."
            if rest and rest.startswith("/api/"):
                return self.out(410, gone)
            return self.out(404, '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                                 '<title>PLAN VIEWER</title><body style="font:16px sans-serif;margin:24px">' + gone, "text/html; charset=utf-8")
        if not rest:
            return self.redirect("/t/%s/" % tok)   # 끝에 / 가 있어야 화면 안의 주소들이 이 링크 아래로 풀림
        if rest in ("/", "/index.html"):
            log("link open      %s  %s" % (owner, ip))
            flag = "window.__PCSRV__=%s;" % json.dumps({"send": False, "inb": bool(CFG.get("inboundLink")), "user": owner, "link": True, "push": PUSH_OK})
            return self.static("index.html", "private, no-cache", flag.encode("ascii"))
        if rest in PUBLIC:
            return self.static(PUBLIC[rest], "private, max-age=3600")
        if rest in PRIVATE:
            return self.static(PRIVATE[rest], "private, no-cache")
        if rest.startswith("/api/"):
            return self.api(owner, rest[5:], query, True)
        self.out(404, "not found")

    # ---- 길
    def do_GET(self):
        self._cookie = None; self._frame = False
        u = urllib.parse.urlsplit(self.path)
        path = u.path
        if path == "/healthz":
            return self.out(200, "ok")
        if path == "/robots.txt":
            return self.out(200, "User-agent: *\nDisallow: /\n")
        m = LINK_PATH.match(path)
        if m:
            return self.link_get(m.group(1), m.group(2), u.query)
        if path in PUBLIC:
            return self.static(PUBLIC[path], "public, max-age=3600")
        if path == "/logout":
            SESS.drop(self.token())
            self._cookie = self.cookie("", 0)
            return self.redirect("/")
        uid = self.user()
        if path == "/login":
            return self.redirect("/")
        if path in ("/", "/index.html"):
            if not uid:
                return self.login_page()
            flag = "window.__PCSRV__=%s;" % json.dumps({"send": bool(CFG.get("send")), "inb": bool(CFG.get("inbound")), "user": uid, "push": PUSH_OK})
            return self.static("index.html", "private, no-cache", flag.encode("ascii"))
        if path in PRIVATE or path.startswith("/api/"):
            if not uid:
                return self.out(401, "login")
            if path in PRIVATE:
                return self.static(PRIVATE[path], "private, no-cache")
            return self.api(uid, path[5:], u.query)
        self.out(404, "not found")

    do_HEAD = do_GET

    def do_POST(self):
        self._cookie = None; self._frame = False
        u = urllib.parse.urlsplit(self.path)
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > (MAX_RESULT if u.path == "/agent/result" else MAX_MAIL if u.path == "/api/mailsend" else MAX_BODY):
            self.close_connection = True
            return self.out(413, "too large")
        body = self.rfile.read(n) if n else b""
        if not self.same_origin():
            return self.out(403, "forbidden")
        if u.path == "/login":
            return self.login(body)
        if u.path == "/agent/register":
            return self.agent_register(body)
        if u.path.startswith("/agent/"):
            uid = self.agent()
            if not uid:
                return self.out(401, "unknown agent")
            if u.path == "/agent/whoami":
                a = AGENTS.info(uid)
                return self.out(200, json.dumps({"user": uid, "pc": a.get("pc"), "seenAgo": int(time.time() - a["seen"]) if a.get("seen") else None}), JSON_T)
            if u.path == "/agent/poll":
                job = HUB.poll(uid)
                if not job:
                    return self.out(204)
                return self.out(200, json.dumps({"id": job["id"], "verb": job.get("verb") or "GET", "name": job["name"], "q": job["q"], "body": bool(job.get("body"))}), JSON_T)
            if u.path == "/agent/payload":
                data = HUB.payload(uid, dict(urllib.parse.parse_qsl(u.query)).get("id") or "")
                return self.out(404, "gone") if data is None else self.out(200, data, JSON_T)
            if u.path == "/agent/result":
                q = dict(urllib.parse.parse_qsl(u.query))
                try:
                    code = int(q.get("code") or 500)
                except ValueError:
                    code = 500
                ok = HUB.result(uid, q.get("id") or "", (code if 200 <= code < 600 else 500, q.get("type") or "application/octet-stream", body))
                return self.out(200 if ok else 410, "ok" if ok else "gone")
            return self.out(404, "not found")
        if u.path.startswith("/api/") or LINK_PATH.match(u.path):
            uid = self.user() if u.path.startswith("/api/") else None
            if u.path.startswith("/api/") and not uid:
                return self.out(401, "login")
            if u.path == "/api/inbsend" and uid and CFG.get("inbound"):
                return self.inbound_send(uid, body)
            if u.path == "/api/mailsend" and uid and CFG.get("send"):
                return self.mail_send(uid, body)
            lm = LINK_PATH.match(u.path)
            if u.path in ("/api/pushsub", "/api/pushtest") and uid:
                return self.push_api(uid, u.path[5:], body)
            if lm and lm.group(2) in ("/api/pushsub", "/api/pushtest"):              # 공유 링크로 보는 기기도 알림을 켤 수 있음 (링크를 없애면 그 알림도 끊김)
                ip = self.ip()
                if GUARD.blocked(ip):
                    return self.out(429, "잠시 뒤에 다시 해 주세요.")
                owner = CFG.link_user(lm.group(1))
                if not owner:
                    GUARD.fail(ip)
                    return self.out(410, "이 링크는 더 이상 쓸 수 없어요. 새 링크를 받아 주세요.")
                return self.push_api(owner, lm.group(2)[5:], body, _sha(lm.group(1)))
            if lm and lm.group(2) == "/api/inbsend" and CFG.get("inboundLink"):      # 공유 링크로 INBOUND 송부 (따로 켠 때만)
                ip = self.ip()
                if GUARD.blocked(ip):
                    return self.out(429, "잠시 뒤에 다시 해 주세요.")
                owner = CFG.link_user(lm.group(1))
                if not owner:
                    GUARD.fail(ip)
                    log("link REJECTED  " + ip)
                    return self.out(410, "이 링크는 더 이상 쓸 수 없어요. 새 링크를 받아 주세요.")
                return self.inbound_send(owner, body, True)
            return self.out(403, "폰에서는 메일 쓰기 · 보내기를 하지 않아요. 회사 PC 의 뷰어에서 해 주세요.")
        self.out(404, "not found")

    def inbound_send(self, uid, body, link=False):
        """INBOUND 송부: 정해진 항목만 추려서 그 사람 회사 PC 도우미에게 맡김 (보내는 것은 그 PC 의 아웃룩)."""
        try:
            j = json.loads(body.decode("utf-8"))
            q = {k: str(j[k]) for k in INB_KEYS if k in j and j[k] is not None}
        except Exception:
            return self.out(400, "bad request")
        if not q.get("id") or any(len(v) > INB_KEYS[k] for k, v in q.items()):
            return self.out(400, "bad request")
        log("inbound send%s  %s  %s" % (" (link)" if link else "   ", uid, self.ip()))
        a = AGENTS.info(uid)
        try:
            code, ctype, data = HUB.submit(uid, "inbsend", q, verb="POST")
        except Offline:
            if link:
                return self.out(409, "메일을 보내 줄 회사 PC 가 응답하지 않아요. 그 PC 가 켜져 있어야 해요.")
            return self.out(409, "내 회사 PC(%s)가 응답하지 않아요. PC 가 켜져 있고 윈도우에 로그인돼 있는지 확인해 주세요." % (a.get("pc") or ""))
        except TimeoutError:
            return self.out(504, "회사 PC 가 답하는 데 너무 오래 걸려요. 보냈는지는 메일함(부산 운항팀)에서 확인해 주세요.")
        self.out(code, data, ctype)

    def push_api(self, uid, name, body, link=""):
        """알림 켜기 · 끄기 · 시험: 그 기기의 알림 주소를 맡아 둠. 주소는 알려진 알림 서비스의 것만 받음(이 서버가 엉뚱한 곳으로 요청을 보내지 않게)."""
        if not PUSH_OK:
            return self.out(404, "not found")
        try:
            j = json.loads(body.decode("utf-8"))
            ep = str(j.get("endpoint") or "")
            u = urllib.parse.urlsplit(ep)
            ok = u.scheme == "https" and len(ep) <= 1000 and not u.port and "@" not in u.netloc and PUSH_HOST.search(u.hostname or "")
            if name == "pushsub" and not j.get("off"):
                k = j.get("keys") or {}
                ok = ok and len(b64d(k.get("p256dh"))) == 65 and 8 <= len(b64d(k.get("auth"))) <= 32
        except Exception:
            ok = False
        if not ok:
            return self.out(400, "이 기기의 알림 주소를 받아들일 수 없어요.")
        if name == "pushtest":
            if not PUSH.has(uid, ep):
                return self.out(404, "이 기기는 알림이 켜져 있지 않아요.")
            n = PUSH.send(uid, {"title": "PLAN VIEWER 알림 시험", "tag": "test", "body": "알림이 잘 와요. 새 플랜 메일이 들어오면 이렇게 알려 드려요 (%s)." % time.strftime("%H:%M")}, only=ep)
            if not n:
                return self.out(502, "알림 서비스가 이 기기로 보내 주지 않았어요. 알림을 껐다가 다시 켜 주세요.")
            return self.out(200, json.dumps({"sent": n}), JSON_T)
        if j.get("off"):
            PUSH.remove(uid, ep)
            log("push off  %s  %s" % (uid, self.ip()))
            return self.out(200, json.dumps({"on": False}), JSON_T)
        if not PUSH.has(uid, ep):                        # 켜 둔 기기는 뷰어를 열 때마다 다시 올림: 처음일 때만 기록
            log("push on%s  %s  %s  %s" % (" (link)" if link else "", uid, u.hostname, self.ip()))
        PUSH.add(uid, ep, str(k["p256dh"]), str(k["auth"]), link)
        self.out(200, json.dumps({"on": True}), JSON_T)

    def mail_send(self, uid, body):
        """폰에서 쓴 메일(회신 · 긴급양하 · COD): 모양만 확인하고 그 사람 회사 PC 도우미에게 맡김. 받는 사람은 도우미가 한 번 더 거르고, 보내는 것은 그 PC 의 아웃룩."""
        try:
            j = json.loads(body.decode("utf-8"))
            n, kind, mode = str(j.get("n") or ""), str(j.get("kind") or ""), ("draft" if j.get("mode") == "draft" else "send")
            to, cc, files, pics = j.get("to") or [], j.get("cc") or [], j.get("files") or [], j.get("pics") or []
            ok = (re.fullmatch(r"[A-Za-z0-9_-]{16,64}", n) and kind in MAIL_KINDS
                  and isinstance(j.get("html"), str) and 0 < len(j["html"]) <= 600000
                  and isinstance(j.get("subject", ""), str) and len(j.get("subject", "")) <= 300 and not re.search(r"[\r\n]", j.get("subject", ""))
                  and isinstance(j.get("id", ""), str) and len(j.get("id", "")) <= 600 and (kind != "reply" or j.get("id"))
                  and isinstance(to, list) and isinstance(cc, list) and len(to) + len(cc) <= 60
                  and all(isinstance(a, str) and MAIL_ADDR.fullmatch(a) for a in to + cc)
                  and isinstance(j.get("png", ""), str)
                  and isinstance(pics, list) and len(pics) <= 3          # 본문 안의 다른 그림 (반짝이는 베이 3D 그림): 우리 번호표 · 단순한 파일 이름만
                  and all(isinstance(p, dict) and isinstance(p.get("b64"), str) and isinstance(p.get("cid"), str) and isinstance(p.get("name"), str)
                          and re.fullmatch(r"[a-z0-9]{1,24}@ascviewer", p["cid"]) and p["cid"] != "bayplan@ascviewer"
                          and re.fullmatch(r"[a-z0-9]{1,24}\.(gif|png)", p["name"]) for p in pics)
                  and isinstance(files, list) and len(files) <= 3
                  and all(isinstance(f, dict) and isinstance(f.get("name"), str) and isinstance(f.get("b64"), str)
                          and re.fullmatch(r"[^\\/:*?\"<>|\r\n]{1,120}\.(asc|edi)", f["name"], re.I) for f in files))
        except Exception:
            ok = False
        if not ok:
            return self.out(400, "메일 내용을 읽지 못했어요. 뷰어를 새로고침한 뒤 다시 해 주세요.")
        if mode == "send" and not to:
            return self.out(400, "받는 사람이 없어요.")
        old = SENDS.seen(uid, n)
        if old:                                   # 같은 메일을 또 누름(응답을 못 받고 다시 시도): 다시 보내지 않고 앞의 결과를 돌려줌
            return self.out(old[0], old[2], old[1])
        if not SENDS.allow(uid):
            return self.out(429, "한 시간에 보낼 수 있는 메일 수를 넘었어요. 잠시 뒤에 다시 해 주세요.")
        a = AGENTS.info(uid)
        log("mail %s %s  %s  to=%d cc=%d files=%d  %s" % (mode, kind, uid, len(to), len(cc), len(files), self.ip()))
        clean = json.dumps({"kind": kind, "mode": mode, "id": j.get("id") or "", "subject": j.get("subject") or "", "html": j["html"], "to": to, "cc": cc,
                            "png": j.get("png") or "", "pics": [{"cid": p["cid"], "name": p["name"], "b64": p["b64"]} for p in pics],
                            "files": [{"name": f["name"], "b64": f["b64"]} for f in files]}, ensure_ascii=False).encode("utf-8")
        try:
            res = HUB.submit(uid, "mailsend", {"n": n}, verb="POST", body=clean)
        except Offline:
            return self.out(409, "내 회사 PC(%s)가 응답하지 않아요. PC 가 켜져 있고 윈도우에 로그인돼 있는지 확인해 주세요. 메일은 나가지 않았어요." % (a.get("pc") or ""))
        except TimeoutError:
            return self.out(504, "회사 PC 가 답하는 데 너무 오래 걸려요. 나갔는지는 회사 메일의 보낸 편지함에서 확인해 주세요.")
        if res[0] == 403 or res[0] == 404:
            return self.out(409, "회사 PC 의 뷰어가 예전 버전이라 폰에서 쓴 메일을 못 보내요. 회사 PC 에 새 배포본을 설치해 주세요.")
        if res[0] == 200:
            SENDS.keep(uid, n, res)
        self.out(res[0], res[2], res[1])

    def login(self, body):
        ip = self.ip()
        if GUARD.blocked(ip):
            log("login blocked  " + ip)
            return self.login_page(429, "여러 번 틀려서 잠시 잠겼어요. 15분 뒤에 다시 해 주세요.")
        f = urllib.parse.parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True)
        uid = check_login((f.get("id") or [""])[0], (f.get("password") or [""])[0])
        if not uid:
            GUARD.fail(ip)
            log("login FAILED   " + ip)
            time.sleep(1)
            return self.login_page(401, "아이디 또는 비밀번호가 맞지 않아요.")
        GUARD.ok(ip)
        log("login ok       %s  %s" % (uid, ip))
        self._cookie = self.cookie(SESS.new(uid), SESS.life())
        self.redirect("/")

    def agent_register(self, body):
        """회사 PC 의 도우미 등록: 그 사람의 아이디 · 비밀번호를 한 번 확인하고 그 PC 만 쓰는 열쇠를 내어 줌 (비밀번호는 PC 에 남지 않음)."""
        ip = self.ip()
        if GUARD.blocked(ip):
            return self.out(429, "locked")
        try:
            j = json.loads(body.decode("utf-8"))
            uid = check_login(j.get("id"), j.get("password"))
            pc = str(j.get("pc") or "")
        except Exception:
            return self.out(400, "bad request")
        if not uid:
            GUARD.fail(ip)
            log("agent register FAILED  " + ip)
            time.sleep(1)
            return self.out(401, "wrong id or password")
        GUARD.ok(ip)
        log("agent registered  %s  pc=%s  %s" % (uid, pc, ip))
        self.out(200, json.dumps({"user": uid, "key": AGENTS.register(uid, pc)}), JSON_T)


class Server(ThreadingHTTPServer):
    allow_reuse_address = False      # 같은 포트에 두 번 뜨지 않게 (윈도우에서는 True 면 겹쳐 뜸)
    allow_reuse_port = False
    daemon_threads = True
    request_queue_size = 64

    def handle_error(self, request, client_address):
        e = sys.exc_info()[1]
        if not isinstance(e, (ConnectionError, TimeoutError)):
            log("error: %r" % (e,))


# ---------- 사람 관리 (명령줄) ----------
def admin(argv):
    cmd, args = argv[0], argv[1:]
    c = read_config()
    users = c.setdefault("users", [])
    find = lambda uid: next((u for u in users if str(u.get("id")).lower() == uid), None)
    if cmd == "--users":
        ag = _load_json(AGENT_FILE)
        for u in users:
            a = ag.get(str(u["id"]).lower()) or {}
            seen = a.get("seen") or 0
            print("%-12s %-10s pc=%-18s %s" % (u["id"], u.get("name") or "", a.get("pc") or "(none)",
                  "never polled" if not seen else "last poll %ds ago" % (time.time() - seen)))
        return 0
    if cmd in ("--link", "--new-link", "--del-link"):      # 공유 링크: 가진 사람은 로그인 없이 그 사람(기본: 첫 번째 사람)의 메일함을 봄
        uid = (args[0].strip().lower() if args else str(users[0]["id"]).lower() if users else "")
        if not find(uid):
            print("no such user: " + uid)
            return 1
        links = c.setdefault("links", [])
        mine = [k for k in links if str(k.get("user")).lower() == uid]
        if cmd != "--link" or not mine:
            for k in mine:
                links.remove(k)                             # 새로 만들면 앞의 링크는 그 자리에서 못 쓰게 됨
            mine = []
            if cmd != "--del-link":
                mine = [{"user": uid, "token": secrets.token_urlsafe(18)}]
                links.extend(mine)
            write_config(c)
        if not mine:
            print("link removed: " + uid)
            return 0
        base = ""
        try:
            with open(os.path.join(ROOT, "phone-agent-server.txt"), encoding="utf-8-sig") as f:
                base = f.read().strip().rstrip("/")
        except OSError:
            pass
        print("%s/t/%s/" % (base or "https://<server address>", mine[0]["token"]))
        return 0
    if not args:
        print("user id is missing")
        return 1
    uid = args[0].strip().lower()
    u = find(uid)
    if cmd == "--add-user":
        if u:
            print("already there: " + uid)
            return 1
        u = {"id": uid, "name": args[1] if len(args) > 1 else "", "password": new_password()}
        users.append(u)
    elif cmd == "--set-password":
        if not u:
            print("no such user: " + uid)
            return 1
        u["password"] = args[1] if len(args) > 1 else new_password()
        if len(u["password"]) < 8:
            print("password must be 8 characters or longer")
            return 1
    elif cmd == "--del-user":
        if not u:
            print("no such user: " + uid)
            return 1
        users.remove(u)
        ag = _load_json(AGENT_FILE)
        if ag.pop(uid, None):
            _save_json(AGENT_FILE, ag)
        write_config(c)
        print("removed: " + uid + "  (restart not needed; that person's devices and PC are cut off)")
        return 0
    else:
        print("unknown command")
        return 1
    write_config(c)
    print("id: %s\npassword: %s" % (u["id"], u["password"]))
    return 0


def main():
    made = init_config()
    if "--init" in sys.argv:         # phone-setup.ps1 이 부름: 설정 파일만 만들고 포트를 알려 줌
        print(json.dumps({"created": made, "port": CFG.get("port"), "config": CFG_FILE, "owner": next(iter(CFG.get("users")), "")}))
        return 0
    if len(sys.argv) > 1:
        return admin(sys.argv[1:])
    if sys.stderr is None:           # pythonw 로 뜬 경우: 뜻밖의 오류도 기록 파일에 남게
        try:
            sys.stdout = sys.stderr = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
        except OSError:
            pass
    port = CFG.get("port")
    try:
        srv = Server(("127.0.0.1", port), Handler)
    except OSError:
        return 0                     # 이미 떠 있음
    # 이 서버가 떠 있는 동안 PC 가 절전으로 들어가지 않게 (화면 꺼짐은 그대로)
    try:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)
    except Exception:
        pass
    log("server started on 127.0.0.1:%d" % port)
    if PUSH_OK:
        threading.Thread(target=watcher, daemon=True).start()
    try:
        srv.serve_forever()
    finally:
        log("server stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
