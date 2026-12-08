const el = id => document.getElementById(id);
let preview, token, widget, busy = false, timer;
const tell = message => { el("notice").textContent = message; };
let localVerification = false;
async function loadQuestion() {
  const parent = el("challenge");
  parent.replaceChildren();
  try {
    const {id, question} = await api("/api/challenge");
    const label = document.createElement("label");
    label.textContent = question;
    const input = document.createElement("input");
    input.inputMode = "numeric";
    input.required = true;
    input.autocomplete = "off";
    input.oninput = () => {
      token = input.value.trim() ? id + ":" + input.value.trim() : "";
      el("inspect").disabled = busy || !token;
    };
    label.append(input);
    parent.append(label);
  } catch (error) { tell(error.message + " Refresh to try again."); }
}
function resetWidget() {
  token = "";
  el("inspect").disabled = true;
  if (localVerification) loadQuestion();
  if (widget !== undefined) turnstile.reset(widget);
}
async function api(path, data) {
  const options = data ? {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(data)} : {};
  const response = await fetch(path, {...options, credentials:"omit"});
  let body;
  try { body = await response.json(); } catch { throw Error("The server is unavailable. Try again shortly."); }
  if (!response.ok) throw Error(typeof body.detail === "string" ? body.detail : "Check the link and try again.");
  return body;
}
function qualities() {
  const list = el("quality");
  list.replaceChildren();
  for (const c of preview.choices.filter(c => c.kind === el("format").value.toLowerCase())) {
    const size = c.bytes ? "~" + (c.bytes/1048576).toFixed(1) + " MiB" : "size unknown";
    const option = new Option(c.label + " · " + size + (c.allowed ? "" : " · exceeds limit"), c.id);
    option.disabled = !c.allowed;
    list.add(option);
  }
  list.selectedIndex = [...list.options].findIndex(o => !o.disabled);
  el("start").disabled = list.selectedIndex < 0;
}
function invalidate() {
  preview = null;
  el("result").hidden = true;
}
el("url").addEventListener("input", invalidate);
el("permission").addEventListener("change", invalidate);
el("format").addEventListener("change", qualities);
el("preview").onsubmit = async event => {
  event.preventDefault();
  if (!token || busy) return;
  busy = true;
  el("inspect").disabled = true;
  el("url").readOnly = true;
  el("permission").disabled = true;
  invalidate(); tell("Reading video details…");
  try {
    preview = await api("/api/preview", {url:el("url").value.trim(), permission:el("permission").checked, token});
    el("title").textContent = preview.title;
    el("thumb").src = preview.thumbnail;
    const seconds = Math.floor(preview.duration);
    el("author").textContent = (preview.channel || "YouTube") + " · " + Math.floor(seconds/60) + "m " + seconds%60 + "s";
    el("format").value = preview.choices[0].kind.toUpperCase();
    qualities(); el("result").hidden = false; tell("");
  } catch (error) { tell(error.message); }
  finally { busy = false; el("url").readOnly = false; el("permission").disabled = false; resetWidget(); }
};
el("start").onclick = async () => {
  if (!preview || !el("permission").checked) return;
  el("start").disabled = true;
  try {
    const {id} = await api("/api/jobs", {ticket:preview.ticket, choice:el("quality").value, permission:true});
    invalidate(); location.hash = "job=" + id; tell("");
  } catch (error) { tell(error.message); el("start").disabled = false; }
};
let generation = 0;
async function track() {
  clearTimeout(timer);
  const current = ++generation;
  const match = /^#job=([A-Za-z0-9_-]{43})$/.exec(location.hash);
  el("job").hidden = !match;
  if (!match) return;
  const id = match[1];
  el("save").hidden = true;
  async function poll() {
    try {
      const data = await api("/api/jobs/" + id);
      if (current !== generation) return;
      el("phase").textContent = data.phase || ({queued:"Queued",working:"Preparing",ready:"Ready to download",error:"Download failed"}[data.status]);
      el("progress").removeAttribute("value");
      if (Number.isFinite(data.percent)) el("progress").value = data.percent;
      el("stats").textContent = [Number.isFinite(data.percent) ? data.percent+"%" : "",
        data.speed ? (data.speed/1048576).toFixed(2)+" MiB/s" : "",
        Number.isFinite(data.eta) ? data.eta+"s remaining" : ""].filter(Boolean).join(" · ");
      if (data.status === "ready") {
        el("progress").value = 100;
        el("stats").textContent = "Link expires at " + new Date(data.expires*1000).toLocaleTimeString();
        el("save").href = "/download/"+id; el("save").hidden = false; return;
      }
      if (data.status === "error") { el("stats").textContent = data.error; return; }
      timer = setTimeout(poll, 1500);
    } catch (error) { if (current === generation) tell(error.message + " Refresh to check again."); }
  }
  await poll();
}
window.addEventListener("hashchange", track);
track();
api("/api/config").then(config => {
  if (!config.siteKey) { localVerification = true; loadQuestion(); return; }
  window.renderChallenge = () => {
    widget = turnstile.render("#challenge", {sitekey:config.siteKey, theme:"dark", size:"flexible", action:"preview",
      callback:value => { token = value; el("inspect").disabled = busy; },
      "expired-callback":resetWidget, "error-callback":() => { token = ""; el("inspect").disabled = true; tell("Verification failed. Refresh and try again."); }});
  };
  const script = document.createElement("script");
  script.src = "https://challenges.cloudflare.com/turnstile/v0/api.js?onload=renderChallenge&render=explicit";
  script.onerror = () => tell("The verification widget could not load. Refresh to try again.");
  document.head.append(script);
}).catch(e => tell(e.message));
