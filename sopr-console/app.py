"""Single operator console. Keep on loopback."""
import json, os, time, sqlite3, socket, statistics, threading, secrets
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import psutil
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("SOPR_DATA", Path.home() / ".sopr-console"))
DATA.mkdir(mode=0o700, exist_ok=True)
DB = DATA / "console.db"
HOST = "127.0.0.1:8765"
TOKEN = secrets.token_urlsafe(32)


from contextlib import contextmanager, closing


@contextmanager
def connect():
    with closing(sqlite3.connect(DB, timeout=10)) as db, db:
        yield db


def init():
    with connect() as db:
        db.executescript("""
        pragma journal_mode=WAL;
        create table if not exists samples(t integer, data text);
        create index if not exists times on samples(t);
        create table if not exists ledger(id integer primary key, day text default (date('now')), agent text, amount integer, cost integer, fee integer, referral text);
        create table if not exists events(t integer, message text);
        """)
    key = DATA / "backup.key"
    if not key.exists():
        with key.open("xb") as f:
            f.write(Fernet.generate_key())


def backup():
    tmp = DATA / "snapshot.tmp"
    try:
        with connect() as db:
            dest = sqlite3.connect(tmp)
            try:
                db.backup(dest)
            finally:
                dest.close()
        out = DATA / (time.strftime("%Y-%m-%d") + ".enc")
        pending = out.with_suffix(".pending")
        pending.write_bytes(Fernet((DATA / "backup.key").read_bytes()).encrypt(tmp.read_bytes()))
        pending.replace(out)
    finally:
        tmp.unlink(missing_ok=True)


def probe(target):
    samples = []
    for _ in range(3):
        start = time.monotonic()
        try:
            with socket.create_connection((target["host"], target["port"]), timeout=1):
                samples.append(round(1000 * (time.monotonic() - start), 1))
        except OSError:
            pass
    return dict(name=target["name"], game=target.get("game",""), user=target.get("user",""),
                ms=statistics.median(samples) if samples else None,
                spread=round(statistics.pstdev(samples),1) if len(samples)>1 else None,
                failed=3-len(samples))


def sale(data):
    amount, cost, rate, discount = [int(data[k]) for k in ("amount","cost","rate","discount")]
    if not (0 <= discount <= amount <= 10**12 and 0 <= cost <= 10**12 and 0 <= rate <= 100):
        raise ValueError()
    net = amount-discount
    with connect() as db:
        db.execute("insert into ledger(agent,amount,cost,fee,referral) values(?,?,?,?,?)",
                   (str(data["agent"])[:60],net,cost,net*rate//100,str(data.get("referral",""))[:60]))
        db.execute("insert into events values(?,?)",(int(time.time()),"ثبت فروش"))


def monitor(targets):
    last, stamp = psutil.net_io_counters(), time.monotonic()
    alerts = set()
    with ThreadPoolExecutor(max_workers=8) as pool:
        while True:
            try:
                routes = list(pool.map(probe,targets))
                now, io = time.monotonic(), psutil.net_io_counters()
                elapsed = max(.01, now-stamp)
                row = dict(cpu=psutil.cpu_percent(), ram=psutil.virtual_memory().percent,
                           disk=psutil.disk_usage(str(DATA)).percent, routes=routes)
                for key in ("bytes_recv","bytes_sent"):
                    row[key] = round(max(0,getattr(io,key)-getattr(last,key))*8/elapsed/1e6,2)
                last,stamp = io,now
                current = {k+" ≥ 90%" for k in ("cpu","ram","disk") if row[k]>=90}
                for r in routes:
                    if r["failed"] or r["ms"]>150:
                        current.add(r["name"])
                t = int(time.time())
                with connect() as db:
                    db.execute("insert into samples values(?,?)",(t,json.dumps(row)))
                    db.execute("delete from samples where t<?",(t-86400,))
                    for a in current ^ alerts:
                        db.execute("insert into events values(?,?)",(t,("هشدار " if a in current else "رفع هشدار ")+a))
                alerts=current
                if not (DATA / (time.strftime("%Y-%m-%d")+".enc")).exists():
                    backup()
            except Exception as exc:
                print("Monitor error",exc,flush=True)
            time.sleep(15)


def state():
    with connect() as db:
        history = [[t,json.loads(s)] for t,s in db.execute("select * from samples order by t desc limit 120")][::-1]
        sales = db.execute("select * from ledger order by id desc limit 100").fetchall()
        reports = db.execute("""select substr(day,1,7),agent,sum(amount),sum(fee),sum(amount-cost-fee)
            from ledger group by 1,2 order by 1 desc""").fetchall()
        daily = db.execute("select day,sum(amount),sum(amount-cost-fee) from ledger group by day order by day desc limit 31").fetchall()
        events = db.execute("select * from events order by t desc limit 50").fetchall()
    return dict(history=history,sales=sales,reports=reports,daily=daily,events=events)


class Handler(BaseHTTPRequestHandler):
    def send(self,body,kind="application/json"):
        self.send_response(200)
        self.send_header("Content-Type",kind+"; charset=utf-8")
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host")!=HOST:
            return self.send_error(403)
        if self.path=="/":
            return self.send((ROOT/"index.html").read_text(encoding="utf8").replace("__TOKEN__",TOKEN).encode(),"text/html")
        if self.path=="/state" and self.headers.get("X-Key")==TOKEN:
            return self.send(json.dumps(state()).encode())
        self.send_error(404)

    def do_POST(self):
        if self.path!="/sale" or self.headers.get("Host")!=HOST or self.headers.get("X-Key")!=TOKEN:
            return self.send_error(403)
        try:
            size=int(self.headers["Content-Length"])
            if not 0<size<=4096:
                raise ValueError()
            sale(json.loads(self.rfile.read(size)))
        except (ValueError,TypeError,KeyError,OverflowError):
            return self.send_error(400)
        self.send(b"{}")


if __name__=="__main__":
    init()
    config=DATA/"targets.json"
    targets=json.loads(config.read_text(encoding="utf8")) if config.exists() else []
    server=ThreadingHTTPServer(("127.0.0.1",8765),Handler)
    threading.Thread(target=monitor,args=(targets,),daemon=True).start()
    print("http://"+HOST,flush=True)
    server.serve_forever()
