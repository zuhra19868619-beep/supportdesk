import {useEffect,useRef,useState} from "react"
import {post} from "./api"

const digitsOf=value=>String(value).replace(/[^0-9]/g,"")
const clock=seconds=>Math.floor(seconds/60)+":"+String(seconds%60).padStart(2,"0")

export default function EmailChallenge({initial,onSuccess,onBack}){
  const [token,setToken]=useState(initial.attempt),[digits,write]=useState(Array(6).fill(""))
  const [busy,lock]=useState(false),[error,warn]=useState(""),[info,report]=useState("")
  const [sent,mark]=useState(Date.now),[closed,close]=useState(false)
  const [limits,setLimits]=useState({ttl:initial.expires_in,wait:initial.resend_in})
  const [now,tick]=useState(Date.now)
  const refs=useRef([]),tried=useRef(""),backRef=useRef(null),focusAfter=useRef(null)
  useEffect(()=>{
    refs.current[0]?.focus()
    const id=setInterval(()=>tick(Date.now()),250)
    return ()=>clearInterval(id)
  },[])
  const elapsed=Math.max(0,Math.floor((now-sent)/1000))
  const ttl=Math.max(0,limits.ttl-elapsed),wait=Math.max(0,limits.wait-elapsed)
  const code=digits.join("")
  useEffect(()=>{
    // Inputs are disabled while a request runs, so move focus only after they are re-enabled.
    if(busy||!focusAfter.current)return
    const target=focusAfter.current==="back"?backRef.current:refs.current[0]
    focusAfter.current=null
    target?.focus()
  },[busy,closed])
  useEffect(()=>{
    // Submit once a complete code is typed or pasted; a rejected code is not resent automatically.
    if(code.length===6&&code!==tried.current&&!busy&&!closed&&ttl>0)send()
  },[code]) // eslint-disable-line react-hooks/exhaustive-deps
  function place(at,raw){
    const cleaned=digitsOf(raw).slice(0,6)
    if(!cleaned){write(old=>old.map((n,i)=>i===at?"":n));return}
    const start=cleaned.length===6?0:at
    write(old=>old.map((n,i)=>i>=start&&i-start<cleaned.length?cleaned[i-start]:n))
    refs.current[Math.min(5,start+cleaned.length)]?.focus()
  }
  async function send(e,resend=false){
    e?.preventDefault()
    if(busy||closed||(resend?wait>0:code.length!==6||ttl<=0))return
    if(!resend)tried.current=code
    lock(true);warn("");report("")
    try{
      if(resend){
        const result=await post("/token/otp/resend/",{attempt:token})
        setToken(result.attempt);const date=Date.now();mark(date);tick(date)
        setLimits({ttl:result.expires_in,wait:result.resend_in});write(Array(6).fill(""));tried.current=""
        report("Новый код отправлен. Предыдущий больше не действует.")
        focusAfter.current="digits"
      }else{
        const pair=await post("/token/otp/verify/",{attempt:token,code})
        onSuccess(pair)
      }
    }catch(err){
      warn(err.message)
      if(err.restart){
        close(true)
        focusAfter.current="back"
      }else if(resend&&err.retryAfter){
        setLimits(old=>({...old,wait:elapsed+err.retryAfter}))
      }else if(!resend&&err.status===400){
        write(Array(6).fill(""));tried.current=""
        focusAfter.current="digits"
      }
    }finally{lock(false)}
  }
  return <div className="otpCard">
    <p className="intro">Шестизначный код отправлен на <strong>{initial.masked_email}</strong>.</p>
    <form onSubmit={send}>
      <div className="otpDigits" role="group" aria-label="Код из шести цифр">
        {digits.map((digit,i)=><input key={i} ref={node=>{refs.current[i]=node}} type="text"
          aria-label={"Цифра "+(i+1)} inputMode="numeric" autoComplete={i===0?"one-time-code":"off"}
          value={digit} maxLength={6} disabled={busy||closed} onFocus={e=>e.currentTarget.select()}
          onChange={e=>place(i,e.target.value)} onPaste={e=>{e.preventDefault();place(i,e.clipboardData.getData("text"))}}
          onKeyDown={e=>{
            if(e.key==="Backspace"&&!digits[i]&&i>0){e.preventDefault();place(i-1,"");refs.current[i-1]?.focus()}
            if(e.key==="ArrowLeft"&&i>0)refs.current[i-1]?.focus()
            if(e.key==="ArrowRight"&&i<5)refs.current[i+1]?.focus()
          }}/>)}
      </div>
      {!closed&&<small className="otpClock">{ttl?"Код действует ещё "+clock(ttl):"Срок действия кода истёк — запросите новый"}</small>}
      {error&&<p role="alert">{error}</p>}
      {info&&<p role="status">{info}</p>}
      {!closed&&<>
        <button className="primary" disabled={busy||code.length!==6||!ttl}>{busy?"Подождите…":"Подтвердить вход"}</button>
        <button className="text" type="button" disabled={busy||wait>0} onClick={e=>send(e,true)}>
          {wait?"Отправить снова через "+clock(wait):"Отправить код повторно"}</button>
      </>}
    </form>
    <button ref={backRef} className={closed?"primary":"text"} disabled={busy} onClick={onBack}>{closed?"Войти заново":"Назад ко входу"}</button>
  </div>
}
