/* Capture controls: same origin, same API key, same VRM player. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const studio = window.motionCaptureStudio;
  const base = '/v1/motions/captures';
  let session = null, task = null, pending = false, pictureURL = null;
  const active = s => s && ['waiting','running'].includes(s.state);
  const status = text => { $('captureStatus').textContent = text; };
  const json = async (suffix, opts) => (await studio.api(base+suffix,opts)).json();
  const delay = (ms, signal) => new Promise(resolve => {
    if (signal?.aborted) return resolve();
    const done = () => { clearTimeout(timer); signal?.removeEventListener('abort',done); resolve(); };
    const timer = setTimeout(done,ms);
    signal?.addEventListener('abort',done,{once:true});
  });
  function controls() {
    const running = !!task || active(session);
    $('captureStart').disabled = pending || !!task;
    $('captureStop').disabled = pending || !active(session);
    $('captureLoad').disabled = pending || !!task || !session?.recorded;
    for (const id of ['captureSource','captureCamera','captureDevices','captureFPS','captureChunk','captureDuration','captureRecord','captureRoot']) $(id).disabled = running || pending;
    $('studioMotion').disabled = !!task || pending;
    $('captureRefresh').disabled = pending || !!task;
  }
  function sourceUI() {
    const browser = $('captureSource').value === 'browser-camera';
    $('captureCameraPanel').hidden = !browser;
    $('captureSourceHint').hidden = browser;
  }
  $('captureSource').onchange = sourceUI;
  function switchPanel(capture) {
    if (!capture && (task || pending)) return;
    $('studioCapturePanel').hidden = !capture;
    $('studioMotionPanel').hidden = capture;
    $('studioCapture').setAttribute('aria-pressed',String(capture));
    $('studioMotion').setAttribute('aria-pressed',String(!capture));
    if (capture && !task && !pending) refresh();
  }
  $('studioCapture').onclick = () => switchPanel(true);
  $('studioMotion').onclick = () => switchPanel(false);
  function render(s) {
    session = s;
    if (!s) {status('キャプチャ未開始');controls();return;}
    const labels = {waiting:'映像送信待ち',running:'映像受信中',finished:'終了',failed:'エラー'};
    let depth = Number.isFinite(s.person_depth_m) ? `${s.person_depth_m.toFixed(2)} m` : '—';
    status(`${s.stopping?'停止処理中':labels[s.state] || s.state}　${s.fps ?? 0} FPS\n姿勢 ${s.frames ?? 0}　破棄 ${s.dropped ?? 0}　候補 ${s.candidates ?? 0}\n推定奥行き ${depth}　切替 ${s.person_switches ?? 0}${s.error?'\n'+s.error:''}`);
    controls();
  }
  function clearImage() {
    if (pictureURL) URL.revokeObjectURL(pictureURL);
    pictureURL=null;
    $('captureImage').removeAttribute('src'); $('captureImage').hidden=true;
    $('captureWaiting').hidden=false;
  }
  async function refresh() {
    if (!studio.authenticated()) {status('APIに接続してください．');return;}
    if (task || pending) return;
    pending=true;controls();
    try {
      const health = await json('/health',{signal:AbortSignal.timeout(7000)});
      const select=$('captureSource'), previous=select.value;
      select.replaceChildren(...health.source_options.map(o => new Option(o.label,o.id)));
      if ([...select.options].some(o=>o.value===previous)) select.value=previous;
      const s = await json('/current',{signal:AbortSignal.timeout(7000)});
      if (s?.source && active(s)) select.value=s.source;
      sourceUI();render(s);
      if (!health.ready) status(health.loading?'モデル準備中…':health.error || 'モデル未準備');
    } catch(e){status(e.message);} finally {pending=false;controls();}
  }
  async function listDevices() {
    if (!navigator.mediaDevices?.enumerateDevices) throw Error('CameraにはHTTPSまたはlocalhostが必要です');
    const devices=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==='videoinput');
    const select=$('captureCamera'), old=select.value;
    select.replaceChildren(new Option('既定のカメラ',''),...devices.filter(d=>d.deviceId).map((d,i)=>new Option(d.label || `Camera ${i+1}`,d.deviceId)));
    if ([...select.options].some(o=>o.value===old)) select.value=old;
  }
  $('captureDevices').onclick=()=>listDevices().catch(e=>status(e.message));
  $('captureRefresh').onclick=refresh;
  async function cameraMedia(fps) {
    if (!navigator.mediaDevices?.getUserMedia) throw Error('CameraにはHTTPSまたはlocalhostが必要です');
    const video={width:{ideal:1280},height:{ideal:720},frameRate:{ideal:fps,max:fps}};
    if ($('captureCamera').value) video.deviceId={exact:$('captureCamera').value};
    return navigator.mediaDevices.getUserMedia({video,audio:false});
  }
  function release(t) {
    if (t.released) return;
    t.released=true;
    t.abort.abort();
    clearTimeout(t.cameraTimer);clearTimeout(t.ackTimer);
    if(t.socket && t.socket.readyState<2)t.socket.close();
    t.media?.getTracks().forEach(track=>track.stop());
    $('captureVideo').srcObject=null;$('captureVideo').hidden=true;
    clearImage();
  }
  async function cameraSend(t) {
    const video=$('captureVideo');video.srcObject=t.media;video.hidden=false;$('captureWaiting').hidden=true;
    await video.play();
    if(t.abort.signal.aborted)return;
    const canvas=document.createElement('canvas');canvas.width=1280;canvas.height=720;
    const ctx=canvas.getContext('2d',{alpha:false});
    const url=new URL(`${base}/${t.id}/camera`,location.href);url.protocol=location.protocol==='https:'?'wss:':'ws:';
    const socket=t.socket=new WebSocket(url);
    let last=0;
    function sendNext() {
      if(t.abort.signal.aborted || socket.readyState!==WebSocket.OPEN || t.stopping)return;
      t.cameraTimer=setTimeout(()=>{
        if(t.abort.signal.aborted || socket.readyState!==WebSocket.OPEN || t.stopping)return;
        if(video.readyState<2 || !video.videoWidth || !video.videoHeight){sendNext();return;}
        const scale=Math.min(canvas.width/video.videoWidth,canvas.height/video.videoHeight);
        const w=video.videoWidth*scale,h=video.videoHeight*scale;
        ctx.fillStyle='#000';ctx.fillRect(0,0,canvas.width,canvas.height);
        ctx.drawImage(video,(canvas.width-w)/2,(canvas.height-h)/2,w,h);
        last=performance.now();
        canvas.toBlob(data=>{
          if(t.abort.signal.aborted || socket.readyState!==WebSocket.OPEN || t.stopping)return;
          if(!data || data.size>2*1024*1024){sendNext();return;}
          socket.send(data);
          t.ackTimer=setTimeout(()=>socket.close(4000,'ACK timeout'),5000);
        },'image/jpeg',.8);
      },Math.max(5,1000/t.fps-(performance.now()-last)));
    }
    socket.onopen=()=>{
      if(t.abort.signal.aborted){socket.close();return;}
      studio.cameraAuth(socket);t.ackTimer=setTimeout(()=>socket.close(4000,'Auth timeout'),6000);
    };
    socket.onmessage=e=>{
      try {const data=JSON.parse(e.data);if(['ready','ack'].includes(data.type)){clearTimeout(t.ackTimer);sendNext();}}
      catch {socket.close(4000,'Invalid response');}
    };
    socket.onclose=e=>{
      clearTimeout(t.cameraTimer);clearTimeout(t.ackTimer);
      if(!t.abort.signal.aborted && !t.stopping){t.cameraError=`Camera切断 (${e.code})．再接続してください．`;t.abort.abort();}
    };
    for(const track of t.media.getVideoTracks()) track.onended=()=>{
      if(!t.abort.signal.aborted&&!t.stopping){t.cameraError='カメラが切断されました';t.abort.abort();}
    };
  }
  async function showPreview(t) {
    try {
      const response=await studio.api(`${base}/${t.id}/preview`,{signal:AbortSignal.any([t.abort.signal,AbortSignal.timeout(3000)])});
      const data=await response.blob();if(task!==t||t.abort.signal.aborted)return;
      const url=URL.createObjectURL(data);if(pictureURL)URL.revokeObjectURL(pictureURL);pictureURL=url;
      $('captureImage').src=url;$('captureImage').hidden=false;$('captureWaiting').hidden=true;
    } catch {} // no preview before the first frame is normal
  }
  async function follow(t) {
    let previewAt=0;
    while(!t.abort.signal.aborted){
      const tick=performance.now();
      const s=await json(`/${t.id}/pose`,{signal:AbortSignal.any([t.abort.signal,AbortSignal.timeout(5000)])});
      if(t.abort.signal.aborted)break;
      render(s);studio.pose(s);
      if(!active(s))return;
      if(!t.media && s.state==='running' && tick-previewAt>=150){previewAt=tick;await showPreview(t);}
      await delay(Math.max(0,1000/t.fps-(performance.now()-tick)),t.abort.signal);
    }
  }
  $('captureStart').onclick=async()=>{
    if(task||pending)return;
    if(!studio.authenticated())return studio.connect();
    if(!studio.available())return status('他の処理が完了してから開始してください．');
    pending=true;controls();let t=null, media=null;
    try {
      const health=await json('/health',{signal:AbortSignal.timeout(7000)});
      if(!health.ready)throw Error(health.loading?'モデル準備中…':health.error||'モデル未準備');
      let s=await json('/current',{signal:AbortSignal.timeout(7000)});
      let source=active(s)?s.source:$('captureSource').value;
      let fps=active(s)?s.capture_fps:Number($('captureFPS').value);
      if(!active(s)){
        for(const id of ['captureFPS','captureChunk','captureDuration'])if(!$(id).reportValidity())throw Error('キャプチャ設定を確認してください');
        if($('captureRecord').checked && Number($('captureDuration').value)===0)throw Error('無制限キャプチャでは録画をOFFにしてください');
      }
      if(source==='browser-camera'){
        if(active(s)&&s.camera_connected)throw Error('別のブラウザがCameraを送信中です．状態を更新して停止してください．');
        media=await cameraMedia(fps);await listDevices().catch(()=>{});
      }
      if(!active(s)){
        const body={source,fps,chunk_duration:Number($('captureChunk').value),root_motion:$('captureRoot').checked,record:$('captureRecord').checked,max_duration:Number($('captureDuration').value),preview:true,...(studio.poseFields?.()||{})};
        s=await json('',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:AbortSignal.timeout(10000)});
      }
      render(s);
      if(!studio.begin())throw Error('プレイヤーを使用中です．状態を更新して再接続してください．');
      t={id:s.id,fps:Math.min(60,Math.max(5,fps)),media,abort:new AbortController(),stopping:false};task=t;media=null;
      $('captureSource').value=s.source;sourceUI();render(s);pending=false;controls();
      if(t.media)await cameraSend(t);
      await follow(t);
      if(t.cameraError)status(t.cameraError);
    } catch(e){
      status(t?.cameraError || e.message);
    } finally {
      media?.getTracks().forEach(track=>track.stop());
      if(t){release(t);task=null;studio.end();}
      pending=false;controls();
    }
  };
  $('captureStop').onclick=async()=>{
    if(!session||pending)return;
    const id=session.id;
    pending=true;controls();
    if(task){task.stopping=true;clearTimeout(task.cameraTimer);}
    try {
      render(await json(`/${id}/stop`,{method:'POST',signal:AbortSignal.timeout(7000)}));
      // When not attached (e.g. after reload), poll for final recording.
      if(!task)for(let i=0;i<60 && active(session);i++){await delay(250);render(await json(`/${id}`,{signal:AbortSignal.timeout(5000)}));}
    } catch(e){status(e.message);if(task){task.stopping=false;task.abort.abort();}}
    finally {pending=false;controls();}
  };
  $('captureLoad').onclick=async()=>{
    if(!session?.recorded||task||pending)return;
    if(!studio.available())return status('他の処理が完了してから読み込んでください．');
    pending=true;controls();
    try {
      const res=await studio.api(`${base}/${session.id}/file`,{signal:AbortSignal.timeout(30000)});
      const data=await res.blob();await studio.load(new File([data],'capture.vrma',{type:'model/gltf-binary'}));
      status('録画VRMAを共通プレイヤーに読み込みました．');
    }catch(e){status(e.message);}finally{pending=false;controls();}
  };
  addEventListener('pagehide',()=>{if(task)release(task);});
  $('login').addEventListener('submit',()=>{if(!$('studioCapturePanel').hidden)setTimeout(()=>{if(studio.authenticated())refresh();},500);});
  controls();sourceUI();
})();
