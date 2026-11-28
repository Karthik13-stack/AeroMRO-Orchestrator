/** Photographic sky (Poly Haven, CC0) above the horizon, using the same view rays as the shader scene underneath.
 * Below the horizon it thins into haze so the moving cloud layer stays visible. */
import * as THREE from "three";

/** The files hold the top 56 % of an equirectangular photo: elevation +90 down to about -11 degrees. */
const CROP = 0.56;
/** Turns the photo so its sun and moon sit where the story's sun is. */
const SUN_OFFSET = 0.495;

const LOOKUP = /* glsl */ `
uniform sampler2D dayMap, nightMap;
uniform float tod, drift;
vec3 photo(vec3 d){
  float u=fract(atan(d.x,-d.z)/6.2831853+${SUN_OFFSET}+drift);
  float down=acos(clamp(d.y,-1.,1.))/3.14159265;               // 0 at the zenith, 0.5 at the horizon
  vec2 uv=vec2(u,1.-min(down/${CROP},0.998));
  vec3 day=texture2D(dayMap,uv).rgb;
  // dusk: drain the yellow before blending, otherwise it turns olive against the blue night photo
  float grey=dot(day,vec3(.3,.59,.11));
  day=mix(day,grey*vec3(.96,.9,.98),smoothstep(.2,.65,tod))*(1.-0.55*smoothstep(0.,0.75,tod));
  vec3 night=texture2D(nightMap,uv).rgb*0.3;
  return mix(day,night,smoothstep(0.3,0.95,tod));
}`;

export async function loadSky(low: boolean): Promise<[THREE.Texture, THREE.Texture]> {
  const loader = new THREE.TextureLoader();
  const load = async (name: string) => {
    const t = await loader.loadAsync(`/sky/${name}-${low ? "2k" : "4k"}.webp`);
    t.wrapS = THREE.RepeatWrapping;
    t.minFilter = THREE.LinearFilter;
    t.generateMipmaps = false; // avoids a seam where the longitude wraps
    return t;
  };
  return Promise.all([load("sunset"), load("moonrise")]);
}

export function skyBackground([day, night]: [THREE.Texture, THREE.Texture]) {
  const uniforms = {
    dayMap: { value: day }, nightMap: { value: night }, tod: { value: 0 }, drift: { value: 0 },
    resolution: { value: new THREE.Vector2() }, offset: { value: 0 },
    eye: { value: new THREE.Vector3() }, aim: { value: new THREE.Vector3() },
  };
  const material = new THREE.ShaderMaterial({
    uniforms, depthTest: false, depthWrite: false, transparent: true,
    vertexShader: "void main(){gl_Position=vec4(position.xy,0.,1.);}",
    fragmentShader: `uniform vec2 resolution;uniform float offset;uniform vec3 eye,aim;${LOOKUP}
      float noise(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
      void main(){
        vec3 fw=normalize(aim-eye),rt=normalize(cross(fw,vec3(0.,1.,0.))),up=cross(rt,fw);
        vec2 uv=(gl_FragCoord.xy-.5*resolution)/resolution.y;uv.x-=offset;
        vec3 d=normalize(fw*1.3+rt*uv.x+up*uv.y);
        if(d.y<-0.3) discard;                                    // nothing visible down there: skip the texture work
        float above=smoothstep(-0.012,0.03,d.y);
        float haze=0.8*exp(min(d.y,0.)*14.);                     // thins out looking further down
        vec3 c=photo(d.y>0.012?d:normalize(vec3(d.x,0.012,d.z)));
        c+=(noise(gl_FragCoord.xy)-.5)/255.;                     // no banding in the smooth gradients
        gl_FragColor=vec4(c,mix(haze,1.,above));
      }`,
  });
  const scene = new THREE.Scene();
  const quad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), material);
  quad.frustumCulled = false;
  scene.add(quad);
  return { scene, uniforms };
}

/** Reflections taken from the same photographs, pre-filtered once per time-of-day step. */
export function skyEnvironments(renderer: THREE.WebGLRenderer, [day, night]: [THREE.Texture, THREE.Texture], steps: number): THREE.Texture[] {
  const pmrem = new THREE.PMREMGenerator(renderer);
  const out: THREE.Texture[] = [];
  for (let i = 0; i < steps; i++) {
    const scene = new THREE.Scene();
    const dome = new THREE.Mesh(new THREE.SphereGeometry(10, 48, 32), new THREE.ShaderMaterial({
      side: THREE.BackSide,
      uniforms: { dayMap: { value: day }, nightMap: { value: night }, tod: { value: i / (steps - 1) }, drift: { value: 0 } },
      vertexShader: "varying vec3 v;void main(){v=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}",
      fragmentShader: `varying vec3 v;${LOOKUP}
        void main(){vec3 d=normalize(v);vec3 c=photo(d.y>0.012?d:normalize(vec3(d.x,0.012,d.z)));
        c*=1.-0.6*smoothstep(0.,-0.6,d.y);gl_FragColor=vec4(pow(c,vec3(2.2)),1.);}`, // lighting is computed in linear light
    }));
    scene.add(dome);
    out.push(pmrem.fromScene(scene, 0.02).texture);
    dome.geometry.dispose();
    (dome.material as THREE.Material).dispose();
  }
  pmrem.dispose();
  return out;
}
