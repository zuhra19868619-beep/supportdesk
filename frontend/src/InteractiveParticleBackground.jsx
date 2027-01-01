import {useEffect,useRef} from 'react'

const COLORS=['#BCA5FF','#BCA5FF','#BCA5FF','#4D8BED']
const LAYERS=[{z:.35,speed:.35,alpha:.45},{z:.65,speed:.65,alpha:.7},{z:1,speed:1,alpha:1}]
const RADIUS=170, MIN_DIST=26, WAVE_RADIUS=260

function rgba(c,a){const n=parseInt(c.slice(1),16);return 'rgba('+(n>>16)+','+((n>>8)&255)+','+(n&255)+','+a+')'}

export default function InteractiveParticleBackground() {
  const wrap=useRef(null), canvas=useRef(null)

  useEffect(()=>{
    const box=wrap.current, cv=canvas.current, ctx=cv.getContext('2d')
    if(!ctx)return
    const reduce=matchMedia('(prefers-reduced-motion: reduce)')
    const coarse=matchMedia('(pointer: coarse)')
    let w=0,h=0,parts=[],active=0,raf=0,last=0,running=false
    let frames=0,acc=0,lowStreak=0,statT=0,statN=0,pull=0,center=0,calm=0
    const pointer={x:-1e4,y:-1e4,on:false}

    function make(){
      const small=coarse.matches||w<700
      const n=Math.round((small?56:150)*Math.min(1.25,Math.max(small?1:.7,w*h/(1280*800))))
      parts=Array.from({length:Math.min(small?60:180,n)},()=>{
        const L=LAYERS[Math.random()*3|0], a=Math.random()*6.283, v=(.05+Math.random()*.1)*L.speed
        const color=COLORS[Math.random()*COLORS.length|0]
        return {hx:Math.random()*w,hy:Math.random()*h,ox:0,oy:0,vx:0,vy:0,dx:Math.cos(a)*v,dy:Math.sin(a)*v,lit:0,
          r:.7+Math.random()*1.3*L.z,z:L.z,base:L.alpha*(.55+Math.random()*.45),ph:Math.random()*6.283,tw:.4+Math.random()*.8,
          fill:[.25,.5,.75,1].map(k=>rgba(color,k))}
      })
      active=parts.length
    }
    function size(){
      const r=box.getBoundingClientRect(), dpr=Math.min(2,devicePixelRatio||1)
      w=Math.max(1,r.width);h=Math.max(1,r.height)
      cv.width=Math.round(w*dpr);cv.height=Math.round(h*dpr)
      ctx.setTransform(dpr,0,0,dpr,0,0)
      make()
      if(!running)draw(0,true)
    }

    function step(dt){
      const k=Math.min(dt,50)/16.667, damp=Math.pow(.93,k)
      calm=Math.max(0,calm-dt)
      pull+=((pointer.on&&!calm?1:0)-pull)*Math.min(1,.12*k)
      for(let i=0;i<active;i++){
        const p=parts[i]
        p.hx+=p.dx*k;p.hy+=p.dy*k
        if(p.hx<-10)p.hx=w+10;else if(p.hx>w+10)p.hx=-10
        if(p.hy<-10)p.hy=h+10;else if(p.hy>h+10)p.hy=-10
        let ax=-p.ox*.0022, ay=-p.oy*.0022          // weak spring: return to the drifting home point
        if(pull>.01){
          const x=p.hx+p.ox-pointer.x, y=p.hy+p.oy-pointer.y, d2=x*x+y*y
          if(d2<RADIUS*RADIUS&&d2>.01){
            const d=Math.sqrt(d2), f=1-d/RADIUS
            const s=(f*.22*p.z+.05*f*f)*pull
            const near=d<MIN_DIST?-1:1   // too close: push out, keeps a minimum distance
            ax+=(-x/d)*s*near+(-y/d)*f*.05*pull*p.z   // attraction plus a weak orbit
            ay+=(-y/d)*s*near+(x/d)*f*.05*pull*p.z
            if(f>p.lit)p.lit=f
          }
        }
        if(center>0){ax+=(w/2-p.hx-p.ox)*.00035*center;ay+=(h/2-p.hy-p.oy)*.00035*center}
        p.vx=(p.vx+ax*k)*damp;p.vy=(p.vy+ay*k)*damp
        p.ox+=p.vx*k;p.oy+=p.vy*k
        p.lit*=.92
      }
      if(center>0)center=Math.max(0,center-dt/520)
    }

    function draw(t,still){
      ctx.clearRect(0,0,w,h)
      if(pull>.02&&!still){
        const g=ctx.createRadialGradient(pointer.x,pointer.y,0,pointer.x,pointer.y,RADIUS*.9)
        g.addColorStop(0,'rgba(121,96,237,'+(.2*pull).toFixed(3)+')');g.addColorStop(1,'rgba(121,96,237,0)')
        ctx.fillStyle=g;ctx.fillRect(pointer.x-RADIUS,pointer.y-RADIUS,RADIUS*2,RADIUS*2)
      }
      for(let i=0;i<active;i++){
        const p=parts[i]
        const tw=still?1:.78+.22*Math.sin(t*.001*p.tw+p.ph)
        const a=Math.min(1,p.base*tw+p.lit*.9)
        ctx.fillStyle=p.fill[a>.85?3:a>.55?2:a>.3?1:0]
        const X=p.hx+p.ox,Y=p.hy+p.oy
        if(p.lit>.25){ctx.globalAlpha=p.lit*.22;ctx.beginPath();ctx.arc(X,Y,p.r*5,0,6.283);ctx.fill();ctx.globalAlpha=1}   // soft halo of the light cloud
        ctx.beginPath();ctx.arc(X,Y,p.r*(1+p.lit*.9),0,6.283);ctx.fill()
      }
    }

    function frame(t){
      raf=requestAnimationFrame(frame)
      const dt=last?t-last:16.7;last=t
      step(dt);draw(t)
      acc+=dt;frames++;statN++;statT+=dt       // adaptive quality from the real frame time; no React state per frame
      if(frames>=45){
        if(acc/frames>22){if(++lowStreak>=2&&active>Math.max(24,parts.length*.3)){active=Math.floor(active*.8);lowStreak=0}}else lowStreak=0
        acc=0;frames=0
      }
      if(statT>=1000){
        cv.dataset.fps=String(Math.round(statN*1000/statT));cv.dataset.count=String(active)
        cv.dataset.frameMs=(statT/statN).toFixed(1);statT=0;statN=0
      }
    }
    function start(){if(running||reduce.matches||document.hidden)return;running=true;last=0;raf=requestAnimationFrame(frame)}
    function stop(){running=false;cancelAnimationFrame(raf)}

    function move(e){
      if(reduce.matches)return
      const r=box.getBoundingClientRect()
      pointer.x=e.clientX-r.left;pointer.y=e.clientY-r.top;pointer.on=e.pointerType!=='touch'
    }
    function leave(){pointer.on=false}
    function down(e){
      if(reduce.matches)return
      move(e)
      if(e.target.closest&&e.target.closest('input,button,a,label,select,textarea,[role=button],.auth'))return
      const x=pointer.x,y=pointer.y
      for(let i=0;i<active;i++){
        const p=parts[i],dx=p.hx+p.ox-x,dy=p.hy+p.oy-y,d=Math.hypot(dx,dy)
        if(d<WAVE_RADIUS&&d>.1){const f=(1-d/WAVE_RADIUS)*9*p.z;p.vx+=dx/d*f;p.vy+=dy/d*f}
      }
      calm=600   // let the wave spread before the cursor attracts again
    }
    function up(e){if(e.pointerType==='touch')pointer.on=false}
    const host=box.parentElement
    const focusIn=()=>{box.dataset.focus='1'}, focusOut=()=>{box.dataset.focus='0'}
    const success=()=>{center=1}
    const vis=()=>{if(document.hidden)stop();else start()}
    const motion=()=>{if(reduce.matches){stop();pointer.on=false;pull=0;draw(0,true)}else start()}

    const ro=new ResizeObserver(size);ro.observe(box)
    addEventListener('pointermove',move,{passive:true})
    addEventListener('pointerdown',down,{passive:true})
    addEventListener('pointerup',up,{passive:true})
    addEventListener('pointercancel',leave,{passive:true})
    document.documentElement.addEventListener('pointerleave',leave)
    addEventListener('blur',leave)
    addEventListener('auth-success',success)
    document.addEventListener('visibilitychange',vis)
    host.addEventListener('focusin',focusIn);host.addEventListener('focusout',focusOut)
    reduce.addEventListener('change',motion)
    size();motion()
    return ()=>{
      stop();ro.disconnect()
      removeEventListener('pointermove',move);removeEventListener('pointerdown',down);removeEventListener('pointerup',up)
      removeEventListener('pointercancel',leave);document.documentElement.removeEventListener('pointerleave',leave)
      removeEventListener('blur',leave);removeEventListener('auth-success',success)
      document.removeEventListener('visibilitychange',vis)
      host.removeEventListener('focusin',focusIn);host.removeEventListener('focusout',focusOut)
      reduce.removeEventListener('change',motion)
    }
  },[])

  return <div className="ipb" ref={wrap} data-focus="0" aria-hidden="true"><i className="ipbGlow"/><canvas ref={canvas}/></div>
}
