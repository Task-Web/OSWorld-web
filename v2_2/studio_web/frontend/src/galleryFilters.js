import {galleryCaptureDateKey} from './galleryDate.js';
export function matchesGalleryPhoto(photo,{query='',orientation='all',capture='',camera='all',colorSpace='all',starredOnly=false,library=false}={}){
 const hay=[photo.filename,photo.original_filename,photo.title,photo.camera,photo.capture_date,photo.date_taken,photo.id].join(' ').toLowerCase();
 if(query&&!hay.includes(query.toLowerCase()))return false;
 if(!library)return true;
 const space=photo.color_space||'Unspecified',model=photo.camera||'Unknown';
 return (orientation==='all'||(orientation==='landscape'?Number(photo.width)>=Number(photo.height):Number(photo.height)>Number(photo.width)))&&(!capture||galleryCaptureDateKey(photo.capture_date||photo.date_taken||photo.captured_at||'')===capture)&&(camera==='all'||model===camera)&&(colorSpace==='all'||space===colorSpace)&&(!starredOnly||Boolean(photo.starred));
}
