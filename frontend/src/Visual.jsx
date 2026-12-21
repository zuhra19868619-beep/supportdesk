const shapes = {
  menu:'M3 6h18M3 12h18M3 18h18',
  plus:'M12 5v14M5 12h14',
  close:'M6 6l12 12M6 18L18 6',
  night:'M20.9 14A9 9 0 0110 3a9 9 0 1010.9 11Z',
  day:'M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1M17 12a5 5 0 11-10 0 5 5 0 1110 0',
  agent:'M3 14v-2a9 9 0 0118 0v5a4 4 0 01-4 4h-5M3 11h4v7H5a2 2 0 01-2-2zm18 0h-4v7h2',
  chat:'M21 11a9 8 0 01-9 8 10 10 0 01-4-1l-5 2 1.5-5A8 8 0 013 11a9 8 0 0118 0Z',
  up:'M12 20V4m-7 7 7-7 7 7',
  user:'M16 7a4 4 0 11-8 0 4 4 0 018 0M4 21a8 7 0 0116 0',
  spark:'M10 3Q10 12 2 13q8 0 8 9 1-9 9-9-8-1-9-10M19 2v6m-3-3h6',
  back:'M20 12H4m7 7-7-7 7-7',
  search:'M17 10a7 7 0 11-14 0 7 7 0 0114 0zm-2 5 6 6',
  exit:'M10 4H4v16h6m5-13 5 5-5 5m-6-5h11',
  arrow:'M5 12h14m-6-6 6 6-6 6',
  book:'M3 4q5-1 9 2 4-3 9-2v15q-5-1-9 2-4-3-9-2zM12 6v15',
}
export function Icon({name, size=20}) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={shapes[name]}/></svg>
}

export function Bot({big=false}) {
  return <svg className={big ? 'bot big':'bot'} viewBox="0 0 100 92" aria-hidden="true">
    <path d="M15 44C15 1 85 1 85 44" stroke="#7865ee" strokeWidth="7" fill="none"/>
    <rect x="13" y="22" width="74" height="59" rx="26" fill="#9183ff"/>
    <rect x="14" y="19" width="72" height="58" rx="26" fill="#c4bdff"/>
    <rect x="21" y="29" width="58" height="38" rx="17" fill="#24204a"/>
    <g fill="#8bf8da"><rect x="34" y="40" width="6" height="13" rx="3"/><rect x="60" y="40" width="6" height="13" rx="3"/></g>
    <path d="M45 53q5 6 10 0" stroke="#8bf8da" strokeWidth="3" fill="none" strokeLinecap="round"/>
    <path d="M87 54q0 25-26 25" stroke="#6351d2" strokeWidth="5" fill="none"/>
    <g fill="#7664ec"><rect x="4" y="36" width="13" height="26" rx="6"/><rect x="83" y="36" width="13" height="26" rx="6"/><rect x="51" y="74" width="17" height="10" rx="5"/></g>
  </svg>
}
