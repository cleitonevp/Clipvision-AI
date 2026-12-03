import os,json,uuid,subprocess,threading,urllib.request
from pathlib import Path
from flask import Flask,request,jsonify,send_from_directory,render_template_string
app=Flask(__name__); root=Path(__file__).parent/'projects'; root.mkdir(exist_ok=True); jobs={}
def ff(*args): subprocess.run(['ffmpeg','-nostdin','-y',*map(str,args)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def analyze(k):
 j=jobs[k]; p=root/k
 try:
  from faster_whisper import WhisperModel
  j['status']='Transcrevendo'; model=WhisperModel(os.getenv('WHISPER_MODEL','small'),device='cpu',compute_type='int8'); seg,_=model.transcribe(str(p/'source.mp4'),vad_filter=True); rows=[{'start':round(s.start,2),'end':round(s.end,2),'text':s.text} for s in seg]; j['status']='Selecionando momentos'; clips=[]
  for i in range(0,len(rows),100):
   chunk=rows[max(0,i-8):i+108]; prompt='Analise a transcrição em português. Sugira apenas momentos autônomos interessantes, sem inventar fatos. Retorne JSON objeto com clips, cada um com start,end,title,cover,reason,format (vertical ou horizontal). Vertical 20-180 segundos, preferir 20-60; horizontal 60-480 segundos. Use timestamps reais. Transcrição: '+json.dumps(chunk,ensure_ascii=False)
   req=urllib.request.Request(os.getenv('OLLAMA_URL','http://localhost:11434')+'/api/generate',data=json.dumps({'model':os.getenv('OLLAMA_MODEL','qwen2.5:7b'),'prompt':prompt,'format':'json','stream':False}).encode(),headers={'Content-Type':'application/json'}); result=json.loads(urllib.request.urlopen(req,timeout=600).read()); candidates=json.loads(result['response']).get('clips',[])
   for c in candidates:
    try:
     a,b=float(c['start']),float(c['end']); f=c['format']; lo,hi=(20,180) if f=='vertical' else (60,480)
     if f not in ('vertical','horizontal') or a<chunk[0]['start'] or b>chunk[-1]['end'] or not lo<=b-a<=hi: continue
     if any(x['format']==f and abs(x['start']-a)<15 for x in clips): continue
     clips.append(dict(start=a,end=b,format=f,title=str(c['title']),cover=str(c.get('cover','')),reason=str(c.get('reason',''))))
    except (KeyError,ValueError,TypeError): continue
  j.update(status='Pronto',clips=sorted(clips,key=lambda c:c['start']))
 except Exception as e: j['status']='Erro: '+str(e)
@app.post('/upload')
def upload():
 f=request.files.get('video');
 if not f:return jsonify(error='Envie um arquivo de vídeo'),400
 k=uuid.uuid4().hex; p=root/k;p.mkdir();f.save(p/'source.mp4');jobs[k]={'status':'Na fila','clips':[]};threading.Thread(target=analyze,args=(k,),daemon=True).start();return jsonify(id=k)
@app.get('/status/<k>')
def status(k):return jsonify(jobs.get(k,{'status':'Projeto não encontrado','clips':[]}))
@app.get('/media/<k>/<name>')
def media(k,name):return send_from_directory(root/k,name)
@app.post('/export/<k>')
def export(k):
 j=jobs.get(k); p=root/k
 if not j:return jsonify(error='Projeto inexistente'),404
 data=request.json; ids=data.get('ids',[]); mode=data.get('mode'); out=uuid.uuid4().hex
 try:
  chosen=[j['clips'][int(i)] for i in ids]; files=[]
  if mode=='montage':
   merged=[]
   for c in sorted(chosen,key=lambda x:x['start']):
    if merged and c['start']<=merged[-1]['end']:merged[-1]['end']=max(merged[-1]['end'],c['end'])
    else:merged.append(dict(c))
   chosen=merged
  for i,c in enumerate(chosen):
   vertical=mode=='vertical'; w,h=(1080,1920) if vertical else (1920,1080); name=f'{out}_{i}.mp4'; vf=f'scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30'; ff('-ss',c['start'],'-i',p/'source.mp4','-t',c['end']-c['start'],'-vf',vf,'-c:v','libx264','-preset','fast','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',p/name);files.append(name)
  if mode=='montage' and files:
   listing=p/(out+'.txt');listing.write_text('\n'.join("file '"+n+"'" for n in files)); name=out+'.mp4';ff('-f','concat','-safe','0','-i',listing,'-c','copy',p/name);files=[name]
  return jsonify(files=files)
 except Exception as e:return jsonify(error=str(e)),500
@app.get('/sw.js')
def sw():return send_from_directory(Path(__file__).parent/'static','sw.js',mimetype='application/javascript')
@app.get('/')
def home():return render_template_string((Path(__file__).parent/'index.html').read_text())
if __name__=='__main__':app.run(port=7860,threaded=True)
