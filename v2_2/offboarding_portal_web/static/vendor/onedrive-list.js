/* Adapted from spencerwooo/onedrive-vercel-index, MIT; see licenses/onedrive-MIT.txt. */
window.OneDriveListing={
 getRawExtension(fileName){return fileName.slice(((fileName.lastIndexOf('.')-1)>>>0)+2)},
 getExtension(fileName){return this.getRawExtension(fileName).toLowerCase()},
 selectionState(files,selected){const values=files.map(file=>selected.has(file.key));const hasT=values.some(Boolean),hasF=values.some(value=>!value);return hasT&&hasF?1:!hasF&&values.length?2:0},
 pathUrl(path){return '/#folder='+path.map(part=>encodeURIComponent(part)).join('/')}
};
