from pathlib import Path
import subprocess,tempfile,json,time,websocket,urllib.request
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
 p=subprocess.Popen(['google-chrome','--headless','--disable-gpu','--disable-background-networking','--disable-dev-shm-usage','--remote-debugging-port=0','--user-data-dir='+d,Path(__file__).with_name('报告.html').resolve().as_uri()],stdout=subprocess.DEVNULL)
 try:
  for _ in range(60):
   if (Path(d)/'DevToolsActivePort').exists() or p.poll() is not None:break
   time.sleep(.1)
  port=(Path(d)/'DevToolsActivePort').read_text().splitlines()[0]
  time.sleep(.65)
  target=next(i for i in json.load(urllib.request.urlopen('http://127.0.0.1:'+port+'/json')) if i['type']=='page')
  ws=websocket.create_connection(target['webSocketDebuggerUrl'],timeout=4,suppress_origin=True)
  def send(method,**params):
   ws.send(json.dumps(dict(id=1,method=method,params=params)))
   while True:
    r=json.loads(ws.recv())
    if r.get('id')==1:return r['result']
  def run(e):
   result=send('Runtime.evaluate',expression=e,returnByValue=True)['result']['value']
   print(result)
   return result
  for width in [1280,390]:
   send('Emulation.setDeviceMetricsOverride',width=width,height=850,deviceScaleFactor=1,mobile=False)
   assert run("document.querySelectorAll('details').forEach(x=>x.open=true); [document.documentElement.scrollWidth===document.documentElement.clientWidth,innerWidth,document.querySelector('#hits').textContent]")==[True,width,'显示 21 条']
  assert run("""document.querySelector('button[data-n=G]').click();document.querySelector('button[data-a="纠错"]').click();document.querySelectorAll('article:not([hidden])').length""")==6
  assert not run("location.hash='C02';jump();document.querySelector('#C02').hidden")
  ws.close()
 finally:
  p.terminate();p.wait()
