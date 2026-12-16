import * as T from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { VRMLoaderPlugin, VRMUtils } from "@pixiv/three-vrm";
import {
  VRMAnimationLoaderPlugin,
  createVRMAnimationClip,
} from "@pixiv/three-vrm-animation";
const $ = (id) => document.getElementById(id);
const paths = {
  settings: "M3 7h6m4 0h8M3 17h10m4 0h4M9 4v6m8 4v6",
  user: "M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M4 21v-2q0-4 8-4t8 4v2",
  down: "M6 9l6 6 6-6",
  focus:
    "M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
  wave: "M2 12h3l3-8 4 16 4-13 3 5h3",
  folder: "M2 19V5h7l2 3h10v11z",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5",
  back: "M5 5v14M19 5 9 12l10 7z",
  play: "M6 4v16l13-8z",
  pause: "M8 5v14m8-14v14",
  loop: "M17 2l4 4-4 4M3 11V9a3 3 0 0 1 3-3h15M7 22l-4-4 4-4m14-1v2a3 3 0 0 1-3 3H3",
  spark: "M10 3q0 10 9 10-9 0-9 9 0-9-9-9 9 0 9-10M19 2v6m-3-3h6",
  scan: "M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5M2 12h20",
};
const icon = (n) =>
  `<svg viewBox="0 0 24 24" fill="${n === "play" ? "currentColor" : "none"}" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"><path d="${paths[n]}"/></svg>`;
document
  .querySelectorAll("[data-icon]")
  .forEach((el) => (el.innerHTML = icon(el.dataset.icon)));
const msg = (s, error = false) => {
  $("message").textContent = s;
  $("message").classList.toggle("error", error);
};
let renderer,
  controls,
  scene,
  camera,
  vrm,
  animation,
  clip,
  mixer,
  action,
  outgoing,
  blob,
  currentTime = 0,
  playing = false,
  loop = true,
  height,
  loading = false,
  busy = false,
  key = "",
  controller,
  requestNo = 0;
const stage = $("stage");
function setup() {
  renderer = new T.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  stage.append(renderer.domElement);
  scene = new T.Scene();
  camera = new T.PerspectiveCamera(31, 1, 0.01, 100);
  controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.maxPolarAngle = Math.PI * 0.52;
  new ResizeObserver(() => {
    const w = stage.clientWidth,
      h = stage.clientHeight;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }).observe(stage);
  scene.add(new T.HemisphereLight(0xffffff, 0xa6b7c4, 1.95));
  function sun(x, y, z, intensity) {
    const light = new T.DirectionalLight(0xffffff, intensity);
    light.position.set(x, y, z);
    scene.add(light);
  }
  sun(-3, 5, 4, 2);
  sun(2, 3, -4, 2.2);
  const grid = new T.GridHelper(20, 50, 0x739a99, 0x739a99);
  grid.material.transparent = true;
  grid.material.opacity = 0.2;
  scene.add(grid);
  scene.fog = new T.FogExp2(0xe4efef, 0.118);
  const ring = new T.Mesh(
    new T.RingGeometry(0.944, 0.95, 100),
    new T.MeshBasicMaterial({
      color: 0x549d96,
      transparent: true,
      opacity: 0.55,
      side: T.DoubleSide,
    }),
  );
  ring.rotation.x = -Math.PI / 2;
  ring.position.y = 0.002;
  scene.add(ring);
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const ctx = c.getContext("2d");
  const gradient = ctx.createRadialGradient(64, 64, 0, 64, 64, 64);
  gradient.addColorStop(0, "#17383b77");
  gradient.addColorStop(1, "#17383b00");
  ctx.fillStyle = gradient;
  ctx.fillRect(0, 0, 128, 128);
  const shadow = new T.Mesh(
    new T.PlaneGeometry(1.45, 0.75),
    new T.MeshBasicMaterial({
      map: new T.CanvasTexture(c),
      transparent: true,
      depthWrite: false,
    }),
  );
  shadow.rotation.x = -Math.PI / 2;
  scene.add(shadow);
  let last = performance.now();
  renderer.setAnimationLoop((t) => {
    if (!playing && t - last < 1000 / 24) return;
    const dt = Math.max(0, Math.min((t - last) / 1000, 0.1));
    last = t;
    if (playing && clip) {
      let next = currentTime + dt * Number($("speed").value);
      if (next >= clip.duration) {
        if (loop && !demo) next %= clip.duration;
        else {
          next = clip.duration;
          play(false);
        }
      }
      seek(next);
      if (demo && !playing) {
        demo.ended = true;
        updatePads();
        advance();
      }
    }
    if (vrm) {
      vrm.update(dt);
      const p = vrm.humanoid
        .getNormalizedBoneNode("hips")
        .getWorldPosition(new T.Vector3());
      shadow.position.set(p.x, 0.003, p.z);
    }
    controls.update();
    renderer.render(scene, camera);
  });
}
function home() {
  if (!vrm) return;
  const p = vrm.humanoid
    .getNormalizedBoneNode("hips")
    .getWorldPosition(new T.Vector3());
  controls.target.set(p.x, height * 0.49, p.z);
  camera.position
    .copy(controls.target)
    .add(new T.Vector3(0.38, 0.43, 2.32).multiplyScalar(height));
  controls.update();
}
function play(value) {
  playing = value;
  $("play").innerHTML = icon(value ? "pause" : "play");
  $("play").title = value ? "一時停止" : "再生";
}
function seek(value) {
  if (!clip) return;
  currentTime = value;
  action.paused = false;
  if (outgoing) {
    const weight = Math.min(1, value / Math.min(0.32, clip.duration / 2));
    action.setEffectiveWeight(weight);
    outgoing.setEffectiveWeight(1 - weight);
    if (weight === 1) {
      const previous = outgoing.getClip();
      outgoing.stop();
      mixer.uncacheClip(previous);
      outgoing = null;
    }
  }
  action.time = value;
  mixer.update(0);
  $("seek").value = value;
  $("time").textContent =
    value.toFixed(2) + " / " + clip.duration.toFixed(2) + " s";
}
function load(buf) {
  const manager = new T.LoadingManager();
  manager.setURLModifier((url) => {
    if (!/^(blob:|data:)/.test(url))
      throw Error("外部ファイルを参照するモデルは利用できません");
    return url;
  });
  return new GLTFLoader(manager)
    .register((parser) => new VRMLoaderPlugin(parser))
    .register((parser) => new VRMAnimationLoaderPlugin(parser))
    .parseAsync(buf, "");
}
function activate(model, motion, autoplay, position) {
  const next = createVRMAnimationClip(motion, model);
  if (!(next.duration > 0) || !next.tracks.length)
    throw Error("再生できるトラックがありません");
  if (demo?.current != null) {
    outgoing = action;
    outgoing.paused = true;
  } else {
    mixer?.stopAllAction();
    outgoing = null;
    mixer = new T.AnimationMixer(model.scene);
  }
  vrm = model;
  animation = motion;
  clip = next;
  action = mixer.clipAction(clip);
  action.setLoop(T.LoopOnce, 1);
  action.clampWhenFinished = true;
  action.play();
  $("seek").max = clip.duration;
  seek(Math.min(position, clip.duration));
  play(autoplay);
}
async function avatar(file) {
  if (file.size > 128 * 1024 * 1024)
    throw Error("ファイルが128 MiBを超えています");
  const data = await load(await file.arrayBuffer());
  const model = data.userData.vrm;
  if (!model) throw Error("VRMを読み込めません");
  VRMUtils.rotateVRM0(model);
  model.scene.traverse((o) => {
    if (o.isMesh) for (const mat of [].concat(o.material)) mat.fog = false;
  });
  const old = vrm;
  const size = new T.Box3().setFromObject(model.scene).getSize(new T.Vector3());
  if (animation) activate(model, animation, playing, currentTime);
  if (old) {
    scene.remove(old.scene);
    VRMUtils.deepDispose(old.scene);
  }
  vrm = model;
  scene.add(model.scene);
  height = Math.max(0.5, size.y);
  $("avatarName").textContent = file.name?.replace(/\.vrm$/i, "") || "Milo";
  home();
}
async function readMotion(file) {
  if (file.size > 128 * 1024 * 1024)
    throw Error("ファイルが128 MiBを超えています");
  const data = await load(await file.arrayBuffer());
  const anim = data.userData.vrmAnimations?.[0];
  if (!anim || !vrm) throw Error("VRMAを読み込めません");
  return anim;
}
async function motion(file, autoplay = true) {
  showMotion(file, await readMotion(file), autoplay);
}
function showMotion(file, anim, autoplay) {
  activate(vrm, anim, autoplay, autoplay ? 0 : 0.78);
  if (blob) URL.revokeObjectURL($("save").href);
  blob = file;
  const name = file.name || "wave.vrma";
  $("clipName").textContent = name;
  $("save").href = URL.createObjectURL(file);
  $("save").download = name;
  $("result").textContent =
    "このモーションを解析すると，ここに説明が表示されます．";
  $("result").className = "";
  if (!demo) home();
}
function lock() {
  for (const id of [
    "open",
    "avatar",
    "generate",
    "voiceMic",
    "voiceOpen",
    "voiceThreshold",
    "manualMode",
    "autoMode",
    "describe",
    "connect",
    "stream",
    "model",
  ])
    $(id).disabled = busy || loading;
  $("stop").hidden = !busy || !!demo;
  $("shuffle").disabled = !demo && (busy || loading);
  for (const id of ["loop", "play", "seek", "rewind", "duration", "steps"])
    $(id).disabled = !!demo;
  for (const pad of pads) pad.disabled = $("shuffle").disabled;
}
async function local(fn) {
  if (loading || busy) return;
  loading = true;
  lock();
  msg("");
  try {
    await fn();
    $("loading").hidden = true;
  } catch (e) {
    msg(e.message, true);
    if (!vrm) $("loading").textContent = "読み込みに失敗しました";
  } finally {
    loading = false;
    lock();
  }
}
$("home").onclick = home;
$("play").onclick = () => {
  if (!clip) return;
  if (currentTime >= clip.duration) seek(0);
  play(!playing);
};
$("rewind").onclick = () => seek(0);
$("loop").onclick = () => {
  $("loop").setAttribute("aria-pressed", (loop = !loop));
};
$("seek").oninput = (e) => seek(Number(e.target.value));
$("open").onclick = () => $("vrma").click();
$("avatar").onclick = () => $("choose").showModal();
$("userModel").onclick = () => {
  $("choose").close();
  $("vrm").click();
};
$("defaultModel").onclick = () => {
  $("choose").close();
  local(async () => avatar(await (await fetch("/ui/milo.vrm")).blob()));
};
$("resetWave").onclick = () => {
  $("choose").close();
  local(async () => motion(await (await fetch("/ui/wave.vrma")).blob()));
};
$("dismiss").onclick = () => $("choose").close();
function read(file) {
  if (!file) return;
  local(async () => {
    if (/\.vrma$/i.test(file.name)) await motion(file);
    else if (/\.vrm$/i.test(file.name)) await avatar(file);
    else throw Error("VRMまたはVRMAを指定してください");
  });
}
for (const id of ["vrm", "vrma"])
  $(id).onchange = (e) => {
    read(e.target.files[0]);
    e.target.value = "";
  };
stage.ondragover = (e) => e.preventDefault();
stage.ondrop = (e) => {
  e.preventDefault();
  read(e.dataTransfer.files[0]);
};
async function api(path, opts = {}, token = key) {
  const res = await fetch(path, {
    ...opts,
    headers: { ...opts.headers, Authorization: "Bearer " + token },
    redirect: "error",
  });
  if (!res.ok) {
    if (res.status === 401) disconnect();
    throw Error(
      res.status === 401
        ? "APIキーを確認してください"
        : res.status +
            " " +
            (await res.json().catch(() => null))?.error?.message,
    );
  }
  return res;
}
function disconnect() {
  key = "";
  $("status").textContent = "API接続";
  $("connect").className = "";
  $("key").value = "";
  $("logout").hidden = true;
}
$("connect").onclick = () => {
  $("key").value = key;
  $("authError").textContent = "";
  $("logout").hidden = !key;
  $("auth").showModal();
};
$("close").onclick = () => $("auth").close();
$("logout").onclick = () => {
  disconnect();
  $("auth").close();
  msg("切断しました");
};
$("login").onsubmit = async (e) => {
  e.preventDefault();
  const token = $("key").value.trim(),
    n = ++requestNo;
  $("check").disabled = true;
  try {
    const data = await (
      await api("/health", { signal: AbortSignal.timeout(9000) }, token)
    ).json();
    if (n !== requestNo || !$("auth").open) return;
    key = token;
    $("status").textContent =
      data.status === "ok" ? "API接続済み" : "API応答あり";
    $("connect").className = data.status === "ok" ? "ready" : "partial";
    $("auth").close();
    $("key").value = "";
    msg(
      "生成：" +
        data.backends.generation.status +
        "　認識：" +
        data.backends.recognition.status,
    );
  } catch (e) {
    $("authError").textContent = e.message;
  } finally {
    $("check").disabled = false;
  }
};
async function events(response, callback) {
  let pending = "";
  for await (const chunk of response.body.pipeThrough(
    new TextDecoderStream(),
  )) {
    pending += chunk;
    let pos;
    while ((pos = pending.indexOf("\n")) !== -1) {
      const line = pending.slice(0, pos).trim();
      pending = pending.slice(pos + 1);
      if (!line.startsWith("data:")) continue;
      const body = line.slice(5).trim();
      if (body === "[DONE]") return;
      const event = JSON.parse(body);
      if (event.type === "error") throw Error("ストリームが中断されました");
      callback(event);
    }
  }
  throw Error("終了通知が届きませんでした");
}
function validSettings() {
  return ["steps", "duration"].every(
    (id) => $(id).value && $(id).reportValidity(),
  );
}

async function generateFile(input, signal, name) {
  const body = {
    input,
    steps: Number($("steps").value),
    duration: Number($("duration").value),
    stream: $("stream").checked,
  };
  if (!body.input || !validSettings())
    throw Error("生成条件を確認してください");
  msg("生成中…");
  const res = await api("/v1/motions/generations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  let raw;
  if (body.stream) {
    let count = 0;
    await events(res, (e) => {
      if (!signal.aborted && e.type === "chunk")
        msg("生成中　" + ++count + " チャンク受信");
      if (e.type === "final")
        raw = Uint8Array.from(atob(e.vrma_base64), (x) => x.charCodeAt(0));
    });
    if (!raw) throw Error("VRMAが届きませんでした");
  } else raw = await res.blob();
  signal.throwIfAborted();
  return new File([raw], name);
}
const choices = [
  ["手を振る", "Wave your right hand in greeting, then lower it."],
  ["お辞儀", "Bow politely from the waist, then stand upright."],
  ["背伸び", "Stretch both arms high above your head, then lower them."],
  ["拍手", "Clap your hands several times at chest height, then relax."],
  ["左を指す", "Point to your left with your left arm, then lower it."],
  ["肩をすくめる", "Shrug both shoulders with palms up, then relax."],
  ["見回す", "Look left and right turning your upper body, then face forward."],
  ["ガッツポーズ", "Pump your right fist in celebration, then lower your arm."],
];
let demo = null;
const pads = choices.map(([name, prompt], index) => {
  const button = document.createElement("button");
  button.textContent = name;
  button.title = prompt;
  button.append(document.createElement("small"));
  button.onclick = () => {
    if (!demo) return startDemo(index);
    if (demo.current === index || demo.next === index) return;
    demo.next = index;
    demo.ready = null;
    updatePads();
    prepare(demo);
  };
  $("pads").append(button);
  return button;
});

function updatePads() {
  pads.forEach((button, i) => {
    const state =
      i === demo?.current
        ? playing
          ? "再生中"
          : "待機中"
        : i !== demo?.next
          ? ""
          : demo.ready
            ? "次に再生"
            : demo.fetching === i
              ? "生成中"
              : "予約済み";
    button.dataset.state = state;
    button.lastChild.textContent = state;
  });
}

function changeMode(auto) {
  $("manualPanel").hidden = auto;
  $("autoPanel").hidden = !auto;
  $("manualMode").setAttribute("aria-pressed", String(!auto));
  $("autoMode").setAttribute("aria-pressed", String(auto));
  $("generate").hidden = auto;
  $("shuffle").hidden = !auto;
}
$("manualMode").onclick = () => changeMode(false);
$("autoMode").onclick = () => changeMode(true);
$("shuffle").onclick = () => (demo ? stopDemo() : startDemo());

function randomChoice(current) {
  const options = choices.map((_, i) => i).filter((i) => i !== current);
  return options[Math.floor(Math.random() * options.length)];
}

function startDemo(first = randomChoice()) {
  if (!key) return $("connect").click();
  if (!vrm || busy || loading) return;
  if (!validSettings()) return msg("生成条件を確認してください", true);
  play(false);
  controller = new AbortController();
  demo = {
    current: null,
    next: first,
    fetching: null,
    signal: controller.signal,
  };
  busy = true;
  lock();
  $("shuffle").textContent = "連続生成を停止";
  prepare(demo);
}

function stopDemo(error) {
  controller.abort();
  demo = null;
  busy = false;
  play(false);
  updatePads();
  lock();
  $("shuffle").textContent = "おまかせ開始";
  msg(error ? error.message : "連続生成を停止しました", Boolean(error));
}

// Keep at most one request and one prepared clip. A manual choice supersedes
// an in-flight random choice without launching concurrent GPU jobs.
async function prepare(session) {
  if (session.fetching !== null) return;
  const index = session.next;
  session.fetching = index;
  updatePads();
  try {
    const file = await generateFile(
      choices[index][1],
      session.signal,
      choices[index][0] + ".vrma",
    );
    const anim = await readMotion(file);
    if (demo !== session) return;
    session.fetching = null;
    if (index !== session.next) return prepare(session);
    session.ready = { file, anim };
    updatePads();
    msg(choices[index][0] + " の生成完了");
    if (session.current === null || session.ended) advance();
  } catch (error) {
    if (demo === session) stopDemo(error);
  }
}
function advance() {
  if (!demo.ready) return;
  const { file, anim } = demo.ready;
  try {
    showMotion(file, anim, true);
  } catch (error) {
    stopDemo(error);
    return;
  }
  demo.current = demo.next;
  demo.next = randomChoice(demo.current);
  demo.ready = null;
  demo.ended = false;
  prepare(demo);
}

async function run(isGen) {
  if (!key) {
    $("connect").click();
    return;
  }
  if (!vrm || (!isGen && !blob)) {
    msg("アバターとVRMAを読み込んでください", true);
    return;
  }
  const stream = $("stream").checked;
  busy = true;
  lock();
  controller = new AbortController();
  const signal = controller.signal;
  const start = performance.now();
  try {
    if (isGen) {
      const file = await generateFile(
        $("prompt").value.trim(),
        signal,
        "generated.vrma",
      );
      await motion(file);
    } else {
      const form = new FormData();
      form.append("file", blob, "motion.vrma");
      form.append("model", $("model").value);
      form.append("stream", stream);
      msg("解析中…");
      $("result").className = "active";
      $("result").textContent = "";
      const res = await api("/v1/motions/descriptions", {
        method: "POST",
        body: form,
        signal,
      });
      if (stream)
        await events(res, (e) => {
          if (e.type === "caption")
            $("result").textContent +=
              e.start.toFixed(1) +
              "–" +
              e.end.toFixed(1) +
              " s　" +
              e.text +
              "\n";
        });
      else $("result").textContent = (await res.json()).text;
    }
    msg(
      (isGen ? "生成" : "解析") +
        "完了　" +
        ((performance.now() - start) / 1000).toFixed(2) +
        " 秒",
    );
  } catch (e) {
    msg(signal.aborted ? "中止しました" : e.message, !signal.aborted);
  } finally {
    busy = false;
    lock();
  }
}
// Voice-to-VRMA integration. Uses the existing in-memory key and generation UI.
function voiceWav(blocks) {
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
async function voiceRecord(signal) {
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
async function runVoice(file=null) {
  if (!key) return $('connect').click();
  if (!vrm || busy || loading || !validSettings()) return;
  busy=true; controller=new AbortController(); const signal=controller.signal; lock();
  $('voiceTranscript').textContent='';
  try {
    const status=await (await api('/v1/motions/voice/status',{signal})).json();
    if(!status.configured) throw Error('サーバーの音声設定が未構成です');
    if(!file) file=await voiceRecord(signal);
    if(file.size>16*1024*1024) throw Error('音声ファイルが16 MiBを超えています');
    const form=new FormData(); form.append('file',file,file.name);
    msg('音声認識・英語変換中…');
    const plan=await (await api('/v1/motions/voice/prepare',{method:'POST',body:form,signal})).json();
    signal.throwIfAborted();
    $('voiceTranscript').textContent=plan.transcript || '発声を認識できませんでした';
    if(!plan.is_motion) {msg('モーション指示ではありません'); return;}
    $('prompt').value=plan.prompt; $('duration').value=Math.max(0.2, Math.round(plan.duration*10)/10);
    const result=await generateFile(plan.prompt,signal,'voice.vrma');
    signal.throwIfAborted(); await motion(result); msg('音声からのモーション生成完了');
  } catch(e) {msg(signal.aborted?'中止しました':e.message,!signal.aborted);}
  finally {busy=false; lock();}
}
$('voiceMic').onclick=()=>runVoice();
$('voiceOpen').onclick=()=> $('voiceFile').click();
$('voiceFile').onchange=e=>{const file=e.target.files[0];e.target.value='';if(file)runVoice(file);};

$("generate").onclick = () => run(true);
$("describe").onclick = () => run(false);
$("stop").onclick = () => controller?.abort();
local(async () => {
  setup();
  await avatar(await (await fetch("/ui/milo.vrm")).blob());
  await motion(await (await fetch("/ui/wave.vrma")).blob(), false);
});

// This bridge is installed in the main app scope, reusing its single VRM renderer.
// Keep this source and the bridge in the checked-in bundle in sync.
let captureRest = null;
let captureOwnsPlayer = false;
window.motionCaptureStudio = {
  authenticated: () => !!key,
  available: () => !!vrm && !loading && !busy,
  connect: () => $("connect").click(),
  api: (path, opts) => api(path, opts),
  cameraAuth: socket => socket.send(JSON.stringify({api_key:key})),
  begin() {
    if (!vrm || loading || busy) return false;
    captureOwnsPlayer = true;
    busy = true;
    play(false);
    mixer?.stopAllAction();
    clip = action = animation = outgoing = null;
    // Reset normalized pose before taking the rest hip translation.
    vrm.humanoid.resetNormalizedPose();
    captureRest = vrm.humanoid.getNormalizedBoneNode('hips')?.position.clone();
    if (blob) URL.revokeObjectURL($("save").href);
    blob = null;
    $("save").removeAttribute('href');
    $("clipName").textContent = 'Live capture';
    $("seek").value = 0;
    $("time").textContent = 'LIVE';
    lock();
    $("stop").hidden = true;
    for (const id of ['loop','play','seek','rewind','speed']) $(id).disabled = true;
    return true;
  },
  pose(data) {
    if (!captureOwnsPlayer || !vrm || !data.rotations) return;
    for (const [name, q] of Object.entries(data.rotations)) {
      const bone = vrm.humanoid.getNormalizedBoneNode(name);
      if (bone && Array.isArray(q) && q.length === 4 && q.every(Number.isFinite)) bone.quaternion.fromArray(q).normalize();
    }
    const hips = vrm.humanoid.getNormalizedBoneNode('hips');
    if (hips && captureRest && Array.isArray(data.root) && data.root.length === 3 && data.root.every(Number.isFinite)) {
      hips.position.copy(captureRest);
      hips.position.x += data.root[0] * captureRest.y / .95;
      hips.position.y += (data.root[1] - .95) * captureRest.y / .95;
      hips.position.z += data.root[2] * captureRest.y / .95;
    }
  },
  end() {
    if (!captureOwnsPlayer) return;
    captureOwnsPlayer = false;
    busy = false;
    $("speed").disabled = false;
    lock();
  },
  load: file => local(() => motion(file, true)),
};
