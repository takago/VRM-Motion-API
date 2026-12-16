import { $, msg, installIcons } from "./ui-common.js";
import { createAPI, events } from "./api-client.js";
import { createPlayer } from "./player.js";
import { ContinuousDemo } from "./continuous.js";
import { voiceRecord } from "./voice-record.js";

installIcons();
const stage = $("stage"), connection = createAPI(), api = connection.api;
let loading = false, busy = false, controller, captureOwnsPlayer = false;
const player = createPlayer({
  isContinuous: () => !!continuous.session,
  hasCurrentDemo: () => continuous.session?.current != null,
  onEnded: () => continuous.ended(),
});
const continuous = new ContinuousDemo({
  chooseNext: randomChoice,
  generate: (index, signal) => generateFile(choices[index][1], signal, choices[index][0] + ".vrma"),
  decode: player.readMotion,
  present: (file, anim) => player.showMotion(file, anim, true),
  changed: updatePads,
  prepared: index => msg(choices[index][0] + " の生成完了"),
  stopped: error => {
    busy = false;
    player.play(false);
    updatePads();
    lock();
    $("shuffle").textContent = "おまかせ開始";
    msg(error ? error.message : "連続生成を停止しました", Boolean(error));
  },
});
function startDemo(first = randomChoice()) {
  if (!connection.authenticated()) return $("connect").click();
  if (!player.ready || busy || loading) return;
  if (!validSettings()) return msg("生成条件を確認してください", true);
  player.play(false);
  busy = true;
  $("shuffle").textContent = "連続生成を停止";
  continuous.start(first);
  lock();
}

function lock() {
  const demo = continuous.session;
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
    if (!player.ready) $("loading").textContent = "読み込みに失敗しました";
  } finally {
    loading = false;
    lock();
  }
}
$("home").onclick = player.home;
$("play").onclick = player.togglePlay;
$("rewind").onclick = () => player.seek(0);
$("loop").onclick = () => $("loop").setAttribute("aria-pressed", player.toggleLoop());
$("seek").oninput = (e) => player.seek(Number(e.target.value));
$("open").onclick = () => $("vrma").click();
$("avatar").onclick = () => $("choose").showModal();
$("userModel").onclick = () => {
  $("choose").close();
  $("vrm").click();
};
$("defaultModel").onclick = () => {
  $("choose").close();
  local(async () => player.avatar(await (await fetch("/ui/milo.vrm")).blob()));
};
$("resetWave").onclick = () => {
  $("choose").close();
  local(async () => player.motion(await (await fetch("/ui/wave.vrma")).blob()));
};
$("dismiss").onclick = () => $("choose").close();
function read(file) {
  if (!file) return;
  local(async () => {
    if (/\.vrma$/i.test(file.name)) await player.motion(file);
    else if (/\.vrm$/i.test(file.name)) await player.avatar(file);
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
const pads = choices.map(([name, prompt], index) => {
  const button = document.createElement("button");
  button.textContent = name;
  button.title = prompt;
  button.append(document.createElement("small"));
  button.onclick = () => {
    if (!continuous.session) return startDemo(index);
    continuous.select(index);
  };
  $("pads").append(button);
  return button;
});

function updatePads() {
  const demo = continuous.session;
  pads.forEach((button, i) => {
    const state =
      i === demo?.current
        ? player.playing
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
$("shuffle").onclick = () => (continuous.session ? continuous.stop() : startDemo());

function randomChoice(current) {
  const options = choices.map((_, i) => i).filter((i) => i !== current);
  return options[Math.floor(Math.random() * options.length)];
}

async function run(isGen) {
  if (busy || loading) return;
  if (!connection.authenticated()) {
    $("connect").click();
    return;
  }
  if (!player.ready || (!isGen && !player.blob)) {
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
      await player.motion(file, true, signal);
    } else {
      const form = new FormData();
      form.append("file", player.blob, "motion.vrma");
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
    controller = null;
    busy = false;
    lock();
  }
}
async function runVoice(file=null) {
  if (!connection.authenticated()) return $('connect').click();
  if (!player.ready || busy || loading || !validSettings()) return;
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
    signal.throwIfAborted(); await player.motion(result, true, signal); msg('音声からのモーション生成完了');
  } catch(e) {msg(signal.aborted?'中止しました':e.message,!signal.aborted);}
  finally {controller=null; busy=false; lock();}
}
$('voiceMic').onclick=()=>runVoice();
$('voiceOpen').onclick=()=> $('voiceFile').click();
$('voiceFile').onchange=e=>{const file=e.target.files[0];e.target.value='';if(file)runVoice(file);};

$("generate").onclick = () => run(true);
$("describe").onclick = () => run(false);
$("stop").onclick = () => controller?.abort();
local(async () => {
  player.setup();
  await player.avatar(await (await fetch("/ui/milo.vrm")).blob());
  await player.motion(await (await fetch("/ui/wave.vrma")).blob(), false);
});


// Capture shares the player, authentication and busy state with Motion Studio.
window.motionCaptureStudio = {
  authenticated: connection.authenticated,
  available: () => player.ready && !loading && !busy,
  connect: () => $("connect").click(),
  api,
  cameraAuth: connection.cameraAuth,
  begin() {
    if (!player.ready || loading || busy || !player.beginCapture()) return false;
    captureOwnsPlayer = busy = true;
    lock();
    $("stop").hidden = true;
    for (const id of ["loop", "play", "seek", "rewind", "speed"]) $(id).disabled = true;
    return true;
  },
  pose: player.pose,
  end() {
    if (!captureOwnsPlayer) return;
    captureOwnsPlayer = busy = false;
    player.endCapture();
    $("speed").disabled = false;
    lock();
  },
  load: file => local(() => player.motion(file, true)),
};
addEventListener("pagehide", event => {
  controller?.abort();
  continuous.stop();
  if (!event.persisted) player.dispose();
});
