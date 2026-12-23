import {useId} from "react"

const outline="M5 61 C7 22 24 4 64 4 C111 3 142 19 188 19 C234 19 262 5 312 4 C349 3 369 23 371 62 C376 122 367 172 369 223 C371 276 376 353 369 401 C364 440 347 460 305 461 C264 462 226 449 188 449 C147 449 106 463 65 461 C23 460 10 440 6 401 C1 351 8 277 7 224 C5 174 1 119 5 61 Z"

export default function CopilotShell(){
  const uid="copilot-"+useId().replace(/[^a-zA-Z0-9_-]/g,"")
  const bg=uid+"bg",rim=uid+"rim",glow=uid+"halo"
  return <svg className="copilotShell" viewBox="0 0 376 466" preserveAspectRatio="none" aria-hidden="true">
    <defs>
      <linearGradient id={bg} x1="0" y1="0" x2=".92" y2="1">
        <stop stopColor="#30284d"/><stop offset=".50" stopColor="#171c36"/><stop offset="1" stopColor="#292044"/>
      </linearGradient>
      <radialGradient id={glow} cx=".52" cy="-.01" r=".70">
        <stop stopColor="#ad83f6" stopOpacity=".28"/><stop offset="1" stopColor="#392660" stopOpacity="0"/>
      </radialGradient>
      <linearGradient id={rim} x1=".30" y1="0" x2=".69" y2="1">
        <stop stopColor="#e8c9ff"/><stop offset=".48" stopColor="#7865b6"/><stop offset="1" stopColor="#c481ff"/>
      </linearGradient>
    </defs>
    <path d={outline} fill={"url(#"+bg+") #1b2140"}/>
    <path d={outline} fill={"url(#"+glow+")"} stroke={"url(#"+rim+")"} strokeWidth="1.5" vectorEffect="non-scaling-stroke"/>
  </svg>
}
