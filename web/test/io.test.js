import { test } from 'node:test';
import assert from 'node:assert/strict';
import { events } from '../api-client.js';
import { voiceWav } from '../voice-record.js';

test('SSE lines across chunks and completion',async()=>{
  const encoder=new TextEncoder();
  const body=new ReadableStream({start(c){for (const part of ['data: {"type":"me','ta"}\n\n','data: {"type":"final"}\r\n\r\ndata: [DONE]\n\n'])c.enqueue(encoder.encode(part));c.close();}});
  const seen=[]; await events(new Response(body), e=>seen.push(e.type)); assert.deepEqual(seen,['meta','final']);
});
test('SSE missing terminal and error',async()=>{
  await assert.rejects(events(new Response('data: {"type":"chunk"}\n\n'),()=>{}),/終了通知/);
  await assert.rejects(events(new Response('data: {"type":"error"}\n\n'),()=>{}),/中断/);
});
test('16kHz WAV header and clipping',async()=>{
  const file=voiceWav([new Float32Array([-2,0,2]),new Float32Array([.5])]);
  const data=new DataView(await file.arrayBuffer());
  assert.equal(file.size,52);assert.equal(data.getUint32(24,true),16000);assert.equal(data.getUint32(40,true),8);
  assert.equal(data.getInt16(44,true),-32768);assert.equal(data.getInt16(48,true),32767);assert.equal(data.getInt16(50,true),16383);
});
