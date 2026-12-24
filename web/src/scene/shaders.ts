import { SEEN } from './trail'

/** How many screen heights deep the sea is. */
export const DEEP = 6.5

const NOISE = `
float felt(vec2 p){return texture2D(uFelt,p).r;}
float hash(float n){return fract(sin(n)*43758.5453);}
float noise(float x){float i=floor(x),f=fract(x);f=f*f*(3.-2.*f);return mix(hash(i),hash(i+1.),f);}
float hash2(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
float noise2(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(hash2(i),hash2(i+vec2(1,0)),f.x),mix(hash2(i+vec2(0,1)),hash2(i+vec2(1,1)),f.x),f.y);}
float clouds(vec2 p){return noise2(p)*.55+noise2(p*2.1+3.)*.28+noise2(p*4.3+7.)*.17;}`

export const BACKDROP_VERTEX = 'varying vec2 vUv;void main(){vUv=uv;gl_Position=vec4(position.xy,0.,1.);}'

/** The whole sea as one picture: sky, sun and hills above, canyon walls and seabed below, every edge cut from felt. */
export const BACKDROP_FRAGMENT = `
precision highp float;
varying vec2 vUv;
uniform vec2 uRes,uMouse;
uniform float uT,uCam,uGlow,uOpen,uRise,uWords;
uniform sampler2D uFelt,uTrail,uText;
const float DEEP=${DEEP.toFixed(1)},SEEN=${SEEN};
${NOISE}
// a colour, with fibres lit from the top left
vec3 cloth(vec3 c,vec2 p){
  float a=felt(p*1.7),b=felt(p*1.7+vec2(.003,-.003)),e=felt(p.yx*2.9+.37),big=noise2(p*3.);
  return c*(.74+a*.26+e*.20+big*.055)+(a-b)*.17;
}
// lay a cut piece of felt over what is there. d: distance inside the edge. along: position along it, for the stitches
void lay(inout vec3 col,float d,vec2 p,vec3 c,float along,float shadow){
  d+=(felt(p*2.7)-.5)*.013;
  col*=1.-shadow*.55*smoothstep(-.085,0.,d)-shadow*.35*smoothstep(-.016,0.,d);
  vec3 k=cloth(c,p);
  k*=1.+.20*smoothstep(.014,.0,d)-.16*smoothstep(.0,.34,d);
  float dash=smoothstep(.36,.44,fract(along*26.)),s=smoothstep(.0034,.0014,abs(d-.024))*dash;
  k=mix(k,c*1.18+.22,s*.75)-smoothstep(.0055,.002,abs(d-.0265))*dash*.06*(1.-s);
  col=mix(col,k,smoothstep(-.0012,.0016,d));
}
// halftone: the centre of the dot this pixel belongs to
vec2 cell(vec2 p,float s,out vec2 g){mat2 r=mat2(.866,.5,-.5,.866);vec2 q=r*p/s;g=fract(q)-.5;return (floor(q)+.5)*s*r;}
float dot_(vec2 g,float v,float px){float r=sqrt(clamp(v,0.,1.))*.64;return smoothstep(r+px,r-px,length(g))*step(.004,v);}

vec3 below(vec2 v,float wy,float asp){
  float t=clamp(-wy/DEEP,0.,1.);
  vec3 c=mix(vec3(.17,.33,.80),vec3(.045,.09,.29),smoothstep(-.05,.75,t));
  vec2 p=vec2(v.x,wy),g;
  c=cloth(c,p*.8);
  float px=1.6/uRes.y/.0165;
  vec2 q=cell(p,.0165,g);
  float sx=q.x-asp*.62+q.y*.28;
  float ray=smoothstep(.45,1.,noise(sx*3.1+uT*.05)*.6+noise(sx*7.+4.-uT*.04)*.5)*exp(q.y*.62)*.75;
  float haze=clouds(vec2(q.x*1.4+uT*.02,q.y*1.1))*.34*(1.-t*.5);
  c=mix(c,mix(vec3(.50,.68,1.),vec3(.22,.36,.86),t),dot_(g,ray*.75+max(0.,haze-.12),px)*.62);
  float dm=length(vec2(q.x,q.y+uCam*DEEP)-vec2(uMouse.x*asp,uMouse.y));
  c=mix(c,vec3(.84,1.,.25),dot_(g,uGlow*exp(-dm*dm*26.)*.8,px)*.85);
  float mid=asp*.5,ax=abs(v.x-mid),side=sign(v.x-mid);
  for(int i=0;i<3;i++){
    float f=float(i),y=v.y-uCam*DEEP*(.62+f*.24)+f*7.;
    float w=asp*.055+.17*(2.-f)*min(asp,1.)*.55+(noise(y*1.15+side*9.+f*5.)-.5)*.26*min(asp,1.2)+(noise(y*3.6+side*3.)-.5)*.055;
    w=mix(-.25,w,smoothstep(-.25,-1.3,wy));
    lay(c,(ax-(mid-w))*.93,vec2(v.x,y),mix(vec3(.16,.29,.72),vec3(.075,.14,.42),f*.5)*(1.-t*.35),y,.45);
  }
  float up=wy+DEEP;
  vec2 s=vec2(v.x,up);
  lay(c,.36+.09*sin(v.x*2.1+1.)+.04*sin(v.x*5.+2.)-up,s+3.,vec3(.20,.34,.80),v.x,.5);
  lay(c,.24+.07*sin(v.x*2.9+4.)+.02*sin(v.x*8.)-up,s+5.,vec3(.36,.50,.93),v.x,.5);
  lay(c,.12+.05*sin(v.x*2.2+.4)-up,s+8.,vec3(.93,.85,.68),v.x,.5);
  return c;
}
vec3 above(vec2 v,float wy,float asp){
  vec2 p=vec2(v.x,wy),g;
  vec3 c=cloth(vec3(.985,.925,.785),p*.8);
  float px=1.6/uRes.y/.0145;
  float low=(1.-uRise)*(1.-uRise); // everything starts below the edge and rises into place
  vec2 q=cell(p,.0145,g),sun=vec2(asp*(asp<.8?.72:.70),.60-low*.9);
  float cl=smoothstep(.50,.86,clouds(vec2(q.x*1.25-uT*.012,q.y*3.1)+2.)+q.y*.16)*.72*uRise;
  c=mix(c,vec3(.56,.72,.97),dot_(g,cl,px)*.95);
  c=mix(c,vec3(.80,.96,.22),dot_(g,smoothstep(.235+.23*min(asp,1.),.2,length(q-sun))*.95*uRise,px));
  lay(c,.225-length(p-sun),p+1.7,vec3(.84,.99,.28),atan(p.y-sun.y,p.x-sun.x)*.4,.12*uRise);
  float x=v.x/max(asp,.8)*1.6,w=uT*.35;
  lay(c,.50+.17*smoothstep(.75,1.6,x)*(.7+.5*noise(x*4.))+.02*sin(x*9.)-.10*smoothstep(.6,.1,x)-low*1.-wy,p+vec2(.3,0),vec3(.66,.79,.98),v.x,.26);
  lay(c,.36+.20*smoothstep(1.02,1.55,x)+.035*noise(x*7.)+.09*smoothstep(.45,.0,x)-low*1.1-wy,p+vec2(.7,.2),vec3(.40,.56,.94),v.x,.32);
  lay(c,.395+.014*sin(v.x*7.+w)+.010*sin(v.x*13.-w*1.4)-low*1.2-wy,p+vec2(w*.010,0),vec3(.49,.66,.98),v.x+w*.01,.3);
  lay(c,.315+.022*sin(v.x*5.-w*1.1+1.)+.010*sin(v.x*11.+w)-low*1.3-wy,p+vec2(-w*.014,.4),vec3(.30,.47,.92),v.x-w*.014,.42);
  lay(c,.215+.030*sin(v.x*4.1+w*1.2+2.)+.010*sin(v.x*9.-w)-low*1.4-wy,p+vec2(w*.02,.7),vec3(.19,.34,.80),v.x+w*.02,.46);
  lay(c,.10+.034*sin(v.x*3.3-w*1.3)+.012*sin(v.x*8.+w)-low*1.5-wy,p+vec2(-w*.026,.1),vec3(.115,.225,.62),v.x-w*.026,.5);
  return c;
}
void main(){
  float asp=uRes.x/uRes.y;
  vec2 v=vec2(vUv.x*asp,vUv.y);
  float wy=v.y-uCam*DEEP,m=smoothstep(.02,-.22,wy);
  vec3 c=m<1.?above(v,wy,asp):vec3(0.);
  if(m>0.)c=mix(c,below(v,wy,asp),m);
  if(uOpen>.5){
    // the headline, cut from navy felt and casting a shadow
    float head=0.,shade=0.,keep=0.;
    if(uWords>.001){
      vec4 t=texture2D(uText,vUv);head=t.r*uWords;keep=t.g*uWords;
      for(int i=1;i<6;i++)shade+=texture2D(uText,vUv+vec2(-1.2,2.)*float(i)*uRes.y/620./uRes).r;
      shade*=uWords/5.;
    }
    c*=1.-shade*.42*(1.-head);
    c=mix(c,cloth(vec3(.10,.17,.47),v+4.),head);
    // where the pointer went, the surface melts and the world below shows
    float tr=texture2D(uTrail,vUv).r+(felt(v*1.3)-.5)*.10+(clouds(v*7.+uT*.25)-.5)*.16-keep*.9,open=smoothstep(SEEN,SEEN+.025,tr);
    c*=1.-.21*smoothstep(SEEN-.1,SEEN,tr)*(1.-open);
    if(open>.001){
      vec3 r=below(v+vec2(.02,0.),wy-2.4,asp);
      vec2 g,q=cell(v+vec2(uT*.02,0.),.026,g);
      r=mix(r,vec3(.84,1.,.25),dot_(g,smoothstep(.62,.82,clouds(q*2.6+vec2(0.,uT*.03)))*.55,1.6/uRes.y/.026));
      r=mix(r,cloth(vec3(.86,1.,.32),v+4.),head);
      r*=1.-smoothstep(SEEN+.15,SEEN+.01,tr)*.45;
      c=mix(c,r,open);
    }
  }
  gl_FragColor=vec4(c,1.);
}`

const FUR_VERTEX = `
attribute vec3 aCol;attribute float aW,aS;
varying vec3 vN,vC,vO,vP;varying float vS;
uniform float uT,uLen,uSway;`
const FUR_FRAGMENT = `
precision highp float;
varying vec3 vN,vC,vO,vP;varying float vS;
uniform sampler2D uFelt,uTrail;uniform vec3 uLight;uniform vec2 uRes;uniform float uLit,uCut,uScale,uAmb,uOpen;
float tri(vec3 p,vec3 n){n=abs(n);n/=n.x+n.y+n.z;return texture2D(uFelt,p.yz).r*n.x+texture2D(uFelt,p.xz).r*n.y+texture2D(uFelt,p.xy).r*n.z;}`
/** One shell of fibres: thinner the further out, lit from the top left and by the pointer's light. */
const FUR = `
  float fur=tri(vO*uScale,normalize(vN))*.6+tri(vO*uScale*2.7+.3,normalize(vN))*.4;
  if(vS>.0&&fur<.36+vS*.26)discard;
  vec3 n=normalize(vN);
  float d=clamp(dot(n,normalize(vec3(-.45,.8,.65)))*.5+.5,0.,1.);
  vec3 c=vC*(.52+.66*d*d)*(.80+.26*vS)*(.80+.40*fur)*uAmb;
  c+=vC*pow(1.-abs(n.z),2.5)*.20*(.4+d);
  vec3 dl=uLight-vP;
  c+=vec3(.70,1.,.12)*uLit/(1.+dot(dl,dl)*2.2)*(.25+.75*clamp(dot(n,normalize(dl)),0.,1.))*(.4+fur*.8);`

export const SOLID_VERTEX = `${FUR_VERTEX}
void main(){
  vS=aS;vO=position;
  vec3 p=position;
  p.x+=sin(uT*1.7+position.y*3.+position.z*2.)*uSway*aW*aW;
  p.y+=cos(uT*1.4+position.x*3.+position.z)*uSway*.7*aW*aW;
  p+=normal*aS*uLen;p.y-=aS*aS*uLen*.25;
  vC=aCol;vN=normalize(mat3(modelMatrix)*normal);
  vec4 w=modelMatrix*vec4(p,1.);vP=w.xyz;
  gl_Position=projectionMatrix*viewMatrix*w;
}`
/** uCut hides everything above a height, with a glowing seam: how the agent is knitted into being. */
export const SOLID_FRAGMENT = `${FUR_FRAGMENT}
void main(){
  float edge=uCut-vO.y+(texture2D(uFelt,vO.xz+vO.y).r-.5)*.12;
  if(edge<0.)discard;
  ${FUR}
  c=mix(c,vec3(.92,1.,.28),smoothstep(.07,.0,edge)*step(uCut,3.));
  if(uOpen>.5)c=mix(c,mix(vec3(.06,.12,.36),vec3(.84,1.,.25),smoothstep(.12,.52,dot(c,vec3(.33)))),smoothstep(${SEEN},${SEEN + 0.04},texture2D(uTrail,gl_FragCoord.xy/uRes).r));
  gl_FragColor=vec4(c,1.);
}`

export const FISH_VERTEX = `${FUR_VERTEX}
attribute vec4 iPlace,iColour;attribute vec3 iTurn;varying float vE;
vec2 turn(vec2 p,float a){float c=cos(a),s=sin(a);return mat2(c,s,-s,c)*p;}
void main(){
  vS=aS;vO=position+iPlace.w;
  vec3 p=position+normal*aS*uLen,n=normal;
  p.z+=sin(uT*9.+iTurn.z*5.)*.12*smoothstep(-.05,-.35,position.x)*iTurn.z;
  p.xy=turn(p.xy,iTurn.y);n.xy=turn(n.xy,iTurn.y);
  p.xz=turn(p.xz,-iTurn.x);n.xz=turn(n.xz,-iTurn.x);
  float eye=step(length(aCol),.1);
  vC=mix(iColour.rgb,vec3(.05,.09,.28),eye);vE=iColour.a*(1.-eye);vN=n;
  vec3 w=p*iPlace.w+iPlace.xyz;vP=w;
  gl_Position=projectionMatrix*viewMatrix*vec4(w,1.);
}`
export const FISH_FRAGMENT = `${FUR_FRAGMENT}
varying float vE;
void main(){${FUR} c+=vec3(.52,.72,.05)*vE*(.35+.5*fur);gl_FragColor=vec4(c,1.);}`

/** A file being pulled into the anchor's ring: the nearest edge goes first, and the sheet narrows as it follows. */
export const FILE_VERTEX = `
varying vec2 vUv;uniform float uPull,uSize,uTilt;uniform vec3 uTo,uFrom;
float ease(float k){k=clamp(k,0.,1.);return k*k*(3.-2.*k);}
void main(){
  vUv=uv;
  float c=cos(uTilt),s=sin(uTilt);
  vec3 p=vec3(mat2(c,s,-s,c)*position.xy*uSize,0.)+uFrom;
  float behind=uTo.y>uFrom.y?1.-uv.y:uv.y,e=ease(uPull*1.9-behind*.9),pinch=ease(uPull*2.4-behind*.9);
  vec3 q=vec3(mix(uFrom.x,uTo.x,e)+(p.x-uFrom.x)*mix(1.,.05,pinch),mix(p.y,uTo.y,e),.4);
  gl_Position=projectionMatrix*viewMatrix*vec4(q,1.);
}`
export const FILE_FRAGMENT = 'varying vec2 vUv;uniform sampler2D uTex;uniform float uAlpha;void main(){vec4 c=texture2D(uTex,vUv);gl_FragColor=vec4(c.rgb,c.a*uAlpha);}'

/** uGather 0: in the ring. .5: a cloud in the water. 1: the shape of the agent. */
export const DOTS_VERTEX = `
attribute vec4 aR;uniform float uGather,uSize,uT,uAlpha;uniform vec3 uFrom,uAt,uLight;uniform vec2 uRes;varying float vL;
void main(){
  float k=clamp(uGather*1.7-aR.x*.7,0.,1.),a=aR.y*6.283+k*5.+uT*.3,r=(.5+aR.z*1.7)*sin(k*3.1416),e=k*k*(3.-2.*k);
  vec3 p=mix(uFrom,position*uSize+uAt,e)+vec3(cos(a)*r*1.25,sin(a)*r*.8,sin(a*1.3)*r*.5);
  vec2 d=p.xy-uLight.xy;
  p.xy+=normalize(d+.001)*exp(-dot(d,d)*4.)*sin(k*3.1416)*.5;
  vL=aR.w;
  vec4 v=viewMatrix*vec4(p,1.);
  gl_Position=projectionMatrix*v;
  gl_PointSize=uRes.y*mix(.013,.0052,e)*(.5+aR.w)*uAlpha*step(.001,k)*8.6/-v.z;
}`
export const DOTS_FRAGMENT = `
precision highp float;varying float vL;uniform float uAlpha;
void main(){float a=smoothstep(.5,.40,length(gl_PointCoord-.5));if(a<.01)discard;gl_FragColor=vec4(vL>.44?vec3(.84,1.,.25):vec3(1.,.92,.72),a*uAlpha);}`
