import {useEffect,useRef} from "react"

const clamp=(n,min,max)=>Math.max(min,Math.min(n,Math.max(min,max)))
const mix=(a,b,p)=>a+(b-a)*p
const smooth=p=>p*p*(3-2*p)

export default function useMascotTravel(ref,roaming){
  const spot=useRef(null)
  useEffect(()=>{
    const node=ref.current
    if(!node)return
    const reduced=matchMedia("(prefers-reduced-motion: reduce)")
    let frame=0,last=-Infinity,start=performance.now()
    const origin=spot.current
    const panel=node.parentElement
    function paint(now){
      if(now-last<30){frame=requestAnimationFrame(paint);return}
      last=now
      const box=panel.getBoundingClientRect()
      const w=node.offsetWidth,h=node.offsetHeight
      const anchor={x:box.left+box.width/2,y:box.top+node.offsetTop}
      const {innerWidth:width,innerHeight:height}=window
      const point=(x,y)=>({x:clamp(x,w*.5+4,width-w*.5-4),y:clamp(y,4,height-h-5)})
      if(!roaming){
        const time=reduced.matches?1:clamp((now-start)/620,0,1)
        if(!origin||time===1){
          delete node.dataset.motion
          node.style.transform=""
          spot.current=null
          return
        }
        node.dataset.motion="return"
        const p=smooth(time)
        const at={x:mix(origin.x,anchor.x,p),y:mix(origin.y,anchor.y,p)-Math.sin(p*Math.PI)*38}
        spot.current=at
        node.style.transform="translateX(-50%) translate3d("+(at.x-anchor.x)+"px,"+(at.y-anchor.y)+"px,0)"
        frame=requestAnimationFrame(paint)
        return
      }
      const floor=height-h-8,side=anchor.x<width/2?1:-1
      const exit=point(anchor.x+side*Math.min(118,width*.22),floor)
      const elapsed=now-start
      let at,tilt=0
      if(reduced.matches){
        at=exit
      }else if(elapsed<640){
        const p=clamp(elapsed/640,0,1)
        const from=origin||anchor
        at=point(mix(from.x,exit.x,smooth(p)),mix(from.y,exit.y,p*p)-Math.sin(p*Math.PI)*32)
        tilt=side*10*Math.sin(p*Math.PI)
      }else{
        const trail=[exit,point(width*.18,floor),point(width*.35,height*.43),point(width*.78,height*.33),point(width*.84,floor)]
        const segment=(elapsed-640)/2200
        const i=Math.floor(segment)%trail.length,k=segment%1
        const a=trail[i],b=trail[(i+1)%trail.length]
        const p=smooth(k), step=Math.sin(elapsed/63)
        at=point(mix(a.x,b.x,p),mix(a.y,b.y,p)-Math.abs(step)*10)
        tilt=step*5+(a.x<b.x?9:-9)*Math.sin(k*Math.PI)
      }
      spot.current=at
      node.dataset.motion="roam"
      node.style.transform="translateX(-50%) translate3d("+(at.x-anchor.x)+"px,"+(at.y-anchor.y)+"px,0) rotate("+tilt+"deg)"
      if(!reduced.matches)frame=requestAnimationFrame(paint)
    }
    const restart=()=>{cancelAnimationFrame(frame);start=performance.now();frame=requestAnimationFrame(paint)}
    frame=requestAnimationFrame(paint)
    if(reduced.matches)window.addEventListener("resize",restart)
    return ()=>{cancelAnimationFrame(frame);window.removeEventListener("resize",restart)}
  },[ref,roaming])
}
