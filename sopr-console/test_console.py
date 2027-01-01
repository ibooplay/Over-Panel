import tempfile, os, socket, threading, urllib.request, json
from pathlib import Path
with tempfile.TemporaryDirectory() as d:
    os.environ["SOPR_DATA"]=d
    import app
    app.init()
    app.sale(dict(agent="test",amount=100,cost=20,discount=10,rate=10))
    assert app.state()["reports"][0][-1]==61
    app.backup()
    assert app.Fernet((Path(d)/"backup.key").read_bytes()).decrypt(next(Path(d).glob("*.enc")).read_bytes()).startswith(b"SQLite")
    with app.ThreadingHTTPServer(("127.0.0.1",0),app.Handler) as http:
        app.HOST="127.0.0.1:"+str(http.server_port)
        threading.Thread(target=http.serve_forever,daemon=True).start()
        assert app.probe(dict(name="local",host="127.0.0.1",port=http.server_port))["failed"]==0
        req=urllib.request.Request("http://"+app.HOST+"/state",headers={"X-Key":app.TOKEN})
        assert json.load(urllib.request.urlopen(req))["sales"][0][3]==90
        http.shutdown()
print("ok")