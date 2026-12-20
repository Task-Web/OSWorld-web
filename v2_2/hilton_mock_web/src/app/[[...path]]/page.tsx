import HotelApp from '@/components/HotelApp';
import { PAGES } from '@/lib/hotel';
import { notFound } from 'next/navigation';
export default async function Page({params}:{params:Promise<{path?:string[]}>}){const {path}=await params;const page=path?.join('/')||'home';if(!PAGES.includes(page))notFound();return <HotelApp page={page}/>;}
