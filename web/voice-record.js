import { $, msg } from "./ui-common.js";

export function voiceWav(blocks) {
  const count = blocks.reduce((n, b) => n + b.length, 0);
  const bytes = new ArrayBuffer(44 + count * 2), d = new DataView(bytes);
  const str = (offset, s) => [...s].forEach((c, i) => d.setUint8(offset+i, c.charCodeAt(0)));
  str(0, 'RIFF'); d.setUint32(4, 36 + count*2, true); str(8, 'WAVE'); str(12, 'fmt ');
  d.setUint32(16, 16, true); d.setUint16(20, 1, true); d.setUint16(22, 1, true);
  d.setUint32(24, 16000, true); d.setUint32(28, 32000, true); d.setUint16(32, 2, true);
  d.setUint16(34, 16, true); str(36, 'data'); d.setUint32(40, count*2, true);
  let offset = 44;
  for (const block of blocks) for (const value of block) {
    const v = Math.max(-1, Math.min(1, value));
    d.setInt16(offset, v < 0 ? v*32768 : v*32767, true); offset += 2;
  }
  return new File([bytes], 'recording.wav', {type:'audio/wav'});
}
export async function voiceRecord(signal) {
  if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext)
    throw Error('マイク入力にはHTTPSまたはlocalhostが必要です');
  let media, ctx, node, source, mute;
  try {
    media = await navigator.mediaDevices.getUserMedia({audio:{channelCount:1, echoCancellation:true, noiseSuppression:true}});
    signal.throwIfAborted();
    ctx = new AudioContext({sampleRate:16000});
    if (ctx.sampleRate !== 16000) throw Error('16kHzの録音に対応していません');
    await ctx.audioWorklet.addModule('/ui/voice-capture.js');
    signal.throwIfAborted();
    source = ctx.createMediaStreamSource(media);
    node = new AudioWorkletNode(ctx, 'voice-capture');
    mute = ctx.createGain(); mute.gain.value=0;
    source.connect(node); node.connect(mute); mute.connect(ctx.destination);
    await ctx.resume(); signal.throwIfAborted();
    return await new Promise((resolve,reject) => {
      // RMS energy gate, not Silero. 32ms blocks; exact pre/post sample trimming.
      const pre = [], recorded = []; let preCount=0, active=false, voiced=0, quiet=0, total=0;
      const threshold=Number($('voiceThreshold').value);
      if(!Number.isFinite(threshold) || threshold<0.002 || threshold>0.2) return reject(Error('発声検出感度を確認してください'));
      const finish=(error, result) => {
        clearTimeout(timer); signal.removeEventListener('abort', abort); node.port.onmessage=null;
        error ? reject(error) : resolve(result);
      };
      const abort=()=>finish(signal.reason || new DOMException('Aborted','AbortError'));
      const timer=setTimeout(()=>finish(Error('録音待ち時間を超えました')), 65000);
      signal.addEventListener('abort',abort,{once:true});
      if (signal.aborted) return abort();
      msg('発声を待っています…');
      node.port.onmessage=({data:block})=>{
        let power=0; for (const x of block) power+=x*x;
        const speech=Math.sqrt(power/block.length)>=threshold;
        if (!active) {
          if (!speech) {
            pre.push(block); preCount+=block.length;
            while(preCount-pre[0].length>=16000) preCount-=pre.shift().length;
            return;
          }
          active=true;
          const excess=Math.max(0,preCount-16000);
          if (pre.length && excess) pre[0]=pre[0].slice(excess);
          recorded.push(...pre); total=0; msg('発声を録音中…');
        }
        recorded.push(block); total+=block.length;
        if (speech) { voiced+=block.length; quiet=0; } else quiet+=block.length;
        if (quiet>=9600 || total>=480000) {
          if (voiced<4000) { active=false; voiced=quiet=total=preCount=0; pre.length=recorded.length=0; msg('発声を待っています…'); return; }
          let trim=Math.max(0,quiet-3200);
          while(trim && recorded.length) {
            const last=recorded.pop();
            if (last.length>trim) {recorded.push(last.slice(0,last.length-trim)); trim=0;}
            else trim-=last.length;
          }
          finish(null,voiceWav(recorded));
        }
      };
    });
  } finally {
    node?.disconnect(); source?.disconnect(); mute?.disconnect();
    media?.getTracks().forEach(t=>t.stop());
    if(ctx && ctx.state!=='closed') await ctx.close().catch(()=>{});
  }
}
