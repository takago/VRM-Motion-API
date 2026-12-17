// Browser session: one socket, one latest sample, no unbounded send queue.
export class PoseSession {
  constructor({authenticated,authenticate,sample,onCaption,onStatus,recognize,behaviorState,onBehavior,onBehaviorStatus,onDisconnect}){
    Object.assign(this,{authenticated,authenticate,sample,onCaption,onStatus,recognize,behaviorState,onBehavior,onBehaviorStatus,onDisconnect});this.socket=null;this.id=null;this.seq=0;this.at=0;this.retry=0;this.frame=null;this.mode=null;this.features=[];this.lastBehavior=null;this.lastBehaviorAt=0;
    this.timer=setInterval(()=>this.tick(),50);
  }
  close(){const ws=this.socket;this.socket=null;this.id=null;this.at=0;this.frame=null;this.features=[];this.lastBehavior=null;ws?.close();if(ws)this.onDisconnect?.();}
  dispose(){clearInterval(this.timer);this.close();}
  ackBehavior(e,status){if(this.socket?.readyState===WebSocket.OPEN&&this.features.includes("behavior-v1"))this.socket.send(JSON.stringify({type:"behavior_ack",id:e.id,revision:e.revision,status}));}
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
      ws.onmessage=({data})=>{if(this.socket!==ws)return;try{const e=JSON.parse(data);if(e.type==='ready'){this.ready=true;this.features=e.features??[];this.lastBehavior=null;}if(e.type==='pose_ready'&&performance.now()/1000-e.time<.75){this.id=e.session_id;this.at=performance.now();this.onStatus('姿勢送信中');}if(e.type==='caption')this.onCaption(e.text);if(e.type==='behavior_motion')this.onBehavior?.(e);if(e.type==='behavior_status'||e.type==='behavior_error'||e.type==='recognition_error')this.onBehaviorStatus?.(e);}catch{}};
      ws.onclose=()=>{if(this.socket===ws){this.close();this.retry=performance.now()+2000;this.onStatus('姿勢接続待ち');}};
      ws.onerror=()=>ws.close();
      return;
    }
    if(this.ready&&this.socket.readyState===WebSocket.OPEN&&this.socket.bufferedAmount<32768){
      this.socket.send(JSON.stringify(p));
      if(mode&&this.features.includes('behavior-v1')&&this.behaviorState){
        const state=JSON.stringify(this.behaviorState());const now=performance.now();
        if(state!==this.lastBehavior||now-this.lastBehaviorAt>400){this.socket.send(state);this.lastBehavior=state;this.lastBehaviorAt=now;}
      }
    }
  }
}
