import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ContinuousDemo } from '../continuous.js';
const tick = () => new Promise(resolve => setImmediate(resolve));
function fixture() {
  const pending=[], played=[], stopped=[], decoded=[];
  const demo=new ContinuousDemo({
    chooseNext: i => (i+1)%4,
    generate: (index, signal) => new Promise((resolve,reject) => pending.push({index,signal,resolve,reject})),
    decode: async file => {decoded.push(file); return file+'-animation';},
    present: (file, anim) => {assert.equal(anim,file+'-animation'); played.push(file);},
    changed() {}, prepared() {}, stopped: error => stopped.push(error),
  });
  return {demo,pending,played,stopped,decoded};
}

test('prefetch at most one clip and advance only at end', async () => {
  const {demo,pending,played}=fixture();
  demo.start(0);
  pending[0].resolve('A'); await tick();
  assert.deepEqual(played,['A']); assert.equal(pending.length,2);
  pending[1].resolve('B'); await tick();
  assert.deepEqual(played,['A']); assert.equal(pending.length,2);
  demo.ended(); assert.deepEqual(played,['A','B']); assert.equal(pending.length,3);
  demo.stop(); pending[2].resolve('C'); await tick();
  assert.deepEqual(played,['A','B']); assert.equal(demo.session,null);
});

test('end while next clip is pending, then continue', async () => {
  const {demo,pending,played}=fixture(); demo.start(0);
  pending[0].resolve('A'); await tick(); demo.ended();
  assert.equal(demo.session.ended,true);
  pending[1].resolve('B'); await tick();
  assert.deepEqual(played,['A','B']);
  demo.stop(); pending[2].resolve('C'); await tick();
});

test('manual choice supersedes in-flight choice without extra request', async () => {
  const {demo,pending,played,decoded}=fixture(); demo.start(0);
  pending[0].resolve('A'); await tick(); demo.select(3);
  assert.equal(pending.length,2); pending[1].resolve('discard'); await tick();
  assert.deepEqual(decoded,['A']); assert.equal(pending[2].index,3);
  demo.ended(); pending[2].resolve('D'); await tick(); assert.deepEqual(played,['A','D']);
  demo.stop(); pending[3].resolve('end'); await tick();
});

test('stop and restart waits for prior aborted promise to settle; stale results ignored', async () => {
  const {demo,pending,played,decoded}=fixture(); demo.start(0); demo.stop();
  assert.equal(pending[0].signal.aborted,true); demo.start(2); assert.equal(pending.length,1);
  pending[0].resolve('old'); await tick(); assert.equal(pending[1].index,2);
  pending[1].resolve('new'); await tick(); assert.deepEqual(played,['new']); assert.deepEqual(decoded,['new']);
  demo.stop(); pending[2].resolve('end'); await tick();
});

test('failure stops session and aborts request', async () => {
  const {demo,pending,stopped}=fixture(); demo.start(1); pending[0].reject(new Error('failure'));
  await tick(); assert.equal(demo.session,null); assert.equal(stopped[0].message,'failure'); assert.equal(pending[0].signal.aborted,true);
});
