'use strict';
(function(){
const SVG_NS='http://www.w3.org/2000/svg';
const MAP_W=1000,MAP_H=840,MAP_MAX_X=1060;
const BOUNDS={minLon:150.970,maxLon:151.295,maxLat:-33.755,minLat:-33.955};
const DEFAULT_VIEW={x:10,y:12,w:980,h:823.2};
const MIN_VIEW_W=190,MAX_VIEW_W=MAP_W;

function project(lat,lon){
  const x=((lon-BOUNDS.minLon)/(BOUNDS.maxLon-BOUNDS.minLon))*MAP_W;
  const y=((BOUNDS.maxLat-lat)/(BOUNDS.maxLat-BOUNDS.minLat))*MAP_H;
  return [Math.round(x*10)/10,Math.round(y*10)/10];
}
function polyPath(coords,closed=true){
  if(!coords.length)return '';
  const pts=coords.map(([lat,lon])=>project(lat,lon));
  return 'M'+pts.map(p=>p[0]+','+p[1]).join('L')+(closed?'Z':'');
}
function smoothClosedPath(coords){
  if(coords.length<3)return polyPath(coords,true);
  const pts=coords.map(([lat,lon])=>project(lat,lon));
  const n=pts.length;
  const mid=(a,b)=>[Math.round(((a[0]+b[0])/2)*10)/10,Math.round(((a[1]+b[1])/2)*10)/10];
  const start=mid(pts[n-1],pts[0]);
  let d=`M${start[0]},${start[1]}`;
  for(let i=0;i<n;i++){
    const curr=pts[i],next=pts[(i+1)%n];
    const m=mid(curr,next);
    d+=`Q${curr[0]},${curr[1]} ${m[0]},${m[1]}`;
  }
  return d+'Z';
}
function smoothPath(xyPoints){
  if(xyPoints.length<2)return '';
  if(xyPoints.length===2)return `M${xyPoints[0][0]},${xyPoints[0][1]}L${xyPoints[1][0]},${xyPoints[1][1]}`;
  let d=`M${xyPoints[0][0]},${xyPoints[0][1]}`;
  for(let i=1;i<xyPoints.length-1;i++){
    const [x0,y0]=xyPoints[i-1],[x1,y1]=xyPoints[i],[x2,y2]=xyPoints[i+1];
    const ax=Math.round((x1+(x0-x1)*0.18)*10)/10,ay=Math.round((y1+(y0-y1)*0.18)*10)/10;
    const bx=Math.round((x1+(x2-x1)*0.18)*10)/10,by=Math.round((y1+(y2-y1)*0.18)*10)/10;
    d+=`L${ax},${ay}Q${x1},${y1} ${bx},${by}`;
  }
  const last=xyPoints[xyPoints.length-1];
  return d+`L${last[0]},${last[1]}`;
}
function esc(v){return String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function el(tag,attrs,text){
  const node=document.createElementNS(SVG_NS,tag);
  if(attrs)for(const [k,v] of Object.entries(attrs))if(v!==undefined&&v!==null)node.setAttribute(k,String(v));
  if(text!==undefined)node.textContent=text;
  return node;
}

/* Official NSW Transport palette (served corridors only: T1, T2, T3, T9, M1, Bus, Walk) */
const LINE_META={
  T1:{color:'#f99d1c',label:'T1 North Shore & Western',short:'T1',badge:'T'},
  T2:{color:'#0098cd',label:'T2 Inner West & Leppington',short:'T2',badge:'T'},
  T3:{color:'#f37021',label:'T3 Liverpool & Inner West',short:'T3',badge:'T'},
  T9:{color:'#d11f2f',label:'T9 Northern',short:'T9',badge:'T'},
  M1:{color:'#009b77',label:'M1 Sydney Metro',short:'M1',badge:'M'},
  BUS:{color:'#00b5ef',label:'Bus Corridors',short:'Bus',badge:'B'},
  WALK:{color:'#1e3a52',label:'Walking',short:'Walk',badge:'W'},
};

/* Schematic positions of Sydney rail & metro stations along served corridors */
const STATIONS={
  westmead:{name:'Westmead',lat:-33.8080,lon:150.9873,major:false},
  parramatta:{name:'Parramatta',lat:-33.8174,lon:151.0053,major:true,labelDir:'se'},
  harris_park:{name:'Harris Park',lat:-33.8234,lon:151.0079,major:false},
  granville:{name:'Granville',lat:-33.8325,lon:151.0117,major:false},
  clyde:{name:'Clyde',lat:-33.8358,lon:151.0168,major:false},
  auburn:{name:'Auburn',lat:-33.8492,lon:151.0328,major:false},
  lidcombe:{name:'Lidcombe',lat:-33.8644,lon:151.0457,major:true,labelDir:'sw'},
  flemington:{name:'Flemington',lat:-33.8650,lon:151.0706,major:false},
  homebush:{name:'Homebush',lat:-33.8672,lon:151.0867,major:false},
  strathfield:{name:'Strathfield',lat:-33.8717,lon:151.0942,major:true,interchange:true,labelDir:'sw'},
  north_strathfield:{name:'North Strathfield',lat:-33.8588,lon:151.0879,major:false},
  concord_west:{name:'Concord West',lat:-33.8482,lon:151.0858,major:false},
  rhodes:{name:'Rhodes',lat:-33.8305,lon:151.0868,major:true,labelDir:'e'},
  meadowbank:{name:'Meadowbank',lat:-33.8159,lon:151.0902,major:false},
  west_ryde:{name:'West Ryde',lat:-33.8072,lon:151.0901,major:false},
  eastwood:{name:'Eastwood',lat:-33.7900,lon:151.0823,major:false},
  epping:{name:'Epping',lat:-33.7726,lon:151.0820,major:true,labelDir:'e'},
  burwood:{name:'Burwood',lat:-33.8767,lon:151.1046,major:true,interchange:true,labelDir:'ne'},
  croydon:{name:'Croydon',lat:-33.8832,lon:151.1157,major:false},
  ashfield:{name:'Ashfield',lat:-33.8876,lon:151.1255,major:true,labelDir:'ne'},
  summer_hill:{name:'Summer Hill',lat:-33.8906,lon:151.1389,major:false},
  lewisham:{name:'Lewisham',lat:-33.8919,lon:151.1476,major:false},
  petersham:{name:'Petersham',lat:-33.8935,lon:151.1544,major:false},
  stanmore:{name:'Stanmore',lat:-33.8947,lon:151.1636,major:false},
  newtown:{name:'Newtown',lat:-33.8979,lon:151.1795,major:true,labelDir:'n'},
  macdonaldtown:{name:'Macdonaldtown',lat:-33.8970,lon:151.1869,major:false},
  erskineville:{name:'Erskineville',lat:-33.8998,lon:151.1852,major:false},
  st_peters:{name:'St Peters',lat:-33.9082,lon:151.1809,major:false},
  redfern:{name:'Redfern',lat:-33.8920,lon:151.1977,major:true,interchange:true,labelDir:'se'},
  central:{name:'Central',lat:-33.8833,lon:151.2050,major:true,interchange:true,hub:true,labelDir:'se'},
  museum:{name:'Museum',lat:-33.8763,lon:151.2097,major:false},
  st_james:{name:'St James',lat:-33.8703,lon:151.2110,major:false},
  gadigal:{name:'Gadigal',lat:-33.8748,lon:151.2078,major:false},
  town_hall:{name:'Town Hall',lat:-33.8736,lon:151.2063,major:true,interchange:true,labelDir:'w'},
  martin_place:{name:'Martin Place',lat:-33.8678,lon:151.2110,major:true,labelDir:'e'},
  wynyard:{name:'Wynyard',lat:-33.8659,lon:151.2055,major:true,labelDir:'nw'},
  barangaroo:{name:'Barangaroo',lat:-33.8606,lon:151.2019,major:false},
  circular_quay:{name:'Circular Quay',lat:-33.8614,lon:151.2108,major:true,labelDir:'ne'},
  milsons_point:{name:'Milsons Point',lat:-33.8460,lon:151.2116,major:false},
  north_sydney:{name:'North Sydney',lat:-33.8410,lon:151.2072,major:true,labelDir:'e'},
  victoria_cross:{name:'Victoria Cross',lat:-33.8384,lon:151.2075,major:false},
  waverton:{name:'Waverton',lat:-33.8375,lon:151.1973,major:false},
  crows_nest:{name:'Crows Nest',lat:-33.8270,lon:151.2015,major:false},
  st_leonards:{name:'St Leonards',lat:-33.8226,lon:151.1941,major:true,labelDir:'w'},
  artarmon:{name:'Artarmon',lat:-33.8088,lon:151.1846,major:false},
  chatswood:{name:'Chatswood',lat:-33.7969,lon:151.1806,major:true,interchange:true,labelDir:'w'},
  macquarie_park:{name:'Macquarie Park',lat:-33.7810,lon:151.1251,major:false},
  waterloo:{name:'Waterloo',lat:-33.9001,lon:151.2063,major:false},
  sydenham:{name:'Sydenham',lat:-33.9147,lon:151.1661,major:true,interchange:true,labelDir:'se'},
  marrickville:{name:'Marrickville',lat:-33.9145,lon:151.1516,major:true,labelDir:'s'},
  dulwich_hill:{name:'Dulwich Hill',lat:-33.9116,lon:151.1407,major:false},
  hurlstone_park:{name:'Hurlstone Park',lat:-33.9102,lon:151.1322,major:false},
  canterbury:{name:'Canterbury',lat:-33.9122,lon:151.1183,major:false},
  campsie:{name:'Campsie',lat:-33.9108,lon:151.1030,major:true,labelDir:'ne'},
  belmore:{name:'Belmore',lat:-33.9175,lon:151.0888,major:false},
  lakemba:{name:'Lakemba',lat:-33.9201,lon:151.0757,major:false},
  bankstown:{name:'Bankstown',lat:-33.9182,lon:151.0344,major:true,labelDir:'n'},
};

/* Served rail & metro corridors only */
const RAIL_CORRIDORS=[
  {id:'T1',offset:-2.4,stops:['westmead','parramatta','granville','clyde','auburn','lidcombe','strathfield','redfern','central','town_hall','wynyard','milsons_point','north_sydney','waverton','st_leonards','artarmon','chatswood']},
  {id:'T2',offset:0,stops:['parramatta','granville','lidcombe','flemington','homebush','strathfield','burwood','croydon','ashfield','summer_hill','lewisham','petersham','stanmore','newtown','macdonaldtown','redfern','central','town_hall','wynyard','circular_quay','st_james','museum','central']},
  {id:'T3',offset:2.4,stops:['bankstown','lakemba','belmore','campsie','canterbury','hurlstone_park','dulwich_hill','marrickville','sydenham','st_peters','erskineville','redfern','central']},
  {id:'T9',offset:-2.4,stops:['epping','eastwood','west_ryde','meadowbank','rhodes','concord_west','north_strathfield','strathfield','burwood','redfern','central']},
  {id:'M1',offset:0,metro:true,stops:['epping','macquarie_park','chatswood','crows_nest','victoria_cross','barangaroo','martin_place','gadigal','central','waterloo','sydenham','marrickville','campsie','bankstown']},
];

/* Schematic Inner West bus reference corridors (e.g. Parramatta Rd 461N / 461X) */
const BUS_CORRIDORS=[
  [[-33.8767,151.1046],[-33.8722,151.105],[-33.8808,151.124],[-33.8878,151.148],[-33.8886,151.168],[-33.8855,151.187],[-33.8833,151.2050],[-33.8736,151.2063]],
  [[-33.854,151.103],[-33.871,151.104],[-33.8767,151.1046],[-33.893,151.101],[-33.9108,151.1030]],
];

/* Schematic Sydney Harbour, Parramatta River, Iron Cove, Darling Harbour, Lane Cove & Middle Harbour water context */
const SYDNEY_HARBOUR_WATER=[
  [-33.836,151.280],
  [-33.846,151.274],[-33.855,151.270],[-33.862,151.263],[-33.872,151.265],[-33.873,151.258],
  [-33.864,151.250],[-33.874,151.243],[-33.867,151.235],[-33.875,151.230],[-33.865,151.224],
  [-33.870,151.220],[-33.859,151.221],[-33.865,151.216],[-33.857,151.215],
  [-33.862,151.211],[-33.856,151.209],[-33.857,151.203],[-33.864,151.201],
  [-33.875,151.201],[-33.875,151.197],[-33.865,151.195],
  [-33.877,151.191],[-33.876,151.185],[-33.870,151.182],[-33.875,151.175],[-33.867,151.174],
  [-33.864,151.185],[-33.858,151.194],[-33.853,151.186],[-33.850,151.176],
  [-33.856,151.169],[-33.866,151.162],[-33.872,151.157],[-33.874,151.149],[-33.865,151.144],
  [-33.857,151.149],[-33.849,151.160],
  [-33.847,151.148],[-33.856,151.139],[-33.848,151.134],[-33.859,151.126],[-33.863,151.116],
  [-33.852,151.114],[-33.843,151.118],[-33.842,151.108],[-33.834,151.095],
  [-33.836,151.089],[-33.847,151.083],[-33.845,151.076],[-33.830,151.079],
  [-33.826,151.067],[-33.824,151.049],[-33.822,151.031],[-33.816,151.014],[-33.813,150.998],[-33.811,150.960],
  [-33.806,150.960],[-33.809,151.000],[-33.812,151.017],[-33.818,151.035],[-33.820,151.055],
  [-33.821,151.074],[-33.818,151.088],[-33.827,151.095],[-33.831,151.107],[-33.835,151.123],
  [-33.839,151.140],[-33.842,151.157],
  [-33.835,151.160],[-33.822,151.154],[-33.807,151.145],[-33.790,151.142],[-33.776,151.144],
  [-33.779,151.151],[-33.796,151.152],[-33.814,151.159],[-33.831,151.169],
  [-33.842,151.181],[-33.839,151.189],[-33.847,151.195],[-33.843,151.201],[-33.848,151.205],
  [-33.845,151.209],[-33.850,151.211],[-33.851,151.219],[-33.840,151.221],[-33.849,151.229],
  [-33.839,151.233],[-33.847,151.241],[-33.854,151.247],[-33.841,151.254],[-33.831,151.262],
  [-33.820,151.251],[-33.804,151.245],[-33.795,151.227],[-33.784,151.216],[-33.765,151.210],
  [-33.765,151.225],[-33.785,151.234],[-33.797,151.252],[-33.810,151.264],[-33.821,151.280],
];

const EASTERN_OCEAN=[
  [-33.650,151.500],[-33.650,151.274],[-33.825,151.275],[-33.852,151.277],[-33.875,151.274],
  [-33.892,151.271],[-33.912,151.263],[-33.930,151.258],[-33.955,151.254],[-34.100,151.255],[-34.100,151.500],
];

const BOTANY_BAY=[
  [-34.080,151.140],[-33.953,151.150],[-33.943,151.166],[-33.953,151.177],[-33.963,151.181],
  [-33.954,151.186],[-33.942,151.189],[-33.949,151.205],[-33.962,151.218],[-34.080,151.228],
];

const COOKS_RIVER=[
  [-33.896,151.068],[-33.902,151.084],[-33.907,151.098],[-33.912,151.114],
  [-33.916,151.129],[-33.921,151.144],[-33.928,151.156],[-33.937,151.167],[-33.946,151.175],
];

const HARBOUR_ISLANDS=[
  [[-33.8458,151.1696],[-33.8458,151.1738],[-33.8482,151.1736],[-33.8482,151.1695]],
  [[-33.8512,151.1952],[-33.8514,151.1984],[-33.8535,151.1980],[-33.8530,151.1948]],
];

const PARKS=[
  {name:'Royal Botanic Garden',label:false,coords:[[-33.860,151.213],[-33.860,151.221],[-33.871,151.220],[-33.870,151.213]]},
  {name:'Hyde Park',label:false,coords:[[-33.870,151.210],[-33.870,151.213],[-33.878,151.213],[-33.878,151.210]]},
  {name:'Centennial Park',label:true,coords:[[-33.891,151.224],[-33.891,151.242],[-33.905,151.242],[-33.905,151.222]]},
  {name:'Moore Park',label:false,coords:[[-33.889,151.216],[-33.889,151.224],[-33.903,151.223],[-33.902,151.216]]},
  {name:'Sydney Park',label:true,labelAt:[-33.916,151.186],coords:[[-33.907,151.181],[-33.907,151.189],[-33.914,151.188],[-33.914,151.181]]},
  {name:'Bicentennial Park',label:true,labelAt:[-33.845,151.073],coords:[[-33.838,151.069],[-33.838,151.081],[-33.851,151.082],[-33.851,151.071]]},
  {name:'Parramatta Park',label:true,labelAt:[-33.802,150.988],anchor:'start',coords:[[-33.806,150.992],[-33.806,151.001],[-33.816,151.001],[-33.816,150.993]]},
  {name:'Lane Cove Nat. Park',label:true,labelAt:[-33.794,151.131],coords:[[-33.774,151.132],[-33.774,151.148],[-33.798,151.145],[-33.795,151.130]]},
];

/* Subtle context roads for schematic orientation */
const ARTERIALS=[
  [[-33.822,151.005],[-33.837,151.024],[-33.856,151.052],[-33.866,151.084],[-33.871,151.105],[-33.880,151.128],[-33.887,151.152],[-33.886,151.178],[-33.884,151.202]],
  [[-33.812,151.062],[-33.818,151.096],[-33.834,151.128],[-33.852,151.153],[-33.863,151.169],[-33.869,151.184],[-33.871,151.202]],
  [[-33.776,151.168],[-33.797,151.181],[-33.822,151.195],[-33.839,151.207],[-33.852,151.211]],
  [[-33.924,151.034],[-33.917,151.076],[-33.911,151.104],[-33.906,151.132],[-33.896,151.156]],
];

const SUBURB_LABELS=[
  {text:'SYDNEY CBD',lat:-33.873,lon:151.236,cls:'lbl-city'},
  {text:'Balmain',lat:-33.857,lon:151.180,cls:'lbl-suburb'},
  {text:'Drummoyne',lat:-33.854,lon:151.154,cls:'lbl-suburb'},
  {text:'Leichhardt',lat:-33.881,lon:151.161,cls:'lbl-suburb'},
  {text:'Glebe',lat:-33.881,lon:151.186,cls:'lbl-suburb'},
  {text:'Surry Hills',lat:-33.890,lon:151.224,cls:'lbl-suburb'},
  {text:'Concord',lat:-33.856,lon:151.111,cls:'lbl-suburb'},
  {text:'Five Dock',lat:-33.867,lon:151.131,cls:'lbl-suburb'},
  {text:'Enfield',lat:-33.896,lon:151.095,cls:'lbl-suburb'},
  {text:'Olympic Park',lat:-33.852,lon:151.069,cls:'lbl-suburb'},
  {text:'Ryde',lat:-33.814,lon:151.106,cls:'lbl-suburb'},
];

const WATER_LABELS=[
  {text:'Sydney Harbour',lat:-33.852,lon:151.235,cls:'lbl-water-lg'},
  {text:'Parramatta River',lat:-33.829,lon:151.116,cls:'lbl-water'},
  {text:'Iron Cove',lat:-33.863,lon:151.154,cls:'lbl-water-sm'},
  {text:'Lane Cove River',lat:-33.812,lon:151.154,cls:'lbl-water-sm'},
  {text:'Cooks River',lat:-33.927,lon:151.148,cls:'lbl-water-sm'},
  {text:'Botany Bay',lat:-33.948,lon:151.196,cls:'lbl-water'},
  {text:'Tasman Sea',lat:-33.910,lon:151.280,cls:'lbl-water'},
];

function isTransitStationType(type){
  return type==='stop'||type==='station';
}

function normalizeName(name){
  return String(name||'').toLowerCase()
    .replace(/\b(station|railway|train|metro|stop|stand|platform|wharf|interchange|nsw|australia|\d{4})\b/g,' ')
    .replace(/[^a-z0-9]+/g,' ')
    .trim();
}

/* Match ONLY genuine known transit station names — never match arbitrary street addresses */
function stationKeyByName(rawName){
  const norm=normalizeName(rawName);
  if(!norm)return null;
  for(const [key,st] of Object.entries(STATIONS)){
    const stNorm=st.name.toLowerCase();
    if(norm===stNorm||norm===key.replace(/_/g,' '))return key;
  }
  const low=String(rawName||'').toLowerCase().trim();
  for(const [key,st] of Object.entries(STATIONS)){
    const escaped=st.name.toLowerCase().replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
    if(new RegExp('^'+escaped+'\\s+(station|metro|railway|interchange|stop|stand|platform)\\b').test(low)){
      return key;
    }
  }
  return null;
}

/* Resolve ONLY known transit stations — never invent hashed coordinates for street addresses */
function resolveStationLocation(loc){
  if(!loc||!isTransitStationType(loc.type))return null;
  const stKey=stationKeyByName(loc.name);
  if(!stKey)return null;
  const st=STATIONS[stKey];
  const [x,y]=project(st.lat,st.lon);
  return {x,y,stationKey:stKey,stationName:st.name};
}

function lineKeyForLeg(leg){
  if(!leg||leg.mode==='walk')return 'WALK';
  const ln=String(leg.line||'').trim().toUpperCase();
  if(LINE_META[ln])return ln;
  if(/^M/.test(ln)||leg.mode==='metro')return 'M1';
  if(/^T1/.test(ln))return 'T1';
  if(/^T2/.test(ln))return 'T2';
  if(/^T3/.test(ln))return 'T3';
  if(/^T9/.test(ln))return 'T9';
  if(leg.mode==='bus'||/^\d/.test(ln))return 'BUS';
  return 'T2';
}

/* Trace waypoints ONLY on the exact served corridor matching lineKey — never substitute an unrelated corridor */
function corridorWaypoints(lineKey,fromPt,toPt){
  const corridor=RAIL_CORRIDORS.find(c=>c.id===lineKey);
  if(corridor&&fromPt.stationKey&&toPt.stationKey){
    const idxA=corridor.stops.indexOf(fromPt.stationKey);
    const idxB=corridor.stops.indexOf(toPt.stationKey);
    if(idxA!==-1&&idxB!==-1&&idxA!==idxB){
      const step=idxA<idxB?1:-1;
      const pts=[];
      for(let i=idxA;i!==idxB+step;i+=step){
        const st=STATIONS[corridor.stops[i]];
        pts.push(project(st.lat,st.lon));
      }
      return pts;
    }
  }
  const mx=(fromPt.x+toPt.x)/2,my=(fromPt.y+toPt.y)/2;
  const dx=toPt.x-fromPt.x,dy=toPt.y-fromPt.y;
  const dist=Math.hypot(dx,dy);
  if(dist>24&&lineKey!=='WALK'){
    const bend=Math.min(18,dist*0.12);
    const cx=Math.round((mx-(dy/dist)*bend)*10)/10;
    const cy=Math.round((my+(dx/dist)*bend)*10)/10;
    return [[fromPt.x,fromPt.y],[cx,cy],[toPt.x,toPt.y]];
  }
  return [[fromPt.x,fromPt.y],[toPt.x,toPt.y]];
}

function offsetCorridorPoints(stopKeys,offsetPx){
  const raw=stopKeys.map(k=>project(STATIONS[k].lat,STATIONS[k].lon));
  if(!offsetPx)return raw;
  return raw.map((pt,i)=>{
    const prev=raw[Math.max(0,i-1)],next=raw[Math.min(raw.length-1,i+1)];
    const dx=next[0]-prev[0],dy=next[1]-prev[1];
    const len=Math.hypot(dx,dy)||1;
    const nx=-dy/len,ny=dx/len;
    return [Math.round((pt[0]+nx*offsetPx)*10)/10,Math.round((pt[1]+ny*offsetPx)*10)/10];
  });
}

function shortLabel(name){
  const s=String(name||'').trim().replace(/\s+NSW(\s+\d{4})?$/i,'');
  if(s.length<=26)return s;
  const parts=s.split(',').map(p=>p.trim()).filter(Boolean);
  if(parts.length>=2&&/^(unit|apt|suite|level|flat|lot)\b/i.test(parts[0])){
    const street=parts[1].replace(/\bRoad\b/i,'Rd').replace(/\bStreet\b/i,'St').replace(/\bAvenue\b/i,'Ave');
    const combined=parts[0]+', '+street;
    return combined.length<=28?combined:street.slice(0,26);
  }
  const first=parts[0].replace(/\bRoad\b/i,'Rd').replace(/\bStreet\b/i,'St').replace(/\bAvenue\b/i,'Ave');
  if(first.length>=5&&first.length<=26)return first;
  return s.slice(0,24)+'…';
}

function createMapController(container,callbacks){
  const cb=callbacks||{};
  let view={...DEFAULT_VIEW};
  let baseView={...DEFAULT_VIEW};
  let lastAutoKey='';
  let legendCollapsed=false;
  let selectedPin=null;
  let currentData={locations:[],originId:'',destinationId:'',current:null,mode:'transit'};
  let resolvedById=new Map();
  let resolvedByName=new Map();
  let locByName=new Map();
  let dragging=false,dragStart=null,dragOriginView=null;

  // Build schematic DOM inside #map-pane (zero inline styles for strict CSP)
  container.innerHTML='';
  const svg=el('svg',{
    class:'sydney-svg',
    viewBox:`${view.x} ${view.y} ${view.w} ${view.h}`,
    preserveAspectRatio:'xMidYMid meet',
    role:'img',
    'aria-label':'Sydney schematic transit diagram (not to scale)'
  });

  // Base static context layer
  const gBase=el('g',{class:'layer-base'});
  gBase.appendChild(el('rect',{x:-600,y:-400,width:MAP_W+1200,height:MAP_H+800,class:'map-land'}));

  const gParks=el('g',{class:'layer-parks'});
  for(const pk of PARKS){
    gParks.appendChild(el('path',{d:smoothClosedPath(pk.coords),class:'map-park'}));
  }
  gBase.appendChild(gParks);

  const gWater=el('g',{class:'layer-water'});
  const waterPolys=[EASTERN_OCEAN,SYDNEY_HARBOUR_WATER,BOTANY_BAY].map(c=>smoothClosedPath(c));
  for(const d of waterPolys)gWater.appendChild(el('path',{d,class:'map-water-stroke'}));
  for(const d of waterPolys)gWater.appendChild(el('path',{d,class:'map-water-fill'}));
  gWater.appendChild(el('path',{d:smoothPath(COOKS_RIVER.map(([la,lo])=>project(la,lo))),class:'map-river-casing'}));
  gWater.appendChild(el('path',{d:smoothPath(COOKS_RIVER.map(([la,lo])=>project(la,lo))),class:'map-river'}));
  for(const isl of HARBOUR_ISLANDS){
    gWater.appendChild(el('path',{d:smoothClosedPath(isl),class:'map-island'}));
  }
  gBase.appendChild(gWater);

  const gRoads=el('g',{class:'layer-roads'});
  for(const coords of ARTERIALS){
    const d=smoothPath(coords.map(([la,lo])=>project(la,lo)));
    gRoads.appendChild(el('path',{d,class:'road-arterial-casing'}));
    gRoads.appendChild(el('path',{d,class:'road-arterial'}));
  }
  const hbA=project(-33.8565,151.2098),hbB=project(-33.8495,151.2112);
  gRoads.appendChild(el('line',{x1:hbA[0],y1:hbA[1],x2:hbB[0],y2:hbB[1],class:'map-bridge'}));
  gBase.appendChild(gRoads);

  function boxesOverlap(a,b,pad=2){
    return !(a.x2+pad<b.x1||a.x1-pad>b.x2||a.y2+pad<b.y1||a.y1-pad>b.y2);
  }
  function textBox(x,y,text,fontSize,anchor){
    const w=Math.max(12,String(text||'').length*fontSize*0.58+4);
    const x1=anchor==='end'?x-w:(anchor==='middle'?x-w/2:x);
    return {x1,y1:y-fontSize*0.88,x2:x1+w,y2:y+fontSize*0.28};
  }

  // Geographic labels (water, CBD, parks, suburbs) rendered above context with click-through & collision checks
  const gGeoLabels=el('g',{class:'layer-geo-labels'});
  const geoLabelEntries=[];
  for(const wl of WATER_LABELS){
    const [x,y]=project(wl.lat,wl.lon);
    const node=el('text',{x,y,class:wl.cls,'text-anchor':'middle'},wl.text);
    gGeoLabels.appendChild(node);
    const fs=wl.cls==='lbl-water-lg'?10.5:(wl.cls==='lbl-water'?8.8:7.6);
    geoLabelEntries.push({node,priority:2,box:textBox(x,y,wl.text,fs,'middle')});
  }
  for(const sl of SUBURB_LABELS){
    const [x,y]=project(sl.lat,sl.lon);
    const node=el('text',{x,y,class:sl.cls,'text-anchor':'middle'},sl.text);
    gGeoLabels.appendChild(node);
    const fs=sl.cls==='lbl-city'?11.5:8.6;
    geoLabelEntries.push({node,priority:sl.cls==='lbl-city'?3:1,box:textBox(x,y,sl.text,fs,'middle')});
  }
  for(const pk of PARKS){
    if(!pk.label)continue;
    const pt=pk.labelAt
      ?project(pk.labelAt[0],pk.labelAt[1])
      :project(
        pk.coords.reduce((s,c)=>s+c[0],0)/pk.coords.length,
        pk.coords.reduce((s,c)=>s+c[1],0)/pk.coords.length
      );
    const anchor=pk.anchor||'middle';
    const node=el('text',{x:pt[0],y:pt[1],class:'lbl-park','text-anchor':anchor},pk.name);
    gGeoLabels.appendChild(node);
    geoLabelEntries.push({node,priority:1,box:textBox(pt[0],pt[1],pk.name,7.8,anchor)});
  }

  // Transit network lines layer (dimmed when active route is shown)
  const gNetwork=el('g',{class:'layer-network'});
  for(const bc of BUS_CORRIDORS){
    const d=smoothPath(bc.map(([la,lo])=>project(la,lo)));
    gNetwork.appendChild(el('path',{d,class:'transit-bus-line'}));
  }
  for(const rc of RAIL_CORRIDORS){
    const pts=offsetCorridorPoints(rc.stops,rc.offset);
    const d=smoothPath(pts);
    const color=LINE_META[rc.id].color;
    gNetwork.appendChild(el('path',{d,class:'transit-rail-casing'}));
    gNetwork.appendChild(el('path',{d,stroke:color,class:rc.metro?'transit-metro-line':'transit-rail-line'}));
    if(rc.metro){
      gNetwork.appendChild(el('path',{d,class:'transit-metro-dash'}));
    }
  }

  // Canonical Sydney stations along served corridors
  const gBaseStations=el('g',{class:'layer-base-stations'});
  const baseStationLabelEntries=[];
  const dirOffsets={n:[0,-9,'middle'],s:[0,13,'middle'],e:[8,3.5,'start'],w:[-8,3.5,'end'],ne:[8,-7,'start'],nw:[-8,-7,'end'],se:[8,11,'start'],sw:[-10,12,'end']};
  for(const [key,st] of Object.entries(STATIONS)){
    const [x,y]=project(st.lat,st.lon);
    const r=st.hub?5.5:st.interchange?4.4:st.major?3.6:2.4;
    const cls=st.hub?'stn-hub':st.interchange?'stn-interchange':st.major?'stn-major':'stn-minor';
    gBaseStations.appendChild(el('circle',{cx:x,cy:y,r,class:cls,'data-station':key}));
    if(st.major){
      const [dx,dy,anchor]=dirOffsets[st.labelDir||'n'];
      const lx=x+dx,ly=y+dy;
      const fs=st.hub?10.8:st.interchange?9.6:8.8;
      const node=el('text',{
        x:lx,y:ly,'text-anchor':anchor,
        'data-station-label':key,
        class:st.hub?'lbl-stn-hub':st.interchange?'lbl-stn-interchange':'lbl-stn'
      },st.name);
      gBaseStations.appendChild(node);
      baseStationLabelEntries.push({
        key,
        node,
        priority:st.hub?3:st.interchange?2:1,
        box:textBox(lx,ly,st.name,fs,anchor),
      });
    }
  }
  baseStationLabelEntries.sort((a,b)=>b.priority-a.priority);
  gNetwork.appendChild(gBaseStations);

  // Dynamic layers
  const gLocations=el('g',{class:'layer-locations'});
  const gRoute=el('g',{class:'layer-route'});
  const gPins=el('g',{class:'layer-pins'});
  const gTooltip=el('g',{class:'layer-tooltip',visibility:'hidden'});
  const ttBg=el('rect',{x:0,y:0,width:100,height:24,rx:6,class:'map-tt-bg'});
  const ttText=el('text',{x:0,y:0,class:'map-tt-txt'},'');
  gTooltip.appendChild(ttBg);
  gTooltip.appendChild(ttText);

  svg.appendChild(gBase);
  svg.appendChild(gNetwork);
  svg.appendChild(gGeoLabels);
  svg.appendChild(gLocations);
  svg.appendChild(gRoute);
  svg.appendChild(gPins);
  svg.appendChild(gTooltip);
  container.appendChild(svg);

  // Legend overlay (top-right)
  const legend=document.createElement('aside');
  legend.className='map-legend';
  legend.setAttribute('aria-label','Transit schematic legend');
  container.appendChild(legend);

  // Floating map zoom/reset controls (bottom-right)
  const controls=document.createElement('div');
  controls.className='map-controls';
  controls.innerHTML=
    '<button type="button" id="map-reset" aria-label="Reset diagram view" title="Reset diagram view">⌖</button>'+
    '<button type="button" id="map-zoom-in" aria-label="Zoom in" title="Zoom in">+</button>'+
    '<button type="button" id="map-zoom-out" aria-label="Zoom out" title="Zoom out">−</button>';
  container.appendChild(controls);

  // Honest schematic disclaimer (no misleading km scale bar)
  const disclaimerEl=document.createElement('div');
  disclaimerEl.className='map-disclaimer';
  disclaimerEl.textContent='Schematic transit diagram (not to scale) · © Wayfinder NSW Transit';
  container.appendChild(disclaimerEl);

  function clampView(v){
    const w=Math.max(MIN_VIEW_W,Math.min(MAX_VIEW_W,v.w));
    const h=w*(MAP_H/MAP_W);
    const x=Math.max(0,Math.min(MAP_MAX_X-w,v.x));
    const y=Math.max(0,Math.min(MAP_H-h,v.y));
    return {x:Math.round(x*10)/10,y:Math.round(y*10)/10,w:Math.round(w*10)/10,h:Math.round(h*10)/10};
  }

  function applyView(next){
    view=clampView(next);
    svg.setAttribute('viewBox',`${view.x} ${view.y} ${view.w} ${view.h}`);
  }

  function svgScale(v=view){
    const rect=svg.getBoundingClientRect();
    if(!rect.width||!rect.height)return (container.getBoundingClientRect().width||970)/v.w;
    return Math.min(rect.width/v.w,rect.height/v.h);
  }

  function zoomBy(factor,anchorClient){
    const rect=svg.getBoundingClientRect();
    let fx=0.5,fy=0.5;
    if(anchorClient&&rect.width>0&&rect.height>0){
      const sc=Math.min(rect.width/view.w,rect.height/view.h);
      const ox=(rect.width-view.w*sc)/2;
      const oy=(rect.height-view.h*sc)/2;
      fx=Math.max(0,Math.min(1,((anchorClient.x-rect.left-ox)/sc)/view.w));
      fy=Math.max(0,Math.min(1,((anchorClient.y-rect.top-oy)/sc)/view.h));
    }
    const newW=Math.max(MIN_VIEW_W,Math.min(MAX_VIEW_W,view.w*factor));
    const newH=newW*(MAP_H/MAP_W);
    const nx=view.x+(view.w-newW)*fx;
    const ny=view.y+(view.h-newH)*fy;
    applyView({x:nx,y:ny,w:newW,h:newH});
  }

  function fitToPoints(pts){
    if(!pts||!pts.length){applyView(baseView);return;}
    let minX=Infinity,maxX=-Infinity,minY=Infinity,maxY=-Infinity;
    for(const [x,y] of pts){
      if(x<minX)minX=x;if(x>maxX)maxX=x;
      if(y<minY)minY=y;if(y>maxY)maxY=y;
    }
    const spanX=Math.max(180,(maxX-minX)*1.86);
    const spanY=Math.max(150,(maxY-minY)*2.05);
    const targetW=Math.min(MAX_VIEW_W,Math.max(320,Math.max(spanX,spanY*(MAP_W/MAP_H))));
    const targetH=targetW*(MAP_H/MAP_W);
    const cx=(minX+maxX)/2+targetW*0.07;
    const cy=(minY+maxY)/2-targetH*0.03;
    applyView({x:cx-targetW/2,y:cy-targetH/2,w:targetW,h:targetH});
  }

  function showTooltip(x,y,text){
    const label=String(text||'');
    if(!label){gTooltip.setAttribute('visibility','hidden');return;}
    ttText.textContent=label;
    const padX=10,h=22;
    const approxW=Math.max(64,Math.min(260,label.length*6.3+padX*2));
    let tx=x-approxW/2;
    let ty=y-32;
    if(tx<view.x+8)tx=view.x+8;
    if(tx+approxW>view.x+view.w-8)tx=view.x+view.w-approxW-8;
    if(ty<view.y+8)ty=y+14;
    ttBg.setAttribute('x',tx);
    ttBg.setAttribute('y',ty);
    ttBg.setAttribute('width',approxW);
    ttBg.setAttribute('height',h);
    ttText.setAttribute('x',tx+approxW/2);
    ttText.setAttribute('y',ty+14.5);
    ttText.setAttribute('text-anchor','middle');
    gTooltip.setAttribute('visibility','visible');
  }
  function hideTooltip(){gTooltip.setAttribute('visibility','hidden');}

  // Controls event wiring
  controls.querySelector('#map-zoom-in').onclick=()=>zoomBy(0.76);
  controls.querySelector('#map-zoom-out').onclick=()=>zoomBy(1.32);
  controls.querySelector('#map-reset').onclick=()=>{
    const activePts=getActiveFocusPoints();
    if(activePts.length>=2)fitToPoints(activePts);
    else applyView(baseView);
  };

  svg.addEventListener('wheel',e=>{
    e.preventDefault();
    zoomBy(e.deltaY>0?1.15:0.87,{x:e.clientX,y:e.clientY});
  },{passive:false});

  svg.addEventListener('pointerdown',e=>{
    if(e.button!==0||e.target.closest('[data-loc-id]'))return;
    dragging=true;
    dragStart={x:e.clientX,y:e.clientY};
    dragOriginView={...view};
    svg.classList.add('is-dragging');
    svg.setPointerCapture(e.pointerId);
  });
  svg.addEventListener('pointermove',e=>{
    if(!dragging||!dragStart)return;
    const sc=svgScale(dragOriginView);
    if(!sc)return;
    const dx=(e.clientX-dragStart.x)/sc;
    const dy=(e.clientY-dragStart.y)/sc;
    applyView({x:dragOriginView.x-dx,y:dragOriginView.y-dy,w:dragOriginView.w,h:dragOriginView.h});
  });
  function stopDrag(e){
    if(!dragging)return;
    dragging=false;dragStart=null;dragOriginView=null;
    svg.classList.remove('is-dragging');
    try{svg.releasePointerCapture(e.pointerId);}catch(_){}
  }
  svg.addEventListener('pointerup',stopDrag);
  svg.addEventListener('pointercancel',stopDrag);

  /* Resolve a leg endpoint ONLY if it is a known transit station (never a street address) */
  function resolveRouteStationByName(name){
    if(!name)return null;
    if(resolvedByName.has(name))return resolvedByName.get(name);
    const knownLoc=locByName.get(name);
    if(knownLoc&&!isTransitStationType(knownLoc.type))return null;
    const stKey=stationKeyByName(name);
    if(!stKey)return null;
    const st=STATIONS[stKey];
    const [x,y]=project(st.lat,st.lon);
    return {x,y,stationKey:stKey,stationName:st.name,name};
  }

  function getActiveFocusPoints(){
    const pts=[];
    const o=resolvedById.get(currentData.originId);
    const d=resolvedById.get(currentData.destinationId);
    if(o)pts.push([o.x,o.y]);
    if(d)pts.push([d.x,d.y]);
    const res=currentData.current?.result;
    if(res&&Array.isArray(res.legs)){
      for(const leg of res.legs){
        const a=resolveRouteStationByName(leg.from),b=resolveRouteStationByName(leg.to);
        if(a)pts.push([a.x,a.y]);
        if(b)pts.push([b.x,b.y]);
      }
    }
    return pts;
  }

  function renderLegend(){
    const locs=currentData.locations||[];
    const res=currentData.current?.result;
    const originLoc=locs.find(l=>l.id===currentData.originId);
    const destLoc=locs.find(l=>l.id===currentData.destinationId);
    const originUnmapped=Boolean(originLoc&&!resolvedById.has(originLoc.id));
    const destUnmapped=Boolean(destLoc&&!resolvedById.has(destLoc.id));

    let routeHtml='';
    if(res){
      const lines=[];
      for(const leg of res.legs||[]){
        const key=lineKeyForLeg(leg);
        const label=leg.mode==='walk'?'Walk':(leg.line||leg.mode);
        if(!lines.some(x=>x.key===key&&x.label===label))lines.push({key,label,mode:leg.mode});
      }
      const pills=lines.map(item=>{
        const cls=item.mode==='walk'?'t-walk':(/^T\d/.test(item.key)?'t-'+item.key:(item.key==='M1'?'t-M':'t-bus'));
        const circ=item.mode==='walk'?'':'<span class="t-circle">'+esc(LINE_META[item.key]?.badge||'T')+'</span>';
        return '<span class="t-badge '+esc(cls)+'">'+circ+esc(item.label)+'</span>';
      }).join('');
      const addrNote=(originUnmapped||destUnmapped)
        ?'<div class="legend-route-note">Diagram highlights scheduled transit stations only; see trip details for street walking steps.</div>'
        :'';
      routeHtml=
        '<div class="legend-route">'+
          '<div class="legend-route-row"><span class="dot blue"></span><span>'+esc(shortLabel(res.origin))+'</span></div>'+
          '<div class="legend-route-row"><span class="dot red"></span><span>'+esc(shortLabel(res.destination))+'</span></div>'+
          '<div class="legend-route-meta"><b>'+esc(Math.round(res.minutes))+' min</b> · '+esc(Math.round(res.walking_minutes||0))+' min walk · '+esc(res.transfers||0)+' transfer'+(res.transfers===1?'':'s')+'</div>'+
          '<div class="legend-route-pills">'+pills+'</div>'+
          addrNote+
        '</div>';
    }else if(currentData.current&&!res){
      routeHtml='<div class="legend-route legend-empty">No scheduled connection found for this time window.</div>';
    }else if(originLoc||destLoc){
      const addrNote=(originUnmapped||destUnmapped)
        ?'<div class="legend-route-note">Street addresses are planned via the timetable; diagram shows transit stations.</div>'
        :'';
      routeHtml='<div class="legend-route">'+
        (originLoc?'<div class="legend-route-row"><span class="dot blue"></span><span>'+esc(shortLabel(originLoc.name))+'</span></div>':'')+
        (destLoc?'<div class="legend-route-row"><span class="dot red"></span><span>'+esc(shortLabel(destLoc.name))+'</span></div>':'')+
        addrNote+
      '</div>';
    }

    let pinCardHtml='';
    if(selectedPin){
      pinCardHtml=
        '<div class="legend-pin-card">'+
          '<div class="legend-pin-title">'+esc(selectedPin.name)+'</div>'+
          '<div class="legend-pin-actions">'+
            '<button type="button" class="pin-act" data-pin-role="origin">Set Origin</button>'+
            '<button type="button" class="pin-act" data-pin-role="destination">Set Destination</button>'+
          '</div>'+
        '</div>';
    }

    const keys=['T1','T2','T3','T9','M1','BUS'];
    const itemsHtml=keys.map(k=>{
      const m=LINE_META[k];
      return '<div class="legend-item"><span class="legend-swatch sw-'+k+'"></span><span>'+esc(m.short)+'</span></div>';
    }).join('')+'<div class="legend-item"><span class="legend-swatch sw-WALK"></span><span>Walk</span></div>';

    legend.innerHTML=
      '<div class="legend-head">'+
        '<div><strong>Sydney Transit Schematic</strong><span class="legend-subtitle">Not to scale</span></div>'+
        '<button type="button" class="legend-toggle" id="legend-toggle" aria-expanded="'+String(!legendCollapsed)+'" aria-label="'+(legendCollapsed?'Expand diagram legend':'Collapse diagram legend')+'">'+(legendCollapsed?'+':'−')+'</button>'+
      '</div>'+
      (legendCollapsed?'':(
        routeHtml+
        pinCardHtml+
        '<div class="legend-grid">'+itemsHtml+'</div>'+
        '<div class="legend-foot">Schematic transit diagram (not to scale)</div>'
      ));

    const tgl=legend.querySelector('#legend-toggle');
    if(tgl)tgl.onclick=()=>{legendCollapsed=!legendCollapsed;renderLegend();};
    legend.querySelectorAll('[data-pin-role]').forEach(btn=>{
      btn.onclick=()=>{
        const role=btn.dataset.pinRole;
        const pid=selectedPin?.id;
        selectedPin=null;
        if(pid&&cb.onSelectLocation)cb.onSelectLocation(pid,role);
      };
    });
  }

  function getLegendSvgBox(){
    const sRect=svg.getBoundingClientRect();
    const lRect=legend.getBoundingClientRect();
    if(sRect.width>0&&sRect.height>0&&lRect.width>0&&lRect.height>0){
      const sc=Math.min(sRect.width/view.w,sRect.height/view.h);
      const ox=(sRect.width-view.w*sc)/2;
      const oy=(sRect.height-view.h*sc)/2;
      return {
        x1:view.x+(lRect.left-sRect.left-ox)/sc-8,
        y1:view.y+(lRect.top-sRect.top-oy)/sc-8,
        x2:view.x+(lRect.right-sRect.left-ox)/sc+8,
        y2:view.y+(lRect.bottom-sRect.top-oy)/sc+8,
      };
    }
    return {x1:view.x+view.w*0.74,y1:view.y+8,x2:view.x+view.w-6,y2:view.y+view.h*0.28};
  }

  function drawPin(group,x,y,kind,labelText,occupied,legendBox,preferBelow=false){
    const g=el('g',{class:'map-pin pin-'+kind,transform:`translate(${x},${y})`});
    g.appendChild(el('circle',{cx:0,cy:0,r:10,class:'pin-halo-'+kind}));
    g.appendChild(el('path',{d:'M0,-26 C-6.8,-26 -11.5,-21.2 -11.5,-14.8 C-11.5,-7.5 0,0 0,0 C0,0 11.5,-7.5 11.5,-14.8 C11.5,-21.2 6.8,-26 0,-26 Z',class:'pin-drop-'+kind}));
    g.appendChild(el('circle',{cx:0,cy:-15,r:4.5,class:'pin-inner'}));
    g.appendChild(el('text',{x:0,y:-12.3,'text-anchor':'middle',class:'pin-letter'},kind==='origin'?'A':'B'));

    const txt=shortLabel(labelText);
    const w=Math.max(72,Math.min(206,txt.length*5.9+18));
    const h=20;
    const aboveCands=[{dx:-w/2,dy:-52},{dx:-w+18,dy:-52},{dx:-18,dy:-52}];
    const belowCands=[{dx:-w/2,dy:12},{dx:-w+18,dy:12},{dx:-18,dy:12}];
    const sideCands=[{dx:-w-16,dy:-24},{dx:16,dy:-24}];
    const candidates=preferBelow?[...belowCands,...aboveCands,...sideCands]:[...aboveCands,...belowCands,...sideCands];
    let chosen=candidates[0],bestScore=Infinity;
    for(const cand of candidates){
      const box={x1:x+cand.dx,y1:y+cand.dy,x2:x+cand.dx+w,y2:y+cand.dy+h};
      let score=0;
      for(const occ of occupied){
        if(boxesOverlap(box,occ,3))score+=10;
      }
      if(legendBox&&boxesOverlap(box,legendBox,4))score+=25;
      if(box.x1<view.x+6||box.x2>view.x+view.w-6||box.y1<view.y+6||box.y2>view.y+view.h-6)score+=8;
      if(score<bestScore){
        bestScore=score;
        chosen=cand;
        if(score===0)break;
      }
    }
    g.appendChild(el('rect',{x:chosen.dx,y:chosen.dy,width:w,height:h,rx:10,class:'pin-pill-bg pin-pill-'+kind}));
    g.appendChild(el('text',{x:chosen.dx+w/2,y:chosen.dy+13.5,'text-anchor':'middle',class:'pin-pill-txt'},txt));
    group.appendChild(g);
    occupied.push({x1:x+chosen.dx,y1:y+chosen.dy,x2:x+chosen.dx+w,y2:y+chosen.dy+h});
  }

  function placeTransferLabel(group,tn,occupied,legendBox){
    const txt=shortLabel(tn.name);
    const candidates=[
      [11,3.5,'start'],
      [11,-8,'start'],
      [11,14,'start'],
      [18,3.5,'start'],
      [18,-8,'start'],
      [18,14,'start'],
      [-11,3.5,'end'],
      [-11,-8,'end'],
      [-11,14,'end'],
      [0,-13,'middle'],
      [0,17,'middle'],
    ];
    let best=candidates[0],bestBox=null,bestScore=Infinity;
    for(const cand of candidates){
      const [dx,dy,anchor]=cand;
      const lx=tn.pt.x+dx,ly=tn.pt.y+dy;
      const box=textBox(lx,ly,txt,10.2,anchor);
      let score=0;
      for(const occ of occupied){
        if(boxesOverlap(box,occ,3))score+=10;
      }
      if(legendBox&&boxesOverlap(box,legendBox,4))score+=20;
      if(box.x1<view.x+6||box.x2>view.x+view.w-6||box.y1<view.y+6||box.y2>view.y+view.h-6)score+=6;
      if(score<bestScore){
        bestScore=score;
        best=cand;
        bestBox=box;
        if(score===0)break;
      }
    }
    const [dx,dy,anchor]=best;
    group.appendChild(el('text',{x:tn.pt.x+dx,y:tn.pt.y+dy,'text-anchor':anchor,class:'lbl-route-stop'},txt));
    if(bestBox)occupied.push(bestBox);
  }

  function renderDynamic(){
    const locs=currentData.locations||[];
    resolvedById=new Map();
    resolvedByName=new Map();
    locByName=new Map();
    for(const loc of locs){
      locByName.set(loc.name,loc);
      const pt=resolveStationLocation(loc);
      if(pt){
        const entry={...pt,id:loc.id,name:loc.name,type:loc.type};
        resolvedById.set(loc.id,entry);
        resolvedByName.set(loc.name,entry);
      }
    }

    const res=currentData.current?.result;
    const hasRoute=Boolean(res&&Array.isArray(res.legs)&&res.legs.length);

    // Smart auto-framing FIRST so legend/viewport collision checks use the active viewBox
    const autoKey=`${currentData.originId}|${currentData.destinationId}|${hasRoute?res.depart:'none'}`;
    if(autoKey!==lastAutoKey){
      lastAutoKey=autoKey;
      const focusPts=getActiveFocusPoints();
      if(focusPts.length>=2){
        fitToPoints(focusPts);
      }else if(focusPts.length===1){
        applyView({x:focusPts[0][0]-240,y:focusPts[0][1]-200,w:480,h:480*(MAP_H/MAP_W)});
      }else{
        applyView(baseView);
      }
    }

    renderLegend();
    const legendBox=getLegendSvgBox();

    // Render interactive markers ONLY for known transit stations
    gLocations.innerHTML='';
    for(const loc of locs){
      const pt=resolvedById.get(loc.id);
      if(!pt)continue;
      const isOrigin=loc.id===currentData.originId;
      const isDest=loc.id===currentData.destinationId;
      if(isOrigin||isDest)continue;
      const mg=el('g',{class:'loc-marker loc-stop','data-loc-id':loc.id});
      mg.appendChild(el('circle',{cx:pt.x,cy:pt.y,r:4.5,class:'loc-dot-stop'}));
      mg.addEventListener('pointerenter',()=>showTooltip(pt.x,pt.y,loc.name+' (Station)'));
      mg.addEventListener('pointerleave',hideTooltip);
      mg.addEventListener('click',e=>{
        e.stopPropagation();
        selectedPin=loc;
        legendCollapsed=false;
        renderLegend();
      });
      gLocations.appendChild(mg);
    }

    const occupied=[];
    const activeStationKeys=new Set();

    // Render active route legs ONLY between known transit stations returned by server
    gRoute.innerHTML='';
    const transferNodes=[];
    const orderedRouteStations=[];
    let drawnSegments=0;
    if(hasRoute){
      const pushRouteStation=st=>{
        if(!st)return;
        if(!orderedRouteStations.length||orderedRouteStations[orderedRouteStations.length-1].stationKey!==st.stationKey){
          orderedRouteStations.push(st);
        }
      };
      for(let i=0;i<res.legs.length;i++){
        const leg=res.legs[i];
        const fromPt=resolveRouteStationByName(leg.from);
        const toPt=resolveRouteStationByName(leg.to);
        if(fromPt){activeStationKeys.add(fromPt.stationKey);pushRouteStation(fromPt);}
        if(toPt){activeStationKeys.add(toPt.stationKey);pushRouteStation(toPt);}
        if(!fromPt||!toPt)continue;
        if(fromPt.stationKey===toPt.stationKey)continue;
        const lKey=lineKeyForLeg(leg);
        const meta=LINE_META[lKey]||LINE_META.T2;
        const waypoints=corridorWaypoints(lKey,fromPt,toPt);
        const d=smoothPath(waypoints);
        drawnSegments++;

        if(leg.mode==='walk'){
          gRoute.appendChild(el('path',{d,class:'route-walk-casing'}));
          gRoute.appendChild(el('path',{d,class:'route-walk-line'}));
        }else{
          gRoute.appendChild(el('path',{d,class:'route-casing'}));
          gRoute.appendChild(el('path',{d,stroke:meta.color,class:'route-line'}));
          const midIdx=Math.floor(waypoints.length/2);
          const pPrev=waypoints[Math.max(0,midIdx-1)],pNext=waypoints[Math.min(waypoints.length-1,midIdx+1)];
          const segMid=waypoints.length===2
            ?[(waypoints[0][0]+waypoints[1][0])/2,(waypoints[0][1]+waypoints[1][1])/2]
            :waypoints[midIdx];
          const sdx=pNext[0]-pPrev[0],sdy=pNext[1]-pPrev[1];
          const isVertical=Math.abs(sdy)>Math.abs(sdx)*1.3;
          const bx=Math.round((segMid[0]+(isVertical?-24:0))*10)/10;
          const by=Math.round((segMid[1]+(isVertical?0:-16))*10)/10;
          const badgeText=leg.line||meta.short;
          const bw=Math.max(28,badgeText.length*7+14);
          const bg=el('g',{class:'route-badge',transform:`translate(${bx},${by})`});
          bg.appendChild(el('rect',{x:-bw/2,y:-9,width:bw,height:18,rx:5,fill:meta.color,class:'route-badge-bg'}));
          bg.appendChild(el('text',{x:0,y:3.5,'text-anchor':'middle',class:'route-badge-txt'},badgeText));
          gRoute.appendChild(bg);
          occupied.push({x1:bx-bw/2,y1:by-9,x2:bx+bw/2,y2:by+9});
        }
        if(i>0)transferNodes.push({pt:fromPt,name:fromPt.stationName||leg.from,color:meta.color});
      }
    }

    gNetwork.classList.toggle('network-dimmed',drawnSegments>0);

    // Determine Origin (A) and Destination (B) schematic pins:
    // - If the chosen location itself is a known transit station, pin it directly.
    // - For street-address routes, derive Board/Alight strictly from the true first/last
    //   non-walk transit leg endpoints; omit the label if that endpoint is unmapped or the trip is walk-only.
    // - Never invent a pin for an unmapped street address or mislabel a transfer/walk stop as Board.
    const directOriginPt=resolvedById.get(currentData.originId)||null;
    const directDestPt=(currentData.destinationId&&currentData.destinationId!==currentData.originId)
      ?(resolvedById.get(currentData.destinationId)||null)
      :null;
    const transitLegs=hasRoute?res.legs.filter(leg=>leg.mode!=='walk'):[];
    const firstBoardPt=transitLegs.length?resolveRouteStationByName(transitLegs[0].from):null;
    const lastAlightPt=transitLegs.length?resolveRouteStationByName(transitLegs[transitLegs.length-1].to):null;

    const pinA=directOriginPt
      ?{pt:directOriginPt,label:directOriginPt.name}
      :(firstBoardPt&&firstBoardPt.stationKey!==directDestPt?.stationKey
        ?{pt:firstBoardPt,label:'Board: '+firstBoardPt.stationName}
        :null);
    const pinB=directDestPt
      ?{pt:directDestPt,label:directDestPt.name}
      :(lastAlightPt&&lastAlightPt.stationKey!==pinA?.pt.stationKey
        ?{pt:lastAlightPt,label:'Alight: '+lastAlightPt.stationName}
        :null);

    if(pinA){
      occupied.push({x1:pinA.pt.x-12,y1:pinA.pt.y-27,x2:pinA.pt.x+12,y2:pinA.pt.y+3});
      if(pinA.pt.stationKey)activeStationKeys.add(pinA.pt.stationKey);
    }
    if(pinB){
      occupied.push({x1:pinB.pt.x-12,y1:pinB.pt.y-27,x2:pinB.pt.x+12,y2:pinB.pt.y+3});
      if(pinB.pt.stationKey)activeStationKeys.add(pinB.pt.stationKey);
    }

    // Draw intermediate transfer circles (excluding A/B pinned stations)
    const uniqueTransfers=[];
    const seenTransferKeys=new Set([pinA?.pt.stationKey,pinB?.pt.stationKey].filter(Boolean));
    for(const tn of transferNodes){
      if(!tn.pt.stationKey||seenTransferKeys.has(tn.pt.stationKey))continue;
      seenTransferKeys.add(tn.pt.stationKey);
      uniqueTransfers.push(tn);
      gRoute.appendChild(el('circle',{cx:tn.pt.x,cy:tn.pt.y,r:6,stroke:tn.color,class:'route-transfer-dot'}));
      occupied.push({x1:tn.pt.x-7,y1:tn.pt.y-7,x2:tn.pt.x+7,y2:tn.pt.y+7});
    }

    // Render Origin & Destination pins on top with collision-free pill placement
    gPins.innerHTML='';
    const originBelow=Boolean(pinA&&pinB&&pinA.pt.y>pinB.pt.y+15&&Math.abs(pinA.pt.x-pinB.pt.x)<120);
    const destBelow=Boolean(pinA&&pinB&&pinB.pt.y>pinA.pt.y+15);
    if(pinA)drawPin(gPins,pinA.pt.x,pinA.pt.y,'origin',pinA.label,occupied,legendBox,originBelow);
    if(pinB)drawPin(gPins,pinB.pt.x,pinB.pt.y,'destination',pinB.label,occupied,legendBox,destBelow);

    for(const tn of uniqueTransfers){
      placeTransferLabel(gRoute,tn,occupied,legendBox);
    }

    // Declutter background station & geographic labels in BOTH idle and active states
    const placedLabels=[...occupied];
    for(const entry of baseStationLabelEntries){
      const hide=(activeStationKeys.has(entry.key)&&(hasRoute||Boolean(pinA||pinB)))
        ||(legendBox&&boxesOverlap(entry.box,legendBox,3))
        ||placedLabels.some(occ=>boxesOverlap(entry.box,occ,2));
      entry.node.setAttribute('visibility',hide?'hidden':'visible');
      if(!hide)placedLabels.push(entry.box);
    }
    const sortedGeo=geoLabelEntries.slice().sort((a,b)=>b.priority-a.priority);
    for(const entry of sortedGeo){
      const hide=(legendBox&&boxesOverlap(entry.box,legendBox,3))
        ||placedLabels.some(occ=>boxesOverlap(entry.box,occ,2));
      entry.node.setAttribute('visibility',hide?'hidden':'visible');
      if(!hide)placedLabels.push(entry.box);
    }
  }

  // Initial synchronous render (immediately visible, zero blank grey pane)
  renderLegend();
  applyView(DEFAULT_VIEW);
  renderDynamic();

  return {
    update(data){
      currentData={
        locations:Array.isArray(data?.locations)?data.locations:[],
        originId:data?.originId||'',
        destinationId:data?.destinationId||'',
        current:data?.current||null,
        mode:data?.mode||'transit',
      };
      baseView={...DEFAULT_VIEW};
      renderDynamic();
    },
    resetView(){applyView(baseView);},
  };
}

window.WayfinderMap={init:createMapController};
})();
