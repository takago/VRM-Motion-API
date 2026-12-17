// Browser session: one socket, one latest sample, no unbounded send queue.
export class PoseSession {
  constructor({authenticated,authenticate,sample,onCaption,onStatus,recognize}){
    Object.assign(this,{authenticated,authenticate,sample,onCaption,onStatus,recognize});this.socket=null;this.id=null;this.seq=0;this.at=0;this.retry=0;this.frame=null;this.mode=null;
    this.timer=setInterval(()=>this.tick(),50);
  }
  close(){const ws=this.socket;this.socket=null;this.id=null;this.at=0;this.frame=null;ws?.close();}
  dispose(){clearInterval(this.timer);this.close();}
  sessionId(){return this.id&&performance.now()-this.at<750?this.id:null;}
  fields(){const id=this.sessionId();if(id)return {session_id:id};const p=this.sample(++this.seq,performance.now()/1000);return p?{initialPose:{rotations:p.rotations,hipsOffset:p.hipsOffset}}:{};}
  tick(){
    if(!this.authenticated()){this.close();return;}
    let p;try{p=this.sample(++this.seq,performance.now()/1000);}catch{return;}
    if(!p){this.close();return;}
    const mode=!!this.recognize();
    if(this.socket&&this.mode!==mode)this.close();
    if(!this.socket){
      if(performance.now()<this.retry)return;
      this.mode=mode;
      const ws=new WebSocket(`${location.protocol==='https:'?'wss':'ws'}://${location.host}/v1/motions/poses/realtime`);this.socket=ws;this.ready=false;
      ws.onopen=()=>{if(this.socket===ws)this.authenticate(ws,{type:'start',version:1,recognize:mode});};
      ws.onmessage=({data})=>{if(this.socket!==ws)return;try{const e=JSON.parse(data);if(e.type==='ready')this.ready=true;if(e.type==='pose_ready'&&performance.now()/1000-e.time<.75){this.id=e.session_id;this.at=performance.now();this.onStatus('姿勢送信中');}if(e.type==='caption')this.onCaption(e.text);if(e.type==='recognition_error')this.onStatus('認識：'+e.detail);}catch{}};
      ws.onclose=()=>{if(this.socket===ws){this.close();this.retry=performance.now()+2000;this.onStatus('姿勢接続待ち');}};
      ws.onerror=()=>ws.close();
      return;
    }
    if(this.ready&&this.socket.readyState===WebSocket.OPEN&&this.socket.bufferedAmount<32768)this.socket.send(JSON.stringify(p));
  }
}
