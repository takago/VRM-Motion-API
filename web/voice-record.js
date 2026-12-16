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
// Each worklet message is exactly one 32 ms frame. Explicit little-endian PCM.
export function pcm16(block) {
  const bytes = new ArrayBuffer(block.length * 2), view = new DataView(bytes);
  for (let i=0; i<block.length; i++) {
    const v = Math.max(-1, Math.min(1, block[i]));
    view.setInt16(i*2, v<0 ? v*32768 : v*32767, true);
  }
  return bytes;
}

export async function voiceListen({signal, authenticate, threshold, onState, onUtterance}) {
  if (!navigator.mediaDevices?.getUserMedia || !window.AudioContext)
    throw Error('マイク入力にはHTTPSまたはlocalhostが必要です');
  let media, ctx, node, source, mute, socket, timer;
  let finish = () => {};
  const abort = () => {
    finish(null);
    socket?.close();
  };
  signal.addEventListener('abort', abort, {once:true});
  try {
    signal.throwIfAborted();
    media = await navigator.mediaDevices.getUserMedia({audio:{channelCount:1, echoCancellation:true, noiseSuppression:true}});
    signal.throwIfAborted();
    ctx = new AudioContext({sampleRate:16000});
    if (ctx.sampleRate !== 16000) throw Error('16kHzの録音に対応していません');
    await ctx.audioWorklet.addModule('/ui/voice-capture.js');
    signal.throwIfAborted();
    const url = new URL('/v1/motions/voice/live', location.href);
    url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
    socket = new WebSocket(url);
    socket.binaryType = 'arraybuffer';
    let ready = false;
    let resolveReady;
    const closed = new Promise(resolve => {finish=resolve;});
    const started = new Promise(resolve => {resolveReady=resolve;});
    socket.onopen = () => authenticate(socket, {threshold});
    socket.onmessage = ({data}) => {
      if (signal.aborted) return;
      if (typeof data !== 'string') {
        if (ready) onUtterance(new File([data], 'recording.wav', {type:'audio/wav'}));
        return;
      }
      try {
        const event = JSON.parse(data);
        if (event.type === 'ready') { ready=true; resolveReady(null); }
        else if (event.type === 'speech' || event.type === 'listening') onState(event.type);
      } catch { finish(Error('音声サーバーから不正な応答')); }
    };
    socket.onclose = e => finish(signal.aborted ? null : Error('音声接続が終了しました' + (e.reason ? '：'+e.reason : '')));
    socket.onerror = () => finish(Error('音声サーバーに接続できません'));
    timer = setTimeout(() => finish(Error('音声接続の待ち時間を超えました')),15000);
    const failure = await Promise.race([started,closed]);
    clearTimeout(timer);
    signal.throwIfAborted();
    if (failure || !ready) throw failure || Error('音声接続が終了しました');
    source = ctx.createMediaStreamSource(media);
    node = new AudioWorkletNode(ctx, 'voice-capture');
    mute = ctx.createGain(); mute.gain.value=0;
    node.port.onmessage = ({data}) => {
      if (signal.aborted || socket.readyState !== WebSocket.OPEN) return;
      if (socket.bufferedAmount > 64 * 1024) {
        finish(Error('音声通信が遅いため停止しました'));
        return;
      }
      socket.send(pcm16(data));
    };
    source.connect(node); node.connect(mute); mute.connect(ctx.destination);
    await ctx.resume(); signal.throwIfAborted();
    onState('listening');
    const error = await closed;
    if (error) throw error;
  } finally {
    clearTimeout(timer);
    signal.removeEventListener('abort', abort);
    if (socket) {socket.onmessage=null; socket.onopen=null; socket.close();}
    if (node) node.port.onmessage=null;
    node?.disconnect(); source?.disconnect(); mute?.disconnect();
    media?.getTracks().forEach(t=>t.stop());
    if(ctx && ctx.state!=='closed') await ctx.close().catch(()=>{});
  }
}
