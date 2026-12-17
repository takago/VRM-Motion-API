import { $, msg } from "./ui-common.js";

export function createAPI(onDisconnect = () => {}, onConnect = () => {}) {
  let key = "", requestNo = 0;
  async function api(path, opts = {}, token = key) {
    const res = await fetch(path, {
      ...opts,
      headers: { ...opts.headers, Authorization: "Bearer " + token },
      redirect: "error",
    });
    if (!res.ok) {
      if (res.status === 401 && token === key) disconnect();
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
    ++requestNo;
    key = "";
    onDisconnect();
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
      onConnect();
      $("key").value = "";
      msg(
        "生成：" +
          data.backends.generation.status +
          "　認識：" +
          data.backends.recognition.status +
          "　映像：" + (data.backends.capture?.status || "disabled"),
      );
    } catch (e) {
      if (n === requestNo && $("auth").open) $("authError").textContent = e.message;
    } finally {
      $("check").disabled = false;
    }
  };
  return { api, authenticated: () => !!key, cameraAuth: (socket, options={}) => socket.send(JSON.stringify({...options, api_key:key})) };
}

export async function events(response, callback) {
  let pending = "";
  for await (const chunk of response.body.pipeThrough(
    new TextDecoderStream(),
  )) {
    pending += chunk;
    let pos;
    while ((pos = pending.indexOf("\n")) !== -1) {
      if (pos > 128 * 1024 * 1024) throw Error("ストリーム応答が大きすぎます");
      const line = pending.slice(0, pos).trim();
      pending = pending.slice(pos + 1);
      if (!line.startsWith("data:")) continue;
      const body = line.slice(5).trim();
      if (body === "[DONE]") return;
      const event = JSON.parse(body);
      if (event.type === "error") throw Error("ストリームが中断されました");
      callback(event);
    }
    if (pending.length > 128 * 1024 * 1024) throw Error("ストリーム応答が大きすぎます");
  }
  throw Error("終了通知が届きませんでした");
}
