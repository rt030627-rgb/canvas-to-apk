package app.c2a.k3f9x2m8q1

/** Injected only for builds whose schema-2 config explicitly enables virtualDpad. */
internal const val VIRTUAL_DPAD_SCRIPT = """(function(){
  if (window.__c2aVirtualDpad) return;
  var keys = {
    up: {key:"ArrowUp", code:"ArrowUp", legacy:38},
    down: {key:"ArrowDown", code:"ArrowDown", legacy:40},
    left: {key:"ArrowLeft", code:"ArrowLeft", legacy:37},
    right: {key:"ArrowRight", code:"ArrowRight", legacy:39},
    space: {key:" ", code:"Space", legacy:32},
    enter: {key:"Enter", code:"Enter", legacy:13}
  };
  var pressed = new Map();
  function send(name, type) {
    var item = keys[name];
    var event = new KeyboardEvent(type, {
      key: item.key,
      code: item.code,
      bubbles: true,
      cancelable: true,
      repeat: false
    });
    try { Object.defineProperty(event, "keyCode", {get:function(){return item.legacy;}}); } catch (_) {}
    try { Object.defineProperty(event, "which", {get:function(){return item.legacy;}}); } catch (_) {}
    document.dispatchEvent(event);
  }
  function release(name, pointerId) {
    if (!pressed.has(name)) return;
    if (pointerId !== undefined && pressed.get(name) !== pointerId) return;
    pressed.delete(name);
    send(name, "keyup");
  }
  function releaseAll() {
    Array.from(pressed.keys()).forEach(function(name){release(name);});
  }
  var root = document.createElement("div");
  root.id = "c2a-virtual-dpad";
  root.setAttribute("role", "group");
  root.setAttribute("aria-label", "Virtual keyboard controls");
  root.innerHTML = '<div class="c2a-vdpad-directions"></div><div class="c2a-vdpad-actions"></div>';
  var style = document.createElement("style");
  style.id = "c2a-virtual-dpad-style";
  style.textContent = '#c2a-virtual-dpad{position:fixed;inset:0;z-index:2147483647;pointer-events:none;user-select:none;-webkit-user-select:none;touch-action:none}#c2a-virtual-dpad .c2a-vdpad-directions,#c2a-virtual-dpad .c2a-vdpad-actions{position:absolute;bottom:calc(16px + env(safe-area-inset-bottom,0px));display:grid;gap:8px;pointer-events:auto;touch-action:none}#c2a-virtual-dpad .c2a-vdpad-directions{left:calc(16px + env(safe-area-inset-left,0px));grid-template:repeat(3,56px)/repeat(3,56px)}#c2a-virtual-dpad .c2a-vdpad-actions{right:calc(16px + env(safe-area-inset-right,0px));grid-template-columns:repeat(2,56px);align-items:end}#c2a-virtual-dpad button{width:56px;height:56px;min-width:48px;min-height:48px;border:1px solid rgba(255,255,255,.78);border-radius:16px;background:rgba(24,32,50,.62);color:#fff;font:700 22px/1 sans-serif;text-shadow:0 1px 2px #000;box-shadow:0 2px 10px rgba(0,0,0,.18);padding:0;user-select:none;-webkit-user-select:none;touch-action:none;-webkit-tap-highlight-color:transparent}#c2a-virtual-dpad .c2a-vdpad-directions [data-key="up"]{grid-area:1/2}#c2a-virtual-dpad .c2a-vdpad-directions [data-key="left"]{grid-area:2/1}#c2a-virtual-dpad .c2a-vdpad-directions [data-key="right"]{grid-area:2/3}#c2a-virtual-dpad .c2a-vdpad-directions [data-key="down"]{grid-area:3/2}#c2a-virtual-dpad .c2a-vdpad-actions button{font-size:16px}';
  function button(group, name, label, text) {
    var element = document.createElement("button");
    element.type = "button";
    element.dataset.key = name;
    element.setAttribute("aria-label", label);
    element.textContent = text;
    element.addEventListener("pointerdown", function(event) {
      if (event.button !== undefined && event.button !== 0) return;
      event.preventDefault();
      if (pressed.has(name)) return;
      pressed.set(name, event.pointerId);
      try { element.setPointerCapture(event.pointerId); } catch (_) {}
      send(name, "keydown");
    });
    ["pointerup", "pointercancel", "pointerleave"].forEach(function(type) {
      element.addEventListener(type, function(event) {
        event.preventDefault();
        release(name, event.pointerId);
      });
    });
    group.appendChild(element);
  }
  var directions = root.querySelector(".c2a-vdpad-directions");
  var actions = root.querySelector(".c2a-vdpad-actions");
  button(directions, "up", "Arrow up", "↑");
  button(directions, "left", "Arrow left", "←");
  button(directions, "right", "Arrow right", "→");
  button(directions, "down", "Arrow down", "↓");
  button(actions, "space", "Space", "A");
  button(actions, "enter", "Enter", "B");
  root.addEventListener("contextmenu", function(event){event.preventDefault();});
  document.documentElement.appendChild(style);
  document.documentElement.appendChild(root);
  window.__c2aVirtualDpad = {releaseAll:releaseAll};
  window.addEventListener("blur", releaseAll);
  document.addEventListener("visibilitychange", function(){if (document.hidden) releaseAll();});
  window.addEventListener("orientationchange", releaseAll);
  window.addEventListener("resize", releaseAll);
})();"""

internal const val VIRTUAL_DPAD_RELEASE_SCRIPT =
    "window.__c2aVirtualDpad && window.__c2aVirtualDpad.releaseAll();"
