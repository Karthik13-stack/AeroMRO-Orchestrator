/** Loads the 3D airliner after the page is up. The drawn (shader) aircraft stays until the model has rendered,
 * and stays for good if anything here is unavailable. The scroll code is not touched: values are only read. */
import type { StoryGlobals } from "./renderer";

const w = window as unknown as StoryGlobals;

function usesFootage(): boolean {
  try {
    const m = JSON.parse(document.getElementById("media-manifest")?.textContent || "{}");
    return !!(m.runway || m.takeoff || m.day || m.night || m.aircraft);
  } catch {
    return false;
  }
}

/** Without a GPU the model runs at a few frames per second, far slower than the drawn aircraft. */
function softwareRendering(): boolean {
  const gl = document.createElement("canvas").getContext("webgl");
  if (!gl) return true;
  const info = gl.getExtension("WEBGL_debug_renderer_info");
  const name = String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER));
  gl.getExtension("WEBGL_lose_context")?.loseContext();
  return /swiftshader|llvmpipe|softpipe|software|basic render/i.test(name);
}

async function start() {
  // __P only exists when the story's WebGL scene is running; real footage replaces the 3D scene
  for (let i = 0; i < 40 && !w.__P; i++) await new Promise((r) => setTimeout(r, 100));
  if (!w.__P || usesFootage() || w.__real) return;
  const nav = navigator as Navigator & { deviceMemory?: number; connection?: { saveData?: boolean } };
  if (nav.connection?.saveData) return;
  const wanted = new URLSearchParams(location.search).get("aircraft"); // "model" forces it, "drawn" disables it
  if (wanted === "drawn" || (wanted !== "model" && softwareRendering())) {
    document.documentElement.dataset.aircraft = "drawn";
    return;
  }
  const low = innerWidth < 768 || (nav.deviceMemory ?? 8) <= 4;
  try {
    const { startAirliner } = await import("./renderer");
    await startAirliner(low);
  } catch (error) {
    document.documentElement.dataset.aircraft = "drawn";
    console.warn("3D airliner unavailable, keeping the drawn aircraft:", error);
  }
}

if (document.readyState === "complete") void start();
else addEventListener("load", () => void start(), { once: true });
