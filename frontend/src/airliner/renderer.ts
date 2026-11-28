/** The glTF airliner, drawn on a transparent canvas over the shader sky.
 * Camera pose, day-to-night value, pointer offset, spar heat, bank and bob follow the story's own formulas. */
import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";
import { loadSky, skyBackground, skyEnvironments } from "./sky";

export interface StoryGlobals {
  __ch?: number;
  __P?: number[]; // camera position, target, screen offset
  __tod?: number;
  __M?: number[]; // smoothed pointer
  __hot?: number; // wing-spar heat
  __noPlane?: number; // 1 hides the drawn aircraft
  __real?: number; // real footage mode
}

const MOON = new THREE.Color(0x8fa6c8);
const SPAN = 6.8; // wingspan in scene units; the camera keyframes were written for an aircraft about this size
const FOV = THREE.MathUtils.radToDeg(2 * Math.atan(0.5 / 1.3)); // the shader's ray: fw*1.3 + up*uv.y
const smooth = (a: number, b: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};
// the same day and night colours the sky shader uses
const COLOURS = {
  sun: [[1, 0.76, 0.52], [0.15, 0.18, 0.23]], zenith: [[0.09, 0.16, 0.27], [0.008, 0.011, 0.018]],
  mid: [[0.3, 0.4, 0.5], [0.022, 0.029, 0.042]], horizon: [[0.86, 0.7, 0.52], [0.052, 0.066, 0.086]],
};
function colour(name: keyof typeof COLOURS, tod: number, out = new THREE.Color()) {
  const [d, n] = COLOURS[name];
  return out.setRGB(d[0] + (n[0] - d[0]) * tod, d[1] + (n[1] - d[1]) * tod, d[2] + (n[2] - d[2]) * tod, THREE.SRGBColorSpace);
}
function sunDirection(tod: number) {
  return new THREE.Vector3(0.62, 0.05 + tod * 0.55, -0.75).normalize();
}

/** Reflections of the actual sky: a gradient dome with a sun, pre-filtered once per time-of-day step. */
function environments(renderer: THREE.WebGLRenderer, steps: number): THREE.Texture[] {
  const pmrem = new THREE.PMREMGenerator(renderer);
  const out: THREE.Texture[] = [];
  for (let i = 0; i < steps; i++) {
    const tod = i / (steps - 1);
    const scene = new THREE.Scene();
    const dome = new THREE.Mesh(new THREE.SphereGeometry(10, 32, 24), new THREE.ShaderMaterial({
      side: THREE.BackSide,
      uniforms: { zenith: { value: colour("zenith", tod) }, mid: { value: colour("mid", tod) }, horizon: { value: colour("horizon", tod) },
        sun: { value: colour("sun", tod) }, dir: { value: sunDirection(tod) } },
      vertexShader: "varying vec3 v;void main(){v=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}",
      fragmentShader: `uniform vec3 zenith,mid,horizon,sun,dir;varying vec3 v;
        void main(){vec3 d=normalize(v);float t=clamp(d.y*1.6+.05,0.,1.);
        vec3 c=mix(horizon,mid,smoothstep(0.,.45,t));c=mix(c,zenith,smoothstep(.3,1.,t));
        c=mix(c,horizon*.45,smoothstep(0.,-.5,d.y));c+=sun*(pow(max(dot(d,dir),0.),40.)*4.);gl_FragColor=vec4(c,1.);}`,
    }));
    scene.add(dome);
    out.push(pmrem.fromScene(scene, 0.02).texture);
    dome.geometry.dispose();
    (dome.material as THREE.Material).dispose();
  }
  pmrem.dispose();
  return out;
}

function glowTexture(): THREE.Texture {
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const g = c.getContext("2d")!;
  const grad = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  grad.addColorStop(0, "rgba(255,255,255,1)");
  grad.addColorStop(0.18, "rgba(255,255,255,.75)");
  grad.addColorStop(0.45, "rgba(255,255,255,.18)");
  grad.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = grad;
  g.fillRect(0, 0, 64, 64);
  return new THREE.CanvasTexture(c);
}

/** Cabin light mask: the window texture is dark glass on a white surround, so the inverse marks what glows. */
function inverted(map: THREE.Texture): THREE.Texture {
  const img = map.image as CanvasImageSource & { width: number; height: number };
  const c = document.createElement("canvas");
  c.width = img.width;
  c.height = img.height;
  const g = c.getContext("2d")!;
  g.fillStyle = "#fff"; // transparent texels belong to the surround, not the glass
  g.fillRect(0, 0, c.width, c.height);
  g.drawImage(img, 0, 0);
  g.globalCompositeOperation = "difference";
  g.fillStyle = "#fff";
  g.fillRect(0, 0, c.width, c.height);
  const out = map.clone(); // keeps wrapping, orientation and texture transform
  out.source = new THREE.Source(c);
  out.needsUpdate = true;
  return out;
}

/** Vertex of the model that scores highest, so lights sit on the real geometry. */
function extreme(root: THREE.Object3D, score: (v: THREE.Vector3) => number): THREE.Vector3 {
  const v = new THREE.Vector3(), best = new THREE.Vector3();
  let top = -Infinity;
  root.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh) return;
    const p = mesh.geometry.getAttribute("position");
    for (let i = 0; i < p.count; i++) {
      v.fromBufferAttribute(p, i).applyMatrix4(mesh.matrixWorld);
      const s = score(v);
      if (s > top) { top = s; best.copy(v); }
    }
  });
  return best;
}

export async function startAirliner(low: boolean): Promise<void> {
  const w = window as unknown as StoryGlobals;
  const reduced = matchMedia("(prefers-reduced-motion:reduce)").matches;
  const sky = document.getElementById("gl")!;
  const canvas = document.createElement("canvas");
  canvas.id = "air";
  canvas.setAttribute("aria-hidden", "true");
  canvas.style.cssText = "position:fixed;inset:0;width:100%;height:100%;z-index:-2;pointer-events:none;display:none";
  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: !low, powerPreference: "high-performance" });
  renderer.setPixelRatio(1); // the sky pass covers the whole screen, so extra density is costly
  renderer.toneMapping = THREE.ACESFilmicToneMapping;

  const gltf = await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).loadAsync(`/models/airliner-${low ? "low" : "high"}.glb`);
  const model = gltf.scene;
  const turn = new THREE.Group(); // source nose points to -x; the story flies toward -z
  turn.add(model);
  turn.rotation.y = -Math.PI / 2;
  turn.updateMatrixWorld(true);
  let box = new THREE.Box3().setFromObject(turn);
  const size = box.getSize(new THREE.Vector3());
  turn.scale.setScalar(SPAN / size.x);
  turn.updateMatrixWorld(true);
  box = new THREE.Box3().setFromObject(turn);
  const centre = box.getCenter(new THREE.Vector3());
  // centre along span and length; put the wing roots where the drawn aircraft had its fuselage
  turn.position.set(-centre.x, -(box.min.y + (box.max.y - box.min.y) * 0.3), -centre.z);
  turn.updateMatrixWorld(true);

  const windows: THREE.MeshStandardMaterial[] = [];
  model.traverse((o) => {
    const m = (o as THREE.Mesh).material as THREE.MeshStandardMaterial | undefined;
    if (m?.name === "windows_side" && !windows.includes(m)) windows.push(m);
  });
  for (const m of windows) {
    if (!m.map) continue;
    m.emissiveMap = inverted(m.map);
    m.emissive.setHex(0xffc98a);
    m.emissiveIntensity = 0;
  }

  const tipL = extreme(turn, (v) => -v.x);
  const tipR = extreme(turn, (v) => v.x);
  const fin = extreme(turn, (v) => v.y);
  const nose = extreme(turn, (v) => -v.z);
  // left wing, as close as possible to the point the story camera frames (x -1.6, z 0.36): take the wing surface there
  const ray = new THREE.Raycaster(new THREE.Vector3(), new THREE.Vector3(0, -1, 0));
  let spar: THREE.Vector3 | null = null;
  for (let step = 0; step <= 30 && !spar; step++) {
    const z = 0.36 + (step % 2 ? 1 : -1) * Math.ceil(step / 2) * 0.1;
    ray.ray.origin.set(-1.6, 4, z);
    const hit = ray.intersectObject(turn, true)[0];
    if (hit) spar = hit.point.clone();
  }
  spar ??= new THREE.Vector3(-1.6, 0, 0.36);

  const scene = new THREE.Scene();
  const plane = new THREE.Group(); // bank
  plane.add(turn);
  scene.add(plane);
  const camera = new THREE.PerspectiveCamera(FOV, 1, 0.05, 200);
  const sun = new THREE.DirectionalLight();
  const ambient = new THREE.HemisphereLight();
  scene.add(sun, ambient);
  const STEPS = 7;
  // the photographs are optional: without them the shader sky shows through and reflections are generated
  const photos = await loadSky(low).catch((error) => {
    console.warn("sky photographs unavailable, keeping the drawn sky:", error);
    return null;
  });
  const background = photos ? skyBackground(photos) : null;
  const env = photos ? skyEnvironments(renderer, photos, STEPS) : environments(renderer, STEPS);

  const dot = glowTexture();
  const lamp = (at: THREE.Vector3, hex: number, scale: number) => {
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: dot, color: hex, blending: THREE.AdditiveBlending, depthWrite: false, transparent: true }));
    s.position.copy(at);
    s.scale.setScalar(scale);
    plane.add(s);
    return s;
  };
  const up = (v: THREE.Vector3, y: number) => v.clone().add(new THREE.Vector3(0, y, 0));
  const red = lamp(tipL, 0xff2a22, 0.42), green = lamp(tipR, 0x2dff6a, 0.42), tail = lamp(up(fin, 0.04), 0xffffff, 0.32);
  const strobeL = lamp(tipL, 0xffffff, 0.9), strobeR = lamp(tipR, 0xffffff, 0.9);
  const beacon = lamp(new THREE.Vector3(0, -0.4, 0.2), 0xff2a22, 0.7);
  ray.ray.origin.set(0, -4, 0.2);
  ray.ray.direction.set(0, 1, 0);
  const belly = ray.intersectObject(turn, true)[0];
  if (belly) beacon.position.copy(up(belly.point, -0.05));
  const sparGlow = lamp(up(spar, 0.07), 0xffa61f, 1.1);
  sparGlow.material.blending = THREE.NormalBlending; // additive amber disappears against a sunlit wing
  sparGlow.material.color.setHex(0xff8c00);
  const sparCore = lamp(up(spar, 0.09), 0xffc23d, 0.26); // a defined point, so the flag reads against sunlit metal
  sparCore.material.blending = THREE.NormalBlending;
  const sparLight = new THREE.PointLight(0xff9a14, 0, 2.2, 1.6);
  sparLight.position.copy(up(spar, 0.25));
  plane.add(sparLight);
  const sensors = [up(nose, 0.02), new THREE.Vector3(spar.x * 0.8, spar.y - 0.4, spar.z - 0.5), up(fin, -0.55)].map((p) => lamp(p, 0xd6e8f5, 0.34));

  document.body.insertBefore(canvas, sky.nextSibling);
  const marker = document.createElement("div");
  marker.id = "sparmark";
  marker.setAttribute("aria-hidden", "true");
  marker.innerHTML = "<i></i><b>Left wing spar: flagged</b>";
  document.body.appendChild(marker);
  const point = new THREE.Vector3();
  let frames = 0;
  let panel: DOMRect | undefined;
  let ready = false, lost = false, envIndex = -1, width = 0, height = 0, offset = 99;
  canvas.addEventListener("webglcontextlost", (e) => {
    e.preventDefault();
    lost = true;
    document.getElementById("sparmark")?.remove();
    canvas.style.display = "none";
    w.__noPlane = 0;
    document.documentElement.dataset.aircraft = "drawn";
  });

  const target = new THREE.Vector3();
  function frame(ms: number) {
    if (lost) return;
    const P = w.__P, ch = w.__ch ?? 0, tod = w.__tod ?? 0, M = w.__M ?? [0, 0], hot = w.__hot ?? 0;
    // footage or a local aircraft cut-out replaces the 3D model
    const replaced = !!w.__real || document.getElementById("pl")?.style.display === "block";
    canvas.style.display = ready && !replaced ? "block" : "none";
    if (!P || replaced) return;
    const T = reduced ? 0 : ms / 1000;
    if (innerWidth !== width || innerHeight !== height || Math.abs(P[6] - offset) > 1e-4) {
      if (innerWidth !== width || innerHeight !== height) {
        width = innerWidth; height = innerHeight;
        renderer.setSize(width, height, false);
        camera.aspect = width / height;
      }
      offset = P[6];
      camera.setViewOffset(width, height, -offset * height, 0, width, height); // the shader shifts its view by the same amount
    }
    camera.position.set(P[0] + M[0] * 0.6, P[1] + Math.sin(T * 0.5) * 0.08 + M[1] * 0.35, P[2]);
    camera.lookAt(target.set(P[3], P[4], P[5]));
    plane.rotation.z = 0.1 * Math.sin(T * 0.36) * (ch < 2 ? 1 : 0.5);

    colour("sun", tod, sun.color).lerp(MOON, smooth(0.4, 1, tod));
    sun.position.copy(sunDirection(tod));
    sun.intensity = 2.4 - 1.2 * tod;
    colour("mid", tod, ambient.color);
    colour("horizon", tod, ambient.groundColor);
    ambient.color.lerp(MOON, 0.35 * tod);
    ambient.intensity = 0.7;
    const step = Math.round(tod * (STEPS - 1));
    if (step !== envIndex) { envIndex = step; scene.environment = env[step]; }
    scene.environmentIntensity = photos ? 0.85 + tod * 0.8 : 0.95 + tod * 0.9;
    renderer.toneMappingExposure = 0.92 - 0.12 * tod;
    for (const m of windows) m.emissiveIntensity = m.emissiveMap ? 0.9 * smooth(0.35, 0.9, tod) : 0;

    const pulse = 0.6 + 0.4 * Math.sin(T * 6);
    sparGlow.material.opacity = Math.min(0.85, hot * pulse);
    sparGlow.scale.setScalar(0.8 + 0.5 * pulse);
    sparCore.material.opacity = Math.min(1, hot * 1.1);
    sparCore.scale.setScalar(0.2 + 0.1 * pulse);
    sparLight.intensity = hot * pulse * 1.8;
    red.material.opacity = green.material.opacity = 0.9;
    tail.material.opacity = 0.7;
    beacon.visible = !reduced && (T * 1.1) % 1 < 0.12;
    strobeL.visible = strobeR.visible = !reduced && (T * 0.9) % 1 > 0.93;
    const q = smooth(0.4, 1, ch) * (1 - smooth(2.2, 3, ch)) * (0.5 + 0.5 * Math.sin(T * 3));
    for (const s of sensors) { s.visible = q > 0.01; s.material.opacity = q; }

    if (background) {
      const u = background.uniforms;
      renderer.getDrawingBufferSize(u.resolution.value);
      u.offset.value = P[6];
      u.eye.value.copy(camera.position);
      u.aim.value.copy(target);
      u.tod.value = tod;
      u.drift.value = T * 0.00025; // clouds creep across the sky
      renderer.autoClear = true;
      renderer.render(background.scene, camera);
      renderer.autoClear = false;
      renderer.clearDepth();
    }
    renderer.render(scene, camera);
    // mark the flagged spot while the telemetry and twin chapters are on screen
    plane.updateMatrixWorld();
    point.copy(sparCore.position).applyMatrix4(plane.matrixWorld).project(camera);
    const show = ready && hot > 0.35 && ch > 0.5 && ch < 2.6 && point.z < 1;
    marker.style.display = show ? "block" : "none";
    if (show) {
      // never let it hide behind the chapter text: hold it just outside the panel
      if (frames++ % 12 === 0) { // reading layout every frame is wasteful; the pinned panel barely moves
        panel = [...document.querySelectorAll("#s2 .grid>div:first-child, #s3 .grid>div:first-child")]
          .map((e) => e.getBoundingClientRect()).find((b) => b.top < height * 0.7 && b.bottom > height * 0.3);
      }
      let x = ((point.x + 1) / 2) * width, y = ((1 - point.y) / 2) * height;
      const covered = !!panel && x < panel.right + 30 && y > panel.top - 20 && y < panel.bottom + 20;
      marker.classList.toggle("off", covered); // the ring only shows where it really is on the wing
      if (panel && covered) {
        if (width > 768) x = panel.right + 30;
        else y = Math.min(height - 120, panel.bottom + 60);
      }
      x = Math.min(width - 210, Math.max(30, x));
      y = Math.min(height - 80, Math.max(110, y));
      marker.style.transform = `translate3d(${x}px,${y}px,0)`;
    }
    if (!ready) {
      ready = true;
      w.__noPlane = 1;
      canvas.style.display = "block";
      document.documentElement.dataset.aircraft = "model";
      if (reduced) dispatchEvent(new Event("scroll")); // the sky only redraws on scroll: let it drop the drawn aircraft
    }
  }
  // compile and draw once before swapping, so the drawn aircraft never disappears into a blank frame
  // upload every mesh, texture and environment now, so nothing stalls the first time it scrolls into view
  const meshes: THREE.Object3D[] = [];
  scene.traverse((o) => { if (o.frustumCulled) meshes.push(o); });
  for (const o of meshes) o.frustumCulled = false;
  renderer.setSize(64, 64, false);
  camera.position.set(8, 3, 8);
  camera.lookAt(0, 0, 0);
  for (const texture of env) { scene.environment = texture; renderer.render(scene, camera); }
  for (const o of meshes) o.frustumCulled = true;
  if (reduced) {
    const draw = () => requestAnimationFrame(frame);
    addEventListener("scroll", draw, { passive: true });
    addEventListener("resize", draw);
    draw();
  } else {
    const loop = (ms: number) => { requestAnimationFrame(loop); frame(ms); };
    requestAnimationFrame(loop);
  }
}
