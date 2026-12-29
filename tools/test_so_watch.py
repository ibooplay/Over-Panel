import importlib.util
import sqlite3
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock

spec = importlib.util.spec_from_file_location("direct", Path(__file__).resolve().parents[1] / "services/overpanel-direct.py")
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)
with tempfile.TemporaryDirectory() as tmp:
    d.DB_DIR = tmp
    d.WATCH_FILE = tmp + "/watch.json"
    d.PANEL_DB = tmp + "/test.db"
    db = sqlite3.connect(d.PANEL_DB)
    db.execute("create table inbounds(id integer primary key,port integer,remark text,enable integer)")
    db.executemany("insert into inbounds values(?,?,?,?)",[(i,1000+i,"test",i!=3) for i in range(1,502)])
    db.commit()
    db.close()
    d._sync_native_wg_inbounds = lambda: None
    d.get_listening_ports = lambda: (set(range(1001,1502)),set())
    d.sh = lambda *a: "active"
    d.cmd_watch_status = d.load_watch
    d.probe_sni = Mock(return_value={"ok":True,"rttMs":12})
    d.save_watch({"items":[{"inboundId":i,"sni":"example.test"} for i in range(1,503)]})
    result = d.cmd_check_all()
    assert result["checked"]==500 and d.probe_sni.call_count==1
    w = result["watch"]
    assert len(w["items"])==501 and w["items"][2]["status"]=="paused"
    w["items"]=w["items"][:1]
    d.save_watch(w)
    def transition(iid,**kwargs):
        w=d.load_watch()
        w["items"][0].update(sni="new.test",failCount=0,lastFailoverAt=int(time.time()))
        d.save_watch(w)
        return {"ok":True}
    d.perform_same_tier_failover=Mock(side_effect=transition)
    d.probe_sni.return_value={"ok":False}
    assert d.cmd_check_all()["healed"]==0
    assert d.cmd_check_all()["healed"]==1
    assert d.load_watch()["items"][0]["sni"]=="new.test"
    for _ in range(22):
        assert d.cmd_check_all()["healed"]==0
    assert len(d.load_watch()["items"][0]["samples"])==20
    d.sh=lambda *a:"inactive"
    assert d.cmd_check_all()["watch"]["items"][0]["status"]=="paused"
    w=d.load_watch()
    w["enabled"]=False
    d.save_watch(w)
    assert d.cmd_check_all()["checked"]==0
    assert d.perform_same_tier_failover.call_count==1
print("Watch tests passed")
from unittest.mock import patch
import json
import subprocess
with tempfile.TemporaryDirectory() as tmp:
    d.PANEL_DB = tmp + "/wg.db"
    db = sqlite3.connect(d.PANEL_DB)
    db.execute("create table inbounds(id integer primary key,port integer,enable integer,protocol text,settings text)")
    cfg = {"secretKey":"dummy","peers":[{"publicKey":"dummy"}]}
    db.execute("insert into inbounds values(1,51820,1,'wireguard',?)",(json.dumps(cfg),))
    db.commit()
    def fake_run(args,**kw):
        if args[0]=="systemctl":
            raise subprocess.CalledProcessError(1,args)
        return subprocess.CompletedProcess(args,1,stdout="default via test dev eth0")
    spec.loader.exec_module(d)
    d.PANEL_DB = tmp + "/wg.db"
    with patch.object(d.shutil,"which",return_value="wg"), patch.object(d.subprocess,"run",side_effect=fake_run), patch.object(d.os,"makedirs"), patch.object(d,"reload_panel_xray") as reload_mock, patch.object(d,"_save_wg_config"):
        assert d._sync_native_wg_inbounds()==0
        assert db.execute("select enable from inbounds").fetchone()[0]==1
        assert reload_mock.call_count==2
        cfg["peers"][0]["enable"]=False
        db.execute("update inbounds set settings=?",(json.dumps(cfg),))
        db.commit()
        assert d._sync_native_wg_inbounds()==0
        assert db.execute("select enable from inbounds").fetchone()[0]==1
    db.close()
    d._save_wg_config(tmp+"/test.conf","dummy")
    assert Path(tmp+"/test.conf").read_text()=="dummy"
print("WireGuard rollback tests passed")
