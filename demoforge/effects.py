import json

from .config import Project


class DOMEffects:
    """Record pointer animations directly in the real browser view."""

    def install(self, context, project: Project) -> None:
        options = json.dumps({
            "color": project.branding.accent,
            "cursor": project.visuals.cursor,
            "ripple": project.visuals.click_indicator,
            "highlight": project.visuals.highlight,
            "duration": project.visuals.cursor_duration * 1000,
            "context": project.context_selector,
        })
        context.add_init_script(script=f"({SCRIPT})({options})")

    def move(self, page, x: float, y: float) -> None:
        page.evaluate("([x,y]) => window.__demoForgeEffects?.move(x,y)", [x, y])

    def highlight(self, page, box: dict) -> None:
        page.evaluate("box => window.__demoForgeEffects?.highlight(box)", box)

    def click(self, page) -> None:
        page.evaluate("() => window.__demoForgeEffects?.click()")


SCRIPT = r"""
o => {
  if (window !== window.top) return;
  const start = () => {
    const layer = document.createElement('div');
    layer.setAttribute('aria-hidden', 'true');
    layer.style.cssText = 'position:fixed;inset:0;pointer-events:none;z-index:2147483647;overflow:hidden;';
    const shadow = layer.attachShadow({mode:'closed'});
    shadow.innerHTML = `<style>
      .pointer {position:absolute;left:0;top:0;width:32px;height:38px;filter:drop-shadow(0 2px 3px #0008);visibility:hidden}
      .focus {position:absolute;border:3px solid ${o.color};border-radius:9px;box-shadow:0 0 0 4px ${o.color}33;opacity:0;transition:opacity .3s}
      .wave {position:absolute;width:28px;height:28px;border:3px solid ${o.color};border-radius:50%;animation:wave .7s ease-out forwards}
      @keyframes wave {from{transform:translate(-50%,-50%) scale(.5);opacity:1}to{transform:translate(-50%,-50%) scale(2.3);opacity:0}}
    </style><div class="focus"></div><div class="pointer"><svg viewBox="0 0 32 38"><path d="M3 2 L29 24 L17 25 L12 36 L3 2Z" stroke="#142334" stroke-width="2.4" stroke-linejoin="round" fill="white"/></svg></div>`;
    document.documentElement.append(layer);
    const pointer = shadow.querySelector('.pointer');
    const focus = shadow.querySelector('.focus');
    let x=innerWidth*.82, y=innerHeight*.84, timer;
    pointer.style.transform = `translate(${x}px,${y}px)`;
    const syncLayer = () => {
      // Follow the configured context layer only when it is a native dialog;
      // other layers may clip or transform the overlay, so stay at the root.
      const found = document.querySelector(o.context || 'dialog:modal');
      const parent = found && found.tagName === 'DIALOG' ? found : document.documentElement;
      if (layer.parentNode !== parent) parent.append(layer);
    };
    window.__demoForgeEffects = {
      move(nx, ny) {
        syncLayer();
        x=nx; y=ny;
        if (!o.cursor) return;
        pointer.style.visibility='visible';
        pointer.style.transition=`transform ${o.duration}ms cubic-bezier(.22,.75,.25,1)`;
        pointer.style.transform=`translate(${nx}px,${ny}px)`;
      },
      highlight(b) {
        syncLayer();
        if (!o.highlight) return;
        clearTimeout(timer);
        Object.assign(focus.style,{left:b.x-4+'px',top:b.y-4+'px',width:b.width+8+'px',height:b.height+8+'px',opacity:1});
        timer=setTimeout(()=>focus.style.opacity=0,1400);
      },
      click() {
        syncLayer();
        if (!o.ripple) return;
        const wave=document.createElement('div');
        wave.className='wave';wave.style.left=x+'px';wave.style.top=y+'px';
        shadow.append(wave);setTimeout(()=>wave.remove(),760);
      }
    };
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded',start,{once:true});
  else start();
}
"""
