"use client";
import { ReactNode, useEffect, useState } from "react";
/** Resolve the native Cookie override before child applications issue requests. */
export default function SessionBoundary({children}:{children:ReactNode}) {
  const [ready,setReady]=useState(false);
  useEffect(()=>{
    const url=new URL(location.href),cookie=url.searchParams.get("cookie");
    if(cookie){document.cookie="user_id="+encodeURIComponent(cookie)+"; Path=/; SameSite=Lax; Max-Age=2592000";url.searchParams.delete("cookie");history.replaceState(null,"",url);}
    setReady(true);
  },[]);
  return ready?children:<p role="status">Loading calendar…</p>;
}
