import {useEffect,useRef} from "react"
import useMascotTravel from "./useMascotTravel"
import {AmbientLight,Color,DirectionalLight,Group,Mesh,MeshPhysicalMaterial,PerspectiveCamera,Scene,SphereGeometry,SRGBColorSpace,ACESFilmicToneMapping,Vector3,QuadraticBezierCurve3,TubeGeometry,WebGLRenderer} from "three"

const palette={skin:0xe0dbfb,body:0x7666bd,pupil:0x171431,glint:0xfff7ef,cheek:0xdb9bdf}
export default function CopilotMascot({mood,roaming}){
  const el=useRef(null), mode=useRef(mood)
  useMascotTravel(el,roaming)
  useEffect(()=>{mode.current=roaming?"run":mood},[mood,roaming])
  useEffect(()=>{
    const host=el.current
    const reduced=matchMedia("(prefers-reduced-motion: reduce)")
    let renderer
    try{renderer=new WebGLRenderer({alpha:true,antialias:true,powerPreference:"low-power"})}
    catch{return}
    const scene=new Scene(), camera=new PerspectiveCamera(33,192/158,.1,30)
    camera.position.set(0,.26,6.85);camera.lookAt(0,.28,0)
    renderer.setPixelRatio(Math.min(devicePixelRatio,1.55))
    renderer.setSize(192,158)
    renderer.outputColorSpace=SRGBColorSpace
    renderer.toneMapping=ACESFilmicToneMapping
    renderer.toneMappingExposure=1.24
    host.append(renderer.domElement)
    const ambient=new AmbientLight(0xc8b8ff,1.3);scene.add(ambient)
    const light=(hex,intensity,x,y,z)=>{
      const lamp=new DirectionalLight(hex,intensity);lamp.position.set(x,y,z);scene.add(lamp)
    }
    light(0xffead9,3,3,4,5);light(0x648dff,2.9,-4,1,2);light(0xa788ff,3.4,2,3,-4)
    const geo=new SphereGeometry(1,32,24)
    const mats=Object.fromEntries(Object.entries(palette).map(([k,v])=>[k,new MeshPhysicalMaterial({color:new Color(v),roughness:k==="pupil"?.21:.42,clearcoat:.3})]))
    function orb(parent,key,x,y,z,sx,sy,sz){
      const mesh=new Mesh(geo,mats[key]);mesh.position.set(x,y,z);mesh.scale.set(sx,sy,sz);parent.add(mesh);return mesh
    }
    const actor=new Group();scene.add(actor)
    orb(actor,"body",0,-.53,-.29,.61,.57,.42)
    const feet=[-.30,.30].map(x=>orb(actor,"body",x,-.99,-.02,.29,.24,.43))
    const head=new Group();head.position.set(0,.33,.05);actor.add(head)
    orb(head,"skin",0,.29,0,1.04,.93,.81)
    const eyes=[-.42,.42].map((x,i)=>{
      const eye=new Group();eye.position.set(x,.24,.721);eye.rotation.y=i?.24:-.24;head.add(eye)
      orb(eye,"pupil",0,0,0,.135,.158,.061)
      orb(eye,"glint",-.036,.049,.048,.038,.039,.023)
      orb(eye,"skin",.043,-.046,.042,.017,.019,.014)
      orb(head,"cheek",x*1.40,.038,.625,.12,.05,.026)
      return eye
    })
    const mouth=new TubeGeometry(new QuadraticBezierCurve3(new Vector3(-.16,-.035,.751),new Vector3(.008,-.215,.753),new Vector3(.16,-.039,.751)),16,.019,8,false)
    head.add(new Mesh(mouth,mats.pupil))
    const arms=[-.58,.58].map((x,i)=>{
      const arm=new Group();arm.position.set(x,-.47,-.03);actor.add(arm)
      orb(arm,"body",i?.04:-.04,-.24,.14,.18,.36,.19)
      orb(arm,"skin",i?.075:-.075,-.44,.23,.226,.19,.20)
      return arm
    })
    let tx=0,ty=0,frame,last=0,prev="idle",entered=performance.now(),start=entered
    let poked=performance.now()-3000,pokes=0,hover=false
    const poke=()=>{poked=performance.now();pokes++;host.dataset.trick=String(pokes%3)}
    const key=e=>{if(e.key===" "||e.key==="Enter"){e.preventDefault();poke()}}
    const track=e=>{
      hover=true
      const r=host.getBoundingClientRect();tx=Math.max(-1,Math.min(1,(e.clientX-(r.x+r.width/2))/(r.width/2)));ty=Math.max(-1,Math.min(1,(e.clientY-(r.y+r.height/2))/(r.height/2)))
    }
    const reset=()=>{tx=0;ty=0;hover=false}
    host.addEventListener("pointermove",track)
    host.addEventListener("pointerleave",reset)
    host.addEventListener("pointerdown",poke)
    host.addEventListener("keydown",key)
    function render(now){
      frame=requestAnimationFrame(render)
      if(document.hidden||now-last<1000/30)return
      last=now
      if(reduced.matches&&start===0)return
      const t=reduced.matches?0:(now-start)/1000
      if(prev!==mode.current){prev=mode.current;entered=now}
      const phase=(now-entered)/1000
      const thinking=prev==="thinking", happy=prev==="success"
      const running=reduced.matches?false:prev==="run"
      const waving=(prev==="hello"&&phase<1.6)||prev==="bye"
      const wave=waving&&!reduced.matches?Math.sin(Math.min(1,phase*3)*Math.PI/2):0
      const nod=happy&&phase<1.2&&!reduced.matches?Math.sin(phase*12)*Math.sin(phase/1.2*Math.PI)*.14:0
      const tick=(now-poked)/1000
      const playing=tick<.84&&!reduced.matches
      const jiggle=playing?Math.sin(tick/.84*Math.PI):0
      const trick=pokes%3
      const bounce=trick===2?jiggle*Math.abs(Math.sin(tick*11))*.20:0
      actor.position.y=-.11+.023*Math.sin(t*2.3)+Math.abs(nod)*.65+bounce
      actor.rotation.x=.12+(!reduced.matches&&hover?.045:0)
      actor.scale.y=1+.013*Math.sin(t*2.3)
      head.rotation.y+=((reduced.matches?0:tx*.46+(thinking?-.18:.05*Math.sin(t*1.2))+(playing&&trick===0?jiggle*.35*Math.sin(tick*18):0))-head.rotation.y)*.16
      head.rotation.x+=((reduced.matches?0:ty*.22+(thinking?-.16:0)+nod+(trick===2?jiggle*.23:0))-head.rotation.x)*.16
      head.rotation.z=reduced.matches?0:.12+.045*Math.sin(t*1.1)+(thinking?.14:0)+(trick===0?.32*jiggle:0)
      const cycle=(t+.7)%4.9
      const blink=cycle>4.76?Math.max(.075,1-Math.sin((cycle-4.76)/.14*Math.PI)) : 1
      eyes.forEach((eye,i)=>{eye.scale.y=i===0&&trick===1&&playing?Math.max(.075,1-jiggle*1.42):blink})
      const stride=running?Math.sin(t*21):0
      feet.forEach((foot,i)=>{const part=i?stride:-stride;foot.position.y=-.99+Math.max(0,part)*.20;foot.position.z=part*.22})
      arms[0].rotation.x=-1.03+stride*.45;arms[0].rotation.z=.14+Math.abs(stride)*.12
      arms[1].rotation.x=-1.03+wave*.81-stride*.45;arms[1].rotation.z=-.14+wave*(2.60+.30*Math.sin(phase*14))
      renderer.render(scene,camera)
      if(reduced.matches)start=0
    }
    frame=requestAnimationFrame(render)
    return ()=>{
      cancelAnimationFrame(frame);host.removeEventListener("pointermove",track);host.removeEventListener("pointerleave",reset);host.removeEventListener("pointerdown",poke);host.removeEventListener("keydown",key)
      renderer.domElement.remove();geo.dispose();mouth.dispose();Object.values(mats).forEach(m=>m.dispose());renderer.dispose();renderer.forceContextLoss()
    }
  },[])
  return <div ref={el} className={"copilotMascot mood-"+mood} role="button" tabIndex={roaming?-1:0} aria-hidden={roaming||undefined} aria-label="Поиграть с персонажем"><span className="copilotFace"><i/><i/><b/></span><span className="mascotTouch" aria-hidden="true"/></div>
}
