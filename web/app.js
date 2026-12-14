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
        if (loop) next %= clip.duration;
        else {
          next = clip.duration;
          play(false);
        }
      }
      seek(next);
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
  mixer.setTime(value);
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
  mixer?.stopAllAction();
  vrm = model;
  animation = motion;
  clip = next;
  mixer = new T.AnimationMixer(model.scene);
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
async function motion(file, autoplay = true) {
  if (file.size > 128 * 1024 * 1024)
    throw Error("ファイルが128 MiBを超えています");
  const data = await load(await file.arrayBuffer());
  const anim = data.userData.vrmAnimations?.[0];
  if (!anim || !vrm) throw Error("VRMAを読み込めません");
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
  home();
}
function lock() {
  for (const id of [
    "open",
    "avatar",
    "generate",
    "describe",
    "connect",
    "stream",
    "model",
  ])
    $(id).disabled = busy || loading;
  $("stop").hidden = !busy;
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
      const body = {
        input: $("prompt").value.trim(),
        steps: Number($("steps").value),
        duration: Number($("duration").value),
        stream,
      };
      if (
        !body.input ||
        !$("steps").value ||
        !$("duration").value ||
        !$("steps").reportValidity() ||
        !$("duration").reportValidity()
      )
        throw Error("生成条件を確認してください");
      msg("生成中…");
      const res = await api("/v1/motions/generations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal,
      });
      let raw;
      if (stream) {
        let count = 0;
        await events(res, (e) => {
          if (e.type === "chunk") msg("生成中　" + ++count + " チャンク受信");
          if (e.type === "final")
            raw = Uint8Array.from(atob(e.vrma_base64), (x) => x.charCodeAt(0));
        });
        if (!raw) throw Error("VRMAが届きませんでした");
      } else raw = await res.blob();
      await motion(new File([raw], "generated.vrma"));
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
$("generate").onclick = () => run(true);
$("describe").onclick = () => run(false);
$("stop").onclick = () => controller?.abort();
local(async () => {
  setup();
  await avatar(await (await fetch("/ui/milo.vrm")).blob());
  await motion(await (await fetch("/ui/wave.vrma")).blob(), false);
});
