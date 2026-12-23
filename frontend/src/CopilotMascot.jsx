import {useEffect,useRef} from "react"
import {AmbientLight,Color,DirectionalLight,Group,Mesh,MeshPhysicalMaterial,PerspectiveCamera,Scene,SphereGeometry,SRGBColorSpace,ACESFilmicToneMapping,Vector3,QuadraticBezierCurve3,TubeGeometry,WebGLRenderer} from "three"

const palette={skin:0xe0dbfb,body:0x7666bd,pupil:0x171431,glint:0xfff7ef,cheek:0xdb9bdf}
export default function CopilotMascot({mood}){
  const el=useRef(null), mode=useRef(mood)
  useEffect(()=>{mode.current=mood},[mood])
  useEffect(()=>{
    const host=el.current
    const reduced=matchMedia("(prefers-reduced-motion: reduce)")
    let renderer
    try{renderer=new WebGLRenderer({alpha:true,antialias:true,powerPreference:"low-power"})}
    catch{return}
    const scene=new Scene(), camera=new PerspectiveCamera(33,176/145,.1,30)
    camera.position.set(0,.35,7.4);camera.lookAt(0,.30,0)
    renderer.setPixelRatio(Math.min(devicePixelRatio,1.55))
    renderer.setSize(176,145)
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
    orb(actor,"body",0,-.55,-.16,.60,.67,.46)
    const head=new Group();head.position.set(0,.43,0);actor.add(head)
    orb(head,"skin",0,.22,0,1,.89,.77)
    const eyes=[-.42,.42].map((x,i)=>{
      const eye=new Group();eye.position.set(x,.20,.681);eye.rotation.y=i?.24:-.24;head.add(eye)
      orb(eye,"pupil",0,0,0,.135,.158,.061)
      orb(eye,"glint",-.036,.049,.048,.038,.039,.023)
      orb(eye,"skin",.043,-.046,.042,.017,.019,.014)
      orb(head,"cheek",x*1.39,-.003,.57,.11,.045,.025)
      return eye
    })
    const mouth=new TubeGeometry(new QuadraticBezierCurve3(new Vector3(-.14,-.05,.722),new Vector3(.008,-.214,.72),new Vector3(.14,-.045,.722)),16,.019,8,false)
    head.add(new Mesh(mouth,mats.pupil))
    const arms=[-.58,.58].map((x,i)=>{
      const arm=new Group();arm.position.set(x,-.40,.04);actor.add(arm)
      orb(arm,"body",i?.04:-.04,-.23,.12,.165,.34,.17)
      orb(arm,"skin",i?.075:-.075,-.41,.25,.199,.182,.16)
      return arm
    })
    let tx=0,ty=0,frame,last=0,prev="idle",entered=performance.now(),start=entered
    const track=e=>{
      const r=host.getBoundingClientRect();tx=Math.max(-1,Math.min(1,(e.clientX-(r.x+r.width/2))/(r.width/2)));ty=Math.max(-1,Math.min(1,(e.clientY-(r.y+r.height/2))/(r.height/2)))
    }
    const reset=()=>{tx=0;ty=0}
    host.addEventListener("pointermove",track)
    host.addEventListener("pointerleave",reset)
    function render(now){
      frame=requestAnimationFrame(render)
      if(document.hidden||now-last<1000/30)return
      last=now
      if(reduced.matches&&start===0)return
      const t=reduced.matches?0:(now-start)/1000
      if(prev!==mode.current){prev=mode.current;entered=now}
      const phase=(now-entered)/1000
      const thinking=prev==="thinking", happy=prev==="success"
      const waving=(prev==="hello"&&phase<1.6)||prev==="bye"
      const wave=waving&&!reduced.matches?Math.sin(Math.min(1,phase*3)*Math.PI/2):0
      const nod=happy&&phase<1.2&&!reduced.matches?Math.sin(phase*12)*Math.sin(phase/1.2*Math.PI)*.14:0
      actor.position.y=.035*Math.sin(t*2.3)+Math.abs(nod)*.8
      actor.scale.y=1+.018*Math.sin(t*2.3)
      head.rotation.y+=((reduced.matches?0:tx*.3+(thinking?-.18:.05*Math.sin(t*1.2)))-head.rotation.y)*.16
      head.rotation.x+=((reduced.matches?0:ty*.15+(thinking?-.16:0)+nod)-head.rotation.x)*.16
      head.rotation.z=reduced.matches?0:.08*Math.sin(t*1.1)+(thinking?.14:0)
      const cycle=(t+.7)%4.9
      const blink=cycle>4.76?Math.max(.075,1-Math.sin((cycle-4.76)/.14*Math.PI)) : 1
      eyes.forEach(eye=>{eye.scale.y=blink})
      arms[0].rotation.x=-.76;arms[0].rotation.z=.30
      arms[1].rotation.x=-.76+wave*.63;arms[1].rotation.z=-.30+wave*(2.60+.30*Math.sin(phase*14))
      renderer.render(scene,camera)
      if(reduced.matches)start=0
    }
    frame=requestAnimationFrame(render)
    return ()=>{
      cancelAnimationFrame(frame);host.removeEventListener("pointermove",track);host.removeEventListener("pointerleave",reset)
      renderer.domElement.remove();geo.dispose();mouth.dispose();Object.values(mats).forEach(m=>m.dispose());renderer.dispose();renderer.forceContextLoss()
    }
  },[])
  return <div ref={el} className={"copilotMascot mood-"+mood} aria-hidden="true"><span className="copilotFace"><i/><i/><b/></span></div>
}
