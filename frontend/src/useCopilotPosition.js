import {useLayoutEffect,useRef} from "react"

const key="supportdesk-copilot-position"
const clamp=(v,min,max)=>Math.min(Math.max(v,min),Math.max(min,max))

export default function useCopilotPosition(open){
  const dock=useRef(null), gesture=useRef(null), position=useRef(null)
  function place(x,y,save=false){
    const node=dock.current
    if(!node)return
    const {width,height}=node.getBoundingClientRect()
    const top=node.querySelector(".assistantChat")?(window.innerHeight<571?69:129):10
    const next={x:clamp(x,10,window.innerWidth-width-10),y:clamp(y,top,window.innerHeight-height-10)}
    node.style.left=next.x+"px";node.style.top=next.y+"px"
    node.style.right="auto";node.style.bottom="auto"
    position.current=next
    if(save)try{localStorage.setItem(key,JSON.stringify(next))}catch{/* optional preference */}
  }
  useLayoutEffect(()=>{
    if(!open||!dock.current)return
    try{
      const saved=JSON.parse(localStorage.getItem(key)||"null")
      if(saved&&Number.isFinite(saved.x)&&Number.isFinite(saved.y))place(saved.x,saved.y)
    }catch{/* invalid preference */}
    const resize=()=>{if(position.current)place(position.current.x,position.current.y)}
    window.addEventListener("resize",resize)
    const observer=new ResizeObserver(resize)
    if(dock.current)observer.observe(dock.current)
    return ()=>{window.removeEventListener("resize",resize);observer.disconnect();gesture.current=null;position.current=null}
  },[open])
  function onPointerDown(e){
    if(e.button!==0||e.target.closest("button"))return
    const {left,top}=dock.current.getBoundingClientRect()
    e.currentTarget.setPointerCapture(e.pointerId)
    gesture.current={id:e.pointerId,x:e.clientX-left,y:e.clientY-top}
  }
  function onPointerMove(e){
    const g=gesture.current
    if(g?.id===e.pointerId)place(e.clientX-g.x,e.clientY-g.y)
  }
  function onLostPointerCapture(){
    if(gesture.current&&position.current)place(position.current.x,position.current.y,true)
    gesture.current=null
  }
  function onKeyDown(e){
    if(e.target!==e.currentTarget)return
    const dir={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key]
    if(!dir)return
    e.preventDefault()
    const {left,top}=dock.current.getBoundingClientRect()
    const stride=e.shiftKey?40:15
    place(left+dir[0]*stride,top+dir[1]*stride,true)
  }
  return {dock,grip:{onPointerDown,onPointerMove,onLostPointerCapture,onKeyDown}}
}
