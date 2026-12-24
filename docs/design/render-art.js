const {chromium}=require('playwright'),fs=require('fs');const which=process.argv[2];
(async()=>{const b=await chromium.launch({args:['--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist']});const p=await b.newPage({viewport:{width:500,height:320}});p.on('pageerror',e=>console.log(e.message));
await p.goto('file://'+__dirname+'/render.html');await p.waitForTimeout(3500);
const out=await p.evaluate(async which=>{__anchorty.hero();window.requestAnimationFrame=()=>0;await new Promise(r=>setTimeout(r,300));const k=__k,o={};k.R.setPixelRatio(1);
const save=(n,t,q)=>o[n]=document.getElementById('gl').toDataURL(t,q);
const tc=document.createElement('canvas');tc.width=tc.height=4;k.U.uTrail.value=new k.THREE.CanvasTexture(tc);k.U.uTextA.value=0;k.U.uIntro.value=1;k.U.uGlow.value=0;k.U.uT.value=6;
if(which=='bg'){k.R.setSize(1600,1000,false);k.U.uRes.value.set(1600,1000);for(const [n,c] of [['low',-.043],['mid',-.02],['high',.004],['deep',.33],['deeper',.62],['floor',1]]){k.U.uCam.value=c;k.R.setClearColor(0,1);k.R.clear();k.R.render(k.back,k.bcam);save(n+'.jpg','image/jpeg',.74)}}
else{k.R.setSize(640,640,false);k.U.uRes.value.set(640,640);k.cam.aspect=1;k.cam.updateProjectionMatrix();k.R.setClearColor(0,0);k.U.uCam.value=.5;k.G.uLit.value=0;
const hide=()=>[k.octo,k.anchor,k.fish].forEach(x=>x.visible=false);k.scene.children.forEach(c=>c.visible=false);
const col=k.octo.geometry.attributes.aCol,base=col.array.slice();
for(const [n,c] of [['cream',null],['sky',[.55,.74,1]],['peach',[1,.70,.42]],['lilac',[.80,.66,1]]]){hide();k.octo.visible=true;k.octo.position.set(0,.18,0);k.octo.scale.setScalar(1.55);k.octo.rotation.set(0,n=='sky'?.3:n=='peach'?-.3:0,0);k.octo.material.uniforms.uCut.value=9;k.eyes.forEach(e=>{e.visible=true;e.scale.y=1});k.mouth.visible=true;
 for(let i=0;i<col.count;i++){const pink=base[i*3+1]<.7;for(let j=0;j<3;j++)col.array[i*3+j]=c&&!pink?c[j]*base[i*3]*(.55+.45*base[i*3+1]):base[i*3+j]}col.needsUpdate=true;k.R.clear();k.R.render(k.scene,k.cam);save('octo-'+n+'.png','image/png')}
hide();k.anchor.visible=true;k.line.visible=false;k.anchor.position.set(0,-.2,0);k.anchor.scale.setScalar(1.25);k.anchor.rotation.set(0,-.3,.06);k.anchor.material.uniforms.uCut.value=9;k.R.clear();k.R.render(k.scene,k.cam);save('anchor.png','image/png');
hide();k.fish.visible=true;for(const [n,c,r] of [['pass',[.93,.96,.62,.42],0],['wait',[.50,.66,1,0],0],['fail',[1,.42,.56,0],Math.PI]]){k.aP.fill(0);for(let i=0;i<k.NS*24;i++){k.aP[i*4+1]=i<k.NS?0:99;k.aP[i*4+3]=4.4;k.aR[i*3]=.35;k.aR[i*3+1]=r;k.aR[i*3+2]=.1;for(let j=0;j<4;j++)k.aK[i*4+j]=c[j]}k.bP.needsUpdate=k.bR.needsUpdate=k.bK.needsUpdate=true;k.R.clear();k.R.render(k.scene,k.cam);save('fish-'+n+'.png','image/png')}}
return o},which);
for(const n in out){fs.writeFileSync(__dirname+'/'+n,Buffer.from(out[n].split(',')[1],'base64'))}await b.close()})()
