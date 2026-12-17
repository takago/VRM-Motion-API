import {samplePose, BODY22} from "./pose_wire.js";
import * as T from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { VRMLoaderPlugin, VRMUtils } from "@pixiv/three-vrm";
import {
  VRMAnimationLoaderPlugin,
  createVRMAnimationClip,
} from "@pixiv/three-vrm-animation";
import { $, icon } from "./ui-common.js";

export function createPlayer({isContinuous, hasCurrentDemo, onEnded}) {
  let renderer, controls, scene, camera, vrm, animation, clip, mixer, action, outgoing,
    blob, height, observer, downloadURL, captureRest, captureOwnsPlayer = false,
    currentTime = 0, playing = false, loop = true;
  function clearOutgoing() {
    if (!outgoing) return;
    const previous = outgoing.getClip();
    outgoing.stop();
    mixer.uncacheClip(previous);
    outgoing = null;
  }
  function clearMixer() {
    if (mixer) {
      mixer.stopAllAction();
      mixer.uncacheRoot(mixer.getRoot());
    }
    mixer = action = outgoing = null;
  }
  function clearDownload() {
    if (downloadURL) URL.revokeObjectURL(downloadURL);
    downloadURL = null;
    blob = null;
    $("save").removeAttribute("href");
  }
  function dispose() {
    renderer?.setAnimationLoop(null);
    observer?.disconnect();
    clearMixer();
    clearDownload();
    controls?.dispose();
    if (scene) VRMUtils.deepDispose(scene);
    renderer?.dispose();
    renderer?.domElement.remove();
    vrm = animation = clip = scene = null;
    captureRest = null;
  }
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
    observer = new ResizeObserver(() => {
      const w = stage.clientWidth,
        h = stage.clientHeight;
      renderer.setSize(w, h, false);
      camera.aspect = Math.max(1, w) / Math.max(1, h);
      camera.updateProjectionMatrix();
    });
    observer.observe(stage);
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
    const hipPosition = new T.Vector3();
    let last = performance.now();
    renderer.setAnimationLoop((t) => {
      if (!playing && t - last < 1000 / 24) return;
      const dt = Math.max(0, Math.min((t - last) / 1000, 0.1));
      last = t;
      if (playing && clip) {
        let next = currentTime + dt * Number($("speed").value);
        if (next >= clip.duration) {
          if (loop && !isContinuous()) next %= clip.duration;
          else {
            next = clip.duration;
            play(false);
          }
        }
        seek(next);
        if (!playing) onEnded();
      }
      if (vrm) {
        vrm.update(dt);
        const p = vrm.humanoid
          .getNormalizedBoneNode("hips")
          .getWorldPosition(hipPosition);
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
        clearOutgoing();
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
    if (hasCurrentDemo() && action && mixer && vrm === model) {
      clearOutgoing();
      outgoing = action;
      outgoing.paused = true;
    } else {
      clearMixer();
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
    if (!model) { VRMUtils.deepDispose(data.scene); throw Error("VRMを読み込めません"); }
    VRMUtils.rotateVRM0(model);
    model.scene.traverse((o) => {
      if (o.isMesh) for (const mat of [].concat(o.material)) mat.fog = false;
    });
    const old = vrm;
    const size = new T.Box3().setFromObject(model.scene).getSize(new T.Vector3());
    try {
      if (animation) activate(model, animation, playing, currentTime);
    } catch (error) {
      VRMUtils.deepDispose(model.scene);
      throw error;
    }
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
    VRMUtils.deepDispose(data.scene);
    if (!anim || !vrm) throw Error("VRMAを読み込めません");
    return anim;
  }
  async function motion(file, autoplay = true, signal) {
    const anim = await readMotion(file);
    signal?.throwIfAborted();
    showMotion(file, anim, autoplay);
  }
  function showMotion(file, anim, autoplay) {
    activate(vrm, anim, autoplay, autoplay ? 0 : 0.78);
    clearDownload();
    blob = file;
    const name = file.name || "wave.vrma";
    $("clipName").textContent = name;
    downloadURL = URL.createObjectURL(file);
    $("save").href = downloadURL;
    $("save").download = name;
    $("result").textContent =
      "このモーションを解析すると，ここに説明が表示されます．";
    $("result").className = "";
    if (!isContinuous()) home();
  }
    function beginCapture() {
      if (!vrm) return false;
      captureOwnsPlayer = true;
      play(false);
      const previous=vrm.humanoid.getNormalizedPose();
      clearMixer();
      vrm.humanoid.setNormalizedPose(previous);
      clip = action = animation = outgoing = null;
      // Reset normalized pose before taking the rest hip translation.
      captureRest = new T.Vector3().fromArray(vrm.humanoid.normalizedRestPose.hips.position);
      clearDownload();
      $("clipName").textContent = 'Live capture';
      $("seek").value = 0;
      $("time").textContent = 'LIVE';

      return true;
    }
    function pose(data) {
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
    }
  return { setup, home, play, seek, avatar, readMotion, motion, showMotion, dispose,
    samplePose(seq,time){return vrm?samplePose(vrm.humanoid,T.Vector3,seq,time):null;},
    endpointPose(){
      if(!vrm||!clip)return null;
      // Evaluate tracks without seeking the live mixer (which would discard its fade).
      const h=vrm.humanoid,rest=h.normalizedRestPose.hips.position;
      const rotations=Object.fromEntries(BODY22.map(b=>[b,[0,0,0,1]]));
      let hipsOffset=[0,0,0];
      for(const b of BODY22){
        const node=h.getNormalizedBoneNode(b);if(!node)continue;
        const track=clip.tracks.find(t=>t.name===node.name+'.quaternion'||t.name===node.uuid+'.quaternion');
        if(track)rotations[b]=Array.from(track.createInterpolant().evaluate(clip.duration));
        if(b==='hips'){
          const translation=clip.tracks.find(t=>t.name===node.name+'.position'||t.name===node.uuid+'.position');
          if(translation)hipsOffset[1]=(translation.createInterpolant().evaluate(clip.duration)[1]-rest[1])*.9/rest[1];
        }
      }
      return {rotations,hipsOffset};
    },
    beginCapture, pose, endCapture() { captureOwnsPlayer = false; captureRest = null; },
    get ready() { return !!vrm; }, get blob() { return blob; }, get playing() { return playing; },
    togglePlay() { if (!clip) return; if (currentTime >= clip.duration) seek(0); play(!playing); },
    setLoop(value) { loop=!!value; return loop; },
    toggleLoop() { return (loop = !loop); },
  };
}
