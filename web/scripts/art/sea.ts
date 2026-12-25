/** Pieces of the sea that need to lie apart: waves that repeat sideways, so things can float between them, and a bubble to write on. */
import { CanvasTexture, Mesh, OrthographicCamera, PlaneGeometry, RepeatWrapping, Scene, ShaderMaterial, Vector2, Vector3, WebGLRenderer, NoToneMapping, LinearSRGBColorSpace, ColorManagement } from 'three'
import { makeFeltTile } from '../../src/look/felt'

const HEAD = `
precision highp float;
varying vec2 vUv;uniform vec2 uRes;uniform vec3 uColour;uniform float uSeed;uniform sampler2D uFelt;
float felt(vec2 p){return texture2D(uFelt,p).r;}
vec2 cell(vec2 p,float s,out vec2 g){mat2 r=mat2(.866,.5,-.5,.866);vec2 q=r*p/s;g=fract(q)-.5;return (floor(q)+.5)*s*r;}
float dot_(vec2 g,float v,float px){float r=sqrt(clamp(v,0.,1.))*.64;return smoothstep(r+px,r-px,length(g))*step(.004,v);}
vec3 cloth(vec3 c,vec2 p){
  float a=felt(p*1.875),b=felt(p*1.875+vec2(.003,-.003)),e=felt(p.yx*3.125+.37);
  return c*(.76+a*.27+e*.21)+(a-b)*.17;
}`
/** One wave, 1.6 long, after which it starts again. Above it only its shadow. */
const WAVE = `${HEAD}
void main(){
  vec2 p=vec2(vUv.x*1.6,vUv.y*uRes.y/uRes.x*1.6);
  float k=6.28318/1.6*p.x,top=uRes.y/uRes.x*1.6;
  float h=top-.098+.022*sin(k*2.+uSeed)+.011*sin(k*5.+uSeed*2.3)+.005*sin(k*9.-uSeed);
  float d=h-p.y+(felt(p*2.5+uSeed)-.5)*.013;
  float shade=(.34*smoothstep(-.055,0.,d)+.30*smoothstep(-.014,0.,d))*smoothstep(top,top-.012,p.y);
  vec3 c=cloth(uColour,p+vec2(0.,uSeed));
  c*=1.+.20*smoothstep(.014,.0,d)-.20*smoothstep(.0,.20,d);
  float dash=smoothstep(.36,.44,fract(p.x*25.)),s=smoothstep(.0036,.0014,abs(d-.024))*dash;
  c=mix(c,uColour*1.18+.22,s*.8)-smoothstep(.0055,.002,abs(d-.0265))*dash*.06*(1.-s);
  float in_=smoothstep(-.0012,.0016,d),a=max(in_,shade*(1.-in_));
  gl_FragColor=vec4(mix(vec3(.03,.06,.24),c,in_/max(a,.001)),a);
}`
/** A felt bubble: calm in the middle, where words go, halftone light around the rim. */
const BUBBLE = `${HEAD}
void main(){
  vec2 p=(vUv-.5)*2.12,q,g;
  float r=length(p),an=atan(p.y,p.x),d=1.-r+(felt(p*.9+uSeed)-.5)*.022;
  vec3 c=cloth(uColour*(1.-.16*smoothstep(.9,.2,r)),p*.42+uSeed);
  c*=1.+.22*smoothstep(.03,.0,d);
  float px=2.2/uRes.y/.052*2.12;
  q=cell(p,.052,g);
  float rq=length(q),light=dot(normalize(q),normalize(vec2(-.62,.78)));
  c=mix(c,vec3(.68,.81,1.),dot_(g,smoothstep(.58,1.05,rq)*(.18+.95*smoothstep(-.1,1.,light)),px)*.85);
  c=mix(c,vec3(.84,1.,.25),dot_(g,smoothstep(.70,1.02,rq)*smoothstep(.35,1.,-light)*.9,px)*.95);
  float dash=smoothstep(.34,.42,fract(an*9.55)),st=smoothstep(.011,.004,abs(d-.075))*dash;
  c=mix(c,vec3(.97,.92,.78),st*.85);
  // a scrap of pale felt where the light falls on it
  vec2 h=p-vec2(-.585,.655);h=mat2(.79,.61,-.61,.79)*h;
  float hd=.088-length(h*vec2(.55,1.6))+(felt(p*1.4)-.5)*.02;
  c*=1.-.35*smoothstep(-.05,0.,hd)*(1.-smoothstep(-.004,.006,hd));
  c=mix(c,cloth(vec3(.93,.96,1.),p*.42),smoothstep(-.004,.006,hd));
  float in_=smoothstep(-.004,.006,d),a=max(in_,.42*smoothstep(-.10,0.,d-.012)*(1.-in_));
  gl_FragColor=vec4(mix(vec3(.02,.05,.20),c,in_/max(a,.001)),a);
}`

export const PIECES: Record<string, { w: number; h: number; colour: [number, number, number]; seed: number; code: string; /** Widest side of the file. */ size: number }> = {
  'wave-far': { w: 1600, h: 300, colour: [0.47, 0.64, 0.98], seed: 0.6, code: WAVE, size: 1280 },
  'wave-mid': { w: 1600, h: 300, colour: [0.28, 0.45, 0.91], seed: 2.9, code: WAVE, size: 1280 },
  'wave-near': { w: 1600, h: 300, colour: [0.15, 0.285, 0.72], seed: 5.2, code: WAVE, size: 1280 },
  bubble: { w: 640, h: 640, colour: [0.165, 0.305, 0.745], seed: 0.3, code: BUBBLE, size: 480 },
}
export function cut(names: string[]): Record<string, string> {
  ColorManagement.enabled = false
  const canvas = document.createElement('canvas'), renderer = new WebGLRenderer({ canvas, alpha: true, premultipliedAlpha: false, preserveDrawingBuffer: true }), out: Record<string, string> = {}
  renderer.outputColorSpace = LinearSRGBColorSpace
  renderer.toneMapping = NoToneMapping
  renderer.setPixelRatio(1)
  renderer.setClearColor(0, 0)
  const felt = new CanvasTexture(makeFeltTile(512))
  felt.wrapS = felt.wrapT = RepeatWrapping
  felt.anisotropy = 8
  for (const name of names) {
    const { w, h, colour, seed, code } = PIECES[name]!, stage = new Scene()
    renderer.setSize(w, h, false)
    stage.add(new Mesh(new PlaneGeometry(2, 2), new ShaderMaterial({
      uniforms: { uRes: { value: new Vector2(w, h) }, uColour: { value: new Vector3(...colour) }, uSeed: { value: seed }, uFelt: { value: felt } }, transparent: false, depthTest: false,
      vertexShader: 'varying vec2 vUv;void main(){vUv=uv;gl_Position=vec4(position.xy,0.,1.);}', fragmentShader: code,
    })))
    renderer.render(stage, new OrthographicCamera(-1, 1, 1, -1, 0, 1))
    out[name] = canvas.toDataURL('image/png')
  }
  renderer.dispose()
  return out
}
